from __future__ import annotations

from datetime import date, datetime

from cn_stock_mcp.app.models.disclosure_calendar import DisclosureItem


def _clean_str(value):
    if value is None:
        return None
    s = str(value).strip()
    if not s or s.lower() in {"nan", "nat"}:
        return None
    return s


def _date_str(value) -> str | None:
    text = _clean_str(value)
    if text is None:
        return None
    try:
        if len(text) > 10:
            if text[10] not in {"T", " "}:
                return None
            return datetime.fromisoformat(text).date().isoformat()
        return date.fromisoformat(text).isoformat()
    except ValueError:
        return None


def adapt_disclosure_row(row: dict) -> DisclosureItem:
    raw_code = str(row.get("股票代码", "")).strip()
    from cn_stock_mcp.infra.time_utils import normalize_symbol
    symbol = normalize_symbol(raw_code) if raw_code else ""
    initial = _date_str(row.get("首次预约"))
    first = _date_str(row.get("初次变更"))
    second = _date_str(row.get("二次变更"))
    third = _date_str(row.get("三次变更"))
    return DisclosureItem(
        symbol=symbol,
        name=_clean_str(row.get("股票简称")),
        first_schedule=initial,
        change_1=first,
        change_2=second,
        change_3=third,
        actual_date=_date_str(row.get("实际披露")),
        latest_schedule=third or second or first or initial,
    )


def build_disclosure_summary(items: list, period: str, market: str) -> str:
    if not items:
        return f"无披露日历数据（{period}）"
    disclosed = [i for i in items if i.actual_date is not None]
    scheduled = [i for i in items if i.latest_schedule is not None and i.actual_date is None]
    changed = [i for i in items if any((i.change_1, i.change_2, i.change_3))]
    parts = [f"{period} 披露日历 {len(items)} 只"]
    if disclosed:
        parts.append(f"已披露 {len(disclosed)}")
    if scheduled:
        parts.append(f"待披露 {len(scheduled)}")
    if changed:
        parts.append(f"变更日期 {len(changed)}")
    return "；".join(parts)
