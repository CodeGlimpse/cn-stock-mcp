import pytest

from cn_stock_mcp.app.usecases.event_calendar import EventCalendarUseCase


def _today():
    from datetime import date

    return date(2026, 5, 1)


class _Record:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)

    def model_dump(self):
        return dict(self.__dict__)


class _Profile:
    class _P:
        name = "测试公司"

    def __init__(self):
        self.profile = self._P()
        self.dividends = [_Record(announce_date="2026-05-20", ex_dividend_date="2026-06-01", record_date="2026-06-01", progress="实施")]
        self.unlocks = [_Record(unlock_date="2026-06-01", unlock_amount=100.0, unlock_value=200.0, batch=1, announce_date="2026-05-20")]
        self.quarter_profits = [_Record(period="2026-03-31", revenue=1.0, net_profit=2.0, eps=0.1)]


class _Provider:
    name = "zhitu"

    def get_profile(self, symbol, include=None):
        return _Profile()


class _Router:
    def choose_provider(self, **kwargs):
        from cn_stock_mcp.app.services.provider_types import ProviderSelection

        return ProviderSelection(primary="zhitu", fallback=[])

    def get_provider(self, name):
        return _Provider()


class _Resolver:
    class _Resolved:
        sec_type = "stock"

        def __init__(self, symbol):
            self.symbol = symbol

    def resolve(self, symbol, sec_type):
        return self._Resolved(symbol)


def test_event_calendar_generates_timeline_items():
    uc = EventCalendarUseCase(today_provider=_today)
    uc.router = _Router()
    uc.resolver = _Resolver()

    req = type(
        "Req",
        (),
        {
            "symbols": ["600519.SH"],
            "event_types": ["dividend", "unlock", "profit"],
            "start_date": "2026-01-01",
            "end_date": "2026-12-31",
            "provider": None,
        },
    )()

    result = uc.execute(req)
    assert result["partial_failure"] is False
    assert result["count"] == 3
    assert {i["event_type"] for i in result["items"]} == {"dividend", "unlock", "profit"}


def test_event_calendar_next_event_only_returns_one_future_item():
    uc = EventCalendarUseCase(today_provider=_today)
    uc.router = _Router()
    uc.resolver = _Resolver()

    req = type(
        "Req",
        (),
        {
            "symbols": ["600519.SH"],
            "event_types": ["dividend", "unlock", "profit"],
            "start_date": None,
            "end_date": None,
            "next_event_only": True,
            "provider": None,
        },
    )()

    result = uc.execute(req)
    assert result["partial_failure"] is False
    assert result["count"] == 1
    assert result["meta"]["next_event_only"] is True
    assert result["items"][0]["event_type"] == "unlock"


def test_event_calendar_next_event_priority():
    uc = EventCalendarUseCase(today_provider=_today)
    uc.router = _Router()
    uc.resolver = _Resolver()

    req = type(
        "Req",
        (),
        {
            "symbols": ["600519.SH"],
            "event_types": ["dividend", "unlock", "profit"],
            "start_date": None,
            "end_date": None,
            "next_event_only": True,
            "event_priority": ["dividend", "unlock", "profit"],
            "provider": None,
        },
    )()

    result = uc.execute(req)
    assert result["count"] == 1
    assert result["items"][0]["event_date"] == "2026-06-01"
    assert result["items"][0]["event_type"] == "dividend"


def test_event_calendar_next_event_does_not_treat_profit_period_as_disclosure(monkeypatch):
    from cn_stock_mcp.server.schemas import EventCalendarRequest

    profile = _Profile()
    profile.quarter_profits = [
        _Record(period="2026-05-05", revenue=3, net_profit=2, eps=0),
    ]
    profile.dividends = [
        _Record(announce_date="2026-05-08", ex_dividend_date=None, record_date=None, progress="预案"),
    ]
    monkeypatch.setattr(_Provider, "get_profile", lambda self, symbol, include=None: profile)
    uc = EventCalendarUseCase(today_provider=_today)
    uc.router = _Router()
    uc.resolver = _Resolver()
    req = EventCalendarRequest(symbols=["600519.SH"], next_event_only=True)
    next_event = uc.execute(req)
    assert len(next_event["items"]) == 1 and next_event["items"][0]["event_type"] == "unlock"
    assert next_event["items"][0]["event_date_kind"] == "unlock_date"

    timeline = uc.execute(req.model_copy(update={"next_event_only": False}))
    assert [(item["event_type"], item.get("event_date_kind")) for item in timeline["items"]] == [
        ("profit", "report_period"), ("dividend", "announcement"), ("unlock", "unlock_date"),
    ]
    optional_period = uc.execute(req.model_copy(update={"event_types":["profit"]}))
    assert optional_period["items"] == [] and not optional_period["partial_failure"]


def test_event_calendar_next_dividend_uses_record_date_even_when_ex_date_exists(monkeypatch):
    from cn_stock_mcp.server.schemas import EventCalendarRequest

    detail = _Profile()
    monkeypatch.setattr(_Provider, "get_profile", lambda self, symbol, include=None: detail)
    uc = EventCalendarUseCase(today_provider=_today)
    uc.router = _Router()
    uc.resolver = _Resolver()
    args = {"symbols": ["600519.SH"], "event_types": ["dividend"], "next_event_only": True}
    detail.dividends[0].record_date = "2026-05-31"

    for ex_date, bounds in [
        ("2026-06-01", {}), ("2026-06-01", {"end_date": "2026-05-31"}),
        ("bad", {"start_date":"2026-05-31", "end_date":"2026-05-31"}),
    ]:
        detail.dividends[0].ex_dividend_date = ex_date
        result = uc.execute(EventCalendarRequest(**args, **bounds))
        assert [(item["event_date"], item["event_date_kind"]) for item in result["items"]] == [
            ("2026-05-31", "record_date"),
        ]

    detail.dividends[0].ex_dividend_date = "2026-06-01"
    full = uc.execute(EventCalendarRequest(**{**args, "next_event_only":False}))
    assert [(item["event_date"], item["event_date_kind"]) for item in full["items"]] == [
        ("2026-06-01","ex_dividend_date"),
    ]

    detail.dividends[0].record_date = "2026-06-01"
    same_day = uc.execute(EventCalendarRequest(**args))
    assert [(item["event_date"], item["event_date_kind"]) for item in same_day["items"]] == [
        ("2026-06-01","ex_dividend_date"),
    ]


def test_event_calendar_keeps_available_schedules_when_other_endpoints_fail(monkeypatch):
    from cn_stock_mcp.providers.errors import ProviderError
    from cn_stock_mcp.server.schemas import EventCalendarRequest

    calls = []
    profile = _Profile()

    def get_profile(self, symbol, include):
        calls.extend(include)
        if any(section in include for section in ("profile", "unlocks")):
            raise ProviderError("PROVIDER_TIMEOUT", "untrusted upstream detail", retryable=True)
        return profile

    monkeypatch.setattr(_Provider, "get_profile", get_profile)
    uc = EventCalendarUseCase(today_provider=_today)
    uc.router = _Router()
    req = EventCalendarRequest(symbols=["600519.SH"], event_types=["dividend", "unlock"], next_event_only=True)
    result = uc.execute(req)
    assert calls == ["profile", "dividends", "unlocks"]
    assert result["partial_failure"]
    assert [(row["event_type"], row["name"]) for row in result["items"]] == [("dividend", None)]
    section = result["meta"]["per_symbol"][0]
    assert section["sections"] == {"profile": "error", "dividend": "ok", "unlock": "error"}
    assert section["schedule_coverage"] == "incomplete"
    assert {err["section"] for err in result["errors"]} == {"profile", "unlock"}
    assert all(err["error_code"] == "PROVIDER_TIMEOUT" and err["retryable"] for err in result["errors"])
    assert "untrusted upstream detail" not in str(result)


def test_event_calendar_empty_schedule_is_distinct_from_failed_schedule(monkeypatch):
    from cn_stock_mcp.server.schemas import EventCalendarRequest

    profile = _Profile()
    profile.dividends = []
    monkeypatch.setattr(_Provider, "get_profile", lambda self, symbol, include=None: profile)
    uc = EventCalendarUseCase(today_provider=_today)
    uc.router = _Router()
    result = uc.execute(EventCalendarRequest(symbols=["600519.SH"], event_types=["dividend"], next_event_only=True))
    assert result["items"] == []
    assert not result["partial_failure"]
    assert result["meta"]["per_symbol"][0]["sections"]["dividend"] == "empty"
    assert result["meta"]["per_symbol"][0]["schedule_coverage"] == "complete"


@pytest.mark.parametrize(("ex_date", "record_date", "bounds", "expected"), [
    ("2026-13-01", "2026-05-31", {}, [("2026-05-31", "record_date")]),
    ("invalid", "2026-02-30", {}, [("2026-05-20", "announcement")]),
    ("2026-06-01", "2026-05-31", {}, [("2026-06-01", "ex_dividend_date")]),
    ("2026-06-01", "2026-05-31", {"end_date": "2026-05-31"}, []),
    ("2026-13-01", "2026-05-31", {"end_date": "2026-05-20"}, []),
    (None, "2026-05-31", {}, [("2026-05-31", "record_date")]),
])
def test_full_dividend_timeline_prefers_valid_date_before_applying_window(monkeypatch, ex_date, record_date, bounds, expected):
    from cn_stock_mcp.server.schemas import EventCalendarRequest

    profile = _Profile()
    profile.dividends = [_Record(announce_date="2026-05-20", ex_dividend_date=ex_date,
                                record_date=record_date, progress="实施")]
    monkeypatch.setattr(_Provider, "get_profile", lambda self, symbol, include=None: profile)
    tool = EventCalendarUseCase(today_provider=_today)
    tool.router = _Router()
    tool.resolver = _Resolver()
    result = tool.execute(EventCalendarRequest(symbols=["600519.SH"], event_types=["dividend"], **bounds))
    assert [(row["event_date"], row["event_date_kind"]) for row in result["items"]] == expected
    assert not result["partial_failure"]
    assert result["meta"]["per_symbol"][0]["schedule_coverage"] == "complete"
    for row in result["items"]:
        assert row["payload"]["ex_dividend_date"] == ex_date
        assert row["record_date"] == record_date and row["progress"] == "实施"


def test_event_calendar_reference_day_is_not_outer_source_freshness(monkeypatch):
    from datetime import datetime, timezone

    from cn_stock_mcp.app.services import data_freshness
    from cn_stock_mcp.server.mcp_server import EmptyRequest, MCPServerStub, MCPTool

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2025, 12, 31, 6, 30, tzinfo=timezone.utc)

    monkeypatch.setattr(data_freshness, "datetime", Clock)
    server = MCPServerStub(name="fixture", version="0")
    payload = {
        "items": [{"event_date_kind": "record_date", "event_date": "2026-01-02", "announce_date": "2025-12-28"}],
        "meta": {"as_of_date": "2025-12-31"},
    }
    for name in ("event_calendar", "fixture_other"):
        server.register_tool(MCPTool(
            name=name, description="fixture", input_model=EmptyRequest, handler=lambda _: payload,
        ))

    calendar = server.call_tool("event_calendar", {})
    assert calendar["success"] and calendar["data"] == payload
    f = calendar["meta"]["freshness"]
    assert f["as_of"] is None and f["basis"] == f["status"] == "unknown"
    assert f["observed_at"] == "2025-12-31T06:30:00Z"
    assert "freshness_unknown" in calendar["meta"]["data_quality"]["flags"]
    assert payload["meta"]["as_of_date"] == "2025-12-31"

    other = server.call_tool("fixture_other", {})
    assert other["success"] and other["meta"]["freshness"]["as_of"] == "2025-12-31"
    assert other["meta"]["freshness"]["basis"] == "source_date"

    payload["meta"]["source_timestamp"] = "2025-12-30T14:20:00+08:00"
    explicit = server.call_tool("event_calendar", {})
    assert explicit["success"] and explicit["data"] == payload
    assert explicit["meta"]["freshness"]["as_of"] == "2025-12-30T06:20:00Z"
    assert explicit["meta"]["freshness"]["basis"] == "provider_timestamp"
