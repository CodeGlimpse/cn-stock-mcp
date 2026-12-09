from datetime import datetime

import httpx
import pytest

from cn_stock_mcp.app.usecases.macro_indicator import MacroIndicatorUseCase
from cn_stock_mcp.providers.errors import ProviderError
from cn_stock_mcp.server.schemas import MacroIndicatorRequest
from types import SimpleNamespace

ROOT = "https://www.stats.gov.cn"
OCT = "/sj/zxfb/202611/t20261109_1965795.html"
SEP = "/sj/zxfb/202610/t20261014_1965477.html"

def article(month, stamp, yoy, mom):
    return f"""<main><time>{stamp}</time><p>2026年{month}月份，全国居民消费价格同比上涨{yoy}%。其中，城市上涨1.0%。</p>
    <p>{month}月份，全国居民消费价格环比{mom}。其中，城市上涨0.5%。</p></main>"""

def install_http(monkeypatch, failure=False, older_failure=False, now="2026-12-05T09:00:00+08:00"):
    monkeypatch.setattr("cn_stock_mcp.providers.nbs_cpi._now", lambda: datetime.fromisoformat(now))
    monkeypatch.setattr(
        "cn_stock_mcp.app.usecases.macro_indicator.get_settings",
        lambda: SimpleNamespace(akshare_enabled=True, nbs_cpi_enabled=True),
    )
    calls = []
    def handle(req):
        assert req.url.host == "www.stats.gov.cn" and req.url.scheme == "https"
        path = req.url.path
        calls.append(path)
        if path == "/sj/zxfb/":
            return httpx.Response(200, text=f'<a href="./{OCT.split("/sj/zxfb/")[1]}">2026年10月份居民消费价格同比上涨0.7%</a>')
        if path == "/sj/zxfb/index_1.html":
            return httpx.Response(200, text='<a href="https://else.invalid/sj/zxfb/202611/t20261109_1965795.html">2026年10月份居民消费价格同比上涨0.7%</a>')
        if path == "/sj/zxfb/index_2.html":
            return httpx.Response(200, text=f'<a href="{SEP}">2026年9月份居民消费价格同比上涨0.9%</a>')
        if path == OCT:
            if failure:
                return httpx.Response(302, headers={"Location": "https://else.invalid/"})
            return httpx.Response(200, text=article(10,"2026/11/09 09:30",0.7,"持平"))
        if path == SEP:
            if older_failure:
                return httpx.Response(200, text="unreadable older release")
            return httpx.Response(200, text=article(9,"2026/10/14 09:30",0.9,"上涨0.2%"))
        raise AssertionError(path)
    client = httpx.Client(transport=httpx.MockTransport(handle))
    monkeypatch.setattr("httpx.Client", lambda **kw: client)
    return calls

def test_nbs_cpi_published_date_and_zero_observation(monkeypatch):
    calls = install_http(monkeypatch)
    result = MacroIndicatorUseCase().execute(MacroIndicatorRequest(
        indicator="cpi_m", include=["latest", "history", "calendar"],
    ))
    assert result["source"] == "nbs"
    assert result["latest"]["date"] == "2026-11-09"
    assert result["latest"]["actual"] == 0.0
    assert result["latest"]["period"] == "2026-10"
    assert result["latest"]["published_at"] == "2026-11-09T09:30:00+08:00"
    assert result["latest"]["forecast"] is None and result["latest"]["surprise"] is None
    assert [row["date"] for row in result["history"]] == ["2026-10-14", "2026-11-09"]
    assert result["calendar"] == []
    assert result["coverage"]["archive_bounded"]
    assert calls[-2:] == [OCT, SEP]

def test_newest_release_redirect_cannot_fall_back_to_stale_latest(monkeypatch):
    calls = install_http(monkeypatch, failure=True)
    with pytest.raises(ProviderError) as err:
        MacroIndicatorUseCase().execute(MacroIndicatorRequest(indicator="cpi"))
    assert err.value.code == "PROVIDER_UNAVAILABLE"
    assert calls[-1] == OCT
    assert SEP not in calls


def test_nbs_limited_archive_and_partial_verified_evidence(monkeypatch):
    install_http(monkeypatch, older_failure=True)
    result = MacroIndicatorUseCase().execute(MacroIndicatorRequest(
        indicator="cpi", include=["latest", "history"], end_date="2024-01-01",
    ))
    assert result["latest"] is None
    assert result["history"] == []
    assert result["coverage"]["verified_from"] == "2026-11-09"
    assert result["coverage"]["unverified_periods"] == ["2026-09"]
    assert "不代表历史无数据" in result["summary"]


def test_nbs_unavailable_overview_does_not_promote_earlier_data(monkeypatch):
    install_http(monkeypatch, failure=True)
    uc = MacroIndicatorUseCase()
    uc.router = SimpleNamespace(get_provider=lambda name: SimpleNamespace(get_macro_raw=lambda func: (_ for _ in ()).throw(RuntimeError("unavailable test fixture"))))
    result = uc.execute(MacroIndicatorRequest(indicator="cpi", include=["overview"]))
    assert "cpi" not in result["overview"]
    assert result["unavailable"]["cpi"]["error_code"] == "PROVIDER_UNAVAILABLE"


def test_nbs_rejects_large_stream(monkeypatch):
    import cn_stock_mcp.providers.nbs_cpi as nbs
    from time import monotonic

    class Stream(httpx.SyncByteStream):
        def __iter__(self):
            yield b"a" * 128
            yield b"b" * 128

    monkeypatch.setattr(nbs, "MAX_BYTES", 129)
    with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, stream=Stream()))) as client:
        with pytest.raises(ValueError, match="byte limit"):
            nbs._load_html(client, nbs.ARCHIVE, monotonic() + 1)


def test_latest_only_does_not_surface_not_yet_published_release(monkeypatch):
    calls = install_http(monkeypatch, now="2026-11-09T09:00:00+08:00")
    with pytest.raises(ProviderError) as err:
        MacroIndicatorUseCase().execute(MacroIndicatorRequest(indicator="cpi", include=["latest"]))
    assert err.value.code == "PROVIDER_UNAVAILABLE"
    assert calls[-1] == OCT and SEP not in calls


def test_nbs_can_be_disabled_without_probes(monkeypatch):
    calls = install_http(monkeypatch)
    monkeypatch.setattr(
        "cn_stock_mcp.app.usecases.macro_indicator.get_settings",
        lambda: SimpleNamespace(akshare_enabled=False, nbs_cpi_enabled=False),
    )
    uc = MacroIndicatorUseCase()
    with pytest.raises(ProviderError) as err:
        uc.execute(MacroIndicatorRequest(indicator="cpi", provider="nbs"))
    assert err.value.code == "PROVIDER_DISABLED"
    with pytest.raises(ProviderError) as err:
        uc.execute(MacroIndicatorRequest(indicator="cpi"))
    assert err.value.code == "PROVIDER_DISCONTINUED"
    assert calls == []


def test_nbs_history_discloses_unindexed_month_without_hiding_latest(monkeypatch):
    import cn_stock_mcp.providers.nbs_cpi as nbs

    november = "/sj/zxfb/202612/t20261209_1966050.html"
    responses = {
        "/sj/zxfb/": f'<a href="{november}">2026年11月份居民消费价格同比上涨0.6%</a>',
        "/sj/zxfb/index_1.html": "<main>其他发布</main>",
        "/sj/zxfb/index_2.html": f'<a href="{SEP}">2026年9月份居民消费价格同比上涨0.9%</a>',
        november: article(11, "2026/12/09 09:30", 0.6, "下降0.2%"),
        SEP: article(9, "2026/10/14 09:30", 0.9, "上涨0.2%"),
    }
    calls = []

    def handle(req):
        assert req.url.host == "www.stats.gov.cn" and req.url.scheme == "https"
        calls.append(req.url.path)
        return httpx.Response(200, text=responses[req.url.path])

    client = httpx.Client(transport=httpx.MockTransport(handle))
    monkeypatch.setattr(nbs, "_now", lambda: datetime.fromisoformat("2026-12-09T09:45:00+08:00"))
    monkeypatch.setattr(nbs.httpx, "Client", lambda **kw: client)
    result = MacroIndicatorUseCase().execute(MacroIndicatorRequest(
        indicator="cpi_m", provider="nbs", include=["latest", "history"],
    ))
    assert result["latest"]["actual"] == -0.2
    assert result["latest"]["period"] == "2026-11"
    assert result["latest"]["published_at"] == "2026-12-09T09:30:00+08:00"
    assert [row["period"] for row in result["history"]] == ["2026-09", "2026-11"]
    assert result["coverage"]["unverified_periods"] == []
    assert result["coverage"]["unindexed_period_ranges"] == [
        {"start_period": "2026-10", "end_period": "2026-10"},
    ]
    assert "不代表未发布" in result["summary"]
    assert calls == [*responses]


@pytest.mark.parametrize(("periods", "expected"), [
    (["2026-12", "2027-01"], []),
    (["2026-10"], []),
    (["2027-02", "2026-11", "2027-02"], [
        {"start_period": "2026-12", "end_period": "2027-01"},
    ]),
])
def test_nbs_unindexed_ranges_use_month_ordinals(periods, expected):
    from cn_stock_mcp.providers.nbs_cpi import _unindexed_period_ranges
    assert _unindexed_period_ranges(periods) == expected
