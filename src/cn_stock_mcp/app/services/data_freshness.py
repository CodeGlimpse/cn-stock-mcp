from __future__ import annotations

from collections import defaultdict, deque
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
_MAX_FUTURE_DATE_SKEW_SECONDS = 86400
DEFAULT_MAX_QUOTE_AGE_SECONDS = 60
MAX_QUOTE_AGE_SECONDS = 604800
VALUATION_SOURCE_QUOTE_SCOPE = "valuation_source_quote_observation"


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
        if (
            len(path) == 4 and path[:2] == ("meta", "section_freshness") and path[-1] == "valuation"
            and mapping.get("scope") == VALUATION_SOURCE_QUOTE_SCOPE
        ):
            # The clock belongs to the quote carrying this valuation, not
            # to the overall snapshot or publication of the fundamentals.
            return []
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


def build_data_freshness(
    data: Any, observed_at: datetime | None = None, *,
    future_timestamp_skew_seconds: int = _MAX_FUTURE_SKEW_SECONDS,
) -> dict[str, Any]:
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
    future_count = 0
    valid_candidates: list[_FreshnessCandidate] = []
    for candidate in candidates:
        max_skew = _MAX_FUTURE_DATE_SKEW_SECONDS if candidate.kind == "date" else future_timestamp_skew_seconds
        if (candidate.parsed - observed).total_seconds() > max_skew:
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


def _align_quote_rows(
    data: Mapping[str, Any], rows: list[Mapping[str, Any]], requested_symbols: Sequence[str],
) -> list[Mapping[str, Any]]:
    """Join returned quote rows to requests, retaining failures and aliases."""
    by_symbol: dict[str, deque[Mapping[str, Any]]] = defaultdict(deque)
    for row in rows:
        if isinstance(symbol := row.get("symbol"), str):
            by_symbol[symbol.upper()].append(row)
    meta = _as_mapping(data.get("meta")) or {}
    resolved = {
        entry["symbol"]: entry["resolved_symbol"]
        for entry in (meta.get("per_symbol") or [])
        if isinstance(entry, Mapping) and isinstance(entry.get("symbol"), str)
        and isinstance(entry.get("resolved_symbol"), str)
    }
    failed = {
        entry["symbol"] for entry in (data.get("errors") or [])
        if isinstance(entry, Mapping) and isinstance(entry.get("symbol"), str)
    }

    aligned = []
    for requested in requested_symbols:
        canonical = resolved.get(requested, requested)
        candidates = by_symbol.get(canonical.upper())
        row = candidates.popleft() if candidates and requested not in failed else None
        aligned.append({
            "symbol": row.get("symbol") if row is not None else canonical,
            "requested_symbol": requested,
            "timestamp": row.get("timestamp") if row is not None else None,
            "present": row is not None,
        })
    return aligned


def build_quote_freshness(
    data: Any,
    observed_at: datetime | None = None,
    *,
    max_quote_age_seconds: int = DEFAULT_MAX_QUOTE_AGE_SECONDS,
    requested_symbols: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Report expected quote coverage separately from the age of available source timestamps."""
    observed = observed_at or datetime.now(timezone.utc)
    mapping = _as_mapping(data) or {}
    raw_rows = mapping.get("items")
    rows = [_as_mapping(item) or {} for item in raw_rows] if (
        isinstance(raw_rows, Sequence) and not isinstance(raw_rows, (str, bytes, bytearray))
    ) else []
    if requested_symbols is not None:
        rows = _align_quote_rows(mapping, rows, requested_symbols)

    per_item = []
    for row in rows:
        present = row.get("present", True) is not False
        observation = build_data_freshness(
            {"timestamp": row.get("timestamp") if present else None},
            observed,
            future_timestamp_skew_seconds=0,
        )
        if observation["status"] != "realtime":
            freshness_state = "unknown"
        elif observation["age_seconds"] > max_quote_age_seconds:
            freshness_state = "stale"
        else:
            freshness_state = "fresh"
        item = {"symbol": row.get("symbol"), **observation, "state": freshness_state, "present": present}
        if "requested_symbol" in row:
            item["requested_symbol"] = row["requested_symbol"]
        per_item.append(item)

    counts = {state: sum(item["state"] == state for item in per_item) for state in ("fresh", "stale", "unknown")}
    returned = sum(item["present"] for item in per_item)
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
        "max_quote_age_seconds": max_quote_age_seconds,
        "counts": counts,
        "availability": {"requested": len(per_item), "returned": returned, "missing": len(per_item) - returned},
        "oldest_as_of": oldest["as_of"] if oldest else None,
        "latest_as_of": latest["as_of"] if latest else None,
        "per_item": per_item,
    }



def build_market_overview_freshness(data: Any, observed_at: datetime | None = None) -> dict[str, Any]:
    """Retain the latest source time; show clock coverage of returned indices only."""
    observed = observed_at or datetime.now(timezone.utc)
    freshness = build_data_freshness(data, observed)
    mapping = _as_mapping(data) or {}
    quote_times = build_quote_freshness({"items": mapping.get("indices")}, observed)
    # The overview has no requested-symbol denominator. Do not report missing
    # quotes or treat a subset of returned indices as the benchmark universe.
    return {
        **freshness,
        **{key: quote_times[key] for key in (
            "coverage", "max_quote_age_seconds", "counts", "oldest_as_of", "latest_as_of", "per_item",
        )},
        "coverage_scope": "returned_indices",
    }


def build_snapshot_freshness(data: Any, observed_at: datetime | None = None) -> dict[str, Any]:
    """Do not promote rejected quote times or unavailable financial shells."""
    mapping = _as_mapping(data) or {}
    meta = _as_mapping(mapping.get("meta")) or {}
    quote_freshness = _as_mapping(meta.get("quote_freshness")) or {}
    rejected = {
        row["symbol"] for row in (quote_freshness.get("per_item") or [])
        if isinstance(row, Mapping) and isinstance(row.get("symbol"), str)
        and "source_time_in_future" in (row.get("warnings") or [])
    }
    coverage = _as_mapping(meta.get("section_coverage")) or {}
    unavailable_financial = {
        symbol for symbol, sections in coverage.items()
        if isinstance(sections, Mapping)
        and isinstance(financial := sections.get("financial"), Mapping)
        and financial.get("present") is False
    }
    if not rejected and not unavailable_financial:
        return build_data_freshness(data, observed_at)

    # Project only the sections whose dates are admissible as evidence.
    # Keep the unmodified responses in the user-visible payload.
    items = []
    for item in (mapping.get("items") or []):
        if isinstance(item, Mapping) and isinstance(symbol := item.get("symbol"), str):
            if symbol in rejected:
                item = {**item, "quote": None}
            if symbol in unavailable_financial:
                item = {**item, "financial": None}
        items.append(item)
    freshness = build_data_freshness({**mapping, "items": items}, observed_at)
    if rejected:
        freshness["warnings"] = sorted({*freshness["warnings"], "source_time_in_future"})
    return freshness
