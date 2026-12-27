"""Tests for usecase-level caching in stock_quote, market_overview, technical_indicator, orderbook, market_pool."""
from unittest.mock import MagicMock, patch

from cn_stock_mcp.app.usecases.stock_quote import StockQuoteUseCase
from cn_stock_mcp.app.usecases.market_overview import MarketOverviewUseCase
from cn_stock_mcp.app.usecases.technical_indicator import TechnicalIndicatorUseCase
from cn_stock_mcp.app.usecases.stock_orderbook import OrderbookUseCase
from cn_stock_mcp.app.usecases.market_pool import MarketPoolUseCase


def _make_quote_request(**overrides):
    from cn_stock_mcp.server.schemas import StockQuoteRequest
    defaults = {"symbols": ["600519.SH"], "sec_type": "stock"}
    defaults.update(overrides)
    return StockQuoteRequest(**defaults)


def _make_overview_request(**overrides):
    from cn_stock_mcp.server.schemas import MarketOverviewRequest
    defaults = {"market": "CN"}
    defaults.update(overrides)
    return MarketOverviewRequest(**defaults)


def _make_indicator_request(**overrides):
    from cn_stock_mcp.server.schemas import TechnicalIndicatorRequest
    defaults = {"symbol": "000001.SH", "interval": "1d", "indicator": "macd", "sec_type": "index"}
    defaults.update(overrides)
    return TechnicalIndicatorRequest(**defaults)


def _make_orderbook_request(**overrides):
    from cn_stock_mcp.server.schemas import StockOrderbookRequest
    defaults = {"symbol": "600519.SH", "sec_type": "stock"}
    defaults.update(overrides)
    return StockOrderbookRequest(**defaults)


def _make_pool_request(**overrides):
    from cn_stock_mcp.server.schemas import MarketPoolRequest
    defaults = {"pool_type": "limit_up", "trade_date": "2026-05-06"}
    defaults.update(overrides)
    return MarketPoolRequest(**defaults)


# --- stock_quote cache ---

def _isolated_quote_usecase(monkeypatch):
    from cn_stock_mcp.app.services.cache_service import CacheService
    from cn_stock_mcp.app.services.provider_types import ProviderSelection

    monkeypatch.setattr(StockQuoteUseCase, "_shared_quote_cache", CacheService())
    uc = StockQuoteUseCase()
    providers = {"zhitu": MagicMock(), "akshare": MagicMock()}
    for name, provider in providers.items():
        provider.get_quote.return_value = {"symbol": "600519.SH", "price": 1800.0, "source": name}
    uc.router = MagicMock()
    uc.router.get_provider.side_effect = providers.__getitem__
    uc.router.choose_provider.side_effect = lambda **kwargs: ProviderSelection(
        primary=kwargs.get("preferred") or "zhitu",
        fallback=["akshare"] if not kwargs.get("preferred") else [],
    )
    uc.router.filter_selection.side_effect = lambda selection: selection
    return uc, providers


def test_stock_quote_uses_cache_on_second_call(monkeypatch):
    uc, providers = _isolated_quote_usecase(monkeypatch)
    request = _make_quote_request()

    first = uc.execute(request)
    second = uc.execute(request)
    assert first["meta"]["per_symbol"][0]["cache_hit"] is False
    assert second["items"] == first["items"]
    assert second["meta"]["cache_hit"] is True
    assert second["meta"]["per_symbol"][0]["provider_used"] == "zhitu"
    assert second["meta"]["per_symbol"][0]["attempted"] == []
    providers["zhitu"].get_quote.assert_called_once()


def test_stock_quote_cache_isolated_by_explicit_provider(monkeypatch):
    uc, providers = _isolated_quote_usecase(monkeypatch)
    uc.execute(_make_quote_request(provider="zhitu"))
    second = uc.execute(_make_quote_request(provider="akshare"))
    assert second["items"][0]["source"] == "akshare"
    assert second["meta"]["per_symbol"][0]["provider_used"] == "akshare"
    assert second["meta"]["cache_hit"] is False
    providers["akshare"].get_quote.assert_called_once()


def test_stock_quote_fields_projection_keeps_source_and_timestamp(monkeypatch):
    uc, providers = _isolated_quote_usecase(monkeypatch)
    providers["zhitu"].get_quote.return_value.update(
        timestamp="2026-09-03T14:42:00+08:00", high=2000.0
    )
    item = uc.execute(_make_quote_request(fields=["price"]))["items"][0]
    assert item == {
        "symbol": "600519.SH",
        "source": "zhitu",
        "timestamp": "2026-09-03T14:42:00+08:00",
        "price": 1800.0,
    }


def test_stock_quote_does_not_reuse_fallback_cache_for_primary_only_request(monkeypatch):
    from cn_stock_mcp.providers.errors import ProviderError

    uc, providers = _isolated_quote_usecase(monkeypatch)
    providers["zhitu"].get_quote.side_effect = ProviderError("PROVIDER_TIMEOUT", "sample", retryable=True)
    first = uc.execute(_make_quote_request())
    cached = uc.execute(_make_quote_request(provider_preference=["zhitu", "akshare"]))
    strict = uc.execute(_make_quote_request(provider_preference=["zhitu"]))
    assert first["items"][0]["source"] == "akshare"
    assert cached["meta"]["cache_hit"] is True
    assert cached["meta"]["per_symbol"][0]["used_fallback"] is True
    assert cached["meta"]["per_symbol"][0]["final_provider"] == "akshare"
    assert strict["items"] == []
    assert strict["meta"]["cache_hit"] is False


# --- market_overview cache ---

def test_market_overview_uses_cache_on_second_call():
    uc = MarketOverviewUseCase()
    fake_overview = {"market": "CN", "indices": [], "source": "zhitu", "meta": {}}
    uc.overview_cache.set("overview:CN", fake_overview)

    req = _make_overview_request()
    result = uc.execute(req)
    assert result == fake_overview


# --- technical_indicator cache ---

def test_technical_indicator_uses_cache_on_second_call(monkeypatch):
    from cn_stock_mcp.app.services.cache_service import CacheService
    from cn_stock_mcp.app.services.provider_types import ProviderSelection

    monkeypatch.setattr(TechnicalIndicatorUseCase, "_shared_indicator_cache", CacheService())
    uc = TechnicalIndicatorUseCase()
    provider = MagicMock()
    provider.get_indicator.return_value = {
        "symbol": "000001.SH", "interval": "1d", "indicator": "macd",
        "items": [{"time": "2026-05-01", "values": {"macd": 1}}],
    }
    uc.router = MagicMock()
    uc.router.choose_provider.return_value = ProviderSelection(primary="zhitu", fallback=["akshare"])
    uc.router.get_provider.return_value = provider

    req = _make_indicator_request()
    first = uc.execute(req)
    second = uc.execute(req)
    assert first == second
    assert first["items"] == [{"time": "2026-05-01", "values": {"macd": 1}}]
    # Provider policy is still resolved on a cache hit; no receipt is refetched.
    assert uc.router.choose_provider.call_count == 2
    provider.get_indicator.assert_called_once()


# --- orderbook cache ---

def test_orderbook_uses_cache_on_second_call():
    uc = OrderbookUseCase()
    fake_payload = {"symbol": "600519.SH", "bids": [], "asks": [], "meta": {}, "source": "zhitu"}
    uc.orderbook_cache.set("orderbook:600519.SH:stock", fake_payload)

    req = _make_orderbook_request()
    result = uc.execute(req)
    assert result == fake_payload


# --- market_pool cache ---

def test_market_pool_uses_cache_on_second_call():
    uc = MarketPoolUseCase()
    fake_result = {
        "pool_type": "limit_up",
        "trade_date": "2026-05-06",
        "requested_trade_date": "2026-05-06",
        "items": [{"symbol": "000001.SZ"}],
        "count": 1,
        "source": "zhitu",
        "meta": {"calendar": {}},
    }
    uc.pool_cache.set("pool:limit_up:2026-05-06", fake_result)

    req = _make_pool_request()
    result = uc.execute(req)
    assert result["items"] == [{"symbol": "000001.SZ"}]
    assert result["source"] == "zhitu"


def test_market_pool_explicit_date_cache_hit_skips_calendar_lookup(monkeypatch):
    uc = MarketPoolUseCase()
    fake_result = {
        "pool_type": "limit_up",
        "trade_date": "2026-05-06",
        "requested_trade_date": "2026-05-06",
        "items": [{"symbol": "000001.SZ"}],
        "count": 1,
        "source": "zhitu",
        "meta": {"calendar": {}},
    }
    uc.pool_cache.set("pool:limit_up:2026-05-06", fake_result)

    def fail_if_calendar_is_called(_):
        raise AssertionError("calendar lookup should not run on an explicit cache hit")

    monkeypatch.setattr(uc, "_resolve_effective_trade_date", fail_if_calendar_is_called)

    result = uc.execute(_make_pool_request(limit=1))

    assert result["items"] == [{"symbol": "000001.SZ"}]
