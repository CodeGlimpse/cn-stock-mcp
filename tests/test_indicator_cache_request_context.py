"""Synthetic indicator observations through the real full-profile registry and MCP."""
from __future__ import annotations

import inspect
import json
import os
from pathlib import Path
import sys

import anyio
import pytest

from cn_stock_mcp.app.usecases.technical_indicator import TechnicalIndicatorUseCase
from cn_stock_mcp.providers.akshare_provider import AKShareProvider
from cn_stock_mcp.providers.errors import ProviderError
from cn_stock_mcp.providers.zhitu_provider import ZhituProvider
from cn_stock_mcp.server.mcp_server import create_server


def fixture_indicator(self, **request):
    # Both ends of the requested window become distinguishable observations.
    return {
        "symbol": request["symbol"],
        "indicator": request["indicator"],
        "items": [
            {"time": request["start"], "values": {"macd": 1}},
            {"time": request["end"], "values": {"macd": 2 if self.name == "akshare" else 3}},
        ],
    }


def arguments(start="2026-03-01", end="2026-03-31", provider="akshare"):
    return {"symbol": "600519.SH", "sec_type": "stock", "interval": "1d",
            "indicator": "macd", "start_date": start, "end_date": end, "limit": 30,
            "provider": provider}


def assert_observation(result, request, final_provider):
    assert result["success"] is True
    assert result["data"]["items"][0]["time"] == request["start_date"]
    assert result["data"]["items"][-1]["time"] == request["end_date"]
    assert result["data"]["items"][-1]["values"]["macd"] == (2 if final_provider == "akshare" else 3)
    assert result["data"]["meta"]["final_provider"] == final_provider
    assert result["meta"]["final_provider"] == final_provider


@pytest.fixture
def synthetic(monkeypatch, tmp_path):
    monkeypatch.setenv("CN_STOCK_MCP_CONFIG", str(tmp_path / "missing.json"))
    monkeypatch.setenv("ZHITU_TOKEN_CONFIG_PATH", str(tmp_path / "missing.json"))
    monkeypatch.setenv("ZHITU_TOKEN", "")
    monkeypatch.setenv("PROVIDER_PROXY_URL", "")
    monkeypatch.setenv("PROVIDER_TRUST_ENV", "false")
    monkeypatch.setenv("AKSHARE_ENABLED", "true")
    monkeypatch.setenv("ZHITU_ENABLED", "true")
    monkeypatch.setenv("ENABLE_PROVIDER_FALLBACK", "true")
    monkeypatch.setattr(TechnicalIndicatorUseCase, "_shared_indicator_cache", None)
    calls = []

    def observed(self, **request):
        calls.append((self.name, request["start"], request["end"]))
        return fixture_indicator(self, **request)

    monkeypatch.setattr(AKShareProvider, "get_indicator", observed)
    monkeypatch.setattr(ZhituProvider, "get_indicator", observed)
    return calls


def test_full_registry_keeps_start_and_end_dates_separate(synthetic):
    registry = create_server(profile_override="full")
    a = arguments()
    b = arguments(start="2026-03-15")
    c = arguments(end="2026-04-30")
    for request in (a, b, c, a):
        assert_observation(registry.call_tool("technical_indicator", request), request, "akshare")
    assert synthetic == [
        ("akshare", "2026-03-01", "2026-03-31"),
        ("akshare", "2026-03-15", "2026-03-31"),
        ("akshare", "2026-03-01", "2026-04-30"),
    ]


def test_full_registry_keeps_provider_choices_separate(synthetic):
    registry = create_server(profile_override="full")
    a, b = arguments(), arguments(provider="zhitu")
    for request in (a, b, a):
        assert_observation(registry.call_tool("technical_indicator", request), request, request["provider"])
    assert synthetic == [("akshare", "2026-03-01", "2026-03-31"), ("zhitu", "2026-03-01", "2026-03-31")]


def test_cached_results_do_not_bypass_disabled_provider_policy(synthetic, monkeypatch):
    request = arguments(provider="zhitu")
    first = create_server(profile_override="full")
    assert_observation(first.call_tool("technical_indicator", request), request, "zhitu")
    monkeypatch.setenv("ZHITU_ENABLED", "false")
    second = create_server(profile_override="full")
    assert_observation(second.call_tool("technical_indicator", request), request, "akshare")
    monkeypatch.setenv("AKSHARE_ENABLED", "false")
    third = create_server(profile_override="full")
    rejected = third.call_tool("technical_indicator", request)
    assert rejected["success"] is False
    assert rejected["data"] is None
    assert rejected["error"]["error_code"] == "PROVIDER_DISABLED"
    assert synthetic == [("zhitu", "2026-03-01", "2026-03-31"), ("akshare", "2026-03-01", "2026-03-31")]


def test_fallback_disabled_does_not_reuse_cached_fallback(synthetic, monkeypatch):
    def unavailable(self, **kwargs):
        raise ProviderError("PROVIDER_TIMEOUT", "synthetic upstream timeout", retryable=True)

    monkeypatch.setattr(ZhituProvider, "get_indicator", unavailable)
    request = arguments(provider="zhitu")
    before = create_server(profile_override="full")
    cached = before.call_tool("technical_indicator", request)
    assert_observation(cached, request, "akshare")
    assert cached["data"]["meta"]["used_fallback"] is True

    monkeypatch.setenv("ENABLE_PROVIDER_FALLBACK", "false")
    after = create_server(profile_override="full")
    rejected = after.call_tool("technical_indicator", request)
    assert rejected["success"] is False
    assert rejected["data"] is None
    assert rejected["error"]["error_code"] == "PROVIDER_TIMEOUT"


def test_real_stdio_keeps_indicator_windows_and_routes_separate(tmp_path):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    fixture = tmp_path / "indicator_fixture.py"
    fixture.write_text(
        "from cn_stock_mcp.providers.akshare_provider import AKShareProvider\n"
        "from cn_stock_mcp.providers.zhitu_provider import ZhituProvider\n"
        "from cn_stock_mcp.main import main\n"
        + inspect.getsource(fixture_indicator)
        + "\nAKShareProvider.get_indicator = fixture_indicator\n"
        "ZhituProvider.get_indicator = fixture_indicator\n"
        "main()\n", encoding="utf-8")
    env = {name: os.environ[name] for name in
           ("PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "TEMP", "TMP")
           if name in os.environ}
    env.update({
        "HOME": str(tmp_path), "USERPROFILE": str(tmp_path),
        "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src"),
        "CN_STOCK_MCP_CONFIG": str(tmp_path / "missing.json"),
        "TOOL_PROFILE": "full", "AKSHARE_ENABLED": "true", "ZHITU_ENABLED": "true",
        "ENABLE_PROVIDER_FALLBACK": "true", "ZHITU_TOKEN": "",
        "ZHITU_TOKEN_CONFIG_PATH": str(tmp_path / "missing.json"),
        "PROVIDER_PROXY_URL": "", "PROVIDER_TRUST_ENV": "false",
        "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8",
    })

    async def run():
        params = StdioServerParameters(command=sys.executable, args=[str(fixture), "--stdio"],
                                       cwd=str(tmp_path), env=env, encoding="utf-8")
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                tools = await session.list_tools()
                assert "technical_indicator" in {tool.name for tool in tools.tools}
                a, b = arguments(), arguments(start="2026-04-01", end="2026-04-30")
                c = arguments(start="2026-04-01", end="2026-04-30", provider="zhitu")
                for request in (a, b, c, a):
                    call = await session.call_tool("technical_indicator", request)
                    assert call.is_error is False
                    data = json.loads("\n".join(item.text for item in call.content))
                    assert call.structured_content == data
                    assert_observation(data, request, request["provider"])

    anyio.run(run)
