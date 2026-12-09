from cn_stock_mcp.app.services.tool_catalog import build_tool_catalog
from cn_stock_mcp.server.mcp_server import create_server


def test_every_generated_minimal_example_validates_against_its_schema():
    server = create_server(profile_override="full")

    for entry in build_tool_catalog(server):
        model = server.tools[entry["name"]].input_model
        model(**entry["minimal_example"])


def test_stock_warrant_discovery_explains_conditional_coverage():
    from pathlib import Path

    from cn_stock_mcp.server.transport import TransportApp

    entry = TransportApp(profile_override="full").describe_tool("stock_warrant")
    description = entry["description"]
    assert "limited ETF quote sample" in description
    assert "commodity and index options require compatible AKShare endpoints" in description
    assert "section_status" in description
    assert "quote freshness and field coverage are not guaranteed" in description
    assert "Real-time quotes" not in description

    docs = Path(__file__).resolve().parents[1] / "docs" / "TOOL_CATALOG.md"
    contents = docs.read_text(encoding="utf-8")
    assert f"| `stock_warrant` | `akshare` | {description} |" in contents
    assert f"### `stock_warrant`\n\n{description}\n" in contents
