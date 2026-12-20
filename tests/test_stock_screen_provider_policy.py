"""Real stdio envelopes for a disabled screening source, with no network."""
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
    raise AssertionError("synthetic stock screen cannot reach network")
socket.create_connection = socket.getaddrinfo = deny
socket.socket.connect = socket.socket.connect_ex = deny

from cn_stock_mcp.infra.config import get_settings
from cn_stock_mcp.main import main
from cn_stock_mcp.providers.akshare_provider import AKShareProvider
from cn_stock_mcp.app.services import provider_router
from cn_stock_mcp.app.services.cache_service import CacheService
from cn_stock_mcp.app.usecases.stock_screen import StockScreenUseCase

settings = get_settings()
settings.akshare_enabled = sys.argv[1] == "warm"
settings.zhitu_enabled = False
provider_router.get_settings = lambda: settings
StockScreenUseCase._shared_spot_cache = CacheService(maxsize=4, ttl=120)
calls = 0

def fake_quote(self):
    global calls
    assert settings.akshare_enabled and calls == 0
    calls += 1
    # Model a process that already has rows when policy is disabled.
    settings.akshare_enabled = False
    return [{"代码": "sh600000", "名称": "SYNTHETIC_SCREEN_ONLY",
             "最新价": 10, "涨跌幅": 0, "时间戳": "15:00:00"}]

AKShareProvider.get_a_share_spot_all = fake_quote
main(["--stdio"])
"""


@pytest.mark.parametrize("mode", ["cold", "warm"])
def test_disabled_source_is_rejected_even_with_a_warm_screen_cache(tmp_path, mode):
    root = Path(__file__).resolve().parents[1]
    params = StdioServerParameters(
        command=sys.executable, args=["-c", _FIXTURE, mode], cwd=str(tmp_path),
        env={"HOME": str(tmp_path), "PYTHONPATH": str(root / "src"),
             "CN_STOCK_MCP_CONFIG": str(tmp_path / "missing.json"),
             "TOOL_PROFILE": "full"},
    )

    async def run():
        with anyio.fail_after(30):
            async with stdio_client(params) as streams:
                async with ClientSession(*streams) as session:
                    await session.initialize()
                    if mode == "warm":
                        first = await session.call_tool("stock_screen", {"top_n": 1})
                        assert first.structured_content["success"]
                        assert first.structured_content["data"]["total_before_filter"] == 1
                    for _ in range(2):
                        result = await session.call_tool("stock_screen", {"top_n": 1})
                        payload = result.structured_content
                        assert payload == json.loads(result.content[0].text)
                        assert payload["success"] is False
                        assert payload["data"] is None
                        assert payload["error"]["error_code"] == "PROVIDER_DISABLED"
                        assert payload["error"]["retryable"] is False
                        assert "SYNTHETIC_SCREEN_ONLY" not in json.dumps(payload)

    anyio.run(run)
