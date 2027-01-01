"""Bounded retail acceptance over MCP stdio, with allowlisted evidence only.

By default the CLI only prints its plan. --offline-registry verifies the
installed server version and complete tool names with providers disabled,
without customer config or tools/call. --offline-replay evaluates built-in
synthetic cases without a server. None verifies the Codex application itself.
"""

from __future__ import annotations

import argparse
from datetime import date, datetime, timezone
from functools import partial
import json
import logging
import math
import os
from pathlib import Path
import platform
import re
import sys
import tempfile
import time
from typing import Any
from zoneinfo import ZoneInfo


SAMPLE_SYMBOL = "000001.SZ"

TOOLS = (
    "trading_calendar", "stock_search", "stock_quote", "stock_history",
    "stock_snapshot", "stock_review", "watchlist_review", "market_brief",
    "hot_theme_tracker", "sector_review",
)
REQUIRED = {
    "trading_calendar": ("recent_trading_days", "session_context"),
    "stock_search": ("items",),
    "stock_quote": ("items",),
    "stock_history": ("items",),
    "stock_snapshot": ("items",),
    "stock_review": ("latest_bar", "summary"),
    "watchlist_review": ("items", "summary"),
    "market_brief": ("overview", "index_ranking", "summary"),
    "hot_theme_tracker": ("themes", "summary"),
    "sector_review": ("items", "summary"),
}
ERRORS = {
    "INVALID_ARGUMENT", "TOOL_NOT_FOUND", "EMPTY_RESULT", "INTERNAL_ERROR",
    "PROVIDER_AUTH_FAILED", "PROVIDER_TIMEOUT", "PROVIDER_UNAVAILABLE",
    "PROVIDER_RATE_LIMITED", "PROVIDER_QUOTA_EXCEEDED", "PROVIDER_CIRCUIT_OPEN",
    "PROVIDER_BAD_RESPONSE", "NOT_SUPPORTED",
}
BLOCKING_ERRORS = {code for code in ERRORS if code.startswith("PROVIDER_")}
QUALITY_FLAGS = {
    "provider_fallback", "partial_failure", "stale_cache", "empty_result",
    "empty_records", "missing_fields", "anomalous_values", "semantic_anomalies",
    "aged_data", "freshness_unknown",
}
SESSIONS = {
    "pre_open", "morning_session", "lunch_break", "afternoon_session",
    "post_close", "non_trading_day", "historical",
}
PROVIDERS = {"akshare", "zhitu", "mixed", "eastmoney", "sina"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _walk(value: Any):
    yield value
    if isinstance(value, dict):
        for child in value.values():
            yield from _walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk(child)


def _date_text(value: Any) -> str | None:
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        return None


def _time_text(value: Any) -> str | None:
    if _date_text(value):
        return value
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T[0-9:.+Z-]+", value):
        return None
    try:
        return datetime.fromisoformat(value).isoformat(timespec="seconds")
    except ValueError:
        return None


def _error_code(value: Any) -> str:
    return value if isinstance(value, str) and value in ERRORS else "UNKNOWN_ERROR"


def _current_market_date() -> str:
    return datetime.now(ZoneInfo("Asia/Shanghai")).date().isoformat()


def request_for(tool: str, context: dict[str, str]) -> dict[str, Any]:
    """Small fixed samples; theme discovery uses only the retail tool surface."""
    symbol = SAMPLE_SYMBOL
    trade_date = context.get("trade_date")
    requests = {
        "trading_calendar": {"market": "CN", "date": _current_market_date(), "recent_limit": 5},
        "stock_search": {"query": "平安银行", "limit": 5},
        "stock_quote": {"symbols": [symbol], "sec_type": "stock"},
        "stock_history": {"symbol": symbol, "sec_type": "stock", "interval": "1d", "limit": 5, "provider": "akshare"},
        "stock_snapshot": {"symbols": [symbol], "include": ["quote", "history"], "history_limit": 5, "max_total_timeout_seconds": 30},
        "stock_review": {"symbol": symbol, "trade_date": trade_date},
        "watchlist_review": {"symbols": [symbol], "trade_date": trade_date, "top_n": 1, "sort_by": "watchlist_score"},
        "market_brief": {"brief_type": "close", "include_pools": False, "top_n": 3, "provider": "mixed"},
        "hot_theme_tracker": {"sector_type": "primary", "trade_date": trade_date, "top_n": 1, "sector_limit": 2, "member_limit": 2, "member_top_n": 1, "include_pool_snapshot": False},
        "sector_review": {"sector_name": context.get("sector_name"), "sector_type": "primary", "trade_date": trade_date, "top_n": 1, "limit": 2},
    }
    return requests[tool]


def _record_list(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(item, dict) for item in value)


def _valid_data_shape(tool: str, data: dict[str, Any]) -> bool:
    for key in REQUIRED[tool]:
        value = data.get(key)
        if key == "recent_trading_days":
            # Calendar values themselves are checked when selecting the trading day.
            valid = isinstance(value, list)
        elif key in {"items", "index_ranking", "themes"}:
            valid = _record_list(value)
        elif key == "summary":
            valid = value is None or isinstance(value, str)
        else:  # session_context, latest_bar, overview
            valid = value is None or isinstance(value, dict)
        if not valid:
            return False
    if tool == "stock_snapshot":
        for item in data["items"]:
            quote, history = item.get("quote"), item.get("history")
            if quote is not None and not isinstance(quote, dict):
                return False
            if history is not None:
                if not isinstance(history, dict):
                    return False
                rows = history.get("items")
                if rows is not None and not _record_list(rows):
                    return False
    return True


def _matches_sample_identity(tool: str, data: dict[str, Any]) -> bool:
    """Verify fixed-security identity without guessing an exchange from a bare code."""
    def is_sample(value: Any) -> bool:
        return isinstance(value, str) and value.strip().upper() in {SAMPLE_SYMBOL, "SZ000001"}

    def is_sample_stock(row: dict[str, Any]) -> bool:
        return is_sample(row.get("symbol")) and row.get("sec_type") == "stock"

    if tool == "stock_search":
        # The name search may legitimately contain additional candidates.
        return any(is_sample_stock(row) for row in data["items"])
    if tool == "stock_history":
        return is_sample_stock(data)
    if tool == "stock_review":
        return is_sample(data.get("symbol"))
    if tool in {"stock_quote", "stock_snapshot", "watchlist_review"}:
        rows = data["items"]
        if len(rows) != 1:
            return False
        row = rows[0]
        if tool == "stock_snapshot":
            quote = row.get("quote")
            return (is_sample(row.get("symbol")) and is_sample(row.get("resolved_symbol"))
                    and isinstance(quote, dict) and is_sample_stock(quote))
        if tool == "stock_quote":
            return is_sample_stock(row)
        return is_sample(row.get("symbol"))
    return True


def _has_snapshot_section_times(data: dict[str, Any]) -> bool:
    metadata = data.get("meta")
    by_symbol = metadata.get("section_freshness") if isinstance(metadata, dict) else None
    if not isinstance(by_symbol, dict):
        return False
    for item in data["items"]:
        symbol = item.get("symbol")
        sections = by_symbol.get(symbol) if isinstance(symbol, str) and symbol else None
        if not isinstance(sections, dict):
            return False
        for name in ("quote", "history"):
            observation = sections.get(name)
            if (
                not isinstance(observation, dict)
                or observation.get("status") not in ("realtime", "dated")
                or not _time_text(observation.get("as_of"))
            ):
                return False
    return True


def assess(tool: str, payload: Any, *, elapsed_ms: int, mcp_error: bool = False) -> dict[str, Any]:
    """Never retain arbitrary payloads, error messages, paths, URLs or scores."""
    result: dict[str, Any] = {"tool": tool, "status": "FAIL", "latency_ms": elapsed_ms, "reason": "INVALID_ENVELOPE"}
    if not isinstance(payload, dict) or not isinstance(payload.get("success"), bool):
        return result
    if payload["success"] is False:
        error = payload.get("error")
        code = _error_code(error.get("error_code")) if isinstance(error, dict) else "UNKNOWN_ERROR"
        result.update(status="BLOCKED" if code in BLOCKING_ERRORS else "FAIL", reason=code)
        return result
    data, meta = payload.get("data"), payload.get("meta")
    if mcp_error or not isinstance(data, dict) or not isinstance(meta, dict):
        return result
    freshness, quality = meta.get("freshness"), meta.get("data_quality")
    if not isinstance(freshness, dict) or not isinstance(quality, dict) or not isinstance(meta.get("disclaimer"), str) or not meta["disclaimer"].strip():
        result["reason"] = "MISSING_RESPONSE_METADATA"
        return result
    if quality.get("schema") != "data_quality_v1" or freshness.get("status") not in ("realtime", "dated", "unknown"):
        result["reason"] = "INVALID_RESPONSE_METADATA"
        return result
    if not _valid_data_shape(tool, data):
        result["reason"] = "INVALID_DATA_SHAPE"
        return result
    flags = quality.get("flags")
    if not isinstance(flags, list) or any(not isinstance(flag, str) or flag not in QUALITY_FLAGS for flag in flags):
        result["reason"] = "INVALID_QUALITY_FLAGS"
        return result
    sources: set[str] = set()
    nested_errors: set[str] = set()
    partial_failure = False
    for value in _walk(data):
        if isinstance(value, float) and not math.isfinite(value):
            result["reason"] = "NON_FINITE_DATA"
            return result
        if isinstance(value, dict):
            partial_failure |= bool(value.get("partial_failure") or value.get("errors"))
            if value.get("error_code"):
                nested_errors.add(_error_code(value["error_code"]))
            for key in ("source", "provider", "provider_used", "final_provider"):
                source = value.get(key)
                if isinstance(source, str) and source.lower() in PROVIDERS:
                    sources.add(source.lower())
    for key in ("provider_used", "final_provider"):
        if isinstance(meta.get(key), str) and meta[key].lower() in PROVIDERS:
            sources.add(meta[key].lower())
    status = freshness.get("status")
    result.update(
        status="PASS", reason="COMPLETE_SAMPLE", sources=sorted(sources) or ["unknown"],
        observed_at=_time_text(freshness.get("observed_at")),
        as_of=_time_text(freshness.get("as_of")),
        freshness=status if status in {"realtime", "dated", "unknown"} else "unknown",
        quality_flags=sorted(set(flags)), error_codes=sorted(nested_errors),
        record_counts={key: len(data[key]) for key in REQUIRED[tool] if isinstance(data.get(key), list)},
    )
    if tool == "trading_calendar":
        session = data.get("session_context")
        session = session if isinstance(session, dict) else {}
        result["session_status"] = session.get("session_status") if session.get("session_status") in SESSIONS else "unknown"
    missing = [
        key for key in REQUIRED[tool]
        if not data.get(key) or (key == "summary" and not data[key].strip())
    ]
    if tool == "stock_snapshot" and not missing:
        for item in data["items"]:
            if not item.get("quote") or not (item.get("history") or {}).get("items"):
                missing.append("requested_snapshot_sections")
                break
    if {"anomalous_values", "semantic_anomalies"} & set(flags) or freshness.get("warnings"):
        result.update(status="FAIL", reason="DATA_ANOMALY")
    elif missing or partial_failure or {"partial_failure", "stale_cache", "empty_result", "empty_records", "missing_fields", "aged_data"} & set(flags):
        result.update(status="PARTIAL", reason="INCOMPLETE_OR_AGED_DATA")
    elif not result["observed_at"] or not sources or (
        tool != "stock_search" and (not result["as_of"] or status == "unknown" or "freshness_unknown" in flags)
    ):
        result.update(status="PARTIAL", reason="UNVERIFIED_SOURCE_OR_TIME")
    elif not _matches_sample_identity(tool, data):
        result.update(status="FAIL", reason="SAMPLE_IDENTITY_MISMATCH")
    elif tool == "stock_snapshot" and not _has_snapshot_section_times(data):
        result.update(status="PARTIAL", reason="UNVERIFIED_SNAPSHOT_SECTION_TIME")
    return result


def _completed_session(data: dict[str, Any], entry: dict[str, Any], requested_date: str) -> str | None:
    """Bind completed-date evidence to the current point calendar, not the last list entry."""
    session = data.get("session_context")
    if not isinstance(session, dict):
        entry.update(status="PARTIAL", reason="UNVERIFIED_COMPLETED_SESSION")
        return None
    current = _date_text(session.get("current_date"))
    query = _date_text(session.get("query_date"))
    point_date = _date_text(data.get("date"))
    status = session.get("session_status")
    if (
        session.get("schema") != "market_session_context_v1"
        or session.get("timezone") != "Asia/Shanghai"
        or not current or not query or not point_date
        or session.get("is_current_date") is not True
        or not isinstance(status, str)
        or status not in SESSIONS - {"historical"}
    ):
        entry.update(status="PARTIAL", reason="UNVERIFIED_COMPLETED_SESSION")
        return None
    if current != requested_date or query != requested_date or point_date != requested_date or requested_date != _current_market_date():
        entry.update(status="PARTIAL", reason="CALENDAR_NOT_CURRENT")
        return None
    recent = [_date_text(value) for value in data["recent_trading_days"]]
    if not recent or None in recent or recent != sorted(set(recent)) or recent[-1] > requested_date:
        entry.update(status="FAIL", reason="INVALID_CALENDAR_DATES")
        return None
    is_trading = data.get("is_trading_day")
    if (
        not isinstance(is_trading, bool)
        or session.get("is_trading_day") is not is_trading
        or session.get("target_is_trading_day") is not is_trading
        or is_trading != (status != "non_trading_day")
        or is_trading != (requested_date in recent)
    ):
        entry.update(status="FAIL", reason="INCONSISTENT_COMPLETED_SESSION")
        return None
    raw_completed = session.get("last_completed_trading_date")
    if raw_completed is None:
        entry.update(status="PARTIAL", reason="UNVERIFIED_COMPLETED_SESSION")
        return None
    completed = _date_text(raw_completed)
    candidates = [day for day in recent if day < requested_date or status == "post_close"]
    if not completed or not candidates or completed != candidates[-1]:
        entry.update(status="FAIL", reason="INCONSISTENT_COMPLETED_SESSION")
        return None
    return completed


def new_report(version: str, timeout: int, quota: int) -> dict[str, Any]:
    return {
        "schema": "retail_acceptance_v1", "status": "BLOCKED", "mode": "plan_only",
        "expected_version": version, "started_at": _now(),
        "platform": platform.system(), "python": platform.python_version(),
        "host_acceptance": "NOT_RUN", "profile": "retail_v1_preview",
        "limits": {"max_tool_calls": 10, "call_timeout_seconds": timeout, "zhitu_process_quota_per_token": quota, "upstream_request_count": "not_measured"},
        "checks": [], "remaining_tools": list(TOOLS),
    }


class _ResponseChannelMismatch(ValueError):
    pass


def _unique_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    value: dict[str, Any] = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("Duplicate JSON member")
        value[key] = item
    return value


def _reject_json_constant(value: str) -> Any:
    raise ValueError("Invalid JSON number")


def _canonical_json(value: Any) -> str:
    # Also rejects numeric overflow such as 1e999 after text decoding, and
    # non-finite values from the SDK's structured channel.
    return json.dumps(value, sort_keys=True, allow_nan=False)


def _response_payload(response: Any) -> Any:
    structured = getattr(response, "structured_content", None)
    text_parts = [item.text for item in response.content if getattr(item, "type", None) == "text"]
    if structured is not None:
        structured_json = _canonical_json(structured)
        if not text_parts:
            return structured
    decoded = json.loads("\n".join(text_parts), object_pairs_hook=_unique_json_object,
                         parse_constant=_reject_json_constant)
    decoded_json = _canonical_json(decoded)
    if structured is None:
        return decoded
    if decoded_json != structured_json:
        raise _ResponseChannelMismatch
    return structured


async def run_cases(session: Any, report: dict[str, Any], save=lambda: None) -> None:
    import anyio

    context: dict[str, str] = {}
    for tool in TOOLS:
        started = time.monotonic()
        try:
            arguments = request_for(tool, context)
            with anyio.fail_after(report["limits"]["call_timeout_seconds"]):
                response = await session.call_tool(tool, arguments)
            payload = _response_payload(response)
            entry = assess(tool, payload, elapsed_ms=round((time.monotonic() - started) * 1000), mcp_error=bool(response.is_error))
            if entry["status"] == "PASS" and context.get("trade_date") and tool != "stock_search":
                as_of_date = _date_text((entry.get("as_of") or "")[:10])
                if as_of_date and as_of_date < context["trade_date"]:
                    entry.update(status="PARTIAL", reason="SOURCE_PRECEDES_SELECTED_TRADE_DATE")
            if entry["status"] == "PASS" and tool == "trading_calendar":
                completed = _completed_session(payload["data"], entry, arguments["date"])
                if completed is not None:
                    context["trade_date"] = completed
                    report["trade_date"] = completed
            if entry["status"] == "PASS" and tool == "hot_theme_tracker":
                names = [item.get("sector_name") for item in payload["data"]["themes"] if isinstance(item, dict)]
                names = [name for name in names if isinstance(name, str) and re.fullmatch(r"[\w\u3400-\u9fff ()（）-]{1,64}", name)]
                if len(set(names)) < 2:
                    entry.update(status="PARTIAL", reason="INSUFFICIENT_THEME_CONTEXT")
                else:
                    context["sector_name"] = names[0]
        except TimeoutError:
            entry = {"tool": tool, "status": "BLOCKED", "reason": "MCP_CALL_TIMEOUT", "latency_ms": round((time.monotonic() - started) * 1000)}
        except _ResponseChannelMismatch:
            entry = {"tool": tool, "status": "FAIL", "reason": "MCP_RESPONSE_CHANNEL_MISMATCH",
                     "latency_ms": round((time.monotonic() - started) * 1000)}
        except Exception:
            # Provider / SDK exceptions may include credential-bearing URLs.
            entry = {"tool": tool, "status": "FAIL", "reason": "INVALID_MCP_RESPONSE", "latency_ms": round((time.monotonic() - started) * 1000)}
        report["checks"].append(entry)
        report["remaining_tools"].remove(tool)
        report["status"] = entry["status"] if entry["status"] != "PASS" else "BLOCKED"
        save()
        if entry["status"] != "PASS":
            return
    report["status"] = "PASS"


async def check_registry(session: Any, report: dict[str, Any]) -> bool:
    import anyio

    with anyio.fail_after(30):
        initialized = await session.initialize()
        listed = await session.list_tools()
    actual = [tool.name for tool in listed.tools]
    # The fixed, small retail registry is expected in one complete response.
    # A matching first page cannot prove the absence of extra tools.
    matches = (
        initialized.server_info.version == report["expected_version"]
        and listed.next_cursor is None
        and listed.result_type == "complete"
        and len(actual) == len(TOOLS)
        and set(actual) == set(TOOLS)
    )
    report["checks"].append({
        "tool": "initialize",
        "status": "PASS" if matches else "FAIL",
        "reason": "VERSION_AND_RETAIL_TOOLS_MATCH" if matches else "VERSION_OR_TOOL_SET_MISMATCH",
    })
    if not matches:
        report["status"] = "FAIL"
    return matches


async def run_offline_registry(command: str, report: dict[str, Any]) -> None:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    previous_logging = logging.root.manager.disable
    logging.disable(logging.CRITICAL)
    try:
        with tempfile.TemporaryDirectory(prefix="retail-offline-") as cwd, open(os.devnull, "w") as sink:
            missing = str(Path(cwd) / "no-customer-config.json")
            env = {
                "CN_STOCK_MCP_CONFIG": missing, "ZHITU_TOKEN_CONFIG_PATH": missing,
                "ZHITU_TOKEN": "",
                # Explicit disposable home prevents incidental access to user
                # configuration/cache paths inherited by SDK subprocesses.
                "HOME": cwd, "USERPROFILE": cwd, "APPDATA": cwd, "LOCALAPPDATA": cwd,
                "XDG_CONFIG_HOME": cwd, "XDG_CACHE_HOME": cwd,
                "TOOL_PROFILE": "retail_v1_preview",
                "AKSHARE_ENABLED": "false", "ZHITU_ENABLED": "false",
                "PYTHONNOUSERSITE": "1",
                "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8",
            }
            params = StdioServerParameters(command=command, args=["--stdio"], env=env, cwd=cwd)
            async with stdio_client(params, errlog=sink) as (read_stream, write_stream):
                async with ClientSession(read_stream, write_stream) as session:
                    if await check_registry(session, report):
                        report["status"] = "PASS"
    except Exception:
        report["status"] = "BLOCKED"
        report["checks"].append({"tool": "transport", "status": "BLOCKED", "reason": "STDIO_CONNECTION_FAILED"})
    finally:
        logging.disable(previous_logging)


async def run_live(command: str, config: Path, report: dict[str, Any], save, scratch: Path) -> None:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    report["mode"] = "mcp_stdio_live"
    # An empty cwd prevents implicit .env loading; the SDK only inherits its
    # OS allowlist, so legacy Token / proxy / PYTHONPATH variables do not leak in.
    env = {
        "CN_STOCK_MCP_CONFIG": str(config), "TOOL_PROFILE": "retail_v1_preview",
        "ZHITU_DAILY_QUOTA_PER_TOKEN": str(report["limits"]["zhitu_process_quota_per_token"]),
        "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8",
    }
    previous_logging = logging.root.manager.disable
    logging.disable(logging.CRITICAL)
    try:
        with tempfile.TemporaryDirectory(prefix="retail-acceptance-", dir=scratch) as cwd, open(os.devnull, "w") as sink:
            params = StdioServerParameters(command=command, args=["--stdio"], env=env, cwd=cwd)
            async with stdio_client(params, errlog=sink) as (read_stream, write_stream):
                async with ClientSession(read_stream, write_stream) as session:
                    if await check_registry(session, report):
                        await run_cases(session, report, save)
    except Exception:
        report["checks"].append({"tool": "transport", "status": "BLOCKED", "reason": "STDIO_CONNECTION_FAILED"})
        if report["status"] not in {"FAIL", "PARTIAL"}:
            report["status"] = "BLOCKED"
    finally:
        logging.disable(previous_logging)
        report["finished_at"] = _now()
        save()


def replay_synthetic_cases() -> dict[str, Any]:
    """Exercise the live verifier's classifier without starting a server."""
    def quote(*, status="dated", as_of="2026-09-04", flags=(), symbol=SAMPLE_SYMBOL):
        return {
            "success": True,
            "data": {"items": [{"source": "akshare", "symbol": symbol, "sec_type": "stock"}]},
            "meta": {
                "disclaimer": "Synthetic fixture; not market data",
                "freshness": {
                    "status": status, "as_of": as_of,
                    "observed_at": "2026-09-04T07:00:00+00:00", "warnings": [],
                },
                "data_quality": {"schema": "data_quality_v1", "flags": list(flags)},
            },
        }

    cases = (
        ("complete", quote(), "PASS"),
        ("aged", quote(as_of="2026-09-01", flags=("aged_data",)), "PARTIAL"),
        ("unknown_freshness", quote(status="unknown", as_of=None, flags=("freshness_unknown",)), "PARTIAL"),
        ("dated_but_unknown_status", quote(status="unknown"), "PARTIAL"),
        ("dated_but_unknown_flag", quote(flags=("freshness_unknown",)), "PARTIAL"),
        ("wrong_sample", quote(symbol="000001.SH"), "FAIL"),
        ("provider_timeout", {"success": False, "error": {"error_code": "PROVIDER_TIMEOUT"}}, "BLOCKED"),
    )
    checks = []
    for name, payload, expected in cases:
        result = assess("stock_quote", payload, elapsed_ms=0)
        checks.append({"case": name, "expected": expected, "observed": result["status"], "reason": result["reason"]})
    return {
        "schema": "retail_acceptance_offline_replay_v1",
        "mode": "offline_synthetic_replay",
        "status": "PASS" if all(check["observed"] == check["expected"] for check in checks) else "FAIL",
        "host_acceptance": "NOT_RUN", "provider_acceptance": "NOT_RUN",
        "checks": checks,
    }


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv == ["--offline-replay"]:
        replay = replay_synthetic_cases()
        print(json.dumps(replay, ensure_ascii=False, indent=2, allow_nan=False))
        return 0 if replay["status"] == "PASS" else 1
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--offline-replay", action="store_true", help="Run built-in synthetic cases, with no other options or server")
    parser.add_argument("--command", required=True, type=Path)
    parser.add_argument("--config", type=Path, help="Required for a plan or --run-live; only the live server reads it")
    parser.add_argument("--expected-version", required=True)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--timeout", type=int, choices=range(10, 121), metavar="10..120")
    parser.add_argument("--zhitu-budget", type=int, choices=range(1, 101), metavar="1..100")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--run-live", action="store_true", help="Start the server and consume provider requests after user authorization")
    mode.add_argument("--offline-registry", action="store_true", help="Check version and exact retail tool names without customer config or tools/call")
    if "--offline-replay" in argv:
        parser.error("--offline-replay must be used alone")
    args = parser.parse_args(argv)
    if not re.fullmatch(r"\d+\.\d+\.\d+", args.expected_version):
        parser.error("--expected-version must be a stable version number")
    if not args.command.is_absolute():
        parser.error("--command must be an absolute path")
    report = new_report(args.expected_version, args.timeout or 60, args.zhitu_budget or 60)
    if args.offline_registry:
        if any(value is not None for value in (args.config, args.report, args.timeout, args.zhitu_budget)):
            parser.error("--offline-registry uses only --command and --expected-version")
        report.update(
            mode="mcp_stdio_offline_registry", provider_acceptance="NOT_RUN",
            limits={"max_tool_calls": 0, "initialize_timeout_seconds": 30},
        )
        if args.command.is_file():
            import anyio
            anyio.run(partial(run_offline_registry, str(args.command), report))
        else:
            report["checks"].append({"tool": "preflight", "status": "BLOCKED", "reason": "EXECUTABLE_MISSING"})
        report["finished_at"] = _now()
        print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))
        return {"PASS": 0, "FAIL": 1, "BLOCKED": 3}[report["status"]]
    if args.config is None or not args.config.is_absolute():
        parser.error("--config must be an absolute path")
    if not args.run_live:
        report["plan"] = [{"tool": tool, "arguments": request_for(tool, {"trade_date": "<calendar result>", "sector_name": "<theme result>"})} for tool in TOOLS]
        print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))
        return 0
    if args.report is None or not args.report.is_absolute() or not args.report.parent.is_dir():
        parser.error("--run-live requires an absolute --report path with an existing parent directory")
    # Exclusive creation avoids accidentally overwriting previous evidence or
    # a config/credential file supplied as the report destination.
    try:
        handle = args.report.open("x", encoding="utf-8")
    except OSError:
        parser.error("report must be a new writable file")
    with handle:
        def save():
            handle.seek(0)
            json.dump(report, handle, ensure_ascii=False, indent=2, allow_nan=False)
            handle.truncate()
            handle.flush()

        if not args.config.is_file() or not args.command.is_file():
            report["checks"].append({"tool": "preflight", "status": "BLOCKED", "reason": "EXECUTABLE_OR_CONFIG_MISSING"})
            save()
        else:
            import anyio
            anyio.run(partial(run_live, str(args.command), args.config, report, save, args.report.parent))
    print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))
    return {"PASS": 0, "PARTIAL": 2, "FAIL": 1, "BLOCKED": 3}[report["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
