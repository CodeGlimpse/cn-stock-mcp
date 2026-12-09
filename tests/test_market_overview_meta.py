import pytest

from cn_stock_mcp.app.usecases.market_overview import MarketOverviewUseCase
from cn_stock_mcp.providers.errors import ProviderError


class _Provider:
    def __init__(self, name: str, should_fail: bool, indices=None):
        self.name = name
        self.should_fail = should_fail
        self.indices = indices if indices is not None else []

    def get_market_overview(self, market):
        if self.should_fail:
            from cn_stock_mcp.providers.errors import ProviderError

            raise ProviderError("PROVIDER_UNAVAILABLE", "overview failed", retryable=True)
        return {"market": market, "indices": self.indices, "source": self.name}


class _Router:
    def __init__(self, *, zhitu_fail=True, zhitu_indices=None, akshare_fail=False, akshare_indices=None):
        if akshare_indices is None:
            akshare_indices = [{"symbol": "000001.SH", "value": 3000.0}]
        self.providers = {
            "zhitu": _Provider("zhitu", should_fail=zhitu_fail, indices=zhitu_indices),
            "akshare": _Provider("akshare", should_fail=akshare_fail, indices=akshare_indices),
        }

    def choose_provider(self, **kwargs):
        from cn_stock_mcp.app.services.provider_types import ProviderSelection

        return ProviderSelection(primary="zhitu", fallback=["akshare"])

    def get_provider(self, name: str):
        return self.providers[name]


def test_market_overview_response_contains_meta_and_source():
    uc = MarketOverviewUseCase()
    uc.router = _Router()

    req = type("Req", (), {"market": "CN", "provider": "mixed"})()
    result = uc.execute(req)

    assert result["source"] == "akshare"
    assert result["meta"]["used_fallback"] is True


def test_market_overview_falls_back_when_primary_returns_empty():
    uc = MarketOverviewUseCase()
    uc.router = _Router(
        zhitu_indices=[],
        akshare_indices=[{"symbol": "000001.SH", "value": 3000.0}],
    )

    req = type("Req", (), {"market": "CN-P1-empty-fallback", "provider": "mixed"})()
    result = uc.execute(req)

    assert result["source"] == "akshare"
    assert result["indices"] == [{"symbol": "000001.SH", "value": 3000.0}]
    assert result["meta"]["attempted"] == ["zhitu", "akshare"]
    assert result["meta"]["used_fallback"] is True


def test_market_overview_raises_when_all_providers_return_empty():
    uc = MarketOverviewUseCase()
    uc.router = _Router(zhitu_indices=[], akshare_indices=[])

    req = type("Req", (), {"market": "CN-P1-all-empty", "provider": "mixed"})()

    with pytest.raises(ProviderError, match="no index data"):
        uc.execute(req)


def test_market_overview_uses_real_akshare_fallback_on_zhitu_outage(monkeypatch):
    from types import SimpleNamespace
    from pandas import DataFrame
    from cn_stock_mcp.app.services.cache_service import CacheService
    from cn_stock_mcp.providers.akshare_provider import AKShareProvider

    calls = []

    def index_spot(*, symbol):
        calls.append(symbol)
        return DataFrame([
            {"代码": "000001", "名称": "不是上证指数", "最新价": 999},
            {"代码": "000001", "名称": "上证指数", "最新价": 3200, "涨跌幅": 0},
            {"代码": "399001", "名称": "深证成指", "最新价": 10500, "成交额": 0},
            {"代码": "399006", "名称": "创业板指", "最新价": float("nan")},
            {"代码": "899050", "名称": "北证50", "最新价": 1100},
        ])

    monkeypatch.setattr(AKShareProvider, "_require_ak", lambda _: SimpleNamespace(index_zh_spot_em=index_spot))
    uc = MarketOverviewUseCase()
    uc.overview_cache = CacheService(maxsize=16, ttl=30)
    uc.router = _Router()
    uc.router.providers["akshare"] = AKShareProvider()
    result = uc.execute(SimpleNamespace(market="CN", provider="mixed"))
    assert calls == ["沪深重要指数"]
    assert result["source"] == "akshare" and result["meta"]["used_fallback"]
    quotes = result["indices"]
    assert [(q.symbol, q.price) for q in quotes] == [
        ("000001.SH", 3200), ("399001.SZ", 10500), ("899050.BJ", 1100),
    ]
    assert quotes[0].change_percent == 0 and quotes[1].turnover == 0
    assert all(q.timestamp is None for q in quotes)
    assert result["source_timestamp_status"] == "unavailable"

    from cn_stock_mcp.app.usecases.market_brief import MarketBriefUseCase
    from cn_stock_mcp.server.schemas import MarketBriefRequest

    brief = MarketBriefUseCase()
    brief.router = uc.router
    with pytest.raises(ProviderError, match="no index data"):
        brief.execute(MarketBriefRequest(include_pools=False))


def test_market_overview_cache_respects_effective_provider_order(monkeypatch):
    from cn_stock_mcp.app.services.provider_types import ProviderSelection
    from cn_stock_mcp.server.schemas import MarketOverviewRequest

    monkeypatch.setattr(MarketOverviewUseCase, "_shared_overview_cache", None)
    use_case = MarketOverviewUseCase()
    router = _Router(zhitu_fail=False, zhitu_indices=[{"symbol":"000001.SH", "value": 1000}])
    use_case.router = router
    calls = []
    strict = False

    def select(*, preferred, **_):
        primary = preferred or "zhitu"
        return ProviderSelection(primary=primary, fallback=[] if strict else ["akshare" if primary == "zhitu" else "zhitu"])

    router.choose_provider = select
    for name, provider in router.providers.items():
        original = provider.get_market_overview
        provider.get_market_overview = lambda market, wrapped=original, source=name: (calls.append(source), wrapped(market))[1]

    def run(provider):
        return use_case.execute(MarketOverviewRequest(provider=provider))

    assert run("mixed")["source"] == "zhitu"
    assert run("akshare")["source"] == "akshare"
    assert run("mixed")["source"] == "zhitu"
    assert run("akshare")["meta"]["selected_primary"] == "akshare"
    assert calls == ["zhitu", "akshare"]

    strict = True
    final = run("akshare")
    assert final["meta"]["selected_fallback"] == [] and final["source"] == "akshare"
    assert calls == ["zhitu", "akshare", "akshare"]


def _call_market_overview_in_fixed_clock(monkeypatch, indices):
    from datetime import datetime, timezone

    from cn_stock_mcp.app.services import data_freshness
    from cn_stock_mcp.server.mcp_server import MCPServerStub, MCPTool
    from cn_stock_mcp.server.schemas import MarketOverviewRequest

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2025, 12, 31, 6, 30, tzinfo=timezone.utc)

    monkeypatch.setattr(data_freshness, "datetime", Clock)
    server = MCPServerStub(name="fixture", version="0")
    server.register_tool(MCPTool(
        name="market_overview", description="fixture", input_model=MarketOverviewRequest,
        handler=lambda _: {"indices": indices},
    ))
    result = server.call_tool("market_overview", {})
    assert result["success"]
    return result["meta"]


def test_market_overview_outer_freshness_keeps_latest_and_counts_mixed_returned_indices(monkeypatch):
    from cn_stock_mcp.app.models.quote import Quote

    quotes = [
        Quote(symbol="000001.SH", sec_type="index", price=1000, change_percent=0,
              timestamp="2025-12-31T14:29:50+08:00", source="zhitu"),
        Quote(symbol="399001.SZ", sec_type="index", price=1000,
              timestamp="2025-12-30T14:29:50+08:00", source="zhitu"),
        Quote(symbol="399006.SZ", sec_type="index", price=1000, source="zhitu"),
    ]
    meta = _call_market_overview_in_fixed_clock(monkeypatch, quotes)
    freshness = meta["freshness"]
    assert freshness["as_of"] == "2025-12-31T06:29:50Z"
    assert freshness["age_seconds"] == 10
    quality = meta["data_quality"]
    assert set(quality["flags"]) == {"stale_quotes", "freshness_unknown"}
    assert quality["factors"]["missing_quote_count"] == 0 and quality["score"] == 50
    assert freshness["latest_as_of"] == freshness["as_of"]
    assert freshness["oldest_as_of"] == "2025-12-30T06:29:50Z"
    assert freshness["coverage"] == "mixed" and freshness["coverage_scope"] == "returned_indices"
    assert "availability" not in freshness
    assert freshness["counts"] == {"fresh": 1, "stale": 1, "unknown": 1}
    assert [(item["symbol"], item["state"], item["observed_at"]) for item in freshness["per_item"]] == [
        ("000001.SH", "fresh", freshness["observed_at"]),
        ("399001.SZ", "stale", freshness["observed_at"]),
        ("399006.SZ", "unknown", freshness["observed_at"]),
    ]


def test_market_overview_date_only_keeps_generic_as_of_without_inventing_quote_clock(monkeypatch):
    meta = _call_market_overview_in_fixed_clock(monkeypatch, [
        {"symbol": "000001.SH", "timestamp": "2025-12-30"},
        {"symbol": "399001.SZ", "timestamp": "2025-12-31"},
    ])
    result = meta["freshness"]
    assert (result["as_of"], result["basis"], result["status"]) == ("2025-12-31", "source_date", "dated")
    assert result.get("coverage") == "unknown"
    assert result["counts"] == {"fresh": 0, "stale": 0, "unknown": 2}
    assert result["oldest_as_of"] is None and result["latest_as_of"] is None
    assert [(row["as_of"], row["state"]) for row in result["per_item"]] == [
        ("2025-12-30", "unknown"), ("2025-12-31", "unknown")
    ]
