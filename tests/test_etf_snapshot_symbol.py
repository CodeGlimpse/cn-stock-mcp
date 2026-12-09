import pytest

from cn_stock_mcp.app.usecases.etf_snapshot import ETFSnapshotUseCase
from cn_stock_mcp.server.schemas import ETFSnapshotRequest


class FixtureProvider:
    def get_etf_spot_em(self):
        return [
            {"代码": "510300", "名称": "Other ETF", "成交额": 100},
            {"代码": "159919", "名称": "Requested ETF", "成交额": 10},
        ]

    def get_etf_nav(self, fund):
        assert fund == "159919"
        return [{"净值日期": "2026-05-06", "单位净值": 1.0}]


@pytest.mark.parametrize(("symbol", "expected"), [
    ("159919", ["159919.SZ"]),
    ("159919.sz", ["159919.SZ"]),
    ("sz159919", ["159919.SZ"]),
    ("159919.SH", []),
    ("159920", []),
    (None, ["510300.SH"]),
])
def test_spot_target_filters_before_sort_and_top_n(monkeypatch, symbol, expected):
    usecase = ETFSnapshotUseCase()
    monkeypatch.setattr(usecase.router, "get_provider", lambda name: FixtureProvider())
    result = usecase.execute(ETFSnapshotRequest(symbol=symbol, top_n=1))
    assert [row["symbol"] for row in result["spot"]] == expected
    assert result["spot_count"] == len(expected)


def test_mixed_snapshot_spot_and_nav_belong_to_same_symbol(monkeypatch):
    usecase = ETFSnapshotUseCase()
    monkeypatch.setattr(usecase.router, "get_provider", lambda name: FixtureProvider())
    result = usecase.execute(ETFSnapshotRequest(symbol="159919.SZ", include=["spot", "nav"], top_n=1))
    assert [row["symbol"] for row in result["spot"]] == ["159919.SZ"]
    assert result["nav_count"] == 1


@pytest.mark.parametrize(("symbol", "expected"), [
    ("SZ159919", True),
    ("159919.sz", True),
    ("159919", True),
    ("159919.SH", False),
])
def test_etf_symbol_identity_applies_to_all_sections(monkeypatch, symbol, expected):
    class RecordingProvider(FixtureProvider):
        calls = []

        def get_etf_scale_sse(self, date):
            return [{"基金代码": "159919", "基金简称": "Requested ETF", "基金份额": 100, "统计日期": "2026-05-06"}]

        def get_etf_nav(self, fund):
            self.calls.append(fund)
            return super().get_etf_nav(fund)

    provider = RecordingProvider()
    uc = ETFSnapshotUseCase()
    monkeypatch.setattr(uc.router, "get_provider", lambda name: provider)
    data = uc.execute(ETFSnapshotRequest(include=["spot", "scale", "nav"], scale_date="2026-05-06", symbol=symbol))
    target = ["159919.SZ"] if expected else []
    assert [item["symbol"] for item in data["spot"]] == target
    assert [item["symbol"] for item in data["scale"]] == target
    assert data["nav_count"] == int(expected)
    assert provider.calls == (["159919"] if expected else [])


def test_etf_inflow_summary_is_independent_of_display_sort_and_scoped(monkeypatch):
    class Spot:
        def get_etf_spot_em(self):
            return [
                {"代码": "510300", "名称": "Turnover leader", "成交额": 300, "主力净流入-净额": 10000000, "数据日期": "2026-05-08"},
                {"代码": "510500", "名称": "Fund flow leader", "成交额": 200, "主力净流入-净额": 50000000, "数据日期": "2026-05-08"},
                {"代码": "159919", "名称": "Excluded by top_n", "成交额": 100, "主力净流入-净额": 90000000, "数据日期": "2026-05-08"},
            ]

    uc = ETFSnapshotUseCase()
    monkeypatch.setattr(uc.router, "get_provider", lambda name: Spot())
    result = uc.execute(ETFSnapshotRequest(include=["spot"], sort_by="turnover", top_n=2))
    assert [row["name"] for row in result["spot"]] == ["Turnover leader", "Fund flow leader"]
    assert "主力净流入最高Fund flow leader" in result["summary"]
    assert "返回ETF" in result["summary"]
    assert "Excluded by top_n" not in result["summary"]


@pytest.mark.parametrize("failed_section", ["spot", "nav"])
def test_etf_snapshot_preserves_independent_sections(monkeypatch, failed_section):
    from cn_stock_mcp.providers.errors import ProviderError

    class Provider(FixtureProvider):
        def get_etf_spot_em(self):
            if failed_section == "spot":
                raise ProviderError("PROVIDER_TIMEOUT", "synthetic private backend detail", retryable=True)
            return super().get_etf_spot_em()

        def get_etf_nav(self, fund):
            if failed_section == "nav":
                raise ProviderError("PROVIDER_TIMEOUT", "synthetic private backend detail", retryable=True)
            return super().get_etf_nav(fund)

        def get_etf_scale_sse(self, date):
            return []

    tool = ETFSnapshotUseCase()
    monkeypatch.setattr(tool.router, "get_provider", lambda _: Provider())
    result = tool.execute(ETFSnapshotRequest(include=["spot", "scale", "nav"], scale_date="2026-05-06", symbol="159919.SZ"))
    assert result["partial_failure"] is True
    assert result["section_status"] == {
        "spot": "error" if failed_section == "spot" else "ok",
        "scale": "empty",
        "nav": "error" if failed_section == "nav" else "ok",
    }
    assert result["spot_count"] == (0 if failed_section == "spot" else 1)
    assert result["nav_count"] == (0 if failed_section == "nav" else 1)
    assert result["errors"][0]["section"] == failed_section
    assert result["errors"][0]["error_code"] == "PROVIDER_TIMEOUT" and result["errors"][0]["retryable"]
    assert "synthetic private backend detail" not in str(result)


def test_etf_snapshot_all_attempted_errors_are_typed(monkeypatch):
    from cn_stock_mcp.providers.errors import ProviderError

    class Provider:
        def get_etf_spot_em(self):
            raise ProviderError("PROVIDER_TIMEOUT", "synthetic private backend detail", retryable=True)

        def get_etf_nav(self, fund):
            pytest.fail("wrong-exchange NAV must not be queried")

    tool = ETFSnapshotUseCase()
    monkeypatch.setattr(tool.router, "get_provider", lambda _: Provider())
    with pytest.raises(ProviderError) as caught:
        tool.execute(ETFSnapshotRequest(include=["spot", "nav"], symbol="159919.SH"))
    assert caught.value.code == "PROVIDER_TIMEOUT" and caught.value.retryable
    assert "synthetic private backend detail" not in str(caught.value)


def test_etf_scale_missing_date_does_not_fetch_example_or_suppress_spot(monkeypatch):
    from cn_stock_mcp.providers.errors import ProviderError

    class Provider(FixtureProvider):
        def get_etf_scale_sse(self, date):
            pytest.fail("An explicit scale_date is required before touching SSE")

    tool = ETFSnapshotUseCase()
    monkeypatch.setattr(tool.router, "get_provider", lambda _: Provider())
    result = tool.execute(ETFSnapshotRequest(include=["spot", "scale"]))
    assert result["spot_count"] == 2 and result["scale_count"] == 0
    assert result["requested_scale_date"] is None
    assert result["section_status"] == {"spot": "ok", "scale": "date_required"}
    assert result["partial_failure"] and result["errors"][0]["error_code"] == "INVALID_ARGUMENT"
    with pytest.raises(ProviderError) as caught:
        tool.execute(ETFSnapshotRequest(include=["scale"]))
    assert caught.value.code == "INVALID_ARGUMENT" and not caught.value.retryable


@pytest.mark.parametrize("raw_dates,want_count,want_status", [
    (["2025-01-15", "2025-11-24", "2025-11-24garbage"], 1, "ok"),
    (["2025-01-15"], 0, "error"),
    (["2025-11-24garbage"], 0, "error"),
    ([], 0, "empty"),
])
def test_etf_scale_only_returns_observed_requested_sse_date(monkeypatch, raw_dates, want_count, want_status):
    class Provider(FixtureProvider):
        def get_etf_scale_sse(self, date):
            assert date == "20251124"
            return [{"基金代码": "510300", "统计日期": day, "基金份额": 0} for day in raw_dates]

    tool = ETFSnapshotUseCase()
    monkeypatch.setattr(tool.router, "get_provider", lambda _: Provider())
    result = tool.execute(ETFSnapshotRequest(include=["spot", "scale"], scale_date="2025-11-24"))
    assert result["spot_count"] == 2
    assert result["requested_scale_date"] == "2025-11-24"
    assert result["section_status"]["scale"] == want_status
    assert result["scale_count"] == want_count
    if want_count:
        assert result["scale"][0]["shares"] == 0 and result["scale"][0]["date"] == "2025-11-24"
    if want_status == "error":
        assert result["errors"][0]["error_code"] == "PROVIDER_UNAVAILABLE"


@pytest.mark.parametrize("bad", ["20251124", "2025-W48-1", "2025-02-30", "2025-11-24 junk"])
def test_etf_scale_rejects_noncanonical_or_impossible_date(bad):
    from pydantic import ValidationError

    with pytest.raises(ValidationError, match="scale_date"):
        ETFSnapshotRequest(include=["scale"], scale_date=bad)


def test_nav_history_limits_only_verified_dated_rows(monkeypatch):
    class Provider(FixtureProvider):
        def get_etf_nav(self, fund):
            assert fund == "159919"
            return [
                {"净值日期": "2026-05-07T15:00:00+08:00", "单位净值": 0, "日增长率": 0},
                {"净值日期": "2026-05-06", "单位净值": 1.2},
                {"净值日期": "2026-05-08garbage", "单位净值": 99, "日增长率": 40},
                {"净值日期": "NaT", "单位净值": 98},
            ]

    tool = ETFSnapshotUseCase()
    monkeypatch.setattr(tool.router, "get_provider", lambda _: Provider())
    data = tool.execute(ETFSnapshotRequest(include=["nav"], symbol="159919.SZ", history_n=1))
    assert data["section_status"] == {"nav": "ok"}
    assert not data["partial_failure"]
    assert data["nav_unknown_date_count"] == 2
    assert data["nav_count"] == 1
    assert data["nav"][0]["date"] == "2026-05-07"
    assert data["nav"][0]["nav"] == data["nav"][0]["daily_growth"] == 0
    assert "最新净值0.0000（2026-05-07）" in data["summary"] and "日增长0.00%" in data["summary"]
    assert "2条净值记录日期不可用" in data["summary"]


def test_nav_all_undated_is_unavailable_not_observed_empty(monkeypatch):
    from cn_stock_mcp.providers.errors import ProviderError

    class Provider(FixtureProvider):
        def get_etf_nav(self, fund):
            return [{"净值日期": None, "单位净值": 99}, {"净值日期": "2026-02-30", "单位净值": 98}]

    tool = ETFSnapshotUseCase()
    monkeypatch.setattr(tool.router, "get_provider", lambda _: Provider())
    with pytest.raises(ProviderError) as error:
        tool.execute(ETFSnapshotRequest(include=["nav"], symbol="159919.SZ"))
    assert error.value.code == "PROVIDER_UNAVAILABLE" and error.value.retryable

    data = tool.execute(ETFSnapshotRequest(include=["spot", "nav"], symbol="159919.SZ"))
    assert data["spot_count"] == 1
    assert data["section_status"] == {"spot": "ok", "nav": "error"}
    assert data["partial_failure"]
    assert data["nav"] == []
    assert data["nav_unknown_date_count"] == 2
    assert data["errors"][0]["section"] == "nav"
    assert "最新净值" not in data["summary"]


def test_empty_nav_is_still_empty_not_an_unknown_date(monkeypatch):
    class Provider(FixtureProvider):
        def get_etf_nav(self, fund):
            return []

    tool = ETFSnapshotUseCase()
    monkeypatch.setattr(tool.router, "get_provider", lambda _: Provider())
    data = tool.execute(ETFSnapshotRequest(include=["nav"], symbol="159919.SZ"))
    assert data["section_status"] == {"nav": "empty"}
    assert not data["partial_failure"]
    assert data["nav_count"] == 0
    assert "nav_unknown_date_count" not in data
