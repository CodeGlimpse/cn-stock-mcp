from cn_stock_mcp.app.usecases.trading_calendar import TradingCalendarUseCase


class _Provider:
    def get_trading_calendar(self, **kwargs):
        return {
            "market": "CN",
            "date": "2026-05-01",
            "is_trading_day": False,
            "previous_trading_day": "2026-04-30",
            "next_trading_day": "2026-05-06",
            "recent_trading_days": ["2026-04-28", "2026-04-29", "2026-04-30"],
            "source": "akshare",
        }


class _Router:
    def choose_provider(self, **kwargs):
        from cn_stock_mcp.app.services.provider_types import ProviderSelection

        return ProviderSelection(primary="akshare", fallback=[])

    def get_provider(self, name: str):
        return _Provider()


def test_trading_calendar_response_contains_meta():
    from datetime import datetime

    uc = TradingCalendarUseCase(now_provider=lambda: datetime.fromisoformat("2026-05-01T10:00:00+08:00"))
    uc.router = _Router()

    req = type(
        "Req",
        (),
        {
            "market": "CN",
            "date": "2026-05-01",
            "start_date": None,
            "end_date": None,
            "recent_limit": 3,
            "provider": "akshare",
        },
    )()

    result = uc.execute(req)

    assert result["is_trading_day"] is False
    assert result["source"] == "akshare"
    assert result["meta"]["used_fallback"] is False
    assert result["meta"]["final_provider"] == "akshare"
    assert result["session_context"]["session_status"] == "non_trading_day"
    assert result["session_context"]["data_may_be_close_data"] is True


def _calendar_envelope(monkeypatch, trade_dates, query, now):
    from datetime import datetime

    from cn_stock_mcp.app.services.data_freshness import build_data_freshness
    from cn_stock_mcp.providers.akshare_provider import AKShareProvider
    from cn_stock_mcp.server import mcp_server

    # Freeze clocks and stub data loading, not the provider's bisect or the public response.
    clock = datetime.fromisoformat(now)
    monkeypatch.setattr(AKShareProvider, "_load_trade_dates", lambda _self: trade_dates)
    monkeypatch.setattr(mcp_server, "build_data_freshness", lambda data: build_data_freshness(data, clock))
    uc = TradingCalendarUseCase(now_provider=lambda: clock)
    server = mcp_server.create_server()
    server.tools["trading_calendar"].handler = uc.execute
    return server.call_tool("trading_calendar", {"date": query, "provider": "akshare"})


def test_compact_point_query_uses_same_calendar_and_clock_as_dashed_date(monkeypatch):
    sessions = ["2026-05-08", "2026-05-11", "2026-05-12", "2026-05-13", "2026-05-14"]
    now = "2026-05-12T10:30:00+08:00"
    for date, status, trading_day, previous, following in [
        ("2026-05-07", "unknown", None, None, "2026-05-08"),
        ("2026-05-10", "historical", False, "2026-05-08", "2026-05-11"),
        ("2026-05-12", "morning_session", True, "2026-05-11", "2026-05-13"),
        ("2026-05-13", "future", True, "2026-05-12", "2026-05-14"),
        ("2026-05-15", "unknown", None, "2026-05-14", None),
    ]:
        dashed = _calendar_envelope(monkeypatch, sessions, date, now)["data"]
        compact = _calendar_envelope(monkeypatch, sessions, date.replace("-", ""), now)["data"]
        assert compact == dashed
        assert compact["date"] == compact["session_context"]["query_date"] == date
        assert compact["session_context"]["session_status"] == status
        assert compact["is_trading_day"] is trading_day
        assert compact["previous_trading_day"] == previous
        assert compact["next_trading_day"] == following

    for week_date in ("2026-W20-2", "2026W202"):
        assert _calendar_envelope(monkeypatch, sessions, week_date, now)["data"] == (
            _calendar_envelope(monkeypatch, sessions, "2026-05-12", now)["data"]
        )


def test_exhausted_calendar_does_not_confirm_a_market_closure(monkeypatch):
    result = _calendar_envelope(
        monkeypatch, ["2026-11-30", "2026-12-01"], "2026-12-03", "2026-12-03T10:30:00+08:00",
    )
    assert result["success"] is True
    data = result["data"]
    assert data["is_trading_day"] is None
    assert data["calendar_coverage"] == {
        "first_known_trading_date": "2026-11-30",
        "last_known_trading_date": "2026-12-01",
        "query_covered": False,
    }
    assert data["previous_trading_day"] == "2026-12-01"
    context = data["session_context"]
    assert context["session_status"] == "unknown"
    assert context["target_is_trading_day"] is None
    assert context["is_market_open"] is None
    assert context["latest_valid_market_date"] is None
    assert context["last_completed_trading_date"] is None
    assert result["meta"]["freshness"]["as_of"] == "2026-12-01"


def test_bracketed_nontrading_date_and_last_listed_session_remain_known(monkeypatch):
    # Two listed trading dates bound a gap; no weekday/holiday guess is needed.
    trade_dates = ["2026-12-04", "2026-12-07"]
    weekend = _calendar_envelope(monkeypatch, trade_dates, "2026-12-06", "2026-12-06T10:30:00+08:00")["data"]
    assert weekend["calendar_coverage"]["query_covered"] is True
    assert weekend["is_trading_day"] is False
    assert weekend["session_context"]["session_status"] == "non_trading_day"
    assert weekend["session_context"]["latest_valid_market_date"] == "2026-12-04"

    last = _calendar_envelope(monkeypatch, trade_dates, "2026-12-07", "2026-12-07T10:30:00+08:00")["data"]
    assert last["calendar_coverage"]["query_covered"] is True
    assert last["is_trading_day"] is True
    assert last["session_context"]["session_status"] == "morning_session"
    assert last["next_trading_day"] is None


def test_calendar_before_first_date_and_empty_evidence_are_unknown(monkeypatch):
    for trade_dates in (["2026-12-04", "2026-12-07"], []):
        result = _calendar_envelope(
            monkeypatch, trade_dates, "2026-12-03", "2026-12-03T10:30:00+08:00",
        )
        data = result["data"]
        assert data["calendar_coverage"]["query_covered"] is False
        assert data["is_trading_day"] is None
        assert data["session_context"]["session_status"] == "unknown"
        assert data["previous_trading_day"] is None
        assert result["meta"]["freshness"]["as_of"] is None


def test_point_query_defaults_to_shanghai_date_just_after_local_midnight(monkeypatch):
    from datetime import datetime, timezone

    from cn_stock_mcp.providers import akshare_provider
    from cn_stock_mcp.server.mcp_server import create_server
    from cn_stock_mcp.server.schema_defs import _helpers

    utc_now = datetime.fromisoformat("2026-12-02T16:01:00+00:00")

    class UtcHostDate(_helpers.dt_date):
        @classmethod
        def today(cls):
            return utc_now.date()

    monkeypatch.setattr(_helpers, "dt_date", UtcHostDate)

    class UtcHostClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return utc_now.astimezone(tz or timezone.utc) if tz else utc_now.replace(tzinfo=None)

    monkeypatch.setattr(akshare_provider, "datetime", UtcHostClock)
    monkeypatch.setattr(
        akshare_provider.AKShareProvider, "_load_trade_dates",
        lambda _self: ["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-04"],
    )
    ticks = []
    def clock():
        ticks.append(utc_now)
        return utc_now

    server = create_server()
    server.tools["trading_calendar"].handler = TradingCalendarUseCase(now_provider=clock).execute
    data = server.call_tool("trading_calendar", {"provider": "akshare"})["data"]
    assert data["date"] == "2026-12-03"
    assert data["session_context"]["current_date"] == "2026-12-03"
    assert data["session_context"]["session_status"] == "pre_open"
    assert data["session_context"]["last_completed_trading_date"] == "2026-12-02"
    assert ticks == [utc_now]

    explicit = server.call_tool("trading_calendar", {"date": "2026-12-02", "provider": "akshare"})["data"]
    assert explicit["date"] == "2026-12-02"
    assert explicit["session_context"]["session_status"] == "historical"


def test_calendar_range_does_not_use_point_query_clock(monkeypatch):
    from cn_stock_mcp.providers.akshare_provider import AKShareProvider
    from cn_stock_mcp.server.mcp_server import create_server

    def unused_clock():
        raise AssertionError("range query should not consult the market session clock")

    monkeypatch.setattr(AKShareProvider, "_load_trade_dates", lambda _self: ["2026-12-02", "2026-12-03"])
    server = create_server()
    server.tools["trading_calendar"].handler = TradingCalendarUseCase(now_provider=unused_clock).execute
    result = server.call_tool("trading_calendar", {
        "start_date": "2026-12-02", "end_date": "2026-12-03", "provider": "akshare",
    })
    assert result["success"] is True
    assert result["data"]["items"] == ["2026-12-02", "2026-12-03"]
    assert "session_context" not in result["data"]


def test_calendar_range_reports_observed_window_without_inventing_closures(monkeypatch):
    from cn_stock_mcp.providers.akshare_provider import AKShareProvider
    from cn_stock_mcp.server.mcp_server import create_server

    observations = ["2026-12-04", "2026-12-07"]
    monkeypatch.setattr(AKShareProvider, "_load_trade_dates", lambda _self: observations)
    server = create_server()
    for start, end, status, items, covered_bounds in [
        ("2026-12-05", "2026-12-06", "full", [], ("2026-12-05", "2026-12-06")),
        ("2026-12-04", "2026-12-07", "full", observations, ("2026-12-04", "2026-12-07")),
        ("2026-12-06", "2026-12-09", "partial", ["2026-12-07"], ("2026-12-06", "2026-12-07")),
        ("2026-12-08", "2026-12-09", "none", [], (None, None)),
        ("20261203", "20261205", "partial", ["2026-12-04"], ("2026-12-04", "2026-12-05")),
    ]:
        data = server.call_tool("trading_calendar", {
            "start_date": start, "end_date": end, "provider": "akshare",
        })["data"]
        assert data["start_date"] == start and data["end_date"] == end
        assert data["items"] == items and data["count"] == len(items)
        assert "session_context" not in data
        assert data["calendar_coverage"] == {
            "first_known_trading_date": observations[0], "last_known_trading_date": observations[-1],
            "query_covered": status == "full", "range_status": status,
            "covered_start_date": covered_bounds[0], "covered_end_date": covered_bounds[1],
        }

    observations.clear()
    data = server.call_tool("trading_calendar", {
        "start_date": "2026-12-05", "end_date": "2026-12-06", "provider": "akshare",
    })["data"]
    assert data["count"] == 0 and data["calendar_coverage"] == {
        "first_known_trading_date": None, "last_known_trading_date": None,
        "query_covered": False, "range_status": "none", "covered_start_date": None, "covered_end_date": None,
    }
