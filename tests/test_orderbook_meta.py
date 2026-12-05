from cn_stock_mcp.app.usecases.stock_orderbook import OrderbookUseCase


class _Orderbook:
    def model_dump(self):
        return {"bids": [], "asks": []}


class _Provider:
    def __init__(self, should_fail: bool):
        self.should_fail = should_fail

    def get_orderbook(self, **kwargs):
        if self.should_fail:
            from cn_stock_mcp.providers.errors import ProviderError

            raise ProviderError("PROVIDER_UNAVAILABLE", "orderbook failed", retryable=True)
        return _Orderbook()


class _Router:
    def __init__(self):
        self.providers = {
            "zhitu": _Provider(should_fail=True),
            "akshare": _Provider(should_fail=False),
        }

    def choose_provider(self, **kwargs):
        from cn_stock_mcp.app.services.provider_types import ProviderSelection

        return ProviderSelection(primary="zhitu", fallback=["akshare"])

    def get_provider(self, name: str):
        return self.providers[name]


class _Resolver:
    class _Resolved:
        symbol = "688001.SH"
        sec_type = "stock"

    def resolve(self, symbol, sec_type):
        return self._Resolved()


def test_orderbook_response_contains_meta():
    uc = OrderbookUseCase()
    uc.router = _Router()
    uc.resolver = _Resolver()

    req = type("Req", (), {"symbol": "688001.SH", "sec_type": "stock", "provider": "zhitu"})()
    result = uc.execute(req)

    assert result["source"] == "akshare"
    assert result["meta"]["used_fallback"] is True


def test_zhitu_orderbook_empty_list_is_retryable_provider_empty(monkeypatch):
    import pytest
    from cn_stock_mcp.providers.errors import ProviderError
    from cn_stock_mcp.providers.zhitu_provider import ZhituProvider

    provider = ZhituProvider()
    monkeypatch.setattr(provider, "_get_json", lambda _: [])
    with pytest.raises(ProviderError) as exc:
        provider.get_orderbook("000001.SZ", "stock")
    assert exc.value.code == "PROVIDER_EMPTY"
    assert exc.value.retryable is True


def test_zhitu_orderbook_retains_single_sided_quote(monkeypatch):
    from cn_stock_mcp.providers.zhitu_provider import ZhituProvider

    provider = ZhituProvider()
    monkeypatch.setattr(provider, "_get_json", lambda _: [{"pb": [10], "vb": [100]}])
    book = provider.get_orderbook("000001.SZ", "stock")
    assert book.bids[0].price == 10
    assert book.asks == []


def test_zhitu_orderbook_does_not_return_placeholder_levels(monkeypatch):
    import pytest
    from cn_stock_mcp.providers.errors import ProviderError
    from cn_stock_mcp.providers.zhitu_provider import ZhituProvider

    provider = ZhituProvider()
    monkeypatch.setattr(provider, "_get_json", lambda _: {
        "t": "2026-05-13 15:00:00", "pb": [0, None, "NaN"], "vb": [0, 20, 30],
        "ps": [11, 12, 13], "vs": [0, -1, "inf"],
    })
    with pytest.raises(ProviderError) as exc:
        provider.get_orderbook("000001.SZ", "stock")
    assert exc.value.code == "PROVIDER_EMPTY"
    assert exc.value.retryable


def test_zhitu_orderbook_preserves_valid_one_sided_level_after_placeholders(monkeypatch):
    from cn_stock_mcp.providers.zhitu_provider import ZhituProvider

    provider = ZhituProvider()
    monkeypatch.setattr(provider, "_get_json", lambda _: {
        "pb": [0, 9.8], "vb": [0, 100],
        "ps": [10], "vs": [0],
    })
    result = provider.get_orderbook("000001.SZ", "stock")
    assert [(level.price, level.volume) for level in result.bids] == [(9.8, 100)]
    assert result.asks == []
    assert result.timestamp is None



def test_zhitu_orderbook_decodes_independent_formats_per_side(monkeypatch):
    from cn_stock_mcp.providers.zhitu_provider import ZhituProvider

    provider = ZhituProvider()
    monkeypatch.setattr(provider, "_get_json", lambda _: {
        "pb": ["9.8"], "vb": [100], "ps": [0], "vs": [0], "ps_1": 10, "vs_1": 120,
    })
    book = provider.get_orderbook("000001.SZ", "stock")
    assert [(level.price, level.volume) for level in book.bids] == [(9.8, 100)]
    assert [(level.price, level.volume) for level in book.asks] == [(10, 120)]
