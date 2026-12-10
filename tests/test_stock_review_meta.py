import pytest

from cn_stock_mcp.app.models.bar import Bar
from cn_stock_mcp.app.usecases.stock_review import StockReviewUseCase


class _Bar:
    def __init__(self, time, open_, high, low, close, prev_close=None, volume=None, turnover=None):
        self.time = time
        self.open = open_
        self.high = high
        self.low = low
        self.close = close
        self.prev_close = prev_close
        self.volume = volume
        self.turnover = turnover


class _Provider:
    def get_trading_calendar(self, market="CN", date=None, **kwargs):
        return {
            "market": market,
            "date": date,
            "is_trading_day": True,
            "previous_trading_day": "2026-04-30",
            "next_trading_day": "2026-05-06",
        }

    def get_history(self, symbol, sec_type, interval, start=None, end=None, limit=None, adjust=None):
        if sec_type == "index":
            return [
                _Bar("2026-04-28", 100, 101, 99, 100.0, 99.0, 1000, 10000),
                _Bar("2026-05-02", 100.2, 100.8, 99.9, 100.5, 100.0, 1200, 12000),
            ]
        if interval == "1d":
            return [
                _Bar("2026-04-28", 10, 10.5, 9.8, 10.0, 9.7, 100, 1000),
                _Bar("2026-04-29", 10.1, 10.6, 10.0, 10.4, 10.0, 120, 1200),
                _Bar("2026-04-30", 10.5, 10.9, 10.3, 10.8, 10.4, 130, 1300),
                _Bar("2026-05-02", 10.9, 11.4, 10.8, 11.2, 10.8, 140, 1400),
            ]
        if interval == "1w":
            return [
                _Bar("2026-04-25", 9.8, 10.6, 9.6, 10.4, 9.5, 500, 5000),
                _Bar("2026-05-02", 10.5, 11.4, 10.3, 11.2, 10.4, 530, 5300),
            ]
        return [
            _Bar("2026-03-31", 9.0, 9.8, 8.9, 9.7, 8.8, 1000, 10000),
            _Bar("2026-04-30", 9.8, 11.4, 9.6, 11.2, 9.7, 1100, 11000),
        ]


class _Router:
    def choose_provider(self, **kwargs):
        from cn_stock_mcp.app.services.provider_types import ProviderSelection

        return ProviderSelection(primary="akshare", fallback=[])

    def get_provider(self, name: str):
        return _Provider()


class _Resolver:
    class _Resolved:
        symbol = "600519.SH"
        sec_type = "stock"
        exchange = "SH"
        board = "main"

    def resolve(self, symbol, sec_type):
        return self._Resolved()


def test_stock_review_trade_date_mode_contains_summary_and_stats():
    uc = StockReviewUseCase()
    uc.router = _Router()
    uc.resolver = _Resolver()

    req = type("Req", (), {"symbol": "600519.SH", "trade_date": "2026-05-02", "start_date": None, "end_date": None, "adjust": "none", "provider": "akshare"})()
    result = uc.execute(req)

    assert result["mode"] == "trade_date_review"
    assert result["stats"]["return_pct_5d"] is not None
    assert result["stats"]["volatility_pct"] is not None
    assert result["stats"]["max_drawdown_pct"] is not None
    assert result["stats"]["relative_strength_pct"] is not None
    assert result["benchmark"]["symbol"] == "000001.SH"
    assert result["summary"]
    assert result["meta"]["history"]["weekly"]["interval"] == "1w"


def test_stock_review_range_mode_contains_return_pct():
    uc = StockReviewUseCase()
    uc.router = _Router()
    uc.resolver = _Resolver()

    req = type("Req", (), {"symbol": "600519.SH", "trade_date": None, "start_date": "2026-04-28", "end_date": "2026-05-02", "adjust": "none", "provider": "akshare"})()
    result = uc.execute(req)

    assert result["mode"] == "range_review"
    assert result["stats"]["return_pct"] is not None
    assert result["stats"]["volatility_pct"] is not None
    assert result["stats"]["max_drawdown_pct"] is not None
    assert result["stats"]["relative_strength_pct"] is not None
    assert result["summary"]


class _CountingProvider:
    def __init__(self):
        self.calls = []

    def get_trading_calendar(self, market="CN", date=None, **kwargs):
        self.calls.append(("calendar", date))
        return {
            "market": market,
            "date": date,
            "is_trading_day": True,
            "previous_trading_day": "2026-04-30",
            "next_trading_day": "2026-05-06",
        }

    def get_history(self, symbol, sec_type, interval, start=None, end=None, limit=None, adjust=None):
        self.calls.append((sec_type, interval, symbol, start, end, limit))
        if sec_type == "index":
            return [
                _Bar("2026-04-28", 100, 101, 99, 100.0, 99.0, 1000, 10000),
                _Bar("2026-05-02", 100.2, 100.8, 99.9, 100.5, 100.0, 1200, 12000),
            ]
        return [
            _Bar("2026-04-01", 9.5, 9.8, 9.4, 9.6, 9.4, 100, 1000),
            _Bar("2026-04-07", 9.7, 10.0, 9.6, 9.9, 9.6, 100, 1000),
            _Bar("2026-04-14", 10.0, 10.2, 9.8, 10.1, 9.9, 100, 1000),
            _Bar("2026-04-21", 10.1, 10.4, 10.0, 10.3, 10.1, 100, 1000),
            _Bar("2026-04-28", 10.3, 10.5, 10.2, 10.4, 10.3, 100, 1000),
            _Bar("2026-04-29", 10.4, 10.6, 10.3, 10.5, 10.4, 100, 1000),
            _Bar("2026-04-30", 10.5, 10.8, 10.4, 10.7, 10.5, 100, 1000),
            _Bar("2026-05-02", 10.8, 11.0, 10.7, 10.9, 10.7, 100, 1000),
        ]


class _CountingRouter:
    def __init__(self):
        self.provider = _CountingProvider()

    def choose_provider(self, **kwargs):
        from cn_stock_mcp.app.services.provider_types import ProviderSelection

        return ProviderSelection(primary="akshare", fallback=[])

    def get_provider(self, name: str):
        return self.provider


def test_stock_review_trade_date_uses_single_stock_history_fetch_and_derives_week_month():
    StockReviewUseCase._shared_calendar_cache = None
    StockReviewUseCase._shared_history_cache = None
    StockReviewUseCase._shared_benchmark_cache = None
    uc = StockReviewUseCase()
    uc.router = _CountingRouter()
    uc.resolver = _Resolver()

    req = type("Req", (), {"symbol": "600519.SH", "trade_date": "2026-05-02", "start_date": None, "end_date": None, "adjust": "none", "provider": "akshare"})()
    result = uc.execute(req)

    stock_calls = [c for c in uc.router.provider.calls if c[0] == "stock"]
    index_calls = [c for c in uc.router.provider.calls if c[0] == "index"]

    assert len(stock_calls) == 1
    assert stock_calls[0][1] == "1d"
    assert len(index_calls) == 1
    assert result["meta"]["history"]["weekly"]["derived_from"] == "1d"
    assert result["meta"]["history"]["monthly"]["derived_from"] == "1d"


def test_stock_review_range_uses_single_stock_history_fetch_and_derives_week_month():
    StockReviewUseCase._shared_calendar_cache = None
    StockReviewUseCase._shared_history_cache = None
    StockReviewUseCase._shared_benchmark_cache = None
    uc = StockReviewUseCase()
    uc.router = _CountingRouter()
    uc.resolver = _Resolver()

    req = type("Req", (), {"symbol": "600519.SH", "trade_date": None, "start_date": "2026-04-01", "end_date": "2026-05-02", "adjust": "none", "provider": "akshare"})()
    result = uc.execute(req)

    stock_calls = [c for c in uc.router.provider.calls if c[0] == "stock"]
    index_calls = [c for c in uc.router.provider.calls if c[0] == "index"]

    assert len(stock_calls) == 1
    assert stock_calls[0][1] == "1d"
    assert len(index_calls) == 1
    assert result["meta"]["history"]["weekly"]["derived_from"] == "1d"
    assert result["meta"]["history"]["monthly"]["derived_from"] == "1d"


def test_single_day_review_rejects_previous_session_when_target_bar_is_missing(monkeypatch):
    import pytest

    from cn_stock_mcp.providers.errors import ProviderError
    from cn_stock_mcp.server.schemas import StockReviewRequest

    uc = StockReviewUseCase()
    uc.router = _Router()
    monkeypatch.setattr(uc, "_get_trading_calendar", lambda **kw: {"is_trading_day": True})
    monkeypatch.setattr(uc, "_fetch_history", lambda *a, **kw: ([
        _Bar("2026-05-07", 10, 11, 9, 10, 9, 123, 456),
    ], {"final_provider": "akshare"}))
    monkeypatch.setattr(uc, "_build_benchmark_context", lambda *a, **kw: {"return_pct": None})

    with pytest.raises(ProviderError, match="2026-05-08") as exc:
        uc.execute(StockReviewRequest(symbol="600519.SH", trade_date="2026-05-08"))
    assert exc.value.code == "PROVIDER_EMPTY"


def test_stock_review_refuses_uncovered_day_and_range_bounds(monkeypatch):
    import pytest

    from cn_stock_mcp.providers.errors import ProviderError
    from cn_stock_mcp.server.schemas import StockReviewRequest

    for date_args in (
        {"trade_date": "2026-05-04"},
        {"start_date": "2026-04-28", "end_date": "2026-05-04"},
        {"start_date": "2026-05-04", "end_date": "2026-05-08"},
    ):
        monkeypatch.setattr(StockReviewUseCase, "_shared_calendar_cache", None)
        uc = StockReviewUseCase()
        uc.router = _CountingRouter()
        uc.resolver = _Resolver()
        provider = uc.router.provider
        original = provider.get_trading_calendar

        def calendar(**kwargs):
            record = original(**kwargs)
            if kwargs["date"] == "2026-05-04":
                record.update(is_trading_day=None, previous_trading_day="2026-04-30",
                              next_trading_day="2026-05-06")
            return record

        monkeypatch.setattr(provider, "get_trading_calendar", calendar)
        with pytest.raises(ProviderError, match="does not cover 2026-05-04") as exc:
            uc.execute(StockReviewRequest(symbol="600519.SH", **date_args))
        assert exc.value.code == "PROVIDER_UNAVAILABLE"
        assert exc.value.retryable is True
        assert all(call[0] == "calendar" for call in provider.calls)

        # An immediate retry can recover if calendar coverage changes.
        monkeypatch.setattr(provider, "get_trading_calendar", original)
        assert uc._get_trading_calendar(date="2026-05-04", recent_limit=20 if "trade_date" in date_args else 5)[
            "is_trading_day"
        ] is True


def test_range_review_clips_and_sorts_stock_and_benchmark_rows(monkeypatch):
    import pytest

    from cn_stock_mcp.server.schemas import StockReviewRequest

    uc = StockReviewUseCase()
    uc.resolver = _Resolver()
    monkeypatch.setattr(uc, "_get_trading_calendar", lambda **kwargs: {"is_trading_day": True})
    monkeypatch.setattr(uc.benchmark_cache, "get", lambda key: None)
    monkeypatch.setattr(uc.benchmark_cache, "set", lambda key, value: None)

    def rows(begin, end):
        return [
            _Bar("2026-05-01", 999, 999, 999, 999, end),
            _Bar("2026-04-30", end, end, end, end, begin),
            _Bar("2026-04-28", 1, 1, 1, 1, 1),
            _Bar("2026-04-29", begin, begin, begin, begin, begin),
        ]

    monkeypatch.setattr(uc, "_fetch_history", lambda *a, **k: (rows(10, 12), {"final_provider": "zhitu"}))
    monkeypatch.setattr(uc, "_fetch_index_history", lambda *a, **k: (rows(100, 105), {"final_provider": "zhitu"}))
    request = StockReviewRequest(symbol="600519.SH", start_date="2026-04-29", end_date="2026-04-30")
    result = uc.execute(request)

    assert [bar.time for bar in result["windows"]["daily"]] == ["2026-04-29", "2026-04-30"]
    assert result["latest_bar"].time == "2026-04-30"
    assert result["stats"]["high"] == 12
    assert result["stats"]["return_pct"] == pytest.approx(20)
    assert result["benchmark"]["latest_bar"].time == "2026-04-30"
    assert result["benchmark"]["return_pct"] == pytest.approx(5)
    assert result["stats"]["relative_strength_pct"] == pytest.approx(15)


def test_review_withholds_relative_strength_for_benchmark_missing_either_end(monkeypatch):
    import pytest

    from cn_stock_mcp.app.services.cache_service import CacheService
    from cn_stock_mcp.server.schemas import StockReviewRequest

    use_case = StockReviewUseCase()
    use_case.resolver = _Resolver()
    use_case.benchmark_cache = CacheService(maxsize=8, ttl=60)
    monkeypatch.setattr(use_case, "_get_trading_calendar", lambda **_kwargs: {"is_trading_day": True})
    stock = [_Bar("2026-04-29", 10, 10, 10, 10, 10), _Bar("2026-04-30", 12, 12, 12, 12, 10)]
    bench = [_Bar("2026-04-29", 100, 100, 100, 100, 100), _Bar("2026-04-30", 105, 105, 105, 105, 100)]
    monkeypatch.setattr(use_case, "_fetch_history", lambda *_a, **_k: (stock, {"final_provider": "akshare"}))
    request = StockReviewRequest(symbol="600519.SH", start_date="2026-04-29", end_date="2026-04-30")
    for partial in (bench[:1], bench[1:], [bench[0], _Bar("2026-04-30oops", 1, 1, 1, 1)]):
        monkeypatch.setattr(use_case, "_fetch_index_history", lambda *_a, **_k: (partial, {"final_provider": "zhitu"}))
        result = use_case.execute(request)
        assert result["stats"]["return_pct"] == pytest.approx(20)
        assert result["stats"]["relative_strength_pct"] is None
        assert result["benchmark"]["return_pct"] is None
        assert result["benchmark"]["latest_bar"] is (partial[0] if len(partial) > 1 else partial[-1])
        assert result["benchmark"]["comparison"]["status"] == "incomplete_endpoints"

    monkeypatch.setattr(use_case, "_fetch_index_history", lambda *_a, **_k: (bench, {"final_provider": "zhitu"}))
    result = use_case.execute(request)
    assert result["stats"]["relative_strength_pct"] == pytest.approx(15)
    assert result["benchmark"]["comparison"]["status"] == "aligned_endpoints"


def test_range_comparison_uses_true_stock_sample_closes_not_requested_or_prior_close(monkeypatch):
    import pytest

    from cn_stock_mcp.app.services.cache_service import CacheService
    from cn_stock_mcp.server.schemas import StockReviewRequest

    use_case = StockReviewUseCase()
    use_case.resolver = _Resolver()
    use_case.benchmark_cache = CacheService(maxsize=8, ttl=60)
    monkeypatch.setattr(use_case, "_get_trading_calendar", lambda **_kwargs: {"is_trading_day": True})
    # The requested session Apr 28 had no stock observation. Its prior-close
    # stock return basis therefore differs from the comparable observed close.
    stock = [_Bar("2026-04-29", 9, 10, 9, 10, 8), _Bar("2026-04-30", 12, 12, 12, 12, 10)]
    monkeypatch.setattr(use_case, "_fetch_history", lambda *_a, **_k: (stock, {"final_provider": "akshare"}))
    request = StockReviewRequest(symbol="600519.SH", start_date="2026-04-28", end_date="2026-04-30")

    def benchmark(symbol, start_date, end_date):
        assert (start_date, end_date) == ("2026-04-29", "2026-04-30")
        return [
            _Bar("2026-04-29", 90, 100, 90, 100, 90),
            _Bar("2026-04-30", 105, 105, 105, 105, 100),
        ], {"final_provider": "zhitu"}

    monkeypatch.setattr(use_case, "_fetch_index_history", benchmark)
    result = use_case.execute(request)
    assert result["start_date"] == "2026-04-28"
    assert result["stats"]["return_pct"] == pytest.approx(50)
    assert result["benchmark"]["return_pct"] == pytest.approx(5)
    assert result["benchmark"]["comparison"]["basis"] == "close_to_close"
    assert result["benchmark"]["comparison"]["stock_close_return_pct"] == pytest.approx(20)
    assert result["stats"]["relative_strength_pct"] == pytest.approx(15)

    stock[0].close = None
    result = use_case.execute(request)
    assert result["stats"]["relative_strength_pct"] is None
    assert result["benchmark"]["comparison"]["status"] == "unusable_stock_endpoints"
    assert result["benchmark"]["latest_bar"].time == "2026-04-30"


def test_stock_review_window_return_requires_independent_start_and_end_prices():
    from cn_stock_mcp.app.models.bar import Bar
    from cn_stock_mcp.app.usecases.stock_review import StockReviewUseCase

    uc = StockReviewUseCase()
    first = Bar(time="2026-05-06", close=10.0)
    assert uc._window_return([first], 5) is None
    assert uc._window_return([first, first.model_copy()], 5) is None
    assert uc._window_return([first.model_copy(update={"open": 10.0})], 5) == 0
    assert uc._window_return([first.model_copy(update={"prev_close": 8.0, "open": 10.0})], 5) == 25
    assert uc._window_return([first, Bar(time="2026-05-07", close=10.0)], 5) == 0


def test_review_tries_history_fallback_after_primary_returned_empty(monkeypatch):
    from cn_stock_mcp.app.models.bar import Bar
    from cn_stock_mcp.app.services.cache_service import CacheService
    from cn_stock_mcp.app.services.provider_types import ProviderSelection

    usecase = StockReviewUseCase()
    usecase.history_cache = CacheService()
    monkeypatch.setattr(usecase.router, "choose_provider", lambda **_: ProviderSelection(primary="akshare", fallback=["zhitu"]))
    calls = []
    row = Bar(time="2026-05-06", close=10)

    class Provider:
        def __init__(self, name):
            self.name = name

        def get_history(self, **kwargs):
            calls.append(self.name)
            return [row] if self.name == "zhitu" else []

    monkeypatch.setattr(usecase.router, "get_provider", Provider)
    bars, meta = usecase._fetch_history("000001.SZ", "1d", end_date="2026-05-06", limit=20)
    assert bars == [row]
    assert meta["attempted"] == ["akshare", "zhitu"] and meta["final_provider"] == "zhitu"
    assert usecase._fetch_history("000001.SZ", "1d", end_date="2026-05-06", limit=20) == (bars, meta)
    assert calls == ["akshare", "zhitu"]


@pytest.mark.parametrize("range_mode", [False, True])
def test_review_requires_observed_market_fields_not_only_target_dates(monkeypatch, range_mode):
    from cn_stock_mcp.app.services.cache_service import CacheService
    from cn_stock_mcp.app.services.provider_types import ProviderSelection

    usecase = StockReviewUseCase()
    usecase.history_cache = CacheService()
    earlier = Bar(time="2026-05-06", close=11)
    placeholder = Bar(time="2026-05-07", prev_close=11)
    real_zero = Bar(time="2026-05-07", volume=0)
    calls = []

    class Provider:
        def __init__(self, name):
            self.name = name

        def get_history(self, **kwargs):
            calls.append((self.name, kwargs))
            return [earlier, placeholder] if self.name == "akshare" else [earlier, real_zero]

    start = "2026-05-06" if range_mode else None
    params = {"symbol": "600519.SH", "sec_type": "stock", "interval": "1d",
              "start": start, "end": "2026-05-07", "limit": 20, "adjust": "none"}
    monkeypatch.setattr(usecase.router, "choose_provider", lambda **_: ProviderSelection(primary="akshare", fallback=["zhitu"]))
    monkeypatch.setattr(usecase.router, "get_provider", Provider)

    bars, meta = usecase._fetch_history("600519.SH", "1d", start_date=start, end_date="2026-05-07", limit=20)
    route = ["akshare"] if range_mode else ["akshare", "zhitu"]
    assert bars == ([earlier] if range_mode else [earlier, real_zero])
    assert meta["attempted"] == route and meta["final_provider"] == route[-1]
    assert calls == [(name, params) for name in route]


def test_review_does_not_cache_empty_history_when_fallback_disabled(monkeypatch):
    from cn_stock_mcp.app.models.bar import Bar
    from cn_stock_mcp.app.services.cache_service import CacheService
    from cn_stock_mcp.app.services.provider_types import ProviderSelection

    usecase = StockReviewUseCase()
    usecase.history_cache = CacheService()
    monkeypatch.setattr(usecase.router, "choose_provider", lambda **_: ProviderSelection(primary="akshare", fallback=[]))
    calls = []
    row = Bar(time="2026-05-06", close=10)

    class Provider:
        def get_history(self, **kwargs):
            calls.append(kwargs["symbol"])
            return [] if len(calls) == 1 else [row]

    def get_provider(name):
        assert name == "akshare"
        return Provider()

    monkeypatch.setattr(usecase.router, "get_provider", get_provider)
    assert usecase._fetch_history("000001.SZ", "1d", end_date="2026-05-06", limit=20)[0] == []
    assert usecase._fetch_history("000001.SZ", "1d", end_date="2026-05-06", limit=20)[0] == [row]
    assert usecase._fetch_history("000001.SZ", "1d", end_date="2026-05-06", limit=20)[0] == [row]
    assert len(calls) == 2


def test_review_uses_distinct_finite_closes_when_preferred_baselines_are_missing():
    from cn_stock_mcp.app.models.bar import Bar

    uc = StockReviewUseCase()
    first = Bar(time="2026-05-05", close=10, open=float("nan"), prev_close=float("nan"))
    last = Bar(time="2026-05-06", close=12)
    assert uc._window_return([first, last], None) == 20
    assert uc._window_return([first, last.model_copy(update={"close": 10})], None) == 0
    assert uc._window_return([first.model_copy(update={"open": 8}), last], None) == 50
    assert uc._window_return([first.model_copy(update={"prev_close": 8, "open": 4}), last], None) == 50
    assert uc._window_return([first], None) is None
    assert uc._window_return([first, last.model_copy(update={"time": first.time})], None) is None
    for invalid in (None, 0, -1, float("nan"), float("inf")):
        assert uc._window_return([first, last.model_copy(update={"close": invalid})], None) is None


def test_review_history_falls_back_if_primary_has_only_off_scope_bars(monkeypatch):
    from cn_stock_mcp.app.models.bar import Bar
    from cn_stock_mcp.app.services.cache_service import CacheService
    from cn_stock_mcp.app.services.provider_types import ProviderSelection

    from datetime import date
    before = Bar(time="2025-11-24", close=9)
    # Nov 25 in Shanghai despite the UTC date in the provider timestamp.
    target = Bar(time="2025-11-24T16:30:00+00:00", close=10)
    after = Bar(time="2025-11-26", close=999)
    malformed = Bar(time="2025-11-25-extraneous", close=999)
    for start, expected in ((None, [before, target]), ("2025-11-25", [target])):
        usecase = StockReviewUseCase()
        usecase.history_cache = CacheService()
        monkeypatch.setattr(usecase.router, "choose_provider", lambda **_: ProviderSelection(primary="akshare", fallback=["zhitu"]))
        calls = []

        class Provider:
            def __init__(self, name):
                self.name = name

            def get_history(self, **kwargs):
                calls.append(self.name)
                return [after, before, malformed] if self.name == "akshare" else [after, target, before, malformed]

        monkeypatch.setattr(usecase.router, "get_provider", Provider)
        args = {"start_date": start, "end_date": date(2025, 11, 25).isoformat(), "limit": 20}
        bars, meta = usecase._fetch_history("000001.SZ", "1d", **args)
        assert bars == expected and meta["final_provider"] == "zhitu"
        assert meta["attempted"] == ["akshare", "zhitu"]
        assert usecase._fetch_history("000001.SZ", "1d", **args) == (bars, meta)
        assert calls == ["akshare", "zhitu"]


def test_review_does_not_cache_off_scope_history_for_selected_session(monkeypatch):
    from cn_stock_mcp.app.models.bar import Bar
    from cn_stock_mcp.app.services.cache_service import CacheService
    from cn_stock_mcp.app.services.provider_types import ProviderSelection

    usecase = StockReviewUseCase()
    usecase.history_cache = CacheService()
    monkeypatch.setattr(usecase.router, "choose_provider", lambda **_: ProviderSelection(primary="akshare", fallback=[]))
    calls = []

    class Provider:
        def get_history(self, **kwargs):
            calls.append(kwargs["symbol"])
            day = "2025-11-24" if len(calls) == 1 else "2025-11-25"
            return [Bar(time=day, close=10)]

    monkeypatch.setattr(usecase.router, "get_provider", lambda _: Provider())
    args = {"end_date": "2025-11-25", "limit": 20}
    assert usecase._fetch_history("000001.SZ", "1d", **args)[0] == []
    assert [row.time for row in usecase._fetch_history("000001.SZ", "1d", **args)[0]] == ["2025-11-25"]
    usecase._fetch_history("000001.SZ", "1d", **args)
    assert calls == ["000001.SZ", "000001.SZ"]


def test_stock_review_rejects_recognized_nonstocks_before_data_access(monkeypatch):
    import pytest
    from cn_stock_mcp.providers.errors import ProviderError
    from cn_stock_mcp.server.schemas import StockReviewRequest

    usecase = StockReviewUseCase()

    def forbidden(**_kwargs):
        pytest.fail("a recognized non-stock request must not query the calendar")

    monkeypatch.setattr(usecase, "_get_trading_calendar", forbidden)
    for symbol in ("000001.SH", "SH000001", "510300.SH", "SZ159915", "PRIMARY:Fixture"):
        with pytest.raises(ProviderError) as error:
            usecase.execute(StockReviewRequest(symbol=symbol, trade_date="2025-11-25"))
        assert error.value.code == "INVALID_ARGUMENT"
        assert not error.value.retryable


def test_review_benchmark_retries_incomplete_route_without_splicing_or_leaking_cache():
    from types import SimpleNamespace

    from cn_stock_mcp.app.services.cache_service import CacheService
    from cn_stock_mcp.app.services.provider_types import ProviderSelection

    uc = StockReviewUseCase()
    uc.history_cache = CacheService(maxsize=16, ttl=60)
    uc.benchmark_cache = CacheService(maxsize=16, ttl=60)
    first = _Bar("2026-04-29", 100, 100, 100, 100)
    last = _Bar("2026-04-30", 100, 100, 100, 100)
    rows = {"zhitu": [first], "akshare": [first, last]}
    calls = []
    enabled = True

    def get_provider(name):
        def get_history(**kwargs):
            assert kwargs["symbol"] == "000001.SH"
            calls.append(name)
            return rows[name]
        return SimpleNamespace(get_history=get_history)

    uc.router = SimpleNamespace(
        get_provider=get_provider,
        choose_provider=lambda **_: ProviderSelection(primary="zhitu", fallback=["akshare"] if enabled else []),
    )
    def benchmark():
        return uc._build_benchmark_context(_Resolver._Resolved(), first.time, last.time, range_mode=True)

    recovered = benchmark()
    assert recovered["return_pct"] == 0.0
    assert recovered["source"] == "akshare" and recovered["meta"]["used_fallback"]
    assert recovered["comparison"]["status"] == "aligned_endpoints"
    assert calls == ["zhitu", "akshare"]
    assert benchmark() == recovered and calls == ["zhitu", "akshare"]

    enabled = False
    limited = benchmark()
    assert limited["return_pct"] is None and limited["source"] == "zhitu"
    assert limited["comparison"]["status"] == "incomplete_endpoints"
    assert calls == ["zhitu", "akshare", "zhitu"]

    enabled = True
    uc.history_cache = CacheService(maxsize=16, ttl=60)
    uc.benchmark_cache = CacheService(maxsize=16, ttl=60)
    rows["akshare"] = [last]
    limited = benchmark()
    assert limited["return_pct"] is None and limited["comparison"]["status"] == "incomplete_endpoints"
    assert limited["source"] == "zhitu" and not limited["meta"]["used_fallback"]
    assert calls[-2:] == ["zhitu", "akshare"]


def test_review_does_not_use_impossible_prices_as_risk_signals():
    import pytest

    tool = StockReviewUseCase()
    rows = [_Bar("2025-11-20", 10, 10, 10, 10, 10), _Bar("2025-11-21", 10, 10, 10, 0, 10)]
    assert tool._max_drawdown(rows) is None
    assert tool._volatility(rows) is None
    assert tool._streaks(rows) == {"up_streak": 0, "down_streak": 0}
    assert tool._distance_to_level(0, 10) is None

    rows[-1].close = 10
    assert tool._max_drawdown(rows) == 0
    assert tool._volatility(rows) == 0
    rows[-1].close = 9
    assert tool._max_drawdown(rows) == pytest.approx(10)
    assert tool._volatility(rows) == pytest.approx(5)

    for invalid in (None, -1, float("nan"), float("inf")):
        rows[-1].close = invalid
        assert tool._max_drawdown(rows) is None
        assert tool._volatility(rows) is None


def test_range_review_distinguishes_calendar_bounds_from_return_sample(monkeypatch):
    from cn_stock_mcp.server.schemas import StockReviewRequest

    use_case = StockReviewUseCase()
    use_case.resolver = _Resolver()
    monkeypatch.setattr(use_case, "_get_trading_calendar", lambda **kwargs: {"is_trading_day": True})
    bars = [_Bar("2026-04-28", 10, 10, 10, 10, 10), _Bar("2026-04-29", 10, 10, 10, 10, 10)]
    monkeypatch.setattr(use_case, "_fetch_history", lambda *a, **kw: (bars, {"final_provider": "zhitu"}))
    monkeypatch.setattr(use_case, "_compare_benchmark", lambda *a, **kw: {"comparison": {"stock_close_return_pct": None}})
    result = use_case.execute(StockReviewRequest(
        symbol="600519.SH", start_date="2026-04-27", end_date="2026-04-30",
    ))
    assert result["start_date"] == "2026-04-27" and result["end_date"] == "2026-04-30"
    assert result["stats"]["return_pct"] == 0
    assert result["meta"]["source_date"] == "2026-04-29"
    assert result["meta"]["daily_session_evidence"] == {
        "observed_start_date": "2026-04-28", "observed_end_date": "2026-04-29",
        "start_observed": False, "end_observed": False,
    }
    assert "实际样本 2026-04-28~2026-04-29" in result["summary"]


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        ([100, None, None, None, None, 300], None),
        ([0, 100, 100, 100, 200, 300], 3.0),
        ([0, 100, 100, 100, 200, 0], 0.0),
        ([0, 0, 0, 0, 0, 300], None),
        ([100, 100, 100, 100, 100, None], None),
        ([100, 100, 100, 100, 300], None),
        ([900, 100, 100, 100, 100, 100, 200], 2.0),
        ([100, 100, 100, 100, -1, 300], None),
        ([100, 100, 100, 100, float("nan"), 300], None),
        ([100, 100, 100, 100, 100, -1], None),
        ([100, 100, 100, 100, 100, float("inf")], None),
        ([1e-300, 1e-300, 1e-300, 1e-300, 1e-300, 1e300], None),
    ],
)
def test_activity_ratio_uses_every_observation_in_fixed_lookback(values, expected):
    bars = [Bar(time=f"2026-05-{i + 6:02d}", volume=value, turnover=100) for i, value in enumerate(values)]
    usecase = StockReviewUseCase()

    assert usecase._ratio_to_prev_avg(bars, "volume") == expected
    # One field's incompleteness must not obscure the independent measure.
    assert usecase._ratio_to_prev_avg(bars, "turnover") == (1.0 if len(bars) >= 6 else None)


@pytest.mark.parametrize(("symbol", "provider", "volumes", "expected"), [
    ("600001.SH", "akshare", [2000, 3000], "shares"),
    ("600001.SH", "zhitu", [20, 30], "lots"),
    ("600001.SH", "zhitu", [0, 0], "lots"),
    ("600001.SH", "akshare", [None, None], None),
    ("688001.SH", "zhitu", [20, 30], None),
    ("000001.SZ", "akshare", [2000, 3000], None),
])
def test_range_review_reports_units_only_for_observed_volume_from_a_known_source(
    monkeypatch, symbol, provider, volumes, expected,
):
    from cn_stock_mcp.app.usecases.stock_review_batch import StockReviewBatchUseCase
    from cn_stock_mcp.server.schemas import StockReviewRequest

    dates = ("2026-05-12", "2026-05-13")
    rows = [Bar(time=day, open=10, high=13, low=9, close=11 + index, volume=volume, turnover=40000)
            for index, (day, volume) in enumerate(zip(dates, volumes))]
    usecase = StockReviewUseCase()
    monkeypatch.setattr(usecase, "_get_trading_calendar", lambda **args: {"is_trading_day": True})
    monkeypatch.setattr(
        usecase, "_fetch_history",
        lambda *args, **kwargs: (rows, {"final_provider": provider, "interval": "1d"}),
    )
    monkeypatch.setattr(
        usecase, "_compare_benchmark",
        lambda *args, **kwargs: {"comparison": {"stock_close_return_pct": None}},
    )
    result = usecase.execute(StockReviewRequest(symbol=symbol, start_date=dates[0], end_date=dates[1]))
    card = StockReviewBatchUseCase()._to_card(result)
    expected_mean = None if volumes[0] is None else sum(volumes) / len(volumes)
    for output in (result, card):
        assert output["stats"]["avg_volume"] == expected_mean
        assert output["stats"]["avg_turnover"] == 40000
        assert "avg_volume_unit" not in output["stats"]
        if expected is None:
            assert "stats_units" not in output
        else:
            assert output["stats_units"] == {"avg_volume": expected}


@pytest.mark.parametrize(("dashed", "alias"), [
    ({"trade_date": "2026-05-02"}, {"trade_date": "20260502"}),
    ({"trade_date": "2026-05-02"}, {"trade_date": "2026-W18-6"}),
    ({"trade_date": "2026-05-01"}, {"trade_date": "20260501"}),
    ({"start_date": "2026-04-26", "end_date": "2026-05-02"},
     {"start_date": "20260426", "end_date": "2026-05-02"}),
    ({"start_date": "2026-04-26", "end_date": "2026-05-01"},
     {"start_date": "20260426", "end_date": "20260501"}),
])
def test_stock_review_canonicalizes_calendar_and_stock_history_requests(monkeypatch, dashed, alias):
    from types import SimpleNamespace

    from cn_stock_mcp.app.services.cache_service import CacheService
    from cn_stock_mcp.server.schemas import StockReviewRequest

    uc = StockReviewUseCase()
    uc.router = _CountingRouter()
    uc.resolver = _Resolver()
    uc.calendar_cache = CacheService()
    uc.history_cache = CacheService()
    uc.benchmark_cache = CacheService()
    provider = uc.router.provider
    real_calendar = provider.get_trading_calendar

    def calendar(**kwargs):
        result = real_calendar(**kwargs)
        day = kwargs["date"]
        if day == "2026-04-26":
            result.update(is_trading_day=False, previous_trading_day="2026-04-24", next_trading_day="2026-04-28")
        elif day == "2026-05-01":
            result.update(is_trading_day=False, previous_trading_day="2026-04-30", next_trading_day="2026-05-02")
        elif day not in {"2026-04-28", "2026-04-30", "2026-05-02"}:
            result.update(is_trading_day=None)
        return result

    monkeypatch.setattr(provider, "get_trading_calendar", calendar)
    request = StockReviewRequest(symbol="600519.SH", **alias)
    # Direct composite consumers also call the use case without a request model.
    alias_review = uc.execute(SimpleNamespace(**request.model_dump()))
    assert any(call[0] == "stock" for call in provider.calls)
    calls = [call for call in provider.calls if call[0] != "index"]
    dashed_review = uc.execute(StockReviewRequest(symbol="600519.SH", **dashed))

    # The synthetic benchmark can lack an endpoint, so it need not be
    # cached. Compare its returned bar values, not the fixture object identity.
    def by_value(review):
        latest = review["benchmark"]["latest_bar"]
        return {**review, "benchmark": {**review["benchmark"], "latest_bar": vars(latest) if latest else None}}

    assert by_value(alias_review) == by_value(dashed_review)
    assert [call for call in provider.calls if call[0] != "index"] == calls
    checked_dates = [call[1] for call in calls if call[0] == "calendar"]
    assert checked_dates == ([dashed["trade_date"]] if "trade_date" in dashed
                             else [dashed["start_date"], dashed["end_date"]])
