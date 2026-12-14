"""Check missing optional text via actual AKShare HTML parsing and MCP dispatch."""
from html import escape
from importlib import import_module
from types import SimpleNamespace

import pytest

from cn_stock_mcp.app.services.provider_router import ProviderRouter
from cn_stock_mcp.app.usecases.industry_chain import IndustryChainUseCase
from cn_stock_mcp.providers.adapters.akshare_industry_chain_adapters import adapt_concept_row, adapt_industry_row
from cn_stock_mcp.providers.akshare_provider import AKShareProvider
from cn_stock_mcp.server.mcp_server import create_server


def _table(headers, rows):
    def cells(tag, values):
        return "".join(f"<{tag}>{escape(str(value))}</{tag}>" for value in values)

    return (
        "<span class='page_info'>1/1</span><table><thead><tr>"
        + cells("th", headers)
        + "</tr></thead><tbody>"
        + "".join(f"<tr>{cells('td', row)}</tr>" for row in rows)
        + "</tbody></table>"
    )


_INDUSTRY_HTML = _table(
    ["序号", "板块", "涨跌幅(%)", "总成交量（万手）", "总成交额（亿元）", "净流入（亿元）",
     "上涨家数", "下跌家数", "均价", "领涨股", "最新价", "涨跌幅(%)"],
    [[1, "示例行业正", 2.5, 1, 2, 0.8, 8, 1, 10, "示例领涨股", 19, 3],
     [2, "示例行业平", 0, 8, 10, 0, 0, 0, 11, "", "", ""],
     [3, "示例行业负", -2.1, 5, 6, -2, 0, 8, 12, "--", "", ""],
     [4, "示例行业空", "", 0, 0, 0, 0, 0, 13, "N/A", "", ""]],
)
_CONCEPT_HTML = _table(
    ["日期", "概念名称", "驱动事件", "龙头股", "成分股数量"],
    [["", "示例概念空", "", "", 0], ["2026-09-01", "示例概念实", "示例驱动事项", "示例龙头股", 6]],
)


def test_industry_chain_html_missing_optional_text_is_null(monkeypatch, akshare_fixture_http):
    akshare = pytest.importorskip("akshare")
    industry_sdk = import_module(akshare.stock_board_industry_summary_ths.__module__)
    concept_sdk = import_module(akshare.stock_board_concept_summary_ths.__module__)
    reads = []

    class LocalMiniRacer:
        def eval(self, _):
            pass

        def call(self, name):
            assert name == "v"
            return "synthetic-local-only"

    def fixture_get(url, **_):
        assert "/page/1/" in url, "the fixture exposes exactly one page"
        if "/thshy/" in url:
            reads.append("industry")
            return SimpleNamespace(text=_INDUSTRY_HTML)
        assert "/gn/" in url
        reads.append("concept")
        return SimpleNamespace(text=_CONCEPT_HTML)

    for sdk in (industry_sdk, concept_sdk):
        monkeypatch.setattr(sdk.py_mini_racer, "MiniRacer", LocalMiniRacer)
        akshare_fixture_http(sdk, get=fixture_get)

    provider = AKShareProvider()

    def fake_provider(_, name):
        assert name == "akshare"
        return provider

    monkeypatch.setattr(ProviderRouter, "get_provider", fake_provider)
    monkeypatch.setattr(IndustryChainUseCase, "_shared_cache", None)
    result = create_server(profile_override="full").call_tool("industry_chain", {
        "include": ["industry_list", "concept_list"],
        "sort_by": "change_pct",
        "descending": True,
        "top_n": 4,
    })
    assert result["success"], result
    # Legacy THS fetches concept page 1 again after reading its pagination;
    # the recent concept SDK reuses the first response.
    assert reads in (
        ["industry", "industry", "concept", "concept"],
        ["industry", "industry", "concept"],
    )

    data = result["data"]
    assert data["industry_count"] == 4 and data["concept_count"] == 2
    assert data["industry_metric_units"]["net_inflow"] == "亿元"
    assert data["summary"] == "行业 4 个（涨 1 跌 1）；概念板块 2 个"
    positive, zero, negative, missing = data["industry_list"]
    assert [row["name"] for row in (positive, zero, negative, missing)] == [
        "示例行业正", "示例行业平", "示例行业负", "示例行业空",
    ]
    assert positive["leader"] == "示例领涨股" and positive["leader_change_pct"] == 3.0
    assert zero["net_inflow"] == 0 and zero["up_count"] == 0 and zero["change_pct"] == 0
    assert negative["change_pct"] == -2.1 and negative["net_inflow"] == -2.0
    assert missing["change_pct"] is None
    no_concept_text, verified_concept = data["concept_list"]
    assert no_concept_text["name"] == "示例概念空" and no_concept_text["member_count"] == 0
    assert verified_concept["name"] == "示例概念实" and verified_concept["member_count"] == 6
    assert verified_concept["date"] == "2026-09-01"
    assert verified_concept["driver_event"] == "示例驱动事项" and verified_concept["leader"] == "示例龙头股"
    assert [row["leader"] for row in (zero, negative, missing)] == [None, None, None]
    assert no_concept_text["leader"] is no_concept_text["driver_event"] is no_concept_text["date"] is None


@pytest.mark.parametrize("placeholder", [float("nan"), "NaN", " nAt ", "<NA>", "n/a", "--", "-", "", None])
def test_optional_placeholders_preserve_names_and_numeric_evidence(placeholder):
    industry = adapt_industry_row({"板块": "示例行业", "领涨股": placeholder, "涨跌幅": 0})
    concept = adapt_concept_row({
        "概念名称": "示例概念", "日期": placeholder, "驱动事件": placeholder,
        "龙头股": placeholder, "成分股数量": 0,
    })
    assert industry.name == "示例行业" and industry.change_pct == 0
    assert concept.name == "示例概念" and concept.member_count == 0
    assert industry.leader is concept.date is concept.driver_event is concept.leader is None
