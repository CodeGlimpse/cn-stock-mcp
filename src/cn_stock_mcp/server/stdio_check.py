"""Shared subprocess verifier for deployment scripts and the offline CLI."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, TextIO

import anyio
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


def _server_environment(extra: dict[str, str] | None = None) -> dict[str, str]:
    allowed = (
        "CN_STOCK_MCP_CONFIG",
        "XDG_CONFIG_HOME",  # Keep the parent's POSIX user config root in the diagnostic child.
        "PYTHONPATH",
        "PYTHONUTF8",
        "PYTHONIOENCODING",
        "PYTHONUSERBASE",
        "PYTHONNOUSERSITE",
    )
    env = {name: os.environ[name] for name in allowed if os.environ.get(name)}
    # Match Pydantic Settings' case-insensitive environment field names,
    # without forwarding unrelated variables or provider credentials.
    folded = {"tool_profile", "zhitu_token_config_path"}
    env.update({name: value for name, value in os.environ.items() if name.lower() in folded and value})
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
    expected_tool_names: frozenset[str] | None = None,
    expected_server: str | None = None,
    timeout_seconds: float | None = None,
    errlog: TextIO | None = None,
    inherit_verifier_environment: bool = True,
) -> dict[str, Any]:
    """Launch a real MCP subprocess and verify handshake/list/call."""

    params = StdioServerParameters(
        command=command,
        args=args,
        cwd=str(cwd) if cwd is not None else None,
        env=_server_environment(env) if inherit_verifier_environment else dict(env or {}),
        encoding="utf-8",
    )
    stdio_options = {"errlog": errlog} if errlog is not None else {}
    with anyio.fail_after(timeout_seconds):
        async with stdio_client(params, **stdio_options) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                initialized = await session.initialize()
                tools = await session.list_tools()
                invalid = await session.call_tool("stock_quote", {"symbols": []})
                successful = await session.call_tool(*success_call) if success_call else None

    server_version = initialized.server_info.version
    if server_version != expected_version:
        raise AssertionError(f"server version {server_version!r} != {expected_version!r}")
    if len(tools.tools) != expected_tools:
        raise AssertionError(f"tool count {len(tools.tools)} != {expected_tools}")
    if expected_server is not None and initialized.server_info.name != expected_server:
        raise AssertionError("MCP server name does not match")
    if expected_tool_names is not None and {tool.name for tool in tools.tools} != expected_tool_names:
        raise AssertionError("MCP tool names do not match the active profile")
    if not invalid.is_error:
        raise AssertionError("invalid tools/call did not return an MCP error result")
    text = "\n".join(getattr(item, "text", "") for item in invalid.content)
    try:
        invalid_envelope = json.loads(text)
    except ValueError:
        raise AssertionError("invalid tools/call did not return a JSON error") from None
    if (
        not isinstance(invalid_envelope, dict)
        or invalid_envelope.get("success") is not False
        or not isinstance(invalid_envelope.get("error"), dict)
        or invalid_envelope["error"].get("error_code") != "INVALID_ARGUMENT"
        or invalid.structured_content != invalid_envelope
    ):
        raise AssertionError("invalid tools/call did not preserve matching INVALID_ARGUMENT envelopes")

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

