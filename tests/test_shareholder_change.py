"""Tests for shareholder_change usecase with mocked provider."""
from unittest.mock import MagicMock, patch

import pytest

from cn_stock_mcp.app.usecases.shareholder_change import ShareholderChangeUseCase
from cn_stock_mcp.server.schemas import ShareholderChangeRequest


def _make_top10_rows():
    return [
        {"名次": 1, "股东名称": "中国贵州茅台酒厂(集团)有限责任公司", "股份类型": "流通A股", "持股数": 679957491, "占总股本持股比例": 54.30, "增减": 678094, "变动比率": 0.10},
        {"名次": 2, "股东名称": "香港中央结算有限公司", "股份类型": "流通A股", "持股数": 61040802, "占总股本持股比例": 4.87, "增减": -11825397, "变动比率": -16.23},
        {"名次": 3, "股东名称": "贵州省国有资本运营有限责任公司", "股份类型": "流通A股", "持股数": 56996777, "占总股本持股比例": 4.55, "增减": "不变", "变动比率": "NaN"},
    ]


def _make_change_rows():
    return [
        {"序号": 1, "股东名称": "华夏基金", "股东类型": "基金", "期末持股只数统计-总持有": 150, "期末持股只数统计-新进": 10, "期末持股只数统计-增加": 20, "期末持股只数统计-不变": 80, "期末持股只数统计-减少": 30, "流通市值统计": 5000000000.0, "持有个股": "600519,000858"},
        {"序号": 2, "股东名称": "全国社保基金", "股东类型": "社保", "期末持股只数统计-总持有": 80, "期末持股只数统计-新进": 5, "期末持股只数统计-增加": 15, "期末持股只数统计-不变": 40, "期末持股只数统计-减少": 20, "流通市值统计": 3000000000.0, "持有个股": "600036,601318"},
    ]


def test_shareholder_top10():
    uc = ShareholderChangeUseCase()
    mock_provider = MagicMock()
    mock_provider.get_shareholder_top10.return_value = _make_top10_rows()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = ShareholderChangeRequest(include=["top10"], symbol="600519.SH", quarter="20254")
        result = uc.execute(req)
    assert result["top10_count"] == 3
    item = result["top10"][0]
    assert item["shareholder_name"] == "中国贵州茅台酒厂(集团)有限责任公司"
    assert item["hold_ratio"] == 54.30


def test_shareholder_change():
    uc = ShareholderChangeUseCase()
    mock_provider = MagicMock()
    mock_provider.get_shareholder_change.return_value = _make_change_rows()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = ShareholderChangeRequest(include=["change"], quarter="20254", sort_by="total_hold", top_n=10)
        result = uc.execute(req)
    assert result["change_count"] == 2
    item = result["change"][0]
    assert item["shareholder_name"] == "华夏基金"
    assert item["shareholder_type"] == "基金"
    assert item["total_hold"] == 150


def test_shareholder_change_filter_type():
    uc = ShareholderChangeUseCase()
    mock_provider = MagicMock()
    mock_provider.get_shareholder_change.return_value = _make_change_rows()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = ShareholderChangeRequest(include=["change"], quarter="20254", shareholder_type="社保")
        result = uc.execute(req)
    assert result["change_count"] == 1
    assert result["change"][0]["shareholder_type"] == "社保"


def test_shareholder_top10_requires_symbol():
    from pydantic import ValidationError
    try:
        ShareholderChangeRequest(include=["top10"])
        assert False, "Should have raised ValidationError"
    except ValidationError as e:
        assert "symbol is required" in str(e)


def test_shareholder_auto_quarter():
    uc = ShareholderChangeUseCase()
    mock_provider = MagicMock()
    mock_provider.get_shareholder_top10.return_value = _make_top10_rows()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = ShareholderChangeRequest(include=["top10"], symbol="600519.SH", quarter="auto")
        result = uc.execute(req)
    assert result["quarter"] != "auto"
    assert len(result["quarter"]) == 8  # YYYYMMDD


def test_shareholder_change_uses_cache():
    uc = ShareholderChangeUseCase()
    raw = _make_change_rows()
    uc.change_cache.set("shareholder:change:20251231", raw)
    mock_provider = MagicMock()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = ShareholderChangeRequest(include=["change"], quarter="20254")
        result = uc.execute(req)
    mock_provider.get_shareholder_change.assert_not_called()
    assert result["change_count"] == 2


def test_shareholder_summary():
    uc = ShareholderChangeUseCase()
    mock_provider = MagicMock()
    mock_provider.get_shareholder_top10.return_value = _make_top10_rows()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = ShareholderChangeRequest(include=["top10"], symbol="600519.SH", quarter="20254")
        result = uc.execute(req)
    assert "十大股东" in result["summary"]


def test_shareholder_explicit_quarter_routes_both_sections_to_quarter_end(monkeypatch):
    monkeypatch.setattr(ShareholderChangeUseCase, "_shared_change_cache", None)
    uc = ShareholderChangeUseCase()
    provider = MagicMock()
    provider.get_shareholder_top10.return_value = _make_top10_rows()
    provider.get_shareholder_change.return_value = _make_change_rows()
    with patch.object(uc.router, "get_provider", return_value=provider):
        result = uc.execute(ShareholderChangeRequest(
            include=["top10","change"], symbol="600519.SH", quarter="20254",
        ))
    provider.get_shareholder_top10.assert_called_once_with(symbol="sh600519", date="20251231")
    provider.get_shareholder_change.assert_called_once_with(date="20251231")
    assert result["quarter"] == "20254" and result["report_date"] == "2025-12-31"


def test_top10_summary_uses_observed_share_change_and_separates_unknown(monkeypatch):
    from types import SimpleNamespace
    from cn_stock_mcp.app.usecases.shareholder_change import ShareholderChangeUseCase
    from cn_stock_mcp.server.schemas import ShareholderChangeRequest

    evidence = [
        ("100", None), (-100, None), ("新进", None), ("不变", None), (0, None),
        (None, None), ("20", -10), (None, -2.5), (None, 0),
    ]
    rows = [
        {"名次": i, "股东名称": f"样本{i}", "增减": change, "变动比率": ratio}
        for i, (change, ratio) in enumerate(evidence, 1)
    ]
    use_case = ShareholderChangeUseCase()
    resolver = SimpleNamespace(resolve=lambda *_args: SimpleNamespace(symbol="600519.SH"))
    monkeypatch.setattr(use_case, "resolver", resolver)
    monkeypatch.setattr(use_case.router, "get_provider",
                        lambda _name: SimpleNamespace(get_shareholder_top10=lambda **_kwargs: rows))
    result = use_case.execute(ShareholderChangeRequest(
        include=["top10"], symbol="600519.SH", quarter="20261",
    ))
    assert "增持 1 减持 2" in result["summary"]
    assert [row["change_status"] for row in result["top10"]] == [
        "increase", "decrease", "new", "unchanged", "unchanged",
        "unknown", "unknown", "decrease", "unknown",
    ]
    assert result["top10_change_evidence"] == {
        "increase": 1, "decrease": 2, "new": 1, "unchanged": 2, "unknown": 3,
    }
    assert result["top10"][0]["change_ratio"] is None
    assert result["top10"][4]["change"] == "0"
    assert result["top10"][7]["change_ratio"] == -2.5


@pytest.mark.parametrize(
    "observations, summary",
    [
        pytest.param(
            [None, float("nan")],
            "（20254）股东变动（返回样本 2 条）：数据源未提供可用的新进持股只数，无法判断是否有新进",
            id="all-unknown",
        ),
        pytest.param(
            [None, 0, 2],
            "（20254）股东变动（返回样本 3 条）：按数据源记录，1 条新进持股只数大于 0；1 条缺少这项数据",
            id="mixed-positive",
        ),
        pytest.param(
            [0, None],
            "（20254）股东变动（返回样本 2 条）：按数据源记录，0 条新进持股只数大于 0；1 条缺少这项数据",
            id="mixed-zero",
        ),
        pytest.param([0], "（20254）股东变动 1 家（新进 0 家）", id="complete-zero"),
        pytest.param([2, 0], "（20254）股东变动 2 家（新进 1 家）", id="complete-positive"),
        pytest.param([], "（20254）：无股东变动数据", id="empty"),
    ],
)
def test_market_change_summary_distinguishes_unknown_new_holdings(observations, summary):
    from cn_stock_mcp.providers.adapters.akshare_shareholder_change_adapters import (
        adapt_change_row,
        build_shareholder_summary,
    )

    rows = [adapt_change_row({"期末持股只数统计-新进": observation}) for observation in observations]
    assert build_shareholder_summary([], rows, "", "20254") == summary


@pytest.mark.parametrize("section", ["top10", "change"])
@pytest.mark.parametrize("has_rows", [False, True])
def test_shareholder_change_report_cutoff_is_not_source_freshness(monkeypatch, section, has_rows):
    from types import SimpleNamespace

    from pandas import DataFrame

    from cn_stock_mcp.app.services.provider_router import ProviderRouter
    from cn_stock_mcp.providers.akshare_provider import AKShareProvider
    from cn_stock_mcp.server.mcp_server import create_server

    provider = AKShareProvider()
    calls = []

    def top10(*, symbol, date):
        calls.append(("top10", symbol, date))
        rows = [{"名次": 1, "股东名称": "测试股东", "持股数": 5, "增减": 0}] if has_rows else []
        return DataFrame(rows)

    def change(*, date):
        calls.append(("change", date))
        rows = [
            {"股东名称": "未知户", "期末持股只数统计-新进": None},
            {"股东名称": "零值户", "期末持股只数统计-新进": 0},
        ] if has_rows else []
        return DataFrame(rows)

    monkeypatch.setattr(ProviderRouter, "get_provider", lambda _self, _name: provider)
    monkeypatch.setattr(provider, "_require_ak", lambda: SimpleNamespace(
        stock_gdfx_top_10_em=top10, stock_gdfx_free_holding_change_em=change,
    ))
    monkeypatch.setattr(ShareholderChangeUseCase, "_shared_change_cache", None)
    payload = create_server(profile_override="full").call_tool("shareholder_change", {
        "include": [section], "symbol": "600519.SH", "quarter": "20254",
        "sort_by": "new_hold", "descending": False,
    })
    assert payload["success"]
    data = payload["data"]
    assert data["quarter"] == "20254"
    assert data["report_date"] == "2025-12-31"
    assert payload["meta"]["freshness"]["as_of"] is None
    assert payload["meta"]["freshness"]["basis"] == "unknown"
    if section == "top10":
        assert calls == [("top10", "sh600519", "20251231")]
        assert data["top10_count"] == int(has_rows)
        if has_rows:
            assert data["top10"][0]["change_status"] == "unchanged"
    else:
        assert calls == [("change", "20251231")]
        assert data["change_count"] == (2 if has_rows else 0)
        if has_rows:
            assert [row["new_hold"] for row in data["change"]] == [0, None]


def test_shareholder_freshness_keeps_explicit_source_date_when_available(monkeypatch):
    from cn_stock_mcp.server.mcp_server import create_server

    monkeypatch.setattr(ShareholderChangeUseCase, "execute", lambda _self, _request: {
        "report_date": "2025-12-31",
        "meta": {"source_date": "2026-02-27"},
    })
    result = create_server(profile_override="full").call_tool("shareholder_change", {
        "include": ["change"], "quarter": "20254",
    })
    assert result["success"]
    assert result["meta"]["freshness"]["as_of"] == "2026-02-27"
