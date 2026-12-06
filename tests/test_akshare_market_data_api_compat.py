from types import SimpleNamespace

import pytest
from pandas import DataFrame

from cn_stock_mcp.providers.akshare_provider import AKShareProvider


@pytest.mark.parametrize("endpoint", ["stock_zh_a_spot_sina", "stock_zh_a_spot"])
def test_akshare_spot_accepts_both_api_names(monkeypatch, endpoint):
    def fetch():
        return DataFrame([{"代码": "sh688001", "名称": "Fixture", "最新价": 12.0}])

    p = AKShareProvider()
    monkeypatch.setattr(p, "_require_ak", lambda: SimpleNamespace(**{endpoint: fetch}))
    assert p.get_a_share_spot_all()[0]["代码"] == "sh688001"
    assert p._get_kc_spot_map()["688001"]["最新价"] == 12.0


@pytest.mark.parametrize("endpoint", ["index_zh_hist_em", "index_zh_a_hist"])
def test_akshare_index_history_accepts_both_api_names(monkeypatch, endpoint):
    def fetch(**kwargs):
        assert kwargs == {
            "symbol": "000001", "period": "daily",
            "start_date": "20260426", "end_date": "20260508",
        }
        return DataFrame([
            {"日期": "2026-05-05", "收盘": 10.0},
            {"日期": "2026-05-06", "收盘": 12.0},
        ])

    p = AKShareProvider()
    monkeypatch.setattr(p, "_require_ak", lambda: SimpleNamespace(**{endpoint: fetch}))
    bars = p.get_history("000001.SH", "index", "1d", "2026-05-06", "2026-05-08")
    assert [bar.time for bar in bars] == ["2026-05-06"]
    assert bars[0].prev_close == 10.0
    assert bars[0].close == 12.0


def test_star_quote_requires_exchange_identity(monkeypatch):
    from cn_stock_mcp.providers.errors import ProviderError

    def fetch():
        return DataFrame([
            {"代码": "sh688001", "名称": "Requested Shanghai row", "最新价": 12.0},
            {"代码": "sz688001", "名称": "Conflicting exchange row", "最新价": 999.0},
            {"代码": "688002", "名称": "Legacy bare code", "最新价": 13.0},
        ])

    provider = AKShareProvider()
    monkeypatch.setattr(provider, "_require_ak", lambda: SimpleNamespace(stock_zh_a_spot_sina=fetch))

    assert provider.get_quote("688001.SH", "stock").price == 12.0
    assert provider.get_quote("688002", "stock").price == 13.0
    bj_calls = []

    def bj_spot():
        bj_calls.append(True)
        return {"920001": {"代码": "920001", "名称": "Beijing fixture", "最新价": 15.0}}

    monkeypatch.setattr(provider, "_get_bj_spot_map", bj_spot)
    for alias in ("688001.SZ", "688001.BJ", "bj688001"):
        with pytest.raises(ProviderError) as exc:
            provider.get_quote(alias, "stock")
        assert exc.value.code == "INVALID_ARGUMENT"
    mixed = ["688001.SZ", "688001.BJ", "bj688001", "sh688001"]
    assert [quote.symbol for quote in provider.get_quotes(mixed, "stock")] == ["688001.SH"]
    assert not bj_calls
    assert provider.get_quote("920001.BJ", "stock").price == 15.0
    assert len(bj_calls) == 1
