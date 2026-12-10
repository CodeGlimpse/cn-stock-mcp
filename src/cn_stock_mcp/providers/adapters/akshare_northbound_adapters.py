from __future__ import annotations

import math
from datetime import date

from cn_stock_mcp.app.models.northbound import (
    NorthboundDailySummary,
    NorthboundFlowRecord,
)


def _to_float(value) -> float | None:
    if value is None or value == "" or value is False:
        return None
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (TypeError, ValueError):
        return None


def _to_int(value) -> int | None:
    if value is None or value == "" or value is False:
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _optional_leader_text(value: object) -> str | None:
    # The SDK preserves source placeholders and may convert a missing string
    # to float NaN. Only return observed text; never guess a stock code.
    if not isinstance(value, str):
        return None
    text = value.strip()
    if text.casefold() in {"", "-", "--", "nan", "nat", "na", "<na>", "n/a"}:
        return None
    return text


def adapt_em_hist_row(row: dict) -> NorthboundFlowRecord:
    """Adapt a row from ak.stock_hsgt_hist_em() to NorthboundFlowRecord."""
    date_val = str(row.get("日期", ""))[:10]
    return NorthboundFlowRecord(
        date=date_val,
        net_buy_amount=_to_float(row.get("当日成交净买额")),
        buy_amount=_to_float(row.get("买入成交额")),
        sell_amount=_to_float(row.get("卖出成交额")),
        cumulative_net_buy=_to_float(row.get("历史累计净买额")),
        daily_inflow=_to_float(row.get("当日资金流入")),
        balance=_to_float(row.get("当日余额")),
        hold_market_cap=_to_float(row.get("持股市值")),
        leading_stock=_optional_leader_text(row.get("领涨股")),
        leading_stock_change=_to_float(row.get("领涨股-涨跌幅")),
        leading_stock_code=_optional_leader_text(row.get("领涨股-代码")),
        csi300=_to_float(row.get("沪深300")),
        csi300_change=_to_float(row.get("沪深300-涨跌幅")),
    )


def build_daily_summary_from_flow_summary(rows: list[dict]) -> NorthboundDailySummary:
    """Build NorthboundDailySummary from ak.stock_hsgt_fund_flow_summary_em() rows."""
    summary = NorthboundDailySummary()

    if not rows:
        return summary

    summary.items = rows
    sessions: dict[str, list[dict]] = {}
    for row in rows:
        if row.get("资金方向") != "北向" or row.get("板块") not in {"沪股通", "深股通"}:
            continue
        try:
            session = date.fromisoformat(str(row.get("交易日"))[:10]).isoformat()
        except ValueError:
            continue
        sessions.setdefault(session, []).append(row)

    if not sessions:
        return summary

    summary.trade_date = max(sessions)
    def board_metrics(label):
        same_board = [row for row in sessions[summary.trade_date] if row["板块"] == label]

        def consistently_observed(key, parse):
            # The same board's duplicate rows are neither independent flows
            # nor an ordered revision history. Keep agreeing observations,
            # ignore absent values, and do not guess between differing ones.
            observed = {value for row in same_board if (value := parse(row.get(key))) is not None}
            return observed.pop() if len(observed) == 1 else None

        return (
            consistently_observed("成交净买额", _to_float),
            consistently_observed("资金净流入", _to_float),
            consistently_observed("上涨数", _to_int),
            consistently_observed("下跌数", _to_int),
        )

    (summary.sh_north_net_buy, summary.sh_north_inflow,
     summary.sh_north_up_count, summary.sh_north_down_count) = board_metrics("沪股通")
    (summary.sz_north_net_buy, summary.sz_north_inflow,
     summary.sz_north_up_count, summary.sz_north_down_count) = board_metrics("深股通")

    sh_val, sz_val = summary.sh_north_net_buy, summary.sz_north_net_buy
    if sh_val is not None and sz_val is not None:
        summary.total_north_net_buy = sh_val + sz_val

    return summary


def build_northbound_summary_text(
    daily: NorthboundDailySummary | None,
    history: list[NorthboundFlowRecord],
) -> str:
    """Build readable Chinese summary."""
    parts = []

    if daily and daily.trade_date:
        daily_parts = []
        total = daily.total_north_net_buy
        if total is not None:
            label = "成交净买入" if total > 0 else "成交净卖出" if total < 0 else "成交净买额"
            daily_parts.append(f"北向资金{label}{abs(total):.2f}亿")
        sh = daily.sh_north_net_buy
        sz = daily.sz_north_net_buy
        if sh is not None:
            daily_parts.append(f"沪股通{sh:.2f}亿")
        if sz is not None:
            daily_parts.append(f"深股通{sz:.2f}亿")
        up, down = daily.sh_north_up_count, daily.sh_north_down_count
        if up is not None and down is not None:
            daily_parts.append(f"沪股通涨跌{up}/{down}")
        elif up is not None:
            daily_parts.append(f"沪股通上涨{up}只，下跌数未提供")
        elif down is not None:
            daily_parts.append(f"沪股通下跌{down}只，上涨数未提供")
        if daily_parts:
            parts.append(f"日汇总（{daily.trade_date}）：{'，'.join(daily_parts)}")

    if history:
        historical_parts = []
        latest = history[-1]
        if latest.hold_market_cap is not None and latest.hold_market_cap > 0:
            mc = latest.hold_market_cap / 1e4 if latest.hold_market_cap > 1e4 else latest.hold_market_cap
            unit = "万亿" if latest.hold_market_cap > 1e4 else "亿"
            historical_parts.append(f"持股市值{mc:.2f}{unit}")
        if latest.leading_stock:
            historical_parts.append(f"领涨股{latest.leading_stock}")

        if historical_parts:
            parts.append(f"历史记录（{latest.date}）：{'，'.join(historical_parts)}")

    return "；".join(parts) if parts else "北向资金数据暂无"
