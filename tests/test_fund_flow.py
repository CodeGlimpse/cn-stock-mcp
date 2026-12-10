"""Tests for fund_flow usecase with mocked provider."""
from unittest.mock import MagicMock, patch
import pytest

from cn_stock_mcp.app.usecases.fund_flow import FundFlowUseCase
from cn_stock_mcp.server.schemas import FundFlowRequest


def _make_market_rows():
    return [
        {"日期": "2026-05-12", "上证-收盘价": 4214.49, "上证-涨跌幅": -0.25, "深证-收盘价": 15824.92, "深证-涨跌幅": -0.47,
         "主力净流入-净额": -1.221e11, "主力净流入-净占比": -3.77,
         "超大单净流入-净额": -6.856e10, "超大单净流入-净占比": -2.11,
         "大单净流入-净额": -5.357e10, "大单净流入-净占比": -1.65,
         "中单净流入-净额": 2.992e10, "中单净流入-净占比": 0.92,
         "小单净流入-净额": 9.221e10, "小单净流入-净占比": 2.84},
        {"日期": "2026-05-13", "上证-收盘价": 4242.57, "上证-涨跌幅": 0.67, "深证-收盘价": 16089.75, "深证-涨跌幅": 1.67,
         "主力净流入-净额": 3.847e9, "主力净流入-净占比": 0.12,
         "超大单净流入-净额": 2.410e10, "超大单净流入-净占比": 0.74,
         "大单净流入-净额": -2.025e10, "大单净流入-净占比": -0.62,
         "中单净流入-净额": -2.055e10, "中单净流入-净占比": -0.63,
         "小单净流入-净额": 1.670e10, "小单净流入-净占比": 0.52},
    ]


def _make_industry_rows():
    return [
        {"序号": 1, "行业": "燃气", "行业指数": 2043.58, "行业-涨跌幅": 0.86, "流入资金": 11.46, "流出资金": 11.19, "净额": 0.27, "公司家数": 27, "领涨股": "贵州燃气", "领涨股-涨跌幅": 9.04, "当前价": 7.60},
        {"序号": 2, "行业": "港口航运", "行业指数": 1293.37, "行业-涨跌幅": 0.79, "流入资金": 36.44, "流出资金": 31.48, "净额": 4.96, "公司家数": 36, "领涨股": "招商南油", "领涨股-涨跌幅": 9.96, "当前价": 5.41},
        {"序号": 3, "行业": "养殖业", "行业指数": 3019.78, "行业-涨跌幅": 0.52, "流入资金": 24.81, "流出资金": 21.76, "净额": 3.05, "公司家数": 36, "领涨股": "天邦食品", "领涨股-涨跌幅": 10.04, "当前价": 3.07},
    ]


def _make_stock_rows():
    return [
        {"日期": "2026-05-12", "收盘价": 1354.55, "涨跌幅": -0.50,
         "主力净流入-净额": -1.123e9, "主力净流入-净占比": -16.31,
         "超大单净流入-净额": -2.418e8, "超大单净流入-净占比": -3.51,
         "大单净流入-净额": -8.811e8, "大单净流入-净占比": -12.80,
         "中单净流入-净额": 1.123e9, "中单净流入-净占比": 16.31,
         "小单净流入-净额": -1.842e5, "小单净流入-净占比": -0.0},
        {"日期": "2026-05-13", "收盘价": 1344.09, "涨跌幅": -0.77,
         "主力净流入-净额": -1.178e9, "主力净流入-净占比": -15.39,
         "超大单净流入-净额": -1.155e9, "超大单净流入-净占比": -15.09,
         "大单净流入-净额": -2.298e7, "大单净流入-净占比": -0.30,
         "中单净流入-净额": 1.178e9, "中单净流入-净占比": 15.39,
         "小单净流入-净额": -2.679e5, "小单净流入-净占比": -0.0},
    ]


def test_fund_flow_market():
    uc = FundFlowUseCase()
    mock_provider = MagicMock()
    mock_provider.get_market_fund_flow.return_value = _make_market_rows()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = FundFlowRequest(include=["market"])
        result = uc.execute(req)
    assert result["market_count"] == 2
    item = result["market"][-1]
    assert item["date"] == "2026-05-13"
    assert item["main_net_inflow"] == pytest.approx(3.847e9, rel=1e-3)


def test_fund_flow_industry():
    uc = FundFlowUseCase()
    mock_provider = MagicMock()
    mock_provider.get_industry_fund_flow.return_value = _make_industry_rows()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = FundFlowRequest(include=["industry"], sort_by="net_inflow", descending=True)
        result = uc.execute(req)
    assert result["industry_count"] == 3
    item = result["industry"][0]
    assert item["name"] == "港口航运"  # net_inflow 4.96 highest


def test_fund_flow_stock():
    uc = FundFlowUseCase()
    mock_provider = MagicMock()
    mock_provider.get_stock_fund_flow.return_value = _make_stock_rows()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = FundFlowRequest(include=["stock"], symbol="600519")
        result = uc.execute(req)
    assert result["stock_count"] == 2
    item = result["stock"][-1]
    assert item["main_net_inflow"] == pytest.approx(-1.178e9, rel=1e-3)


def test_fund_flow_stock_no_symbol():
    uc = FundFlowUseCase()
    with pytest.raises(ValueError, match="symbol is required"):
        req = FundFlowRequest(include=["stock"])
        uc.execute(req)


def test_fund_flow_top_n():
    uc = FundFlowUseCase()
    mock_provider = MagicMock()
    mock_provider.get_industry_fund_flow.return_value = _make_industry_rows()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = FundFlowRequest(include=["industry"], top_n=2)
        result = uc.execute(req)
    assert result["industry_count"] == 2


def test_fund_flow_uses_cache():
    uc = FundFlowUseCase()
    raw = _make_market_rows()
    uc.cache.set("fundflow:market", raw)
    mock_provider = MagicMock()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = FundFlowRequest(include=["market"])
        result = uc.execute(req)
    mock_provider.get_market_fund_flow.assert_not_called()
    assert result["market_count"] == 2


def test_fund_flow_summary():
    uc = FundFlowUseCase()
    mock_provider = MagicMock()
    mock_provider.get_market_fund_flow.return_value = _make_market_rows()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = FundFlowRequest(include=["market"])
        result = uc.execute(req)
    assert "沪深市场" in result["summary"]
    assert "净流入" in result["summary"] or "净流出" in result["summary"]


def test_fund_flow_respects_qualified_market_and_cache_aliases():
    from cn_stock_mcp.app.services.cache_service import CacheService

    use_case = FundFlowUseCase()
    use_case.cache = CacheService(maxsize=16, ttl=30)
    provider = MagicMock()
    provider.get_stock_fund_flow.side_effect = lambda *, stock, market: [
        {"日期": "2026-05-13", "主力净流入-净额": {"sh": 10, "sz": 20, "bj": 30}[market]},
    ]
    with patch.object(use_case.router, "get_provider", return_value=provider):
        for symbol, value in [
            ("000001.SH", 10), ("000001.SZ", 20), ("SZ000001", 20),
            ("920001.BJ", 30), ("bj920001", 30), ("920001", 30),
        ]:
            result = use_case.execute(FundFlowRequest(include=["stock"], symbol=symbol))
            assert result["stock"][0]["main_net_inflow"] == value
    assert [call.kwargs for call in provider.get_stock_fund_flow.call_args_list] == [
        {"stock": "000001", "market": "sh"},
        {"stock": "000001", "market": "sz"},
        {"stock": "920001", "market": "bj"},
    ]


def test_fund_flow_rejects_unknown_exchange_without_provider_call():
    from cn_stock_mcp.providers.errors import ProviderError

    use_case = FundFlowUseCase()
    provider = MagicMock()
    with patch.object(use_case.router, "get_provider", return_value=provider):
        with pytest.raises(ProviderError, match="SH, SZ, or BJ") as exc:
            use_case.execute(FundFlowRequest(include=["stock"], symbol="777001.XY"))
    assert exc.value.code == "INVALID_ARGUMENT"
    provider.get_stock_fund_flow.assert_not_called()


def test_fund_flow_limits_to_latest_dated_observation_with_neutral_zero():
    from cn_stock_mcp.app.services.cache_service import CacheService

    uc = FundFlowUseCase()
    uc.cache = CacheService(maxsize=16, ttl=30)
    provider = MagicMock()
    rows = [
        {"日期": "2026-05-14", "主力净流入-净额": 0},
        {"日期": "2026-05-13", "主力净流入-净额": 500000000},
        {"日期": "NaT", "主力净流入-净额": 900000000},
    ]
    provider.get_market_fund_flow.return_value = rows
    provider.get_stock_fund_flow.return_value = rows
    with patch.object(uc.router, "get_provider", return_value=provider):
        result = uc.execute(FundFlowRequest(include=["market", "stock"], symbol="600519.SH", top_n=1))
        full = uc.execute(FundFlowRequest(include=["market", "stock"], symbol="600519.SH"))
    assert [item["date"] for item in result["market"]] == ["2026-05-14"]
    assert [item["date"] for item in result["stock"]] == ["2026-05-14"]
    assert "2026-05-14" in result["summary"]
    assert "主力净额0" in result["summary"]
    assert "净流出" not in result["summary"]
    assert result["meta"]["unknown_date_count"] == {"market": 1, "stock": 1}
    assert [item["date"] for item in full["market"]] == ["2026-05-13", "2026-05-14", None]
    assert "2026-05-14" in full["summary"] and "主力净额0" in full["summary"]


def test_fund_flow_does_not_substitute_earlier_value_when_latest_is_unknown():
    from cn_stock_mcp.providers.adapters.akshare_fund_flow_adapters import (
        adapt_market_fund_flow_row, build_fund_flow_summary,
    )

    market = [adapt_market_fund_flow_row(row) for row in [
        {"日期": "2026-05-13", "主力净流入-净额": 100},
        {"日期": "2026-05-14", "主力净流入-净额": float("nan")},
    ]]
    assert market[-1].main_net_inflow is None
    assert build_fund_flow_summary(market, [], []) == "沪深市场 2026-05-14 主力净额不可用"


@pytest.mark.parametrize("period", ["3日", "5日", "10日"])
def test_industry_fund_flow_change_sort_reads_requested_period(period):
    from cn_stock_mcp.app.services.cache_service import CacheService

    uc = FundFlowUseCase()
    uc.cache = CacheService(maxsize=16, ttl=30)
    provider = MagicMock()
    provider.get_industry_fund_flow.return_value = [
        {"行业": "negative", "阶段涨跌幅": "-3.25%", "行业-涨跌幅": 90, "净额": 3},
        {"行业": "unknown", "阶段涨跌幅": "--", "行业-涨跌幅": 100, "净额": 20},
        {"行业": "winner", "阶段涨跌幅": 4.5, "行业-涨跌幅": -80, "净额": -20},
        {"行业": "flat", "阶段涨跌幅": "0%", "行业-涨跌幅": -90, "净额": 12},
        {"行业": "instant only", "行业-涨跌幅": 110, "净额": 80},
    ]
    with patch.object(uc.router, "get_provider", return_value=provider):
        query = {"include": ["industry"], "period": period, "sort_by": "change_pct"}
        descending = uc.execute(FundFlowRequest(**query))["industry"]
        ascending = uc.execute(FundFlowRequest(**query, descending=False))["industry"]
        top = uc.execute(FundFlowRequest(**query, top_n=1))["industry"]
        inflow = uc.execute(FundFlowRequest(include=["industry"], period=period, sort_by="net_inflow"))["industry"]

    provider.get_industry_fund_flow.assert_called_once_with(symbol=period)
    assert [(r["name"], r["change_pct"]) for r in descending] == [
        ("winner", 4.5), ("flat", 0), ("negative", -3.25), ("unknown", None), ("instant only", None),
    ]
    assert [r["name"] for r in ascending] == ["negative", "flat", "winner", "unknown", "instant only"]
    assert top == [descending[0]]
    assert [r["net_inflow"] for r in inflow] == [80, 20, 12, 3, -20]


def test_industry_fund_flow_instant_does_not_read_historical_field():
    from cn_stock_mcp.providers.adapters.akshare_fund_flow_adapters import adapt_industry_fund_flow_row

    row = {"行业": "Synthetic", "行业-涨跌幅": 0, "阶段涨跌幅": "18%"}
    assert adapt_industry_fund_flow_row(row).change_pct == 0
    assert adapt_industry_fund_flow_row(row, period="即时").change_pct == 0
    assert adapt_industry_fund_flow_row({"阶段涨跌幅": "18%"}, period="即时").change_pct is None


@pytest.mark.parametrize(("raw", "expected"), [
    ("+4.2%", 4.2), (" -3.25 % ", -3.25), (0, 0), (None, None), ("--", None),
    ("2%%", None), ("%2", None), (float("inf"), None), (False, None),
])
def test_industry_fund_flow_normalizes_only_supported_period_percent_values(raw, expected):
    from cn_stock_mcp.providers.adapters.akshare_fund_flow_adapters import adapt_industry_fund_flow_row

    item = adapt_industry_fund_flow_row({"阶段涨跌幅": raw, "行业-涨跌幅": 99}, period="5日")
    assert item.change_pct == expected


@pytest.mark.parametrize(("peers", "headline"), [
    ([-300_000_000, 200_000_000], "主力净额同日记录冲突，无法确认"),
    ([200_000_000, -300_000_000], "主力净额同日记录冲突，无法确认"),
    ([0, None], "主力净额0"),
    ([None, 0], "主力净额0"),
    ([None, None], "主力净额不可用"),
])
def test_market_fund_flow_headline_checks_latest_day_before_display_trim(peers, headline):
    from cn_stock_mcp.app.services.cache_service import CacheService

    use_case = FundFlowUseCase()
    use_case.cache = CacheService()
    provider = MagicMock()
    provider.get_market_fund_flow.return_value = [
        {"日期": "2026-05-06", "主力净流入-净额": 700_000_000},
        *[{"日期": "2026-05-07", "主力净流入-净额": value} for value in peers],
        {"日期": "NaT", "主力净流入-净额": 900_000_000},
    ]
    with patch.object(use_case.router, "get_provider", return_value=provider):
        full = use_case.execute(FundFlowRequest(include=["market"]))
        capped = use_case.execute(FundFlowRequest(include=["market"], top_n=1))

    assert full["summary"] == capped["summary"] == f"沪深市场 2026-05-07 {headline}"
    assert full["market_count"] == 4 and capped["market_count"] == 1
    assert [row["main_net_inflow"] for row in full["market"]] == [700_000_000, *peers, 900_000_000]
    assert capped["market"][0]["main_net_inflow"] == peers[-1]
    assert full["meta"] == capped["meta"] == {"unknown_date_count": {"market": 1}}
    provider.get_market_fund_flow.assert_called_once()
