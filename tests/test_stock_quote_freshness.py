from datetime import datetime, timezone

from cn_stock_mcp.app.services.data_freshness import build_quote_freshness
from cn_stock_mcp.app.services.data_quality import build_data_quality
from cn_stock_mcp.server.mcp_server import create_server


NOW = datetime(2026, 9, 8, 6, 45, tzinfo=timezone.utc)


def test_fresh_and_stale_quotes_do_not_rate_high():
    payload = {"items": [
        {"symbol": "600519.SH", "price": 10, "timestamp": "2026-09-03T14:42:00+08:00"},
        {"symbol": "000001.SZ", "price": 20, "timestamp": "2026-09-08T14:45:00+08:00"},
    ]}
    freshness = build_quote_freshness(payload, NOW)
    assert freshness["coverage"] == "mixed"
    assert freshness["counts"] == {"fresh": 1, "stale": 1, "unknown": 0}
    assert freshness["as_of"] == freshness["oldest_as_of"] == "2026-09-03T06:42:00Z"
    assert freshness["latest_as_of"] == "2026-09-08T06:45:00Z"
    assert [item["state"] for item in freshness["per_item"]] == ["stale", "fresh"]
    quality = build_data_quality(payload, freshness)
    assert quality["label"] != "high"
    assert "stale_quotes" in quality["flags"]
    assert "stale_cache" not in quality["flags"]


def test_quote_freshness_cannot_invent_realtime_from_dates_or_unrelated_timestamps():
    payload = {
        "items": [
            {"symbol": "600519.SH", "price": 10, "timestamp": None},
            {"symbol": "000001.SZ", "price": 20, "timestamp": "2026-09-08"},
        ],
        "meta": {"source_timestamp": "2026-09-08T14:45:00+08:00"},
    }
    freshness = build_quote_freshness(payload, NOW)
    assert freshness["status"] == freshness["coverage"] == "unknown"
    assert freshness["as_of"] is None
    assert freshness["counts"]["unknown"] == 2
    assert build_data_quality(payload, freshness)["label"] != "high"


def test_mcp_quote_envelope_exposes_row_coverage_with_fake_handler():
    server = create_server()
    tool = server.tools["stock_quote"]
    tool.handler = lambda request: {"items": [
        {"symbol": request.symbols[0], "price": 10, "timestamp": "2026-09-03T06:42:00Z"},
        {"symbol": request.symbols[1], "price": 20, "timestamp": None},
    ]}
    result = server.call_tool("stock_quote", {"symbols": ["600519.SH", "000001.SZ"]})
    freshness = result["meta"]["freshness"]
    assert freshness["coverage"] == "mixed"
    assert freshness["counts"] == {"fresh": 0, "stale": 1, "unknown": 1}
    assert "freshness_unknown" in result["meta"]["data_quality"]["flags"]
