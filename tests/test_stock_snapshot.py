from cn_stock_mcp.app.usecases.stock_snapshot import StockSnapshotUseCase
from cn_stock_mcp.server.schemas import StockSnapshotRequest


class _Resolver:
    def resolve(self, symbol, sec_type):
        return type("Resolved", (), {"symbol": symbol, "sec_type": sec_type})()


class _Quotes:
    def execute(self, request):
        return {
            "items": [{"symbol": request.symbols[0], "price": 100.0, "source": "fake"}],
            "errors": [],
        }


class _History:
    def execute(self, request):
        return {"items": [{"time": "2026-08-14", "close": 99.0}], "count": 1, "source": "fake", "meta": {}}


class _Financial:
    def execute(self, request):
        return {"snapshot": {"report_date": "2026-06-30", "net_profit": 10.0}, "history": [], "summary": "ok", "source": "fake"}


class _Profile:
    def execute(self, request):
        return {
            "valuation": {"price": 100.0, "pe": 12.0, "source": "fake"},
            "dividends": [{"announce_date": "2026-04-01"}],
            "unlocks": [],
            "quarter_profits": [{"period": "2026-06-30"}],
            "unlock_risk": {"has_future_unlock": False},
        }


def test_stock_snapshot_composes_bounded_sections():
    uc = StockSnapshotUseCase()
    uc.resolver = _Resolver()
    uc.quote = _Quotes()
    uc.history = _History()
    uc.financial = _Financial()
    uc.profile = _Profile()

    result = uc.execute(StockSnapshotRequest(symbols=["600519.SH"], max_total_timeout_seconds=5))

    assert result["partial_failure"] is False
    assert result["reviewed_count"] == 1
    assert result["items"][0]["quote"]["price"] == 100.0
    assert result["items"][0]["history"]["count"] == 1
    assert result["items"][0]["financial"]["snapshot"]["net_profit"] == 10.0
    assert result["items"][0]["valuation"]["pe"] == 12.0
    assert result["items"][0]["events"]["quarter_profits"]
    assert result["items"][0]["risk"]["risk_tags"] == []
    assert result["meta"]["cancellation"] == "best_effort"
    assert result["meta"]["background_requests_may_continue"] is False
    assert result["meta"]["transaction_support"] is False


def test_stock_snapshot_exposes_section_failure_without_dropping_other_sections():
    class _BrokenFinancial(_Financial):
        def execute(self, request):
            raise RuntimeError("financial unavailable")

    uc = StockSnapshotUseCase()
    uc.resolver = _Resolver()
    uc.quote = _Quotes()
    uc.history = _History()
    uc.financial = _BrokenFinancial()
    uc.profile = _Profile()

    result = uc.execute(StockSnapshotRequest(symbols=["600519.SH"], include=["quote", "financial"], max_total_timeout_seconds=5))

    assert result["partial_failure"] is True
    assert result["items"][0]["quote"]["price"] == 100.0
    assert result["items"][0]["financial"] is None
    assert result["errors"][0]["section"] == "financial"
    assert "600519.SH.financial" in result["meta"]["missing_fields"]


def test_snapshot_keeps_quote_evidence_separate_from_other_sections():
    from datetime import datetime, timezone

    from cn_stock_mcp.server.mcp_server import create_server

    class _MixedQuotes:
        def execute(self, request):
            return {
                "items": [
                    {"symbol": request.symbols[0], "price": 100.0, "source": "akshare",
                     "timestamp": "2000-01-01T06:42:00Z"},
                    {"symbol": request.symbols[1], "price": 10.0, "source": "zhitu", "timestamp": None},
                ],
                "meta": {"per_symbol": [
                    {"symbol": request.symbols[0], "provider_used": "akshare",
                     "selected_primary": "zhitu", "cache_hit": True, "used_fallback": True},
                    {"symbol": request.symbols[1], "provider_used": "zhitu", "used_fallback": False,
                     "missing_fields": ["timestamp", "prev_close"]},
                ]},
            }

    class _CurrentHistory:
        def execute(self, request):
            stamp = datetime.now(timezone.utc).isoformat()
            return {"items": [{"timestamp": stamp, "close": 99.0}], "count": 1, "source": "fake"}

    uc = StockSnapshotUseCase()
    uc.resolver = _Resolver()
    uc.quote = _MixedQuotes()
    uc.history = _CurrentHistory()
    server = create_server()
    server.tools["stock_snapshot"].handler = uc.execute
    a, b = "600519.SH", "000001.SZ"
    result = server.call_tool("stock_snapshot", {"symbols": [a, b], "include": ["quote", "history"]})
    assert result["success"] is True
    meta = result["data"]["meta"]
    assert result["data"]["partial_failure"] is False
    assert meta["quote_freshness"]["coverage"] == "mixed"
    assert meta["quote_freshness"]["counts"] == {"fresh": 0, "stale": 1, "unknown": 1}
    assert meta["section_freshness"][a]["quote"]["state"] == "stale"
    assert meta["section_freshness"][b]["quote"]["state"] == "unknown"
    assert meta["section_freshness"][a]["history"]["age_seconds"] < 60
    assert result["meta"]["freshness"]["age_seconds"] < 60
    assert meta["quote_provenance"][a]["provider_used"] == "akshare"
    assert meta["quote_provenance"][a]["selected_primary"] == "zhitu"
    assert meta["quote_provenance"][a]["cache_hit"] is True
    assert meta["quote_provenance"][a]["used_fallback"] is True
    assert meta["quote_provenance"][b]["missing_fields"] == ["timestamp", "prev_close"]
    assert f"{b}.quote.timestamp" in meta["missing_fields"]
    assert all(flag in result["meta"]["data_quality"]["flags"] for flag in (
        "stale_quotes", "freshness_unknown", "provider_fallback", "missing_fields",
    ))
    assert result["meta"]["data_quality"]["label"] != "high"


def test_missing_quote_counts_as_unknown_without_inventing_provider():
    uc = StockSnapshotUseCase()
    uc.resolver = _Resolver()
    uc.quote = _Quotes()
    a, b = "600519.SH", "000001.SZ"
    result = uc.execute(StockSnapshotRequest(symbols=[a, b], include=["quote"]))
    meta = result["meta"]
    assert result["partial_failure"] is True
    assert meta["quote_freshness"]["counts"] == {"fresh": 0, "stale": 0, "unknown": 2}
    assert meta["section_coverage"][b]["quote"] == {"present": False}
    assert meta["section_freshness"][b]["quote"]["state"] == "unknown"
    assert b not in meta["quote_provenance"]


def test_history_only_snapshot_does_not_claim_quote_coverage():
    uc = StockSnapshotUseCase()
    uc.resolver = _Resolver()
    uc.history = _History()
    result = uc.execute(StockSnapshotRequest(symbols=["600519.SH"], include=["history"]))
    assert "quote_freshness" not in result["meta"]
    assert "quote_provenance" not in result["meta"]
    assert "cache_hit" not in result["meta"]
    assert "quote" not in result["meta"]["section_freshness"]["600519.SH"]
