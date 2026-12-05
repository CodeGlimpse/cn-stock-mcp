from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo


SHANGHAI = ZoneInfo("Asia/Shanghai")
_OPEN_MORNING = time(9, 30)
_CLOSE_MORNING = time(11, 30)
_OPEN_AFTERNOON = time(13, 0)
_CLOSE_AFTERNOON = time(15, 0)


def as_shanghai_time(value: datetime | None = None) -> datetime:
    current = value or datetime.now(SHANGHAI)
    if current.tzinfo is None:
        current = current.replace(tzinfo=SHANGHAI)
    return current.astimezone(SHANGHAI)


def last_completed_reporting_quarter() -> date:
    """Return the previous calendar quarter-end by the Shanghai market day, not publication availability."""
    today = as_shanghai_time().date()
    first_month = (today.month - 1) // 3 * 3 + 1
    return date(today.year, first_month, 1) - timedelta(days=1)


def _session_status(current: datetime, is_trading_day: bool) -> tuple[str, bool]:
    if not is_trading_day:
        return "non_trading_day", False

    current_time = current.timetz().replace(tzinfo=None)
    if current_time < _OPEN_MORNING:
        return "pre_open", False
    if current_time < _CLOSE_MORNING:
        return "morning_session", True
    if current_time < _OPEN_AFTERNOON:
        return "lunch_break", False
    if current_time < _CLOSE_AFTERNOON:
        return "afternoon_session", True
    return "post_close", False


def _calendar_date(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        return None


def build_trading_session_context(
    calendar: Mapping[str, Any],
    *,
    now: datetime | None = None,
    target_date: str | None = None,
) -> dict[str, Any]:
    """Build explicit market-session context without claiming live data freshness."""
    current = as_shanghai_time(now)
    current_date = current.date().isoformat()
    query_date = str(target_date or calendar.get("date") or current_date)
    raw_trading_day = calendar.get("is_trading_day")
    target_is_trading_day = raw_trading_day if isinstance(raw_trading_day, bool) else None
    is_current_date = query_date == current_date

    if target_is_trading_day is None:
        status, is_market_open, is_trading_day = "unknown", None, None
    elif is_current_date:
        status, is_market_open = _session_status(current, target_is_trading_day)
        is_trading_day = target_is_trading_day
    else:
        status = "future" if query_date > current_date else "historical"
        is_market_open = False
        is_trading_day = None

    recent = calendar.get("recent_trading_days")
    recent = recent if isinstance(recent, list) else []
    candidates = [*recent, calendar.get("previous_trading_day")]
    if target_is_trading_day:
        candidates.append(query_date)
    # Earlier provider dates are retained in the raw response, but cannot
    # establish the *latest* date when the requested day is outside coverage.
    known_dates = (
        [day for value in candidates if (day := _calendar_date(value))]
        if target_is_trading_day is not None else []
    )
    time_now = current.timetz().replace(tzinfo=None)
    latest_valid_market_date = max(
        (day for day in known_dates if day < current_date or (day == current_date and time_now >= _OPEN_MORNING)),
        default=None,
    )
    last_completed_trading_date = max(
        (day for day in known_dates if day < current_date or (day == current_date and time_now >= _CLOSE_AFTERNOON)),
        default=None,
    )

    return {
        "schema": "market_session_context_v1",
        "timezone": "Asia/Shanghai",
        "observed_at": current.isoformat(timespec="seconds"),
        "current_date": current_date,
        "query_date": query_date,
        "is_current_date": is_current_date,
        "is_trading_day": is_trading_day,
        "target_is_trading_day": target_is_trading_day,
        "session_status": status,
        "is_market_open": is_market_open,
        "latest_valid_market_date": latest_valid_market_date,
        "last_completed_trading_date": last_completed_trading_date,
        "data_may_be_close_data": status in {"pre_open", "post_close", "non_trading_day", "historical"},
        "session_windows": {
            "morning": {"open": "09:30", "close": "11:30"},
            "afternoon": {"open": "13:00", "close": "15:00"},
        },
    }
