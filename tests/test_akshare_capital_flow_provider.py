from types import SimpleNamespace

import pytest

from cn_stock_mcp.infra.config import Settings
from cn_stock_mcp.providers import akshare_provider as module
from cn_stock_mcp.providers.akshare_provider import AKShareProvider


class _Frame:
    empty = False

    def __init__(self, rows):
        self.rows = rows

    def to_dict(self, orient="records"):
        assert orient == "records"
        return list(self.rows)


def test_sector_capital_flow_uses_compatible_endpoint_fallback(monkeypatch):
    lib = SimpleNamespace(
        stock_fund_flow_industry=object(),
        stock_sector_fund_flow_rank=object(),
    )
    provider = AKShareProvider(Settings(capital_flow_circuit_failure_threshold=3))
    calls = []

    def fake_call(endpoint, fn, **kwargs):
        calls.append((endpoint, kwargs))
        if endpoint == "stock_fund_flow_industry":
            from cn_stock_mcp.providers.errors import ProviderError

            raise ProviderError("PROVIDER_UNAVAILABLE", "legacy endpoint down", retryable=True)
        return _Frame(
            [
                {
                    "序号": 1,
                    "名称": "人工智能",
                    "今日涨跌幅": 2.1,
                    "今日主力净流入-净额": 88.0,
                    "今日主力净流入最大股": "示例股份",
                }
            ]
        )

    monkeypatch.setattr(module, "ak", lib)
    monkeypatch.setattr(provider, "_call_capital_flow_endpoint", fake_call)

    items = provider.get_sector_capital_flow("industry")

    assert [call[0] for call in calls] == [
        "stock_fund_flow_industry",
        "stock_sector_fund_flow_rank",
    ]
    assert items[0].sector_name == "人工智能"
    assert provider.last_capital_flow_meta["used_fallback_endpoint"] is True


@pytest.mark.parametrize(("market_api", "stock_api", "industry_api", "stock_arg"), [
    ("stock_fund_flow_market_em", "stock_fund_flow_individual_hist_em", "stock_fund_flow_industry_ths", "symbol"),
    ("stock_market_fund_flow", "stock_individual_fund_flow", "stock_fund_flow_industry", "stock"),
])
def test_fund_flow_workflows_use_the_available_akshare_api(monkeypatch, market_api, stock_api, industry_api, stock_arg):
    from pandas import DataFrame

    def market():
        return DataFrame([{"日期": "2026-05-08", "主力净流入-净额": 123.0}])

    def individual(**kwargs):
        assert kwargs == {stock_arg: "600000", "market": "sh"}
        return DataFrame([{"日期": "2026-05-08", "主力净流入-净额": 456.0}])

    def industry(*, symbol="即时"):
        assert symbol in {"即时", "5日排行"}
        return DataFrame([{"行业": "fixture", "净额": 3.0}])

    provider = AKShareProvider()
    lib = SimpleNamespace(**{market_api: market, stock_api: individual, industry_api: industry})
    monkeypatch.setattr(provider, "_require_ak", lambda: lib)
    assert provider.get_market_fund_flow()[0]["主力净流入-净额"] == 123.0
    assert provider.get_stock_fund_flow("600000")[0]["主力净流入-净额"] == 456.0
    assert provider.get_industry_fund_flow("5日")[0]["净额"] == 3.0
    assert provider.get_market_capital_flow()[0]
    assert provider.last_capital_flow_meta["endpoint_used"] == market_api
    assert provider.get_individual_capital_flow("600000.SH")
    assert provider.last_capital_flow_meta["endpoint_used"] == stock_api
    assert provider.get_sector_capital_flow("industry")
    assert provider.last_capital_flow_meta["endpoint_used"] == industry_api


@pytest.mark.parametrize(("primary", "fallback"), [
    ("stock_fund_flow_concept_ths", "stock_fund_flow_sector_rank_em"),
    ("stock_fund_flow_concept", "stock_sector_fund_flow_rank"),
])
@pytest.mark.parametrize("primary_ok", [True, False])
def test_concept_capital_flow_uses_installed_endpoint_and_preserves_provenance(
    monkeypatch, primary, fallback, primary_ok,
):
    from pandas import DataFrame

    calls = []

    def concept(*, symbol="即时"):
        calls.append((primary, symbol))
        rows = [{"行业": "同花顺样本", "净额": 0.0}] if primary_ok else []
        return DataFrame(rows)

    def sector_rank(*, indicator, sector_type):
        calls.append((fallback, indicator, sector_type))
        return DataFrame([{"名称": "东财样本", "今日主力净流入-净额": 235_000_000.0}])

    provider = AKShareProvider()
    monkeypatch.setattr(provider, "_require_ak", lambda: SimpleNamespace(**{
        primary: concept, fallback: sector_rank,
    }))
    items = provider.get_sector_capital_flow("concept")

    assert calls == [(primary, "即时")] + ([] if primary_ok else [(fallback, "今日", "概念资金流")])
    assert [(item.sector_name, item.net_amount) for item in items] == (
        [("同花顺样本", 0.0)] if primary_ok else [("东财样本", 235_000_000.0)]
    )
    assert provider.last_capital_flow_meta == {
        "endpoint_used": primary if primary_ok else fallback,
        "used_fallback_endpoint": not primary_ok,
        "primary_endpoint": primary,
        "fallback_endpoint": fallback,
    }


def test_industry_capital_flow_keeps_industry_type_for_installed_rank_fallback(monkeypatch):
    from pandas import DataFrame

    calls = []

    def industry():
        calls.append("industry")
        return DataFrame([])

    def ranking(*, indicator, sector_type):
        calls.append((indicator, sector_type))
        return DataFrame([{"名称": "东财行业样本", "今日主力净流入-净额": 0.0}])

    provider = AKShareProvider()
    monkeypatch.setattr(provider, "_require_ak", lambda: SimpleNamespace(
        stock_fund_flow_industry_ths=industry, stock_fund_flow_sector_rank_em=ranking,
    ))
    assert provider.get_sector_capital_flow("industry")[0].net_amount == 0
    assert calls == ["industry", ("今日", "行业资金流")]
    assert provider.last_capital_flow_meta["endpoint_used"] == "stock_fund_flow_sector_rank_em"


@pytest.mark.parametrize(("method", "kwargs"), [
    ("get_market_capital_flow", {}),
    ("get_individual_capital_flow", {"symbol": "600000.SH"}),
    ("get_sector_capital_flow", {"flow_type": "concept"}),
])
def test_new_capital_flow_attempt_clears_previous_worker_provenance(monkeypatch, method, kwargs):
    from cn_stock_mcp.providers.errors import ProviderError

    provider = AKShareProvider()
    provider.last_capital_flow_meta = {"endpoint_used": "previous request", "used_fallback_endpoint": True}

    def unavailable():
        raise ProviderError("PROVIDER_UNAVAILABLE", "synthetic SDK absence")

    monkeypatch.setattr(provider, "_require_ak", unavailable)
    with pytest.raises(ProviderError):
        getattr(provider, method)(**kwargs)
    assert provider.last_capital_flow_meta == {}
