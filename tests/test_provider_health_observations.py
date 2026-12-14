from types import SimpleNamespace

import pytest

from cn_stock_mcp.app.models.bar import Bar
from cn_stock_mcp.app.models.instrument import Instrument
from cn_stock_mcp.app.models.orderbook import OrderBook, OrderBookLevel
from cn_stock_mcp.app.models.quote import Quote
from cn_stock_mcp.app.services.provider_router import ProviderRouter
from cn_stock_mcp.infra.config import Settings
from cn_stock_mcp.server.transport import TransportApp


def run_health_probe(monkeypatch, *, quote_price=2.0, zhitu_bars=None, book_levels=None, instruments=None, akshare_bars=None):
    close = Bar(time="2026-01-05", close=2, volume=0)
    # The healthy one-sided book and zero volumes are intentional.
    book = [OrderBookLevel(price=2, volume=0)] if book_levels is None else book_levels
    default_stock = [Instrument(symbol="000001.SZ", sec_type="stock")]
    providers = {
        "zhitu": SimpleNamespace(
            get_quote=lambda *a, **kw: Quote(symbol="000001.SH", sec_type="index", price=quote_price, source="fixture"),
            get_history=lambda *a, **kw: [close] if zhitu_bars is None else zhitu_bars,
            get_orderbook=lambda *a, **kw: OrderBook(symbol="688001.SH", bids=book, source="fixture"),
        ),
        "akshare": SimpleNamespace(
            search_instruments=lambda *a, **kw: default_stock if instruments is None else instruments,
            get_history=lambda *a, **kw: [close] if akshare_bars is None else akshare_bars,
        ),
    }
    monkeypatch.setattr(Settings, "resolve_zhitu_token", lambda self: "offline-fixture")
    monkeypatch.setattr(Settings, "resolve_zhitu_tokens", lambda self: ["offline-fixture"])
    monkeypatch.setattr(ProviderRouter, "get_provider", lambda self, name: providers[name])

    result = TransportApp(profile_override="full").call_tool("provider_health", {})
    assert result["success"] is True
    assert result["error"] is None
    assert "offline-fixture" not in str(result)
    return result["data"]


@pytest.mark.parametrize(
    ("inputs", "failed_name"),
    [
        ({"quote_price": None}, "zhitu_quote_index"),
        ({"quote_price": float("inf")}, "zhitu_quote_index"),
        ({"zhitu_bars": [Bar(time="2026-01-05", close=float("nan"))]}, "zhitu_history_index"),
        ({"book_levels": []}, "zhitu_orderbook_star"),
        ({"book_levels": [OrderBookLevel(price=0, volume=0)]}, "zhitu_orderbook_star"),
        ({"instruments": [Instrument(symbol="000002.SZ", sec_type="stock")]}, "akshare_search_stock"),
        ({"akshare_bars": []}, "akshare_history_stock"),
    ],
    ids=["missing-quote", "infinite-quote", "nan-close", "empty-book", "placeholder-book", "wrong-symbol", "empty-history"],
)
def test_provider_health_requires_an_observed_value(monkeypatch, inputs, failed_name):
    report = run_health_probe(monkeypatch, **inputs)
    assert report["overall"] == "degraded"
    assert [check["name"] for check in report["checks"] if check["status"] == "error"] == [failed_name]


def test_provider_health_allows_partial_observations_with_usable_prices(monkeypatch):
    report = run_health_probe(
        monkeypatch,
        zhitu_bars=[Bar(time="2026-01-05", close=None), Bar(time="2026-01-06", close=2, volume=0)],
    )
    assert report["overall"] == "ok"
    assert all(check["status"] == "ok" for check in report["checks"])
