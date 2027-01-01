"""Synthetic data only: a common review date must come from every contributing card."""
import json
import sys
from pathlib import Path

import anyio
import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

REQUESTED = "2026-05-12"
BEFORE = "2026-05-11"

_FIXTURE = """
import socket
from types import SimpleNamespace
def reject(*args, **kwargs):
    raise AssertionError("synthetic fixture cannot reach an external provider")
socket.create_connection = socket.getaddrinfo = reject
socket.socket.connect = socket.socket.connect_ex = reject
from cn_stock_mcp.app.usecases.sector_lookup import SectorLookupUseCase
from cn_stock_mcp.app.usecases.stock_review import StockReviewUseCase
from cn_stock_mcp.main import main

days = {"600000.SH": "2026-05-11", "600036.SH": "2026-05-11",
        "600519.SH": "2026-05-12", "601318.SH": None, "600276.SH": "20260512"}
sectors = {"agreed": ["600000.SH", "600036.SH"], "mixed": ["600000.SH", "600519.SH"],
           "partial": ["600000.SH", "601318.SH"], "unavailable": ["601318.SH", "600276.SH"],
           "single before": ["600000.SH"], "single before 2": ["600036.SH"], "single requested": ["600519.SH"],
           "single missing": ["601318.SH"], "single invalid": ["600276.SH"]}
def lookup(self, request):
    chosen = sectors[request.sector_name][:request.limit]
    return {"items": [SimpleNamespace(symbol=symbol) for symbol in chosen],
            "source": "fixture", "total": len(chosen)}
def review(self, request):
    return {
        "symbol": request.symbol, "mode": "range_review" if request.start_date and request.end_date else "trade_date_review",
        "trade_date": days[request.symbol], "stats": {"return_pct": 1, "relative_strength_pct": 0},
        "benchmark": {"symbol": "000001.SH", "name": "fixture", "return_pct": 0,
                      "trade_date": "2026-05-12"},
    }
SectorLookupUseCase.execute = lookup
StockReviewUseCase.execute = review
main(["--stdio"])
"""

CASES = [
    ("agreed", ["600000.SH", "600036.SH"], ["single before", "single before 2"], BEFORE, [BEFORE], 2),
    ("mixed", ["600000.SH", "600519.SH"], ["single before", "single requested"], None, [BEFORE, REQUESTED], 2),
    ("partial", ["600000.SH", "601318.SH"], ["single before", "single missing"], None, [BEFORE], 1),
    ("unavailable", ["601318.SH", "600276.SH"], ["single missing", "single invalid"], None, [], 0),
]


@pytest.mark.parametrize("tool", ["sector_review", "watchlist_review", "sector_rotation_review"])
def test_common_date_and_freshness_use_agreed_observations_not_request_or_nested_benchmark(tmp_path, tool):
    root = Path(__file__).resolve().parents[1]
    params = StdioServerParameters(command=sys.executable, args=["-c", _FIXTURE], cwd=str(tmp_path),
        env={"HOME": str(tmp_path), "PYTHONPATH": str(root / "src"), "TOOL_PROFILE": "full",
             "CN_STOCK_MCP_CONFIG": str(tmp_path / "missing.json"), "ZHITU_ENABLED": "false"})
    async def run():
        with anyio.fail_after(45):
            async with stdio_client(params) as streams:
                async with ClientSession(*streams) as session:
                    await session.initialize()
                    async def call(args):
                        result = await session.call_tool(tool, args)
                        payload = result.structured_content
                        assert not result.is_error and payload["success"] and payload == json.loads(result.content[0].text), payload
                        return payload
                    for status, symbols, names, expected, observed, count in CASES:
                        args = {"trade_date": REQUESTED}
                        if tool == "sector_review":
                            args.update(sector_name=status, top_n=2, limit=2)
                        elif tool == "watchlist_review":
                            # A display subset must not hide another reviewed date.
                            args.update(symbols=symbols, top_n=1, return_mode="ranked_only")
                        else:
                            args.update(sector_names=names, top_n=1, member_top_n=1, limit=1)
                        response = await call(args)
                        data, freshness = response["data"], response["meta"]["freshness"]
                        assert data["requested_trade_date"] == REQUESTED
                        assert data["trade_date"] == expected
                        evidence = data["meta"]["trade_date_evidence"]
                        assert evidence["status"] == status
                        assert evidence["observed_trade_dates"] == observed
                        assert evidence["dated_reviewed_count"] == count
                        assert freshness["as_of"] == expected
                        assert freshness["status"] == ("dated" if expected else "unknown")
                        if expected is None:
                            assert "无法确认统一的实际复盘交易日" in data["summary"]
                    # Range requests cannot use nested dates as a verified common source date.
                    args = {"start_date": BEFORE, "end_date": REQUESTED}
                    if tool == "sector_review":
                        args.update(sector_name="mixed", top_n=2, limit=2)
                    elif tool == "watchlist_review":
                        args.update(symbols=["600000.SH", "600519.SH"])
                    else:
                        args.update(sector_names=["single before", "single requested"], limit=1)
                    response = await call(args)
                    assert response["data"]["trade_date"] is None
                    assert response["meta"]["freshness"]["as_of"] is None
                    if tool == "sector_rotation_review":
                        response = await call({"trade_date": REQUESTED, "sector_names": ["single before", "single requested"],
                                               "skip_member_detail": True, "limit": 1})
                        assert response["data"]["trade_date"] is None
                        assert response["meta"]["freshness"]["status"] == "unknown"
    anyio.run(run)
