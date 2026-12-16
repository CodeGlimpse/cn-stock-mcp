from __future__ import annotations

import subprocess
import sys
from functools import partial
from pathlib import Path

import anyio
import pytest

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
