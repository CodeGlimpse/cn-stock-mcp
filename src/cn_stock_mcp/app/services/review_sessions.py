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


def summarize_range_samples(items: list[dict]) -> dict:
    # These are the cards actually used by the stats and rankings.
    # Date endpoints do not prove the completeness of interior sessions.
    observed: set[tuple[str, str]] = set()
    dated_count = missing_boundary_count = 0
    for item in items:
        evidence = item.get("daily_session_evidence")
        if not isinstance(evidence, dict):
            continue
        before, after = evidence.get("observed_start_date"), evidence.get("observed_end_date")
        if not is_iso_session(before) or not is_iso_session(after) or before > after:
            continue
        observed.add((before, after))
        dated_count += 1
        if evidence.get("start_observed") is False or evidence.get("end_observed") is False:
            missing_boundary_count += 1
    if not observed:
        status = "unavailable"
    elif len(observed) > 1:
        status = "mixed"
    elif dated_count != len(items):
        status = "partial"
    else:
        status = "agreed"
    return {
        "status": status,
        "sample_card_count": len(items),
        "dated_card_count": dated_count,
        "missing_effective_boundary_count": missing_boundary_count,
        "observed_ranges": [{"start_date": before, "end_date": after} for before, after in sorted(observed)],
    }


def range_sample_warning(evidence: dict) -> str:
    status = evidence["status"]
    if status == "mixed":
        return "实际日线样本区间不一致；统计和排行按各标的实际样本计算，不是同区间比较。"
    if status in {"partial", "unavailable"}:
        return "部分或全部标的的实际日线区间无法核验，不能确认统计和排行按同一区间比较。"
    if evidence["missing_effective_boundary_count"]:
        return "实际日线样本未覆盖全部有效区间边界，指标仅基于返回的日线样本。"
    return ""
