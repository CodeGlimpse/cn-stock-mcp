from __future__ import annotations

from copy import deepcopy
from functools import partial
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import anyio
import pytest

from scripts.verify_retail_acceptance import TOOLS, assess, main, new_report, request_for, run_cases


def envelope(tool="stock_quote"):
    item = {"symbol": "000001.SZ", "price": 10.5, "source": "akshare"}
    data = {
        "source": "akshare", "items": [item], "summary": "Fixture summary",
        "recent_trading_days": ["2026-09-03", "2026-09-04"],
        "session_context": {"session_status": "post_close"},
        "latest_bar": {"close": 10.5}, "overview": {"indices": [item]},
        "index_ranking": [item],
        "themes": [{"sector_name": "银行"}, {"sector_name": "保险"}],
    }
    if tool == "stock_snapshot":
        data["items"] = [{"quote": item, "history": {"items": [{"close": 10.5}]}}]
    return {
        "success": True, "data": data, "error": None,
        "meta": {
            "disclaimer": "Fixture disclaimer",
            "freshness": {"status": "dated", "as_of": "2026-09-04", "observed_at": "2026-09-06T01:00:00Z", "warnings": []},
            "data_quality": {"schema": "data_quality_v1", "flags": []},
        },
    }


def test_retail_plan_matches_registered_profile_and_validates_all_requests():
    from cn_stock_mcp.app.services.tool_profiles import RETAIL_V1_PREVIEW
    from cn_stock_mcp.server.schemas import (
        TradingCalendarRequest, StockSearchRequest, StockQuoteRequest, StockHistoryRequest,
        StockSnapshotRequest, StockReviewRequest, WatchlistReviewRequest, MarketBriefRequest,
        HotThemeTrackerRequest, SectorReviewRequest,
    )
    models = (TradingCalendarRequest, StockSearchRequest, StockQuoteRequest, StockHistoryRequest,
              StockSnapshotRequest, StockReviewRequest, WatchlistReviewRequest, MarketBriefRequest,
              HotThemeTrackerRequest, SectorReviewRequest)
    assert set(TOOLS) == RETAIL_V1_PREVIEW
    for tool, model in zip(TOOLS, models, strict=True):
        model.model_validate(request_for(tool, {"trade_date": "2026-09-04", "sector_name": "银行"}))
    theme = request_for("hot_theme_tracker", {"trade_date": "2026-09-04"})
    assert "sector_names" not in theme
    assert theme["sector_limit"] == 2 and theme["member_limit"] == 2
    assert theme["include_pool_snapshot"] is False


@pytest.mark.parametrize("tool", TOOLS)
def test_complete_response_records_only_evidence(tool):
    data = envelope(tool)
    data["data"]["private_debug"] = "DO_NOT_REPORT_TOKEN_OR_RAW_DATA"
    result = assess(tool, data, elapsed_ms=123)
    assert result["status"] == "PASS"
    assert result["sources"] == ["akshare"]
    assert result["as_of"] == "2026-09-04"
    assert result["latency_ms"] == 123
    assert "DO_NOT_REPORT" not in json.dumps(result)


@pytest.mark.parametrize("flag,status", [
    ("partial_failure", "PARTIAL"), ("stale_cache", "PARTIAL"),
    ("aged_data", "PARTIAL"), ("empty_records", "PARTIAL"),
    ("semantic_anomalies", "FAIL"), ("anomalous_values", "FAIL"),
])
def test_quality_problems_do_not_pass(flag, status):
    data = envelope()
    data["meta"]["data_quality"]["flags"] = [flag]
    assert assess("stock_quote", data, elapsed_ms=1)["status"] == status


def test_nested_failures_empty_sections_and_unknown_time_do_not_pass():
    data = envelope()
    data["data"]["items"][0]["errors"] = [{"error_code": "PROVIDER_TIMEOUT", "message": "secret"}]
    assert assess("stock_quote", data, elapsed_ms=1)["status"] == "PARTIAL"
    data = envelope("stock_snapshot")
    data["data"]["items"][0]["history"]["items"] = []
    assert assess("stock_snapshot", data, elapsed_ms=1)["status"] == "PARTIAL"
    data = envelope()
    data["meta"]["freshness"].update(status="unknown", as_of=None)
    assert assess("stock_quote", data, elapsed_ms=1)["status"] == "PARTIAL"
    assert assess("stock_search", data, elapsed_ms=1)["status"] == "PASS"


def test_invalid_numbers_future_times_and_error_payloads_are_safe():
    data = envelope()
    data["data"]["items"][0]["price"] = float("nan")
    assert assess("stock_quote", data, elapsed_ms=1)["reason"] == "NON_FINITE_DATA"
    data = envelope()
    data["meta"]["freshness"]["warnings"] = ["source_time_in_future"]
    assert assess("stock_quote", data, elapsed_ms=1)["status"] == "FAIL"
    for code, status in [("PROVIDER_AUTH_FAILED", "BLOCKED"), ("INVALID_ARGUMENT", "FAIL"), ("secret-token", "FAIL")]:
        result = assess("stock_quote", {"success": False, "error": {"error_code": code, "message": "secret-token"}}, elapsed_ms=1)
        assert result["status"] == status
        assert "secret-token" not in json.dumps(result)


def test_invalid_collection_shape_is_not_a_successful_sample():
    data = envelope()
    data["data"]["items"] = {"price": 10.5}
    assert assess("stock_quote", data, elapsed_ms=1)["reason"] == "INVALID_DATA_SHAPE"


class Session:
    def __init__(self, broken=None):
        self.calls = []
        self.broken = broken

    async def call_tool(self, tool, arguments):
        self.calls.append((tool, arguments))
        data = envelope(tool)
        if self.broken == tool:
            data["data"]["items"] = []
        return SimpleNamespace(structured_content=data, content=[], is_error=False)


def test_ten_calls_resolve_calendar_and_theme_without_full_tools():
    session = Session()
    report = new_report("0.2.3", 60, 60)
    anyio.run(partial(run_cases, session, report))
    assert report["status"] == "PASS"
    assert report["remaining_tools"] == []
    calls = dict(session.calls)
    assert len(calls) == 10
    assert calls["stock_review"]["trade_date"] == "2026-09-04"
    assert calls["sector_review"]["sector_name"] == "银行"
    assert report["host_acceptance"] == "NOT_RUN"


def test_partial_response_stops_and_saves_remaining_tools():
    session = Session(broken="stock_quote")
    report = new_report("0.2.3", 60, 60)
    saved = []
    anyio.run(partial(run_cases, session, report, lambda: saved.append(deepcopy(report))))
    assert report["status"] == "PARTIAL"
    assert len(session.calls) == 3
    assert report["remaining_tools"] == list(TOOLS[3:])
    assert saved[-1] == report


def test_transport_exception_never_exposes_message_and_stops():
    class BrokenSession:
        async def call_tool(self, tool, arguments):
            raise RuntimeError("https://api.example/secret-token")

    report = new_report("0.2.3", 60, 60)
    anyio.run(partial(run_cases, BrokenSession(), report))
    assert report["status"] == "FAIL"
    assert len(report["checks"]) == 1
    assert "secret-token" not in json.dumps(report)


def test_timeout_stops_without_retries():
    class StalledSession:
        async def call_tool(self, tool, arguments):
            await anyio.sleep_forever()

    report = new_report("0.2.3", 0.01, 60)
    anyio.run(partial(run_cases, StalledSession(), report))
    assert report["status"] == "BLOCKED"
    assert len(report["checks"]) == 1
    assert report["checks"][0]["reason"] == "MCP_CALL_TIMEOUT"


def test_data_older_than_selected_trading_day_requires_review():
    class OldQuoteSession(Session):
        async def call_tool(self, tool, arguments):
            response = await super().call_tool(tool, arguments)
            if tool == "stock_quote":
                response.structured_content["meta"]["freshness"]["as_of"] = "2026-09-03"
            return response

    session = OldQuoteSession()
    report = new_report("0.2.3", 60, 60)
    anyio.run(partial(run_cases, session, report))
    assert report["status"] == "PARTIAL"
    assert len(session.calls) == 3
    assert report["checks"][-1]["reason"] == "SOURCE_PRECEDES_SELECTED_TRADE_DATE"


def test_plan_does_not_read_config_or_start_server(tmp_path: Path, capsys, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("plan must not read config or start a process")

    monkeypatch.setattr(Path, "read_text", forbidden)
    monkeypatch.setattr("scripts.verify_retail_acceptance.run_live", forbidden)
    assert main(["--command", str(tmp_path / "server.exe"), "--config", str(tmp_path / "secret.json"), "--expected-version", "0.2.3"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["mode"] == "plan_only" and report["status"] == "BLOCKED"
    assert len(report["plan"]) == 10


def test_live_report_cannot_overwrite_config_or_existing_evidence(tmp_path: Path):
    config = tmp_path / "config.json"
    config.write_text("must remain unchanged", encoding="utf-8")
    with pytest.raises(SystemExit):
        main(["--command", str(tmp_path / "server.exe"), "--config", str(config), "--expected-version", "0.2.3", "--report", str(config), "--run-live"])
    assert config.read_text(encoding="utf-8") == "must remain unchanged"


def test_offline_replay_standalone_no_network_or_server(tmp_path):
    verifier = Path(__file__).resolve().parents[1] / "scripts" / "verify_retail_acceptance.py"
    guard = """
import runpy
import sys
def block_side_effects(event, args):
    if event.startswith(('socket.', 'subprocess.')) or event in {'os.system', 'os.exec'}:
        raise AssertionError(event)
    if event == 'open' and isinstance(args[0], str) and args[0].endswith(('config.json', '.env')):
        raise AssertionError('configuration access')
sys.addaudithook(block_side_effects)
sys.argv = [sys.argv[1], '--offline-replay']
runpy.run_path(sys.argv[0], run_name='__main__')
"""
    (tmp_path / "config.json").write_text("not a valid config", encoding="utf-8")
    result = subprocess.run(
        [sys.executable, "-I", "-S", "-c", guard, str(verifier)],
        cwd=tmp_path, capture_output=True, text=True, check=True, timeout=10,
    )
    assert not result.stderr
    report = json.loads(result.stdout)
    assert report == {
        "schema": "retail_acceptance_offline_replay_v1",
        "mode": "offline_synthetic_replay", "status": "PASS",
        "host_acceptance": "NOT_RUN", "provider_acceptance": "NOT_RUN",
        "checks": [
            {"case": "complete", "expected": "PASS", "observed": "PASS", "reason": "COMPLETE_SAMPLE"},
            {"case": "aged", "expected": "PARTIAL", "observed": "PARTIAL", "reason": "INCOMPLETE_OR_AGED_DATA"},
            {"case": "unknown_freshness", "expected": "PARTIAL", "observed": "PARTIAL", "reason": "UNVERIFIED_SOURCE_OR_TIME"},
            {"case": "dated_but_unknown_status", "expected": "PARTIAL", "observed": "PARTIAL", "reason": "UNVERIFIED_SOURCE_OR_TIME"},
            {"case": "dated_but_unknown_flag", "expected": "PARTIAL", "observed": "PARTIAL", "reason": "UNVERIFIED_SOURCE_OR_TIME"},
            {"case": "provider_timeout", "expected": "BLOCKED", "observed": "BLOCKED", "reason": "PROVIDER_TIMEOUT"},
        ],
    }


@pytest.mark.parametrize("extra", [["--run-live"], ["--command", "/not-used"], ["--report", "/not-written"]])
def test_offline_replay_refuses_other_options(extra):
    with pytest.raises(SystemExit) as caught:
        main(["--offline-replay", *extra])
    assert caught.value.code == 2


def test_offline_replay_exits_nonzero_if_assessor_regresses(monkeypatch, capsys):
    from scripts import verify_retail_acceptance as verifier

    monkeypatch.setattr(verifier, "assess", lambda *a, **kw: {"status": "PASS", "reason": "COMPLETE_SAMPLE"})
    assert main(["--offline-replay"]) == 1
    assert json.loads(capsys.readouterr().out)["status"] == "FAIL"


@pytest.mark.parametrize(("wire", "status", "reason"), [
    ("matching", "PASS", "COMPLETE_SAMPLE"),
    ("text_only", "PASS", "COMPLETE_SAMPLE"),
    ("contradictory", "FAIL", "MCP_RESPONSE_CHANNEL_MISMATCH"),
    ("malformed", "FAIL", "INVALID_MCP_RESPONSE"),
])
def test_wire_response_channels_must_agree_when_both_are_present(wire, status, reason):
    from mcp.types import CallToolResult, TextContent

    class WireSession(Session):
        async def call_tool(self, tool, arguments):
            response = await super().call_tool(tool, arguments)
            value = response.structured_content
            if wire == "contradictory":
                text_value = json.dumps({"success": False, "error": {"error_code": "PROVIDER_TIMEOUT",
                                                                   "message": "DO_NOT_REPORT_WIRE_PAYLOAD"}})
            elif wire == "malformed":
                text_value = "DO_NOT_REPORT_WIRE_PAYLOAD"
            else:
                text_value = json.dumps(value, ensure_ascii=False, sort_keys=True)
            return CallToolResult(content=[TextContent(type="text", text=text_value)],
                                  structuredContent=None if wire == "text_only" else value, isError=False)

    session = WireSession()
    report = new_report("0.2.3", 60, 60)
    anyio.run(partial(run_cases, session, report))
    assert report["status"] == status
    assert report["checks"][0]["reason"] == reason
    assert len(session.calls) == (10 if status == "PASS" else 1)
    assert "DO_NOT_REPORT_WIRE_PAYLOAD" not in json.dumps(report)
    assert report["host_acceptance"] == "NOT_RUN"

@pytest.mark.parametrize(("status", "flags"), [("unknown", []), ("dated", ["freshness_unknown"])])
def test_timestamp_labeled_unknown_is_not_accepted_as_market_data(status, flags):
    data = envelope()
    data["meta"]["freshness"]["status"] = status
    data["meta"]["data_quality"]["flags"] = flags
    result = assess("stock_quote", data, elapsed_ms=1)
    assert result["status"] == "PARTIAL" and result["reason"] == "UNVERIFIED_SOURCE_OR_TIME"
    assert result["as_of"] == "2026-09-04"  # Retain the upstream claim for review.
    assert assess("stock_search", data, elapsed_ms=1)["status"] == "PASS"  # Symbol lookup isn't a dated price.
