"""Verify period labels with real AKShare shareholder parsers and MCP dispatch."""
from importlib import import_module
from types import SimpleNamespace

import pytest

from cn_stock_mcp.server.mcp_server import create_server


@pytest.fixture
def call_insider(akshare_fixture_http):
    akshare = pytest.importorskip("akshare")
    top10 = import_module(akshare.stock_gdfx_free_top_10_em.__module__)
    change = import_module(akshare.stock_shareholder_change_ths.__module__)
    reads = []

    def call(include, *, top_n=None, empty_history=False, top10_changes=((10, 0.1),)):
        def fixture_get(url, **kwargs):
            if url.endswith("/PageSDLTGD"):
                assert kwargs["params"] == {"code": "SH600519", "date": "2025-09-30"}
                reads.append("top10")
                # Legacy AKShare reads by column position; newer versions
                # select named fields from the same raw response.
                payload = {"sdltgd": [{
                    "SECURITY_CODE": "600519", "REPORT_DATE": "2025-09-30",
                    "HOLDER_CODE": f"synthetic-{rank}", "RANK": rank,
                    "HOLDER_NAME": f"合成流通股东{rank}", "HOLDER_TYPE": "机构", "SHARES_TYPE": "A股",
                    "HOLD_NUM": 30, "FREE_HOLDNUM_RATIO": 0.3,
                    "HOLD_NUM_CHANGE": amount, "CHANGE_RATIO": ratio,
                } for rank, (amount, ratio) in enumerate(top10_changes, 1)]}
                return SimpleNamespace(json=lambda: payload)
            assert url.endswith("/new/600519/event.html")
            assert "params" not in kwargs
            reads.append("change")
            if empty_history:
                return SimpleNamespace(text="<html><body>暂无股东持股变动</body></html>")
            headers = ("公告日期", "变动股东", "变动数量(股)", "交易均价(元)", "剩余股份总数(股)", "变动期间", "变动途径")
            rows = (
                ("2024-08-07", "合成股东乙", "减持8万", "未披露", "1.2亿", "2024.08.07", "二级市场"),
                ("2026-01-05", "合成股东甲", "增持3万", "11.5", "9万", "2026.01.05", "二级市场"),
            )
            header = "\n".join(f"<th>{value}</th>" for value in headers)
            body = "".join("<tr>" + "".join(f"<td>{value}   </td>" for value in row) + "</tr>" for row in rows)
            html = (
                '<table class="m_table data_table_1 m_hl"><caption>fixture</caption>'
                f"<thead><tr>{header}</tr></thead><tfoot><tr><td>skip</td></tr></tfoot>"
                f"<tbody>{body}</tbody></table>"
            )
            return SimpleNamespace(text=html)

        akshare_fixture_http(top10, get=fixture_get)
        akshare_fixture_http(change, get=fixture_get)
        request = {"symbol": "600519.SH", "quarter": "20253", "include": include}
        if top_n is not None:
            request["top_n"] = top_n
        result = create_server(profile_override="full").call_tool("insider_trade", request)
        assert result["success"], result
        assert reads == include
        freshness = result["meta"]["freshness"]
        assert freshness["as_of"] is None and freshness["basis"] == "unknown"
        data = result["data"]
        assert data["quarter"] == "20253"
        assert data["top10_report_date"] == ("2025-09-30" if "top10" in include else None)
        return data

    return call


def test_top10_report_period_does_not_qualify_announcement_history(call_insider):
    data = call_insider(["top10", "change"])
    assert [row["announce_date"] for row in data["change"]] == ["2026-01-05", "2024-08-07"]
    assert data["summary"] == (
        "600519.SH；十大流通股东（查询报告期 2025-09-30）：增持 1 减持 0 不变 0；"
        "增减持历史（仅统计返回记录，不按报告期筛选）：增持 1 次 减持 1 次"
    )


def test_change_only_exposes_no_top10_report_period(call_insider):
    data = call_insider(["change"], top_n=1)
    assert [row["announce_date"] for row in data["change"]] == ["2026-01-05"]
    assert data["top10"] == [] and data["top10_report_date"] is None
    assert data["summary"] == (
        "600519.SH；增减持历史（仅统计返回记录，不按报告期筛选）：增持 1 次 减持 0 次"
    )


def test_top10_only_keeps_its_requested_report_period(call_insider):
    data = call_insider(["top10"])
    assert data["change"] == []
    assert data["summary"] == "600519.SH；十大流通股东（查询报告期 2025-09-30）：增持 1 减持 0 不变 0"


def test_empty_change_history_does_not_claim_missing_quarter_data(call_insider):
    data = call_insider(["change"], empty_history=True)
    assert data["change"] == [] and data["change_count"] == 0
    assert data["summary"] == "600519.SH；增减持历史（不按报告期筛选）：无返回记录"


def test_combined_request_keeps_empty_history_separate_from_top10(call_insider):
    data = call_insider(["top10", "change"], empty_history=True)
    assert data["top10_count"] == 1 and data["change_count"] == 0
    assert data["summary"] == (
        "600519.SH；十大流通股东（查询报告期 2025-09-30）：增持 1 减持 0 不变 0；"
        "增减持历史（不按报告期筛选）：无返回记录"
    )


def test_top10_summary_counts_only_returned_source_evidence(call_insider):
    data = call_insider(["top10"], top_n=1, top10_changes=(("新进", "--"), (10, 0.1)))
    assert data["summary"].endswith("增持 0 减持 0 不变 0 新进 1")
    assert data["top10_count"] == 1
    assert [(item["change"], item["change_ratio"]) for item in data["top10"]] == [("新进", None)]


def test_top10_summary_resolves_share_changes_without_inventing_certainty(call_insider):
    data = call_insider(["top10"], top10_changes=(
        (-10, "--"), (10, "--"), ("不变", "--"), (0, 0), ("--", "--"),
        (10, -1), (1, 0), ("--", 0), ("--", -1), (0, 1),
    ))
    assert data["summary"].endswith("增持 2 减持 2 不变 2 未知 4")
    assert data["top10_count"] == 10
    assert [(item["change"], item["change_ratio"]) for item in data["top10"]] == [
        ("-10", None), ("10", None), ("不变", None), ("0", 0), ("--", None),
        ("10", -1), ("1", 0), ("--", 0), ("--", -1), ("0", 1),
    ]
