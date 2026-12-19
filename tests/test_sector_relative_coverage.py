"""An unmeasured benchmark comparison is not a measured tie or shortfall."""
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
    raise AssertionError("synthetic fixture may not contact providers")

socket.create_connection = socket.getaddrinfo = reject
socket.socket.connect = socket.socket.connect_ex = reject
from cn_stock_mcp.app.usecases.sector_lookup import SectorLookupUseCase
from cn_stock_mcp.app.usecases.stock_review import StockReviewUseCase
from cn_stock_mcp.main import main

rs = {"600000.SH": 2, "600036.SH": 1, "600519.SH": None, "600276.SH": 0, "600309.SH": -1}
sectors = {
    "mixed": ["600000.SH", "600036.SH", "600519.SH"],
    "missing": ["600519.SH"],
    "tie": ["600276.SH"],
    "known": ["600000.SH", "600309.SH"],
}
def lookup(self, request):
    return {"items": [SimpleNamespace(symbol=s) for s in sectors[request.sector_name]]}
def review(self, request):
    return {
        "mode": "trade_date_review",
        "trade_date": request.trade_date,
        "symbol": request.symbol,
        "stats": {"return_pct": 3, "relative_strength_pct": rs[request.symbol]},
        "benchmark": {"symbol": "000001.SH", "return_pct": {"600000.SH": 0, "600036.SH": 4}.get(request.symbol)},
        "source": "source-" + request.symbol,
    }
SectorLookupUseCase.execute = lookup
StockReviewUseCase.execute = review
main(["--stdio"])
"""

def test_relative_coverage_over_stdio(tmp_path):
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

                    for name, count, ratio in (("mixed", 2, None), ("missing", 0, None),
                                               ("tie", 1, 0), ("known", 2, Decimal(".5"))):
                        data = await call("sector_review", sector_name=name, limit=5, top_n=5)
                        assert data["structure"]["stronger_ratio"] == data["rotation"]["outperform_ratio"]
                        raw = data["rotation"]["outperform_ratio"]
                        assert (Decimal(raw) if raw is not None else None) == ratio
                        assert data["breadth"]["benchmark_comparison_count"] == count
                        assert Decimal(data["stats"]["avg_return"]) == 3
                        if name == "mixed":
                            assert Decimal(data["stats"]["avg_relative_strength"]) == Decimal("1.5")
                            assert not {"benchmark_outperform", "broad_strength"} & set(data["structure"]["tags"])
                    limited = await call("sector_review", sector_name="mixed", limit=5, top_n=1)
                    assert (limited["reviewed_count"], limited["displayed_count"]) == (3, 1)
                    assert limited["breadth"]["benchmark_comparison_count"] == 2
                    assert limited["structure"]["stronger_ratio"] is None
                    assert limited["benchmark_summary"]["observed_benchmark_return_count"] == 2
                    assert Decimal(limited["benchmark_summary"]["avg_benchmark_return"]) == 2
                    data = await call("sector_rotation_review", sector_names=["mixed", "missing", "tie", "known"],
                                      sort_by="stronger_ratio", limit=5, member_top_n=1)
                    assert [x["sector_name"] for x in data["items"][:2]] == ["known", "tie"]
                    cards = {x["sector_name"]: x for x in data["items"]}
                    assert cards["mixed"]["stronger_ratio"] is None
                    assert cards["mixed"]["reviewed_count"] == 3 and len(cards["mixed"]["leaders"]) == 1
                    assert cards["mixed"]["benchmark_summary"] == limited["benchmark_summary"]
                    assert cards["mixed"]["source"]["batch_review"] == [
                        "source-600000.SH", "source-600036.SH", "source-600519.SH",
                    ]
                    assert cards["missing"]["stronger_ratio"] is None
                    assert Decimal(cards["tie"]["stronger_ratio"]) == 0
                    assert Decimal(cards["known"]["stronger_ratio"]) == Decimal(".5")
                    assert data["stats"]["sector_stronger_ratio_observed_count"] == 2
                    assert Decimal(data["stats"]["avg_sector_stronger_ratio"]) == Decimal(".25")
                    assert "mixed" not in {x["sector_name"] for x in data["buckets"]["broad_strength_sectors"]}
    anyio.run(run)
