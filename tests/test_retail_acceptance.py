from __future__ import annotations

from contextlib import asynccontextmanager
from copy import deepcopy
from datetime import datetime, timezone
from functools import partial
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import anyio
import pytest

from scripts.verify_retail_acceptance import TOOLS, assess, main, new_report, request_for, run_cases


@pytest.fixture(autouse=True)
def fixed_market_date(monkeypatch):
    monkeypatch.setattr("scripts.verify_retail_acceptance._current_market_date",
                        lambda: "2026-09-06", raising=False)


def envelope(tool="stock_quote"):
    item = {"symbol": "000001.SZ", "sec_type": "stock", "price": 10.5, "source": "akshare"}
    data = {
        "source": "akshare", "items": [item], "summary": "Fixture summary",
        "symbol": "000001.SZ", "sec_type": "stock",
        "recent_trading_days": ["2026-09-03", "2026-09-04"],
        "date": "2026-09-06", "is_trading_day": False,
        "session_context": {
            "schema": "market_session_context_v1", "timezone": "Asia/Shanghai",
            "current_date": "2026-09-06", "query_date": "2026-09-06",
            "is_current_date": True, "is_trading_day": False, "target_is_trading_day": False,
            "session_status": "non_trading_day", "last_completed_trading_date": "2026-09-04",
        },
        "latest_bar": {"close": 10.5}, "overview": {"indices": [item]},
        "index_ranking": [item],
        "themes": [{"sector_name": "银行"}, {"sector_name": "保险"}],
    }
    if tool == "stock_snapshot":
        from cn_stock_mcp.app.services.data_freshness import build_data_freshness

        quote = {**item, "timestamp": "2026-09-04T07:00:00Z"}
        history = {"items": [{"close": 10.5, "trade_date": "2026-09-04"}]}
        data["items"] = [{"symbol": "000001.SZ", "resolved_symbol": "000001.SZ",
                          "quote": quote, "history": history}]
        clock = datetime(2026, 9, 4, 7, tzinfo=timezone.utc)
        data["meta"] = {"section_freshness": {item["symbol"]: {
            section: build_data_freshness(value, clock)
            for section, value in (("quote", quote), ("history", history))
        }}}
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
    assert calls["trading_calendar"]["date"] == "2026-09-06"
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


@pytest.mark.parametrize("status,completed", [
    ("pre_open", "2026-09-03"), ("morning_session", "2026-09-03"),
    ("lunch_break", "2026-09-03"), ("afternoon_session", "2026-09-03"),
    ("post_close", "2026-09-04"),
])
def test_completed_session_not_merely_latest_listed_day(monkeypatch, status, completed):
    monkeypatch.setattr("scripts.verify_retail_acceptance._current_market_date",
                        lambda: "2026-09-04", raising=False)

    class TradingDaySession(Session):
        async def call_tool(self, tool, arguments):
            response = await super().call_tool(tool, arguments)
            if tool == "trading_calendar":
                data = response.structured_content["data"]
                data.update(date="2026-09-04", is_trading_day=True)
                data["session_context"].update(
                    current_date="2026-09-04", query_date="2026-09-04",
                    is_trading_day=True, target_is_trading_day=True, session_status=status,
                    last_completed_trading_date=completed,
                )
            return response

    session = TradingDaySession()
    report = new_report("0.2.3", 60, 60)
    anyio.run(partial(run_cases, session, report))
    assert report["status"] == "PASS"
    assert report["trade_date"] == completed
    assert dict(session.calls)["stock_review"]["trade_date"] == completed


@pytest.mark.parametrize("case,reason", [
    ("stale", "CALENDAR_NOT_CURRENT"),
    ("no_context", "UNVERIFIED_COMPLETED_SESSION"),
    ("inconsistent", "INCONSISTENT_COMPLETED_SESSION"),
    ("future", "INVALID_CALENDAR_DATES"),
    ("rollover", "CALENDAR_NOT_CURRENT"),
])
def test_unverified_calendar_stops_before_any_other_tool(monkeypatch, case, reason):
    class BadCalendarSession(Session):
        async def call_tool(self, tool, arguments):
            response = await super().call_tool(tool, arguments)
            if tool == "trading_calendar":
                data = response.structured_content["data"]
                if case == "stale":
                    data["date"] = "2026-09-05"
                    data["session_context"].update(current_date="2026-09-05", query_date="2026-09-05")
                elif case == "no_context":
                    data["session_context"] = {"session_status": "non_trading_day"}
                elif case == "inconsistent":
                    data["session_context"]["last_completed_trading_date"] = "2026-09-03"
                elif case == "future":
                    data["recent_trading_days"].append("2026-09-07")
                else:
                    monkeypatch.setattr("scripts.verify_retail_acceptance._current_market_date",
                                        lambda: "2026-09-07", raising=False)
            return response

    session = BadCalendarSession()
    report = new_report("0.2.3", 60, 60)
    anyio.run(partial(run_cases, session, report))
    assert len(session.calls) == 1
    assert report["status"] in {"PARTIAL", "FAIL"}
    assert report["checks"][0]["reason"] == reason
    assert "trade_date" not in report


@pytest.mark.parametrize("tool,key,value", [
    ("trading_calendar", "session_context", "invalid"),
    ("stock_search", "items", ["invalid"]),
    ("stock_quote", "items", [True]),
    ("stock_history", "items", [42]),
    ("stock_review", "latest_bar", "invalid"),
    ("watchlist_review", "summary", ["invalid"]),
    ("market_brief", "overview", "invalid"),
    ("market_brief", "index_ranking", [None]),
    ("hot_theme_tracker", "themes", ["invalid"]),
    ("sector_review", "items", [[{}]]),
    ("stock_snapshot", "items", [{"quote": "invalid", "history": {"items": [{"close": 10.5}]}}]),
    ("stock_snapshot", "items", [{"quote": {"price": 10.5}, "history": "invalid"}]),
    ("stock_snapshot", "items", [{"quote": {"price": 10.5}, "history": {"items": {"close": 10.5}}}]),
    ("stock_snapshot", "items", [{"quote": {"price": 10.5}, "history": {"items": [42]}}]),
])
def test_wrong_required_data_types_cannot_pass(tool, key, value):
    data = envelope(tool)
    data["data"][key] = value
    verdict = assess(tool, data, elapsed_ms=1)
    assert verdict == {
        "tool": tool, "status": "FAIL", "latency_ms": 1, "reason": "INVALID_DATA_SHAPE",
    }


@pytest.mark.parametrize("tool,key,value", [
    ("stock_quote", "items", []),
    ("stock_review", "latest_bar", None),
    ("watchlist_review", "summary", " \t "),
    ("stock_snapshot", "items", [{"quote": None, "history": {"items": [{"close": 10.5}]}}]),
    ("stock_snapshot", "items", [{"quote": {"price": 10.5}, "history": {"items": []}}]),
])
def test_absent_data_still_classifies_as_partial(tool, key, value):
    data = envelope(tool)
    data["data"][key] = value
    verdict = assess(tool, data, elapsed_ms=1)
    assert (verdict["status"], verdict["reason"]) == ("PARTIAL", "INCOMPLETE_OR_AGED_DATA")


def test_wrong_record_shape_stops_acceptance_without_saving_payload():
    class MalformedQuoteSession(Session):
        async def call_tool(self, tool, arguments):
            response = await super().call_tool(tool, arguments)
            if tool == "stock_quote":
                response.structured_content["data"]["items"] = ["MALFORMED_RAW_CONTENT"]
            return response

    session = MalformedQuoteSession()
    report = new_report("0.2.3", 60, 60)
    anyio.run(partial(run_cases, session, report))
    assert [tool for tool, _ in session.calls] == list(TOOLS[:3])
    assert report["status"] == "FAIL"
    assert report["checks"][-1]["reason"] == "INVALID_DATA_SHAPE"
    assert "MALFORMED_RAW_CONTENT" not in json.dumps(report)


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
            {"case": "wrong_sample", "expected": "FAIL", "observed": "FAIL", "reason": "SAMPLE_IDENTITY_MISMATCH"},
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


@pytest.mark.parametrize(("wire", "reason"), [
    ("duplicate_key", "INVALID_MCP_RESPONSE"),
    ("nested_duplicate_key", "INVALID_MCP_RESPONSE"),
    ("text_nan", "INVALID_MCP_RESPONSE"),
    ("text_overflow", "INVALID_MCP_RESPONSE"),
    ("structured_nan", "INVALID_MCP_RESPONSE"),
    ("both_nan", "INVALID_MCP_RESPONSE"),
    ("boolean_number", "MCP_RESPONSE_CHANNEL_MISMATCH"),
])
def test_ambiguous_or_nonfinite_json_stops_before_later_calls(wire, reason):
    from mcp.types import CallToolResult, TextContent

    class WireSession(Session):
        async def call_tool(self, tool, arguments):
            response = await super().call_tool(tool, arguments)
            value = response.structured_content
            value["data"]["fixture_number"] = 1
            text = json.dumps(value)
            structured = value
            if wire == "duplicate_key":
                text = text.replace('"success": true', '"success": false, "success": true')
            elif wire == "nested_duplicate_key":
                text = text.replace('"fixture_number": 1', '"fixture_number": 2, "fixture_number": 1')
            elif wire in {"text_nan", "text_overflow"}:
                text = text.replace('"fixture_number": 1', '"fixture_number": ' + ("NaN" if wire == "text_nan" else "1e999"))
                structured = None
            elif wire in {"structured_nan", "both_nan"}:
                value["meta"]["fixture_number"] = float("nan")
                text = None if wire == "structured_nan" else json.dumps(value)
            elif wire == "boolean_number":
                text = text.replace('"fixture_number": 1', '"fixture_number": true')
            return CallToolResult(content=[] if text is None else [TextContent(type="text", text=text)],
                                  structuredContent=structured, isError=False)

    session = WireSession()
    report = new_report("0.2.3", 60, 60)
    anyio.run(partial(run_cases, session, report))
    assert len(session.calls) == 1
    assert report["status"] == "FAIL"
    assert report["checks"][0]["reason"] == reason
    assert report["remaining_tools"] == list(TOOLS[1:])
    json.dumps(report, allow_nan=False)


@pytest.mark.parametrize(("wire", "expected", "reason", "count"), [
    ("matching", "PASS", "COMPLETE_SAMPLE", 10),
    ("text_only", "PASS", "COMPLETE_SAMPLE", 10),
    ("mismatch", "FAIL", "MCP_RESPONSE_CHANNEL_MISMATCH", 1),
    ("duplicate", "FAIL", "INVALID_MCP_RESPONSE", 1),
    ("wrong_sample", "FAIL", "SAMPLE_IDENTITY_MISMATCH", 3),
    ("unknown_date", "PARTIAL", "UNVERIFIED_SOURCE_OR_TIME", 4),
    ("snapshot_missing_time", "PARTIAL", "UNVERIFIED_SNAPSHOT_SECTION_TIME", 5),
])
def test_real_sdk_stdio_acceptance_on_synthetic_jsonrpc(tmp_path, wire, expected, reason, count):
    """Use the actual SDK transport, not a mocked call_tool method."""
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    fixture = tmp_path / "synthetic_server.py"
    values = {tool: envelope(tool) for tool in TOOLS}
    fixture.write_text(
        "import json, sys\n"
        "def guard(event, args):\n"
        "    if event.startswith(('socket.', 'subprocess.')):\n"
        "        raise AssertionError(event)\n"
        "sys.addaudithook(guard)\n"
        f"values = {values!r}\n"
        f"wire = {wire!r}\n"
        "for line in sys.stdin:\n"
        "    req = json.loads(line)\n"
        "    if 'id' not in req: continue\n"
        "    method = req['method']\n"
        "    if method == 'initialize':\n"
        "        result = {'protocolVersion': req['params']['protocolVersion'], 'capabilities': {'tools': {}}, "
        "'serverInfo': {'name': 'synthetic', 'version': '0.2.3'}}\n"
        "    elif method == 'tools/list':\n"
        "        result = {'tools': [{'name': name, 'inputSchema': {'type': 'object'}} for name in values]}\n"
        "    elif method == 'tools/call':\n"
        "        name = req['params']['name']\n"
        "        value = values[name]\n"
        "        if name == 'stock_quote' and wire == 'wrong_sample':\n"
        "            value['data']['items'][0]['symbol'] = '000001.SH'\n"
        "        if name == 'stock_history' and wire == 'unknown_date':\n"
        "            value['meta']['freshness']['status'] = 'unknown'\n"
        "        if name == 'stock_snapshot' and wire == 'snapshot_missing_time':\n"
        "            del value['data']['meta']['section_freshness']['000001.SZ']['history']\n"
        "        text = json.dumps(value, ensure_ascii=False)\n"
        "        if name == 'trading_calendar' and wire == 'mismatch':\n"
        "            text = '{\"success\":false}'\n"
        "        if name == 'trading_calendar' and wire == 'duplicate':\n"
        "            text = text.replace('\"success\": true', '\"success\": false, \"success\": true')\n"
        "        result = {'content': [{'type': 'text', 'text': text}], 'isError': False}\n"
        "        if wire != 'text_only': result['structuredContent'] = value\n"
        "    else: raise AssertionError(method)\n"
        "    print(json.dumps({'jsonrpc': '2.0', 'id': req['id'], 'result': result}), flush=True)\n",
        encoding="utf-8",
    )
    report = new_report("0.2.3", 10, 60)

    async def run():
        params = StdioServerParameters(command=sys.executable, args=["-I", "-S", str(fixture)],
                                       cwd=str(tmp_path), env={"PYTHONIOENCODING": "utf-8"})
        with anyio.fail_after(20):
            async with stdio_client(params) as (reader, writer):
                async with ClientSession(reader, writer) as session:
                    assert (await session.initialize()).server_info.version == "0.2.3"
                    listed = await session.list_tools()
                    assert {tool.name for tool in listed.tools} == set(TOOLS)
                    await run_cases(session, report)

    anyio.run(run)
    assert (report["status"], report["checks"][-1]["reason"]) == (expected, reason)
    assert len(report["checks"]) == count
    assert report["remaining_tools"] == list(TOOLS[count:])
    assert report["host_acceptance"] == "NOT_RUN"


@pytest.mark.parametrize(("tool", "path", "value"), [
    ("stock_search", ("items", 0, "symbol"), "000001.SH"),
    ("stock_search", ("items", 0, "symbol"), "000001"),
    ("stock_search", ("items", 0, "sec_type"), "index"),
    ("stock_quote", ("items", 0, "symbol"), "000002.SZ"),
    ("stock_quote", ("items", 0, "sec_type"), "index"),
    ("stock_history", ("symbol",), "000001.SH"),
    ("stock_history", ("sec_type",), "index"),
    ("stock_review", ("symbol",), None),
    ("watchlist_review", ("items", 0, "symbol"), "000001"),
    ("stock_snapshot", ("items", 0, "symbol"), "000001.SH"),
    ("stock_snapshot", ("items", 0, "resolved_symbol"), "000002.SZ"),
    ("stock_snapshot", ("items", 0, "quote", "symbol"), "000001.SH"),
    ("stock_snapshot", ("items", 0, "quote", "sec_type"), "index"),
])
def test_complete_fixed_security_response_must_match_requested_sample(tool, path, value):
    payload = envelope(tool)
    obj = payload["data"]
    for key in path[:-1]:
        obj = obj[key]
    obj[path[-1]] = value
    verdict = assess(tool, payload, elapsed_ms=1)
    assert (verdict["status"], verdict["reason"]) == ("FAIL", "SAMPLE_IDENTITY_MISMATCH")
    assert "000001.SH" not in json.dumps(verdict)


@pytest.mark.parametrize("tool", ["stock_quote", "stock_snapshot", "watchlist_review"])
def test_single_security_request_rejects_extra_rows(tool):
    payload = envelope(tool)
    payload["data"]["items"].append(deepcopy(payload["data"]["items"][0]))
    assert assess(tool, payload, elapsed_ms=1)["reason"] == "SAMPLE_IDENTITY_MISMATCH"


def test_explicit_exchange_alias_and_search_alternatives_are_allowed():
    payload = envelope("stock_search")
    payload["data"]["items"][0]["symbol"] = "sz000001"
    payload["data"]["items"].insert(0, {"symbol": "000001.SH", "sec_type": "index"})
    assert assess("stock_search", payload, elapsed_ms=1)["status"] == "PASS"


@pytest.mark.parametrize("tool", ["trading_calendar", "stock_quote", "stock_history", "stock_snapshot",
                                  "stock_review", "watchlist_review", "market_brief", "hot_theme_tracker", "sector_review"])
@pytest.mark.parametrize("unknown", ["status", "flag"])
def test_unknown_freshness_does_not_pass_even_with_date(tool, unknown):
    payload = envelope(tool)
    if unknown == "status":
        payload["meta"]["freshness"]["status"] = "unknown"
    else:
        payload["meta"]["data_quality"]["flags"] = ["freshness_unknown"]
    verdict = assess(tool, payload, elapsed_ms=1)
    assert (verdict["status"], verdict["reason"]) == ("PARTIAL", "UNVERIFIED_SOURCE_OR_TIME")


def test_search_is_identity_evidence_not_time_sensitive_market_data():
    payload = envelope("stock_search")
    payload["meta"]["freshness"].update(status="unknown", as_of=None)
    payload["meta"]["data_quality"]["flags"] = ["freshness_unknown"]
    assert assess("stock_search", payload, elapsed_ms=1)["status"] == "PASS"


@pytest.mark.parametrize(("broken_tool", "expected_status", "reason"), [
    ("stock_quote", "FAIL", "SAMPLE_IDENTITY_MISMATCH"),
    ("stock_history", "PARTIAL", "UNVERIFIED_SOURCE_OR_TIME"),
])
def test_identity_or_freshness_failure_stops_and_preserves_remaining_tools(broken_tool, expected_status, reason):
    class BrokenSession(Session):
        async def call_tool(self, tool, arguments):
            response = await super().call_tool(tool, arguments)
            if tool == broken_tool == "stock_quote":
                response.structured_content["data"]["items"][0]["symbol"] = "000001.SH"
            elif tool == broken_tool == "stock_history":
                response.structured_content["meta"]["freshness"]["status"] = "unknown"
            return response

    session = BrokenSession()
    report = new_report("0.2.3", 60, 60)
    anyio.run(partial(run_cases, session, report))
    assert (report["status"], report["checks"][-1]["reason"]) == (expected_status, reason)
    index = TOOLS.index(broken_tool)
    assert len(session.calls) == index + 1
    assert report["remaining_tools"] == list(TOOLS[index + 1:])
    assert "000001.SH" not in json.dumps(report)


@pytest.mark.parametrize(
    "version,names,cursor,result_type,exit_code",
    [
        ("0.2.3", TOOLS[::-1], None, "complete", 0),
        ("0.2.2", TOOLS, None, "complete", 1),
        ("0.2.3", TOOLS[:-1] + ("unlisted_tool",), None, "complete", 1),
        ("0.2.3", TOOLS[:-1] + TOOLS[:1], None, "complete", 1),
        ("0.2.3", TOOLS, "another-page", "complete", 1),
        ("0.2.3", TOOLS, None, "input_required", 1),
    ],
)
def test_offline_registry_checks_only_version_and_complete_tool_set(
    version, names, cursor, result_type, exit_code, tmp_path, capsys, monkeypatch,
):
    command = tmp_path / "installed-server"
    command.touch()
    visited = []

    @asynccontextmanager
    async def stdio(params, *, errlog):
        assert params.command == str(command) and params.args == ["--stdio"]
        assert params.env["TOOL_PROFILE"] == "retail_v1_preview"
        assert params.env["AKSHARE_ENABLED"] == params.env["ZHITU_ENABLED"] == "false"
        config = Path(params.env["CN_STOCK_MCP_CONFIG"])
        assert params.env["ZHITU_TOKEN_CONFIG_PATH"] == str(config)
        assert params.env["ZHITU_TOKEN"] == ""
        assert params.env["PYTHONNOUSERSITE"] == "1"
        assert all(params.env[key] == params.cwd for key in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA",
                                                               "XDG_CONFIG_HOME", "XDG_CACHE_HOME"))
        assert config.parent == Path(params.cwd)
        assert not config.exists()
        assert not (Path(params.cwd) / ".env").exists()
        visited.append("spawn")
        yield None, None

    class RegistrySession:
        def __init__(self, *streams):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return None

        async def initialize(self):
            visited.append("initialize")
            return SimpleNamespace(server_info=SimpleNamespace(version=version))

        async def list_tools(self):
            visited.append("list_tools")
            return SimpleNamespace(
                tools=[SimpleNamespace(name=name) for name in names],
                next_cursor=cursor, result_type=result_type,
            )

        async def call_tool(self, *args):
            visited.append("call_tool")
            pytest.fail("offline registry must never call a tool")

    monkeypatch.setattr("mcp.client.stdio.stdio_client", stdio)
    monkeypatch.setattr("mcp.ClientSession", RegistrySession)
    assert main(["--command", str(command), "--expected-version", "0.2.3", "--offline-registry"]) == exit_code
    assert visited == ["spawn", "initialize", "list_tools"]
    raw = capsys.readouterr().out
    assert "unlisted_tool" not in raw
    report = json.loads(raw)
    assert report["mode"] == "mcp_stdio_offline_registry"
    assert report["provider_acceptance"] == report["host_acceptance"] == "NOT_RUN"
    assert report["remaining_tools"] == list(TOOLS)
    assert report["limits"]["max_tool_calls"] == 0
    assert report["status"] == ("PASS" if exit_code == 0 else "FAIL")
    assert len(report["checks"]) == 1


@pytest.mark.parametrize("extra", [["--run-live"], ["--config", "private.json"], ["--report", "report.json"]])
def test_offline_registry_rejects_live_or_config_arguments(extra, tmp_path):
    with pytest.raises(SystemExit) as error:
        main(["--command", str(tmp_path / "server"), "--expected-version", "0.2.3", "--offline-registry", *extra])
    assert error.value.code == 2


def test_offline_registry_reports_missing_executable_without_private_path(tmp_path, capsys):
    command = tmp_path / "PRIVATE_PATH"
    assert main(["--command", str(command), "--expected-version", "0.2.3", "--offline-registry"]) == 3
    raw = capsys.readouterr().out
    assert "PRIVATE_PATH" not in raw
    assert json.loads(raw)["checks"] == [
        {"tool": "preflight", "status": "BLOCKED", "reason": "EXECUTABLE_MISSING"},
    ]


def test_offline_registry_hides_transport_error(tmp_path, capsys, monkeypatch):
    command = tmp_path / "installed-server"
    command.touch()

    @asynccontextmanager
    async def stdio(*args, **kwargs):
        raise OSError("PRIVATE_DIAGNOSTIC")
        yield  # pragma: no cover

    monkeypatch.setattr("mcp.client.stdio.stdio_client", stdio)
    assert main(["--command", str(command), "--expected-version", "0.2.3", "--offline-registry"]) == 3
    captured = capsys.readouterr()
    assert "PRIVATE_DIAGNOSTIC" not in captured.out + captured.err
    assert json.loads(captured.out)["checks"][0]["reason"] == "STDIO_CONNECTION_FAILED"


@pytest.mark.parametrize("extra", [["--timeout", "60"], ["--zhitu-budget", "60"], ["--offline-replay"]])
def test_offline_registry_rejects_irrelevant_options(extra, tmp_path):
    with pytest.raises(SystemExit) as exc:
        main(["--command", str(tmp_path / "server"), "--expected-version", "0.2.3", "--offline-registry", *extra])
    assert exc.value.code == 2


def test_live_registry_pagination_stops_before_any_market_tool(tmp_path, capsys, monkeypatch):
    command = tmp_path / "server"
    config = tmp_path / "config.json"
    report_path = tmp_path / "report.json"
    command.touch()
    config.touch()
    calls = []

    @asynccontextmanager
    async def stdio(*args, **kwargs):
        yield None, None

    class PagedSession:
        def __init__(self, *args):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return None

        async def initialize(self):
            calls.append("initialize")
            return SimpleNamespace(server_info=SimpleNamespace(version="0.2.3"))

        async def list_tools(self):
            calls.append("list_tools")
            return SimpleNamespace(tools=[SimpleNamespace(name=name) for name in TOOLS],
                                   next_cursor="hidden-page", result_type="complete")

        async def call_tool(self, *args):
            calls.append("call_tool")
            pytest.fail("must not call a market tool with an incomplete registry")

    monkeypatch.setattr("mcp.client.stdio.stdio_client", stdio)
    monkeypatch.setattr("mcp.ClientSession", PagedSession)
    assert main(["--command", str(command), "--expected-version", "0.2.3",
                 "--config", str(config), "--report", str(report_path), "--run-live"]) == 1
    assert calls == ["initialize", "list_tools"]
    report = json.loads(report_path.read_text())
    assert report["status"] == "FAIL"
    assert report["remaining_tools"] == list(TOOLS)
    assert report["checks"] == [{"tool": "initialize", "status": "FAIL", "reason": "VERSION_OR_TOOL_SET_MISMATCH"}]
    assert "hidden-page" not in capsys.readouterr().out


@pytest.mark.parametrize("cursor", [None, "unseen-page"])
def test_real_sdk_registry_requires_complete_single_page(tmp_path, cursor):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from scripts.verify_retail_acceptance import check_registry

    fixture = tmp_path / "registry_server.py"
    fixture.write_text(
        "import json, sys\n"
        f"names = {TOOLS!r}\n"
        f"cursor = {cursor!r}\n"
        "for line in sys.stdin:\n"
        "    req = json.loads(line)\n"
        "    if 'id' not in req: continue\n"
        "    if req['method'] == 'initialize':\n"
        "        result = {'protocolVersion': req['params']['protocolVersion'], 'capabilities': {'tools': {}}, "
        "'serverInfo': {'name': 'synthetic', 'version': '0.2.3'}}\n"
        "    elif req['method'] == 'tools/list':\n"
        "        result = {'tools': [{'name': name, 'inputSchema': {'type': 'object'}} for name in names]}\n"
        "        if cursor is not None: result['nextCursor'] = cursor\n"
        "    else: raise AssertionError(req['method'])\n"
        "    print(json.dumps({'jsonrpc': '2.0', 'id': req['id'], 'result': result}), flush=True)\n",
        encoding="utf-8",
    )
    report = new_report("0.2.3", 10, 60)

    async def run():
        params = StdioServerParameters(command=sys.executable, args=["-I", "-S", str(fixture)], cwd=str(tmp_path))
        with anyio.fail_after(20):
            async with stdio_client(params) as (reader, writer):
                async with ClientSession(reader, writer) as session:
                    return await check_registry(session, report)

    assert anyio.run(run) is (cursor is None)
    assert report["checks"] == [{"tool": "initialize", "status": "PASS" if cursor is None else "FAIL",
                                 "reason": "VERSION_AND_RETAIL_TOOLS_MATCH" if cursor is None else "VERSION_OR_TOOL_SET_MISMATCH"}]
    assert report["remaining_tools"] == list(TOOLS)
    assert "unseen-page" not in json.dumps(report)

@pytest.mark.parametrize("section", ["quote", "history"])
def test_snapshot_section_without_own_time_is_partial(section):
    from cn_stock_mcp.app.services.data_freshness import build_data_freshness

    payload = envelope("stock_snapshot")
    item = payload["data"]["items"][0]
    if section == "quote":
        del item["quote"]["timestamp"]
    else:
        del item["history"]["items"][0]["trade_date"]
    clock = datetime(2026, 9, 4, 7, tzinfo=timezone.utc)
    payload["data"]["meta"]["section_freshness"][item["symbol"]][section] = build_data_freshness(item[section], clock)
    payload["meta"]["freshness"] = build_data_freshness(item, clock)
    assert payload["meta"]["freshness"]["as_of"]
    result = assess("stock_snapshot", payload, elapsed_ms=1)
    assert (result["status"], result["reason"]) == ("PARTIAL", "UNVERIFIED_SNAPSHOT_SECTION_TIME")


@pytest.mark.parametrize("sections", [None, {}, [], {"000001.SZ": []}])
def test_snapshot_without_usable_section_metadata_is_partial(sections):
    payload = envelope("stock_snapshot")
    payload["data"]["meta"]["section_freshness"] = sections
    assert assess("stock_snapshot", payload, elapsed_ms=1)["reason"] == "UNVERIFIED_SNAPSHOT_SECTION_TIME"


def test_snapshot_missing_section_evidence_stops_remaining_tools():
    class MissingEvidenceSession(Session):
        async def call_tool(self, tool, arguments):
            response = await super().call_tool(tool, arguments)
            if tool == "stock_snapshot":
                del response.structured_content["data"]["meta"]["section_freshness"]["000001.SZ"]["quote"]
            return response

    session = MissingEvidenceSession()
    report = new_report("0.2.3", 60, 60)
    anyio.run(partial(run_cases, session, report))
    assert report["status"] == "PARTIAL"
    assert report["checks"][-1]["reason"] == "UNVERIFIED_SNAPSHOT_SECTION_TIME"
    assert [tool for tool, _ in session.calls] == list(TOOLS[:5])
    assert report["remaining_tools"] == list(TOOLS[5:])


def test_snapshot_wrong_identity_still_fails_with_missing_section_evidence():
    payload = envelope("stock_snapshot")
    payload["data"]["items"][0]["quote"]["symbol"] = "000001.SH"
    del payload["data"]["meta"]["section_freshness"]
    verdict = assess("stock_snapshot", payload, elapsed_ms=1)
    assert (verdict["status"], verdict["reason"]) == ("FAIL", "SAMPLE_IDENTITY_MISMATCH")


@pytest.mark.parametrize("missing_time", [None, "quote", "history"])
def test_snapshot_actual_usecase_and_mcp_handler_section_time_contract(monkeypatch, missing_time):
    from zoneinfo import ZoneInfo
    from mcp import types
    from cn_stock_mcp.app.usecases.stock_snapshot import StockSnapshotUseCase
    from cn_stock_mcp.server import stdio_server
    from cn_stock_mcp.server.mcp_server import MCPServerStub, MCPTool
    from cn_stock_mcp.server.schemas import StockSnapshotRequest

    # Synthetic observations and an in-process real tool handler; no providers,
    # configuration, external requests, or real-market acceptance.
    now = datetime.now(timezone.utc).replace(microsecond=0)
    quote = {"symbol": "000001.SZ", "sec_type": "stock", "price": 10.5,
             "source": "akshare", "timestamp": now.isoformat()}
    bar = {"close": 10.5, "trade_date": now.astimezone(ZoneInfo("Asia/Shanghai")).date().isoformat()}
    if missing_time == "quote":
        del quote["timestamp"]
    elif missing_time == "history":
        del bar["trade_date"]
    uc = object.__new__(StockSnapshotUseCase)
    uc.resolver = SimpleNamespace(resolve=lambda symbol, sec_type: SimpleNamespace(symbol=symbol, sec_type=sec_type))
    uc.quote = SimpleNamespace(execute=lambda request: {"items": [quote], "errors": []})
    uc.history = SimpleNamespace(execute=lambda request: {"interval": "1d", "items": [bar], "count": 1, "source": "akshare"})

    server = MCPServerStub(name="fixture", version="0.2.3")
    server.register_tool(MCPTool(name="stock_snapshot", description="Synthetic only",
                                 input_model=StockSnapshotRequest, handler=uc.execute))
    monkeypatch.setattr(stdio_server, "create_server", lambda: server)
    handler = stdio_server.build_fastmcp_server().get_request_handler("tools/call")

    async def run():
        return await handler.handler(None, types.CallToolRequestParams(
            name="stock_snapshot", arguments=request_for("stock_snapshot", {})))

    wire = anyio.run(run)
    payload = json.loads(wire.content[0].text)
    assert wire.structured_content == payload and not wire.is_error
    assert payload["success"] and payload["meta"]["freshness"]["as_of"]
    sections = payload["data"]["meta"]["section_freshness"]["000001.SZ"]
    assert set(sections) == {"quote", "history"}
    assert payload["data"]["items"][0]["quote"] == quote
    assert payload["data"]["items"][0]["history"]["items"] == [bar]
    expected = ("PARTIAL", "UNVERIFIED_SNAPSHOT_SECTION_TIME") if missing_time else ("PASS", "COMPLETE_SAMPLE")
    result = assess("stock_snapshot", payload, elapsed_ms=1)
    assert (result["status"], result["reason"]) == expected
