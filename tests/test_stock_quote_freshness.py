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


def test_quote_age_window_has_inclusive_boundary_and_does_not_fill_unknown():
    payload = {"items": [
        {"symbol": "600519.SH", "timestamp": "2026-09-08T06:44:00Z"},
        {"symbol": "000001.SZ", "timestamp": "2026-09-08T06:43:59Z"},
        {"symbol": "601318.SH", "timestamp": None},
    ]}
    default = build_quote_freshness(payload, NOW)
    assert default["max_quote_age_seconds"] == 60
    assert [row["state"] for row in default["per_item"]] == ["fresh", "stale", "unknown"]
    widened = build_quote_freshness(payload, NOW, max_quote_age_seconds=604800)
    assert widened["max_quote_age_seconds"] == 604800
    assert [row["state"] for row in widened["per_item"]] == ["fresh", "fresh", "unknown"]
    assert widened["coverage"] == "mixed"
    assert "freshness_unknown" in build_data_quality(payload, widened)["flags"]


def test_mcp_quote_age_window_validation_and_metadata():
    from datetime import timedelta

    server = create_server()
    tool = server.tools["stock_quote"]
    source_time = (datetime.now(timezone.utc) - timedelta(minutes=2)).isoformat()
    tool.handler = lambda request: {"items": [
        {"symbol": request.symbols[0], "price": 10, "timestamp": source_time},
    ]}
    input_schema = tool.input_model.model_json_schema()["properties"]["max_quote_age_seconds"]
    assert (input_schema["minimum"], input_schema["maximum"], input_schema["default"]) == (1, 604800, 60)
    payload = {"symbols": ["600519.SH"]}
    default = server.call_tool("stock_quote", payload)
    wider = server.call_tool("stock_quote", {**payload, "max_quote_age_seconds": 180})
    assert default["meta"]["freshness"]["coverage"] == "stale"
    assert wider["meta"]["freshness"]["coverage"] == "fresh"
    assert wider["meta"]["freshness"]["max_quote_age_seconds"] == 180
    assert "stale_quotes" not in wider["meta"]["data_quality"]["flags"]
    assert "aged_data" not in wider["meta"]["data_quality"]["flags"]
    for invalid in (-1, 0, 604801, True, "180", 1.5):
        response = server.call_tool("stock_quote", {**payload, "max_quote_age_seconds": invalid})
        assert response["error"]["error_code"] == "INVALID_ARGUMENT"
