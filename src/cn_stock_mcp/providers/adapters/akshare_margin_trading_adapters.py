from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from math import isfinite

from cn_stock_mcp.app.models.margin_trading import (
    MarginDetailItem,
    MarginSummaryItem,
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


def _to_int(value) -> int | None:
    if value is None or value == "" or value is False:
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _format_symbol(code: str, exchange: str | None = None) -> str:
    code = str(code).strip()
    if len(code) != 6:
        return code
    if exchange == "SSE" or code.startswith("6") or code.startswith("5"):
        return f"{code}.SH"
    return f"{code}.SZ"


def adapt_margin_sse_summary_row(row: dict) -> MarginSummaryItem:
    """Adapt a row from ak.stock_margin_sse()."""
    value = str(row.get("信用交易日期", "")).strip()
    day = None
    if re.fullmatch(r"(?:[0-9]{8}|[0-9]{4}-[0-9]{2}-[0-9]{2})", value):
        try:
            day = date.fromisoformat(value).isoformat()
        except ValueError:
            pass
    return MarginSummaryItem(
        trade_date=day,
        financing_balance=_to_float(row.get("融资余额")),
        financing_buy=_to_float(row.get("融资买入额")),
        financing_repay=_to_float(row.get("融资偿还额")) if "融资偿还额" in row else None,
        securities_volume=_to_float(row.get("融券余量")),
        securities_amount=_to_float(row.get("融券余量金额")),
        securities_sell=_to_float(row.get("融券卖出量")),
        total_balance=_to_float(row.get("融资融券余额")),
        exchange="SSE",
        amount_unit="CNY",
    )


def adapt_margin_szse_summary_row(row: dict) -> MarginSummaryItem:
    """Adapt a row from ak.stock_margin_szse()."""
    # SZSE summary values are in 亿元
    return MarginSummaryItem(
        trade_date=None,
        financing_balance=_to_float(row.get("融资余额")),
        financing_buy=_to_float(row.get("融资买入额")),
        securities_volume=_to_float(row.get("融券余量")),
        securities_amount=_to_float(row.get("融券余额")),
        securities_sell=_to_float(row.get("融券卖出量")),
        total_balance=_to_float(row.get("融资融券余额")),
        exchange="SZSE",
        amount_unit="CNY_100M",
        volume_unit="shares_or_units_100M",
    )


def adapt_margin_sse_detail_row(row: dict) -> MarginDetailItem:
    """Adapt a row from ak.stock_margin_detail_sse()."""
    code = str(row.get("标的证券代码", ""))
    return MarginDetailItem(
        symbol=_format_symbol(code, "SSE"),
        name=str(row.get("标的证券简称", "")) or None,
        financing_balance=_to_float(row.get("融资余额")),
        financing_buy=_to_float(row.get("融资买入额")),
        financing_repay=_to_float(row.get("融资偿还额")),
        securities_volume=_to_float(row.get("融券余量")),
        securities_sell=_to_float(row.get("融券卖出量")),
        securities_repay=_to_float(row.get("融券偿还量")),
        exchange="SSE",
    )


def adapt_margin_szse_detail_row(row: dict) -> MarginDetailItem:
    """Adapt a row from ak.stock_margin_detail_szse()."""
    code = str(row.get("证券代码", ""))
    return MarginDetailItem(
        symbol=_format_symbol(code, "SZSE"),
        name=str(row.get("证券简称", "")) or None,
        financing_balance=_to_float(row.get("融资余额")),
        financing_buy=_to_float(row.get("融资买入额")),
        securities_volume=_to_float(row.get("融券余量")),
        securities_sell=_to_float(row.get("融券卖出量")),
        securities_amount=_to_float(row.get("融券余额")),
        total_balance=_to_float(row.get("融资融券余额")),
        exchange="SZSE",
        volume_unit="shares_or_units",
    )


def _format_amount(value: float, unit: str) -> str:
    if unit == "CNY":
        if abs(value) < 1e8:
            if value == 0:
                return "0元"
            fixed = format(Decimal(str(value)), "f")
            return (fixed.rstrip("0").rstrip(".") if "." in fixed else fixed) + "元"
        value /= 1e8
    return f"{value:.0f}亿" if abs(value) >= 100 else f"{value:.6g}亿"


def build_margin_summary_text(
    summary: list[MarginSummaryItem],
    detail: list[MarginDetailItem],
) -> str:
    parts: list[str] = []

    for exchange, label, source_unit in (("SSE", "上交所", "CNY"), ("SZSE", "深交所", "CNY_100M")):
        observed = [row for row in summary if row.exchange == exchange]
        dated = [row for row in observed if row.trade_date is not None]
        # SSE can return many sessions. SZSE has a single-date request but
        # does not echo that date, so do not attach a date to its output.
        if dated:
            row = max(dated, key=lambda item: item.trade_date)
        elif len(observed) == 1:
            row = observed[0]
        else:
            continue
        amounts = []
        for label_text, value in (("融资余额", row.financing_balance), ("两融余额", row.total_balance)):
            if value is not None and isfinite(value):
                amounts.append(label_text + _format_amount(value, row.amount_unit or source_unit))
        if amounts:
            parts.append((label + (row.trade_date or "")) + "：" + "，".join(amounts))

    if detail:
        buy_top = sorted(
            [d for d in detail if d.financing_buy is not None],
            key=lambda d: d.financing_buy,
            reverse=True,
        )
        if buy_top:
            top = buy_top[0]
            parts.append(f"融资买入最多{top.name}({top.financing_buy / 1e8:.2f}亿)")

        sell_top = sorted(
            [d for d in detail if d.securities_sell is not None],
            key=lambda d: d.securities_sell,
            reverse=True,
        )
        if sell_top:
            top = sell_top[0]
            parts.append(f"融券卖出最多{top.name}")

    return "，".join(parts) if parts else "融资融券数据暂无"
