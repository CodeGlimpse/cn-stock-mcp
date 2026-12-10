from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime
import re
from math import isfinite

from cn_stock_mcp.app.models.etf_snapshot import (
    ETFNAVItem,
    ETFScaleItem,
    ETFSpotItem,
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


_ISO_DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_ISO_STAMP = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}[ T][0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(?:\.[0-9]+)?(?:Z|[+-][0-9]{2}:[0-9]{2})?"
)


def _trade_date(value) -> str | None:
    # AKShare emits an ISO day or a pandas timestamp for 数据日期.
    text = str(value if value is not None else "").strip()
    try:
        if _ISO_DAY.fullmatch(text):
            return date.fromisoformat(text).isoformat()
        if _ISO_STAMP.fullmatch(text):
            # Date as emitted; do not infer or convert the provider day.
            return datetime.fromisoformat(text).date().isoformat()
    except ValueError:
        pass
    return None


def format_etf_symbol(code: str) -> str:
    code = str(code).strip()
    if len(code) != 6:
        return code
    if code.startswith("5") or code.startswith("6"):
        return f"{code}.SH"
    return f"{code}.SZ"


def adapt_etf_spot_row(row: dict) -> ETFSpotItem:
    """Adapt a row from ak.fund_etf_spot_em()."""
    code = str(row.get("代码", ""))
    return ETFSpotItem(
        symbol=format_etf_symbol(code),
        name=str(row.get("名称", "")),
        price=_to_float(row.get("最新价")),
        iopv=_to_float(row.get("IOPV实时估值")),
        discount_rate=_to_float(row.get("基金折价率")),
        change_amount=_to_float(row.get("涨跌额")),
        change_percent=_to_float(row.get("涨跌幅")),
        volume=_to_float(row.get("成交量")),
        turnover=_to_float(row.get("成交额")),
        open=_to_float(row.get("开盘价")),
        high=_to_float(row.get("最高价")),
        low=_to_float(row.get("最低价")),
        prev_close=_to_float(row.get("昨收")),
        amplitude=_to_float(row.get("振幅")),
        turnover_rate=_to_float(row.get("换手率")),
        volume_ratio=_to_float(row.get("量比")),
        main_net_inflow=_to_float(row.get("主力净流入-净额")),
        main_net_inflow_ratio=_to_float(row.get("主力净流入-净占比")),
        super_large_net_inflow=_to_float(row.get("超大单净流入-净额")),
        large_net_inflow=_to_float(row.get("大单净流入-净额")),
        latest_shares=_to_float(row.get("最新份额")),
        circulating_market_cap=_to_float(row.get("流通市值")),
        total_market_cap=_to_float(row.get("总市值")),
        trade_date=_trade_date(row.get("数据日期")),
    )


def adapt_etf_scale_row(row: dict) -> ETFScaleItem:
    """Adapt a row from ak.fund_etf_scale_sse()."""
    code = str(row.get("基金代码", ""))
    return ETFScaleItem(
        symbol=format_etf_symbol(code),
        name=str(row.get("基金简称", "")),
        etf_type=str(row.get("ETF类型", "")) or None,
        date=_trade_date(row.get("统计日期")),
        shares=_to_float(row.get("基金份额")),
    )


def adapt_etf_nav_row(row: dict) -> ETFNAVItem | None:
    """Adapt an ETF NAV row only when its observation date is known."""
    observed_date = _trade_date(row.get("净值日期"))
    if observed_date is None:
        return None
    return ETFNAVItem(
        date=observed_date,
        nav=_to_float(row.get("单位净值")),
        acc_nav=_to_float(row.get("累计净值")),
        daily_growth=_to_float(row.get("日增长率")),
        purchase_status=str(row.get("申购状态", "")) or None,
        redeem_status=str(row.get("赎回状态", "")) or None,
    )


def _resolve_nav_value(observations: Iterable[float | None]) -> tuple[float | None, bool]:
    values = {0.0 if value == 0 else value for value in observations if value is not None and isfinite(value)}
    if len(values) > 1:
        return None, True
    return next(iter(values), None), False


def build_etf_snapshot_summary_text(
    spot: list[ETFSpotItem],
    scale: list[ETFScaleItem],
    nav: list[ETFNAVItem],
    *,
    nav_latest_day_rows: list[ETFNAVItem] | None = None,
) -> str:
    parts: list[str] = []

    if spot:
        parts.append(f"ETF快照{len(spot)}只")
        inflow_pos = [
            item for item in spot
            if item.main_net_inflow is not None and isfinite(item.main_net_inflow) and item.main_net_inflow > 0
        ]
        if inflow_pos:
            days = {_trade_date(item.trade_date) for item in inflow_pos}
            if None in days or len(days) != 1:
                parts.append("返回ETF的正净流入记录日期不全或不一致，不作最高比较")
            else:
                day = next(iter(days))
                largest = max(item.main_net_inflow for item in inflow_pos)
                leaders = sorted((item for item in inflow_pos if item.main_net_inflow == largest), key=lambda item: item.symbol)
                if len(leaders) == 1:
                    parts.append(f"返回ETF中{day}主力净流入最高{leaders[0].name}({largest / 1e8:.2f}亿)")
                else:
                    parts.append(f"返回ETF中{day}有{len(leaders)}只主力净流入并列最高({largest / 1e8:.2f}亿)")
        premium = [s for s in spot if s.discount_rate is not None and s.discount_rate > 0]
        if premium:
            parts.append(f"溢价{len(premium)}只")

    if scale:
        parts.append(f"ETF份额{len(scale)}只")

    if nav:
        latest_day = nav[-1].date
        # Same-day rows outside the output limit can corroborate or
        # contradict these observations without adding rows to the response.
        evidence = nav_latest_day_rows if nav_latest_day_rows is not None else nav
        peers = [row for row in evidence if row.date == latest_day]
        latest_nav, nav_conflict = _resolve_nav_value(row.nav for row in peers)
        daily_growth, growth_conflict = _resolve_nav_value(row.daily_growth for row in peers)
        if nav_conflict:
            parts.append(f"最新记录（{latest_day}）单位净值同日记录冲突，未采用")
        elif latest_nav is not None:
            parts.append(f"最新净值{latest_nav:.4f}（{latest_day}）")
        else:
            parts.append(f"最新记录（{latest_day}）单位净值未提供")
        if growth_conflict:
            parts.append("日增长率同日记录冲突，未采用")
        elif daily_growth is not None:
            parts.append(f"日增长{daily_growth:.2f}%")
        if latest_nav is None and not nav_conflict:
            previous = next((row for row in reversed(nav) if row.date < latest_day and row.nav is not None), None)
            if previous is not None:
                parts.append(f"返回记录中最近的已知单位净值{previous.nav:.4f}（{previous.date}）")

    return "，".join(parts) if parts else "ETF数据暂无"
