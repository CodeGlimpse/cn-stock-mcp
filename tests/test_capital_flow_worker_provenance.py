"""Synthetic checks for response and cache provenance on shared MCP workers."""
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from types import SimpleNamespace

import pytest
from pandas import DataFrame

from cn_stock_mcp.app.services.provider_router import ProviderRouter
from cn_stock_mcp.app.usecases.capital_flow import CapitalFlowUseCase
from cn_stock_mcp.providers.akshare_provider import AKShareProvider
from cn_stock_mcp.providers.errors import ProviderError
from cn_stock_mcp.server.mcp_server import create_server


def test_concurrent_capital_flow_calls_and_cache_keep_their_own_source(monkeypatch):
    fallback_selected, primary_finished = Event(), Event()
    calls = []

    class CoordinatedProvider(AKShareProvider):
        def _require_ak(self):
            return SimpleNamespace(
                stock_fund_flow_concept=lambda: DataFrame([]),
                stock_fund_flow_industry=lambda: DataFrame([{"行业": "合成行业", "净额": 2.35}]),
                stock_sector_fund_flow_rank=lambda **_: DataFrame([
                    {"名称": "合成概念", "今日主力净流入-净额": 235_000_000.0}
                ]),
            )

        def get_sector_capital_flow(self, flow_type="industry"):
            if flow_type == "industry":
                assert fallback_selected.wait(5)
            calls.append(flow_type)
            rows = super().get_sector_capital_flow(flow_type)
            if flow_type == "concept":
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
        next_primary = call("industry", 1)
        cached_original = call("concept", 2)
        return original, next_primary, cached_original

    with ThreadPoolExecutor(max_workers=2) as workers:
        concept_future = workers.submit(concept_worker)
        industry_future = workers.submit(call, "industry", 2)
        concept, next_primary, cached = concept_future.result(timeout=10)
        other_primary = industry_future.result(timeout=10)

    assert calls == ["concept", "industry", "industry"]
    for result in (concept, cached):
        assert result["items"][0].sector_name == "合成概念"
        assert result["items"][0].net_amount == 235_000_000
        assert result["meta"]["endpoint_used"] == "stock_sector_fund_flow_rank"
        assert result["meta"]["used_fallback_endpoint"] is True
        assert result["meta"]["primary_endpoint"] == "stock_fund_flow_concept"
    assert concept["meta"]["cache_hit"] is False
    assert cached["meta"]["cache_hit"] is True and cached["meta"]["provider_used"] == "cache"
    for result in (next_primary, other_primary):
        assert result["items"][0].sector_name == "合成行业"
        assert result["meta"]["endpoint_used"] == "stock_fund_flow_industry"
        assert result["meta"]["used_fallback_endpoint"] is False


@pytest.mark.parametrize(("method", "kwargs"), [
    ("get_market_capital_flow", {}),
    ("get_individual_capital_flow", {"symbol": "600000.SH"}),
    ("get_sector_capital_flow", {"flow_type": "concept"}),
])
def test_new_capital_flow_attempt_clears_previous_worker_provenance(monkeypatch, method, kwargs):
    provider = AKShareProvider()
    provider.last_capital_flow_meta = {"endpoint_used": "previous request", "used_fallback_endpoint": True}

    def unavailable():
        raise ProviderError("PROVIDER_UNAVAILABLE", "synthetic SDK absence")

    monkeypatch.setattr(provider, "_require_ak", unavailable)
    with pytest.raises(ProviderError):
        getattr(provider, method)(**kwargs)
    assert provider.last_capital_flow_meta == {}


def test_provenance_is_a_snapshot_not_shared_mutable_state():
    provider = AKShareProvider()
    supplied = {"endpoint_used": "fixture", "used_fallback_endpoint": False}
    provider.last_capital_flow_meta = supplied
    supplied["endpoint_used"] = "changed"
    read = provider.last_capital_flow_meta
    read["endpoint_used"] = "changed again"
    assert provider.last_capital_flow_meta["endpoint_used"] == "fixture"
    with ThreadPoolExecutor(max_workers=1) as workers:
        assert workers.submit(lambda: provider.last_capital_flow_meta).result(timeout=5) == {}
