from __future__ import annotations

import math

from cn_stock_mcp.app.models.shareholder_change import (
    ShareholderChangeItem,
    ShareholderTop10Item,
    Top10ChangeStatus,
)


def _to_float(value):
    if value is None or value == "" or value == "不变" or value == "NaN":
        return None
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (TypeError, ValueError):
        return None


def _to_int(value):
    if value is None or value == "" or value == "NaN":
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _clean_str(value):
    if value is None:
        return None
    s = str(value).strip()
    return s if s and s != "NaN" and s != "NaT" else None


def _top10_change_status(change: str | None, ratio: float | None) -> Top10ChangeStatus:
    if change == "新进":
        return "new" if ratio is None or ratio >= 0 else "unknown"
    if change == "不变":
        return "unchanged" if ratio is None or ratio == 0 else "unknown"

    amount = _to_float(change)
    if amount is not None:
        amount_sign = (amount > 0) - (amount < 0)
        if ratio is not None and amount_sign != ((ratio > 0) - (ratio < 0)):
            return "unknown"
        return "increase" if amount_sign > 0 else "decrease" if amount_sign < 0 else "unchanged"
    if ratio is not None and ratio != 0:
        return "increase" if ratio > 0 else "decrease"
    return "unknown"


def summarize_top10_change(top10: list[ShareholderTop10Item]) -> dict[Top10ChangeStatus, int]:
    counts: dict[Top10ChangeStatus, int] = {
        "increase": 0, "decrease": 0, "new": 0, "unchanged": 0, "unknown": 0,
    }
    for item in top10:
        counts[item.change_status] += 1
    return counts


def adapt_top10_row(row: dict) -> ShareholderTop10Item:
    change = _clean_str(row.get("增减"))
    ratio = _to_float(row.get("变动比率"))
    return ShareholderTop10Item(
        rank=_to_int(row.get("名次")),
        shareholder_name=_clean_str(row.get("股东名称")),
        share_type=_clean_str(row.get("股份类型")),
        hold_count=_to_float(row.get("持股数")),
        hold_ratio=_to_float(row.get("占总股本持股比例")),
        change=change,
        change_ratio=ratio,
        change_status=_top10_change_status(change, ratio),
    )


def adapt_change_row(row: dict) -> ShareholderChangeItem:
    return ShareholderChangeItem(
        shareholder_name=_clean_str(row.get("股东名称")),
        shareholder_type=_clean_str(row.get("股东类型")),
        total_hold=_to_int(row.get("期末持股只数统计-总持有")),
        new_hold=_to_int(row.get("期末持股只数统计-新进")),
        increase_hold=_to_int(row.get("期末持股只数统计-增加")),
        unchanged_hold=_to_int(row.get("期末持股只数统计-不变")),
        decrease_hold=_to_int(row.get("期末持股只数统计-减少")),
        float_cap=_to_float(row.get("流通市值统计")),
        held_stocks=_clean_str(row.get("持有个股")),
    )


def build_shareholder_summary(top10: list, change: list, symbol: str, quarter: str) -> str:
    parts = []
    if top10:
        counts = summarize_top10_change(top10)
        parts.append(
            f"十大股东（返回样本 {len(top10)} 条）：增持 {counts['increase']} 减持 {counts['decrease']} "
            f"新进 {counts['new']} 不变 {counts['unchanged']} 未知 {counts['unknown']}"
        )
    if change:
        positive_count = sum(c.new_hold is not None and c.new_hold > 0 for c in change)
        missing_count = sum(c.new_hold is None for c in change)
        if missing_count == len(change):
            parts.append(
                f"股东变动（返回样本 {len(change)} 条）：数据源未提供可用的新进持股只数，无法判断是否有新进"
            )
        elif missing_count:
            parts.append(
                f"股东变动（返回样本 {len(change)} 条）：按数据源记录，"
                f"{positive_count} 条新进持股只数大于 0；{missing_count} 条缺少这项数据"
            )
        else:
            parts.append(f"股东变动 {len(change)} 家（新进 {positive_count} 家）")
    if not parts:
        return f"{symbol}（{quarter}）：无股东变动数据"
    return f"（{quarter}）" + "；".join(parts)
