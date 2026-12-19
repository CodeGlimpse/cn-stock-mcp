from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

from pydantic import BaseModel


_REALTIME_FIELDS = {"timestamp", "tick_time"}
_DATE_FIELDS = {"as_of", "as_of_date", "trade_date", "report_date"}
_SERIES_CONTAINERS = {
    "bars",
    "data",
    "history",
    "indices",
    "items",
    "latest",
    "points",
    "quotes",
    "records",
    "series",
    "snapshot",
}
_EVENT_CONTAINERS = {"dividends", "unlocks"}
_EXPLICIT_SOURCE_FIELDS = ("source_as_of", "source_timestamp", "source_date")
_SHANGHAI = ZoneInfo("Asia/Shanghai")
_MAX_FUTURE_SKEW_SECONDS = 300
_QUOTE_STALE_AFTER_SECONDS = 60


@dataclass(frozen=True)
class _FreshnessCandidate:
    parsed: datetime
    kind: str


def _as_mapping(value: Any) -> Mapping[str, Any] | None:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="python")
    if hasattr(value, "model_dump"):
        return value.model_dump()
    return value if isinstance(value, Mapping) else None


def _parse_datetime(value: Any) -> tuple[datetime, bool] | None:
    try:
        return _parse_datetime_utc(value)
    except OverflowError:
        # A syntactically valid offset can roll past Python's year bounds.
        # Ignore that provider time rather than losing the rest of the response.
        return None


def _parse_datetime_utc(value: Any) -> tuple[datetime, bool] | None:
    if isinstance(value, datetime):
        parsed = value if value.tzinfo else value.replace(tzinfo=_SHANGHAI)
        return parsed.astimezone(timezone.utc), False
    if isinstance(value, date):
        parsed = datetime(value.year, value.month, value.day, tzinfo=_SHANGHAI)
        return parsed.astimezone(timezone.utc), True
    if not isinstance(value, str):
        return None

    text = value.strip()
    if not text:
        return None
    if len(text) == 8 and text.isdigit():
        text = f"{text[:4]}-{text[4:6]}-{text[6:]}"
    text = text.replace("/", "-")
    try:
        if len(text) == 10:
            parsed_date = date.fromisoformat(text)
            parsed = datetime.combine(parsed_date, datetime.min.time(), tzinfo=_SHANGHAI)
            return parsed.astimezone(timezone.utc), True
        normalized = text[:-1] + "+00:00" if text.endswith("Z") else text
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=_SHANGHAI)
    return parsed.astimezone(timezone.utc), False


def _field_kind(key: str, path: tuple[str, ...]) -> tuple[str, str] | None:
    normalized = key.lower()
    if normalized in _REALTIME_FIELDS:
        return normalized, "timestamp"
    if normalized in _DATE_FIELDS:
        return normalized, "date"
    if normalized == "date" and (
        not path
        or any(part in _SERIES_CONTAINERS for part in path)
    ) and not any(part in _EVENT_CONTAINERS for part in path):
        return normalized, "date"
    if normalized == "time" and any(part in _SERIES_CONTAINERS for part in path):
        return normalized, "timestamp"
    return None


def _collect_candidates(value: Any, path: tuple[str, ...] = ()) -> list[_FreshnessCandidate]:
    mapping = _as_mapping(value)
    if mapping is not None:
        candidates: list[_FreshnessCandidate] = []
        for key, child in mapping.items():
            key_text = str(key)
            kind = _field_kind(key_text, path)
            if kind is not None:
                parsed = _parse_datetime(child)
                if parsed is not None:
                    parsed_value, is_date = parsed
                    candidates.append(
                        _FreshnessCandidate(
                            parsed=parsed_value,
                            kind="date" if is_date else kind[1],
                        )
                    )
            candidates.extend(_collect_candidates(child, (*path, key_text.lower())))
        return candidates
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        candidates = []
        for child in value:
            candidates.extend(_collect_candidates(child, path))
        return candidates
    return []


def _collect_explicit_candidates(data: Any) -> list[_FreshnessCandidate]:
    """Read an optional source-time hint before applying generic heuristics."""
    mapping = _as_mapping(data)
    if mapping is None:
        return []
    meta = _as_mapping(mapping.get("meta"))
    if meta is None:
        return []

    candidates: list[_FreshnessCandidate] = []
    for field in _EXPLICIT_SOURCE_FIELDS:
        parsed = _parse_datetime(meta.get(field))
        if parsed is None:
            continue
        parsed_value, is_date = parsed
        candidates.append(
            _FreshnessCandidate(
                parsed=parsed_value,
                kind="date" if is_date or field == "source_date" else "timestamp",
            )
        )
    return candidates


def _iso_utc(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def build_data_freshness(data: Any, observed_at: datetime | None = None) -> dict[str, Any]:
    """Build non-invasive freshness metadata for a successful tool response.

    ``observed_at`` records when this server finished obtaining the response.
    ``as_of`` is populated only from recognizable source date/time fields; it
    is intentionally left unknown when the payload does not expose one.
    """
    observed = observed_at or datetime.now(timezone.utc)
    if observed.tzinfo is None:
        observed = observed.replace(tzinfo=timezone.utc)
    observed = observed.astimezone(timezone.utc)

    candidates = _collect_explicit_candidates(data) or _collect_candidates(data)
    observed_shanghai_date = observed.astimezone(_SHANGHAI).date()
    future_count = 0
    valid_candidates: list[_FreshnessCandidate] = []
    for candidate in candidates:
        # China-market date-only observations must not be dated after today.
        # Keep the separate, existing clock-skew allowance for exact timestamps.
        if candidate.kind == "date":
            try:
                is_future = candidate.parsed.astimezone(_SHANGHAI).date() > observed_shanghai_date
            except OverflowError:
                # A UTC instant near year 9999 may not fit the Shanghai date.
                is_future = True
        else:
            is_future = (candidate.parsed - observed).total_seconds() > _MAX_FUTURE_SKEW_SECONDS
        if is_future:
            future_count += 1
            continue
        valid_candidates.append(candidate)
    candidates = valid_candidates
    warnings = ["source_time_in_future"] if future_count else []
    realtime = [candidate for candidate in candidates if candidate.kind == "timestamp"]
    dated = [candidate for candidate in candidates if candidate.kind == "date"]
    selected = max(realtime or dated, key=lambda candidate: candidate.parsed, default=None)
    if selected is None:
        return {
            "observed_at": _iso_utc(observed),
            "as_of": None,
            "basis": "unknown",
            "status": "unknown",
            "age_seconds": None,
            "warnings": warnings,
        }

    age_seconds = max(0, int((observed - selected.parsed).total_seconds()))
    return {
        "observed_at": _iso_utc(observed),
        "as_of": (
            _iso_utc(selected.parsed)
            if selected.kind == "timestamp"
            else selected.parsed.astimezone(_SHANGHAI).date().isoformat()
        ),
        "basis": "provider_timestamp" if selected.kind == "timestamp" else "source_date",
        "status": "realtime" if selected.kind == "timestamp" else "dated",
        "age_seconds": age_seconds,
        "warnings": warnings,
    }


def build_quote_freshness(data: Any, observed_at: datetime | None = None) -> dict[str, Any]:
    """Report each returned quote independently; don't use request/calendar timestamps."""
    observed = observed_at or datetime.now(timezone.utc)
    mapping = _as_mapping(data) or {}
    rows = mapping.get("items")
    per_item = []
    if isinstance(rows, Sequence) and not isinstance(rows, (str, bytes, bytearray)):
        for item in rows:
            row = _as_mapping(item) or {}
            observation = build_data_freshness({"timestamp": row.get("timestamp")}, observed)
            if observation["status"] != "realtime":
                freshness_state = "unknown"
            elif observation["age_seconds"] > _QUOTE_STALE_AFTER_SECONDS:
                freshness_state = "stale"
            else:
                freshness_state = "fresh"
            per_item.append({"symbol": row.get("symbol"), **observation, "state": freshness_state})

    counts = {state: sum(item["state"] == state for item in per_item) for state in ("fresh", "stale", "unknown")}
    timed = [item for item in per_item if item["state"] != "unknown"]
    oldest = min(timed, key=lambda item: item["as_of"], default=None)
    latest = max(timed, key=lambda item: item["as_of"], default=None)
    if not timed:
        coverage = "unknown"
    elif counts["unknown"] or (counts["fresh"] and counts["stale"]):
        coverage = "mixed"
    else:
        coverage = "stale" if counts["stale"] else "fresh"

    # Preserve the existing status vocabulary. The age and as_of describe
    # the oldest reliable timestamp so a newer row cannot hide stale quotes.
    representative = oldest or build_data_freshness({}, observed)
    return {
        **{field: representative[field] for field in ("observed_at", "as_of", "basis", "status", "age_seconds")},
        "warnings": sorted({warning for item in per_item for warning in item["warnings"]}),
        "coverage": coverage,
        "counts": counts,
        "oldest_as_of": oldest["as_of"] if oldest else None,
        "latest_as_of": latest["as_of"] if latest else None,
        "per_item": per_item,
    }
