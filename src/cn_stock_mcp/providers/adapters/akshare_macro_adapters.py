from __future__ import annotations

import re
from datetime import date, datetime
from zoneinfo import ZoneInfo

from cn_stock_mcp.app.models.macro import (
    MacroCalendarItem,
    MacroDataFormat,
    MacroDataPoint,
    MacroEntry,
    MacroOverviewItem,
)


def _to_float(value) -> float | None:
    if value is None or value == "" or value is False:
        return None
    try:
        f = float(value)
        import math
        if math.isnan(f) or math.isinf(f):
            return None
        return f
    except (TypeError, ValueError):
        return None


def _compute_surprise(actual: float | None, forecast: float | None) -> str | None:
    if actual is None or forecast is None:
        return None
    if actual > forecast:
        return "beat"
    elif actual < forecast:
        return "miss"
    return "in_line"


# ── Format A: [商品, 日期, 今值, 预测值, 前值] ──────────────────

def normalize_format_a(df, entry: MacroEntry) -> list[MacroDataPoint]:
    rows = df.to_dict("records")
    points: list[MacroDataPoint] = []
    for row in rows:
        date_val = str(row.get("日期", ""))[:10]
        actual = _to_float(row.get("今值"))
        forecast = _to_float(row.get("预测值"))
        previous = _to_float(row.get("前值"))
        points.append(MacroDataPoint(
            date=date_val,
            actual=actual,
            forecast=forecast,
            previous=previous,
            surprise=_compute_surprise(actual, forecast),
        ))
    return points


# ── Format A2: [时间, 发布日期, 现值, 前值] ──────────────────────

def normalize_format_a2(df, entry: MacroEntry) -> list[MacroDataPoint]:
    rows = df.to_dict("records")
    points: list[MacroDataPoint] = []
    for row in rows:
        # AKShare sorts this payload by reporting period, not publication
        # date. A period label cannot stand in for a missing publication date.
        try:
            date_val = date.fromisoformat(str(row.get("发布日期", ""))[:10]).isoformat()
        except ValueError:
            continue
        actual = _to_float(row.get("现值"))
        previous = _to_float(row.get("前值"))
        points.append(MacroDataPoint(
            date=date_val,
            actual=actual,
            forecast=None,
            previous=previous,
            surprise=None,
        ))
    return sorted(points, key=lambda point: point.date)


# ── Format B: Wide monthly or announcement tables ──────────────────

_FORMAT_B_MONTH = re.compile(r"([0-9]{4})(?:-([0-9]{2})|年([0-9]{1,2})月份?)")


def _format_b_day(value: str) -> date | None:
    try:
        if len(value) == 10:
            day = date.fromisoformat(value)
        elif value[10:11] in {" ", "T"}:
            day = datetime.fromisoformat(value).date()
        else:
            return None
    except ValueError:
        return None
    return day if day.isoformat() == value[:10] else None


def format_b_period_key(value: str, entry: MacroEntry) -> tuple[int, int, int] | None:
    if entry.b_date_col == "月份":
        match = _FORMAT_B_MONTH.fullmatch(value)
        if match:
            year, month = int(match[1]), int(match[2] or match[3])
            if 1 <= year <= 9999 and 1 <= month <= 12:
                return year, month, 0  # Month precision, no inferred day.
        return None

    day = _format_b_day(value)
    return (day.year, day.month, day.day) if day is not None else None


def normalize_format_b(df, entry: MacroEntry) -> list[MacroDataPoint]:
    date_col = entry.b_date_col
    value_col = entry.b_value_col
    if not date_col or not value_col:
        return []

    rows = df.to_dict("records")
    points: list[MacroDataPoint] = []
    for row in rows:
        date_val = str(row.get(date_col, ""))
        if date_col != "月份" and (day := _format_b_day(date_val)) is not None:
            # Verify the complete source label before exposing date precision.
            date_val = day.isoformat()
        actual = _to_float(row.get(value_col))
        points.append(MacroDataPoint(
            date=date_val,
            actual=actual,
            forecast=None,
            previous=None,
            surprise=None,
        ))
    # EastMoney sends both wide tables in descending order. Keep original
    # labels and same-period ordering; undated rows must not displace the
    # most recent dated rows when the caller limits the history.
    return sorted(points, key=lambda point: format_b_period_key(point.date, entry) or (0, 0, 0))


# ── Format C: Special (LPR etc.) ─────────────────────────────────

def normalize_format_c(df, entry: MacroEntry) -> list[MacroDataPoint]:
    # C maps legacy headers to the labeled columns in the modern API.
    col_map = entry.c_col_map or {}
    if not col_map:
        return []
    value_col, renamed_value_col = next(iter(col_map.items()))

    points: list[MacroDataPoint] = []
    for row in df.to_dict("records"):
        raw_date = str(row.get("TRADE_DATE", row.get("日期", ""))).strip()
        # The SDK preserves rows whose calendar date was coerced to NaT.
        # An undated value cannot be the latest published quotation.
        if raw_date[4:5] != "-" or raw_date[7:8] != "-":
            continue
        try:
            if len(raw_date) == 10:
                date_val = date.fromisoformat(raw_date).isoformat()
            elif raw_date[10:11] in {" ", "T"}:
                date_val = datetime.fromisoformat(raw_date).date().isoformat()
            else:
                continue
        except ValueError:
            continue
        actual = _to_float(row.get(value_col, row.get(renamed_value_col)))
        points.append(MacroDataPoint(date=date_val, actual=actual))
    return sorted(points, key=lambda point: point.date)


# ── Dispatch ──────────────────────────────────────────────────────

FORMAT_NORMALIZERS = {
    MacroDataFormat.A: normalize_format_a,
    MacroDataFormat.A2: normalize_format_a2,
    MacroDataFormat.B: normalize_format_b,
    MacroDataFormat.C: normalize_format_c,
}


def normalize_macro_df(df, entry: MacroEntry) -> list[MacroDataPoint]:
    normalizer = FORMAT_NORMALIZERS.get(entry.format)
    if not normalizer:
        return []
    return normalizer(df, entry)


_CALENDAR_TIME_ZONES = {
    "cn": ZoneInfo("Asia/Shanghai"),
    "usa": ZoneInfo("America/New_York"),
    "euro": ZoneInfo("Europe/Brussels"),
    "global": ZoneInfo("UTC"),
}


def _calendar_local_date(region: str) -> date:
    return datetime.now(_CALENDAR_TIME_ZONES[region]).date()


def build_calendar_items(points: list[MacroDataPoint], indicator: str, indicator_name: str, region: str) -> list[MacroCalendarItem]:
    """Keep dated, pending releases from today onward in the release region."""
    today = _calendar_local_date(region)
    items: list[MacroCalendarItem] = []
    for p in points:
        try:
            release_date = date.fromisoformat(p.date)
        except ValueError:
            continue
        if release_date < today:
            continue
        if p.actual is None and (p.forecast is not None or p.previous is not None):
            items.append(MacroCalendarItem(
                indicator=indicator,
                indicator_name=indicator_name,
                date=release_date.isoformat(),
                forecast=p.forecast,
                previous=p.previous,
                region=region,
            ))
    return sorted(items, key=lambda item: item.date)


def build_overview_item(point: MacroDataPoint, indicator: str, entry: MacroEntry, region: str) -> MacroOverviewItem:
    return MacroOverviewItem(
        indicator=indicator,
        indicator_name=entry.name,
        date=point.date,
        actual=point.actual,
        forecast=point.forecast,
        previous=point.previous,
        surprise=point.surprise,
        unit=entry.unit,
        freq=entry.freq,
    )


def build_macro_summary_text(
    indicator_name: str,
    unit: str,
    latest: MacroDataPoint | None,
    history: list[MacroDataPoint],
    overview_items: dict[str, MacroOverviewItem] | None = None,
) -> str:
    parts: list[str] = []

    if overview_items:
        for key, item in overview_items.items():
            val_str = f"{item.actual}{item.unit}" if item.actual is not None else "暂无"
            surprise_str = ""
            if item.surprise == "beat":
                surprise_str = "超预期"
            elif item.surprise == "miss":
                surprise_str = "不及预期"
            parts.append(f"{item.indicator_name}({item.date or ''}): {val_str}{surprise_str}")
        return "；".join(parts)

    if latest is None and not history:
        return f"{indicator_name}数据暂无"

    if latest:
        val_str = f"{latest.actual}{unit}" if latest.actual is not None else "暂无"
        surprise_str = ""
        if latest.surprise == "beat":
            surprise_str = "，超预期"
        elif latest.surprise == "miss":
            surprise_str = "，不及预期"
        parts.append(f"{indicator_name}({latest.date}): {val_str}{surprise_str}")

    if len(history) >= 2:
        recent = [p for p in history if p.actual is not None]
        if len(recent) >= 2:
            last2 = recent[-2:]
            if last2[0].actual and last2[1].actual:
                direction = "↑" if last2[1].actual > last2[0].actual else "↓" if last2[1].actual < last2[0].actual else "→"
                parts.append(f"近两期{direction}")

    return "，".join(parts)
