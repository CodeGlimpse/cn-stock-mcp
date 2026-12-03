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
