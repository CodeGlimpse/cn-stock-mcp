"""A display limit must not change the observed watchlist sample."""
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
def reject(*args, **kwargs):
    raise AssertionError("the synthetic test must not reach an external provider")
socket.create_connection = socket.getaddrinfo = reject
socket.socket.connect = socket.socket.connect_ex = reject
from cn_stock_mcp.app.usecases.stock_review import StockReviewUseCase
from cn_stock_mcp.main import main
returns = {"600000.SH": 9, "600036.SH": 3, "000001.SZ": -18, "600519.SH": -30}
benchmarks = {
    "600000.SH": {"symbol": "fixture-index", "return_pct": 0, "return": 99},
    "600036.SH": {"symbol": "fixture-index", "return": 4},
    "000001.SZ": {"symbol": "fixture-index", "return_pct": None, "return": 88},
    "600519.SH": {"symbol": "fixture-index", "return_pct": True, "return": -30},
}
def review(self, request):
    value = returns[request.symbol]
    return {
        "symbol": request.symbol, "mode": "trade_date_review",
        "trade_date": "2026-05-07" if value < 0 else request.trade_date,
        "stats": {"return_pct": value, "relative_strength_pct": value,
                  "down_streak": 3 if value < 0 else 0,
                  "max_drawdown_pct": 12 if value == -30 else 6 if value < 0 else 1},
        "benchmark": benchmarks[request.symbol],
        "source": "omitted-fixture" if value < 0 else "visible-fixture",
    }
StockReviewUseCase.execute = review
main(["--stdio"])
"""

_SYMBOLS = ["600000.SH", "600036.SH", "000001.SZ", "600519.SH"]


@pytest.mark.parametrize("case", ["statistics", "sort", "filters", "benchmark", "date"])
def test_watchlist_display_scope_over_stdio(tmp_path, case):
    root = Path(__file__).resolve().parents[1]
    params = StdioServerParameters(
        command=sys.executable, args=["-c", _FIXTURE], cwd=str(tmp_path),
        env={"HOME": str(tmp_path), "PYTHONPATH": str(root / "src"), "TOOL_PROFILE": "full",
             "CN_STOCK_MCP_CONFIG": str(tmp_path / "missing.json"), "ZHITU_ENABLED": "false"},
    )

    async def run():
        with anyio.fail_after(40):
            async with stdio_client(params) as streams:
                async with ClientSession(*streams) as session:
                    await session.initialize()

                    async def call(**args):
                        payload = {"symbols": _SYMBOLS, "trade_date": "2026-05-08",
                                   "top_n": 1, "return_mode": "ranked_only", **args}
                        reply = await session.call_tool("watchlist_review", payload)
                        result = reply.structured_content
                        assert not reply.is_error and result == json.loads(reply.content[0].text) and result["success"], result
                        assert result["data"]["partial_failure"] is False
                        assert result["meta"]["freshness"]["status"] == "unknown"
                        assert result["meta"]["freshness"]["as_of"] is None
                        return result["data"]

                    if case == "statistics":
                        one = await call()
                        full = await call(return_mode="full")
                        assert one["reviewed_count"] == full["reviewed_count"] == 4
                        assert len(one["items"]) == 1 and len(full["items"]) == 4
                        # Compare existing metrics before requiring additive evidence.
                        for key in ("breadth", "stats", "sentiment", "benchmark_summary",
                                    "continuity", "structure", "rankings", "buckets"):
                            assert one[key] == full[key], key
                        assert Decimal(one["stats"]["avg_return"]) == -9
                        assert one["breadth"]["negative_count"] == 2
                        assert one["breadth"]["risk_alert_count"] == 2
                        assert one["laggards"][0]["symbol"] == "600519.SH"
                        assert one["buckets"]["risk_alerts"][0]["symbol"] == "600519.SH"
                        assert one["displayed_count"] == 1 and full["displayed_count"] == 4
                        assert one["meta"]["filtered_count"] == 4
                        assert one["meta"]["batch_review"]["aggregate_scope"] == "filtered_review_sample"
                        assert one["meta"]["batch_review"]["sources"] == ["omitted-fixture", "visible-fixture"]
                        assert "筛选后保留 4 只，展示 1 只" in one["summary"]
                    elif case == "sort":
                        one = await call(sort_by="return", descending=True)
                        other = await call(sort_by="return", descending=False)
                        assert one["items"][0]["symbol"] != other["items"][0]["symbol"]
                        for key in ("breadth", "stats", "sentiment", "benchmark_summary", "continuity", "structure"):
                            assert one[key] == other[key], key
                        assert one["meta"]["batch_review"]["sources"] == other["meta"]["batch_review"]["sources"]
                    elif case == "filters":
                        for cutoff, count, avg in ((0, 2, Decimal(6)), (99, 0, None)):
                            data = await call(min_return=cutoff)
                            value = data["stats"]["avg_return"]
                            assert (Decimal(value) if value is not None else None) == avg
                            assert data["reviewed_count"] == 4
                            assert data["meta"]["filtered_count"] == count
                            assert data["displayed_count"] == (1 if count else 0)
                            assert data["meta"]["batch_review"]["completed_count"] == 4
                            assert data["structure"]["coverage_ratio"] == count / 4
                            assert data["meta"]["batch_review"]["sources"] == (["visible-fixture"] if count else [])
                            assert data["breadth"]["negative_count"] == 0
                    elif case == "benchmark":
                        data = await call(return_mode="full")
                        assert Decimal(data["benchmark_summary"]["avg_benchmark_return"]) == 2
                        assert data["benchmark_summary"]["observed_benchmark_return_count"] == 2
                        assert data["benchmark_summary"]["dominant_member_count"] == 4
                    elif case == "date":
                        data = await call(min_return=0)
                        assert data["trade_date"] is None
                        evidence = data["meta"]["trade_date_evidence"]
                        assert evidence["status"] == "mixed"
                        assert evidence["basis"] == "all_reviewed_cards"
                        assert evidence["observed_trade_dates"] == ["2026-05-07", "2026-05-08"]

    anyio.run(run)


def test_watchlist_benchmark_counts_only_finite_observations():
    from cn_stock_mcp.app.usecases.watchlist_review import WatchlistReviewUseCase

    cards = [
        {"benchmark": {"symbol": "fixture", "return_pct": value}}
        for value in (0, 4, None, True, "4", float("nan"), float("inf"), 10**400)
    ]
    # An explicitly absent canonical value isn't replaced with a legacy value.
    cards.append({"benchmark": {"symbol": "fixture", "return_pct": None, "return": 50}})
    cards.append({"benchmark": {"symbol": "fixture", "return": 8}})
    usecase = WatchlistReviewUseCase.__new__(WatchlistReviewUseCase)
    result = usecase._build_benchmark_summary(cards)
    assert result["avg_benchmark_return"] == 4
    assert result["observed_benchmark_return_count"] == 3
    assert result["dominant_member_count"] == len(cards)
