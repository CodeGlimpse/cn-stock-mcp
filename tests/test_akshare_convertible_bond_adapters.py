"""Tests for akshare_convertible_bond_adapters: adapt, sort, summary."""
from __future__ import annotations

from datetime import date, datetime

import pandas as pd
import pytest

from cn_stock_mcp.app.models.convertible_bond import (
    CBIndexPoint,
    CBRedeemItem,
    CBSpotItem,
)
from cn_stock_mcp.providers.adapters.akshare_convertible_bond_adapters import (
    adapt_cb_index_row,
    adapt_cb_redeem_row,
    adapt_cb_spot_row,
    build_cb_summary_text,
)


# ── CBSpot ────────────────────────────────────────────────────────

class TestAdaptCBSpotRow:
    def test_basic(self):
        row = {
            "代码": "123269",
            "转债名称": "金杨转债",
            "现价": 100.0,
            "涨跌幅": 0.0,
            "正股代码": "301210",
            "正股名称": "金杨精密",
            "正股价": 42.79,
            "正股涨跌": 3.48,
            "正股PB": 2.60,
            "转股价": 39.8,
            "转股价值": 107.51,
            "转股溢价率": -6.99,
            "债券评级": "AA-",
            "回售触发价": 27.86,
            "强赎触发价": 51.74,
            "转债占比": 52.7,
            "到期时间": "2032-04-19",
            "剩余年限": 5.953,
            "剩余规模": 9.800,
            "成交额": 0.0,
            "换手率": 0.0,
            "到期税前收益": 2.21,
            "双低": 93.01,
        }
        item = adapt_cb_spot_row(row)
        assert item.symbol == "123269.SZ"
        assert item.name == "金杨转债"
        assert item.price == pytest.approx(100.0)
        assert item.conv_premium == pytest.approx(-6.99)
        assert item.double_low == pytest.approx(93.01)
        assert item.stock_symbol == "301210.SZ"
        assert item.rating == "AA-"
        assert item.ytm == pytest.approx(2.21)

    def test_sh_symbol(self):
        row = {
            "代码": "110085",
            "转债名称": "X转债",
            "现价": 120.0,
            "涨跌幅": 1.5,
            "正股代码": "600519",
            "正股名称": "贵州茅台",
            "正股价": 1800.0,
            "正股涨跌": 2.0,
            "正股PB": 10.0,
            "转股价": 1500.0,
            "转股价值": 120.0,
            "转股溢价率": 0.0,
            "债券评级": "AAA",
            "回售触发价": 1050.0,
            "强赎触发价": 1950.0,
            "转债占比": 1.0,
            "到期时间": "2030-01-01",
            "剩余年限": 4.5,
            "剩余规模": 50.0,
            "成交额": 1e8,
            "换手率": 5.0,
            "到期税前收益": 1.5,
            "双低": 120.0,
        }
        item = adapt_cb_spot_row(row)
        assert item.symbol == "110085.SH"
        assert item.stock_symbol == "600519.SH"

    def test_nan_values(self):
        row = {
            "代码": "123269", "转债名称": "X", "现价": float("nan"),
            "涨跌幅": float("nan"), "正股代码": "301210", "正股名称": "X",
            "正股价": float("nan"), "正股涨跌": float("nan"),
            "正股PB": float("nan"), "转股价": float("nan"),
            "转股价值": float("nan"), "转股溢价率": float("nan"),
            "债券评级": "", "回售触发价": float("nan"), "强赎触发价": float("nan"),
            "转债占比": float("nan"), "到期时间": "",
            "剩余年限": float("nan"), "剩余规模": float("nan"),
            "成交额": float("nan"), "换手率": float("nan"),
            "到期税前收益": float("nan"), "双低": float("nan"),
        }
        item = adapt_cb_spot_row(row)
        assert item.price is None
        assert item.conv_premium is None
        assert item.double_low is None


# ── CBRedeem ──────────────────────────────────────────────────────

class TestAdaptCBRedeemRow:
    def test_basic(self):
        row = {
            "代码": "118004",
            "名称": "博瑞转债",
            "现价": 190.941,
            "正股代码": "688166",
            "正股名称": "博瑞医药",
            "规模": 4.65,
            "剩余规模": 2.165,
            "转股起始日": "2022-07-11",
            "最后交易日": "2026-05-18",
            "到期日": "2028-01-04",
            "转股价": 34.74,
            "强赎触发比": 130,
            "强赎触发价": 45.162,
            "正股价": 66.64,
            "强赎价": 100.945,
            "强赎天计数": "21/15 | 30",
            "强赎条款": "如果公司股票连续三十个交易日中至少有十五个交易日的收盘价不低于当期转股价格的 130%",
            "强赎状态": "已公告强赎",
        }
        item = adapt_cb_redeem_row(row)
        assert item.symbol == "118004.SH"
        assert item.stock_symbol == "688166.SH"
        assert item.call_status == "已公告强赎"
        assert item.call_day_count == "21/15 | 30"


# ── CBIndex ──────────────────────────────────────────────────────

class TestAdaptCBIndexRow:
    def test_basic(self):
        row = {
            "price_dt": "2025-05-08",
            "price": 2100.5,
            "amount": 500e8,
            "volume": 2000e8,
            "count": 600,
        }
        item = adapt_cb_index_row(row)
        assert item.date == "2025-05-08"
        assert item.price == pytest.approx(2100.5)
        assert item.count == 600


# ── Summary ───────────────────────────────────────────────────────

class TestBuildCBSummaryText:
    def test_spot_with_double_low(self):
        items = [
            CBSpotItem(symbol="123269.SZ", name="金杨转债", double_low=93.01),
            CBSpotItem(symbol="110085.SH", name="X转债", conv_premium=-2.0, double_low=118.0),
        ]
        text = build_cb_summary_text(items, [], [])
        assert "可转债2只" in text
        assert "双低最低金杨转债" in text
        assert "负溢价1只" in text

    def test_redeem(self):
        redeem = [
            CBRedeemItem(symbol="118004.SH", name="博瑞转债", call_status="已公告强赎"),
            CBRedeemItem(symbol="128001.SZ", name="Y转债", call_status="远离强赎"),
        ]
        text = build_cb_summary_text([], redeem, [])
        assert "强赎监控2只" in text
        assert "已公告强赎1只" in text

    def test_index(self):
        index = [
            CBIndexPoint(date="2025-05-08", price=2100.5),
        ]
        text = build_cb_summary_text([], [], index)
        assert "转债指数2100.50" in text

    def test_empty(self):
        text = build_cb_summary_text([], [], [])
        assert "暂无" in text


@pytest.mark.parametrize(("category", "indices"), [
    ("called", [0, 1]),
    ("near_call", [2, 4]),
    ("safe", [3, 5]),
    ("all", list(range(9))),
])
def test_redeem_filters_follow_source_status_not_missing_evidence(monkeypatch, category, indices):
    from types import SimpleNamespace
    from cn_stock_mcp.app.usecases.convertible_bond import ConvertibleBondUseCase
    from cn_stock_mcp.server.schemas import ConvertibleBondRequest

    statuses = ["已公告强赎", "公告要强赎", "已满足强赎条件", "公告不强赎",
                "接近强赎", "远离强赎", "", None, float("nan")]
    rows = [{"代码": f"11000{i}", "名称": "模拟", "强赎状态": status} for i, status in enumerate(statuses)]
    uc = ConvertibleBondUseCase()
    monkeypatch.setattr(uc.router, "get_provider", lambda _: SimpleNamespace(get_cb_redeem=lambda: rows))
    data = uc.execute(ConvertibleBondRequest(include=["redeem"], call_status_filter=category))
    assert [row["symbol"] for row in data["redeem"]] == [f"11000{i}.SH" for i in indices]
    if category == "all":
        assert [row["call_status"] for row in data["redeem"][-3:]] == [None, None, None]


def test_convertible_bond_index_limits_valid_shanghai_dated_rows_before_summary(monkeypatch):
    from datetime import datetime, timezone
    from types import SimpleNamespace

    from cn_stock_mcp.app.usecases import convertible_bond
    from cn_stock_mcp.server.schemas import ConvertibleBondRequest

    # The Shanghai date is May 9 even though the runner's UTC clock is May 8.
    original_clock = convertible_bond.as_shanghai_time
    monkeypatch.setattr(convertible_bond, "as_shanghai_time",
                        lambda: original_clock(datetime(2026, 5, 8, 16, 30, tzinfo=timezone.utc)))
    rows = [
        {"price_dt": "2026-05-09", "price": 0, "count": "inf"},
        {"price_dt": "2026-05-08", "price": 808, "count": 100},
        {"price_dt": "2026-05-10", "price": 999},
        {"price_dt": "2026-05-08bad", "price": 888},
        {"price_dt": "2026-05-01", "price": 101},
        {"price_dt": None, "price": 111},
    ]
    use_case = convertible_bond.ConvertibleBondUseCase()
    monkeypatch.setattr(use_case.router, "get_provider", lambda _: SimpleNamespace(get_cb_index=lambda: rows))
    request = ConvertibleBondRequest(include=["index"], history_n=2)
    result = use_case.execute(request)
    assert [item["date"] for item in result["index"]] == ["2026-05-08", "2026-05-09"]
    assert result["index"][-1]["price"] == 0 and result["index"][-1]["count"] is None
    assert result["index_evidence"] == {
        "scope": "dated_provider_rows",
        "invalid_date_rows": 2, "future_date_rows": 1,
        "latest_returned_date": "2026-05-09", "latest_price_available": True, "latest_price_conflict": False,
    }
    assert "转债指数0.00" in result["summary"] and "2026-05-09" in result["summary"]
    rows[0]["price"] = None
    result = use_case.execute(request)
    assert result["index"][-1]["price"] is None
    assert result["index_evidence"]["latest_price_available"] is False
    assert "808" not in result["summary"] and "点位未知" in result["summary"]

    rows[0]["price"] = 0
    rows.append({"price_dt": "2026-05-09", "price": 999})
    result = use_case.execute(ConvertibleBondRequest(include=["index"], history_n=1))
    assert result["index_evidence"]["latest_price_conflict"] is True
    assert result["index_evidence"]["latest_price_available"] is False
    assert "点位未知" in result["summary"] and "999" not in result["summary"]

    rows[:] = [{"price_dt": "2026-W19-6", "price": 1}, {"price_dt": "2026-05-30", "price": 23}]
    result = use_case.execute(request)
    assert result["index"] == [] and result["index_count"] == 0
    assert result["index_evidence"]["latest_returned_date"] is None
    assert result["index_evidence"]["invalid_date_rows"] == result["index_evidence"]["future_date_rows"] == 1


def test_convertible_summary_uses_minimum_in_returned_sample_and_does_not_break_ties():
    high = CBSpotItem(symbol="110001.SH", name="更高", double_low=160.0)
    low = CBSpotItem(symbol="110002.SH", name="已观测最小值", double_low=120.0)
    tied = CBSpotItem(symbol="110003.SH", name="另一条并列", double_low=120.0)
    unknown = CBSpotItem(symbol="110004.SH", name="未知", double_low=float("nan"))
    text = build_cb_summary_text([unknown, high, low], [], [])
    assert "返回样本双低最低已观测最小值(120.0)" in text
    assert "双低最低更高" not in text
    for rows in ([high, tied, unknown, low], [low, unknown, tied, high]):
        text = build_cb_summary_text(rows, [], [])
        assert "返回样本双低最低120.0（2条记录并列）" in text
        assert "已观测最小值" not in text and "另一条并列" not in text
    assert "返回样本双低未知" in build_cb_summary_text([unknown], [], [])


@pytest.mark.parametrize(
    "missing",
    [
        pytest.param(None, id="null"),
        pytest.param(pd.NaT, id="coerced-nat"),
        pytest.param(pd.NA, id="pandas-na"),
        pytest.param(float("nan"), id="numeric-nan"),
        pytest.param("", id="blank"),
    ],
)
def test_convertible_bond_dates_preserve_missing_observations(missing):
    spot = adapt_cb_spot_row({"到期时间": missing})
    redeem = adapt_cb_redeem_row({
        "转股起始日": missing,
        "最后交易日": missing,
        "到期日": missing,
        "强赎状态": "已公告强赎",
    })
    assert spot.maturity_date is None
    assert redeem.conv_start_date is None
    assert redeem.last_trade_date is None
    assert redeem.maturity_date is None
    assert redeem.call_status == "已公告强赎"


def test_convertible_bond_dates_keep_evidence_independent():
    spot = adapt_cb_spot_row({"到期时间": date(2030, 9, 30)})
    redeem = adapt_cb_redeem_row({
        "转股起始日": datetime(2025, 12, 31, 10, 0),
        "最后交易日": pd.NaT,
        "到期日": date(2030, 9, 30),
        "强赎状态": "已公告强赎",
    })
    assert spot.maturity_date == "2030-09-30"
    assert redeem.conv_start_date == "2025-12-31"
    assert redeem.last_trade_date is None
    assert redeem.maturity_date == "2030-09-30"
    assert redeem.call_status == "已公告强赎"
