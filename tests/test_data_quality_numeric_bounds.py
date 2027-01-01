from cn_stock_mcp.app.services.data_quality import build_data_quality
from cn_stock_mcp.server.mcp_server import MCPServerStub, MCPTool
from pydantic import BaseModel

def test_quality_keeps_numeric_order_without_float_rounding():
    # Synthetic values, chosen to differ by a single integer beyond binary64 precision.
    base = 2 ** 53
    quality = build_data_quality({"items": [{"low": base + 1, "high": base}]})
    assert "items.0.high_low_order" in quality["factors"]["semantic_anomaly_fields"]


def test_quality_diagnostic_sampling_is_bounded():
    rows = [{"price": -1, "volume": -2, "turnover": -3} for _ in range(8)]
    quality = build_data_quality({"items": rows})
    samples = quality["factors"]["semantic_anomaly_fields"]
    assert len(samples) == 20
    assert quality["factors"]["semantic_anomaly_count"] == len(samples)
    assert "semantic_anomalies" in quality["flags"]


def test_quality_large_integer_does_not_discard_tool_result():
    class FixtureRequest(BaseModel):
        pass

    # Untrusted diagnostic count can exceed the range accepted by float().
    # Other ordinary fields still need a semantic check.
    fixture = {"items": [{"price": -1, "volume": 100}],
               "meta": {"diagnostic_counter": 10 ** 400}}
    server = MCPServerStub(name="fixture", version="1")
    server.register_tool(MCPTool(name="fixture", description="Local fixture only",
                                 input_model=FixtureRequest, handler=lambda request: fixture))
    result = server.call_tool("fixture", {})
    assert result["success"] is True
    assert result["data"] == fixture
    quality = result["meta"]["data_quality"]
    assert "items.0.price" in quality["factors"]["semantic_anomaly_fields"]

def test_quality_preserves_normal_numbers_and_ignores_boolean_values():
    quality = build_data_quality({"items": [
        {"price": 1.25, "volume": 0, "low": 1, "high": 1.25},
        {"price": False, "volume": True, "low": 12.5, "high": 10},
    ]})
    assert quality["factors"]["semantic_anomaly_fields"] == ["items.1.high_low_order"]


def test_quality_exact_integer_order_is_preserved_by_mcp_transport(monkeypatch):
    import asyncio
    import json

    from mcp import types
    from cn_stock_mcp.server import stdio_server

    class FixtureRequest(BaseModel):
        pass

    base = 2 ** 53
    fixture = {"items": [{"low": base + 1, "high": base}]}
    server = MCPServerStub(name="fixture", version="1")
    server.register_tool(MCPTool(name="fixture", description="Local fixture only",
                                 input_model=FixtureRequest, handler=lambda request: fixture))
    monkeypatch.setattr(stdio_server, "create_server", lambda: server)
    transport = stdio_server.build_fastmcp_server()
    handler = transport.get_request_handler("tools/call")
    result = asyncio.run(handler.handler(
        None, types.CallToolRequestParams(name="fixture", arguments={}),
    ))

    assert result.is_error is False
    payload = json.loads(result.content[0].text)
    assert payload["data"] == fixture
    assert result.structured_content == payload
    assert "items.0.high_low_order" in payload["meta"]["data_quality"]["factors"]["semantic_anomaly_fields"]
    assert payload["meta"]["data_quality"]["score"] < 80
    assert payload["meta"]["data_quality"]["label"] != "high"
