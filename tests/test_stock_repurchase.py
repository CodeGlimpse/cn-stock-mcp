"""Tests for stock_repurchase usecase with mocked provider."""
from unittest.mock import MagicMock, patch

import pytest

from cn_stock_mcp.app.usecases.stock_repurchase import StockRepurchaseUseCase
from cn_stock_mcp.server.schemas import StockRepurchaseRequest


def _make_rows():
    return [
        {"序号": 1, "股票代码": "300347", "股票简称": "泰格医药", "最新价": 49.09, "计划回购价格区间": 60.0, "计划回购数量区间-下限": 8333333.0, "计划回购数量区间-上限": 16666666.0, "占公告前一日总股本比例-下限": 0.97, "占公告前一日总股本比例-上限": 1.94, "计划回购金额区间-下限": 500000000.0, "计划回购金额区间-上限": 1000000000.0, "回购起始时间": "2026-05-13", "实施进度": "董事会预案", "已回购股份价格区间-下限": None, "已回购股份价格区间-上限": None, "已回购股份数量": None, "已回购金额": None, "最新公告日期": "2026-05-14"},
        {"序号": 2, "股票代码": "002959", "股票简称": "小熊电器", "最新价": 40.27, "计划回购价格区间": 65.0, "计划回购数量区间-下限": 1153847.0, "计划回购数量区间-上限": 2307692.0, "占公告前一日总股本比例-下限": 0.74, "占公告前一日总股本比例-上限": 1.48, "计划回购金额区间-下限": 794600.0, "计划回购金额区间-上限": 794600.0, "回购起始时间": "2026-04-24", "实施进度": "实施中", "已回购股份价格区间-下限": 39.69, "已回购股份价格区间-上限": 39.77, "已回购股份数量": 20000.0, "已回购金额": 794600.0, "最新公告日期": "2026-05-14"},
        {"序号": 3, "股票代码": "688108", "股票简称": "赛诺医疗", "最新价": 22.49, "计划回购价格区间": 35.1, "计划回购数量区间-下限": 428000.0, "计划回购数量区间-上限": 854000.0, "占公告前一日总股本比例-下限": 0.10, "占公告前一日总股本比例-上限": 0.20, "计划回购金额区间-下限": 19925390.0, "计划回购金额区间-上限": 19925390.0, "回购起始时间": "2026-02-25", "实施进度": "完成实施", "已回购股份价格区间-下限": 21.58, "已回购股份价格区间-上限": 22.22, "已回购股份数量": 910000.0, "已回购金额": 19925388.88, "最新公告日期": "2026-05-14"},
    ]


def test_repurchase_all():
    uc = StockRepurchaseUseCase()
    mock_provider = MagicMock()
    mock_provider.get_stock_repurchase.return_value = _make_rows()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = StockRepurchaseRequest()
        result = uc.execute(req)
    assert result["total_count"] == 3


def test_repurchase_filter_status():
    uc = StockRepurchaseUseCase()
    mock_provider = MagicMock()
    mock_provider.get_stock_repurchase.return_value = _make_rows()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = StockRepurchaseRequest(status="实施中")
        result = uc.execute(req)
    assert result["total_count"] == 1
    assert result["items"][0]["progress"] == "实施中"


def test_repurchase_filter_completed():
    uc = StockRepurchaseUseCase()
    mock_provider = MagicMock()
    mock_provider.get_stock_repurchase.return_value = _make_rows()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = StockRepurchaseRequest(status="完成实施")
        result = uc.execute(req)
    assert result["total_count"] == 1
    assert result["items"][0]["name"] == "赛诺医疗"


def test_repurchase_sort_by_amount():
    uc = StockRepurchaseUseCase()
    mock_provider = MagicMock()
    mock_provider.get_stock_repurchase.return_value = _make_rows()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = StockRepurchaseRequest(sort_by="done_amount", descending=True)
        result = uc.execute(req)
    # 实施中(794600) > 完成实施(19925388.88) > 董事会预案(None)
    # None goes to -inf when descending, so completed first
    assert result["items"][0]["done_amount"] == 19925388.88


def test_repurchase_top_n():
    uc = StockRepurchaseUseCase()
    mock_provider = MagicMock()
    mock_provider.get_stock_repurchase.return_value = _make_rows()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = StockRepurchaseRequest(top_n=2)
        result = uc.execute(req)
    assert result["total_count"] == 2


def test_repurchase_uses_cache():
    uc = StockRepurchaseUseCase()
    raw = _make_rows()
    uc.cache.set("repurchase:all", raw)
    mock_provider = MagicMock()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = StockRepurchaseRequest()
        result = uc.execute(req)
    mock_provider.get_stock_repurchase.assert_not_called()
    assert result["total_count"] == 3


def test_repurchase_summary():
    uc = StockRepurchaseUseCase()
    mock_provider = MagicMock()
    mock_provider.get_stock_repurchase.return_value = _make_rows()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = StockRepurchaseRequest()
        result = uc.execute(req)
    assert "回购明细" in result["summary"]
    assert "金额未知" in result["summary"]


def test_repurchase_date_sort_does_not_spend_top_n_on_unknown_dates(monkeypatch):
    monkeypatch.setattr(StockRepurchaseUseCase, "_shared_cache", None)
    uc = StockRepurchaseUseCase()
    mock_provider = MagicMock()
    mock_provider.get_stock_repurchase.return_value = _make_rows() + [
        {"股票代码": "600001", "股票简称": "模拟甲", "回购起始时间": None, "最新公告日期": float("nan")},
        {"股票代码": "600002", "股票简称": "模拟乙", "回购起始时间": float("nan"), "最新公告日期": "NaT"},
    ]
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        for descending, expected in (
            (True, ["2026-05-13", "2026-04-24"]),
            (False, ["2026-02-25", "2026-04-24"]),
        ):
            params = {"sort_by": "start_date", "descending": descending}
            top = uc.execute(StockRepurchaseRequest(**params, top_n=2))
            assert [item["start_date"] for item in top["items"]] == expected
            all_rows = uc.execute(StockRepurchaseRequest(**params))
            assert [item["start_date"] for item in all_rows["items"][-2:]] == [None, None]
            assert [item["latest_announce_date"] for item in all_rows["items"][-2:]] == [None, None]
            assert all_rows["total_count"] == 5


def test_repurchase_total_requires_complete_amounts_in_returned_rows():
    from cn_stock_mcp.app.services.cache_service import CacheService

    uc = StockRepurchaseUseCase()
    uc.cache = CacheService(maxsize=4, ttl=60)
    source = MagicMock()
    source.get_stock_repurchase.return_value = [
        {"股票代码": "600001", "股票简称": "sample known", "已回购金额": 500000000},
        {"股票代码": "600002", "股票简称": "sample zero", "已回购金额": 0},
        {"股票代码": "600003", "股票简称": "sample unknown", "已回购金额": None},
    ]
    with patch.object(uc.router, "get_provider", return_value=source):
        full = uc.execute(StockRepurchaseRequest())
        shown = uc.execute(StockRepurchaseRequest(top_n=1))
        known_zero = uc.execute(StockRepurchaseRequest(symbol="600002.SH"))
    assert "已回购总额" not in full["summary"] and "1条金额未知" in full["summary"]
    assert full["returned_done_amount"] is None and full["returned_done_amount_missing_count"] == 1
    assert shown["total_count"] == 1 and shown["matched_count"] == 3
    assert shown["returned_done_amount"] == 500000000 and "返回明细已回购总额" in shown["summary"]
    assert known_zero["returned_done_amount"] == 0 and known_zero["returned_done_amount_missing_count"] == 0


@pytest.mark.parametrize(
    ("amount", "displayed"),
    [(240_000, "0.0024"), (-240_000, "-0.0024"), (5e-324, "5e-332"),
     (0, "0.00"), (1_200_000, "0.01")],
)
def test_repurchase_summary_does_not_round_observed_nonzero_cash_to_zero(amount, displayed):
    from cn_stock_mcp.providers.adapters.akshare_stock_repurchase_adapters import (
        adapt_repurchase_row,
        build_repurchase_summary,
        summarize_returned_done_amount,
    )

    items = [adapt_repurchase_row({"股票代码": "600001", "股票简称": "fixture", "已回购金额": amount})]
    total, missing = summarize_returned_done_amount(items)
    assert total == amount and missing == 0
    text = build_repurchase_summary(items, "all", len(items), total, missing)
    assert text.endswith(f"返回明细已回购总额 {displayed} 亿")


@pytest.mark.parametrize(("status", "planned_amount", "actual_amount"), [
    ("股东大会否决", 700_000_000, None),
    ("停止实施", 500_000_000, 20_000_000),
])
def test_repurchase_filters_reported_rejected_and_stopped_stages(
    monkeypatch, status, planned_amount, actual_amount,
):
    from types import SimpleNamespace

    from pandas import DataFrame

    from cn_stock_mcp.app.services.provider_router import ProviderRouter
    from cn_stock_mcp.providers.akshare_provider import AKShareProvider
    from cn_stock_mcp.server.mcp_server import create_server

    provider = AKShareProvider()
    feed_calls = []

    def fixture():
        feed_calls.append(True)
        return DataFrame([
            {"股票代码": "600001", "股票简称": "fixture", "实施进度": status,
             "计划回购金额区间-上限": planned_amount, "已回购金额": actual_amount},
            {"股票代码": "600002", "股票简称": "control", "实施进度": "完成实施",
             "计划回购金额区间-上限": 10_000_000, "已回购金额": 0},
        ])

    monkeypatch.setattr(ProviderRouter, "get_provider", lambda _self, _name: provider)
    monkeypatch.setattr(provider, "_require_ak", lambda: SimpleNamespace(stock_repurchase_em=fixture))
    monkeypatch.setattr(StockRepurchaseUseCase, "_shared_cache", None)
    server = create_server(profile_override="full")
    payload = server.call_tool("stock_repurchase", {"status": status})

    assert payload["success"], payload
    data = payload["data"]
    assert data["total_count"] == data["matched_count"] == 1
    assert data["items"][0]["progress"] == status
    assert data["items"][0]["plan_amount_max"] == planned_amount
    assert data["items"][0]["done_amount"] == data["returned_done_amount"] == actual_amount
    assert data["returned_done_amount_missing_count"] == int(actual_amount is None)
    assert status in data["summary"]
    if actual_amount is None:
        assert "已回购总额" not in data["summary"]
    else:
        assert "返回明细已回购总额 0.20 亿" in data["summary"]
    control = server.call_tool("stock_repurchase", {"status": "完成实施"})
    assert control["success"] and control["data"]["returned_done_amount"] == 0
    assert len(feed_calls) == 1
