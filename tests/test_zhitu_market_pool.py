from __future__ import annotations

import pytest

from cn_stock_mcp.providers.errors import ProviderError
from cn_stock_mcp.providers.zhitu_provider import ZhituProvider


class _Zhitu(ZhituProvider):
    def __init__(self):
        self._instrument_name_cache = {}
        self.calls = []

    def _get_json(self, path: str, params=None):
        self.calls.append((path, params or {}))
        return [
            {
                "dm": "sh600519",
                "mc": "贵州茅台",
                "p": 1357.07,
                "zf": 1.05,
                "cje": 1984899011.0,
                "lt": 1734131271030.0,
                "zsz": 1734131271030.0,
                "hs": 0.12,
                "lbc": 1,
                "fbt": "09:25:00",
                "lbt": "09:25:00",
                "zj": 1000000,
                "zbc": 0,
                "tj": "1/1",
            }
        ]


@pytest.mark.parametrize("trade_date", ["2026-08-13", "20260813"])
def test_zhitu_market_pool_normalizes_date_for_api(trade_date):
    provider = _Zhitu()

    items = provider.get_market_pool("limit_up", trade_date)

    assert len(items) == 1
    assert provider.calls == [("/hs/pool/ztgc/2026-08-13", {})]
    assert items[0].symbol == "600519.SH"


def test_zhitu_market_pool_rejects_invalid_date_without_upstream_call():
    provider = _Zhitu()

    with pytest.raises(ProviderError) as exc:
        provider.get_market_pool("limit_up", "2026/08/13")

    assert exc.value.code == "INVALID_ARGUMENT"
    assert exc.value.retryable is False
    assert provider.calls == []


@pytest.mark.parametrize(
    ("pool_type", "path"),
    [
        ("sub_new", "/hs/pool/cxgc/2026-08-13"),
        ("broken_limit", "/hs/pool/zbgc/2026-08-13"),
    ],
)
def test_zhitu_market_pool_supports_all_documented_pool_types(pool_type, path):
    provider = _Zhitu()

    items = provider.get_market_pool(pool_type, "20260813")

    assert len(items) == 1
    assert provider.calls[-1][0] == path
    assert items[0].extra["pool_type"] == pool_type


@pytest.mark.parametrize("payload", [{"data": None}, {}, {"items": {}}, {"list": 0}, {"status": "unknown"}])
def test_zhitu_market_pool_does_not_treat_missing_list_as_observed_empty(monkeypatch, payload):
    provider = _Zhitu()
    monkeypatch.setattr(provider, "_get_json", lambda path: payload)
    with pytest.raises(ProviderError) as caught:
        provider.get_market_pool("limit_down", "20260813")
    assert caught.value.code == "PROVIDER_UNAVAILABLE" and caught.value.retryable


@pytest.mark.parametrize("payload", [[], {"data": []}, {"items": []}, {"list": []}])
def test_zhitu_market_pool_preserves_explicit_empty_listing(monkeypatch, payload):
    provider = _Zhitu()
    monkeypatch.setattr(provider, "_get_json", lambda path: payload)
    assert provider.get_market_pool("limit_down", "20260813") == []


def test_zhitu_market_pool_does_not_echo_raw_application_error(monkeypatch):
    provider = _Zhitu()
    monkeypatch.setattr(provider, "_get_json", lambda path: {"error": "private fixture canary", "data": []})
    with pytest.raises(ProviderError) as caught:
        provider.get_market_pool("limit_down", "20260813")
    assert caught.value.code == "PROVIDER_UNAVAILABLE" and caught.value.retryable
    assert "fixture canary" not in str(caught.value)
