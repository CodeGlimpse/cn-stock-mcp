import time
from unittest.mock import MagicMock

import pytest

from cn_stock_mcp.app.models.capital_flow import CapitalFlowRecord
from cn_stock_mcp.app.usecases.capital_flow import CapitalFlowUseCase
from cn_stock_mcp.providers.errors import ProviderError
from cn_stock_mcp.server.schemas import CapitalFlowRequest


def _payload(flow_type="market", limit=60, allow_stale=False):
    return CapitalFlowRequest(flow_type=flow_type, limit=limit, allow_stale=allow_stale)


def _cached_payload():
    return {
        "flow_type": "market",
        "source": "akshare",
        "summary": "cached",
        "records": [],
        "count": 0,
        "meta": {"provider_used": "akshare", "stale": False},
    }


def test_capital_flow_returns_explicitly_marked_stale_cache_on_retryable_failure():
    uc = CapitalFlowUseCase()
    req = _payload(limit=499, allow_stale=True)
    uc.cache.set(
        uc._cache_key(req),
        {"payload": _cached_payload(), "stored_at": time.time() - uc.cache_ttl_seconds - 30},
    )
    provider = MagicMock()
    provider.get_market_capital_flow.side_effect = ProviderError(
        "PROVIDER_UNAVAILABLE", "upstream down", retryable=True
    )
    uc.router.get_provider = MagicMock(return_value=provider)

    result = uc.execute(req)

    assert result["summary"] == "cached"
    assert result["meta"]["provider_used"] == "cache"
    assert result["meta"]["stale"] is True
    assert result["meta"]["stale_age_seconds"] >= uc.cache_ttl_seconds + 30


def test_capital_flow_does_not_return_stale_cache_by_default():
    uc = CapitalFlowUseCase()
    req = _payload(limit=498, allow_stale=False)
    uc.cache.set(
        uc._cache_key(req),
        {"payload": _cached_payload(), "stored_at": time.time() - uc.cache_ttl_seconds - 30},
    )
    provider = MagicMock()
    provider.get_market_capital_flow.side_effect = ProviderError(
        "PROVIDER_UNAVAILABLE", "upstream down", retryable=True
    )
    uc.router.get_provider = MagicMock(return_value=provider)

    with pytest.raises(ProviderError, match="upstream down"):
        uc.execute(req)


def test_capital_flow_success_records_endpoint_and_cache_metadata():
    uc = CapitalFlowUseCase()
    req = _payload(limit=497)
    provider = MagicMock()
    provider.name = "akshare"
    provider.last_capital_flow_meta = {
        "endpoint_used": "stock_market_fund_flow",
        "used_fallback_endpoint": False,
    }
    provider.get_market_capital_flow.return_value = (
        [CapitalFlowRecord(date="2026-08-15", main_net_inflow=1.0)],
        None,
    )
    uc.router.get_provider = MagicMock(return_value=provider)

    result = uc.execute(req)

    assert result["meta"]["endpoint_used"] == "stock_market_fund_flow"
    assert result["meta"]["cache_hit"] is False
    assert result["meta"]["stale"] is False
    assert uc.cache.get(uc._cache_key(req))["payload"]["flow_type"] == "market"


@pytest.mark.parametrize("flow_type", ["market", "individual"])
def test_capital_flow_filters_historical_window_before_limit(monkeypatch, flow_type):
    rows = [CapitalFlowRecord(date=f"2026-05-{day:02d}", main_net_inflow=float(day))
            for day in (6, 7, 8, 11)]
    provider = MagicMock()
    provider.get_market_capital_flow.side_effect = lambda limit: (rows[-limit:] if limit else rows, None)
    provider.get_individual_capital_flow.side_effect = lambda symbol, limit: rows[-limit:] if limit else rows
    monkeypatch.setattr(CapitalFlowUseCase, "_shared_cache", None)
    uc = CapitalFlowUseCase()
    monkeypatch.setattr(uc.router, "get_provider", lambda name: provider)

    result = uc.execute(CapitalFlowRequest(flow_type=flow_type,
        symbol="600000.SH" if flow_type == "individual" else None,
        start_date="2026-05-06", end_date="2026-05-07", limit=1))
    assert [row.date for row in result["records"]] == ["2026-05-07"]
    assert result["count"] == 1


@pytest.mark.parametrize("amount,expected,text", [
    (None, None, "方向未知"),
    (float("nan"), None, "方向未知"),
    (float("inf"), None, "方向未知"),
    (0.0, "neutral", "净额为零"),
    (100_000_000.0, "inflow", "净流入1.00亿"),
    (-100_000_000.0, "outflow", "净流出"),
])
@pytest.mark.parametrize("flow_type", ["market", "individual"])
def test_capital_flow_direction_uses_latest_observed_signed_amount(monkeypatch, amount, expected, text, flow_type):
    rows = [
        CapitalFlowRecord(date="2026-05-06", main_net_inflow=900_000_000.0),
        CapitalFlowRecord(date="2026-05-07", main_net_inflow=amount),
    ]
    provider = MagicMock()
    provider.get_market_capital_flow.return_value = rows, None
    provider.get_individual_capital_flow.return_value = rows
    monkeypatch.setattr(CapitalFlowUseCase, "_shared_cache", None)
    uc = CapitalFlowUseCase()
    monkeypatch.setattr(uc.router, "get_provider", lambda name: provider)
    result = uc.execute(CapitalFlowRequest(flow_type=flow_type,
        symbol="600000.SH" if flow_type == "individual" else None))
    actual = (result["market_summary"].main_inflow_direction if flow_type == "market"
              else result["main_inflow_direction"])
    assert actual == expected
    assert text in result["summary"]
    assert "9.00亿" not in result["summary"]
    assert "nan" not in result["summary"] and "inf" not in result["summary"]


@pytest.mark.parametrize("flow_type", ["concept", "industry"])
@pytest.mark.parametrize("fallback", [False, True])
def test_sector_summary_does_not_infer_money_units_for_rank_fallback(monkeypatch, flow_type, fallback):
    from cn_stock_mcp.app.models.capital_flow import SectorFundFlowItem

    net_amount = 235_000_000.0 if fallback else 2.35
    endpoint = "stock_fund_flow_sector_rank_em" if fallback else (
        f"stock_fund_flow_{flow_type}_ths"
    )
    provider = MagicMock()
    provider.name = "akshare"
    provider.last_capital_flow_meta = {
        "endpoint_used": endpoint,
        "used_fallback_endpoint": fallback,
    }
    provider.get_sector_capital_flow.return_value = [
        SectorFundFlowItem(sector_name="流入样本", net_amount=net_amount),
        SectorFundFlowItem(sector_name="零值样本", net_amount=0),
        SectorFundFlowItem(sector_name="流出样本", net_amount=-net_amount),
    ]
    monkeypatch.setattr(CapitalFlowUseCase, "_shared_cache", None)
    tool = CapitalFlowUseCase()
    monkeypatch.setattr(tool.router, "get_provider", lambda _: provider)
    data = tool.execute(CapitalFlowRequest(flow_type=flow_type))
    summary = data["summary"]
    assert data["meta"]["endpoint_used"] == endpoint
    assert data["meta"]["used_fallback_endpoint"] is fallback
    assert [item.net_amount for item in data["items"]] == [net_amount, 0, -net_amount]
    assert "主力净流入前三: 流入样本" in summary and "主力净流出前三: 流出样本" in summary
    assert "零值样本" not in summary
    if fallback:
        assert data["meta"]["sector_net_amount_unit"] == "unverified"
        assert "金额单位未核实" in summary
        assert "235000000" not in summary and "亿" not in summary
    else:
        assert "sector_net_amount_unit" not in data["meta"]
        assert "流入样本(2.4亿)" in summary and "流出样本(-2.4亿)" in summary


def test_concurrent_capital_flow_calls_and_cache_keep_their_own_source(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from types import SimpleNamespace

    from pandas import DataFrame

    from cn_stock_mcp.app.services.provider_router import ProviderRouter
    from cn_stock_mcp.providers.akshare_provider import AKShareProvider
    from cn_stock_mcp.server.mcp_server import create_server

    fallback_selected = Event()
    primary_finished = Event()
    calls = []

    class CoordinatedProvider(AKShareProvider):
        def _require_ak(self):
            return SimpleNamespace(
                stock_fund_flow_concept_ths=lambda: DataFrame([]),
                stock_fund_flow_industry_ths=lambda: DataFrame([{"行业": "THS fixture", "净额": 2.35}]),
                stock_fund_flow_sector_rank_em=lambda **_: DataFrame([
                    {"名称": "EastMoney fixture", "今日主力净流入-净额": 235_000_000.0}
                ]),
            )

        def get_sector_capital_flow(self, flow_type="industry"):
            if flow_type == "industry":
                assert fallback_selected.wait(5)
            calls.append(flow_type)
            rows = super().get_sector_capital_flow(flow_type)
            if flow_type == "concept":
                # The other worker switches to THS after this request has
                # selected its fallback but before its use case reads metadata.
                fallback_selected.set()
                assert primary_finished.wait(5)
            else:
                primary_finished.set()
            return rows

    provider = CoordinatedProvider()
    monkeypatch.setattr(ProviderRouter, "get_provider", lambda _self, _name: provider)
    monkeypatch.setattr(CapitalFlowUseCase, "_shared_cache", None)
    server = create_server(profile_override="full")

    def call(flow_type, top_n):
        payload = server.call_tool("capital_flow", {"flow_type": flow_type, "top_n": top_n})
        assert payload["success"], payload
        return payload["data"]

    def concept_worker():
        original = call("concept", 2)
        next_primary_on_same_worker = call("industry", 1)
        cached_original_after_primary = call("concept", 2)
        return original, next_primary_on_same_worker, cached_original_after_primary

    with ThreadPoolExecutor(max_workers=2) as workers:
        concept_future = workers.submit(concept_worker)
        industry_future = workers.submit(call, "industry", 2)
        concept, next_primary, cached = concept_future.result(timeout=10)
        other_primary = industry_future.result(timeout=10)

    assert calls == ["concept", "industry", "industry"]
    for result in (concept, cached):
        assert result["items"][0].sector_name == "EastMoney fixture"
        assert result["items"][0].net_amount == 235_000_000
        assert result["meta"]["endpoint_used"] == "stock_fund_flow_sector_rank_em"
        assert result["meta"]["used_fallback_endpoint"] is True
        assert result["meta"]["sector_net_amount_unit"] == "unverified"
        assert "金额单位未核实" in result["summary"] and "亿" not in result["summary"]
    assert concept["meta"]["cache_hit"] is False
    assert cached["meta"]["cache_hit"] is True and cached["meta"]["provider_used"] == "cache"

    for result in (next_primary, other_primary):
        assert result["items"][0].sector_name == "THS fixture"
        assert result["meta"]["endpoint_used"] == "stock_fund_flow_industry_ths"
        assert result["meta"]["used_fallback_endpoint"] is False
        assert "sector_net_amount_unit" not in result["meta"]
        assert "2.4亿" in result["summary"]


@pytest.mark.parametrize("reverse", [False, True])
def test_capital_flow_market_reconciles_each_field_before_limit(monkeypatch, reverse):
    from cn_stock_mcp.app.services.cache_service import CacheService
    from cn_stock_mcp.app.models.capital_flow import MarketFundFlowSummary

    day = "2026-05-07"
    older = CapitalFlowRecord(date="2026-05-06", main_net_inflow=7e8, super_large_net_inflow=9e8)
    peers = [
        CapitalFlowRecord(date=day, main_net_inflow=-3e8, main_net_inflow_pct=-3,
                          super_large_net_inflow=0, large_net_inflow=5e8, medium_net_inflow=8e7, small_net_inflow=0),
        CapitalFlowRecord(date=day, main_net_inflow=2e8, main_net_inflow_pct=2,
                          large_net_inflow=5e8, medium_net_inflow=-1e8, small_net_inflow=0),
    ]
    if reverse:
        peers.reverse()
    undated = CapitalFlowRecord(date="NaT", main_net_inflow=99e8)
    provider = MagicMock()
    provider.get_market_capital_flow.return_value = ([older, *peers, undated], MarketFundFlowSummary())
    use_case = CapitalFlowUseCase()
    use_case.cache = CacheService()
    monkeypatch.setattr(use_case.router, "get_provider", lambda _: provider)
    full = use_case.execute(CapitalFlowRequest(start_date="20260507", end_date=day))
    capped = use_case.execute(CapitalFlowRequest(start_date="20260507", end_date=day, limit=1))

    assert full["records"] == peers and capped["records"] == peers[-1:]
    assert full["market_summary"] == capped["market_summary"] == MarketFundFlowSummary(
        total_super_large_net_inflow=0, total_large_net_inflow=5e8, total_small_net_inflow=0,
    )
    assert full["summary"] == capped["summary"]
    assert "方向未知" in capped["summary"] and "超大单0.00亿" in capped["summary"]
    assert "同日记录冲突，未采用：主力净额、主力净额占比、中单净额" in capped["summary"]
    assert "1 条日期不可用记录未纳入判断" in capped["summary"]
    assert capped["meta"]["history_date_evidence"] == {"latest_date": day, "undated_rows_excluded": 1}
