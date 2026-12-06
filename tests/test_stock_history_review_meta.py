from cn_stock_mcp.app.usecases.stock_history import StockHistoryUseCase


class _Bar:
    def __init__(self, t: str):
        self.time = t


class _Provider:
    def get_history(self, **kwargs):
        return [_Bar("2026-04-30"), _Bar("2026-05-30")]


class _Router:
    def choose_provider(self, **kwargs):
        from cn_stock_mcp.app.services.provider_types import ProviderSelection

        return ProviderSelection(primary="akshare", fallback=[])

    def get_provider(self, name: str):
        return _Provider()


class _Resolver:
    class _Resolved:
        symbol = "600519.SH"
        sec_type = "stock"

    def resolve(self, symbol, sec_type):
        return self._Resolved()


def test_stock_history_stock_monthly_response_contains_review_meta():
    uc = StockHistoryUseCase()
    uc.router = _Router()
    uc.resolver = _Resolver()

    req = type(
        "Req",
        (),
        {
            "symbol": "600519.SH",
            "sec_type": "stock",
            "interval": "1M",
            "start_date": "2026-04-01",
            "end_date": "2026-05-31",
            "limit": 12,
            "adjust": "none",
            "provider": "akshare",
        },
    )()

    result = uc.execute(req)

    assert result["source"] == "akshare"
    assert result["meta"]["bar_origin"] == "local_daily_aggregation"
    assert result["meta"]["derived_from"] == "1d"
    assert result["meta"]["aggregation"] == "calendar_month"
    assert result["meta"]["limit_applied_after_aggregation"] is True
    assert result["meta"]["partial_period_at_range_edges"] is True


def test_stock_weekly_history_does_not_claim_local_aggregation_of_zhitu_bars():
    from cn_stock_mcp.app.services.provider_types import ProviderSelection
    from cn_stock_mcp.server.schemas import StockHistoryRequest

    class ZhituRouter(_Router):
        def choose_provider(self, **kwargs):
            return ProviderSelection(primary="zhitu", fallback=["akshare"])

    uc = StockHistoryUseCase()
    uc.router = ZhituRouter()
    data = uc.execute(StockHistoryRequest(
        symbol="600519.SH", sec_type="stock", interval="1w",
        start_date="2026-04-01", end_date="2026-05-31", provider="zhitu",
    ))
    meta = data["meta"]
    assert meta["provider_used"] == data["source"] == "zhitu"
    assert {"derived_from", "aggregation", "limit_applied_after_aggregation", "partial_period_at_range_edges"}.isdisjoint(meta)
    assert meta["bar_origin"] == "provider_interval"


def test_local_aggregation_requires_each_trade_total_but_keeps_observed_zeros():
    from cn_stock_mcp.app.models.bar import Bar, observed_trade_total
    from cn_stock_mcp.app.usecases.stock_review import StockReviewUseCase
    from cn_stock_mcp.providers.akshare_provider import AKShareProvider

    assert observed_trade_total([0, 0]) == 0
    assert observed_trade_total([0, None]) is None
    assert observed_trade_total([1, float("nan")]) is None
    assert observed_trade_total([1, -1]) is None
    assert observed_trade_total([1e308, 1e308]) is None
    rows = [
        Bar(time="2025-11-03", volume=0, turnover=0, close=10),
        Bar(time="2025-11-04", volume=None, turnover=10, close=11),
    ]
    for source in (AKShareProvider(), StockReviewUseCase()):
        for period in ("1w", "1M"):
            bar, = source._aggregate_bars(rows, period)
            assert bar.volume is None and bar.turnover == 10
            assert bar.close == 11
