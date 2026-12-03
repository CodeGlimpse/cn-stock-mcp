from cn_stock_mcp.app.usecases.stock_history import StockHistoryUseCase


class _Bar:
    def __init__(self, t: str):
        self.time = t


class _Provider:
    def __init__(self, name: str, should_fail: bool):
        self.name = name
        self.should_fail = should_fail

    def get_history(self, **kwargs):
        if self.should_fail:
            from cn_stock_mcp.providers.errors import ProviderError

            raise ProviderError("PROVIDER_UNAVAILABLE", "history failed", retryable=True)
        return [_Bar("2026-05-01"), _Bar("2026-05-02")]


class _Router:
    def __init__(self):
        self.providers = {
            "zhitu": _Provider("zhitu", should_fail=True),
            "akshare": _Provider("akshare", should_fail=False),
        }

    def choose_provider(self, **kwargs):
        from cn_stock_mcp.app.services.provider_types import ProviderSelection

        return ProviderSelection(primary="zhitu", fallback=["akshare"])

    def get_provider(self, name: str):
        return self.providers[name]


class _Resolver:
    class _Resolved:
        symbol = "000001.SH"
        sec_type = "index"

    def resolve(self, symbol, sec_type):
        return self._Resolved()


def test_stock_history_response_contains_meta_and_source_from_fallback():
    uc = StockHistoryUseCase()
    uc.router = _Router()
    uc.resolver = _Resolver()

    req = type(
        "Req",
        (),
        {
            "symbol": "000001.SH",
            "sec_type": "index",
            "interval": "1d",
            "start_date": None,
            "end_date": None,
            "limit": 20,
            "adjust": "none",
            "provider": None,
        },
    )()

    result = uc.execute(req)

    assert result["count"] == 2
    assert result["source"] == "akshare"
    assert result["meta"]["used_fallback"] is True
    assert result["meta"]["final_provider"] == "akshare"


def test_stock_history_honors_explicit_provider_preference_order():
    uc = StockHistoryUseCase()
    uc.router = _Router()
    uc.resolver = _Resolver()
    req = type(
        "Req",
        (),
        {
            "symbol": "000001.SH", "sec_type": "index", "interval": "1d",
            "start_date": None, "end_date": None, "limit": 20, "adjust": "none",
            "provider": None, "provider_preference": ["akshare", "zhitu"],
        },
    )()
    uc.router.filter_selection = lambda selection: selection

    result = uc.execute(req)

    assert result["source"] == "akshare"
    assert result["meta"]["selected_primary"] == "akshare"


def test_public_history_distinguishes_empty_bars_from_unavailable_fallback(monkeypatch):
    from cn_stock_mcp.providers.akshare_provider import AKShareProvider
    from cn_stock_mcp.providers.errors import ProviderError
    from cn_stock_mcp.providers.zhitu_provider import ZhituProvider
    from cn_stock_mcp.server.mcp_server import create_server
    from scripts.verify_retail_acceptance import assess

    monkeypatch.setenv("ENABLE_PROVIDER_FALLBACK", "true")
    monkeypatch.setenv("AKSHARE_ENABLED", "true")
    monkeypatch.setenv("ZHITU_ENABLED", "true")
    calls = []
    fallback = {"result": "empty"}

    def synthetic_fetch(self, **_request):
        calls.append(self.name)
        if self.name == "akshare" and fallback["result"] == "timeout":
            raise ProviderError("PROVIDER_TIMEOUT", "synthetic timeout", retryable=True)
        if self.name == "akshare" and fallback["result"] == "bars":
            return [{"time": "2026-05-05", "close": 10.5}]
        return []

    monkeypatch.setattr(AKShareProvider, "get_history", synthetic_fetch)
    monkeypatch.setattr(ZhituProvider, "get_history", synthetic_fetch)
    server = create_server(profile_override="retail_v1_preview")
    args = {"symbol": "600519.SH", "interval": "1d", "provider_preference": ["zhitu", "akshare"]}
    empty = server.call_tool("stock_history", args)
    assert calls == ["zhitu", "akshare"]
    assert empty["success"] is False and empty["error"]["error_code"] == "PROVIDER_EMPTY"
    assert assess("stock_history", empty, elapsed_ms=1)["status"] == "PARTIAL"

    fallback["result"] = "timeout"
    outage = server.call_tool("stock_history", args)
    assert outage["success"] is False and outage["error"]["error_code"] == "PROVIDER_TIMEOUT"
    assert assess("stock_history", outage, elapsed_ms=1)["status"] == "BLOCKED"

    fallback["result"] = "bars"
    recovered = server.call_tool("stock_history", args)
    assert recovered["success"] is True and recovered["data"]["items"][0]["close"] == 10.5
    assert recovered["meta"]["provider_used"] == "akshare"
    assert recovered["data"]["meta"]["used_fallback"] is True
