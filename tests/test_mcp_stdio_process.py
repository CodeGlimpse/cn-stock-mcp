from __future__ import annotations

import json
import subprocess
import sys
from functools import partial
from pathlib import Path

import anyio

import cn_stock_mcp
from scripts.verify_mcp_stdio import verify_stdio


def test_real_stdio_subprocess_initializes_lists_and_returns_error(tmp_path: Path):
    root = Path(__file__).resolve().parents[1]
    result = anyio.run(
        partial(
            verify_stdio,
            command=sys.executable,
            args=["-m", "cn_stock_mcp.main", "--stdio"],
            expected_tools=53,
            expected_version=__import__("cn_stock_mcp").__version__,
            cwd=tmp_path,
            env={
                "PYTHONPATH": str(root / "src"),
                "CN_STOCK_MCP_CONFIG": str(tmp_path / "missing-config.json"),
            },
        )
    )

    assert result["invalid_call_error"] == "INVALID_ARGUMENT"


def test_real_stdio_success_preserves_data_and_metadata(tmp_path: Path):
    """Exercise the real registry, serialization and stdio with fixture data."""
    root = Path(__file__).resolve().parents[1]
    fixture = tmp_path / "fixture_server.py"
    fixture.write_text(
        "import anyio\n"
        "from cn_stock_mcp import __version__\n"
        "from cn_stock_mcp.server import stdio_server\n"
        "from cn_stock_mcp.server.mcp_server import MCPServerStub, MCPTool\n"
        "from cn_stock_mcp.server.schemas import StockQuoteRequest\n"
        "registry = MCPServerStub(name='cn-stock-mcp', version=__version__)\n"
        "def quote(request):\n"
        "    return {'items': [{'symbol': request.symbols[0], 'price': 10.5, 'source': 'akshare', 'date': '2026-09-04'}], 'errors': [], 'partial_failure': False}\n"
        "registry.register_tool(MCPTool(name='stock_quote', description='Offline fixture quote', input_model=StockQuoteRequest, handler=quote))\n"
        "stdio_server.create_server = lambda: registry\n"
        "anyio.run(stdio_server.run_stdio_server, stdio_server.build_fastmcp_server())\n",
        encoding="utf-8",
    )
    result = anyio.run(partial(
        verify_stdio, command=sys.executable, args=[str(fixture)],
        expected_tools=1, expected_version=__import__("cn_stock_mcp").__version__,
        cwd=tmp_path,
        env={"PYTHONPATH": str(root / "src"), "CN_STOCK_MCP_CONFIG": str(tmp_path / "missing.json")},
        success_call=("stock_quote", {"symbols": ["000001.SZ"]}),
    ))
    assert result["successful_call"] == "stock_quote"


_NUMERIC_QUOTE_LAUNCHER = """
from decimal import Decimal
import sys
from cn_stock_mcp.main import main
from cn_stock_mcp.app.usecases.stock_quote import StockQuoteUseCase

def quote(self, request):
    return {"items": [{
        "symbol": request.symbols[0], "source": "synthetic",
        "price": 99.5, "change": -0.125, "open": 0.0,
        "turnover": float("inf"), "volume": float("nan"),
        "formatted": "0.00100", "original_decimal": Decimal("1.234500"),
    }], "errors": [], "partial_failure": False}

StockQuoteUseCase.execute = quote
main(sys.argv[1:])
"""


def _numeric_quote_env(tmp_path: Path) -> dict[str, str]:
    return {
        "PYTHONPATH": str(Path(cn_stock_mcp.__file__).resolve().parents[1]),
        "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1",
        "CN_STOCK_MCP_CONFIG": str(tmp_path / "missing.json"),
        "TOOL_PROFILE": "retail_v1_preview", "AKSHARE_ENABLED": "false", "ZHITU_ENABLED": "false",
    }


def _assert_numeric_quote(envelope: dict) -> None:
    assert envelope["success"] is True
    quote = envelope["data"]["items"][0]
    assert isinstance(quote["price"], float) and quote["price"] == 99.5
    assert isinstance(quote["change"], float) and quote["change"] == -0.125
    assert isinstance(quote["open"], float) and quote["open"] == 0.0
    assert quote["volume"] is None and quote["turnover"] is None
    assert quote["formatted"] == "0.00100" and quote["original_decimal"] == "1.234500"
    assert quote["symbol"] == "000001.SZ"


def test_real_mcp_stdio_matches_quote_number_schema(tmp_path: Path):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    from cn_stock_mcp.app.models.quote import Quote

    params = StdioServerParameters(
        command=sys.executable, args=["-c", _NUMERIC_QUOTE_LAUNCHER, "--stdio"],
        cwd=str(tmp_path), env=_numeric_quote_env(tmp_path),
    )

    async def verify():
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                result = await session.call_tool("stock_quote", {"symbols": ["000001.SZ"]})
        assert not result.is_error
        structured = result.structured_content
        assert structured == json.loads(result.content[0].text)
        _assert_numeric_quote(structured)

    assert {"type": "number"} in Quote.model_json_schema()["properties"]["price"]["anyOf"]
    anyio.run(verify)


def test_direct_cli_keeps_quotes_numeric(tmp_path: Path):
    from mcp.client.stdio import get_default_environment

    result = subprocess.run(
        [sys.executable, "-c", _NUMERIC_QUOTE_LAUNCHER, "--tool", "stock_quote",
         "--payload", json.dumps({"symbols": ["000001.SZ"]})],
        cwd=tmp_path, env={**get_default_environment(), **_numeric_quote_env(tmp_path)},
        capture_output=True, encoding="utf-8", timeout=30, check=True,
    )
    _assert_numeric_quote(json.loads(result.stdout))


_CAPITAL_FLOW_LAUNCHER = """
from threading import Event
from types import SimpleNamespace
from pandas import DataFrame
import sys
from cn_stock_mcp.main import main
from cn_stock_mcp.app.services.provider_router import ProviderRouter
from cn_stock_mcp.providers.akshare_provider import AKShareProvider

fallback_selected, primary_finished = Event(), Event()

class FixtureProvider(AKShareProvider):
    def _require_ak(self):
        return SimpleNamespace(
            stock_fund_flow_concept=lambda: DataFrame([]),
            stock_fund_flow_industry=lambda: DataFrame([{"行业": "synthetic-industry", "净额": 2.35}]),
            stock_sector_fund_flow_rank=lambda **_: DataFrame([
                {"名称": "synthetic-concept", "今日主力净流入-净额": 235000000.0}
            ]),
        )

    def get_sector_capital_flow(self, flow_type="industry"):
        if flow_type == "industry":
            assert fallback_selected.wait(5)
        rows = super().get_sector_capital_flow(flow_type)
        if flow_type == "concept":
            fallback_selected.set()
            assert primary_finished.wait(5)
        else:
            primary_finished.set()
        return rows

provider = FixtureProvider()
ProviderRouter.get_provider = lambda self, name: provider
main(sys.argv[1:])
"""


def test_real_mcp_concurrent_capital_flow_keeps_numeric_data_and_source(tmp_path: Path):
    """Exercise actual stdio worker concurrency, not only the synchronous registry."""
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(
        command=sys.executable, args=["-c", _CAPITAL_FLOW_LAUNCHER, "--stdio"],
        cwd=str(tmp_path), env={**_numeric_quote_env(tmp_path), "TOOL_PROFILE": "full"},
    )

    async def verify():
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                results = {}

                async def call(flow_type):
                    result = await session.call_tool("capital_flow", {"flow_type": flow_type, "top_n": 2})
                    assert not result.is_error, result
                    assert result.structured_content == json.loads(result.content[0].text)
                    results[flow_type] = result.structured_content["data"]

                with anyio.fail_after(15):
                    async with anyio.create_task_group() as group:
                        group.start_soon(call, "concept")
                        group.start_soon(call, "industry")
                cached = await session.call_tool("capital_flow", {"flow_type": "concept", "top_n": 2})
                assert not cached.is_error
                assert cached.structured_content == json.loads(cached.content[0].text)
                results["cached"] = cached.structured_content["data"]

        for flow_type in ("concept", "cached"):
            result = results[flow_type]
            assert result["items"][0]["sector_name"] == "synthetic-concept"
            assert type(result["items"][0]["net_amount"]) is float
            assert result["items"][0]["net_amount"] == 235000000.0
            assert result["meta"]["endpoint_used"] == "stock_sector_fund_flow_rank"
            assert result["meta"]["used_fallback_endpoint"] is True
        assert results["cached"]["meta"]["cache_hit"] is True
        industry = results["industry"]
        assert industry["items"][0]["sector_name"] == "synthetic-industry"
        assert industry["items"][0]["net_amount"] == 2.35
        assert industry["meta"]["endpoint_used"] == "stock_fund_flow_industry"
        assert industry["meta"]["used_fallback_endpoint"] is False

    anyio.run(verify)
