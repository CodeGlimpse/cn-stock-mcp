from __future__ import annotations

import json
import os
import subprocess
import sys
from functools import partial
from pathlib import Path

import anyio
import pytest

import cn_stock_mcp
from scripts.verify_mcp_stdio import main, verify_stdio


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


@pytest.mark.parametrize("phase", ["initialize", "tools/list"])
def test_stdio_verifier_reports_the_stalled_phase_instead_of_waiting_forever(tmp_path, phase):
    root = Path(__file__).resolve().parents[1]
    fixture = tmp_path / "stalled.py"
    fixture.write_text(
        "import json, sys, time\n"
        "for line in sys.stdin:\n"
        "    request = json.loads(line)\n"
        f"    if request.get('method') == {phase!r}:\n"
        "        time.sleep(20)\n"
        "    if request.get('method') == 'initialize':\n"
        "        result = {'protocolVersion': request['params']['protocolVersion'], "
        "'capabilities': {'tools': {}}, 'serverInfo': {'name': 'fixture', 'version': '0.2.3'}}\n"
        "        print(json.dumps({'jsonrpc': '2.0', 'id': request['id'], 'result': result}), flush=True)\n",
        encoding="utf-8",
    )
    args = [
        sys.executable, str(root / "scripts" / "verify_mcp_stdio.py"),
        "--command", sys.executable, "--server-arg", str(fixture),
        "--expected-tools", "1", "--expected-version", "0.2.3", "--timeout-seconds", "1.5",
        "--cwd", str(tmp_path),
    ]
    result = subprocess.run(args, capture_output=True, text=True, timeout=15, cwd=tmp_path)
    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr.strip() == f"stdio check timed out during {phase}"


@pytest.mark.parametrize("bad_timeout", ["0", "-1", "nan", "inf", "301"])
def test_stdio_verifier_rejects_invalid_timeout_before_starting_child(capsys, bad_timeout):
    with pytest.raises(SystemExit) as exc:
        main([
            "--command", "should-not-run", "--expected-tools", "1", "--expected-version", "0.2.3",
            f"--timeout-seconds={bad_timeout}",
        ])
    assert exc.value.code == 2
    assert "--timeout-seconds must be greater than 0 and at most 300" in capsys.readouterr().err


def test_stdio_verifier_passes_config_locations_without_forwarding_tokens(monkeypatch):
    from scripts.verify_mcp_stdio import _server_environment

    monkeypatch.setenv("CN_STOCK_MCP_CONFIG", "/synthetic/config.json")
    monkeypatch.setenv("ZHITU_TOKEN_CONFIG_PATH", "/synthetic/runtime/config.json")
    monkeypatch.setenv("XDG_CONFIG_HOME", "/synthetic/xdg")
    monkeypatch.setenv("LOCALAPPDATA", "/synthetic/local")
    monkeypatch.setenv("ZHITU_TOKEN", "synthetic-not-a-real-token")
    env = _server_environment()
    assert env["CN_STOCK_MCP_CONFIG"] == "/synthetic/config.json"
    assert env["ZHITU_TOKEN_CONFIG_PATH"] == "/synthetic/runtime/config.json"
    assert env["XDG_CONFIG_HOME"] == "/synthetic/xdg"
    assert env["LOCALAPPDATA"] == "/synthetic/local"
    assert "ZHITU_TOKEN" not in env


@pytest.mark.skipif(sys.platform == "win32", reason="XDG is a POSIX config location")
def test_stdio_cli_reads_retail_config_under_xdg_instead_of_home(tmp_path, monkeypatch, capsys):
    repo = Path(__file__).resolve().parents[1]
    home = tmp_path / "home"
    home.mkdir()
    xdg = tmp_path / "custom config"
    config = xdg / "cn-stock-mcp" / "config.json"
    config.parent.mkdir(parents=True)
    config.write_text('{"tool_profile":"retail_v1_preview"}', encoding="utf-8")

    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(xdg))
    monkeypatch.delenv("CN_STOCK_MCP_CONFIG", raising=False)
    monkeypatch.delenv("CN_STOCK_MCP_TOOL_PROFILE", raising=False)
    monkeypatch.setenv("PYTHONPATH", str(repo / "src") if not os.environ.get("STOCK_TEST_USE_INSTALLED") else "")
    rc = main([
        "--command", sys.executable, "--cwd", str(tmp_path),
        "--server-arg=-m", "--server-arg=cn_stock_mcp.main", "--server-arg=--stdio",
        "--expected-tools", "10", "--expected-version", __import__("cn_stock_mcp").__version__,
        "--timeout-seconds", "30",
    ])
    assert rc == 0
    assert json.loads(capsys.readouterr().out)["tool_count"] == 10


def test_stdio_cli_reads_explicit_runtime_path_instead_of_default_override(tmp_path, monkeypatch, capsys):
    repo = Path(__file__).resolve().parents[1]
    config = tmp_path / "selected runtime" / "config.json"
    config.parent.mkdir()
    config.write_text('{"tool_profile":"retail_v1_preview"}', encoding="utf-8")
    fallback = tmp_path / "fallback.json"
    fallback.write_text('{"tool_profile":"full"}', encoding="utf-8")
    monkeypatch.setenv("ZHITU_TOKEN_CONFIG_PATH", str(config.relative_to(tmp_path)))
    monkeypatch.setenv("CN_STOCK_MCP_CONFIG", str(fallback))
    monkeypatch.setenv("PYTHONPATH", str(repo / "src") if not os.environ.get("STOCK_TEST_USE_INSTALLED") else "")
    rc = main([
        "--command", sys.executable, "--cwd", str(tmp_path),
        "--server-arg=-m", "--server-arg=cn_stock_mcp.main", "--server-arg=--stdio",
        "--expected-tools", "10", "--expected-version", __import__("cn_stock_mcp").__version__,
        "--timeout-seconds", "30",
    ])
    assert rc == 0
    assert json.loads(capsys.readouterr().out)["tool_count"] == 10


def test_real_stdio_error_redacts_unknown_credential_headers(tmp_path: Path):
    """Exercise a local fixture exception through the installed MCP wire protocol."""
    import json

    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    root = Path(__file__).resolve().parents[1]
    fixture = tmp_path / "fixture_failure.py"
    failure = (
        "Authorization: Bearer SYNTHETIC_WIRE_AUTH\n"
        "Proxy-Authorization: Basic SYNTHETIC_WIRE_BASIC\n"
        "Cookie: session=SYNTHETIC_WIRE_COOKIE; refresh=SYNTHETIC_WIRE_REFRESH\n"
        "connect socks5h://SYNTHETIC_WIRE_PROXY_USER:SYNTHETIC_WIRE_PROXY_PASS@fixture.invalid:1234/path?q=normal\n"
        + json.dumps({"password": 'SYNTHETIC_WIRE_QUOTED_PREFIX"SYNTHETIC_WIRE_QUOTED_TAIL', "status": "fixture"})
        + "\nstatus=401"
    )
    fixture.write_text(
        "import anyio\n"
        "from cn_stock_mcp import __version__\n"
        "from cn_stock_mcp.app.services import error_mapper\n"
        "from cn_stock_mcp.infra.logging import setup_logging\n"
        "from cn_stock_mcp.server import stdio_server\n"
        "from cn_stock_mcp.server.mcp_server import MCPServerStub, MCPTool\n"
        "from cn_stock_mcp.server.schemas import StockQuoteRequest\n"
        "setup_logging('INFO')\n"
        "error_mapper._known_secrets = lambda: []\n"
        "registry = MCPServerStub(name='cn-stock-mcp', version=__version__)\n"
        "def quote(request):\n"
        f"    raise RuntimeError({failure!r})\n"
        "registry.register_tool(MCPTool(name='stock_quote', description='Offline failure fixture', input_model=StockQuoteRequest, handler=quote))\n"
        "stdio_server.create_server = lambda: registry\n"
        "anyio.run(stdio_server.run_stdio_server, stdio_server.build_fastmcp_server())\n",
        encoding="utf-8",
    )

    async def call():
        params = StdioServerParameters(
            command=sys.executable,
            args=[str(fixture)],
            cwd=str(tmp_path),
            env={"PYTHONPATH": str(root / "src"), "CN_STOCK_MCP_CONFIG": str(tmp_path / "missing.json")},
        )
        with (tmp_path / "stderr.log").open("w", encoding="utf-8") as stderr:
            async with stdio_client(params, errlog=stderr) as (reader, writer):
                async with ClientSession(reader, writer) as session:
                    await session.initialize()
                    result = await session.call_tool("stock_quote", {"symbols": ["000001.SZ"]})
        assert result.is_error
        payload = json.loads(result.content[0].text)
        assert result.structured_content == payload
        assert payload["error"]["error_code"] == "INTERNAL_ERROR"
        assert "status=401" in payload["error"]["message"]
        logs = (tmp_path / "stderr.log").read_text(encoding="utf-8")
        assert "tool_call_error" in logs
        for marker in ("SYNTHETIC_WIRE_AUTH", "SYNTHETIC_WIRE_BASIC",
                       "SYNTHETIC_WIRE_COOKIE", "SYNTHETIC_WIRE_REFRESH",
                       "SYNTHETIC_WIRE_PROXY_USER", "SYNTHETIC_WIRE_PROXY_PASS",
                       "SYNTHETIC_WIRE_QUOTED_PREFIX", "SYNTHETIC_WIRE_QUOTED_TAIL"):
            assert marker not in result.content[0].text
            assert marker not in logs

    anyio.run(call)
