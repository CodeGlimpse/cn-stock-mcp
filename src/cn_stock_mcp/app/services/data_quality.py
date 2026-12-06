from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

from pydantic import BaseModel


DATA_QUALITY_SCHEMA = "data_quality_v1"


def _as_mapping(value: Any) -> Mapping[str, Any] | None:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="python")
    if hasattr(value, "model_dump"):
        return value.model_dump()
    return value if isinstance(value, Mapping) else None


def _meta(data: Any) -> Mapping[str, Any]:
    mapping = _as_mapping(data)
    nested = _as_mapping(mapping.get("meta")) if mapping else None
    return nested or {}


def _has_nested_flag(meta: Mapping[str, Any], key: str) -> bool:
    if bool(meta.get(key)):
        return True
    per_symbol = meta.get("per_symbol")
    if isinstance(per_symbol, Mapping):
        return any(
            bool(item_mapping and item_mapping.get(key))
            for item in per_symbol.values()
            for item_mapping in [_as_mapping(item)]
        )
    if isinstance(per_symbol, Sequence) and not isinstance(per_symbol, (str, bytes, bytearray)):
        return any(
            bool(item_mapping and item_mapping.get(key))
            for item in per_symbol
            for item_mapping in [_as_mapping(item)]
        )
    return False


def _has_empty_result(data: Any, meta: Mapping[str, Any]) -> bool:
    if bool(meta.get("provider_empty_result")):
        return True
    mapping = _as_mapping(data)
    if not mapping:
        return False

    sections = _as_mapping(mapping.get("section_status"))
    if sections:
        # A sectioned tool records only requested sections. Its other
        # arrays are schema placeholders, not empty observations.
        if any(status == "empty" for status in sections.values()):
            return True
        if all(status == "not_applicable" for status in sections.values()):
            return True
        for section, status in sections.items():
            if status != "ok":
                continue
            # Some tools report source sub-sections (e.g. option_list.SSE).
            # A healthy source can still leave an empty displayed sample.
            name = str(section).split(".", 1)[0]
            if _is_empty_named_section(mapping, name):
                return True
        return False

    count = mapping.get("count")
    if count == 0:
        return True
    for key in ("items", "records", "quotes", "results", "rows"):
        value = mapping.get(key)
        if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)) and not value:
            return True
    # Domain tools often expose named sections (summary/detail/rank/history)
    # instead of a generic ``items`` field.  A zero count alongside an empty
    # section is still an explicit empty provider result and must lower the
    # quality score rather than appear as a high-quality success.
    for count_key, count in mapping.items():
        if not (isinstance(count, int) and not isinstance(count, bool) and count == 0):
            continue
        if count_key == "count":
            return True
        if count_key.endswith("_count"):
            if _is_empty_named_section(mapping, count_key[:-6]):
                return True
    return False


def _is_empty_named_section(mapping: Mapping[str, Any], name: str) -> bool:
    count = mapping.get(f"{name}_count")
    rows = mapping.get(name)
    return (
        type(count) is int and count == 0
        and isinstance(rows, Sequence) and not isinstance(rows, (str, bytes, bytearray)) and not rows
    )


_QUALITY_VALUE_KEYS = {
    "price",
    "latest_price",
    "close",
    "open",
    "high",
    "low",
    "value",
    "change",
    "change_percent",
    "change_pct",
    "turnover",
    "volume",
    "market_cap",
    "pe",
    "pb",
    "net_profit",
    "revenue",
}


def _is_missing_value(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str) and value.strip().lower() in {"", "nan", "nat", "none", "null", "-", "--"}:
        return True
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return True
    return False


def _count_empty_records(data: Any) -> int:
    """Count records that expose market-value keys but no usable value."""

    mapping = _as_mapping(data)
    if mapping is None:
        return 0
    count = 0
    for value in mapping.values():
        if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
            for item in value:
                item_mapping = _as_mapping(item)
                if not item_mapping:
                    continue
                candidates = [item_mapping[key] for key in _QUALITY_VALUE_KEYS if key in item_mapping]
                if candidates and all(_is_missing_value(candidate) for candidate in candidates):
                    count += 1
        elif isinstance(value, Mapping):
            count += _count_empty_records(value)
    return count


def _collect_anomalies(value: Any, path: tuple[str, ...] = (), found: list[str] | None = None) -> list[str]:
    found = found if found is not None else []
    if len(found) >= 20:
        return found
    mapping = _as_mapping(value)
    if mapping is not None:
        for key, child in mapping.items():
            _collect_anomalies(child, (*path, str(key)), found)
        return found
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        for index, child in enumerate(value):
            _collect_anomalies(child, (*path, str(index)), found)
        return found
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        found.append(".".join(path))
    elif isinstance(value, str) and value.strip().lower() in {"nan", "inf", "+inf", "-inf", "infinity", "+infinity", "-infinity"}:
        found.append(".".join(path))
    return found


_POSITIVE_VALUE_KEYS = {"price", "latest_price", "close", "open", "high", "low"}
_NON_NEGATIVE_VALUE_KEYS = {"volume", "turnover", "market_cap", "float_market_cap"}


def _collect_semantic_anomalies(value: Any, path: tuple[str, ...] = (), found: list[str] | None = None) -> list[str]:
    """Find a small set of unambiguous market-data contract violations.

    This intentionally avoids judging legitimate negative values such as PE
    or daily price change.  It only flags impossible price/size values and
    high/low inversions so malformed upstream payloads cannot receive a high
    quality label merely because they are non-empty.
    """
    found = found if found is not None else []
    if len(found) >= 20:
        return found
    mapping = _as_mapping(value)
    if mapping is not None:
        numeric_values: dict[str, float] = {}
        for key, child in mapping.items():
            key_text = str(key).lower()
            if isinstance(child, (int, float)) and not isinstance(child, bool) and math.isfinite(float(child)):
                numeric_values[key_text] = float(child)
                if key_text in _POSITIVE_VALUE_KEYS and child <= 0:
                    found.append(".".join((*path, str(key))))
                elif key_text in _NON_NEGATIVE_VALUE_KEYS and child < 0:
                    found.append(".".join((*path, str(key))))
            _collect_semantic_anomalies(child, (*path, str(key)), found)
        low = numeric_values.get("low")
        high = numeric_values.get("high")
        if low is not None and high is not None and low > high and len(found) < 20:
            found.append(".".join((*path, "high_low_order")))
        return found
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        for index, child in enumerate(value):
            _collect_semantic_anomalies(child, (*path, str(index)), found)
    return found


def build_data_quality(data: Any, freshness: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Build explainable data quality metadata, never an investment judgment."""
    mapping = _as_mapping(data) or {}
    meta = _meta(data)
    freshness = freshness or {}

    used_fallback = _has_nested_flag(meta, "used_fallback")
    partial_failure = (
        bool(mapping.get("partial_failure"))
        or bool(meta.get("partial_failure"))
        or bool(mapping.get("errors"))
    )
    stale = bool(meta.get("stale"))
    empty_result = _has_empty_result(data, meta)
    missing_fields = meta.get("missing_fields")
    if not isinstance(missing_fields, list):
        missing_fields = []
    anomalies = _collect_anomalies(data)
    semantic_anomalies = _collect_semantic_anomalies(data)
    empty_record_count = _count_empty_records(data)

    quote_freshness = _as_mapping(meta.get("quote_freshness")) or freshness
    # For quote-only responses, apply the caller's same age policy to the
    # generic age penalty; composite snapshots still have their overall age.
    only_quotes = quote_freshness is freshness or meta.get("requested_sections") == ["quote"]
    age_source = quote_freshness if only_quotes else freshness
    quote_age_limit = age_source.get("max_quote_age_seconds")
    status = age_source.get("status", "unknown")
    age_seconds = age_source.get("age_seconds")
    age_penalty = 0
    aged_data = False
    if isinstance(age_seconds, (int, float)):
        if status == "realtime" and (
            not isinstance(quote_age_limit, int) or age_seconds > quote_age_limit
        ):
            if age_seconds > 1800:
                age_penalty, aged_data = 25, True
            elif age_seconds > 300:
                age_penalty, aged_data = 15, True
            elif age_seconds > 60:
                age_penalty, aged_data = 5, True
        elif status == "dated":
            if age_seconds > 604800:
                age_penalty, aged_data = 20, True
            elif age_seconds > 172800:
                age_penalty, aged_data = 10, True
    quote_counts = quote_freshness.get("counts")
    quote_counts = quote_counts if isinstance(quote_counts, Mapping) else {}
    quote_stale = bool(quote_counts.get("stale"))
    quote_availability = _as_mapping(quote_freshness.get("availability"))
    missing_quote_count = int(quote_availability.get("missing", 0)) if quote_availability is not None else 0
    quote_unknown = int(quote_counts.get("unknown", 0)) > missing_quote_count
    stale = stale or quote_stale
    freshness_unknown = quote_unknown or (
        status == "unknown" and (quote_availability is None or age_source is not quote_freshness)
    )

    penalties = {
        "fallback": 15 if used_fallback else 0,
        "partial_failure": 25 if partial_failure or missing_quote_count else 0,
        "stale": 25 if stale else 0,
        "empty_result": 20 if empty_result else 0,
        # A record with no usable market value is materially different from a
        # merely missing optional field; one such record should leave the
        # result below the ``high`` quality band.
        "empty_records": min(40, empty_record_count * 25),
        "missing_fields": min(25, len(missing_fields) * 5),
        "anomalies": min(20, len(anomalies) * 10),
        "semantic_anomalies": min(30, len(semantic_anomalies) * 15),
        "age": age_penalty,
        "freshness_unknown": 25 if quote_unknown else 5 if freshness_unknown else 0,
    }
    score = max(0, min(100, 100 - sum(penalties.values())))
    label = "high" if score >= 80 else "medium" if score >= 60 else "low"

    flags: list[str] = []
    if used_fallback:
        flags.append("provider_fallback")
    if partial_failure:
        flags.append("partial_failure")
    if meta.get("stale"):
        flags.append("stale_cache")
    if quote_stale:
        flags.append("stale_quotes")
    if missing_quote_count:
        flags.append("missing_quotes")
    if empty_result:
        flags.append("empty_result")
    if empty_record_count:
        flags.append("empty_records")
    if missing_fields:
        flags.append("missing_fields")
    if anomalies:
        flags.append("anomalous_values")
    if semantic_anomalies:
        flags.append("semantic_anomalies")
    if aged_data:
        flags.append("aged_data")
    if freshness_unknown:
        flags.append("freshness_unknown")

    return {
        "schema": DATA_QUALITY_SCHEMA,
        "score": score,
        "label": label,
        "flags": flags,
        "factors": {
            "used_fallback": used_fallback,
            "partial_failure": partial_failure,
            "stale": stale,
            "empty_result": empty_result,
            "missing_field_count": len(missing_fields),
            "missing_quote_count": missing_quote_count,
            "missing_fields": missing_fields,
            "empty_record_count": empty_record_count,
            "anomaly_count": len(anomalies),
            "anomaly_fields": anomalies,
            "semantic_anomaly_count": len(semantic_anomalies),
            "semantic_anomaly_fields": semantic_anomalies,
            "freshness_status": status,
            "age_seconds": age_seconds,
            "age_penalty": age_penalty,
        },
        "note": "Heuristic data quality only; not an investment confidence or recommendation score.",
    }
