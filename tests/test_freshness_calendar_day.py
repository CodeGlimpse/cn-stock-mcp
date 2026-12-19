from datetime import datetime, timezone

import pytest
from pydantic import BaseModel

from cn_stock_mcp.app.services.data_freshness import build_data_freshness
from cn_stock_mcp.server.mcp_server import MCPServerStub, MCPTool


@pytest.mark.parametrize(
    "payload",
    [
        {"items": [{"trade_date": "2026-09-09"}]},
        {"meta": {"source_date": "20260909"}},
        {"meta": {"source_timestamp": "2026/09/09"}},
    ],
)
def test_tomorrow_shanghai_is_not_a_valid_provider_observation_date(payload):
    observed = datetime(2026, 9, 8, 15, 59, tzinfo=timezone.utc)
    result = build_data_freshness(payload, observed)
    assert result["status"] == result["basis"] == "unknown"
    assert result["as_of"] is None
    assert result["age_seconds"] is None
    assert result["warnings"] == ["source_time_in_future"]


def test_rollover_uses_shanghai_calendar_and_keeps_the_latest_valid_date():
    rows = {"items": [{"trade_date": "2026-09-08"}, {"trade_date": "2026-09-09"}]}
    before = build_data_freshness(rows, datetime(2026, 9, 8, 15, 59, tzinfo=timezone.utc))
    after = build_data_freshness(rows, datetime(2026, 9, 8, 16, 1, tzinfo=timezone.utc))
    assert before["as_of"] == "2026-09-08"
    assert before["warnings"] == ["source_time_in_future"]
    assert after["as_of"] == "2026-09-09"
    assert after["warnings"] == []


def test_exact_timestamp_clock_skew_behavior_is_unchanged_across_midnight():
    observed = datetime(2026, 9, 8, 15, 59, tzinfo=timezone.utc)
    allowed = build_data_freshness({"timestamp": "2026-09-09T00:02:00+08:00"}, observed)
    rejected = build_data_freshness({"timestamp": "2026-09-09T00:05:00+08:00"}, observed)
    assert allowed["as_of"] == "2026-09-08T16:02:00Z"
    assert allowed["status"] == "realtime"
    assert allowed["age_seconds"] == 0
    assert rejected["status"] == "unknown"
    assert rejected["warnings"] == ["source_time_in_future"]


def test_calendar_schedule_remains_in_success_payload_but_not_freshness(monkeypatch):
    observed = datetime(2026, 9, 8, 15, 59, tzinfo=timezone.utc)
    monkeypatch.setattr(
        "cn_stock_mcp.server.mcp_server.build_data_freshness",
        lambda payload: build_data_freshness(payload, observed),
    )

    class EmptyRequest(BaseModel):
        pass

    data = {"date": "2026-09-09", "is_trading_day": False}
    server = MCPServerStub(name="fixture", version="1")
    server.register_tool(
        MCPTool(name="trading_calendar", description="", input_model=EmptyRequest, handler=lambda _: data)
    )
    reply = server.call_tool("trading_calendar", {})
    assert reply["success"] is True
    assert reply["data"] == data
    freshness = reply["meta"]["freshness"]
    assert freshness["as_of"] is None
    assert freshness["warnings"] == ["source_time_in_future"]


def test_unrepresentable_shanghai_date_does_not_hide_other_evidence():
    payload = {"items": [
        {"trade_date": "9999-12-31T23:59:59+00:00"},
        {"trade_date": "2026-09-08"},
    ]}
    observed = datetime(2026, 9, 8, 15, 59, tzinfo=timezone.utc)
    result = build_data_freshness(payload, observed)
    assert result["status"] == "dated"
    assert result["as_of"] == "2026-09-08"
    assert result["warnings"] == ["source_time_in_future"]
