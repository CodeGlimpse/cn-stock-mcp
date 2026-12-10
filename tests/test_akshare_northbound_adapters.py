import pytest
from cn_stock_mcp.providers.adapters.akshare_northbound_adapters import (
    adapt_em_hist_row,
    build_daily_summary_from_flow_summary,
    build_northbound_summary_text,
)
from cn_stock_mcp.app.models.northbound import (
    NorthboundFlowRecord,
    NorthboundDailySummary,
)


# ---- adapt_em_hist_row ----

def test_adapt_hist_row_basic():
    row = {
        "日期": "2024-08-16",
        "当日成交净买额": -67.7499,
        "买入成交额": 426.4131,
        "卖出成交额": 494.1630,
        "历史累计净买额": 1.761522,
        "当日资金流入": -53.2235,
        "当日余额": 1093.2235,
        "持股市值": 1.910746e12,
        "领涨股": "深圳华强",
        "领涨股-涨跌幅": 10.02,
        "沪深300": 2879.43,
        "沪深300-涨跌幅": 0.07,
        "领涨股-代码": "000062.SZ",
    }
    rec = adapt_em_hist_row(row)

    assert isinstance(rec, NorthboundFlowRecord)
    assert rec.date == "2024-08-16"
    assert rec.net_buy_amount == pytest.approx(-67.7499)
    assert rec.buy_amount == pytest.approx(426.4131)
    assert rec.sell_amount == pytest.approx(494.1630)
    assert rec.cumulative_net_buy == pytest.approx(1.761522)
    assert rec.daily_inflow == pytest.approx(-53.2235)
    assert rec.balance == pytest.approx(1093.2235)
    assert rec.hold_market_cap == pytest.approx(1.910746e12)
    assert rec.leading_stock == "深圳华强"
    assert rec.leading_stock_change == pytest.approx(10.02)
    assert rec.leading_stock_code == "000062.SZ"
    assert rec.csi300 == pytest.approx(2879.43)
    assert rec.csi300_change == pytest.approx(0.07)


def test_adapt_hist_row_missing_fields():
    row = {"日期": "2024-08-16"}
    rec = adapt_em_hist_row(row)
    assert rec.date == "2024-08-16"
    assert rec.net_buy_amount is None
    assert rec.leading_stock is None


# ---- build_daily_summary_from_flow_summary ----

def test_build_daily_summary_basic():
    rows = [
        {
            "交易日": "2026-05-08",
            "类型": "沪港通",
            "板块": "沪股通",
            "资金方向": "北向",
            "交易状态": "3",
            "成交净买额": -5.23,
            "资金净流入": 0.0,
            "当日资金余额": 0.0,
            "上涨数": 860,
            "持平数": 43,
            "下跌数": 621,
            "相关指数": "上证指数",
            "指数涨跌幅": 0.00,
        },
        {
            "交易日": "2026-05-08",
            "类型": "深港通",
            "板块": "深股通",
            "资金方向": "北向",
            "交易状态": "3",
            "成交净买额": -3.15,
            "资金净流入": 0.0,
            "当日资金余额": 0.0,
            "上涨数": 1045,
            "持平数": 40,
            "下跌数": 626,
            "相关指数": "深证成指",
            "指数涨跌幅": -0.50,
        },
        {
            "交易日": "2026-05-08",
            "类型": "沪港通",
            "板块": "港股通(沪)",
            "资金方向": "南向",
            "交易状态": "3",
            "成交净买额": 101.256,
            "资金净流入": 420.0,
            "当日资金余额": 0.0,
            "上涨数": 257,
            "持平数": 27,
            "下跌数": 316,
            "相关指数": "恒生指数",
            "指数涨跌幅": -0.87,
        },
        {
            "交易日": "2026-05-08",
            "类型": "深港通",
            "板块": "港股通(深)",
            "资金方向": "南向",
            "交易状态": "3",
            "成交净买额": 30.428,
            "资金净流入": 420.0,
            "当日资金余额": 0.0,
            "上涨数": 257,
            "持平数": 27,
            "下跌数": 316,
            "相关指数": "恒生指数",
            "指数涨跌幅": -0.87,
        },
    ]
    summary = build_daily_summary_from_flow_summary(rows)

    assert isinstance(summary, NorthboundDailySummary)
    assert summary.trade_date == "2026-05-08"
    assert summary.sh_north_net_buy == pytest.approx(-5.23)
    assert summary.sz_north_net_buy == pytest.approx(-3.15)
    assert summary.total_north_net_buy == pytest.approx(-8.38)
    assert summary.sh_north_up_count == 860
    assert summary.sh_north_down_count == 621
    assert summary.sz_north_up_count == 1045
    assert summary.sz_north_down_count == 626


def test_build_daily_summary_empty():
    summary = build_daily_summary_from_flow_summary([])
    assert summary.trade_date is None
    assert summary.total_north_net_buy is None


def test_build_daily_summary_north_only():
    """When only northbound rows present (no southbound)."""
    rows = [
        {
            "交易日": "2026-05-08",
            "板块": "沪股通",
            "资金方向": "北向",
            "成交净买额": 10.5,
            "资金净流入": 10.5,
            "上涨数": 500,
            "下跌数": 300,
        },
    ]
    summary = build_daily_summary_from_flow_summary(rows)
    assert summary.sh_north_net_buy == pytest.approx(10.5)
    assert summary.total_north_net_buy is None


# ---- build_northbound_summary_text ----

def test_summary_text_inflow():
    daily = NorthboundDailySummary(
        trade_date="2026-05-08",
        sh_north_net_buy=15.3,
        sz_north_net_buy=8.7,
        total_north_net_buy=24.0,
        sh_north_up_count=860,
        sh_north_down_count=621,
    )
    history = [NorthboundFlowRecord(date="2026-05-08", hold_market_cap=2.1e12, leading_stock="贵州茅台")]
    text = build_northbound_summary_text(daily, history)
    assert "成交净买入24.00亿" in text
    assert "沪股通15.30亿" in text
    assert "深股通8.70亿" in text
    assert "持股市值" in text


def test_summary_text_outflow():
    daily = NorthboundDailySummary(
        trade_date="2026-05-08",
        sh_north_net_buy=-5.23,
        sz_north_net_buy=-3.15,
        total_north_net_buy=-8.38,
    )
    text = build_northbound_summary_text(daily, [])
    assert "成交净卖出8.38亿" in text


def test_summary_text_empty():
    text = build_northbound_summary_text(None, [])
    assert "暂无" in text


# ---- Schema validation ----

def test_northbound_request_defaults():
    from cn_stock_mcp.server.schemas import NorthboundRequest

    req = NorthboundRequest()
    assert req.include == ["daily_summary", "history"]
    assert req.history_n == 30


def test_northbound_request_history_only():
    from cn_stock_mcp.server.schemas import NorthboundRequest

    req = NorthboundRequest(include=["history"], history_n=60)
    assert req.include == ["history"]
    assert req.history_n == 60


def test_northbound_request_empty_include_fails():
    from cn_stock_mcp.server.schemas import NorthboundRequest

    with pytest.raises(ValueError, match="at least one"):
        NorthboundRequest(include=[])


def test_northbound_request_dedup_include():
    from cn_stock_mcp.server.schemas import NorthboundRequest

    req = NorthboundRequest(include=["daily_summary", "daily_summary", "history"])
    assert req.include == ["daily_summary", "history"]


def test_northbound_totals_use_same_northbound_session_and_preserve_zero():
    rows = [
        {"交易日": "2026-05-11", "板块": "港股通(沪)", "资金方向": "南向", "成交净买额": 99},
        {"交易日": "2026-05-08", "板块": "沪股通", "资金方向": "北向", "成交净买额": 10},
        {"交易日": "2026-05-07", "板块": "深股通", "资金方向": "北向", "成交净买额": 20},
    ]
    summary = build_daily_summary_from_flow_summary(rows)
    assert summary.trade_date == "2026-05-08"
    assert summary.sh_north_net_buy == 10
    assert summary.sz_north_net_buy is None
    assert summary.total_north_net_buy is None
    assert "沪股通10.00亿" in build_northbound_summary_text(summary, [])

    rows += [{"交易日": "2026-05-08", "板块": "深股通", "资金方向": "北向", "成交净买额": -10}]
    summary = build_daily_summary_from_flow_summary(rows)
    assert summary.total_north_net_buy == 0.0
    text = build_northbound_summary_text(summary, [])
    assert "成交净买额0.00亿" in text
    assert "净流入" not in text and "净流出" not in text


@pytest.mark.parametrize(
    ("limit", "expected_dates"),
    [
        (None, ["2025-12-30", "2025-12-31"]),
        (1, ["2025-12-31"]),
        (2, ["2025-12-30", "2025-12-31"]),
    ],
)
def test_northbound_history_keeps_recent_dated_observations(limit, expected_dates):
    from datetime import date, datetime
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    import pandas
    from cn_stock_mcp.providers.akshare_provider import AKShareProvider

    rows = [
        {"日期": date(2025, 12, 30), "当日成交净买额": None, "持股市值": 111},
        {"日期": datetime(2025, 12, 31, 0, 0), "当日成交净买额": 0, "持股市值": 333},
        {"日期": None, "持股市值": 900},
        {"日期": pandas.NaT, "持股市值": 998},
        {"日期": "2025-02-30", "持股市值": 999},
    ]
    fetch = MagicMock(return_value=SimpleNamespace(to_dict=lambda orient: rows))
    provider = AKShareProvider.__new__(AKShareProvider)
    provider._require_ak = lambda: SimpleNamespace(stock_hsgt_hist_em=fetch)
    provider._call_ak_quietly = lambda endpoint, **kwargs: endpoint(**kwargs)

    observed = provider.get_northbound_history(limit=limit)
    assert [r.date for r in observed] == expected_dates
    assert observed[-1].net_buy_amount == 0
    assert observed[-1].hold_market_cap == 333
    if len(observed) == 2:
        assert observed[0].net_buy_amount is None
    fetch.assert_called_once_with(symbol="北向资金")


def test_northbound_history_all_unverifiable_has_no_dated_observations():
    from types import SimpleNamespace
    from cn_stock_mcp.providers.akshare_provider import AKShareProvider

    rows = [{"日期": None, "持股市值": 999}, {"日期": "NaT", "当日成交净买额": 0}]
    provider = AKShareProvider.__new__(AKShareProvider)
    provider._require_ak = lambda: SimpleNamespace(stock_hsgt_hist_em=lambda **kwargs: None)
    provider._call_ak_quietly = lambda endpoint, **kwargs: SimpleNamespace(to_dict=lambda orient: rows)
    assert provider.get_northbound_history(limit=1) == []


@pytest.mark.parametrize(
    ("raw_name", "raw_code"),
    [(None, None), ("--", "-"), ("  ", "NA"), ("nan", "<NA>")],
)
def test_northbound_optional_leader_keeps_valid_flow_history(
    monkeypatch, akshare_fixture_http, raw_name, raw_code
):
    from importlib import import_module
    from types import SimpleNamespace

    import akshare

    from cn_stock_mcp.infra.json_utils import to_json_safe
    from cn_stock_mcp.server.mcp_server import create_server

    def row(day, name, code, nav):
        return {
            "TRADE_DATE": day, "MUTUAL_TYPE": "005", "NET_DEAL_AMT": nav,
            "BUY_AMT": 150, "SELL_AMT": 150, "ACCUM_DEAL_AMT": 2_000_000,
            "FUND_INFLOW": 0, "QUOTA_BALANCE": 5200, "HOLD_MARKET_CAP": 240,
            "LEAD_STOCKS_NAME": name, "LEAD_STOCKS_CODE": code, "LS_CHANGE_RATE": 0,
            "INDEX_CLOSE_PRICE": 3920, "INDEX_CHANGE_RATE": 0,
        }

    report = "RPT_MUTUAL_DEAL_HISTORY"
    requests = []
    rows = [
        row("2030-01-02 00:00:00", raw_name, raw_code, 0),
        row("2030-01-01 00:00:00", "模拟沪深通成分股", "000001", 150),
    ]

    def fixture_get(url, *, params):
        assert url.startswith("https://datacenter-web.eastmoney.com/")
        assert params["reportName"] == report
        assert params["filter"] == '(MUTUAL_TYPE="005")'
        requests.append(params["pageNumber"])
        return SimpleNamespace(json=lambda: {"result": {"pages": 1, "data": rows}})

    sdk = import_module(akshare.stock_hsgt_hist_em.__module__)
    akshare_fixture_http(sdk, get=fixture_get)
    monkeypatch.setattr(sdk, "get_tqdm", lambda: (lambda result, **_kwargs: result))
    response = create_server(profile_override="full").call_tool(
        "northbound", {"include": ["history"], "history_n": 2},
    )
    assert response["success"], response["error"]
    data = to_json_safe(response["data"])
    assert requests == ["1", 1]
    assert data["history_count"] == 2
    assert "持股市值240.00亿" in data["summary"]
    assert "领涨股" not in data["summary"]
    previous, latest = data["history"]
    assert (previous["date"], previous["leading_stock"], previous["leading_stock_code"]) == (
        "2030-01-01", "模拟沪深通成分股", "000001"
    )
    assert previous["net_buy_amount"] == 1.5
    assert (latest["date"], latest["leading_stock"], latest["leading_stock_code"]) == (
        "2030-01-02", None, None
    )
    assert latest["net_buy_amount"] == latest["daily_inflow"] == latest["leading_stock_change"] == 0
    assert latest["hold_market_cap"] == 240


@pytest.mark.parametrize("history_day", ["2030-01-01", "2030-01-02"])
def test_northbound_summary_labels_daily_and_historical_observation_dates(
    monkeypatch, akshare_fixture_http, history_day
):
    from importlib import import_module
    from types import SimpleNamespace

    import akshare

    from cn_stock_mcp.infra.json_utils import to_json_safe
    from cn_stock_mcp.server.mcp_server import create_server

    def daily_row(board, raw_net):
        # Match the SDK's positional source fields; values are synthetic.
        return dict(zip(
            ("TRADE_DATE", "MUTUAL_TYPE", "BOARD_TYPE", "MUTUAL_TYPE_NAME", "FUNDS_DIRECTION",
             "INDEX_CODE", "INDEX_NAME", "BOARD_CODE", "status", "dayNetAmtIn", "dayAmtRemain",
             "dayAmtThreshold", "f104", "f105", "f106", "INDEX_f3", "netBuyAmt"),
            ("2030-01-02 00:00:00", "x", "模拟类型", board, "北向", "x", "合成指数", "x",
             "已收盘", None, None, None, None, None, None, 0, raw_net),
            strict=True,
        ))

    hist_row = {
        "TRADE_DATE": history_day + " 00:00:00", "MUTUAL_TYPE": "005", "NET_DEAL_AMT": 300,
        "BUY_AMT": 550, "SELL_AMT": 250, "ACCUM_DEAL_AMT": 2_000_000,
        "FUND_INFLOW": 100, "QUOTA_BALANCE": 500, "HOLD_MARKET_CAP": 12.5,
        "LEAD_STOCKS_NAME": "合成证券", "LEAD_STOCKS_CODE": "000001", "LS_CHANGE_RATE": 0,
        "INDEX_CLOSE_PRICE": 3880, "INDEX_CHANGE_RATE": 0,
    }

    def source(_url, *, params):
        if params["reportName"] == "RPT_MUTUAL_QUOTA":
            data = [daily_row("沪股通", 100000), daily_row("深股通", -100000)]
        else:
            assert params["reportName"] == "RPT_MUTUAL_DEAL_HISTORY"
            data = [hist_row]
        return SimpleNamespace(json=lambda: {"result": {"pages": 1, "data": data}})

    scripts = {fn.__module__ for fn in (akshare.stock_hsgt_hist_em, akshare.stock_hsgt_fund_flow_summary_em)}
    for module_path in scripts:
        module = import_module(module_path)
        akshare_fixture_http(module, get=source)
        if hasattr(module, "get_tqdm"):
            monkeypatch.setattr(module, "get_tqdm", lambda: (lambda rows, **_kwargs: rows))
    result = to_json_safe(create_server(profile_override="full").call_tool(
        "northbound", {"include": ["daily_summary", "history"], "history_n": 1},
    ))
    assert result["success"], result["error"]
    data = result["data"]
    assert data["daily_summary"]["trade_date"] == "2030-01-02"
    assert data["daily_summary"]["total_north_net_buy"] == 0
    assert data["history"][0]["date"] == history_day
    assert data["history"][0]["net_buy_amount"] == 3
    assert data["history"][0]["hold_market_cap"] == 12.5
    assert data["summary"] == (
        "日汇总（2030-01-02）：北向资金成交净买额0.00亿，沪股通10.00亿，深股通-10.00亿"
        f"；历史记录（{history_day}）：持股市值12.50亿，领涨股合成证券"
    )


@pytest.mark.parametrize(
    ("repeat", "prepend", "expected_shanghai", "expected_total"),
    [(None, False, 10, 0), (200000, False, None, None),
     (200000, True, None, None), (100000, False, 10, 0)],
)
def test_northbound_daily_duplicate_board_rows_only_use_consistent_observations(
    monkeypatch, akshare_fixture_http, repeat, prepend, expected_shanghai, expected_total
):
    from importlib import import_module
    from types import SimpleNamespace

    import akshare

    from cn_stock_mcp.infra.json_utils import to_json_safe
    from cn_stock_mcp.server.mcp_server import create_server

    def row(board, raw_net, up=None):
        return dict(zip(
            ("TRADE_DATE", "MUTUAL_TYPE", "BOARD_TYPE", "MUTUAL_TYPE_NAME", "FUNDS_DIRECTION",
             "INDEX_CODE", "INDEX_NAME", "BOARD_CODE", "status", "dayNetAmtIn", "dayAmtRemain",
             "dayAmtThreshold", "f104", "f105", "f106", "INDEX_f3", "netBuyAmt"),
            ("2030-01-02 00:00:00", "001", "合成", board, "北向", "x", "合成指数", "x",
             "已收盘", None, None, None, up, None, None, 0, raw_net),
            strict=True,
        ))

    initial = [row("沪股通", 100000, 0), row("深股通", -100000)]
    repeated = row("沪股通", repeat)
    rows = [repeated, *initial] if prepend else [*initial, repeated]

    def fixture_get(url, *, params):
        assert url.startswith("https://datacenter-web.eastmoney.com/")
        assert params["reportName"] == "RPT_MUTUAL_QUOTA"
        return SimpleNamespace(json=lambda: {"result": {"data": rows}})

    sdk = import_module(akshare.stock_hsgt_fund_flow_summary_em.__module__)
    akshare_fixture_http(sdk, get=fixture_get)
    result = to_json_safe(create_server(profile_override="full").call_tool(
        "northbound", {"include": ["daily_summary"]},
    ))
    assert result["success"], result["error"]
    data = result["data"]
    daily = data["daily_summary"]
    assert daily["trade_date"] == "2030-01-02" and len(daily["items"]) == 3
    assert daily["sh_north_net_buy"] == expected_shanghai
    assert daily["sz_north_net_buy"] == -10
    assert daily["total_north_net_buy"] == expected_total
    assert daily["sh_north_up_count"] == 0 and daily["sh_north_down_count"] is None
    assert "沪股通上涨0只，下跌数未提供" in data["summary"]
    if expected_total is None:
        assert "北向资金成交净买" not in data["summary"]
    else:
        assert "北向资金成交净买额0.00亿" in data["summary"]
