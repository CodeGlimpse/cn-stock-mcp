"""Regression checks via actual registry, MCP stdio and CLI, using only synthetic data."""
from __future__ import annotations

import inspect
import json
import os
from pathlib import Path
import subprocess
import sys

import anyio
import pytest

from cn_stock_mcp.providers.akshare_provider import AKShareProvider
from cn_stock_mcp.providers.errors import ProviderError
from cn_stock_mcp.providers.zhitu_provider import ZhituProvider
from cn_stock_mcp.server.mcp_server import create_server

CASES = [
    ("2026-05-01", "PROVIDER_EMPTY", True),
    ("2026-05-02", "PROVIDER_TIMEOUT", True),
    ("2026-05-03", None, None),
    ("2026-05-04", "PROVIDER_RATE_LIMIT", True),
    ("2026-05-05", "PROVIDER_AUTH", False),
]


def fixture_history(self, **request):
    date = request["start"]
    if date == "2026-05-02" and self.name == "akshare":
        raise ProviderError("PROVIDER_TIMEOUT", "synthetic timeout", retryable=True)
    if date == "2026-05-04" and self.name == "zhitu":
        raise ProviderError("PROVIDER_RATE_LIMIT", "synthetic rate limit", retryable=True)
    if date == "2026-05-05" and self.name == "akshare":
        raise ProviderError("PROVIDER_AUTH", "synthetic auth failure", retryable=False)
    if date == "2026-05-03" and self.name == "akshare":
        return [{"time": "2026-05-03", "close": 10}]
    return []


def arguments(date):
    return {"symbol": "600519.SH", "sec_type": "stock", "interval": "1d",
            "start_date": date, "provider_preference": ["zhitu", "akshare"]}


def assert_evidence(result, code, retryable):
    if code is None:
        assert result["success"] is True
        assert result["data"]["items"] == [{"time": "2026-05-03", "close": 10}]
        assert result["data"]["meta"]["attempted"] == ["zhitu", "akshare"]
        assert result["meta"]["provider_used"] == "akshare"
        assert result["meta"]["used_fallback"] is True
    else:
        assert result["success"] is False
        assert result["data"] is None
        assert result["error"]["error_code"] == code
        assert result["error"]["retryable"] is retryable


@pytest.mark.parametrize("date,code,retryable", CASES)
def test_registry_history_evidence(monkeypatch, tmp_path, date, code, retryable):
    monkeypatch.setenv("CN_STOCK_MCP_CONFIG", str(tmp_path / "missing.json"))
    monkeypatch.setenv("AKSHARE_ENABLED", "true")
    monkeypatch.setenv("ZHITU_ENABLED", "true")
    monkeypatch.setenv("ENABLE_PROVIDER_FALLBACK", "true")
    monkeypatch.setenv("ZHITU_TOKEN", "")
    monkeypatch.setenv("ZHITU_TOKEN_CONFIG_PATH", str(tmp_path / "missing.json"))
    monkeypatch.setenv("PROVIDER_PROXY_URL", "")
    monkeypatch.setenv("PROVIDER_TRUST_ENV", "false")
    calls = []

    def observed(self, **request):
        calls.append(self.name)
        return fixture_history(self, **request)

    monkeypatch.setattr(AKShareProvider, "get_history", observed)
    monkeypatch.setattr(ZhituProvider, "get_history", observed)
    result = create_server(profile_override="retail_v1_preview").call_tool("stock_history", arguments(date))
    assert calls == ["zhitu", "akshare"]
    assert_evidence(result, code, retryable)


def make_server(tmp_path: Path):
    fixture = tmp_path / "history_fixture.py"
    fixture.write_text(
        "from cn_stock_mcp.providers.akshare_provider import AKShareProvider\n"
        "from cn_stock_mcp.providers.zhitu_provider import ZhituProvider\n"
        "from cn_stock_mcp.providers.errors import ProviderError\n"
        "from cn_stock_mcp.main import main\n"
        + inspect.getsource(fixture_history)
        + "\nAKShareProvider.get_history = fixture_history\n"
        "ZhituProvider.get_history = fixture_history\n"
        "main()\n", encoding="utf-8")
    # Keep only process-launch essentials, not the caller's provider settings.
    env = {name: os.environ[name] for name in
           ("PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "TEMP", "TMP")
           if name in os.environ}
    env.update({
        "HOME": str(tmp_path), "USERPROFILE": str(tmp_path),
        "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src"),
        "CN_STOCK_MCP_CONFIG": str(tmp_path / "missing.json"),
        "TOOL_PROFILE": "retail_v1_preview",
        "AKSHARE_ENABLED": "true", "ZHITU_ENABLED": "true",
        "ENABLE_PROVIDER_FALLBACK": "true", "ZHITU_TOKEN": "",
        "ZHITU_TOKEN_CONFIG_PATH": str(tmp_path / "missing.json"),
        "PROVIDER_PROXY_URL": "", "PROVIDER_TRUST_ENV": "false",
        "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8",
    })
    return fixture, env


def test_real_stdio_history_error_and_success_evidence(tmp_path):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    fixture, env = make_server(tmp_path)

    async def run():
        params = StdioServerParameters(command=sys.executable, args=[str(fixture), "--stdio"],
                                       cwd=str(tmp_path), env=env, encoding="utf-8")
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                tools = await session.list_tools()
                assert len(tools.tools) == 10
                assert "stock_history" in {tool.name for tool in tools.tools}
                for date, code, retryable in CASES:
                    call = await session.call_tool("stock_history", arguments(date))
                    assert call.is_error is (code is not None)
                    data = json.loads("\n".join(item.text for item in call.content))
                    assert call.structured_content == data
                    assert_evidence(data, code, retryable)

    anyio.run(run)


def test_real_cli_preserves_history_timeout_evidence(tmp_path):
    fixture, env = make_server(tmp_path)
    # The CLI's legacy process exit behavior is outside this regression; inspect
    # the real JSON envelope rather than assuming stderr or exit status proves data.
    result = subprocess.run([sys.executable, str(fixture), "--tool", "stock_history",
                             "--payload", json.dumps(arguments("2026-05-02"))],
                            cwd=tmp_path, env=env, capture_output=True,
                            text=True, encoding="utf-8", timeout=30)
    assert_evidence(json.loads(result.stdout), "PROVIDER_TIMEOUT", True)
