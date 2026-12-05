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

        def get_etf_scale_sse(self):
            return [{"基金代码": "159919", "基金简称": "Requested ETF", "基金份额": 100}]

        def get_etf_nav(self, fund):
            self.calls.append(fund)
            return super().get_etf_nav(fund)

    provider = RecordingProvider()
    uc = ETFSnapshotUseCase()
    monkeypatch.setattr(uc.router, "get_provider", lambda name: provider)
    data = uc.execute(ETFSnapshotRequest(include=["spot", "scale", "nav"], symbol=symbol))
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
