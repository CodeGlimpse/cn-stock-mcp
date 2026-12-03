import pytest

from cn_stock_mcp.app.usecases.stock_screen import StockScreenUseCase
from cn_stock_mcp.server.schemas import StockScreenRequest


@pytest.mark.parametrize(("market", "expected"), [
    ("main", {"600000.SH", "000001.SZ"}),
    ("star", {"688001.SH"}),
    ("sh", {"600000.SH", "688001.SH"}),
    ("gem", {"300001.SZ"}),
])
def test_stock_screen_exchange_and_board_filters_are_distinct(monkeypatch, market, expected):
    class Fixture:
        def get_a_share_spot_all(self):
            return [
                {"代码": code, "名称": code, "最新价": 10}
                for code in ("sh600000", "sz000001", "sh688001", "sz300001", "bj920001")
            ]

    monkeypatch.setattr(StockScreenUseCase, "_shared_spot_cache", None)
    usecase = StockScreenUseCase()
    monkeypatch.setattr(usecase.router, "get_provider", lambda name: Fixture())
    snapshot = usecase.execute(StockScreenRequest(market=market))
    assert {row["symbol"] for row in snapshot["items"]} == expected
    assert snapshot["total_before_filter"] == 5
    assert snapshot["total_after_filter"] == len(expected)
