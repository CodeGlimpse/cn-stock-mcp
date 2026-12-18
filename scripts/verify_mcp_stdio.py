from __future__ import annotations

import argparse
import json
import math
import os
import sys
from functools import partial
from pathlib import Path
from typing import Any

import anyio
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from cn_stock_mcp.app.services.tool_profiles import RETAIL_V1_PREVIEW


DEFAULT_TIMEOUT_SECONDS = 60.0


class StdioVerificationTimeout(TimeoutError):
    pass


class StdioVerificationMismatch(AssertionError):
    pass


def _server_environment(extra: dict[str, str] | None = None) -> dict[str, str]:
    allowed = (
        "CN_STOCK_MCP_CONFIG",
        "XDG_CONFIG_HOME",
        "LOCALAPPDATA",
        "PYTHONPATH",
        "PYTHONUTF8",
        "PYTHONIOENCODING",
    )
    env = {name: os.environ[name] for name in allowed if os.environ.get(name)}
    env.update(extra or {})
    return env


async def verify_stdio(
    *,
    command: str,
    args: list[str],
    expected_tools: int,
    expected_version: str,
    cwd: str | Path | None = None,
    env: dict[str, str] | None = None,
    success_call: tuple[str, dict[str, Any]] | None = None,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    """Launch a real subprocess with one deadline for the MCP exchanges."""

    if not math.isfinite(timeout_seconds) or not 0 < timeout_seconds <= 300:
        raise ValueError("timeout_seconds must be greater than 0 and at most 300")

    params = StdioServerParameters(
        command=command,
        args=args,
        cwd=str(cwd) if cwd is not None else None,
        env=_server_environment(env),
        encoding="utf-8",
    )
    phase = "initialize"
    timed_out = False
    mismatch: StdioVerificationMismatch | None = None
    async with stdio_client(params) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            try:
                with anyio.fail_after(timeout_seconds) as deadline:
                    initialized = await session.initialize()
                    server_version = initialized.server_info.version
                    if server_version != expected_version:
                        raise StdioVerificationMismatch("initialize: server version did not match the expected version")
                    phase = "tools/list"
                    tools = await session.list_tools()
                    if tools.next_cursor is not None:
                        raise StdioVerificationMismatch("tools/list returned an incomplete inventory")
                    names = {tool.name for tool in tools.tools}
                    if expected_tools == len(RETAIL_V1_PREVIEW) and names != RETAIL_V1_PREVIEW:
                        raise StdioVerificationMismatch("retail_v1_preview tool names do not match")
                    if len(names) != len(tools.tools):
                        raise StdioVerificationMismatch("tools/list returned duplicate tool names")
                    if len(names) != expected_tools:
                        raise StdioVerificationMismatch(f"tool count {len(names)} != {expected_tools}")
                    phase = "tools/call (invalid request)"
                    invalid = await session.call_tool("stock_quote", {"symbols": []})
                    _verify_invalid_call(invalid)
                    successful = None
                    if success_call:
                        phase = "tools/call (sample request)"
                        successful = await session.call_tool(*success_call)
            except StdioVerificationMismatch as error:
                mismatch = error
            except TimeoutError:
                if not deadline.cancel_called:
                    raise
                timed_out = True
    # Report expected failures after both SDK task groups close normally.
    if mismatch is not None:
        raise mismatch
    if timed_out:
        raise StdioVerificationTimeout(f"stdio check timed out during {phase}")


    if successful is not None:
        if successful.is_error:
            raise AssertionError("valid tools/call returned an MCP error")
        structured = successful.structured_content
        content = json.loads("\n".join(getattr(item, "text", "") for item in successful.content))
        if not isinstance(structured, dict) or structured.get("success") is not True or structured != content:
            raise AssertionError("valid tools/call text and structured envelopes differ")
        meta = structured.get("meta", {})
        if not structured.get("data") or not all(key in meta for key in ("freshness", "data_quality", "disclaimer")):
            raise AssertionError("valid tools/call omitted data or required metadata")

    return {
        "server": initialized.server_info.name,
        "version": server_version,
        "protocol_version": initialized.protocol_version,
        "tool_count": len(tools.tools),
        "invalid_call_error": "INVALID_ARGUMENT",
        "successful_call": success_call[0] if successful is not None else None,
    }


def _verify_invalid_call(invalid: Any) -> None:
    text = "\n".join(getattr(item, "text", "") for item in invalid.content)
    try:
        body = json.loads(text)
    except json.JSONDecodeError:
        body = None
    error = body.get("error") if isinstance(body, dict) else None
    if not (
        invalid.is_error
        and isinstance(body, dict)
        and body == invalid.structured_content
        and body.get("success") is False
        and "data" in body
        and body["data"] is None
        and isinstance(error, dict)
        and error.get("error_code") == "INVALID_ARGUMENT"
    ):
        raise StdioVerificationMismatch("invalid tools/call did not verify INVALID_ARGUMENT")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify a real cn-stock-mcp stdio subprocess")
    parser.add_argument("--command", required=True)
    parser.add_argument(
        "--expected-tools", type=int, required=True,
        help="Expected tool count; the retail count also requires the exact retail tool names",
    )
    parser.add_argument("--expected-version", required=True)
    parser.add_argument("--cwd")
    parser.add_argument("--server-arg", action="append", dest="server_args")
    parser.add_argument(
        "--timeout-seconds", type=float, default=DEFAULT_TIMEOUT_SECONDS,
        help="Total time budget for MCP requests (default: 60; max: 300)",
    )
    ns = parser.parse_args(argv)
    if not math.isfinite(ns.timeout_seconds) or not 0 < ns.timeout_seconds <= 300:
        parser.error("--timeout-seconds must be greater than 0 and at most 300")
    try:
        result = anyio.run(
            partial(
                verify_stdio,
                command=ns.command,
                args=ns.server_args or ["--stdio"],
                expected_tools=ns.expected_tools,
                expected_version=ns.expected_version,
                cwd=ns.cwd,
                timeout_seconds=ns.timeout_seconds,
            )
        )
    except (StdioVerificationTimeout, StdioVerificationMismatch) as error:
        print(error, file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
