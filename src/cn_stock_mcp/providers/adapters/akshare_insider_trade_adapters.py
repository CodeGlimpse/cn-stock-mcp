from __future__ import annotations

from collections import Counter
from datetime import date

import math

from cn_stock_mcp.app.models.insider_trade import InsiderChangeItem, InsiderTop10Item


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
    return s if s and s != "NaN" else None


def adapt_top10_row(row: dict) -> InsiderTop10Item:
    return InsiderTop10Item(
        rank=_to_int(row.get("名次")),
        shareholder_name=_clean_str(row.get("股东名称")),
        shareholder_type=_clean_str(row.get("股东性质")),
        share_type=_clean_str(row.get("股份类型")),
        hold_count=_to_float(row.get("持股数")),
        hold_ratio=_to_float(row.get("占总流通股本持股比例")),
        change=_clean_str(row.get("增减")),
        change_ratio=_to_float(row.get("变动比率")),
    )


def adapt_change_row(row: dict) -> InsiderChangeItem:
    raw_date = _clean_str(row.get("公告日期"))
    try:
        announce_date = date.fromisoformat(raw_date).isoformat() if raw_date else None
    except ValueError:
        announce_date = None
    return InsiderChangeItem(
        announce_date=announce_date,
        shareholder_name=_clean_str(row.get("变动股东")),
        change_count=_clean_str(row.get("变动数量")),
        avg_price=_clean_str(row.get("交易均价")),
        remaining_shares=_clean_str(row.get("剩余股份总数")),
        change_period=_clean_str(row.get("变动期间")),
        change_method=_clean_str(row.get("变动途径")),
    )


def _top10_status(item: InsiderTop10Item) -> str:
    amount, ratio = _to_float(item.change), item.change_ratio
    if item.change == "新进":
        return "new" if ratio is None or ratio >= 0 else "unknown"
    if item.change == "不变" or amount == 0:
        return "unchanged" if ratio is None or ratio == 0 else "unknown"
    if amount is not None:
        # A published percentage may round to zero without making the share
        # difference zero. Opposite nonzero signs do contradict one another.
        if ratio and (amount > 0) != (ratio > 0):
            return "unknown"
        return "increase" if amount > 0 else "decrease"
    if ratio is not None and ratio != 0:
        return "increase" if ratio > 0 else "decrease"
    return "unknown"


def build_insider_summary(
    top10: list[InsiderTop10Item],
    change: list[InsiderChangeItem],
    symbol: str,
    *,
    top10_report_date: str | None,
    include_change: bool,
) -> str:
    parts = [symbol]
    if top10_report_date is not None:
        label = f"十大流通股东（查询报告期 {top10_report_date}）"
        if top10:
            counts = Counter(_top10_status(item) for item in top10)
            summary = f"{label}：增持 {counts['increase']} 减持 {counts['decrease']} 不变 {counts['unchanged']}"
            if counts["new"]:
                summary += f" 新进 {counts['new']}"
            if counts["unknown"]:
                summary += f" 未知 {counts['unknown']}"
            parts.append(summary)
        else:
            parts.append(f"{label}：无返回记录")
    if include_change:
        if change:
            buy = sum(bool(c.change_count and "增持" in c.change_count) for c in change)
            sell = sum(bool(c.change_count and "减持" in c.change_count) for c in change)
            parts.append(f"增减持历史（仅统计返回记录，不按报告期筛选）：增持 {buy} 次 减持 {sell} 次")
        else:
            parts.append("增减持历史（不按报告期筛选）：无返回记录")
    if len(parts) == 1:
        parts.append("未请求十大流通股东或增减持历史")
    return "；".join(parts)
