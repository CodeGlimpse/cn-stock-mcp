"""Exercise missing institutional holding metrics through AKShare and MCP."""
from html import escape
from importlib import import_module
import json
from types import SimpleNamespace

import pytest

from cn_stock_mcp.server.mcp_server import create_server


_HEADERS = (
    "证券代码", "证券简称", "机构数", "机构数变化", "持股比例",
    "持股比例增幅", "占流通股比例", "占流通股比例增幅", "明细",
)
_BLANK = ("600001", "omitted", 0, 0, "", "-", 0, "-", "明细")
_FINITE = ("600002", "measured", 2, 0, 7, 0, 8, 0, "明细")
_ZERO = ("600003", "zero", 0, 0, 0, 0, 0, 0, "明细")
_INFINITY = ("600004", "nonfinite", 1, 0, "inf", "+inf", "-inf", 0, "明细")
_COUNT_INFINITY = ("600005", "unknown count", "inf", "-inf", 0, 0, 0, 0, "明细")
_SUMMARY_ROWS = {
    "1": [_BLANK, _FINITE, _ZERO],
    "2": [_FINITE, _ZERO, _INFINITY],
    "3": [_FINITE, _ZERO, _COUNT_INFINITY],
}


def _summary_html(rows):
    def tr(tag, cells):
        return "<tr>" + "".join(f"<{tag}>{escape(str(cell))}</{tag}>" for cell in cells) + "</tr>"

    return (
        "<table><thead>" + tr("th", _HEADERS) + "</thead><tbody>"
        + "".join(tr("td", row) for row in rows) + "</tbody></table>"
    )


def _detail_jsonp():
    payload = {"data": {"fund": {
        "fund_missing": ["A", "omitted", "omitted full", "", "inf", "-", "inf", 0, 0, "+inf", "-inf"],
        "fund_remainder": ["B", "measured", "measured full", 100, 101, 7, 8, 0, 0, 0, 0],
        "fund_zero": ["C", "zero", "zero full", 0, 0, 0, 0, 0, 0, 0, 0],
        # AKShare's parser removes the trailing source aggregate for each group.
        "aggregate": [""] * 11,
    }}}
    return "var details=(" + json.dumps(payload) + ");"


@pytest.fixture
def call_institute_hold(monkeypatch):
    akshare = pytest.importorskip("akshare")
    # Both public functions use the same HTTP wrapper; their table and JSONP
    # parsers run unchanged on the offline response bodies.
    hold_module = import_module(akshare.stock_institute_hold.__module__)
    detail_module = import_module(akshare.stock_institute_hold_detail.__module__)

    def fixture_get(url, *, params):
        if url.endswith("/kind/jgcg/index.phtml"):
            assert params["reportdate"] == "2024"
            return SimpleNamespace(text=_summary_html(_SUMMARY_ROWS[params["quarter"]]))
        assert url.endswith("/ComStockHoldService.getJGCGDetail")
        assert params == {"symbol": "600519", "quarter": "20241"}
        return SimpleNamespace(text=_detail_jsonp())

    monkeypatch.setattr(hold_module.http, "get", fixture_get)
    monkeypatch.setattr(detail_module.http, "get", fixture_get)
    server = create_server(profile_override="full")

    def call(quarter, **request):
        result = server.call_tool("institute_hold", {"quarter": quarter, **request})
        assert result["success"], result
        return result["data"]

    return call


@pytest.mark.parametrize(("descending", "expected"), [(True, 7), (False, 0)])
def test_blank_ratio_does_not_displace_observed_top_result(call_institute_hold, descending, expected):
    result = call_institute_hold("20241", sort_by="hold_ratio", descending=descending, top_n=1)
    row, = result["summary"]
    assert row["hold_ratio"] == expected


def test_nonfinite_ratios_do_not_rank_or_count_as_increasing(call_institute_hold):
    result = call_institute_hold("20242", sort_by="hold_ratio")
    finite, zero, unknown = result["summary"]
    assert finite["hold_ratio"] == 7
    assert zero["hold_ratio"] == zero["hold_ratio_change"] == zero["institute_count"] == 0
    assert unknown["name"] == "nonfinite"
    assert unknown["hold_ratio"] is unknown["hold_ratio_change"] is unknown["float_ratio"] is None
    assert "增持" not in result["summary_text"]


def test_nonfinite_count_preserves_rows_and_measured_zero(call_institute_hold):
    result = call_institute_hold("20243")
    finite, zero, unknown = result["summary"]
    assert finite["institute_count"] == 2
    assert zero["institute_count"] == zero["institute_count_change"] == 0
    assert unknown["name"] == "unknown count" and unknown["hold_ratio"] == 0
    assert unknown["institute_count"] is unknown["institute_count_change"] is None


def test_detail_keeps_missing_metrics_out_of_ranking_and_preserves_zero(call_institute_hold):
    result = call_institute_hold("20241", include=["detail"], symbol="600519.SH", sort_by="hold_ratio")
    measured, zero, unknown = result["detail"]
    assert measured["institute_code"] == "B" and measured["hold_ratio"] == 7
    assert zero["institute_code"] == "C"
    assert zero["hold_count"] == zero["latest_hold_count"] == zero["hold_ratio"] == 0
    assert unknown["institute_code"] == "A"
    assert unknown["hold_count"] is unknown["latest_hold_count"] is unknown["hold_ratio"] is None
    assert unknown["latest_hold_ratio"] is unknown["hold_ratio_change"] is unknown["float_ratio_change"] is None
    assert unknown["float_ratio"] == 0
