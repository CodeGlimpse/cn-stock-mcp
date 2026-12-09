import json
from types import SimpleNamespace

import pandas as pd
import pytest
import requests

from cn_stock_mcp.providers import akshare_provider
from cn_stock_mcp.providers.akshare_provider import AKShareProvider
from cn_stock_mcp.providers.errors import ProviderError


_TX_PATH = "https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get"
_OTHER_PATH = "https://sina-fixture.invalid/amount"
_SYMBOL = "sh600001"


@pytest.fixture
def inert_tencent(monkeypatch):
    responses = []
    calls = []

    def fake_request(session, method, url, *args, **kwargs):
        calls.append((url, kwargs.get("timeout"), kwargs.get("params")))
        if url == _TX_PATH:
            response = requests.Response()
            response.status_code = 200
            response.encoding = "utf-8"
            response._content = ("fixture=" + json.dumps({
                "data": {_SYMBOL: responses.pop(0)},
            })).encode()
            return response
        assert url == _OTHER_PATH
        return SimpleNamespace(status_code=200)

    def tx(symbol, start_date, end_date, adjust):
        # Model the supported SDK's selection from the raw Tencent response,
        # without making providers available to these unit tests.
        rows = []
        for year in range(int(start_date[:4]), int(end_date[:4]) + 1):
            response = requests.get(_TX_PATH, params={
                "param": f"{symbol},day,{year}-01-01,{year + 1}-12-31,640,{adjust}",
            })
            found = json.loads(response.text.split("=", 1)[1])["data"][symbol]
            key = next(k for k in ("day", "hfqday", "qfqday") if k in found)
            rows.extend({"date": day, "close": close} for day, close in found[key])
        return pd.DataFrame(rows)

    def sina(**kwargs):
        requests.get(_OTHER_PATH)
        return pd.DataFrame()

    monkeypatch.setattr(akshare_provider, "_original_session_request", fake_request)
    monkeypatch.setattr(requests.sessions.Session, "request", fake_request)
    p = AKShareProvider()
    mock_sdk = SimpleNamespace(stock_zh_a_hist_tx=tx, stock_zh_a_daily=sina)
    monkeypatch.setattr(p, "_require_ak", lambda: mock_sdk)
    return p, mock_sdk, responses, calls


def _fetch(p, adjustment, start="2026-05-12", end="2026-05-13"):
    return p.get_history("600001.SH", "stock", "1d", start, end, adjust=adjustment)


@pytest.mark.parametrize(("adjust", "series"), [
    ("qfq", {"day": 11}),
    ("hfq", {"day": 11}),
    ("qfq", {"hfqday": 60}),
    ("hfq", {"qfqday": 40}),
    ("qfq", {"day": 11, "qfqday": 40}),
    ("qfq", {"hfqday": 60, "qfqday": 40}),
    ("none", {"hfqday": 60}),
])
def test_tencent_ambiguous_or_wrong_series_is_not_reported_as_requested(inert_tencent, adjust, series):
    provider, _, responses, calls = inert_tencent
    responses.append({k: [("2026-05-12", v)] for k, v in series.items()})
    with pytest.raises(ProviderError) as error:
        _fetch(provider, adjust)
    assert error.value.code == "PROVIDER_BAD_RESPONSE"
    assert error.value.retryable
    assert "requested price adjustment" in error.value.message
    assert _TX_PATH not in error.value.message
    assert len(calls) == 1 and calls[0][:2] == (_TX_PATH, provider.akshare_timeout_seconds)


@pytest.mark.parametrize(("adjust", "series", "close"), [
    ("qfq", {"qfqday": 40}, 40),
    ("hfq", {"hfqday": 60}, 60),
    ("hfq", {"hfqday": 60, "qfqday": 40}, 60),
    ("none", {"day": 11}, 11),
    ("none", {"day": 11, "qfqday": 40}, 11),
])
def test_tencent_verified_prices_and_separate_sina_call_are_unchanged(inert_tencent, adjust, series, close):
    provider, _, responses, calls = inert_tencent
    responses.append({k: [("2026-05-12", v)] for k, v in series.items()})
    assert [x.close for x in _fetch(provider, adjust)] == [close]
    assert [(url, timeout) for url, timeout, _ in calls] == [
        (_TX_PATH, provider.akshare_timeout_seconds), (_OTHER_PATH, provider.akshare_timeout_seconds),
    ]


def test_tencent_each_fetched_chunk_needs_requested_adjustment(inert_tencent):
    provider, _, responses, calls = inert_tencent
    responses.extend([
        {"qfqday": [("2025-05-12", 40)]},
        {"day": [("2026-05-12", 11)]},
    ])
    with pytest.raises(ProviderError) as error:
        _fetch(provider, "qfq", start="2025-05-12")
    assert error.value.code == "PROVIDER_BAD_RESPONSE"
    assert [url for url, _, _ in calls] == [_TX_PATH, _TX_PATH]


def test_guard_is_restored_after_failure_and_requires_evidence_for_adjusted_frame(inert_tencent):
    provider, sdk, responses, calls = inert_tencent
    responses.append({"day": [("2026-05-12", 11)]})
    with pytest.raises(ProviderError):
        _fetch(provider, "qfq")

    # The already-installed Requests timeout wrapper must not validate an
    # unrelated call after the failed Tencent scope, even on the same path.
    responses.append({"day": [("2026-05-12", 12)]})
    assert requests.get(_TX_PATH).status_code == 200
    assert calls[-1] == (_TX_PATH, None, None)

    # Absence of the expected raw evidence is not proof of adjusted prices.
    original_tx = sdk.stock_zh_a_hist_tx
    sdk.stock_zh_a_hist_tx = lambda **_: pd.DataFrame([{"date": "2026-05-12", "close": 14}])
    with pytest.raises(ProviderError) as error:
        _fetch(provider, "hfq")
    assert error.value.code == "PROVIDER_BAD_RESPONSE"

    sdk.stock_zh_a_hist_tx = original_tx
    responses.append({"day": [("2026-05-12", 15)]})
    assert [x.close for x in _fetch(provider, "none")] == [15]
    assert calls[-1][0] == _OTHER_PATH
