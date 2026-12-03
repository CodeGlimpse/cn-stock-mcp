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


def test_mcp_quote_coverage_cannot_hide_a_missing_requested_symbol():
    from datetime import timedelta

    server = create_server()
    server.tools["stock_quote"].handler = lambda _request: {
        "items": [
            {"symbol": "600519.SH", "price": 10,
             "timestamp": (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()},
        ],
        "errors": [{"symbol": "000001.SZ", "error_code": "PARTIAL_RESULT"}],
        "partial_failure": True,
        "meta": {"per_symbol": [
            {"symbol": "sh600519", "resolved_symbol": "600519.SH"},
            {"symbol": "000001.SZ", "resolved_symbol": "000001.SZ"},
        ]},
    }
    result = server.call_tool("stock_quote", {"symbols": ["sh600519", "000001.SZ"]})
    freshness = result["meta"]["freshness"]
    assert freshness["coverage"] == "mixed"
    assert freshness["availability"] == {"requested": 2, "returned": 1, "missing": 1}
    assert [(row["symbol"], row["present"], row["state"]) for row in freshness["per_item"]] == [
        ("600519.SH", True, "fresh"), ("000001.SZ", False, "unknown"),
    ]
    assert freshness["per_item"][0]["requested_symbol"] == "sh600519"
    assert "missing_quotes" in result["meta"]["data_quality"]["flags"]
    assert "freshness_unknown" not in result["meta"]["data_quality"]["flags"]


def test_mcp_quote_distinguishes_missing_from_a_returned_row_without_timestamp():
    server = create_server()
    server.tools["stock_quote"].handler = lambda _request: {
        "items": [{"symbol": "600519.SH", "price": 10, "timestamp": None}],
        "errors": [{"symbol": "000001.SZ", "error_code": "PARTIAL_RESULT"}],
        "partial_failure": True,
    }
    result = server.call_tool("stock_quote", {"symbols": ["600519.SH", "000001.SZ"]})
    freshness = result["meta"]["freshness"]
    assert freshness["coverage"] == "unknown"
    assert freshness["counts"]["unknown"] == 2
    assert [row["present"] for row in freshness["per_item"]] == [True, False]
    assert {"missing_quotes", "freshness_unknown"} <= set(result["meta"]["data_quality"]["flags"])


def test_a_failed_alias_does_not_consume_another_alias_success():
    from datetime import timedelta

    payload = {
        "items": [{"symbol": "600519.SH", "timestamp": (NOW - timedelta(seconds=4)).isoformat()}],
        "errors": [{"symbol": "sh600519", "error_code": "PARTIAL_RESULT"}],
        "meta": {"per_symbol": [
            {"symbol": "sh600519", "resolved_symbol": "600519.SH"},
            {"symbol": "600519.SH", "resolved_symbol": "600519.SH"},
        ]},
    }
    result = build_quote_freshness(payload, NOW, requested_symbols=["sh600519", "600519.SH"])
    assert result["coverage"] == "mixed"
    assert [(row["requested_symbol"], row["present"]) for row in result["per_item"]] == [
        ("sh600519", False), ("600519.SH", True),
    ]


def test_all_missing_is_not_confused_with_unknown_timestamps():
    payload = {"items": []}
    freshness = build_quote_freshness(payload, NOW, requested_symbols=["600519.SH"])
    assert freshness["availability"] == {"requested": 1, "returned": 0, "missing": 1}
    assert freshness["as_of"] is None
    quality = build_data_quality(payload, freshness)
    assert "missing_quotes" in quality["flags"]
    assert "freshness_unknown" not in quality["flags"]


def test_future_quote_is_unknown_even_within_generic_clock_skew():
    payload = {"items": [
        {"symbol": "600519.SH", "timestamp": "2026-09-08T14:46:30+08:00"},
        {"symbol": "000001.SZ", "timestamp": "2026-09-08T14:45:00+08:00"},
    ]}
    freshness = build_quote_freshness(payload, NOW, max_quote_age_seconds=1)
    assert freshness["coverage"] == "mixed"
    assert freshness["counts"] == {"fresh": 1, "stale": 0, "unknown": 1}
    assert freshness["latest_as_of"] == "2026-09-08T06:45:00Z"
    future, boundary = freshness["per_item"]
    assert future["present"] is True
    assert future["as_of"] is None and future["age_seconds"] is None
    assert future["warnings"] == ["source_time_in_future"]
    assert boundary["state"] == "fresh" and boundary["age_seconds"] == 0
