"""Verify the canonical benchmark result survives sector aggregation and MCP."""
import json
import sys
from decimal import Decimal
from pathlib import Path

import anyio
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


_FIXTURE = """
import socket
from types import SimpleNamespace
def reject(*args, **kwargs):
    raise AssertionError("fixture cannot reach an external provider")
socket.create_connection = socket.getaddrinfo = reject
socket.socket.connect = socket.socket.connect_ex = reject
from cn_stock_mcp.app.usecases.sector_lookup import SectorLookupUseCase
from cn_stock_mcp.app.usecases.stock_review import StockReviewUseCase
from cn_stock_mcp.main import main

samples = {
    "600000.SH": {"return_pct": 0},
    "600036.SH": {"return_pct": 4},
    "600519.SH": {"return_pct": None},
    "601318.SH": {"return_pct": None, "return": 99},
    "600276.SH": {"return": 3},
    "600309.SH": {"return_pct": "unavailable", "return": 88},
}
sectors = {
    "fixture observed": ["600000.SH", "600036.SH", "600519.SH"],
    "fixture ties": ["600000.SH"],
    "fixture blank": ["601318.SH"],
    "fixture legacy": ["600276.SH"],
    "fixture invalid": ["600309.SH"],
}
def lookup(self, request):
    return {"items": [SimpleNamespace(symbol=symbol) for symbol in sectors[request.sector_name]]}
def review(self, request):
    return {
        "symbol": request.symbol, "mode": "trade_date_review", "trade_date": request.trade_date,
        "stats": {"return_pct": 1, "relative_strength_pct": 0},
        "benchmark": {"symbol": "000001.SH", "name": "fixture benchmark", **samples[request.symbol]},
    }
SectorLookupUseCase.execute = lookup
StockReviewUseCase.execute = review
main(["--stdio"])
"""


def test_sector_benchmark_uses_measured_canonical_returns_over_stdio(tmp_path):
    root = Path(__file__).resolve().parents[1]
    params = StdioServerParameters(
        command=sys.executable, args=["-c", _FIXTURE], cwd=str(tmp_path),
        env={"HOME": str(tmp_path), "PYTHONPATH": str(root / "src"), "TOOL_PROFILE": "full",
             "CN_STOCK_MCP_CONFIG": str(tmp_path / "missing.json"), "ZHITU_ENABLED": "false"},
    )
    async def run():
        with anyio.fail_after(30):
            async with stdio_client(params) as streams:
                async with ClientSession(*streams) as session:
                    await session.initialize()

                    async def call(name, **args):
                        result = await session.call_tool(name, {"trade_date": "2026-05-08", **args})
                        payload = result.structured_content
                        assert not result.is_error and payload == json.loads(result.content[0].text) and payload["success"], payload
                        assert not payload["data"]["partial_failure"]
                        return payload["data"]

                    for key, count, expectation in (
                        ("observed", 2, 2), ("ties", 1, 0), ("blank", 0, None),
                        ("legacy", 1, 3), ("invalid", 0, None),
                    ):
                        data = await call("sector_review", sector_name="fixture " + key)
                        benchmark = data["benchmark_summary"]
                        value = benchmark["avg_benchmark_return"]
                        assert (Decimal(value) if value is not None else None) == expectation
                        assert benchmark["observed_benchmark_return_count"] == count
                        assert benchmark["dominant_benchmark_symbol"] == "000001.SH"

                    rotation = await call("sector_rotation_review", sector_names=["fixture observed", "fixture ties"])
                    by_name = {item["sector_name"]: item["benchmark_summary"] for item in rotation["items"]}
                    assert Decimal(by_name["fixture observed"]["avg_benchmark_return"]) == 2
                    assert Decimal(by_name["fixture ties"]["avg_benchmark_return"]) == 0
                    assert Decimal(rotation["benchmark_summary"]["avg_benchmark_return"]) == 1

    anyio.run(run)
