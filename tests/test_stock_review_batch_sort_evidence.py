"""The batch summary ranks observed data, not a missing sort metric."""
import json
import os
import sys
from pathlib import Path

import anyio
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


_PROVIDER_FIXTURE = """
import socket
from cn_stock_mcp.app.usecases.stock_review import StockReviewUseCase
from cn_stock_mcp.main import main

def reject_network(*args, **kwargs):
    raise AssertionError("the synthetic test must not reach a provider")

socket.create_connection = socket.getaddrinfo = reject_network
socket.socket.connect = socket.socket.connect_ex = reject_network

relative_by_symbol = {"600519.SH": None, "600036.SH": 10.0, "601318.SH": 0.0, "600000.SH": -20.0}

def execute(self, request):
    observed = relative_by_symbol[request.symbol]
    return {
        "symbol": request.symbol,
        "mode": "range_review" if request.start_date else "trade_date_review",
        "stats": {"relative_strength_pct": observed, "return_pct": 2.0},
        "benchmark": {"comparison": {
            "status": "incomplete_endpoints" if observed is None else "aligned_endpoints",
        }},
        "summary": "synthetic single-stock review",
    }

StockReviewUseCase.execute = execute
main(["--stdio"])
"""


def test_batch_summary_uses_only_observed_values_over_mcp_stdio(tmp_path):
    root = Path(__file__).resolve().parents[1]
    env = {
        "PYTHONPATH": "" if os.environ.get("STOCK_TEST_USE_INSTALLED") == "1" else str(root / "src"),
        "CN_STOCK_MCP_CONFIG": str(tmp_path / "missing.json"),
        "AKSHARE_ENABLED": "true",
        "ZHITU_ENABLED": "false",
        "ENABLE_PROVIDER_FALLBACK": "false",
        "TOOL_PROFILE": "full",
    }
    params = StdioServerParameters(
        command=sys.executable, args=["-c", _PROVIDER_FIXTURE], cwd=str(tmp_path), env=env,
    )
    unknown, up, flat, down = "600519.SH", "600036.SH", "601318.SH", "600000.SH"
    basic = {"trade_date": "2026-05-07", "symbols": [unknown, up, flat, down], "sort_by": "relative_strength"}
    requests = [
        basic,
        {**basic, "descending": False},
        {**basic, "symbols": [unknown, flat]},
        {**basic, "sort_by": "volume_ratio"},
        {**basic, "top_n": 2},
        {**basic, "min_relative_strength": 0},
        {**basic, "min_relative_strength": 100},
        {"start_date": "2026-05-06", "end_date": "2026-05-07",
         "symbols": [unknown, up, flat, down], "sort_by": "relative_strength"},
    ]

    async def run():
        replies = []
        with anyio.fail_after(60):
            async with stdio_client(params) as streams:
                async with ClientSession(*streams) as session:
                    await session.initialize()
                    for arguments in requests:
                        reply = await session.call_tool("stock_review_batch", arguments)
                        assert not reply.is_error, reply.structured_content
                        payload = reply.structured_content
                        assert payload == json.loads(reply.content[0].text)
                        assert payload["success"], payload
                        assert not payload["data"]["partial_failure"], payload["data"]
                        replies.append(payload["data"])
        return replies

    desc, asc, single, unavailable, truncated, filtered, empty, range_review = anyio.run(run)
    assert [(i["symbol"], i["relative_strength"]) for i in desc["items"]] == [
        (up, "10.0"), (flat, "0.0"), (down, "-20.0"), (unknown, None),
    ]
    assert desc["items"][-1]["benchmark"]["comparison"]["status"] == "incomplete_endpoints"
    assert f"首位 {up}，末位 {down}" in desc["summary"], desc["summary"]
    assert f"首位 {down}，末位 {up}" in asc["summary"]
    assert f"仅 {flat} 有可用数据" in single["summary"]
    assert "首位" not in single["summary"] and "末位" not in single["summary"]
    assert "无可用数据" in unavailable["summary"]
    assert "首位" not in unavailable["summary"] and "末位" not in unavailable["summary"]
    assert f"首位 {up}，末位 {flat}" in truncated["summary"]
    assert f"首位 {up}，末位 {flat}" in filtered["summary"]
    assert empty["summary"] == "批量复盘无结果。"
    assert range_review["mode"] == "range_review"
    assert f"首位 {up}，末位 {down}" in range_review["summary"]
    for data, metric, observed, missing in (
        (desc, "relative_strength", 3, 1), (asc, "relative_strength", 3, 1), (single, "relative_strength", 1, 1),
        (unavailable, "volume_ratio", 0, 4), (truncated, "relative_strength", 2, 0),
        (filtered, "relative_strength", 2, 0), (empty, "relative_strength", 0, 0), (range_review, "relative_strength", 3, 1),
    ):
        assert data["meta"]["sort_metric_evidence"] == {
            "basis": "returned_cards",
            "metric": metric,
            "observed_count": observed,
            "missing_count": missing,
        }
        assert observed + missing == data["count"] == len(data["items"])
        if missing:
            assert f"{missing} 只缺少该指标" in data["summary"]
