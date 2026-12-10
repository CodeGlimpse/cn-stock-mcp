"""Exercise the sector capital flow rankings through real AKShare HTML parsing and MCP."""
from importlib import import_module
from types import SimpleNamespace

import pytest

from cn_stock_mcp.app.usecases.capital_flow import CapitalFlowUseCase
from cn_stock_mcp.infra.json_utils import to_json_safe
from cn_stock_mcp.server.mcp_server import create_server


@pytest.fixture(params=["industry", "concept"])
def call_sector_flow(request, monkeypatch, akshare_fixture_http):
    akshare = pytest.importorskip("akshare")
    flow_type = request.param
    suffix = "hyzjl" if flow_type == "industry" else "gnzjl"
    sdk_fn = getattr(akshare, f"stock_fund_flow_{flow_type}_ths", None)
    if sdk_fn is None:
        sdk_fn = getattr(akshare, f"stock_fund_flow_{flow_type}")
    sdk_module = import_module(sdk_fn.__module__)
    rows = []
    hits = []

    class OfflineEngine:
        def eval(self, _):
            pass

        def call(self, name):
            assert name == "v"
            return "fixture"

    monkeypatch.setattr(sdk_module, "py_mini_racer", SimpleNamespace(MiniRacer=OfflineEngine))

    def get(url, *, headers):
        assert f"/funds/{suffix}/" in url
        assert headers["hexin-v"] == "fixture"
        hits.append(url)
        column_names = [
            "序号", "行业", "行业指数", "涨跌幅", "流入资金(亿)", "流出资金(亿)",
            "净额(亿)", "公司家数", "领涨股", "涨跌幅", "当前价(元)",
        ]
        head = "".join(f"<th>{name}</th>" for name in column_names)
        body = "".join(
            "<tr>" + "".join(f"<td>{cell}</td>" for cell in (
                index, name, 3000, f"{change}%", 200, 150, amount, 3, "样本股", "1%", 9,
            )) + "</tr>"
            for index, (name, amount, change) in enumerate(rows, start=1)
        )
        return SimpleNamespace(
            text='<span class="page_info">1/1</span><table><thead><tr>'
            + head + "</tr></thead><tbody>" + body + "</tbody></table>",
        )

    akshare_fixture_http(sdk_module, get=get)
    monkeypatch.setattr(CapitalFlowUseCase, "_shared_cache", None)
    server = create_server(profile_override="full")

    def call(fixture, **request_fields):
        rows[:] = fixture
        hits.clear()
        result = server.call_tool("capital_flow", {"flow_type": flow_type, **request_fields})
        assert result["success"], result
        assert len(hits) == 2  # Real SDK pagination probe + one fixture page; no fallback.
        assert result["data"]["meta"]["endpoint_used"] == sdk_fn.__name__
        assert not result["data"]["meta"]["used_fallback_endpoint"]
        return to_json_safe(result["data"])

    return call


@pytest.mark.parametrize("descending,amount,expected_name", [
    (True, -2, "真实流出"),
    (False, 2, "真实流入"),
])
def test_missing_net_amount_does_not_take_a_top_slot(call_sector_flow, descending, amount, expected_name):
    data = call_sector_flow([
        ("未知净额", "", 5),
        (expected_name, amount, 3),
        ("另一有记录板块", amount * 2, 6),
    ], sort_by="net_amount", descending=descending, top_n=1)
    assert data["count"] == 1
    assert [(row["sector_name"], row["net_amount"]) for row in data["items"]] == [(expected_name, amount)]


def test_summary_uses_net_amount_ranking_not_display_order(call_sector_flow):
    data = call_sector_flow([
        ("小额流入", 1, 10), ("次高流入", 7, 9), ("第三流入", 5, 8), ("最大流入", 12, 7),
        ("最大流出", -22, 6), ("第三流出", -5, 5), ("第二流出", -14, 4), ("小额流出", -1, 3),
        ("不展示的记录", 99, 2),
    ], sort_by="sector_change_percent", descending=True, top_n=8)
    assert [row["sector_name"] for row in data["items"]] == [
        "小额流入", "次高流入", "第三流入", "最大流入", "最大流出", "第三流出", "第二流出", "小额流出",
    ]
    assert "返回样本" in data["summary"]
    assert "主力净流入前三: 最大流入(12.0亿), 次高流入(7.0亿), 第三流入(5.0亿)" in data["summary"]
    assert "主力净流出前三: 最大流出(-22.0亿), 第二流出(-14.0亿), 第三流出(-5.0亿)" in data["summary"]
    assert "不展示的记录" not in data["summary"]


def test_nonfinite_net_amount_is_neither_ranked_nor_directional(call_sector_flow):
    data = call_sector_flow([
        ("不可用正无穷", "inf", 5), ("不可用负无穷", "-inf", 4), ("已观测零净额", 0, 2),
    ], sort_by="net_amount", descending=True, top_n=3)
    assert [(row["sector_name"], row["net_amount"]) for row in data["items"]] == [
        ("已观测零净额", 0), ("不可用正无穷", None), ("不可用负无穷", None),
    ]
    assert "已披露的主力净额均为零" in data["summary"]
    assert "2 条主力净额不可用" in data["summary"]
    assert "净流入前三" not in data["summary"] and "净流出前三" not in data["summary"]


def test_no_observed_net_amount_is_not_balanced_flow(call_sector_flow):
    data = call_sector_flow([
        ("净额未知", "", 3),
    ], sort_by="net_amount")
    assert data["items"][0]["net_amount"] is None
    assert "主力净额不可用，无法判断流向" in data["summary"]
    assert "均为零" not in data["summary"]


def test_all_observed_zero_rows_have_no_inflow_or_outflow_rank(call_sector_flow):
    data = call_sector_flow([
        ("观测零一", 0, 4), ("观测零二", 0, 3),
    ], sort_by="net_amount")
    assert [(row["sector_name"], row["net_amount"]) for row in data["items"]] == [
        ("观测零一", 0), ("观测零二", 0),
    ]
    assert "不可用" not in data["summary"]
    assert "净流入前三" not in data["summary"] and "净流出前三" not in data["summary"]


def test_observed_zero_under_display_limit_ranks_as_value(call_sector_flow):
    data = call_sector_flow([
        ("负值", -2, 9), ("零净额", 0, 1), ("正值", 2, 4),
    ], sort_by="net_amount", descending=True, top_n=2)
    assert [row["net_amount"] for row in data["items"]] == [2, 0]
    assert "主力净流入前三: 正值(2.0亿)" in data["summary"]
    assert "净流出前三" not in data["summary"]
