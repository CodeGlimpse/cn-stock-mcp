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
