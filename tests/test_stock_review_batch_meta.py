from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import anyio
import pytest

import cn_stock_mcp
from cn_stock_mcp.server.schemas import StockReviewBatchRequest
from cn_stock_mcp.app.usecases.stock_review_batch import StockReviewBatchUseCase


class _Single:
    def execute(self, req):
        mapping = {
            "600519.SH": {"relative_strength_pct": -3.0, "return_pct": -5.0, "max_drawdown_pct": 9.0, "volume_ratio": 1.2, "up_streak": 0, "down_streak": 2},
            "000001.SZ": {"relative_strength_pct": 2.5, "return_pct": 3.0, "max_drawdown_pct": 2.0, "volume_ratio": 0.9, "up_streak": 2, "down_streak": 0},
            "300750.SZ": {"relative_strength_pct": 5.0, "return_pct": 8.0, "max_drawdown_pct": 4.0, "volume_ratio": 1.5, "up_streak": 3, "down_streak": 0},
        }
        stats = mapping[req.symbol]
        return {
            "symbol": req.symbol,
            "mode": "trade_date_review",
            "trade_date": req.trade_date,
            "latest_bar": type("Bar", (), {"close": 100.0})(),
            "benchmark": {"symbol": "000001.SH", "name": "上证指数"},
            "stats": stats,
            "summary": f"summary for {req.symbol}",
            "source": "akshare",
        }


def test_stock_review_batch_sorts_by_relative_strength_desc():
    uc = StockReviewBatchUseCase()
    uc.single = _Single()

    req = type(
        "Req",
        (),
        {
            "symbols": ["600519.SH", "000001.SZ", "300750.SZ"],
            "trade_date": "2026-05-01",
            "start_date": None,
            "end_date": None,
            "adjust": "none",
            "provider": "akshare",
            "sort_by": "relative_strength",
            "descending": True,
            "top_n": 2,
            "min_relative_strength": None,
            "min_return": None,
            "max_drawdown_limit": None,
            "min_volume_ratio": None,
        },
    )()

    result = uc.execute(req)

    assert result["count"] == 2
    assert result["items"][0]["symbol"] == "300750.SZ"
    assert result["items"][1]["symbol"] == "000001.SZ"
    assert "high_volume" in result["items"][0]["tags"]
    assert result["groups"]["strong_candidates"] >= 1
    assert result["summary"]


def test_stock_review_batch_applies_filters():
    uc = StockReviewBatchUseCase()
    uc.single = _Single()

    req = type(
        "Req",
        (),
        {
            "symbols": ["600519.SH", "000001.SZ", "300750.SZ"],
            "trade_date": "2026-05-01",
            "start_date": None,
            "end_date": None,
            "adjust": "none",
            "provider": "akshare",
            "sort_by": "return",
            "descending": True,
            "top_n": 5,
            "min_relative_strength": 1.0,
            "min_return": 1.0,
            "max_drawdown_limit": 5.0,
            "min_volume_ratio": 1.0,
        },
    )()

    result = uc.execute(req)

    assert result["count"] == 1
    assert result["items"][0]["symbol"] == "300750.SZ"


def test_stock_review_batch_keeps_input_order_for_error_collection_with_concurrency():
    class _SingleMaybeFail:
        def execute(self, req):
            if req.symbol == "000001.SZ":
                raise Exception("boom")
            stats = {
                "relative_strength_pct": 1.0,
                "return_pct": 2.0,
                "max_drawdown_pct": 1.0,
                "volume_ratio": 1.0,
                "up_streak": 0,
                "down_streak": 0,
            }
            return {
                "symbol": req.symbol,
                "mode": "trade_date_review",
                "trade_date": req.trade_date,
                "latest_bar": type("Bar", (), {"close": 100.0})(),
                "benchmark": {"symbol": "000001.SH", "name": "上证指数"},
                "stats": stats,
                "summary": f"summary for {req.symbol}",
                "source": "akshare",
            }

    uc = StockReviewBatchUseCase()
    original_run_single = uc._run_single

    def _fake_run_single(symbol, request):
        req = type(
            "Req",
            (),
            {
                "symbol": symbol,
                "trade_date": request.trade_date,
                "start_date": request.start_date,
                "end_date": request.end_date,
                "adjust": request.adjust,
                "provider": request.provider,
            },
        )()
        try:
            return _SingleMaybeFail().execute(req)
        except Exception as exc:
            return exc

    uc._run_single = _fake_run_single

    req = type(
        "Req",
        (),
        {
            "symbols": ["600519.SH", "000001.SZ", "300750.SZ"],
            "trade_date": "2026-05-01",
            "start_date": None,
            "end_date": None,
            "adjust": "none",
            "provider": "akshare",
            "sort_by": "return",
            "descending": True,
            "top_n": 5,
            "min_relative_strength": None,
            "min_return": None,
            "max_drawdown_limit": None,
            "min_volume_ratio": None,
        },
    )()

    result = uc.execute(req)

    assert result["partial_failure"] is True
    assert result["errors"][0]["symbol"] == "000001.SZ"
    uc._run_single = original_run_single


@pytest.mark.parametrize(
    ("values", "top_n", "descending", "expected_order", "numeric", "omitted"),
    [
        ([2.0, 2.0, None], 3, True, [0, 1, 2], 2, 0),
        ([0.0, -5.0, 8.0], 2, True, [2, 0], 2, 1),
        ([0.0, -5.0, 8.0], 2, False, [1, 0], 2, 1),
        ([None, None, None], 3, True, [0, 1, 2], 0, 0),
        ([float("inf"), 0.0, float("-inf")], 3, True, [0, 1, 2], 1, 0),
    ],
)
def test_batch_summary_reports_coverage_without_naming_ranked_symbols(
    values, top_n, descending, expected_order, numeric, omitted,
):
    symbols = ["600519.SH", "000001.SZ", "300750.SZ"]
    by_symbol = dict(zip(symbols, values, strict=True))

    def review(request):
        return {
            "symbol": request.symbol, "mode": "range_review",
            "start_date": request.start_date, "end_date": request.end_date,
            "stats": {"return_pct": by_symbol[request.symbol]},
            # The requested calendar boundaries agree, but returned bars can be shorter.
            "windows": {"daily": [
                SimpleNamespace(time="2026-09-03"),
                SimpleNamespace(time="2026-09-07" if request.symbol == symbols[0] else "2026-09-08"),
            ]},
            "source": "akshare",
        }

    usecase = StockReviewBatchUseCase()
    usecase.single = SimpleNamespace(execute=review)
    response = usecase.execute(StockReviewBatchRequest(
        symbols=symbols, start_date="2026-09-03", end_date="2026-09-08",
        sort_by="return", descending=descending, top_n=top_n,
    ))
    assert [item["symbol"] for item in response["items"]] == [symbols[i] for i in expected_order]
    assert [item["return"] for item in response["items"]] == [values[i] for i in expected_order]
    assert "首位" not in response["summary"] and "末位" not in response["summary"]
    assert not any(symbol in response["summary"] for symbol in symbols)
    assert "不等同于同区间排名" in response["summary"]
    assert response["meta"]["sort_metric_evidence"] == {
        "field": "return", "returned_with_numeric_value": numeric,
        "returned_without_numeric_value": len(expected_order) - numeric,
        "omitted_by_top_n": omitted, "sample_comparability": "not_verified",
    }


def test_batch_summary_survives_the_real_stdio_transport(tmp_path):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    fixture = tmp_path / "synthetic_report_server.py"
    fixture.write_text(
        """import anyio
from types import SimpleNamespace
from cn_stock_mcp.app.usecases.stock_review import StockReviewUseCase
from cn_stock_mcp.server.stdio_server import build_fastmcp_server, run_stdio_server

def review(self, request):
    number = {"000001.SZ": 0.0, "600519.SH": 0.0, "300750.SZ": None}[request.symbol]
    return {
        "symbol": request.symbol, "mode": "trade_date_review", "trade_date": request.trade_date,
        "latest_bar": SimpleNamespace(close=10.0), "stats": {"relative_strength_pct": number},
        "source": "akshare",
    }

StockReviewUseCase.execute = review
anyio.run(run_stdio_server, build_fastmcp_server())
""",
        encoding="utf-8",
    )

    async def call():
        params = StdioServerParameters(
            command=sys.executable, args=[str(fixture)], cwd=str(tmp_path),
            env={
                "PYTHONPATH": str(Path(cn_stock_mcp.__file__).resolve().parents[1]),
                "CN_STOCK_MCP_CONFIG": str(tmp_path / "no-provider-config.json"),
                "TOOL_PROFILE": "full", "AKSHARE_ENABLED": "false", "ZHITU_ENABLED": "false",
            },
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as client:
                await client.initialize()
                return await client.call_tool("stock_review_batch", {
                    "symbols": ["000001.SZ", "600519.SH", "300750.SZ"],
                    "trade_date": "2026-09-08", "top_n": 2,
                })

    reply = anyio.run(call)
    assert not reply.is_error
    envelope = json.loads(reply.content[0].text)
    assert reply.structured_content == envelope
    assert envelope["success"] is True
    data = envelope["data"]
    # The shared serializer keeps finite zero scores as JSON numbers.
    observed_scores = [item["relative_strength"] for item in data["items"]]
    assert observed_scores == [0.0, 0.0]
    assert all(type(score) is float for score in observed_scores)
    assert "首位" not in data["summary"] and "末位" not in data["summary"]
    assert data["meta"]["sort_metric_evidence"] == {
        "field": "relative_strength", "returned_with_numeric_value": 2,
        "returned_without_numeric_value": 0, "omitted_by_top_n": 1,
        "sample_comparability": "not_verified",
    }
