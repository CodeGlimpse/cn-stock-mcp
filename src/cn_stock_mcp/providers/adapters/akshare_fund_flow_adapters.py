from __future__ import annotations

from datetime import date
from math import isfinite

from cn_stock_mcp.app.models.fund_flow import (
    IndustryFundFlowItem,
    MarketFundFlowItem,
    StockFundFlowItem,
)


def _to_float(value):
    if value is None or value == "" or value == "NaN" or value == "-" or value == "--":
        return None
    try:
        number = float(value)
        return number if isfinite(number) else None
    except (TypeError, ValueError):
        return None


def _to_int(value):
    if value is None or value == "" or value == "NaN" or value == "-" or value == "--":
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError, OverflowError):
        return None


def _clean_str(value):
    if value is None:
        return None
    s = str(value).strip()
    return s if s and s != "NaN" and s != "NaT" and s != "--" and s != "-" else None


def _observation_date(value) -> str | None:
    text = _clean_str(value)
    if text is None:
        return None
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        return None


def adapt_market_fund_flow_row(row: dict) -> MarketFundFlowItem:
    return MarketFundFlowItem(
        date=_observation_date(row.get("日期")),
        sh_close=_to_float(row.get("上证-收盘价")),
        sh_change_pct=_to_float(row.get("上证-涨跌幅")),
        sz_close=_to_float(row.get("深证-收盘价")),
        sz_change_pct=_to_float(row.get("深证-涨跌幅")),
        main_net_inflow=_to_float(row.get("主力净流入-净额")),
        main_net_pct=_to_float(row.get("主力净流入-净占比")),
        huge_net_inflow=_to_float(row.get("超大单净流入-净额")),
        huge_net_pct=_to_float(row.get("超大单净流入-净占比")),
        big_net_inflow=_to_float(row.get("大单净流入-净额")),
        big_net_pct=_to_float(row.get("大单净流入-净占比")),
        mid_net_inflow=_to_float(row.get("中单净流入-净额")),
        mid_net_pct=_to_float(row.get("中单净流入-净占比")),
        small_net_inflow=_to_float(row.get("小单净流入-净额")),
        small_net_pct=_to_float(row.get("小单净流入-净占比")),
    )


def adapt_industry_fund_flow_row(row: dict, *, period: str = "即时") -> IndustryFundFlowItem:
    if period in {"3日", "5日", "10日"}:
        # THS keeps the period change distinct from its instantaneous field
        # and may leave a trailing percent sign on the historical column.
        change = row.get("阶段涨跌幅")
        if isinstance(change, str):
            change = change.strip().removesuffix("%")
        change_pct = None if isinstance(change, bool) else _to_float(change)
    else:
        change_pct = _to_float(row.get("行业-涨跌幅"))
    return IndustryFundFlowItem(
        name=_clean_str(row.get("行业")),
        index=_to_float(row.get("行业指数")),
        change_pct=change_pct,
        inflow=_to_float(row.get("流入资金")),
        outflow=_to_float(row.get("流出资金")),
        net_inflow=_to_float(row.get("净额")),
        company_count=_to_int(row.get("公司家数")),
        leader=_clean_str(row.get("领涨股")),
        leader_change_pct=_to_float(row.get("领涨股-涨跌幅")),
        leader_price=_to_float(row.get("当前价")),
    )


def adapt_stock_fund_flow_row(row: dict) -> StockFundFlowItem:
    return StockFundFlowItem(
        date=_observation_date(row.get("日期")),
        close=_to_float(row.get("收盘价")),
        change_pct=_to_float(row.get("涨跌幅")),
        main_net_inflow=_to_float(row.get("主力净流入-净额")),
        main_net_pct=_to_float(row.get("主力净流入-净占比")),
        huge_net_inflow=_to_float(row.get("超大单净流入-净额")),
        huge_net_pct=_to_float(row.get("超大单净流入-净占比")),
        big_net_inflow=_to_float(row.get("大单净流入-净额")),
        big_net_pct=_to_float(row.get("大单净流入-净占比")),
        mid_net_inflow=_to_float(row.get("中单净流入-净额")),
        mid_net_pct=_to_float(row.get("中单净流入-净占比")),
        small_net_inflow=_to_float(row.get("小单净流入-净额")),
        small_net_pct=_to_float(row.get("小单净流入-净占比")),
    )


def build_fund_flow_summary(
    market: list, industry: list, stock: list, *, market_observations: list | None = None,
) -> str:
    parts = []
    if market:
        latest = next((item for item in reversed(market) if item.date), None)
        if latest is None:
            parts.append("沪深市场资金流日期不可用")
        else:
            # Wire order is not evidence of revision order within a day.
            # Compare that day's values even when top_n hides some rows.
            observations = market if market_observations is None else market_observations
            values = {
                item.main_net_inflow for item in observations
                if item.date == latest.date and item.main_net_inflow is not None and isfinite(item.main_net_inflow)
            }
            if not values:
                parts.append(f"沪深市场 {latest.date} 主力净额不可用")
            elif len(values) > 1:
                parts.append(f"沪深市场 {latest.date} 主力净额同日记录冲突，无法确认")
            else:
                value = next(iter(values))
                if value == 0:
                    parts.append(f"沪深市场 {latest.date} 主力净额0")
                else:
                    direction = "净流入" if value > 0 else "净流出"
                    parts.append(f"沪深市场 {latest.date} 主力{direction}({abs(value) / 1e8:.1f}亿)")
    if industry:
        net_in = [i for i in industry if i.net_inflow is not None and i.net_inflow > 0]
        net_out = [i for i in industry if i.net_inflow is not None and i.net_inflow < 0]
        parts.append(f"行业 {len(industry)} 个(净流入 {len(net_in)} / 净流出 {len(net_out)})")
    if stock:
        parts.append(f"个股 {sum(bool(item.date) for item in stock)} 条有日期的资金流")
    if not parts:
        return "无资金流数据"
    return "；".join(parts)
