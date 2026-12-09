import pytest

from cn_stock_mcp.app.usecases.stock_history import StockHistoryUseCase
from cn_stock_mcp.providers.errors import ProviderError
from cn_stock_mcp.server.schemas import StockHistoryRequest


class _Bar:
    def __init__(self, t: str):
        self.time = t
        self.close = 10.0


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


@pytest.mark.parametrize(("symbol", "sec_type"), [
    ("000001.SZ", "index"),
    ("sZ000001", "index"),
    ("600001.SH", "fund"),
    ("000001.SH", "stock"),
    ("SH510300", "index"),
])
def test_history_rejects_a_known_qualified_security_type_conflict_before_routing(symbol, sec_type):
    usecase = StockHistoryUseCase()

    class NoRoute:
        def choose_provider(self, **kwargs):
            pytest.fail("conflicting security identity must not route to a provider")

    usecase.router = NoRoute()
    with pytest.raises(ProviderError) as error:
        usecase.execute(StockHistoryRequest(symbol=symbol, interval="1d", sec_type=sec_type))
    assert error.value.code == "INVALID_ARGUMENT" and not error.value.retryable


@pytest.mark.parametrize(("symbol", "sec_type", "expected_symbol", "expected_type"), [
    ("000001.SH", "index", "000001.SH", "index"),
    ("SZ000001", "stock", "000001.SZ", "stock"),
    ("510300.SH", "fund", "510300.SH", "fund"),
    ("000001", "index", "000001.SZ", "index"),
    ("987654.BJ", "index", "987654.BJ", "index"),
    ("600001.SH", None, "600001.SH", "stock"),
])
def test_history_preserves_supported_and_explicitly_typed_unclassified_routes(
    symbol, sec_type, expected_symbol, expected_type,
):
    usecase = StockHistoryUseCase()
    usecase.router = _Router()
    seen = []

    def data(**params):
        seen.append((params["symbol"], params["sec_type"]))
        return [_Bar("2026-05-01")]

    usecase.router.providers["zhitu"].get_history = data
    out = usecase.execute(StockHistoryRequest(symbol=symbol, interval="1d", sec_type=sec_type))
    assert seen == [(expected_symbol, expected_type)]
    assert out["symbol"] == expected_symbol and out["sec_type"] == expected_type
    assert out["count"] == 1 and out["source"] == "zhitu"


def test_bounded_minute_stock_history_uses_shanghai_timestamp_before_local_limit():
    import pytest

    from cn_stock_mcp.app.services.provider_types import ProviderSelection
    from cn_stock_mcp.providers.errors import ProviderError
    from cn_stock_mcp.providers.zhitu_provider import ZhituProvider
    from cn_stock_mcp.server.schemas import StockHistoryRequest

    class Source(ZhituProvider):
        def __init__(self):
            self.rows = [
                {"t": "20260507T0930+0800", "c": 10.0},
                {"t": "2026-05-06T20:35:00-05:00", "c": 11.0},
                {"t": "2026-05-07 09:40:00", "c": 12.0, "a": 0, "v": 0},
                {"t": "2026-05-07", "c": 13.0},
                {"t": "2026-05-07T09", "c": 14.0},
                {"t": "2026-05-08 09:35:00", "c": 15.0},
            ]
            self.calls = []

        def _get_json(self, path, params):
            self.calls.append((path, params))
            return self.rows

    source = Source()
    usecase = StockHistoryUseCase()
    usecase.router = type("Router", (), {
        "choose_provider": lambda _self, **kwargs: ProviderSelection(primary="zhitu", fallback=[]),
        "get_provider": lambda _self, name: source,
    })()
    args = {"symbol": "600519.SH", "interval": "5m", "start_date": "20260507", "end_date": "2026-05-07"}
    result = usecase.execute(StockHistoryRequest(**args, limit=1))
    assert result["count"] == 1 and result["items"][0].close == 12
    assert result["items"][0].turnover == result["items"][0].volume == 0
    assert result["meta"]["date_scope"] == {
        "basis": "observed_intraday_bar_timestamp_date",
        "timezone": "Asia/Shanghai",
        "start_date": "2026-05-07",
        "end_date": "2026-05-07",
        "excluded_rows_across_attempts": 3,
    }
    assert source.calls == [("/hs/history/600519.SH/5/n", {"st": "20260507", "et": "20260507", "lt": 1})]

    assert [bar.close for bar in usecase.execute(StockHistoryRequest(**args, limit=3))["items"]] == [10, 11, 12]
    source.rows = source.rows[3:]
    with pytest.raises(ProviderError) as outside:
        usecase.execute(StockHistoryRequest(**args))
    assert outside.value.code == "PROVIDER_BAD_RESPONSE"
    source.rows = []
    with pytest.raises(ProviderError) as empty:
        usecase.execute(StockHistoryRequest(**args))
    assert empty.value.code == "PROVIDER_EMPTY"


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


def test_bounded_daily_history_rejects_leaks_and_falls_back_after_filtering(monkeypatch):
    from types import SimpleNamespace

    from cn_stock_mcp.app.models.bar import Bar
    from cn_stock_mcp.server.schemas import StockHistoryRequest

    use_case = StockHistoryUseCase()
    use_case.router = _Router()
    use_case.resolver = _Resolver()
    calls = []
    fixture = {
        "zhitu": [
            Bar(time="2026-05-04", close=999),
            Bar(time="2026-05-02garbage", close=998),
            Bar(time="2026-05-01T15:59:59Z", close=997),
        ],
        # 16:00 UTC May 1 is Shanghai midnight May 2, exactly on the bound.
        "akshare": [Bar(time="2026-05-01T16:00:00Z", close=10, volume=0)],
    }
    def provider_for(name):
        def load(**kwargs):
            calls.append((name, kwargs["start"], kwargs["end"]))
            return fixture[name]
        return SimpleNamespace(get_history=load)
    monkeypatch.setattr(use_case.router, "get_provider", provider_for)

    request = StockHistoryRequest(symbol="000001.SH", interval="1d",
                                  start_date="20260502", end_date="2026-05-02", limit=20)
    result = use_case.execute(request)
    assert result["source"] == "akshare" and result["meta"]["used_fallback"]
    assert [item.close for item in result["items"]] == [10] and result["items"][0].volume == 0
    assert [name for name, _, _ in calls] == ["zhitu", "akshare"]
    assert result["meta"]["date_scope"]["start_date"] == result["meta"]["date_scope"]["end_date"] == "2026-05-02"

    calls.clear()
    fixture["zhitu"].append(Bar(time="2026-05-02", close=20))
    result = use_case.execute(request)
    assert result["source"] == "zhitu" and [item.close for item in result["items"]] == [20]
    assert fixture["zhitu"][0].close == 999 and [name for name, _, _ in calls] == ["zhitu"]

    request = StockHistoryRequest(symbol="000001.SH", interval="1d", limit=20)
    result = use_case.execute(request)
    assert "date_scope" not in result["meta"] and len(result["items"]) == len(fixture["zhitu"])


def test_bounded_daily_history_rejects_bad_request_dates():
    import pytest

    from cn_stock_mcp.server.schemas import StockHistoryRequest

    for args in ({"start_date": "2026-W20-1"}, {"end_date": "2026-02-30"},
                 {"start_date": "2026-05-05", "end_date": "2026-05-02"}):
        with pytest.raises(ValueError):
            StockHistoryRequest(symbol="600519.SH", interval="1d", **args)


def test_bounded_daily_history_distinguishes_bad_dates_empty_and_provider_error(monkeypatch):
    from types import SimpleNamespace

    import pytest

    from cn_stock_mcp.app.models.bar import Bar
    from cn_stock_mcp.providers.errors import ProviderError
    from cn_stock_mcp.server.schemas import StockHistoryRequest

    use_case = StockHistoryUseCase()
    use_case.router = _Router()
    use_case.resolver = _Resolver()
    rows = {"zhitu": [Bar(time="2026-W18-6T00:00:00+08:00", close=9)], "akshare": []}
    def provider_for(name):
        def load(**_):
            value = rows[name]
            if isinstance(value, Exception):
                raise value
            return value
        return SimpleNamespace(get_history=load)
    monkeypatch.setattr(use_case.router, "get_provider", provider_for)
    request = StockHistoryRequest(symbol="000001.SH", interval="1d", end_date="2026-05-02")

    with pytest.raises(ProviderError) as invalid:
        use_case.execute(request)
    assert invalid.value.code == "PROVIDER_BAD_RESPONSE" and invalid.value.retryable
    rows["zhitu"] = []
    with pytest.raises(ProviderError) as empty:
        use_case.execute(request)
    assert empty.value.code == "PROVIDER_EMPTY"
    rows["akshare"] = ProviderError("PROVIDER_TIMEOUT", "synthetic provider timeout", retryable=True)
    with pytest.raises(ProviderError) as timeout:
        use_case.execute(request)
    assert timeout.value.code == "PROVIDER_TIMEOUT"


def test_stock_history_reports_requested_and_effective_adjustment_separately(monkeypatch):
    from cn_stock_mcp.app.models.bar import Bar
    from cn_stock_mcp.app.services.provider_types import ProviderSelection
    from cn_stock_mcp.server.schemas import StockHistoryRequest

    use_case = StockHistoryUseCase()
    requests = []
    class History:
        def get_history(self, **kwargs):
            requests.append(kwargs)
            return [Bar(time="2026-05-06", close=10)]

    monkeypatch.setattr(use_case.router, "choose_provider", lambda **_: ProviderSelection(primary="zhitu"))
    monkeypatch.setattr(use_case.router, "get_provider", lambda _: History())
    for symbol, interval, requested, applied, reason in [
        ("600519.SH", "5", "qfq", "none", "intraday_unadjusted_only"),
        ("000001.SH", "1d", "hfq", "none", "index_unadjusted_only"),
        ("600519.SH", "1d", "qfq", "qfq", None),
        ("600519.SH", "5m", "none", "none", None),
    ]:
        result = use_case.execute(StockHistoryRequest(symbol=symbol, interval=interval, adjust=requested))
        assert requests[-1]["adjust"] == applied and result["adjust"] == applied
        if reason:
            assert result["meta"]["adjustment"] == {
                "requested": requested, "applied": applied, "status": "downgraded_unadjusted", "reason": reason,
            }
        else:
            assert "adjustment" not in result["meta"]


def test_daily_history_dedupes_identical_sessions_and_retries_conflicting_candles(monkeypatch):
    from types import SimpleNamespace

    from cn_stock_mcp.app.models.bar import Bar
    from cn_stock_mcp.server.schemas import StockHistoryRequest

    use_case = StockHistoryUseCase()
    use_case.router = _Router()
    rows = {
        "zhitu": [
            Bar(time="2026-05-02", close=20, volume=0),
            Bar(time="2026-05-01T16:00:00Z", close=20, volume=0),
            Bar(time="2026-05-03", close=21, volume=2),
        ],
        "akshare": [Bar(time="2026-05-02", close=19, volume=0)],
    }
    calls = []
    def provider(name):
        def load(**_request):
            calls.append(name)
            return rows[name]
        return SimpleNamespace(get_history=load)

    monkeypatch.setattr(use_case.router, "get_provider", provider)
    args = {"symbol": "000001.SZ", "interval": "1d", "start_date": "2026-05-02", "end_date": "2026-05-03"}
    identical = use_case.execute(StockHistoryRequest(**args))
    assert calls == ["zhitu"] and identical["source"] == "zhitu"
    assert [item.close for item in identical["items"]] == [20, 21]
    assert identical["meta"]["duplicate_daily_rows_across_attempts"] == 1

    rows["zhitu"][1] = Bar(time="2026-05-01T16:00:00Z", close=22, volume=0)
    calls.clear()
    fallback = use_case.execute(StockHistoryRequest(**args))
    assert calls == ["zhitu", "akshare"] and fallback["meta"]["used_fallback"]
    assert [item.close for item in fallback["items"]] == [19]
    assert fallback["items"][0].volume == 0
    assert fallback["meta"]["attempts_with_conflicting_daily_bars"] == 1



def test_validation_prev_close_uses_only_distinct_unambiguous_observed_sessions():
    from cn_stock_mcp.app.models.bar import Bar
    from cn_stock_mcp.providers.akshare_provider import AKShareProvider

    bars = [Bar(time="2026-05-01", close=8), Bar(time="2026-05-02", close=10),
            Bar(time="2026-05-02", close=10), Bar(time="2026-05-03", close=11)]
    AKShareProvider._fill_distinct_daily_prev_close(bars)
    assert [bar.prev_close for bar in bars] == [None, 8, 8, 10]

    conflict = [Bar(time="2026-05-01", close=8), Bar(time="2026-05-01", close=9),
                Bar(time="2026-05-02", close=10), Bar(time="2026-05-03", close=11, prev_close=6)]
    AKShareProvider._fill_distinct_daily_prev_close(conflict)
    assert [bar.prev_close for bar in conflict] == [None, None, None, 6]


def test_daily_history_without_observations_tries_fallback_and_is_not_known_empty(monkeypatch):
    from types import SimpleNamespace

    import pytest

    from cn_stock_mcp.app.models.bar import Bar
    from cn_stock_mcp.providers.errors import ProviderError
    from cn_stock_mcp.server.schemas import StockHistoryRequest

    use_case = StockHistoryUseCase()
    use_case.router = _Router()
    rows = {
        "zhitu": [
            Bar(time="2026-05-12", close=float("inf")),
            Bar(time="2026-05-13", prev_close=10),
        ],
        "akshare": [Bar(time="2026-05-13", turnover=0)],
    }
    monkeypatch.setattr(use_case.router, "get_provider", lambda name: SimpleNamespace(
        get_history=lambda **_: rows[name],
    ))
    request = StockHistoryRequest(symbol="600001.SH", interval="1d", limit=1)

    recovered = use_case.execute(request)
    assert recovered["source"] == "akshare" and recovered["meta"]["used_fallback"]
    assert recovered["meta"]["unobserved_daily_rows_across_attempts"] == 2
    assert recovered["items"][0].turnover == 0
    rows["akshare"].clear()
    with pytest.raises(ProviderError) as invalid:
        use_case.execute(request)
    assert invalid.value.code == "PROVIDER_BAD_RESPONSE" and invalid.value.retryable
    rows["zhitu"].clear()
    with pytest.raises(ProviderError) as empty:
        use_case.execute(request)
    assert empty.value.code == "PROVIDER_EMPTY"


def test_daily_history_placeholder_does_not_consume_limit_or_conflict_with_observation(monkeypatch):
    from types import SimpleNamespace

    from cn_stock_mcp.app.models.bar import Bar
    from cn_stock_mcp.server.schemas import StockHistoryRequest

    use_case = StockHistoryUseCase()
    use_case.router = _Router()
    observed = Bar(time="2026-05-12", close=10)
    rows = [Bar(time="2026-05-12"), observed, Bar(time="2026-05-13", prev_close=10)]
    monkeypatch.setattr(use_case.router, "get_provider", lambda name: SimpleNamespace(
        get_history=lambda **_: rows if name == "zhitu" else [],
    ))
    result = use_case.execute(StockHistoryRequest(
        symbol="600001.SH", interval="1d", start_date="2026-05-12", end_date="2026-05-13", limit=1,
    ))
    assert result["source"] == "zhitu" and result["items"] == [observed]
    assert result["meta"]["unobserved_daily_rows_across_attempts"] == 2
    assert result["meta"]["date_scope"]["excluded_rows_across_attempts"] == 0


@pytest.mark.parametrize(("dates", "limit", "expected"), [
    (["2026-05-13", "2026-05-12", "2026-05-11"], 1, ["2026-05-13"]),
    (["2026-05-13", "2026-05-11", "2026-05-12"], 2, ["2026-05-12", "2026-05-13"]),
    (["2026-05-11", "2026-05-12", "2026-05-13"], 2, ["2026-05-12", "2026-05-13"]),
    (["2026-05-13", "unverified", "2026-05-11"], 2, ["unverified", "2026-05-11"]),
    (["2026-05-12T18:00:00Z", "2026-05-12T23:45:00+08:00"], 1, ["2026-05-12T18:00:00Z"]),
    (["2026-05-12T00:00:00+08:00", "2026-05-12", "2026-05-13"], 2,
     ["2026-05-12T00:00:00+08:00", "2026-05-13"]),
])
def test_unbounded_daily_history_chronology_uses_only_received_verifiable_times(dates, limit, expected):
    usecase = StockHistoryUseCase()
    usecase.router = _Router()
    calls = []

    def load(**kwargs):
        calls.append(kwargs)
        return [_Bar(day) for day in dates]

    usecase.router.providers["zhitu"].get_history = load
    response = usecase.execute(StockHistoryRequest(symbol="600001.SH", interval="1d", limit=limit))
    assert [row.time for row in response["items"]] == expected
    assert calls == [{
        "symbol": "600001.SH", "sec_type": "stock", "interval": "1d",
        "start": None, "end": None, "limit": limit, "adjust": "none",
    }]
    assert "date_scope" not in response["meta"]


@pytest.mark.parametrize(("symbol", "sec_type", "interval", "primary", "final", "expected_unit"), [
    ("600001.SH", "stock", "1d", "zhitu", "zhitu", "lots"),
    ("601001.SH", "stock", "1d", "akshare", "akshare", "shares"),
    ("600001.SH", "stock", "1d", "zhitu", "akshare", "shares"),
    ("600001.SH", "stock", "1d", "akshare", "zhitu", "lots"),
    ("000001.SH", "index", "1d", "zhitu", "zhitu", None),
    ("510300.SH", "fund", "1d", "akshare", "akshare", None),
    ("600001.SH", "stock", "5m", "zhitu", "zhitu", None),
    ("600001.SH", "stock", "1w", "akshare", "akshare", None),
    ("688001.SH", "stock", "1d", "akshare", "akshare", None),
    ("000001.SZ", "stock", "1d", "akshare", "akshare", None),
    ("920001.BJ", "stock", "1d", "zhitu", "zhitu", None),
])
def test_history_volume_unit_is_limited_to_known_daily_market_and_successful_provider(
    symbol, sec_type, interval, primary, final, expected_unit,
):
    from cn_stock_mcp.app.models.bar import Bar
    from cn_stock_mcp.app.services.provider_types import ProviderSelection

    tool = StockHistoryUseCase()
    tool.router = _Router()
    tool.router.choose_provider = lambda **_: ProviderSelection(primary=primary, fallback=[final] if primary != final else [])
    tool.router.providers[primary].should_fail = primary != final
    raw = Bar(time="2026-06-01", close=10, volume=0, turnover=15000)
    tool.router.providers[final].get_history = lambda **_: [raw]

    result = tool.execute(StockHistoryRequest(symbol=symbol, sec_type=sec_type, interval=interval, provider=primary))
    assert result["source"] == result["meta"]["final_provider"] == final
    assert result["meta"]["used_fallback"] is (primary != final)
    assert result["items"] == [raw] and result["items"][0].volume == 0 and result["items"][0].turnover == 15000
    if expected_unit is None:
        assert "volume_unit" not in result["meta"]
    else:
        assert result["meta"]["volume_unit"] == expected_unit
