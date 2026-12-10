from importlib import import_module
import json
from types import SimpleNamespace

import pytest

from cn_stock_mcp.providers.akshare_provider import AKShareProvider
from cn_stock_mcp.providers.errors import ProviderError


def test_star_quote_requires_market_evidence_in_real_sina_parser(monkeypatch, akshare_fixture_http):
    import akshare

    endpoint = getattr(akshare, "stock_zh_a_spot_sina", None) or akshare.stock_zh_a_spot
    sdk = import_module(endpoint.__module__)
    rows = [
        # Field order follows the original Sina response and is significant
        # to the two supported SDK generations' positional column names.
        dict(symbol=f"sh{code}", code=code, name=f"示例{code}", trade=price, pricechange=None,
             changepercent=pct, buy=None, sell=None, settlement=None, open=None, high=None,
             low=None, volume=None, amount=None, ticktime="14:00:00", per=None, pb=None,
             mktcap=None, nmc=None, turnoverratio=None)
        for code, price, pct in (("688001", None, None), ("688005", None, 0), ("688006", 12.5, None))
    ]
    requested = []

    def get(url, *, params=None):
        requested.append(url)
        if url == sdk.zh_sina_a_stock_count_url:
            return SimpleNamespace(text='"3"')
        assert url == sdk.zh_sina_a_stock_url and int(params["page"]) == 1
        return SimpleNamespace(text=json.dumps(rows))

    akshare_fixture_http(sdk, get=get)
    monkeypatch.setattr(sdk, "get_tqdm", lambda: (lambda seq, **kwargs: seq))
    provider = AKShareProvider()
    with pytest.raises(ProviderError) as error:
        provider.get_quote("688001.SH", "stock")
    assert error.value.code == "PROVIDER_EMPTY" and error.value.retryable
    zero = provider.get_quote("688005.SH", "stock")
    assert (zero.symbol, zero.change_percent, zero.source) == ("688005.SH", 0, "akshare")
    valid = provider.get_quote("688006.SH", "stock")
    assert (valid.symbol, valid.price, valid.source) == ("688006.SH", 12.5, "akshare")
    assert requested == [sdk.zh_sina_a_stock_count_url, sdk.zh_sina_a_stock_url]
