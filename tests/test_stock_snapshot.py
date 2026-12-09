import pytest

from cn_stock_mcp.app.usecases.stock_snapshot import StockSnapshotUseCase
from cn_stock_mcp.server.schemas import StockSnapshotRequest


class _Resolver:
    def resolve(self, symbol, sec_type):
        return type("Resolved", (), {"symbol": symbol, "sec_type": "stock"})()


class _Quotes:
    def execute(self, request):
        return {
            "items": [{"symbol": request.symbols[0], "price": 100.0, "source": "fake"}],
            "errors": [],
        }


class _History:
    def execute(self, request):
        return {"items": [{"time": "2026-08-14", "close": 99.0}], "count": 1, "source": "fake", "meta": {}}


class _Financial:
    def execute(self, request):
        return {"snapshot": {"report_date": "2026-06-30", "net_profit": 10.0}, "history": [], "summary": "ok", "source": "fake"}


class _Profile:
    def execute(self, request):
        return {
            "valuation": {"price": 100.0, "pe": 12.0, "source": "fake"},
            "dividends": [{"announce_date": "2026-04-01"}],
            "unlocks": [],
            "quarter_profits": [{"period": "2026-06-30"}],
            "unlock_risk": {"has_future_unlock": False},
        }


def test_stock_snapshot_composes_bounded_sections():
    uc = StockSnapshotUseCase()
    uc.resolver = _Resolver()
    uc.quote = _Quotes()
    uc.history = _History()
    uc.financial = _Financial()
    uc.profile = _Profile()

    result = uc.execute(StockSnapshotRequest(symbols=["600519.SH"], max_total_timeout_seconds=5))

    assert result["partial_failure"] is False
    assert result["reviewed_count"] == 1
    assert result["items"][0]["quote"]["price"] == 100.0
    assert result["items"][0]["history"]["count"] == 1
    assert result["items"][0]["financial"]["snapshot"]["net_profit"] == 10.0
    assert result["items"][0]["valuation"]["pe"] == 12.0
    assert result["items"][0]["events"]["quarter_profits"]
    assert result["items"][0]["risk"]["risk_tags"] == []
    assert result["meta"]["cancellation"] == "best_effort"
    assert result["meta"]["background_requests_may_continue"] is False
    assert result["meta"]["transaction_support"] is False


def test_stock_snapshot_exposes_section_failure_without_dropping_other_sections():
    class _BrokenFinancial(_Financial):
        def execute(self, request):
            raise RuntimeError("financial unavailable")

    uc = StockSnapshotUseCase()
    uc.resolver = _Resolver()
    uc.quote = _Quotes()
    uc.history = _History()
    uc.financial = _BrokenFinancial()
    uc.profile = _Profile()

    result = uc.execute(StockSnapshotRequest(symbols=["600519.SH"], include=["quote", "financial"], max_total_timeout_seconds=5))

    assert result["partial_failure"] is True
    assert result["items"][0]["quote"]["price"] == 100.0
    assert result["items"][0]["financial"] is None
    assert result["errors"][0]["section"] == "financial"
    assert "600519.SH.financial" in result["meta"]["missing_fields"]


def test_snapshot_keeps_quote_evidence_separate_from_other_sections():
    from datetime import datetime, timezone

    from cn_stock_mcp.server.mcp_server import create_server

    class _MixedQuotes:
        def execute(self, request):
            return {
                "items": [
                    {"symbol": request.symbols[0], "price": 100.0, "source": "akshare",
                     "timestamp": "2000-01-01T06:42:00Z"},
                    {"symbol": request.symbols[1], "price": 10.0, "source": "zhitu", "timestamp": None},
                ],
                "meta": {"per_symbol": [
                    {"symbol": request.symbols[0], "provider_used": "akshare",
                     "selected_primary": "zhitu", "cache_hit": True, "used_fallback": True},
                    {"symbol": request.symbols[1], "provider_used": "zhitu", "used_fallback": False,
                     "missing_fields": ["timestamp", "prev_close"]},
                ]},
            }

    class _CurrentHistory:
        def execute(self, request):
            stamp = datetime.now(timezone.utc).isoformat()
            return {"items": [{"timestamp": stamp, "close": 99.0}], "count": 1, "source": "fake"}

    uc = StockSnapshotUseCase()
    uc.resolver = _Resolver()
    uc.quote = _MixedQuotes()
    uc.history = _CurrentHistory()
    server = create_server()
    server.tools["stock_snapshot"].handler = uc.execute
    a, b = "600519.SH", "000001.SZ"
    result = server.call_tool("stock_snapshot", {"symbols": [a, b], "include": ["quote", "history"]})
    assert result["success"] is True
    meta = result["data"]["meta"]
    assert result["data"]["partial_failure"] is False
    assert meta["quote_freshness"]["coverage"] == "mixed"
    assert meta["quote_freshness"]["counts"] == {"fresh": 0, "stale": 1, "unknown": 1}
    assert meta["section_freshness"][a]["quote"]["state"] == "stale"
    assert meta["section_freshness"][b]["quote"]["state"] == "unknown"
    assert meta["section_freshness"][a]["history"]["age_seconds"] < 60
    assert result["meta"]["freshness"]["age_seconds"] < 60
    assert meta["quote_provenance"][a]["provider_used"] == "akshare"
    assert meta["quote_provenance"][a]["selected_primary"] == "zhitu"
    assert meta["quote_provenance"][a]["cache_hit"] is True
    assert meta["quote_provenance"][a]["used_fallback"] is True
    assert meta["quote_provenance"][b]["missing_fields"] == ["timestamp", "prev_close"]
    assert f"{b}.quote.timestamp" in meta["missing_fields"]
    assert all(flag in result["meta"]["data_quality"]["flags"] for flag in (
        "stale_quotes", "freshness_unknown", "provider_fallback", "missing_fields",
    ))
    assert result["meta"]["data_quality"]["label"] != "high"


def test_missing_quote_counts_as_unknown_without_inventing_provider():
    uc = StockSnapshotUseCase()
    uc.resolver = _Resolver()
    uc.quote = _Quotes()
    a, b = "600519.SH", "000001.SZ"
    result = uc.execute(StockSnapshotRequest(symbols=[a, b], include=["quote"]))
    meta = result["meta"]
    assert result["partial_failure"] is True
    assert meta["quote_freshness"]["counts"] == {"fresh": 0, "stale": 0, "unknown": 2}
    assert meta["quote_freshness"]["availability"] == {"requested": 2, "returned": 1, "missing": 1}
    assert [row["present"] for row in meta["quote_freshness"]["per_item"]] == [True, False]
    assert meta["section_coverage"][b]["quote"] == {"present": False}
    assert meta["section_freshness"][b]["quote"]["state"] == "unknown"
    assert b not in meta["quote_provenance"]


def test_history_only_snapshot_does_not_claim_quote_coverage():
    uc = StockSnapshotUseCase()
    uc.resolver = _Resolver()
    uc.history = _History()
    result = uc.execute(StockSnapshotRequest(symbols=["600519.SH"], include=["history"]))
    assert "quote_freshness" not in result["meta"]
    assert "quote_provenance" not in result["meta"]
    assert "cache_hit" not in result["meta"]
    assert "quote" not in result["meta"]["section_freshness"]["600519.SH"]


def test_snapshot_applies_own_quote_age_window_in_envelope():
    from datetime import datetime, timedelta, timezone

    from cn_stock_mcp.server.mcp_server import create_server

    class _SnapshotQuote:
        def execute(self, request):
            return {"items": [
                {"symbol": request.symbols[0], "price": 100.0, "source": "fake",
                 "timestamp": (datetime.now(timezone.utc) - timedelta(minutes=2)).isoformat()},
            ]}

    uc = StockSnapshotUseCase()
    uc.resolver = _Resolver()
    uc.quote = _SnapshotQuote()
    server = create_server()
    server.tools["stock_snapshot"].handler = uc.execute
    symbol = "600519.SH"
    payload = {"symbols": [symbol], "include": ["quote"]}
    default = server.call_tool("stock_snapshot", payload)
    wider = server.call_tool("stock_snapshot", {**payload, "max_quote_age_seconds": 180})
    assert default["data"]["meta"]["quote_freshness"]["coverage"] == "stale"
    assert wider["data"]["meta"]["quote_freshness"]["max_quote_age_seconds"] == 180
    assert wider["data"]["meta"]["section_freshness"][symbol]["quote"]["state"] == "fresh"
    assert "stale_quotes" not in wider["meta"]["data_quality"]["flags"]
    assert "aged_data" not in wider["meta"]["data_quality"]["flags"]
    invalid = server.call_tool("stock_snapshot", {**payload, "max_quote_age_seconds": 0})
    assert invalid["error"]["error_code"] == "INVALID_ARGUMENT"


def test_snapshot_never_uses_a_future_quote_as_its_current_observation():
    from datetime import datetime, timedelta, timezone

    from cn_stock_mcp.server.mcp_server import create_server

    class _FutureQuote:
        def execute(self, request):
            return {"items": [{
                "symbol": request.symbols[0], "price": 100.0, "source": "fake",
                "timestamp": (datetime.now(timezone.utc) + timedelta(seconds=90)).isoformat(),
            }]}

    uc = StockSnapshotUseCase()
    uc.resolver = _Resolver()
    uc.quote = _FutureQuote()
    server = create_server()
    server.tools["stock_snapshot"].handler = uc.execute
    result = server.call_tool("stock_snapshot", {"symbols": ["600519.SH"], "include": ["quote"]})
    assert result["success"] is True
    quote_freshness = result["data"]["meta"]["quote_freshness"]
    assert quote_freshness["availability"]["returned"] == 1
    assert quote_freshness["coverage"] == "unknown"
    assert quote_freshness["warnings"] == ["source_time_in_future"]
    assert result["meta"]["freshness"]["as_of"] is None
    assert result["meta"]["freshness"]["warnings"] == ["source_time_in_future"]


def test_snapshot_keeps_valid_history_but_never_reuses_rejected_quote_time():
    from datetime import datetime, timezone

    from cn_stock_mcp.app.services.data_freshness import build_snapshot_freshness

    # A quote deemed future at composition time must not become trusted just
    # because the envelope is assembled slightly later.
    raw_quote = {"timestamp": "2026-09-08T06:44:59Z"}
    data = {"items": [{"symbol": "600519.SH", "quote": raw_quote, "history": {
        "items": [{"timestamp": "2026-09-08T06:44:50Z"}],
    }}], "meta": {"quote_freshness": {"per_item": [
        {"symbol": "600519.SH", "warnings": ["source_time_in_future"]},
    ]}}}
    freshness = build_snapshot_freshness(data, datetime(2026, 9, 8, 6, 45, tzinfo=timezone.utc))
    assert freshness["as_of"] == "2026-09-08T06:44:50Z"
    assert freshness["warnings"] == ["source_time_in_future"]
    assert data["items"][0]["quote"] == {"timestamp": "2026-09-08T06:44:59Z"}


def test_snapshot_preserves_prompt_history_when_quote_consumes_entire_budget():
    from threading import Event

    from cn_stock_mcp.server.mcp_server import create_server

    release_quote = Event()

    class SlowQuote:
        def execute(self, request):
            release_quote.wait(timeout=10)
            return {"items": [{"symbol": request.symbols[0], "price": 100.0}]}

    uc = StockSnapshotUseCase()
    uc.resolver = _Resolver()
    uc.quote = SlowQuote()
    uc.history = _History()
    server = create_server()
    server.tools["stock_snapshot"].handler = uc.execute
    try:
        response = server.call_tool("stock_snapshot", {
            "symbols": ["600519.SH"], "include": ["quote", "history"], "max_total_timeout_seconds": 5,
        })
    finally:
        release_quote.set()
    assert response["success"] is True
    data = response["data"]
    assert data["partial_failure"] is True and data["meta"]["timed_out"] is True
    assert data["items"][0]["quote"] is None
    assert data["items"][0]["history"]["count"] == 1
    assert [(error["section"], error["error_code"]) for error in data["errors"]] == [
        ("quote", "PROVIDER_TIMEOUT"),
    ]


def test_snapshot_does_not_turn_an_explicitly_failed_alias_into_a_success(monkeypatch):
    from cn_stock_mcp.app.models.quote import Quote
    from cn_stock_mcp.app.usecases.stock_quote import StockQuoteUseCase
    from cn_stock_mcp.providers.akshare_provider import AKShareProvider
    from cn_stock_mcp.providers.errors import ProviderError
    from cn_stock_mcp.providers.zhitu_provider import ZhituProvider
    from cn_stock_mcp.server.mcp_server import create_server

    calls = []
    def local_quote(self, symbol, sec_type):
        assert self.name == "akshare"
        calls.append(symbol)
        if len(calls) == 1:
            raise ProviderError("PROVIDER_UNAVAILABLE", "synthetic temporary failure", retryable=True)
        return Quote(symbol=symbol, sec_type=sec_type, source=self.name, price=99.0)

    monkeypatch.setenv("ENABLE_PROVIDER_FALLBACK", "false")
    monkeypatch.setattr(StockQuoteUseCase, "_shared_quote_cache", None)
    monkeypatch.setattr(AKShareProvider, "get_quote", local_quote)
    monkeypatch.setattr(ZhituProvider, "get_quote", local_quote)
    server = create_server()
    aliases = ["600519", "600519.SH"]
    result = server.call_tool("stock_snapshot", {
        "symbols": aliases, "include": ["quote"], "provider": "akshare",
    })
    assert calls == ["600519.SH", "600519.SH"]
    assert result["success"] is True
    data = result["data"]
    missing, returned = data["items"]
    assert missing["resolved_symbol"] == returned["resolved_symbol"] == "600519.SH"
    assert missing["quote"] is None
    assert returned["quote"]["price"] == 99.0
    assert data["partial_failure"] is True and data["reviewed_count"] == 1
    assert [error["symbol"] for error in data["errors"]] == ["600519"]
    assert data["errors"][0]["error_code"] == "PROVIDER_UNAVAILABLE"
    assert data["meta"]["quote_freshness"]["availability"] == {"requested": 2, "returned": 1, "missing": 1}
    assert set(data["meta"]["quote_provenance"]) == {"600519.SH"}


def test_snapshot_propagates_only_relevant_profile_failures_without_losing_rows():
    class PartialProfile(_Profile):
        def execute(self, request):
            result = super().execute(request)
            result.update(partial_failure=True, unlock_risk=None, errors=[
                {"section": "profile", "error_code": "PROVIDER_TIMEOUT", "retryable": True,
                 "provider": "zhitu", "message": "untrusted profile detail"},
                {"section": "unlocks", "error_code": "PROVIDER_TIMEOUT", "retryable": True,
                 "provider": "zhitu", "message": "untrusted unlock detail"},
            ])
            return result

    uc = StockSnapshotUseCase()
    uc.profile = PartialProfile()
    sym = "600519.SH"
    combined = uc.execute(StockSnapshotRequest(symbols=[sym], include=["events", "risk", "valuation"]))
    item = combined["items"][0]
    assert combined["partial_failure"] is True
    assert item["events"]["dividends"] == [{"announce_date": "2026-04-01"}]
    assert item["valuation"]["price"] == 100
    assert item["risk"]["risk_tags"] == ["risk_data_unavailable"]
    assert combined["meta"]["section_coverage"][sym]["risk"] == {"present": False, "status": "unavailable"}
    assert f"{sym}.risk" in combined["meta"]["missing_fields"]
    assert combined["errors"] == item["errors"]
    assert {(e["section"], e["profile_section"]) for e in combined["errors"]} == {
        ("events", "unlocks"), ("risk", "unlocks"),
    }
    assert all(e["symbol"] == sym and e["error_code"] == "PROVIDER_TIMEOUT" and e["retryable"]
               for e in combined["errors"])
    assert "untrusted" not in str(combined)

    valuation = uc.execute(StockSnapshotRequest(symbols=[sym], include=["valuation"]))
    assert not valuation["partial_failure"]
    assert valuation["errors"] == []


@pytest.mark.parametrize(("completion_at", "provider_error", "timed_out"), [
    (4.5, False, False),
    (5.0, False, True),
    (5.5, False, True),
    (4.5, True, False),
])
def test_snapshot_checks_quote_completion_not_late_collector_resume(monkeypatch, completion_at, provider_error, timed_out):
    from concurrent.futures import Future
    from types import SimpleNamespace

    from cn_stock_mcp.app.usecases import stock_snapshot

    now = [0.0]
    usecase = StockSnapshotUseCase()

    class Quotes:
        def execute(self, request):
            now[0] = completion_at
            if provider_error:
                return {"items": [], "errors": [{"symbol": request.symbols[0], "error_code": "PROVIDER_UNAVAILABLE"}]}
            return _Quotes().execute(request)

    class Scheduler:
        def __init__(self, **_kwargs):
            pass

        def submit(self, work, *args):
            done = Future()
            done.set_result(work(*args))
            now[0] = 6.0  # The collector resumes with a ready future after the deadline.
            return done

        def shutdown(self, **_kwargs):
            pass

    usecase.quote = Quotes()
    monkeypatch.setattr(stock_snapshot, "ThreadPoolExecutor", Scheduler)
    monkeypatch.setattr(stock_snapshot, "time", SimpleNamespace(monotonic=lambda: now[0], perf_counter=lambda: now[0]))
    result = usecase.execute(StockSnapshotRequest(symbols=["600519.SH"], include=["quote"], max_total_timeout_seconds=5))

    assert result["meta"]["timed_out"] is timed_out
    assert result["meta"]["latency_ms"] == 6000
    assert (result["items"][0]["quote"] is None) is (timed_out or provider_error)
    expected = ["PROVIDER_TIMEOUT"] if timed_out else (["PROVIDER_UNAVAILABLE"] if provider_error else [])
    assert [error["error_code"] for error in result["errors"]] == expected


def test_snapshot_timeout_retains_preceding_same_symbol_sections_and_skips_later_group(monkeypatch):
    from threading import Event

    release = Event()
    stopped = Event()
    started = []
    profile_calls = []
    uc = StockSnapshotUseCase()
    uc.history = _History()

    class SlowFinancial:
        def execute(self, request):
            started.append(request.symbol)
            release.wait(timeout=5)
            return _Financial().execute(request)

    class Profile(_Profile):
        def execute(self, request):
            profile_calls.append(request.symbol)
            return super().execute(request)

    uc.financial = SlowFinancial()
    uc.profile = Profile()
    original = uc._load_symbol_sections

    def observed_worker(*args, **kwargs):
        try:
            return original(*args, **kwargs)
        finally:
            stopped.set()

    monkeypatch.setattr(uc, "_load_symbol_sections", observed_worker)
    request = StockSnapshotRequest(symbols=["600519.SH"], include=["history", "financial", "valuation"])
    # Shorten just this in-process budget; the wire schema retains its floor.
    request = request.model_copy(update={"max_total_timeout_seconds": 0.5})
    try:
        result = uc.execute(request)
        assert started == ["600519.SH"] and not stopped.is_set()
        item = result["items"][0]
        assert item["history"]["count"] == 1
        assert item["financial"] is None and item["valuation"] is None
        assert result["meta"]["timed_out"] and result["meta"]["background_requests_may_continue"]
        assert result["partial_failure"] and result["errors"][0]["error_code"] == "PROVIDER_TIMEOUT"
        assert result["errors"][0]["pending_sections"] == ["financial", "valuation"]
    finally:
        release.set()
        assert stopped.wait(timeout=5)
    assert profile_calls == []
    assert item["financial"] is None and item["valuation"] is None
    assert item["history"]["count"] == 1


def test_snapshot_does_not_publish_history_completed_after_shared_deadline(monkeypatch):
    from threading import Event

    release = Event()
    stopped = Event()
    started = Event()
    calls = []
    uc = StockSnapshotUseCase()

    class LateHistory(_History):
        def execute(self, request):
            calls.append("history")
            started.set()
            release.wait(timeout=5)
            return super().execute(request)

    class Financial(_Financial):
        def execute(self, request):
            calls.append("financial")
            return super().execute(request)

    uc.history = LateHistory()
    uc.financial = Financial()
    original = uc._load_symbol_sections

    def observed_worker(*args, **kwargs):
        try:
            return original(*args, **kwargs)
        finally:
            stopped.set()

    monkeypatch.setattr(uc, "_load_symbol_sections", observed_worker)
    request = StockSnapshotRequest(symbols=["600519.SH"], include=["history", "financial"])
    request = request.model_copy(update={"max_total_timeout_seconds": 0.5})
    try:
        result = uc.execute(request)
        assert started.is_set() and not stopped.is_set()
        assert result["meta"]["timed_out"]
    finally:
        release.set()
        assert stopped.wait(timeout=5)
    assert calls == ["history"]
    assert result["items"][0]["history"] is None and result["items"][0]["financial"] is None
    assert result["errors"][0]["pending_sections"] == ["financial", "history"]


def test_snapshot_requires_observed_financial_metrics():
    class Shells:
        def execute(self, request):
            values = {"000001.SZ": None, "000002.SZ": 0.0, "000003.SZ": None}
            return {
                "snapshot": {"report_date": "2025-09-30", "net_profit": values[request.symbol]},
                "history": ([{"report_date": "2025-06-30", "net_profit": -5.0}]
                            if request.symbol == "000003.SZ" else []),
                "summary": "report from provider", "source": "akshare",
            }

    uc = StockSnapshotUseCase()
    uc.resolver = _Resolver()
    uc.financial = Shells()
    result = uc.execute(StockSnapshotRequest(
        symbols=["000001.SZ", "000002.SZ", "000003.SZ"], include=["financial"],
    ))

    assert result["reviewed_count"] == 2 and result["partial_failure"]
    shell, zero, older = result["items"]
    assert shell["resolved_symbol"] == "000001.SZ"
    assert shell["financial"]["snapshot"]["report_date"] == "2025-09-30"
    assert shell["financial"]["snapshot"]["net_profit"] is None
    assert shell["errors"][0]["error_code"] == "EMPTY_RESULT"
    assert shell["errors"][0]["reported_period"] == "2025-09-30"
    assert result["meta"]["section_coverage"]["000001.SZ"]["financial"] == {"present": False}
    assert result["meta"]["section_freshness"]["000001.SZ"]["financial"]["as_of"] is None
    assert zero["financial"]["snapshot"]["net_profit"] == 0
    assert older["financial"]["history"][0]["net_profit"] == -5
    assert not zero["errors"] and not older["errors"]


def test_snapshot_requests_only_profile_inputs_used_by_selected_sections():
    calls = []

    class Profile(_Profile):
        def execute(self, request):
            calls.append(request.include)
            return super().execute(request)

    usecase = StockSnapshotUseCase()
    usecase.resolver = _Resolver()
    usecase.profile = Profile()
    for sections, expected in (
        (["risk"], ["unlocks"]),
        (["events", "risk"], ["dividends", "unlocks", "profits"]),
        (["valuation"], ["valuation"]),
        (["valuation", "events", "risk"], ["valuation", "dividends", "unlocks", "profits"]),
    ):
        result = usecase.execute(StockSnapshotRequest(symbols=["600519.SH"], include=sections))
        assert not result["partial_failure"]
        assert all(result["items"][0][section] is not None for section in sections)
        assert calls[-1] == expected
    assert len(calls) == 4


def test_snapshot_rejects_recognized_nonstocks_before_section_dispatch():
    calls = []

    class Profile:
        def execute(self, request):
            calls.append(request.symbol)
            return {"dividends": [{"dividend_per_10": 12}], "unlocks": [], "quarter_profits": []}

    usecase = StockSnapshotUseCase()
    usecase.profile = Profile()
    result = usecase.execute(StockSnapshotRequest(
        symbols=["000001.SH", "SH510300", "000001"], include=["events", "risk"],
    ))
    assert calls == ["000001.SZ"]
    assert result["reviewed_count"] == 1 and result["partial_failure"] is True
    wrong_index, wrong_fund, stock = result["items"]
    for wrong in (wrong_index, wrong_fund):
        assert wrong["resolved_symbol"] is None
        assert wrong["events"] is None and wrong["risk"] is None
        assert wrong["errors"][0]["error_code"] == "INVALID_ARGUMENT"
        assert wrong["errors"][0]["section"] == "resolve" and not wrong["errors"][0]["retryable"]
        assert not any(v["present"] for v in result["meta"]["section_coverage"][wrong["symbol"]].values())
    assert stock["resolved_symbol"] == "000001.SZ" and stock["events"]["dividends"]
    assert not stock["errors"]


def test_snapshot_reports_unverified_unlock_schedule_without_suppressing_known_future():
    class Profile:
        def __init__(self, assessment):
            self.assessment = assessment

        def execute(self, request):
            assert request.include == ["unlocks"]
            return {"unlock_risk": self.assessment}

    usecase = StockSnapshotUseCase()
    for observed_future, expected_tags in (
        (None, ["unlock_schedule_uncertain"]),
        (True, ["future_unlock", "unlock_schedule_uncertain"]),
    ):
        assessment = {"has_future_unlock": observed_future, "unknown_unlock_date_count": 1}
        usecase.profile = Profile(assessment)
        result = usecase.execute(StockSnapshotRequest(symbols=["000001.SZ"], include=["risk"]))
        assert not result["partial_failure"]
        assert result["items"][0]["risk"] == {"unlock_risk": assessment, "risk_tags": expected_tags}
        assert result["meta"]["section_coverage"]["000001.SZ"]["risk"] == {"present": True, "status": "reported"}


@pytest.mark.parametrize("include", [["risk"], ["events", "risk"]])
def test_snapshot_risk_preserves_a_confirmed_empty_unlock_listing(include):
    class Profile(_Profile):
        def execute(self, request):
            result = super().execute(request)
            result.update(unlocks=[], unlock_risk=None, meta={"sections": {"unlocks": "ok"}})
            return result

    symbol = "000001.SZ"
    usecase = StockSnapshotUseCase()
    usecase.profile = Profile()
    result = usecase.execute(StockSnapshotRequest(symbols=[symbol], include=include))
    assert result["items"][0]["risk"] == {
        "unlock_risk": None, "risk_tags": ["unlock_listing_confirmed_empty"],
    }
    assert result["meta"]["section_coverage"][symbol]["risk"] == {"present": True, "status": "confirmed_empty"}
    assert f"{symbol}.risk" not in result["meta"]["missing_fields"]
    assert not result["partial_failure"]
    if "events" in include:
        assert result["meta"]["section_coverage"][symbol]["events"]["inputs"]["unlocks"] == "confirmed_empty"


def test_snapshot_event_coverage_distinguishes_failed_and_confirmed_empty_inputs():
    class Profile(_Profile):
        def __init__(self, event_rows, failed):
            self.event_rows = event_rows
            self.failed = failed

        def execute(self, request):
            result = super().execute(request)
            result.update(self.event_rows, errors=[
                {"section": section, "error_code": "PROVIDER_UNAVAILABLE", "retryable": True, "provider": "zhitu"}
                for section in self.failed
            ])
            return result

    symbol = "600519.SH"
    uc = StockSnapshotUseCase()
    request = StockSnapshotRequest(symbols=[symbol], include=["events", "valuation"])
    empty = {"dividends": [], "unlocks": [], "quarter_profits": []}
    unavailable = {"dividends": "unavailable", "unlocks": "unavailable", "quarter_profits": "unavailable"}
    cases = [
        (empty, ("dividends", "unlocks", "profits"), "unavailable", unavailable),
        (empty, ("unlocks", "profits"), "partial", {**unavailable, "dividends": "confirmed_empty"}),
        (empty, (), "complete", dict.fromkeys(empty, "confirmed_empty")),
        (
            {**empty, "quarter_profits": [{"period": "2026-06-30", "net_profit": 0}]}, ("dividends",), "partial",
            {"dividends": "unavailable", "unlocks": "confirmed_empty", "quarter_profits": "reported"},
        ),
    ]
    for rows, failed, status, inputs in cases:
        uc.profile = Profile(rows, failed)
        result = uc.execute(request)
        assert result["items"][0]["events"] == rows
        assert result["items"][0]["valuation"]["price"] == 100.0
        assert result["meta"]["section_coverage"][symbol]["events"] == {
            "present": status != "unavailable", "status": status, "inputs": inputs,
        }
        assert (f"{symbol}.events" in result["meta"]["missing_fields"]) == (status == "unavailable")
        assert [error["profile_section"] for error in result["errors"]] == list(failed)
        assert all(error["provider"] == "zhitu" and error["retryable"] for error in result["errors"])
