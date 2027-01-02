from __future__ import annotations

import asyncio
import json

from pydantic import BaseModel

from mcp import types

from cn_stock_mcp.server import stdio_server
from cn_stock_mcp.server.mcp_server import MCPServerStub, MCPTool
from cn_stock_mcp.server.stdio_server import build_fastmcp_server


def _run(coro):
    return asyncio.run(coro)


def test_mcp_server_lists_every_registered_tool():
    server = build_fastmcp_server()
    registry = stdio_server.create_server()
    handler = server.get_request_handler("tools/list")
    assert handler is not None

    result = _run(handler.handler(None, None))

    assert len(result.tools) == len(registry.tools)
    assert {tool.name for tool in result.tools} == set(registry.tools)
    assert len({tool.name for tool in result.tools}) == len(result.tools)

    provider_health = next(tool for tool in result.tools if tool.name == "provider_health")
    assert provider_health.input_schema["type"] == "object"


def test_mcp_server_builds_a_schema_for_every_registered_tool():
    server = build_fastmcp_server()
    registry = stdio_server.create_server()
    handler = server.get_request_handler("tools/list")
    assert handler is not None

    result = _run(handler.handler(None, None))

    for tool in result.tools:
        assert tool.description
        assert tool.input_schema == registry.tools[tool.name].input_model.model_json_schema()
        assert tool.input_schema["type"] == "object"


def test_mcp_server_routes_successful_call_and_preserves_envelope(monkeypatch):
    class SuccessRequest(BaseModel):
        value: int

    registry = MCPServerStub(name="test-server", version="0.0.0")
    registry.register_tool(
        MCPTool(
            name="success",
            description="A local success test tool.",
            input_model=SuccessRequest,
            handler=lambda request: {"doubled": request.value * 2},
        )
    )
    monkeypatch.setattr(stdio_server, "create_server", lambda: registry)

    server = build_fastmcp_server()
    handler = server.get_request_handler("tools/call")
    assert handler is not None

    result = _run(
        handler.handler(
            None,
            types.CallToolRequestParams(name="success", arguments={"value": 21}),
        )
    )

    assert result.is_error is False
    payload = json.loads(result.content[0].text)
    assert payload["success"] is True
    assert payload["data"] == {"doubled": 42}
    assert payload["error"] is None
    assert payload["meta"]["tool"] == "success"
    assert result.structured_content == payload


def test_mcp_server_routes_invalid_arguments_without_upstream_call():
    server = build_fastmcp_server()
    handler = server.get_request_handler("tools/call")
    assert handler is not None

    result = _run(
        handler.handler(
            None,
            types.CallToolRequestParams(
                name="stock_quote",
                arguments={"symbols": []},
            ),
        )
    )

    assert result.is_error is True
    payload = json.loads(result.content[0].text)
    assert payload["success"] is False
    assert payload["error"]["error_code"] == "INVALID_ARGUMENT"


def test_mcp_server_returns_unknown_tool_as_mcp_error():
    server = build_fastmcp_server()
    handler = server.get_request_handler("tools/call")
    assert handler is not None

    result = _run(
        handler.handler(
            None,
            types.CallToolRequestParams(name="does_not_exist", arguments={}),
        )
    )

    assert result.is_error is True
    payload = json.loads(result.content[0].text)
    assert payload["error"]["error_code"] == "TOOL_NOT_FOUND"


def test_mcp_server_rejects_non_object_arguments_without_raising():
    registry = stdio_server.create_server()
    payload = registry.call_tool("stock_quote", ["not", "an", "object"])

    assert payload["success"] is False
    assert payload["error"]["error_code"] == "INVALID_ARGUMENT"
    assert "object" in payload["error"]["message"]


def test_mcp_server_validation_error_does_not_echo_submitted_input():
    server = build_fastmcp_server()
    handler = server.get_request_handler("tools/call")
    assert handler is not None

    result = _run(
        handler.handler(
            None,
            types.CallToolRequestParams(
                name="stock_quote",
                arguments={"symbols": "SECRET_TOKEN"},
            ),
        )
    )

    payload = json.loads(result.content[0].text)
    assert payload["error"]["error_code"] == "INVALID_ARGUMENT"
    assert "SECRET_TOKEN" not in result.content[0].text


def test_mcp_error_envelope_and_log_redact_raw_credential_headers(monkeypatch, caplog):
    from cn_stock_mcp.app.services import error_mapper

    class FixtureRequest(BaseModel):
        value: int

    def failure(_request):
        raise RuntimeError(
            "synthetic fixture failure\n"
            "Authorization: Bearer SYNTHETIC_TRANSPORT_AUTH\n"
            "Proxy-Authorization: Basic SYNTHETIC_TRANSPORT_BASIC\n"
            "Cookie: session=SYNTHETIC_TRANSPORT_COOKIE; refresh=SYNTHETIC_TRANSPORT_REFRESH\n"
            "status=401"
        )

    registry = MCPServerStub(name="test-server", version="0.0.0")
    registry.register_tool(
        MCPTool(name="failure", description="Local fixture error.", input_model=FixtureRequest, handler=failure)
    )
    monkeypatch.setattr(stdio_server, "create_server", lambda: registry)
    monkeypatch.setattr(error_mapper, "_known_secrets", lambda: [])
    caplog.set_level("INFO")
    handler = build_fastmcp_server().get_request_handler("tools/call")
    assert handler is not None

    result = _run(handler.handler(
        None, types.CallToolRequestParams(name="failure", arguments={"value": 1})
    ))

    assert result.is_error is True
    payload = json.loads(result.content[0].text)
    assert payload["error"]["error_code"] == "INTERNAL_ERROR"
    assert "status=401" in payload["error"]["message"]
    assert result.structured_content == payload
    assert "tool_call_error" in caplog.text
    for marker in ("SYNTHETIC_TRANSPORT_AUTH", "SYNTHETIC_TRANSPORT_BASIC",
                   "SYNTHETIC_TRANSPORT_COOKIE", "SYNTHETIC_TRANSPORT_REFRESH"):
        assert marker not in result.content[0].text
        assert marker not in caplog.text
