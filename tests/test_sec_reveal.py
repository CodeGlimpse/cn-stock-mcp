"""Tests for sec_reveal usecase with mocked provider."""
from unittest.mock import MagicMock, patch

import pytest

from cn_stock_mcp.app.usecases.sec_reveal import SecRevealUseCase
from cn_stock_mcp.server.schemas import SecRevealRequest


def _make_buy_rows():
    return [
        {"序号": 1, "交易营业部名称": "华源证券股份有限公司湖北分公司", "买入金额": 17740800.0, "买入金额-占总成交比例": 0.409811, "卖出金额": 0, "卖出金额-占总成交比例": 0.0, "净额": 17740800.0, "类型": "日涨幅达到15%的前5只证券"},
        {"序号": 2, "交易营业部名称": "德邦证券股份有限公司上海乍浦路证券营业部", "买入金额": 13099680.0, "买入金额-占总成交比例": 0.302601, "卖出金额": 0, "卖出金额-占总成交比例": 0.0, "净额": 13099680.0, "类型": "日涨幅达到15%的前5只证券"},
    ]


def _make_sell_rows():
    return [
        {"序号": 1, "交易营业部名称": "国信证券股份有限公司佛山南海大沥证券营业部", "买入金额": 0, "买入金额-占总成交比例": 0, "卖出金额": 2534400, "卖出金额-占总成交比例": 0.058544, "净额": -2534400, "类型": "日涨幅达到15%的前5只证券"},
    ]


def _make_active_broker_rows():
    return [
        {"序号": 1, "营业部名称": "深股通专用", "上榜日": "2026-05-13", "买入个股数": 21, "卖出个股数": 25, "买入总金额": 4.578355e9, "卖出总金额": 4.032348e9, "总买卖净额": 5.460066e8, "买入股票": "韶能股份 晋控电力", "营业部代码": "10634757"},
        {"序号": 2, "营业部名称": "广发证券股份有限公司上海浦东新区东方路证券营业部", "上榜日": "2026-05-13", "买入个股数": 2, "卖出个股数": 0, "买入总金额": 4.991726e8, "卖出总金额": 0, "总买卖净额": 4.991726e8, "买入股票": "天准科技 普冉股份", "营业部代码": "10140582"},
    ]


def _make_inst_detail_rows():
    return [
        {"股票代码": "688766", "股票名称": "普冉股份", "交易日期": "2026-05-13", "机构席位买入额": 37813.50, "机构席位卖出额": 76860.40, "类型": None},
        {"股票代码": "688146", "股票名称": "中船特气", "交易日期": "2026-05-13", "机构席位买入额": 22500.38, "机构席位卖出额": 0.0, "类型": None},
    ]


def _make_inst_trace_rows():
    return [
        {"股票代码": "000066", "股票名称": "中国长城", "累积买入额": 266603.70, "买入次数": 5, "累积卖出额": 168342.53, "卖出次数": 5, "净额": 98261.17},
        {"股票代码": "001309", "股票名称": "德明利", "累积买入额": 173933.70, "买入次数": 3, "累积卖出额": 76138.72, "卖出次数": 3, "净额": 97794.98},
    ]


def test_sec_reveal_stock_seat_detail():
    uc = SecRevealUseCase()
    mock_provider = MagicMock()
    mock_provider.get_lhb_stock_seat_detail.side_effect = [_make_buy_rows(), _make_sell_rows()]
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = SecRevealRequest(include=["stock_seat_detail"], symbol="300965", trade_date="20260513")
        result = uc.execute(req)
    assert result["stock_seat_buy_count"] == 2
    assert result["stock_seat_sell_count"] == 1
    assert result["stock_seat_buy"][0]["broker_name"] == "华源证券股份有限公司湖北分公司"
    assert "分公司" in result["stock_seat_buy"][0]["broker_tags"]
    assert result["stock_seat_sell"][0]["net_amount"] == -2534400
    assert "知名游资" in result["stock_seat_sell"][0]["broker_tags"]
    assert result["broker_tag_summary"]["营业部"] >= 2


def test_sec_reveal_active_broker():
    uc = SecRevealUseCase()
    mock_provider = MagicMock()
    mock_provider.get_lhb_active_broker.return_value = _make_active_broker_rows()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = SecRevealRequest(include=["active_broker"], start_date="20260513", end_date="20260513", top_n=1)
        result = uc.execute(req)
    assert result["active_broker_count"] == 1
    assert result["active_broker"][0]["broker_name"] == "深股通专用"
    assert result["active_broker"][0]["broker_tags"] == ["陆股通"]


def test_sec_reveal_institution_detail_and_trace():
    uc = SecRevealUseCase()
    mock_provider = MagicMock()
    mock_provider.get_lhb_institution_detail_sina.return_value = _make_inst_detail_rows()
    mock_provider.get_lhb_institution_trace_sina.return_value = _make_inst_trace_rows()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = SecRevealRequest(include=["institution_detail", "institution_trace"], sort_by="inst_net_amount", top_n=2)
        result = uc.execute(req)
    assert result["institution_detail_count"] == 2
    assert result["institution_trace_count"] == 2
    assert result["institution_detail"][0]["name"] == "中船特气"
    assert result["institution_detail"][0]["inst_net_amount"] == pytest.approx(22500.38)


def test_sec_reveal_filter_symbol():
    uc = SecRevealUseCase()
    mock_provider = MagicMock()
    mock_provider.get_lhb_institution_detail_sina.return_value = _make_inst_detail_rows()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = SecRevealRequest(include=["institution_detail"], symbol="688766")
        result = uc.execute(req)
    assert result["institution_detail_count"] == 1
    assert result["institution_detail"][0]["code"] == "688766"


def test_sec_reveal_requires_symbol_for_stock_detail():
    with pytest.raises(ValueError, match="symbol is required"):
        SecRevealRequest(include=["stock_seat_detail"])


def test_sec_reveal_uses_cache():
    uc = SecRevealUseCase()
    uc.cache.set("secreveal:seat:300965:20260513", {"buy": _make_buy_rows(), "sell": _make_sell_rows()})
    mock_provider = MagicMock()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = SecRevealRequest(include=["stock_seat_detail"], symbol="300965", trade_date="20260513")
        result = uc.execute(req)
    mock_provider.get_lhb_stock_seat_detail.assert_not_called()
    assert result["stock_seat_buy_count"] == 2


def test_sec_reveal_iso_dates_are_canonical_before_cache_and_akshare():
    from cn_stock_mcp.app.services.cache_service import CacheService

    use_case = SecRevealUseCase()
    use_case.cache = CacheService(maxsize=16, ttl=30)
    provider = MagicMock()
    provider.get_lhb_stock_seat_detail.side_effect = [_make_buy_rows(), _make_sell_rows()]
    provider.get_lhb_active_broker.return_value = _make_active_broker_rows()
    with patch.object(use_case.router, "get_provider", return_value=provider):
        args = dict(include=["stock_seat_detail", "active_broker"], symbol="300965")
        first = use_case.execute(SecRevealRequest(**args, trade_date="2026-05-13", start_date="2026-05-12", end_date="2026-05-13"))
        assert provider.get_lhb_stock_seat_detail.call_args.kwargs["date"] == "20260513"
        assert provider.get_lhb_active_broker.call_args.kwargs == {"start_date": "20260512", "end_date": "20260513"}
        assert first == use_case.execute(SecRevealRequest(**args, trade_date="20260513", start_date="20260512", end_date="20260513"))
    assert provider.get_lhb_stock_seat_detail.call_count == 2
    assert provider.get_lhb_active_broker.call_count == 1


@pytest.mark.parametrize("args", [
    {"trade_date": "2026-02-29"},
    {"start_date": "2026-05-13", "end_date": "20260512"},
    {"trade_date": "2026-W01-1"},
])
def test_sec_reveal_rejects_invalid_calendar_dates(args):
    with pytest.raises(ValueError):
        SecRevealRequest(**args)


def test_sec_reveal_institution_net_requires_both_observed_legs():
    from cn_stock_mcp.app.services.cache_service import CacheService

    use_case = SecRevealUseCase()
    use_case.cache = CacheService(maxsize=16, ttl=30)
    provider = MagicMock()
    provider.get_lhb_institution_detail_sina.return_value = [
        {"股票代码": code, "机构席位买入额": buy, "机构席位卖出额": sell}
        for code, buy, sell in [
            ("600001", 20, None), ("600002", float("nan"), 4),
            ("600003", 4, float("inf")), ("600004", 6, 0), ("600005", 0, 0),
        ]
    ]
    with patch.object(use_case.router, "get_provider", return_value=provider):
        result = use_case.execute(SecRevealRequest(include=["institution_detail"], sort_by="inst_net_amount"))
    rows = result["institution_detail"]
    assert [(r["code"], r["inst_net_amount"]) for r in rows] == [
        ("600004", 6), ("600005", 0), ("600001", None), ("600002", None), ("600003", None),
    ]
    assert rows[-2]["inst_buy_amount"] is None and rows[-1]["inst_sell_amount"] is None
    assert "净买入1条" in result["summary"] and "净额未知3条" in result["summary"]


@pytest.mark.parametrize(
    ("buy_nets", "sell_nets", "top_n", "expected_buy", "expected_sell", "unknown"),
    [
        ([70_000_000, 0], [70_000_000, -30_000_000], 1, [70_000_000], [70_000_000], 0),
        ([0, None], [0, float("inf")], 5, [0, None], [0, None], 2),
        ([70_000_000, 0], [70_000_000, -30_000_000], 5,
         [70_000_000, 0], [70_000_000, -30_000_000], 0),
    ],
)
def test_sec_reveal_never_sums_overlapping_seat_rankings(
    monkeypatch, buy_nets, sell_nets, top_n, expected_buy, expected_sell, unknown
):
    from importlib import import_module
    from types import SimpleNamespace

    import akshare

    from cn_stock_mcp.server.mcp_server import create_server

    def row(name, net, buy=100_000_000, sell=30_000_000):
        # The pinned SDK selects buy fields by name and sell fields by position.
        return {
            "SECURITY_CODE": "600001", "SECURITY_NAME_ABBR": "合成证券",
            "TRADE_DATE": "2030-01-02", "OPERATEDEPT_CODE": "mock-only",
            "OPERATEDEPT_NAME": name, "EXPLANATION": "同一上榜原因",
            "MOCK7": None, "MOCK8": None, "MOCK9": None, "MOCK10": None,
            "BUY": buy, "SELL": sell, "NET": net,
            "MOCK14": None, "MOCK15": None, "MOCK16": None, "MOCK17": None,
            "TOTAL_BUYRIO": 0.1, "TOTAL_SELLRIO": 0.2, "MOCK19": None,
        }

    buy_rows = [row("合成证券营业部甲", buy_nets[0]), row("合成证券营业部乙", buy_nets[1], 0, 0)]
    sell_rows = [row("合成证券营业部甲", sell_nets[0]), row("合成证券营业部丙", sell_nets[1], 0)]
    report_buy = "RPT_BILLBOARD_DAILYDETAILSBUY"
    report_sell = "RPT_BILLBOARD_DAILYDETAILSSELL"
    seen = []

    def fixture_get(url, *, params):
        assert url.startswith("https://datacenter-web.eastmoney.com/")
        report = params["reportName"]
        seen.append((report, params["sortColumns"]))
        data = {report_buy: buy_rows, report_sell: sell_rows}[report]
        return SimpleNamespace(json=lambda: {"result": {"data": data}})

    sdk = import_module(akshare.stock_lhb_stock_detail_em.__module__)
    monkeypatch.setattr(sdk, "http", SimpleNamespace(get=fixture_get))
    monkeypatch.setattr(SecRevealUseCase, "_shared_cache", None)
    result = create_server(profile_override="full").call_tool(
        "sec_reveal",
        {"include": ["stock_seat_detail"], "symbol": "600001",
         "trade_date": "2030-01-02", "top_n": top_n},
    )

    assert result["success"], result["error"]
    data = result["data"]
    buy, sell = data["stock_seat_buy"], data["stock_seat_sell"]
    assert seen == [(report_buy, "BUY"), (report_sell, "SELL")]
    assert buy[0]["broker_name"] == sell[0]["broker_name"] == "合成证券营业部甲"
    assert buy[0]["reason_type"] == sell[0]["reason_type"] == "同一上榜原因"
    assert buy[0]["buy_amount"] == sell[0]["buy_amount"] == 100_000_000
    assert [r["net_amount"] for r in buy] == expected_buy
    assert [r["net_amount"] for r in sell] == expected_sell
    assert [r["side"] for r in buy] == ["buy"] * len(expected_buy)
    assert [r["side"] for r in sell] == ["sell"] * len(expected_sell)
    assert data["stock_seat_buy_count"] == len(expected_buy)
    assert data["stock_seat_sell_count"] == len(expected_sell)
    assert f"个股席位买榜{len(expected_buy)}条/卖榜{len(expected_sell)}条" in data["summary"]
    assert "榜单可能重叠，不合计净额" in data["summary"]
    assert "合计净额1.40亿" not in data["summary"]
    if unknown:
        assert f"净额未知{unknown}条" in data["summary"]
    else:
        assert "净额未知" not in data["summary"]
