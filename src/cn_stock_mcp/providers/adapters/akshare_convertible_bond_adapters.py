from __future__ import annotations

from datetime import date
from math import isfinite

from cn_stock_mcp.app.models.convertible_bond import (
    CBIndexPoint,
    CBRedeemItem,
    CBSpotItem,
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
    count = _to_float(value)
    return int(count) if count is not None and count >= 0 and count.is_integer() else None


def _optional_bond_date(value: object) -> str | None:
    """Keep absent Jisilu dates nullable after AKShare's date coercion."""
    if value is None:
        return None
    text = str(value)
    if text.strip().lower() in {"", "nat", "nan", "<na>"}:
        return None
    return text[:10]


def _format_cb_symbol(code: str) -> str:
    """Format convertible bond code: 12xxxx → .SZ, 11xxxx → .SH."""
    code = str(code).strip()
    if len(code) != 6:
        return code
    if code.startswith("12") or code.startswith("11"):
        # 可转债代码：上交所11开头，深交所12开头
        if code.startswith("11"):
            return f"{code}.SH"
        return f"{code}.SZ"
    # 其他（如退市代码4开头）
    return code


def _format_stock_symbol(code: str) -> str:
    code = str(code).strip()
    if len(code) != 6:
        return code
    if code.startswith("6") or code.startswith("5"):
        return f"{code}.SH"
    return f"{code}.SZ"


def adapt_cb_spot_row(row: dict) -> CBSpotItem:
    """Adapt a row from ak.bond_cb_jsl()."""
    code = str(row.get("代码", ""))
    stock_code = str(row.get("正股代码", ""))
    return CBSpotItem(
        symbol=_format_cb_symbol(code),
        name=str(row.get("转债名称", "")),
        price=_to_float(row.get("现价")),
        change_percent=_to_float(row.get("涨跌幅")),
        stock_symbol=_format_stock_symbol(stock_code) if stock_code and len(stock_code) == 6 else stock_code or None,
        stock_name=str(row.get("正股名称", "")) or None,
        stock_price=_to_float(row.get("正股价")),
        stock_change=_to_float(row.get("正股涨跌")),
        stock_pb=_to_float(row.get("正股PB")),
        conv_price=_to_float(row.get("转股价")),
        conv_value=_to_float(row.get("转股价值")),
        conv_premium=_to_float(row.get("转股溢价率")),
        rating=str(row.get("债券评级", "")) or None,
        put_trigger_price=_to_float(row.get("回售触发价")),
        call_trigger_price=_to_float(row.get("强赎触发价")),
        cb_ratio=_to_float(row.get("转债占比")),
        maturity_date=_optional_bond_date(row.get("到期时间")),
        remaining_years=_to_float(row.get("剩余年限")),
        remaining_size=_to_float(row.get("剩余规模")),
        turnover=_to_float(row.get("成交额")),
        turnover_rate=_to_float(row.get("换手率")),
        ytm=_to_float(row.get("到期税前收益")),
        double_low=_to_float(row.get("双低")),
    )


_REDEEM_STATUS_CATEGORY = {
    "已公告强赎": "called",
    "公告要强赎": "called",
    "已满足强赎条件": "near_call",
    "接近强赎": "near_call",
    "公告不强赎": "safe",
    "远离强赎": "safe",
}


def redeem_status_category(status: str | None) -> str | None:
    return _REDEEM_STATUS_CATEGORY.get(status or "")


def adapt_cb_redeem_row(row: dict) -> CBRedeemItem:
    """Adapt a row from ak.bond_cb_redeem_jsl()."""
    code = str(row.get("代码", ""))
    stock_code = str(row.get("正股代码", ""))
    raw_status = row.get("强赎状态")
    status = "" if raw_status is None else str(raw_status).strip()
    if status.lower() in {"", "nan", "nat", "<na>"}:
        status = None
    return CBRedeemItem(
        symbol=_format_cb_symbol(code),
        name=str(row.get("名称", "")),
        price=_to_float(row.get("现价")),
        stock_symbol=_format_stock_symbol(stock_code) if stock_code and len(stock_code) == 6 else stock_code or None,
        stock_name=str(row.get("正股名称", "")) or None,
        total_size=_to_float(row.get("规模")),
        remaining_size=_to_float(row.get("剩余规模")),
        conv_start_date=_optional_bond_date(row.get("转股起始日")),
        last_trade_date=_optional_bond_date(row.get("最后交易日")),
        maturity_date=_optional_bond_date(row.get("到期日")),
        conv_price=_to_float(row.get("转股价")),
        call_trigger_ratio=_to_float(row.get("强赎触发比")),
        call_trigger_price=_to_float(row.get("强赎触发价")),
        stock_price=_to_float(row.get("正股价")),
        call_price=_to_float(row.get("强赎价")),
        call_day_count=str(row.get("强赎天计数", "")) or None,
        call_clause=str(row.get("强赎条款", "")) or None,
        call_status=status,
    )


def adapt_cb_index_row(row: dict) -> CBIndexPoint | None:
    """Adapt a dated index row without treating a malformed suffix as a date."""
    date_text = str(row.get("price_dt") or "").strip()
    try:
        parsed = date.fromisoformat(date_text)
    except ValueError:
        return None
    if parsed.isoformat() != date_text:
        return None
    return CBIndexPoint(
        date=date_text,
        price=_to_float(row.get("price")),
        amount=_to_float(row.get("amount")),
        volume=_to_float(row.get("volume")),
        count=_to_int(row.get("count")),
    )


def build_cb_summary_text(
    spot: list[CBSpotItem],
    redeem: list[CBRedeemItem],
    index: list[CBIndexPoint],
    *,
    index_price_conflict: bool = False,
) -> str:
    parts: list[str] = []

    if spot:
        parts.append(f"可转债{len(spot)}只")
        observed = [item for item in spot if item.double_low is not None and isfinite(item.double_low)]
        if observed:
            lowest = min(observed, key=lambda item: item.double_low)
            tie_count = sum(item.double_low == lowest.double_low for item in observed)
            if tie_count > 1:
                parts.append(f"返回样本双低最低{lowest.double_low:.1f}（{tie_count}条记录并列）")
            else:
                parts.append(f"返回样本双低最低{lowest.name or lowest.symbol}({lowest.double_low:.1f})")
        else:
            parts.append("返回样本双低未知")
        neg_premium = [s for s in spot if s.conv_premium is not None and s.conv_premium < 0]
        if neg_premium:
            parts.append(f"负溢价{len(neg_premium)}只")

    if redeem:
        called = [r for r in redeem if redeem_status_category(r.call_status) == "called"]
        near_call = [r for r in redeem if redeem_status_category(r.call_status) == "near_call"]
        parts.append(f"强赎监控{len(redeem)}只")
        if called:
            parts.append(f"已公告强赎{len(called)}只")
        if near_call:
            parts.append(f"接近或满足强赎条件{len(near_call)}只")

    if index:
        latest = index[-1]
        if latest.price is not None and not index_price_conflict:
            parts.append(f"转债指数{latest.price:.2f}（返回样本 {latest.date}）")
        else:
            parts.append(f"转债指数点位未知（返回样本 {latest.date}）")

    return "，".join(parts) if parts else "可转债数据暂无"
