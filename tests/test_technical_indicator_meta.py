from cn_stock_mcp.app.usecases.technical_indicator import TechnicalIndicatorUseCase


class _Series:
    def model_dump(self):
        return {"symbol": "000001.SH", "indicator": "macd", "items": []}


class _Provider:
    def __init__(self, name: str, should_fail: bool):
        self.name = name
        self.should_fail = should_fail

    def get_indicator(self, **kwargs):
        if self.should_fail:
            from cn_stock_mcp.providers.errors import ProviderError

            raise ProviderError("PROVIDER_UNAVAILABLE", "indicator failed", retryable=True)
        return _Series()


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


def test_technical_indicator_response_contains_meta():
    uc = TechnicalIndicatorUseCase()
    uc.router = _Router()
    uc.resolver = _Resolver()

    req = type(
        "Req",
        (),
        {
            "symbol": "000001.SH",
            "sec_type": "index",
            "interval": "1d",
            "indicator": "macd",
            "start_date": None,
            "end_date": None,
            "limit": 30,
            "provider": None,
        },
    )()

    result = uc.execute(req)

    assert "meta" in result
    assert result["meta"]["used_fallback"] is True
    assert result["meta"]["final_provider"] == "akshare"


def test_technical_indicator_falls_back_when_primary_returns_empty():
    class _Empty:
        def get_indicator(self, **kwargs):
            return _Series()

    class _FilledSeries:
        def model_dump(self):
            return {"symbol": "000001.SH", "indicator": "macd", "items": [{"time": "2026-05-01", "values": {"macd": 1.0}}]}

    class _Filled:
        def get_indicator(self, **kwargs):
            return _FilledSeries()

    router = _Router()
    router.providers = {"zhitu": _Empty(), "akshare": _Filled()}
    uc = TechnicalIndicatorUseCase()
    uc.router = router
    uc.resolver = _Resolver()
    req = type(
        "Req",
        (),
        {"symbol": "000001.SH", "sec_type": "index", "interval": "1d", "indicator": "macd", "start_date": None, "end_date": None, "limit": 31, "provider": None},
    )()

    result = uc.execute(req)

    assert result["items"]
    assert result["meta"]["used_fallback"] is True
    assert result["meta"]["final_provider"] == "akshare"


def test_indicator_cache_isolates_historical_window_and_provider(monkeypatch):
    from cn_stock_mcp.app.services.provider_types import ProviderSelection
    from cn_stock_mcp.server.schemas import TechnicalIndicatorRequest

    calls = []

    class FixtureProvider:
        def __init__(self, name):
            self.name = name

        def get_indicator(self, **kwargs):
            calls.append((self.name, kwargs["start"], kwargs["end"]))
            return {"items": [{"time": kwargs["end"], "values": {"macd": 1.0}}]}

    router = _Router()
    router.providers = {name: FixtureProvider(name) for name in ("zhitu", "akshare")}
    router.choose_provider = lambda preferred, **kw: ProviderSelection(primary=preferred)
    monkeypatch.setattr(TechnicalIndicatorUseCase, "_shared_indicator_cache", None)
    uc = TechnicalIndicatorUseCase()
    uc.router = router

    for provider, start, end in (
        ("akshare", "2026-03-01", "2026-03-31"),
        ("akshare", "2026-04-01", "2026-04-30"),
        ("zhitu", "2026-04-01", "2026-04-30"),
        ("akshare", "2026-03-01", "2026-03-31"),
    ):
        req = TechnicalIndicatorRequest(symbol="000001.SH", interval="1d", indicator="macd",
            start_date=start, end_date=end, provider=provider)
        result = uc.execute(req)
        assert result["items"][0]["time"] == end
        assert result["meta"]["final_provider"] == provider

    assert calls == [
        ("akshare", "2026-03-01", "2026-03-31"),
        ("akshare", "2026-04-01", "2026-04-30"),
        ("zhitu", "2026-04-01", "2026-04-30"),
    ]


def test_indicator_placeholders_trigger_fallback_and_true_zero_is_usable(monkeypatch):
    from cn_stock_mcp.server.schemas import TechnicalIndicatorRequest

    class Fixture:
        def __init__(self, points):
            self.points = points
            self.calls = 0

        def get_indicator(self, **_):
            self.calls += 1
            return {"items": self.points}

    primary = Fixture([
        {"time": "2026-05-01", "values": {"macd": None}},
        {"time": "2026-05-02", "values": {"macd": float("nan")}},
        {"time": "", "values": {"macd": 5}},
    ])
    alternative = Fixture([{"time": "2026-05-01", "values": {"macd": 0}}])
    router = _Router()
    router.providers = {"zhitu": primary, "akshare": alternative}
    monkeypatch.setattr(TechnicalIndicatorUseCase, "_shared_indicator_cache", None)
    uc = TechnicalIndicatorUseCase()
    uc.router = router
    uc.resolver = _Resolver()
    req = TechnicalIndicatorRequest(symbol="000001.SH", sec_type="index", interval="1d", indicator="macd", limit=7)
    first = uc.execute(req)
    assert first["meta"]["final_provider"] == "akshare" and first["items"][0]["values"]["macd"] == 0
    assert uc.execute(req) == first
    assert primary.calls == alternative.calls == 1

    empty_req = req.model_copy(update={"limit": 8})
    alternative.points = []
    empty = uc.execute(empty_req)
    assert empty["items"] == [] and empty["meta"]["provider_empty_result"]
    primary.points = [{"time": "2026-05-03", "values": {"macd": 1}}]
    recovered = uc.execute(empty_req)
    assert recovered["meta"]["final_provider"] == "zhitu" and recovered["items"][0]["values"]["macd"] == 1


def test_indicator_outside_shanghai_window_cannot_block_fallback(monkeypatch):
    from types import SimpleNamespace
    from cn_stock_mcp.server.schemas import TechnicalIndicatorRequest

    router = _Router()
    router.providers = {
        "zhitu": SimpleNamespace(get_indicator=lambda **kw: {"items": [
            {"time": "2026-05-06", "values": {"ma5": 5}},
            {"time": "2026-05-07T16:00:00+00:00", "values": {"ma5": 100}},
            {"time": "n/a", "values": {"ma5": 999}},
        ]}),
        "akshare": SimpleNamespace(get_indicator=lambda **kw: {"items": [
            {"time": "2026-05-07T15:00:00+08:00", "values": {"ma5": 0}},
            {"time": "2026-05-07T10:00:00", "values": {"ma5": 3}},
        ]}),
    }
    monkeypatch.setattr(TechnicalIndicatorUseCase, "_shared_indicator_cache", None)
    uc = TechnicalIndicatorUseCase()
    uc.router = router
    result = uc.execute(TechnicalIndicatorRequest(
        symbol="000001.SH", interval="1d", indicator="ma", start_date="2026-05-07", end_date="2026-05-07", limit=1,
    ))
    assert result["meta"]["final_provider"] == "akshare"
    assert result["items"] == [{"time": "2026-05-07T15:00:00+08:00", "values": {"ma5": 0}}]
