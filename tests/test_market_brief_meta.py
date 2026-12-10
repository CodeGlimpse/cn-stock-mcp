import pytest

from cn_stock_mcp.app.usecases.market_brief import MarketBriefUseCase
from cn_stock_mcp.app.models.quote import Quote


class _Bar:
    def __init__(self, time, close, prev_close=None, open_=None, high=None, low=None, volume=None, turnover=None):
        self.time = time
        self.close = close
        self.prev_close = prev_close
        self.open = open_ if open_ is not None else close
        self.high = high if high is not None else close
        self.low = low if low is not None else close
        self.volume = volume
        self.turnover = turnover


class _Provider:
    def __init__(self, name: str, should_fail: bool, empty_overview: bool = False):
        self.name = name
        self.should_fail = should_fail
        self.empty_overview = empty_overview

    def get_market_overview(self, market):
        from datetime import timezone
        from cn_stock_mcp.app.usecases.market_brief import datetime

        if self.should_fail:
            from cn_stock_mcp.providers.errors import ProviderError

            raise ProviderError("PROVIDER_UNAVAILABLE", "overview failed", retryable=True)
        if self.empty_overview:
            return {"market": market, "indices": []}
        return {
            "market": market,
            "indices": [
                Quote(
                    symbol="000001.SH",
                    name="上证指数",
                    sec_type="index",
                    exchange="SH",
                    board="index",
                    price=101.0,
                    prev_close=100.0,
                    change=1.0,
                    change_percent=1.0,
                    timestamp=datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
                    source=self.name,
                )
            ],
        }

    def get_market_pool(self, pool_type, trade_date):
        if self.should_fail:
            from cn_stock_mcp.providers.errors import ProviderError

            raise ProviderError("PROVIDER_UNAVAILABLE", "pool failed", retryable=True)
        mapping = {
            "limit_up": [{"symbol": f"60000{i}.SH"} for i in range(3)],
            "limit_down": [{"symbol": "600001.SH"}],
            "strong": [{"symbol": f"60001{i}.SH"} for i in range(5)],
        }
        return mapping[pool_type]

    def get_trading_calendar(self, market="CN", date=None, **kwargs):
        return {
            "market": market,
            "date": date,
            "is_trading_day": True,
            "previous_trading_day": "2026-04-30",
            "next_trading_day": "2026-05-06",
            "recent_trading_days": ["2026-04-28", "2026-04-29", "2026-04-30"],
            "source": self.name,
        }

    def get_history(self, symbol, sec_type, interval, start=None, end=None, limit=None, adjust=None):
        if self.should_fail:
            from cn_stock_mcp.providers.errors import ProviderError

            raise ProviderError("PROVIDER_UNAVAILABLE", "history failed", retryable=True)
        close_map = {
            "000001.SH": 101.0,
            "399001.SZ": 99.5,
            "399006.SZ": 103.2,
            "899050.BJ": 98.0,
        }
        close = close_map[symbol]
        return [
            _Bar(time="2026-04-30", close=100.0, prev_close=99.0),
            _Bar(time="2026-05-02", close=close, prev_close=100.0),
        ]


class _Router:
    def __init__(self):
        self.providers = {
            "zhitu": _Provider("zhitu", should_fail=True),
            "akshare": _Provider("akshare", should_fail=False),
        }

    def choose_provider(self, tool_name, **kwargs):
        from cn_stock_mcp.app.services.provider_types import ProviderSelection

        if tool_name in {"market_overview", "stock_history", "market_pool"}:
            return ProviderSelection(primary="zhitu", fallback=["akshare"])
        return ProviderSelection(primary="akshare", fallback=[])

    def get_provider(self, name: str):
        return self.providers[name]


def test_market_brief_response_contains_meta_for_overview_and_pools():
    uc = MarketBriefUseCase()
    uc.router = _Router()

    req = type(
        "Req",
        (),
        {
            "brief_type": "close",
            "market": "CN",
            "trade_date": None,
            "include_pools": True,
            "top_n": 1,
            "provider": "mixed",
        },
    )()

    result = uc.execute(req)

    assert "meta" in result
    assert result["subject_type"] == "market"
    assert result["subject_name"] == "CN"
    assert result["mode"] == "realtime_brief"
    assert result["member_count"] == result["reviewed_count"]
    assert result["meta"]["overview"]["used_fallback"] is True
    assert result["meta"]["overview"]["mode"] == "realtime"
    assert result["meta"]["pools"]["limit_up"]["used_fallback"] is True
    assert result["meta"]["review_envelope_schema"]["schema"] == "review_envelope_v1"
    assert result["meta"]["sentiment_score_schema"]["schema"] == "sentiment_temperature_v1"
    assert result["breadth"]["limit_up_count"] == 3
    assert "stats" in result and "rotation" in result and "continuity" in result and "benchmark_summary" in result
    assert result["sentiment"]["label"] in {"neutral", "warm", "hot", "cool", "cold"}
    assert 0.0 <= result["sentiment"]["normalized_score"] <= 100.0
    assert "leaders" in result
    assert "laggards" in result
    assert result["buckets"]["leaders"][0]["symbol"] == "600000.SH"


def test_market_brief_review_mode_uses_historical_overview_and_builds_ranking():
    uc = MarketBriefUseCase()
    uc.router = _Router()

    req = type(
        "Req",
        (),
        {
            "brief_type": "close",
            "market": "CN",
            "trade_date": "2026-05-02",
            "include_pools": True,
            "top_n": 1,
            "provider": "mixed",
        },
    )()

    result = uc.execute(req)

    assert result["meta"]["review_mode"] is True
    assert result["mode"] == "trade_date_review"
    assert result["meta"]["overview"]["mode"] == "historical"
    assert result["overview"]["source"] == "historical-index-history"
    assert result["trade_date"] == "2026-05-02"
    assert len(result["index_ranking"]) == 4
    assert result["index_ranking"][0]["symbol"] == "399006.SZ"
    assert result["highlights"]["strongest_index"]["symbol"] == "399006.SZ"
    assert result["highlights"]["weakest_index"]["symbol"] == "899050.BJ"
    assert result["sentiment"]["label_zh"]
    assert result["sentiment"]["score_semantics"] == "sentiment_temperature_v1"
    assert result["structure"]["index_count"] == 4
    assert result["structure"]["coverage_ratio"] == 1.0
    assert result["structure"]["covered_index_count"] == result["structure"]["expected_index_count"] == 4
    assert "已取得 4/4 个基准指数" not in result["summary"]


def test_market_brief_rejects_empty_index_overview():
    from cn_stock_mcp.app.services.provider_types import ProviderSelection
    from cn_stock_mcp.providers.errors import ProviderError

    class _EmptyRouter:
        def choose_provider(self, **kwargs):
            return ProviderSelection(primary="akshare", fallback=[])

        def get_provider(self, name):
            return _Provider(name, should_fail=False, empty_overview=True)

    uc = MarketBriefUseCase()
    uc.router = _EmptyRouter()
    req = type(
        "Req",
        (),
        {
            "brief_type": "close",
            "market": "CN",
            "trade_date": None,
            "include_pools": False,
            "top_n": 1,
            "provider": "mixed",
        },
    )()

    try:
        uc.execute(req)
    except ProviderError as exc:
        assert exc.code == "PROVIDER_UNAVAILABLE"
        assert "no index data" in exc.message
    else:
        raise AssertionError("market_brief must reject an empty index overview")


def test_market_brief_without_pools_marks_breadth_unavailable():
    uc = MarketBriefUseCase()
    uc.router = _Router()
    req = type(
        "Req",
        (),
        {"brief_type": "close", "market": "CN", "trade_date": None, "include_pools": False, "top_n": 1, "provider": "mixed"},
    )()

    result = uc.execute(req)

    assert result["breadth"]["limit_up_count"] is None
    assert result["breadth"]["limit_down_count"] is None


def test_market_brief_marks_failed_optional_pool_unknown_not_zero():
    class _PoolFailRouter(_Router):
        def choose_provider(self, tool_name, **kwargs):
            from cn_stock_mcp.app.services.provider_types import ProviderSelection
            if tool_name == "market_overview":
                return ProviderSelection(primary="akshare", fallback=[])
            return ProviderSelection(primary="zhitu", fallback=[])

    uc = MarketBriefUseCase()
    uc.router = _PoolFailRouter()
    req = type(
        "Req",
        (),
        {"brief_type": "close", "market": "CN", "trade_date": None, "include_pools": True, "top_n": 1, "provider": "mixed"},
    )()

    result = uc.execute(req)

    assert result["partial_failure"] is True
    assert result["pools"]["limit_up"]["count"] is None
    assert result["breadth"]["limit_up_count"] is None


def test_historical_brief_does_not_relabel_previous_index_close():
    from cn_stock_mcp.server.schemas import MarketBriefRequest

    class SpottyHistory(_Provider):
        def get_history(self, symbol, *args, **kwargs):
            if symbol == "000001.SH" or (symbol == "399001.SZ" and self.name == "zhitu"):
                return [_Bar("2026-04-30", 99, prev_close=98)]
            return super().get_history(symbol, *args, **kwargs)

    usecase = MarketBriefUseCase()
    usecase.router = _Router()
    usecase.router.providers = {name: SpottyHistory(name, should_fail=False) for name in ("zhitu", "akshare")}
    result = usecase.execute(MarketBriefRequest(trade_date="2026-05-02", include_pools=False))

    assert result["partial_failure"] is True
    quotes = {q.symbol: q for q in result["overview"]["indices"]}
    assert "000001.SH" not in quotes
    assert quotes["399001.SZ"].source == "akshare"
    assert quotes["399001.SZ"].timestamp == "2026-05-02"
    assert any(err.get("symbol") == "000001.SH" and err["error_code"] == "PROVIDER_EMPTY"
               for err in result["errors"])


def test_historical_market_brief_distinguishes_calendar_gap_from_confirmed_closure(monkeypatch):
    import pytest

    from cn_stock_mcp.providers.errors import ProviderError
    from cn_stock_mcp.server.schemas import MarketBriefRequest

    uc = MarketBriefUseCase()
    uc.router = _Router()
    provider = uc.router.get_provider("akshare")
    original = provider.get_trading_calendar
    is_trading_day = None
    history_dates = []
    original_history = provider.get_history

    def calendar(**kwargs):
        return {**original(**kwargs), "is_trading_day": is_trading_day,
                "previous_trading_day": "2026-04-30"}

    def history(*args, **kwargs):
        history_dates.append(kwargs["end"])
        return original_history(*args, **kwargs)

    monkeypatch.setattr(provider, "get_trading_calendar", calendar)
    monkeypatch.setattr(provider, "get_history", history)
    request = MarketBriefRequest(trade_date="2026-05-01", include_pools=False)

    with pytest.raises(ProviderError, match="does not cover 2026-05-01") as exc:
        uc.execute(request)
    assert exc.value.code == "PROVIDER_UNAVAILABLE" and exc.value.retryable
    assert history_dates == []

    is_trading_day = False
    result = uc.execute(request)
    assert result["trade_date"] == "2026-04-30"
    assert result["meta"]["calendar"]["requested_is_trading_day"] is False
    assert result["meta"]["calendar"]["adjusted_to_previous_trading_day"] is True
    assert history_dates and set(history_dates) == {"2026-04-30"}
    assert {quote.timestamp for quote in result["overview"]["indices"]} == {"2026-04-30"}


def test_market_brief_preserves_unknown_and_zero_in_breadth_comparisons(monkeypatch):
    from cn_stock_mcp.providers.errors import ProviderError
    from cn_stock_mcp.server.schemas import MarketBriefRequest

    uc = MarketBriefUseCase()
    uc.router = _Router()
    provider = uc.router.get_provider("akshare")
    up_count, down_count = None, 2

    def get_pool(pool_type, trade_date):
        count = {"limit_up": up_count, "limit_down": down_count, "strong": 0}[pool_type]
        if count is None:
            raise ProviderError("PROVIDER_UNAVAILABLE", "pool unavailable", retryable=True)
        return [{"symbol": f"60000{i}.SH"} for i in range(count)]

    monkeypatch.setattr(provider, "get_market_pool", get_pool)
    # Measured zeros in this fixture come from the primary source, not an
    # AKShare frame that cannot distinguish absence from a zero-member pool.
    monkeypatch.setattr(uc.router.get_provider("zhitu"), "get_market_pool", get_pool)
    request = MarketBriefRequest(include_pools=True)

    for up_count, down_count, ratio, leads in (
        (None, 2, None, None),
        (2, None, None, None),
        (0, 2, 0.0, False),
        (2, 0, None, True),
        (2, 2, 1.0, False),
    ):
        result = uc.execute(request)
        breadth = result["breadth"]
        assert (breadth["limit_up_count"], breadth["limit_down_count"]) == (up_count, down_count)
        assert breadth["limit_up_down_ratio"] == ratio
        assert breadth["limit_up_down_ratio_defined"] is (ratio is not None)
        assert result["highlights"]["limit_up_leads_limit_down"] is leads


def test_undated_market_brief_uses_one_shanghai_day_for_response_and_pool_queries(monkeypatch):
    from datetime import datetime, timezone

    from cn_stock_mcp.app.usecases import market_brief
    from cn_stock_mcp.server.schemas import MarketBriefRequest

    class UTCClock(datetime):
        @classmethod
        def now(cls, tz=None):
            instant = datetime(2026, 5, 5, 16, 1, tzinfo=timezone.utc)
            return instant.replace(tzinfo=None) if tz is None else instant.astimezone(tz)

    monkeypatch.setattr(market_brief, "datetime", UTCClock)
    usecase = MarketBriefUseCase()
    usecase.router = _Router()
    provider = usecase.router.providers["akshare"]
    calls = []
    original = provider.get_market_pool

    def record(pool_type, trade_date):
        calls.append((pool_type, trade_date))
        return original(pool_type, trade_date)

    monkeypatch.setattr(provider, "get_market_pool", record)
    result = usecase.execute(MarketBriefRequest(include_pools=True, top_n=1))
    assert result["mode"] == "realtime_brief"
    assert result["trade_date"] == result["requested_trade_date"] == "2026-05-06"
    assert {item["trade_date"] for item in result["items"]} == {"2026-05-06"}
    assert calls == [(pool, "2026-05-06") for pool in ("limit_up", "limit_down", "strong")]
    assert result["meta"]["calendar"] == {}


def test_historical_brief_requires_usable_target_close_and_falls_back():
    from cn_stock_mcp.server.schemas import MarketBriefRequest

    class CloseEvidence(_Provider):
        def get_history(self, symbol, *args, **kwargs):
            previous = _Bar("2026-04-30", 90)
            if symbol == "000001.SH":
                return [previous, _Bar("2026-05-02", None if self.name == "zhitu" else 0)]
            if symbol == "399001.SZ":
                return [previous, _Bar("2026-05-02", float("inf") if self.name == "zhitu" else 90)]
            if symbol == "399006.SZ":
                return [previous, _Bar("2026-05-02", 90, prev_close=float("nan"))]
            return [previous, _Bar("2026-05-02", 91, prev_close=90)]

    usecase = MarketBriefUseCase()
    usecase.router = _Router()
    usecase.router.providers = {name: CloseEvidence(name, should_fail=False) for name in ("zhitu", "akshare")}
    result = usecase.execute(MarketBriefRequest(trade_date="2026-05-02", include_pools=False))

    quotes = {q.symbol: q for q in result["overview"]["indices"]}
    assert "000001.SH" not in quotes
    assert quotes["399001.SZ"].source == "akshare"
    assert quotes["399001.SZ"].change_percent == 0.0
    assert quotes["399006.SZ"].source == "zhitu"
    assert quotes["399006.SZ"].change_percent == 0.0
    assert result["partial_failure"] is True
    assert any(err.get("symbol") == "000001.SH" and err["error_code"] == "PROVIDER_EMPTY"
               for err in result["errors"])


def test_undated_brief_uses_only_same_day_observed_indices(monkeypatch):
    from datetime import datetime, timezone

    from cn_stock_mcp.app.usecases import market_brief
    from cn_stock_mcp.server.schemas import MarketBriefRequest

    class FixedClock(datetime):
        @classmethod
        def now(cls, tz=None):
            instant = datetime(2025, 11, 25, 2, 0, tzinfo=timezone.utc)
            return instant.replace(tzinfo=None) if tz is None else instant.astimezone(tz)

    monkeypatch.setattr(market_brief, "datetime", FixedClock)
    usecase = MarketBriefUseCase()
    usecase.router = _Router()
    provider = usecase.router.providers["akshare"]

    def mixed(market):
        quote = _Provider("akshare", should_fail=False).get_market_overview(market)["indices"][0]
        timestamps = {
            "000001.SH": "2025-11-25 09:50:00",
            "399001.SZ": "2025-11-24 15:00:00",
            "399006.SZ": None,
            "899050.BJ": "2025-11-25 10:01:00",
        }
        return {"market": market, "indices": [
            quote.model_copy(update={"symbol": symbol, "timestamp": timestamp})
            for symbol, timestamp in timestamps.items()
        ]}

    monkeypatch.setattr(provider, "get_market_overview", mixed)
    result = usecase.execute(MarketBriefRequest(include_pools=False))
    assert [row["symbol"] for row in result["items"]] == ["000001.SH"]
    assert [row.symbol for row in result["overview"]["indices"]] == ["000001.SH"]
    assert result["reviewed_count"] == 1 and result["partial_failure"]
    assert result["structure"]["coverage_ratio"] == 0.25
    assert result["structure"]["covered_index_count"] == 1
    assert result["structure"]["expected_index_count"] == 4
    assert "已取得 1/4 个基准指数" in result["summary"]
    assert result["trade_date"] == "2025-11-25"
    assert result["meta"]["overview"]["excluded_index_timestamps"] == {
        "399001.SZ": "different_shanghai_date", "399006.SZ": "timestamp_unavailable", "899050.BJ": "timestamp_in_future",
    }


def test_market_brief_does_not_label_price_only_index_sample_neutral(monkeypatch):
    from cn_stock_mcp.server.schemas import MarketBriefRequest

    usecase = MarketBriefUseCase()
    usecase.router = _Router()
    provider = usecase.router.providers["akshare"]
    original = provider.get_market_overview

    def price_only(market):
        payload = original(market)
        payload["indices"][0].change_percent = None
        payload["indices"][0].change = None
        payload["indices"][0].prev_close = None
        return payload

    monkeypatch.setattr(provider, "get_market_overview", price_only)
    result = usecase.execute(MarketBriefRequest(include_pools=False))
    assert result["index_ranking"][0]["price"] == 101
    assert result["items"][0]["return"] is None
    assert result["rankings"]["leaders_by_return"] == result["rankings"]["laggards_by_return"] == []
    assert result["stats"]["avg_return"] is None
    assert result["sentiment"]["label"] == result["rotation"]["label"] == "unknown"
    assert result["structure"]["index_change_observed_count"] == 0
    assert result["structure"]["positive_ratio"] is None
    assert result["sentiment"]["score"] is None and result["rotation"]["score"] is None
    assert "情绪 未知" in result["summary"]

    def nonfinite(market):
        payload = price_only(market)
        payload["indices"][0].change_percent = float("nan")
        return payload

    monkeypatch.setattr(provider, "get_market_overview", nonfinite)
    unavailable = usecase.execute(MarketBriefRequest(include_pools=False))
    assert unavailable["structure"]["index_change_observed_count"] == 0
    assert "涨跌幅未知" in unavailable["summary"] and "nan" not in unavailable["summary"]

    # Existing genuinely observed pools still suffice for market signals.
    breadth = usecase.execute(MarketBriefRequest(include_pools=True))
    assert breadth["sentiment"]["score"] is not None and breadth["rotation"]["score"] is not None

    def measured_flat(market):
        payload = original(market)
        payload["indices"][0].change_percent = 0.0
        return payload

    monkeypatch.setattr(provider, "get_market_overview", measured_flat)
    flat = usecase.execute(MarketBriefRequest(include_pools=False))
    assert flat["structure"]["index_change_observed_count"] == 1
    assert flat["stats"]["avg_return"] == flat["structure"]["positive_ratio"] == 0
    assert flat["sentiment"]["label"] == "neutral" and flat["rotation"]["score"] == 0


def test_market_brief_return_rankings_only_include_observed_index_changes(monkeypatch):
    from cn_stock_mcp.server.schemas import MarketBriefRequest

    uc = MarketBriefUseCase()
    uc.router = _Router()
    provider = uc.router.get_provider("akshare")
    closes = {"000001.SH": 102.0, "399001.SZ": 100.0, "399006.SZ": 98.0, "899050.BJ": 94.0}

    def history(symbol, **kwargs):
        observed = _Bar(time="2026-05-06", close=closes[symbol])
        if symbol == "899050.BJ":
            return [observed]
        return [_Bar(time="2026-04-30", close=100.0), observed]

    monkeypatch.setattr(provider, "get_history", history)
    result = uc.execute(MarketBriefRequest(trade_date="2026-05-06", include_pools=False, top_n=4))

    assert not result["partial_failure"]
    assert result["structure"]["coverage_ratio"] == 1.0
    assert result["structure"]["covered_index_count"] == 4
    assert result["structure"]["index_change_observed_count"] == 3
    assert [(card["close"], card["return"]) for card in result["items"] if card["symbol"] == "899050.BJ"] == [(94.0, None)]
    assert [(card["symbol"], card["return"]) for card in result["rankings"]["leaders_by_return"]] == [
        ("000001.SH", 2.0), ("399001.SZ", 0.0), ("399006.SZ", -2.0),
    ]
    assert [(card["symbol"], card["return"]) for card in result["rankings"]["laggards_by_return"]] == [
        ("399006.SZ", -2.0), ("399001.SZ", 0.0), ("000001.SH", 2.0),
    ]


def test_market_brief_benchmark_coverage_does_not_count_duplicate_symbols(monkeypatch):
    from cn_stock_mcp.server.schemas import MarketBriefRequest

    usecase = MarketBriefUseCase()
    usecase.router = _Router()
    provider = usecase.router.get_provider("akshare")
    original = provider.get_market_overview

    def duplicate(market):
        payload = original(market)
        index = payload["indices"][0]
        return {**payload, "indices": [index, index.model_copy()]}

    monkeypatch.setattr(provider, "get_market_overview", duplicate)
    result = usecase.execute(MarketBriefRequest(include_pools=False))
    assert result["structure"]["index_count"] == 2
    assert result["structure"]["coverage_ratio"] == 0.25
    assert result["structure"]["covered_index_count"] == 1
    assert result["partial_failure"]


def test_historical_brief_uses_reported_or_calendar_aligned_previous_close(monkeypatch):
    from types import SimpleNamespace

    import pandas as pd

    from cn_stock_mcp.providers import akshare_provider
    from cn_stock_mcp.server.schemas import MarketBriefRequest

    d2, d1, target = "2026-05-11", "2026-05-12", "2026-05-13"
    snapshots = {
        "000001": [{"日期": d2, "收盘": 100}, {"日期": target, "收盘": 110}],
        "399001": [{"日期": d1, "收盘": 50}, {"日期": target, "收盘": 50}],
        "399006": [{"日期": d1, "收盘": 40}, {"日期": target, "收盘": 44}],
        "899050": [{"日期": target, "收盘": 88, "前收": 80}],
    }
    monkeypatch.setattr(akshare_provider, "ak", SimpleNamespace(
        index_zh_a_hist=lambda symbol, **_: pd.DataFrame(snapshots[symbol]),
    ))
    provider = akshare_provider.AKShareProvider()
    monkeypatch.setattr(provider, "get_trading_calendar", lambda **kwargs: {
        "is_trading_day": True, "date": kwargs["date"], "previous_trading_day": d1,
    })
    usecase = MarketBriefUseCase()
    usecase.router = _Router()
    usecase.router.providers["akshare"] = provider

    result = usecase.execute(MarketBriefRequest(trade_date=target, include_pools=False, top_n=4))
    quotes = {row.symbol: row for row in result["overview"]["indices"]}

    assert quotes["000001.SH"].price == 110
    assert quotes["000001.SH"].timestamp == target
    assert quotes["000001.SH"].prev_close is None
    assert quotes["000001.SH"].change_percent is None
    assert quotes["399001.SZ"].change_percent == 0
    assert quotes["399006.SZ"].change_percent == quotes["899050.BJ"].change_percent == 10
    assert result["structure"]["covered_index_count"] == 4
    assert result["structure"]["index_change_observed_count"] == 3
    assert result["structure"]["advancing_index_count"] == 2
    assert "000001.SH" not in {row["symbol"] for row in result["leaders"]}

    # The historical-bars endpoint retains its legacy preceding-row behavior.
    history = provider.get_history("000001.SH", "index", "1d", start=d1, end=target, limit=2)
    assert len(history) == 1 and history[0].prev_close == 100


def test_brief_deduplicates_only_identical_pool_observations_before_count_and_limit(monkeypatch):
    from cn_stock_mcp.app.models.market_pool import MarketPoolItem
    from cn_stock_mcp.server.schemas import MarketBriefRequest

    a = MarketPoolItem(symbol="600001.SH", name="Fixture A", price=11, extra={"one": 1, "two": 2})
    # Mapping order from the wire is not evidence of a different observation.
    replay = a.model_copy(update={"extra": {"two": 2, "one": 1}})
    b = MarketPoolItem(symbol="600002.SH", name="Fixture B", price=12)
    conflict = a.model_copy(update={"price": 12})
    pools = {
        "limit_up": [a, replay, b],
        "limit_down": [],
        "strong": [a, conflict],
    }
    usecase = MarketBriefUseCase()
    usecase.router = _Router()
    monkeypatch.setattr(
        usecase.router.providers["akshare"], "get_market_pool", lambda pool_type, trade_date: pools[pool_type],
    )

    # The observed zero comes from a source that distinguishes a confirmed
    # empty list from an absent pool. Keep other pools on the fallback lane.
    primary = usecase.router.providers["zhitu"]
    original_pool = primary.get_market_pool

    def get_primary_pool(pool_type, trade_date):
        return [] if pool_type == "limit_down" else original_pool(pool_type, trade_date)

    monkeypatch.setattr(primary, "get_market_pool", get_primary_pool)

    brief = usecase.execute(MarketBriefRequest(trade_date="2026-05-02", include_pools=True, top_n=2))

    assert brief["pools"]["limit_up"]["count"] == 2
    assert brief["pools"]["limit_up"]["top_items"] == [a, b]
    assert brief["pools"]["limit_down"]["count"] == 0 and brief["pools"]["limit_down"]["available"]
    assert brief["breadth"]["limit_up_down_spread"] == 2
    assert brief["pools"]["strong"]["count"] == 2
    assert brief["pools"]["strong"]["top_items"] == [a, conflict]
    assert brief["pools"]["limit_up"]["source"] == "akshare"
    assert len(pools["limit_up"]) == 3


@pytest.mark.parametrize(("target_closes", "fallback_enabled"), [
    ([95.0, 105.0], False),
    ([105.0, 95.0], False),
    ([95.0, 105.0], True),
    ([105.0, 95.0], True),
    ([102.0, 102.0], True),
])
def test_historical_brief_selects_an_unambiguous_target_close(target_closes, fallback_enabled):
    from cn_stock_mcp.app.services.provider_types import ProviderSelection
    from cn_stock_mcp.server.schemas import MarketBriefRequest

    usecase = MarketBriefUseCase()
    usecase.router = _Router()
    primary = usecase.router.get_provider("zhitu")
    primary.should_fail = False
    original = primary.get_history
    usecase.router.choose_provider = lambda *args, **kwargs: ProviderSelection(
        primary="zhitu", fallback=["akshare"] if fallback_enabled else [],
    )

    def history(symbol, *args, **kwargs):
        if symbol != "000001.SH":
            return original(symbol, *args, **kwargs)
        return [
            _Bar("2026-04-30", 100.0),
            *[_Bar("2026-05-02", close, 100.0) for close in target_closes],
        ]

    primary.get_history = history
    data = usecase.execute(MarketBriefRequest(trade_date="2026-05-02", include_pools=False, top_n=4))
    cards = {card["symbol"]: card for card in data["items"]}
    conflict = len(set(target_closes)) > 1
    if conflict and not fallback_enabled:
        assert "000001.SH" not in cards and data["partial_failure"]
        assert data["structure"]["covered_index_count"] == 3
        assert [error["error_code"] for error in data["errors"] if error.get("symbol") == "000001.SH"] == [
            "PROVIDER_BAD_RESPONSE",
        ]
        assert all(
            card["symbol"] != "000001.SH"
            for key in ("leaders_by_return", "laggards_by_return") for card in data["rankings"][key]
        )
    else:
        target = cards["000001.SH"]
        assert not data["partial_failure"] and data["structure"]["covered_index_count"] == 4
        assert (target["close"], target["return"], target["source"]) == (
            (101.0, 1.0, "akshare") if conflict else (102.0, 2.0, "zhitu")
        )
        meta = next(item for item in data["meta"]["overview"]["per_index"] if item["symbol"] == "000001.SH")
        assert meta["attempted"] == (["zhitu", "akshare"] if conflict else ["zhitu"])


@pytest.mark.parametrize(("previous", "declared", "expected_return", "reason"), [
    ([96.0, 104.0], [], None, "conflicting_previous_session_closes"),
    ([104.0, 96.0], [], None, "conflicting_previous_session_closes"),
    ([100.0, 100.0], [], 0.0, None),
    ([96.0, 104.0], [100.0], 0.0, None),
    ([100.0], [96.0, 104.0], None, "conflicting_reported_previous_closes"),
    ([100.0], [104.0, 96.0], None, "conflicting_reported_previous_closes"),
])
def test_historical_brief_keeps_a_known_target_close_when_day_change_evidence_conflicts(
    previous, declared, expected_return, reason,
):
    from cn_stock_mcp.server.schemas import MarketBriefRequest

    usecase = MarketBriefUseCase()
    usecase.router = _Router()
    primary = usecase.router.get_provider("zhitu")
    primary.should_fail = False
    original = primary.get_history

    def history(symbol, *args, **kwargs):
        if symbol != "000001.SH":
            return original(symbol, *args, **kwargs)
        return [
            *[_Bar("2026-04-30", close) for close in previous],
            *[_Bar("2026-05-02", 100.0, price) for price in (declared or [None])],
        ]

    primary.get_history = history
    data = usecase.execute(MarketBriefRequest(trade_date="2026-05-02", include_pools=False, top_n=4))
    card = next(card for card in data["items"] if card["symbol"] == "000001.SH")
    assert card["close"] == 100.0 and card["return"] == expected_return
    meta = next(item for item in data["meta"]["overview"]["per_index"] if item["symbol"] == "000001.SH")
    assert meta["attempted"] == ["zhitu"] and meta.get("day_change_unavailable_reason") == reason
    assert data["structure"]["covered_index_count"] == 4 and not data["partial_failure"]
    assert data["structure"]["index_change_observed_count"] == (3 if reason else 4)
