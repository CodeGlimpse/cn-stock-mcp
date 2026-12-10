"""Reconcile actual EastMoney wide-table ordering before selecting recency."""
from importlib import import_module
from types import SimpleNamespace

import pytest

from cn_stock_mcp.server.mcp_server import create_server


def _credit_row(date, month, value):
    # Legacy AKShare reads these fields positionally.
    return {
        "REPORT_DATE": date, "TIME": month, "RMB_LOAN": value,
        "RMB_LOAN_SAME": None, "RMB_LOAN_SEQUENTIAL": None,
        "RMB_LOAN_ACCUMULATE": None, "LOAN_ACCUMULATE_SAME": None,
    }


def _reserve_row(announcement, effective, value):
    return {
        "REPORT_DATE": None, "PUBLISH_DATE": announcement, "TRADE_DATE": effective,
        "INTEREST_RATE_BB": None, "INTEREST_RATE_BA": value, "CHANGE_RATE_B": None,
        "INTEREST_RATE_SB": None, "INTEREST_RATE_SA": None, "CHANGE_RATE_S": None,
        "NEXT_SH_RATE": None, "NEXT_SZ_RATE": None, "REMARK": "fixture",
    }


@pytest.fixture
def macro_call(akshare_fixture_http):
    import akshare

    credit = [
        _credit_row("2026-11-30 00:00:00", "2026年11月份", 0),
        _credit_row("2026-10-31 00:00:00", "2026年10月份", 77),
        _credit_row("2026-02-28 00:00:00", "2026年2月份", 123),
        _credit_row(None, "2026年13月份", 999),
    ]
    reserve = [
        _reserve_row("2026-11-28 00:00:00", "2026-12-10 00:00:00", 7.5),
        _reserve_row("2026-10-28 00:00:00", "2026-12-15 00:00:00", 7.75),
        _reserve_row("2026-10-28 00:00:00", "2026-11-13 00:00:00", 7.8),
        _reserve_row("2026-02-28 00:00:00", "2026-03-15 00:00:00", 8),
        _reserve_row(None, "2026-12-17 00:00:00", 99),
    ]

    def get(url, *, params):
        assert url == "https://datacenter-web.eastmoney.com/api/data/v1/get"
        report = params["reportName"]
        if report == "RPT_ECONOMY_RMB_LOAN":
            assert (params["sortColumns"], params["sortTypes"]) == ("REPORT_DATE", "-1")
            payload = {"result": {"data": credit}}
        elif report == "RPT_ECONOMY_DEPOSIT_RESERVE":
            assert (params["sortColumns"], params["sortTypes"]) == ("PUBLISH_DATE,TRADE_DATE", "-1,-1")
            payload = {"result": {"data": reserve}}
        else:
            assert report == "RPTA_WEB_RATE"
            payload = {"result": {"pages": 1, "data": [
                {"TRADE_DATE": "2026-11-20 00:00:00", "LPR1Y": 3.25,
                 "LPR5Y": 4.05, "RATE_1": 2.8, "RATE_2": 3.6},
            ]}}
        return SimpleNamespace(json=lambda: payload)

    for func in (
        akshare.macro_china_new_financial_credit,
        akshare.macro_china_reserve_requirement_ratio,
        getattr(akshare, "interest_rate_lpr_em", None) or akshare.macro_china_lpr,
    ):
        akshare_fixture_http(import_module(func.__module__), get=get)

    server = create_server(profile_override="full")

    def call(indicator, include, **kwargs):
        result = server.call_tool("macro_indicator", {
            "region": "cn", "indicator": indicator, "provider": "akshare",
            "include": include, **kwargs,
        })
        assert result["success"], result["error"]
        return result["data"]

    return call, credit, reserve


def _points(rows):
    return [(item["date"], item["actual"]) for item in rows]


@pytest.mark.parametrize("ascending", [False, True])
def test_credit_latest_and_capped_history_follow_source_month(macro_call, ascending):
    call, credit, _ = macro_call
    if ascending:
        credit[:] = reversed(credit[:3])
    data = call("credit", ["latest", "history"], history_n=2)
    assert _points([data["latest"]]) == [("2026年11月份", 0)]
    assert _points(data["history"]) == [("2026年10月份", 77), ("2026年11月份", 0)]
    assert "2026年11月份" in data["summary"] and "999" not in data["summary"]


def test_reserve_latest_uses_announcement_day_and_stable_equal_days(macro_call):
    call, _, _ = macro_call
    data = call("rrr", ["latest", "history"], history_n=3)
    assert _points([data["latest"]]) == [("2026-11-28", 7.5)]
    assert _points(data["history"]) == [
        ("2026-10-28", 7.75), ("2026-10-28", 7.8), ("2026-11-28", 7.5),
    ]


def test_undated_rows_remain_history_but_cannot_supply_latest_or_direction(macro_call):
    call, credit, _ = macro_call
    credit[:] = [_credit_row(None, "unknown", 40), _credit_row(None, "2026年13月份", 90)]
    data = call("credit", ["latest", "history"])
    assert data["latest"] is None
    assert _points(data["history"]) == [("unknown", 40), ("2026年13月份", 90)]
    assert data["summary"] == "新增信贷：有返回记录，但无法确认日期或最新值"


def test_malformed_date_prefix_is_not_promoted_via_actual_reserve_parser(macro_call):
    call, _, reserve = macro_call
    reserve[:] = [
        _reserve_row("2026-11-28T00:00:00", "2026-12-01", 7.5),
        _reserve_row("2026-12-10 unknown", "2026-12-18", 99),
    ]
    data = call("rrr", ["latest", "history"], history_n=2)
    assert _points([data["latest"]]) == [("2026-11-28", 7.5)]
    assert _points(data["history"]) == [("2026-12-10 unknown", 99), ("2026-11-28", 7.5)]
    assert "99" not in data["summary"]


def test_combined_overview_uses_correct_credit_recency_without_changing_lpr(macro_call):
    call, _, _ = macro_call
    items = call("overview", ["overview"])["overview"]
    assert (items["credit"]["date"], items["credit"]["actual"]) == ("2026年11月份", 0)
    assert (items["lpr"]["date"], items["lpr"]["actual"]) == ("2026-11-20", 3.25)


@pytest.mark.parametrize(("bounds", "expected"), [
    ({"start_date": "2026-11-01", "end_date": "2026-11-30"}, [("2026年11月份", 0)]),
    ({"start_date": "2026-11-15", "end_date": "2026-11-17"}, [("2026年11月份", 0)]),
    ({"end_date": "2026-10-31"}, [("2026年2月份", 123), ("2026年10月份", 77)]),
    ({"start_date": "", "end_date": "2026-10-31"}, [("2026年2月份", 123), ("2026年10月份", 77)]),
    ({"start_date": "2026-11-15"}, [("2026年11月份", 0)]),
    ({"start_date": "2026-03-01", "end_date": "2026-03-31"}, []),
])
def test_credit_bounds_match_reported_months_not_lexical_dates(macro_call, bounds, expected):
    call, _, _ = macro_call
    data = call("credit", ["latest", "history"], **bounds)
    assert _points(data["history"]) == expected
    assert _points([data["latest"]] if data["latest"] else []) == expected[-1:]


def test_credit_inclusive_month_bounds_across_year_end(macro_call):
    call, credit, _ = macro_call
    credit.append(_credit_row("2025-12-31 00:00:00", "2025年12月份", 17))
    data = call("credit", ["latest", "history"], start_date="2025-12-25", end_date="2026-02-01")
    assert _points(data["history"]) == [("2025年12月份", 17), ("2026年2月份", 123)]


@pytest.mark.parametrize(("start", "end", "expected"), [
    ("2026-11-28", "2026-11-28", [("2026-11-28", 7.5)]),
    ("20261128", "20261128", [("2026-11-28", 7.5)]),
    ("2026-12-10", "2026-12-10", []),
    ("2026-11-28", None, [("2026-11-28", 7.5)]),
])
def test_reserve_date_bounds_match_announcements_ignoring_undated_rows(macro_call, start, end, expected):
    call, _, reserve = macro_call
    reserve.append(_reserve_row("2026-12-11 unavailable", "2026-12-18", 98))
    data = call("rrr", ["latest", "history"], start_date=start, end_date=end)
    assert _points(data["history"]) == expected
    assert _points([data["latest"]] if data["latest"] else []) == expected[-1:]


def test_explicit_bounds_keep_other_macro_format_behavior(macro_call):
    call, _, _ = macro_call
    data = call("lpr", ["latest", "history"], start_date="2026-11-20", end_date="2026-11-20")
    assert _points(data["history"]) == [("2026-11-20", 3.25)]


def test_macro_date_argument_validation_is_unchanged():
    server = create_server(profile_override="full")
    request = {"indicator": "credit", "provider": "akshare"}
    assert server.validate_tool("macro_indicator", {**request, "start_date": "2026-11"})["valid"] is False
    assert server.validate_tool("macro_indicator", {
        **request, "start_date": "20261128", "end_date": "20261128",
    })["valid"] is True
    assert server.validate_tool("macro_indicator", {
        **request, "start_date": "2026-11-17", "end_date": "2026-11-15",
    })["valid"] is False  # The month match does not relax date order validation.
    assert server.validate_tool("macro_indicator", {
        **request, "start_date": "2026-11-15", "end_date": "2026-11-17",
    })["valid"] is True
