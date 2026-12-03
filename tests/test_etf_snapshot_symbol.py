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
