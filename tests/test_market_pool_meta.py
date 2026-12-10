import pytest

from cn_stock_mcp.app.usecases.market_pool import MarketPoolUseCase


class _Item:
    def __init__(self, symbol, price=None, turnover=None, market_cap=None, float_market_cap=None):
        self.symbol = symbol
        self.price = price
        self.turnover = turnover
        self.market_cap = market_cap
        self.float_market_cap = float_market_cap
        self.extra = {}


class _Provider:
    def __init__(self, should_fail: bool, name: str):
        self.should_fail = should_fail
        self.name = name
        self.pool_calls = []
        self.calendar_calls = []

    def get_market_pool(self, **kwargs):
        self.pool_calls.append(kwargs)
        if self.should_fail:
            from cn_stock_mcp.providers.errors import ProviderError

            raise ProviderError("PROVIDER_UNAVAILABLE", "pool failed", retryable=True)
        pool_type = kwargs.get("pool_type")
        if pool_type == "sub_new":
            return [
                _Item("603325.SH", price=84.93, turnover=930814816.0, market_cap=5662283100.0, float_market_cap=1387300295.76),
            ]
        if pool_type == "broken_limit":
            return [
                _Item("002611.SZ", price=5.14, turnover=955617568.0, market_cap=6376778576.0, float_market_cap=5201681387.8),
            ]
        return [
            _Item("600000.SH", price=0, turnover=0, market_cap=0, float_market_cap=0),
            _Item("600519.SH", price=1384.79, turnover=7316111748.0, market_cap=1734131271030.0, float_market_cap=1734131271030.0),
        ]

    def get_trading_calendar(self, market="CN", date=None, recent_limit=5, **kwargs):
        self.calendar_calls.append({"market": market, "date": date, "recent_limit": recent_limit})
        if date == "2026-05-03":
            return {
                "market": market,
                "date": date,
                "is_trading_day": False,
                "previous_trading_day": "2026-04-30",
                "next_trading_day": "2026-05-06",
                "recent_trading_days": ["2026-04-28", "2026-04-29", "2026-04-30"],
                "source": self.name,
            }
        return {
            "market": market,
            "date": date,
            "is_trading_day": True,
            "previous_trading_day": "2026-05-01",
            "next_trading_day": "2026-05-06",
            "recent_trading_days": ["2026-04-29", "2026-04-30", "2026-05-02"],
            "source": self.name,
        }


class _Router:
    def __init__(self):
        self.providers = {
            "zhitu": _Provider(should_fail=True, name="zhitu"),
            "akshare": _Provider(should_fail=False, name="akshare"),
        }

    def choose_provider(self, **kwargs):
        from cn_stock_mcp.app.services.provider_types import ProviderSelection

        return ProviderSelection(primary="zhitu", fallback=["akshare"])

    def get_provider(self, name: str):
        return self.providers[name]


def test_market_pool_response_contains_meta():
    uc = MarketPoolUseCase()
    uc.router = _Router()

    req = type("Req", (), {"pool_type": "limit_up", "trade_date": "2026-05-02", "limit": 1, "provider": "zhitu"})()
    result = uc.execute(req)

    assert result["count"] == 1
    assert result["total_count"] == 2
    assert result["trade_date"] == "2026-05-02"
    assert result["source"] == "akshare"
    assert result["meta"]["used_fallback"] is True
    assert result["meta"]["calendar"]["requested_is_trading_day"] is True


def test_market_pool_anomaly_flags_are_added_for_suspect_rows():
    uc = MarketPoolUseCase()
    uc.router = _Router()

    req = type("Req", (), {"pool_type": "limit_down", "trade_date": "2026-05-02", "limit": 2, "provider": "zhitu"})()
    result = uc.execute(req)

    assert result["items"][0].extra["data_quality"] == "suspect"
    assert "zero_price" in result["items"][0].extra["anomaly_flags"]
    assert result["items"][1].extra["data_quality"] == "normal"


def test_market_pool_auto_resolves_effective_trade_date_when_not_provided():
    uc = MarketPoolUseCase()
    uc.router = _Router()
    original_resolver = uc._resolve_effective_trade_date
    uc._resolve_effective_trade_date = lambda requested_trade_date: original_resolver("2026-05-03")

    req = type("Req", (), {"pool_type": "limit_up", "trade_date": None, "limit": 2, "provider": "zhitu"})()
    result = uc.execute(req)

    assert result["requested_trade_date"] == "2026-05-03"
    assert result["trade_date"] == "2026-04-30"
    assert result["meta"]["calendar"]["adjusted_to_previous_trading_day"] is True
    assert uc.router.providers["zhitu"].pool_calls[0]["trade_date"] == "2026-04-30"


def test_market_pool_supports_sub_new_and_broken_limit_types():
    uc = MarketPoolUseCase()
    uc.router = _Router()

    req_sub_new = type("Req", (), {"pool_type": "sub_new", "trade_date": "2026-05-02", "limit": 10, "provider": "zhitu"})()
    req_broken_limit = type("Req", (), {"pool_type": "broken_limit", "trade_date": "2026-05-02", "limit": 10, "provider": "zhitu"})()

    result_sub_new = uc.execute(req_sub_new)
    result_broken_limit = uc.execute(req_broken_limit)

    assert result_sub_new["pool_type"] == "sub_new"
    assert result_sub_new["count"] == 1
    assert result_broken_limit["pool_type"] == "broken_limit"
    assert result_broken_limit["count"] == 1


def test_hot_theme_pool_totals_do_not_depend_on_preview_size(monkeypatch):
    from types import SimpleNamespace
    from cn_stock_mcp.app.usecases.hot_theme_tracker import HotThemeTrackerUseCase

    monkeypatch.setattr(MarketPoolUseCase, "_shared_pool_cache", None)
    tracker = HotThemeTrackerUseCase()
    tracker.market_pool.router = _Router()

    for limit in (1, 2):
        pools, errors = tracker._build_pool_snapshot(SimpleNamespace(
            include_pool_snapshot=True, trade_date="2026-05-08", pool_top_n=limit,
        ))
        assert not errors
        for pool in pools.values():
            assert pool["count"] == 2
            assert len(pool["top_items"]) == limit
    assert len(tracker.market_pool.router.providers["akshare"].pool_calls) == 2


def test_market_pool_reuses_rows_without_reusing_other_requests_calendar(monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(MarketPoolUseCase, "_shared_pool_cache", None)
    uc = MarketPoolUseCase()
    uc.router = _Router()

    for day, adjusted in [
        ("2026-05-03", True), ("2026-04-30", False), ("2026-05-03", True),
    ]:
        result = uc.execute(SimpleNamespace(pool_type="limit_up", trade_date=day, limit=1, provider="zhitu"))
        assert result["requested_trade_date"] == day
        assert result["trade_date"] == "2026-04-30"
        assert result["meta"]["calendar"]["requested_trade_date"] == day
        assert result["meta"]["calendar"]["adjusted_to_previous_trading_day"] is adjusted
        assert result["total_count"] == 2

    assert len(uc.router.providers["akshare"].pool_calls) == 1
    assert len(uc.router.providers["akshare"].calendar_calls) == 2


def test_market_pool_does_not_treat_an_uncovered_day_as_closed(monkeypatch):
    from types import SimpleNamespace

    import pytest

    from cn_stock_mcp.providers.errors import ProviderError

    monkeypatch.setattr(MarketPoolUseCase, "_shared_pool_cache", None)
    usecase = MarketPoolUseCase()
    usecase.router = _Router()
    provider = usecase.router.providers["akshare"]
    monkeypatch.setattr(provider, "get_trading_calendar", lambda **kw: {
        "is_trading_day": None, "previous_trading_day": "2026-05-08",
        "coverage": {"query_covered": False},
    })

    with pytest.raises(ProviderError, match="2026-05-11") as exc:
        usecase.execute(SimpleNamespace(pool_type="limit_up", trade_date="2026-05-11", limit=1, provider="zhitu"))
    assert exc.value.code == "PROVIDER_UNAVAILABLE" and exc.value.retryable
    assert not provider.pool_calls


@pytest.mark.parametrize(
    "primary_state, fallback_state, count, source",
    [
        ("empty", "empty", 0, "zhitu"),
        ("empty", "failed", 0, "zhitu"),
        ("empty", "positive", 1, "akshare"),
        ("failed", "empty", None, None),
        ("absent", "empty", None, None),
    ],
)
def test_market_pool_only_retains_confirmed_empty_source(
    monkeypatch, primary_state, fallback_state, count, source
):
    from types import SimpleNamespace
    from cn_stock_mcp.providers.errors import ProviderError

    monkeypatch.setattr(MarketPoolUseCase, "_shared_pool_cache", None)
    uc = MarketPoolUseCase()
    uc.router = _Router()
    calls = []

    def pool_result(name, state):
        def load(**kwargs):
            calls.append((name, kwargs["trade_date"]))
            if state == "failed":
                raise ProviderError("PROVIDER_UNAVAILABLE", "source unavailable", retryable=True)
            if state == "positive":
                return [_Item("600519.SH", price=10)]
            return [] if state == "empty" else None
        return load

    for name, state in (("zhitu", primary_state), ("akshare", fallback_state)):
        monkeypatch.setattr(uc.router.providers[name], "get_market_pool", pool_result(name, state))
    request = SimpleNamespace(pool_type="limit_up", trade_date="2026-05-03", limit=1, provider="zhitu")

    if count is None:
        with pytest.raises(ProviderError) as error:
            uc.execute(request)
        assert error.value.code == "PROVIDER_EMPTY" and error.value.retryable
    else:
        result = uc.execute(request)
        assert result["count"] == result["total_count"] == count
        assert len(result["items"]) == count and result["source"] == source
        assert result["requested_trade_date"] == "2026-05-03" and result["trade_date"] == "2026-04-30"
        assert result["meta"]["calendar"]["adjusted_to_previous_trading_day"]
        assert result["meta"]["attempted"] == ["zhitu", "akshare"]
    assert calls == [("zhitu", "2026-04-30"), ("akshare", "2026-04-30")]


@pytest.mark.parametrize(("raw_streak", "expected"), [
    (0, 0), (8, 8), (2.0, 2), (None, None), (float("nan"), None),
    (-1, None), (1.5, None), (True, None), ("5/3", None),
])
def test_akshare_market_pool_keeps_streak_separate_from_historical_stat(raw_streak, expected):
    from cn_stock_mcp.providers.adapters.akshare_market_adapters import adapt_akshare_market_pool_row

    item = adapt_akshare_market_pool_row({
        "代码": "600001", "名称": "Fixture", "最新价": 12.5, "成交额": 1000,
        "连板数": raw_streak, "涨停统计": "5/3", "所属行业": "Fixture industry",
    }, "limit_up")
    assert item.extra["limit_count"] == expected
    if expected is not None:
        assert type(item.extra["limit_count"]) is int
    assert item.extra["stat"] == "5/3"
    assert (item.symbol, item.price, item.turnover, item.extra["industry"]) == (
        "600001.SH", 12.5, 1000, "Fixture industry"
    )


def test_akshare_market_pool_without_source_streak_does_not_use_historical_stat():
    from cn_stock_mcp.providers.adapters.akshare_market_adapters import adapt_akshare_market_pool_row

    strong = adapt_akshare_market_pool_row({"代码": "600001", "涨停统计": "7/2"}, "strong")
    assert strong.extra["limit_count"] is None and strong.extra["stat"] == "7/2"
    down = adapt_akshare_market_pool_row({"代码": "600001"}, "limit_down")
    assert down.extra["limit_count"] is None and "stat" not in down.extra


@pytest.mark.parametrize(
    "utc_hour,utc_minute,expected",
    [(15, 59, "2026-05-06"), (16, 1, "2026-05-07")],
)
def test_market_pool_omitted_date_uses_shanghai_market_clock(monkeypatch, utc_hour, utc_minute, expected):
    from datetime import datetime, timezone
    from types import SimpleNamespace

    from cn_stock_mcp.app.services import market_session
    from cn_stock_mcp.app.usecases import market_pool

    instant = datetime(2026, 5, 6, utc_hour, utc_minute, tzinfo=timezone.utc)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return instant.astimezone(tz) if tz is not None else instant.replace(tzinfo=None)

    monkeypatch.setattr(market_pool, "datetime", Clock, raising=False)  # old UTC-host behavior
    monkeypatch.setattr(market_session, "datetime", Clock)
    monkeypatch.setattr(MarketPoolUseCase, "_shared_pool_cache", None)
    uc = MarketPoolUseCase()
    uc.router = _Router()

    result = uc.execute(SimpleNamespace(pool_type="limit_up", trade_date=None, limit=1, provider="zhitu"))
    assert result["requested_trade_date"] == result["trade_date"] == expected
    assert uc.router.providers["akshare"].calendar_calls == [{"market": "CN", "date": expected, "recent_limit": 5}]
    assert uc.router.providers["akshare"].pool_calls == [{"pool_type": "limit_up", "trade_date": expected}]


def test_market_pool_composite_caller_normalizes_before_calendar_and_cache(monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(MarketPoolUseCase, "_shared_pool_cache", None)
    uc = MarketPoolUseCase()
    uc.router = _Router()

    def request(day):
        return SimpleNamespace(pool_type="limit_up", trade_date=day, limit=1, provider="zhitu")

    compact = uc.execute(request("20260503"))
    dashed = uc.execute(request("2026-05-03"))
    assert compact == dashed
    assert compact["requested_trade_date"] == "2026-05-03"
    assert compact["trade_date"] == "2026-04-30"
    assert compact["meta"]["calendar"]["adjusted_to_previous_trading_day"] is True
    assert uc.router.providers["akshare"].calendar_calls == [
        {"market": "CN", "date": "2026-05-03", "recent_limit": 5}
    ]
    assert uc.router.providers["akshare"].pool_calls == [{"pool_type": "limit_up", "trade_date": "2026-04-30"}]


def test_market_pool_malformed_composite_date_never_reads_provider(monkeypatch):
    from types import SimpleNamespace

    from cn_stock_mcp.providers.errors import ProviderError

    monkeypatch.setattr(MarketPoolUseCase, "_shared_pool_cache", None)
    uc = MarketPoolUseCase()
    uc.router = _Router()

    with pytest.raises(ProviderError) as failure:
        uc.execute(SimpleNamespace(pool_type="limit_up", trade_date="2026-02-30", limit=1, provider="zhitu"))
    assert failure.value.code == "INVALID_ARGUMENT"
    assert failure.value.retryable is False
    for provider in uc.router.providers.values():
        assert provider.calendar_calls == provider.pool_calls == []
