"""Verify dated capital flow samples through EastMoney fixtures and real AKShare."""
from importlib import import_module
from types import SimpleNamespace

import pytest

from cn_stock_mcp.app.usecases.capital_flow import CapitalFlowUseCase
from cn_stock_mcp.infra.json_utils import to_json_safe
from cn_stock_mcp.server.mcp_server import create_server


@pytest.fixture(params=["market", "individual"])
def call_flow(request, monkeypatch, akshare_fixture_http):
    akshare = pytest.importorskip("akshare")
    flow_type = request.param
    names, symbol, secid = (
        (("stock_fund_flow_market_em", "stock_market_fund_flow"), None, "1.000001")
        if flow_type == "market"
        else (("stock_fund_flow_individual_hist_em", "stock_individual_fund_flow"), "600000.SH", "1.600000")
    )
    sdk_fn = getattr(akshare, names[0], None) or getattr(akshare, names[1])
    sdk_module = import_module(sdk_fn.__module__)
    rows = []
    hits = []

    def get(url, *, params, headers):
        assert url.endswith("/api/qt/stock/fflow/daykline/get")
        assert params["secid"] == secid and params["lmt"] == "0"
        hits.append(url)
        klines = []
        for day, amount, *optional in rows:
            rest = ["1"] * 13
            if optional:
                pct, super_large = optional
                rest[3:5] = [str(super_large), str(pct)]
            klines.append(f"{day},{amount}," + ",".join(rest))
        return SimpleNamespace(json=lambda: {"data": {"klines": klines}})

    akshare_fixture_http(sdk_module, get=get)

    def call(fixture, **request_fields):
        rows[:] = fixture
        hits.clear()
        monkeypatch.setattr(CapitalFlowUseCase, "_shared_cache", None)
        server = create_server(profile_override="full")
        inputs = {"flow_type": flow_type, "symbol": symbol, **request_fields}
        result = to_json_safe(server.call_tool("capital_flow", inputs))
        assert result["success"], result
        assert len(hits) == 1
        data = result["data"]
        assert data["meta"]["endpoint_used"] == sdk_fn.__name__
        if flow_type == "market":
            direction = data["market_summary"]["main_inflow_direction"]
            assert data["market_summary"]["total_main_net_inflow"] == (
                data["records"][-1]["main_net_inflow"] if data["records"] else None
            )
        else:
            direction = data["main_inflow_direction"]
        return data, direction

    return call


def test_latest_limit_applies_after_verified_chronological_order(call_flow):
    rows = [("2026-12-09", 0), ("2026-12-08", -200_000_000), ("2026-12-07", 90_000_000)]
    data, direction = call_flow(rows, limit=1)
    latest, = data["records"]
    assert latest["date"] == "2026-12-09" and latest["main_net_inflow"] == 0
    assert direction == "neutral" and data["count"] == 1
    assert "2026-12-09" in data["summary"] and "净额为零" in data["summary"]
    full, _ = call_flow(rows, limit=3)
    assert [record["date"] for record in full["records"]] == [
        "2026-12-07", "2026-12-08", "2026-12-09",
    ]


@pytest.mark.parametrize("lower_bound", [None, "20261208"])
def test_unverified_date_neither_displaces_latest_nor_passes_lower_bound(call_flow, lower_bound):
    data, direction = call_flow([
        ("2026-12-09", 0), ("not a calendar date", 900_000_000), ("2026-13-09", -500_000_000),
    ], start_date=lower_bound, limit=1)
    latest, = data["records"]
    assert (latest["date"], latest["main_net_inflow"]) == ("2026-12-09", 0)
    assert direction == "neutral"
    assert data["meta"]["history_date_evidence"] == {
        "latest_date": "2026-12-09", "undated_rows_excluded": 2,
    }
    assert "2 条日期不可用记录未纳入判断" in data["summary"]
    assert "9.00亿" not in data["summary"] and "NaT" not in data["summary"]


def test_only_undated_rows_produce_no_direction_or_current_amount(call_flow):
    data, direction = call_flow([("bad date", 900_000_000)], limit=1)
    assert data["records"] == [] and data["count"] == 0
    assert direction is None
    assert data["meta"]["history_date_evidence"] == {
        "latest_date": None, "undated_rows_excluded": 1,
    }
    assert "无法判断流向" in data["summary"] and "1 条日期不可用记录未纳入判断" in data["summary"]
    assert "9.00亿" not in data["summary"] and "NaT" not in data["summary"]


def test_dated_missing_amount_remains_unknown_not_an_older_observation(call_flow):
    data, direction = call_flow([
        ("2026-12-09", ""), ("2026-12-08", 900_000_000),
    ], limit=1)
    latest, = data["records"]
    assert (latest["date"], latest["main_net_inflow"]) == ("2026-12-09", None)
    assert direction is None and "方向未知" in data["summary"]
    assert "2026-12-09" in data["summary"] and "9.00亿" not in data["summary"]


def test_bounded_correct_order_retains_real_zero_and_inclusive_bounds(call_flow):
    data, direction = call_flow([
        ("2026-12-07", 900_000_000), ("2026-12-08", -200_000_000),
        ("2026-12-09", 0), ("2026-12-10", 90_000_000),
    ], start_date="20261208", end_date="2026-12-09", limit=2)
    assert [(record["date"], record["main_net_inflow"]) for record in data["records"]] == [
        ("2026-12-08", -200_000_000), ("2026-12-09", 0),
    ]
    assert direction == "neutral" and data["count"] == 2
    assert "净额为零" in data["summary"] and "9.00亿" not in data["summary"]


def test_bounded_empty_without_unverified_rows_preserves_no_data_message(call_flow):
    data, direction = call_flow([("2026-12-07", 900_000_000)], start_date="2026-12-08")
    assert data["records"] == [] and data["count"] == 0
    assert direction is None and "资金流向数据暂无" in data["summary"]
    assert "日期不可用" not in data["summary"] and "9.00亿" not in data["summary"]


def test_reordering_keeps_returned_same_day_rows_in_source_order(call_flow):
    data, direction = call_flow([
        ("2026-12-08", 900_000_000), ("2026-12-09", 0), ("2026-12-08", -200_000_000),
    ], limit=3)
    assert [(record["date"], record["main_net_inflow"]) for record in data["records"]] == [
        ("2026-12-08", 900_000_000), ("2026-12-08", -200_000_000), ("2026-12-09", 0),
    ]
    assert direction == "neutral"


@pytest.mark.parametrize("call_flow", ["individual"], indirect=True)
@pytest.mark.parametrize(
    ("latest", "expected_main", "expected_direction", "expected_summary"),
    [
        (
            [(120_000_000, 2, 0), (-240_000_000, 3, 0)], [120_000_000, -240_000_000], None,
            "占比N/A），超大单0.00亿；同日记录冲突，未采用：主力净额、主力净额占比",
        ),
        (
            [(-240_000_000, 3, 0), (120_000_000, 2, 0)], [-240_000_000, 120_000_000], None,
            "占比N/A），超大单0.00亿；同日记录冲突，未采用：主力净额、主力净额占比",
        ),
        (
            [(0, 0, 120_000_000), ("", "", "")], [0, None], "neutral",
            "主力资金净额为零（占比0.00%），超大单1.20亿",
        ),
        (
            [("", "", ""), ("", "", "")], [None, None], None,
            "主力资金方向未知（主力净额不可用）（占比N/A），超大单N/A",
        ),
        (
            [(0, 0, 0), (0, 0, 120_000_000)], [0, 0], "neutral",
            "主力资金净额为零（占比0.00%），超大单N/A；同日记录冲突，未采用：超大单净额",
        ),
    ],
    ids=["conflict", "reversed", "zero-and-blank", "blank-with-older-value", "independent-field-conflict"],
)
def test_individual_summary_uses_same_day_evidence_before_output_limit(
    call_flow, latest, expected_main, expected_direction, expected_summary,
):
    rows = [
        ("2026-12-09", *latest[0]), ("2026-12-08", 900_000_000, 15, 700_000_000),
        ("2026-12-09", *latest[1]), ("2026-12-10", -800_000_000, 9, 140_000_000),
    ]
    raw_amounts = [900_000_000, *expected_main]
    for limit in (1, 3):
        data, direction = call_flow(rows, end_date="20261209", limit=limit)
        assert data["symbol"] == "600000.SH"
        assert "market_summary" not in data
        assert data["count"] == limit
        assert [record["main_net_inflow"] for record in data["records"]] == raw_amounts[-limit:]
        assert data["meta"]["history_date_evidence"]["latest_date"] == "2026-12-09"
        assert direction == expected_direction
        assert expected_summary in data["summary"]
        assert "9.00亿" not in data["summary"] and "8.00亿" not in data["summary"]
    prior, direction = call_flow(rows, end_date="2026-12-08", limit=1)
    assert direction == "inflow" and "2026-12-08" in prior["summary"] and "9.00亿" in prior["summary"]
    assert "同日记录冲突" not in prior["summary"]
