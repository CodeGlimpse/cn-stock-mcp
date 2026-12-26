"""Synthetic transport tests for order-book cache and provider policy."""
import json
import sys
from pathlib import Path

import anyio
import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


_FIXTURE = """
import socket
import sys

def deny(*args, **kwargs):
    raise AssertionError("synthetic order book cannot reach network")
socket.create_connection = socket.getaddrinfo = deny
socket.socket.connect = socket.socket.connect_ex = deny

from cn_stock_mcp.infra.config import get_settings
from cn_stock_mcp.main import main
from cn_stock_mcp.providers.zhitu_provider import ZhituProvider
from cn_stock_mcp.app.services import provider_router
from cn_stock_mcp.app.services.cache_service import CacheService
from cn_stock_mcp.app.usecases.stock_orderbook import OrderbookUseCase

settings = get_settings()
settings.zhitu_enabled = sys.argv[1] != "disabled_cold"
provider_router.get_settings = lambda: settings
OrderbookUseCase._shared_orderbook_cache = CacheService(maxsize=8, ttl=120)
calls = 0

def fake_get_json(self, path, params=None):
    global calls
    assert settings.zhitu_enabled and path == "/tech/real/mmwp/688001"
    calls += 1
    if sys.argv[1] == "disabled_warm":
        settings.zhitu_enabled = False
    return {"t": "2026-05-07 14:35:19", "pb1": 20 + calls, "vb1": 111, "ps1": 22 + calls, "vs1": 112}

ZhituProvider._get_json = fake_get_json
main(["--stdio"])
"""


@pytest.mark.parametrize("mode", ["disabled_cold", "disabled_warm", "enabled_warm"])
def test_orderbook_cache_respects_enabled_provider(tmp_path, mode):
    root = Path(__file__).resolve().parents[1]
    params = StdioServerParameters(command=sys.executable, args=["-c", _FIXTURE, mode],
        cwd=str(tmp_path), env={"HOME": str(tmp_path), "PYTHONPATH": str(root / "src"),
        "CN_STOCK_MCP_CONFIG": str(tmp_path / "missing.json"), "TOOL_PROFILE": "full"})

    async def run():
        with anyio.fail_after(30):
            async with stdio_client(params) as streams:
                async with ClientSession(*streams) as session:
                    await session.initialize()

                    async def request(provider=None):
                        args = {"symbol": "688001.SH", "sec_type": "stock"}
                        if provider:
                            args["provider"] = provider
                        response = await session.call_tool("stock_orderbook", args)
                        payload = response.structured_content
                        assert payload == json.loads(response.content[0].text)
                        return payload

                    first = None
                    if mode != "disabled_cold":
                        first = await request()
                        assert first["success"] is True
                        assert first["data"]["source"] == "zhitu"
                        assert float(first["data"]["bids"][0]["price"]) == 21

                    if mode == "enabled_warm":
                        for provider in ("zhitu", None):
                            repeat = await request(provider)
                            assert repeat["success"] is True
                            assert repeat["data"] == first["data"]
                    else:
                        for _ in range(2):
                            blocked = await request("zhitu")
                            assert blocked["success"] is False
                            assert blocked["data"] is None
                            assert blocked["error"]["retryable"] is False
                            assert blocked["error"]["error_code"] == "PROVIDER_DISABLED"
    anyio.run(run)
