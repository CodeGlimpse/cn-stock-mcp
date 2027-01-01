"""Sector summary has a stable filtered sample even when few cards are shown."""
import json
import sys
from decimal import Decimal
from pathlib import Path

import anyio
import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


_FIXTURE = """
import socket
from types import SimpleNamespace
def reject(*args, **kwargs):
    raise AssertionError("the synthetic test must not reach an external provider")
socket.create_connection = socket.getaddrinfo = reject
socket.socket.connect = socket.socket.connect_ex = reject
from cn_stock_mcp.app.usecases.sector_lookup import SectorLookupUseCase
from cn_stock_mcp.app.usecases.stock_review import StockReviewUseCase
from cn_stock_mcp.main import main

returns = {"600000.SH": 9, "600036.SH": 3, "000001.SZ": -18, "600519.SH": -30}
def lookup(self, request):
    return {"items": [SimpleNamespace(symbol=name) for name in list(returns)[:request.limit]], "source": "fixture"}
def review(self, request):
    value = returns[request.symbol]
    return {
        "symbol": request.symbol, "mode": "trade_date_review", "trade_date": "2026-05-07" if value < 0 else request.trade_date,
        "stats": {"return_pct": value, "relative_strength_pct": value},
        "source": "omitted-fixture" if value == -30 else "visible-fixture",
    }
SectorLookupUseCase.execute = lookup
StockReviewUseCase.execute = review
main(["--stdio"])
"""


@pytest.mark.parametrize("case", ["stats", "dates", "filters", "rotation"])
def test_sector_display_limit_does_not_bias_sample_over_stdio(tmp_path, case):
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
                        r = await session.call_tool(name, {"trade_date": "2026-05-08", **args})
                        payload = r.structured_content
                        assert not r.is_error and payload == json.loads(r.content[0].text) and payload["success"], payload
                        assert not payload["data"]["partial_failure"]
                        date = payload["data"]["trade_date"]
                        assert payload["meta"]["freshness"]["as_of"] == date
                        assert payload["meta"]["freshness"]["status"] == ("dated" if date else "unknown")
                        return payload["data"]
                    if case == "stats":
                        one = await call("sector_review", sector_name="Fixture", limit=3, top_n=1)
                        three = await call("sector_review", sector_name="Fixture", limit=3, top_n=3)
                        assert one["reviewed_count"] == three["reviewed_count"] == 3
                        assert [one["displayed_count"], three["displayed_count"]] == [1, 3]
                        for key in ("breadth", "stats", "structure", "sentiment", "benchmark_summary"):
                            assert one[key] == three[key]
                        assert Decimal(one["stats"]["avg_return"]) == -2
                        assert one["breadth"]["negative_count"] == 1 and one["laggards"][0]["symbol"] == "000001.SZ"
                    elif case == "dates":
                        one = await call("sector_review", sector_name="Fixture", limit=3, top_n=1)
                        three = await call("sector_review", sector_name="Fixture", limit=3, top_n=3)
                        for data in (one, three):
                            assert data["trade_date"] is None
                            assert data["meta"]["trade_date_evidence"]["status"] == "mixed"
                            assert data["meta"]["trade_date_evidence"]["basis"] == "filtered_review_sample"
                            assert data["meta"]["trade_date_evidence"]["dated_reviewed_count"] == 3
                            assert data["meta"]["trade_date_evidence"]["observed_trade_dates"] == ["2026-05-07", "2026-05-08"]
                    elif case == "filters":
                        for cutoff, count, avg in ((0, 2, Decimal(6)), (99, 0, None)):
                            data = await call("sector_review", sector_name="Fixture", limit=3, top_n=1, min_return=cutoff)
                            assert data["reviewed_count"] == count and data["displayed_count"] == (1 if count else 0)
                            assert data["meta"]["batch_review"]["completed_count"] == 3
                            metric = data["stats"]["avg_return"]
                            assert (Decimal(metric) if metric is not None else None) == avg
                            assert data["trade_date"] == ("2026-05-08" if count else None)
                            assert data["meta"]["trade_date_evidence"]["dated_reviewed_count"] == count
                    elif case == "rotation":
                        rotation = await call("sector_rotation_review", sector_names=["Fixture A", "Fixture B"], member_top_n=1, limit=4)
                        assert all(item["reviewed_count"] == 4 for item in rotation["items"])
                        assert all(len(item["leaders"]) == 1 and item["laggards"][0]["symbol"] == "600519.SH"
                                   for item in rotation["items"])
                        assert all(item["source"]["batch_review"] == ["omitted-fixture", "visible-fixture"]
                                   for item in rotation["items"])
    anyio.run(run)

