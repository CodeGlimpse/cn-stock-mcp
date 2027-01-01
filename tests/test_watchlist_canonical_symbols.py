"""One watchlist card and one member contribution per normalized stock code."""
import json
import sys
from decimal import Decimal
from pathlib import Path

import anyio
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


_FIXTURE = """
import socket
def reject_network(*args, **kwargs):
    raise AssertionError("local stock fixtures cannot reach external services")
socket.create_connection = socket.getaddrinfo = reject_network
socket.socket.connect = socket.socket.connect_ex = reject_network
from cn_stock_mcp.app.services.symbol_resolver import SymbolResolver
from cn_stock_mcp.app.usecases.stock_review import StockReviewUseCase
from cn_stock_mcp.main import main

def review(self, request):
    canonical = SymbolResolver().resolve(request.symbol, "stock").symbol
    return {
        "symbol": canonical,
        "mode": "range_review" if request.start_date else "trade_date_review",
        "stats": {"return_pct": 9.0 if canonical == "600000.SH" else 0.0},
    }
StockReviewUseCase.execute = review
main(["--stdio"])
"""


def test_watchlist_aliases_are_not_independent_members_over_stdio(tmp_path):
    root = Path(__file__).resolve().parents[1]
    params = StdioServerParameters(
        command=sys.executable, args=["-c", _FIXTURE], cwd=str(tmp_path),
        env={"HOME": str(tmp_path), "PYTHONPATH": str(root / "src"), "TOOL_PROFILE": "full",
             "CN_STOCK_MCP_CONFIG": str(tmp_path / "missing.json"), "ZHITU_ENABLED": "false"},
    )
    aliases = ["600000", "sh600000", "600000.SH", "SZ000001", "000001.sz"]
    unique = ["600000.SH", "000001.SZ"]
    async def run():
        with anyio.fail_after(30):
            async with stdio_client(params) as streams:
                async with ClientSession(*streams) as session:
                    await session.initialize()
                    for dates in ({"trade_date": "2026-05-08"}, {"start_date": "2026-05-06", "end_date": "2026-05-08"}):
                        for mode, size in (("full", 2), ("ranked_only", 1)):
                            result = await session.call_tool("watchlist_review", {
                                **dates, "symbols": aliases, "return_mode": mode, "sort_by": "return", "top_n": 1,
                            })
                            payload = result.structured_content
                            assert not result.is_error, payload
                            assert payload == json.loads(result.content[0].text) and payload["success"]
                            data = payload["data"]
                            assert not data["partial_failure"]
                            assert data["member_count"] == data["reviewed_count"] == 2
                            assert data["meta"]["batch_review"]["total_symbols"] == 2
                            assert data["meta"]["watchlist"]["requested_symbols"] == aliases
                            assert data["meta"]["watchlist"]["resolved_symbols"] == unique
                            assert [card["symbol"] for card in data["items"]] == unique[:size]
                            assert data["displayed_count"] == size
                            assert data["meta"]["filtered_count"] == 2
                            assert Decimal(data["stats"]["avg_return"]) == Decimal("4.5")
    anyio.run(run)
