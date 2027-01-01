from __future__ import annotations

from datetime import date


def is_iso_session(value: object) -> bool:
    try:
        return isinstance(value, str) and date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def summarize_reviewed_sessions(items: list[dict]) -> tuple[str | None, dict]:
    """A requested day is not evidence that the reviewed cards share a session."""
    observed: set[str] = set()
    dated_count = 0
    for item in items:
        day = item.get("trade_date")
        if is_iso_session(day):
            observed.add(day)
            dated_count += 1

    dates = sorted(observed)
    if not dates:
        status = "unavailable"
    elif len(dates) > 1:
        status = "mixed"
    elif dated_count != len(items):
        status = "partial"
    else:
        status = "agreed"
    return (dates[0] if status == "agreed" else None), {
        "status": status, "observed_trade_dates": dates, "dated_reviewed_count": dated_count,
    }
