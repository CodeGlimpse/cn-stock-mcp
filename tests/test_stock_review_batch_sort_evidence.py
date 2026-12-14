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
import pandas as pd
import cn_stock_mcp.providers.akshare_provider as akp
from cn_stock_mcp.main import main

def reject_network(*args, **kwargs):
    raise AssertionError("the synthetic test must not reach a provider")

socket.create_connection = socket.getaddrinfo = reject_network
socket.socket.connect = socket.socket.connect_ex = reject_network

start, end, after = "2026-05-06", "2026-05-07", "2026-05-08"
last_closes = {
    "sh600519": [9, 11],  # Same session, contradictory close.
    "sh600036": [11],
    "sh601318": [10],  # True zero return.
    "sh600000": [8],
    "sh600050": [11],  # Another true +10%.
    "sh600028": [8],   # Another true -20%.
    "sh601288": [10],  # Another true zero.
}

def bar(day, close):
    return dict(date=day, open=10, high=13, low=8, close=close, volume=100)

def tx(**kwargs):
    symbol = kwargs["symbol"]
    rows = [bar(start, 10), *(bar(end, n) for n in last_closes[symbol])]
    latest = {"sh600036": 12, "sh601318": 10}.get(symbol)
    if latest is not None:
        rows.append(bar(after, latest))
    return pd.DataFrame(rows)

def totals(**kwargs):
    return pd.DataFrame([dict(date=date, amount=1000) for date in (start, end, after)])

def calendar():
    return pd.DataFrame({"trade_date": [start, end, after]})

def index(**kwargs):
    return pd.DataFrame([{"日期": date, "收盘": 100} for date in (start, end, after)])

akp.ak.stock_zh_a_hist_tx = tx
akp.ak.stock_zh_a_hist_sina = akp.ak.stock_zh_a_daily = totals
akp.ak.calendar_trade_date_hist_sina = akp.ak.tool_trade_date_hist_sina = calendar
akp.ak.index_zh_hist_em = akp.ak.index_zh_a_hist = index
main(["--stdio"])
"""


def _call_batch(tmp_path, requests):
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

    return anyio.run(run)


def test_batch_summary_uses_only_observed_values_on_installed_mcp_stdio(tmp_path):
    unknown, up, flat, down = "600519.SH", "600036.SH", "601318.SH", "600000.SH"
    basic = {"trade_date": "2026-05-07", "symbols": [unknown, up, flat, down], "sort_by": "return"}
    extended = {"start_date": "2026-05-06", "end_date": "2026-05-08",
                "symbols": [unknown, up, flat, down], "sort_by": "return"}
    requests = [
        basic,
        {**basic, "descending": False},
        {**basic, "symbols": [unknown, flat]},
        {**basic, "sort_by": "volume_ratio"},
        {**basic, "top_n": 2},
        {**basic, "min_return": 0},
        {**basic, "min_return": 100},
        {"start_date": "2026-05-06", "end_date": "2026-05-07",
         "symbols": [unknown, up, flat, down], "sort_by": "return"},
        extended,
        {**extended, "top_n": 2},
    ]

    (desc, asc, single, unavailable, truncated, filtered, empty, range_review, mixed, aligned) = _call_batch(tmp_path, requests)
    assert [(i["symbol"], i["return"]) for i in desc["items"]] == [
        (up, 10.0), (flat, 0.0), (down, -20.0), (unknown, None),
    ]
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
    assert range_review["meta"]["range_sample_evidence"]["status"] == "agreed"
    assert f"首位 {up}，末位 {down}" in range_review["summary"]

    assert [(i["symbol"], i["return"]) for i in mixed["items"]] == [
        (up, 20.0), (flat, 0.0), (down, -20.0), (unknown, None),
    ]
    assert "首位" not in mixed["summary"] and "末位" not in mixed["summary"], mixed["summary"]
    assert "实际日线区间不一致" in mixed["summary"]
    mixed_bounds = mixed["meta"]["sort_metric_evidence"]["range_boundaries"]
    assert mixed_bounds == {
        "basis": "returned_cards_with_observed_sort_metric",
        "status": "mixed", "sample_card_count": 3, "dated_card_count": 3,
        "missing_effective_boundary_count": 1,
        "observed_ranges": [
            {"start_date": "2026-05-06", "end_date": "2026-05-07"},
            {"start_date": "2026-05-06", "end_date": "2026-05-08"},
        ],
    }
    assert mixed["meta"]["range_sample_evidence"]["sample_card_count"] == 4
    assert mixed["meta"]["source_date"] == "2026-05-08"
    assert f"首位 {up}，末位 {flat}" in aligned["summary"]
    assert aligned["meta"]["sort_metric_evidence"]["range_boundaries"]["status"] == "agreed"
    for data, metric, observed, missing in (
        (desc, "return", 3, 1), (asc, "return", 3, 1), (single, "return", 1, 1),
        (unavailable, "volume_ratio", 0, 4), (truncated, "return", 2, 0),
        (filtered, "return", 2, 0), (empty, "return", 0, 0), (range_review, "return", 3, 1),
        (mixed, "return", 3, 1), (aligned, "return", 2, 0),
    ):
        evidence = dict(data["meta"]["sort_metric_evidence"])
        range_bounds = evidence.pop("range_boundaries", None)
        assert (range_bounds is not None) == (data["mode"] == "range_review")
        assert evidence == {
            "basis": "returned_cards",
            "metric": metric,
            "observed_count": observed,
            "missing_count": missing,
        }
        assert observed + missing == data["count"] == len(data["items"])
        if missing:
            assert f"{missing} 只缺少该指标" in data["summary"]


def test_batch_summary_marks_equal_boundaries_and_an_unreturned_tie(tmp_path):
    up, same_up = "600036.SH", "600050.SH"
    flat, same_flat = "601318.SH", "601288.SH"
    down, same_down = "600000.SH", "600028.SH"
    missing = "600519.SH"
    request = {"trade_date": "2026-05-07", "sort_by": "return"}

    def args(symbols, **kwargs):
        return {**request, "symbols": symbols, **kwargs}

    desc, asc, one, cutoff, equal_zero, one_distinct, missing_only, mixed = _call_batch(tmp_path, [
        args([down, same_up, flat, up, same_down]),
        args([same_down, up, flat, same_up, down], descending=False),
        args([flat, up, same_up, down, missing], top_n=1),
        args([up, flat, same_flat, down], top_n=2),
        args([same_flat, missing, flat]),
        args([up, flat, down], top_n=1),
        args([up, flat, missing], top_n=2),
        {"start_date": "2026-05-06", "end_date": "2026-05-08", "sort_by": "return",
         "symbols": [up, down, same_down]},
    ])

    def values(data):
        return [(item["symbol"], item["return"]) for item in data["items"]]

    assert values(desc) == [(same_up, 10.0), (up, 10.0), (flat, 0.0), (down, -20.0), (same_down, -20.0)]
    assert values(asc) == [(same_down, -20.0), (down, -20.0), (flat, 0.0), (up, 10.0), (same_up, 10.0)]
    for data in (desc, asc):
        assert "前端 2 只同值" in data["summary"], data
        assert "末端 2 只同值" in data["summary"], data
        assert "首位" not in data["summary"] and "末位" not in data["summary"]
        assert data["meta"]["sort_metric_evidence"]["observed_count"] == 5

    assert values(one) == [(up, 10.0)]
    assert "返回卡片中" in one["summary"]
    assert "另有 3 只有可用数据未返回" in one["summary"]
    assert "截取处另有相同数值" in one["summary"]
    assert same_up not in one["summary"]
    assert values(cutoff) == [(up, 10.0), (flat, 0.0)]
    assert f"首位 {up}" in cutoff["summary"]
    assert f"末位 {flat}" not in cutoff["summary"]
    assert "截取处另有相同数值" in cutoff["summary"]
    assert same_flat not in cutoff["summary"]
    assert cutoff["meta"]["sort_metric_evidence"]["observed_count"] == 2

    assert values(equal_zero) == [(same_flat, 0.0), (flat, 0.0), (missing, None)]
    assert "2 只指标同值" in equal_zero["summary"], equal_zero
    assert "首位" not in equal_zero["summary"] and "末位" not in equal_zero["summary"]
    assert "1 只缺少该指标" in equal_zero["summary"]
    assert "另有 2 只有可用数据未返回" in one_distinct["summary"]
    assert "截取处另有相同数值" not in one_distinct["summary"]
    assert "有可用数据未返回" not in missing_only["summary"]
    assert "实际日线区间不一致" in mixed["summary"]
    assert not any(word in mixed["summary"] for word in ("首位", "末位", "并列"))
