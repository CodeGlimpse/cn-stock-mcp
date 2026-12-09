from __future__ import annotations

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
            increasing = sum(t.change_ratio is not None and t.change_ratio > 0 for t in top10)
            decreasing = sum(t.change_ratio is not None and t.change_ratio < 0 for t in top10)
            unchanged = sum(t.change is not None and "不变" in t.change for t in top10)
            parts.append(f"{label}：增持 {increasing} 减持 {decreasing} 不变 {unchanged}")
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
