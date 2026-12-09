from __future__ import annotations

from math import isfinite

from cn_stock_mcp.app.models.sec_reveal import (
    ActiveBrokerItem,
    InstitutionDetailItem,
    InstitutionTraceItem,
    SeatDetailItem,
)
from cn_stock_mcp.providers.adapters.broker_tags import broker_tags, summarize_broker_tags


def _to_float(value):
    if value is None or value == "" or value == "NaN" or value == "-" or value == "--":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _to_int(value):
    if value is None or value == "" or value == "NaN" or value == "-" or value == "--":
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _clean_str(value):
    if value is None:
        return None
    s = str(value).strip()
    return s if s and s.lower() not in {"nan", "nat", "--", "-"} else None


def adapt_seat_detail_row(row: dict, side: str | None = None) -> SeatDetailItem:
    broker_name = _clean_str(row.get("交易营业部名称"))
    net = _to_float(row.get("净额"))
    return SeatDetailItem(
        rank=_to_int(row.get("序号")),
        broker_name=broker_name,
        broker_tags=broker_tags(broker_name),
        buy_amount=_to_float(row.get("买入金额")),
        buy_ratio=_to_float(row.get("买入金额-占总成交比例")),
        sell_amount=_to_float(row.get("卖出金额")),
        sell_ratio=_to_float(row.get("卖出金额-占总成交比例")),
        net_amount=net if net is not None and isfinite(net) else None,
        reason_type=_clean_str(row.get("类型")),
        side=side,
    )


def adapt_active_broker_row(row: dict) -> ActiveBrokerItem:
    broker_name = _clean_str(row.get("营业部名称"))
    return ActiveBrokerItem(
        rank=_to_int(row.get("序号")),
        broker_name=broker_name,
        broker_tags=broker_tags(broker_name),
        trade_date=_clean_str(row.get("上榜日")),
        buy_stock_count=_to_int(row.get("买入个股数")),
        sell_stock_count=_to_int(row.get("卖出个股数")),
        buy_amount=_to_float(row.get("买入总金额")),
        sell_amount=_to_float(row.get("卖出总金额")),
        net_amount=_to_float(row.get("总买卖净额")),
        bought_stocks=_clean_str(row.get("买入股票")),
        broker_code=_clean_str(row.get("营业部代码")),
    )


def adapt_institution_detail_row(row: dict) -> InstitutionDetailItem:
    buy = _to_float(row.get("机构席位买入额"))
    sell = _to_float(row.get("机构席位卖出额"))
    buy = buy if buy is not None and isfinite(buy) else None
    sell = sell if sell is not None and isfinite(sell) else None
    net = buy - sell if buy is not None and sell is not None else None
    if net is not None and not isfinite(net):
        net = None
    return InstitutionDetailItem(
        code=_clean_str(row.get("股票代码")),
        name=_clean_str(row.get("股票名称")),
        trade_date=_clean_str(row.get("交易日期")),
        inst_buy_amount=buy,
        inst_sell_amount=sell,
        inst_net_amount=net,
        reason_type=_clean_str(row.get("类型")),
    )


def adapt_institution_trace_row(row: dict) -> InstitutionTraceItem:
    return InstitutionTraceItem(
        code=_clean_str(row.get("股票代码")),
        name=_clean_str(row.get("股票名称")),
        total_buy_amount=_to_float(row.get("累积买入额")),
        buy_count=_to_int(row.get("买入次数")),
        total_sell_amount=_to_float(row.get("累积卖出额")),
        sell_count=_to_int(row.get("卖出次数")),
        net_amount=_to_float(row.get("净额")),
    )


def build_sec_reveal_summary(stock_buy, stock_sell, active, inst_detail, inst_trace) -> str:
    parts = []
    tag_summary = summarize_broker_tags([*stock_buy, *stock_sell, *active])
    if stock_buy or stock_sell:
        # The two ranked lists may contain the same seat and reason, and can
        # be truncated independently. Their net amounts are not additive.
        seat_text = f"个股席位买榜{len(stock_buy)}条/卖榜{len(stock_sell)}条（榜单可能重叠，不合计净额）"
        unknown = sum(i.net_amount is None for i in [*stock_buy, *stock_sell])
        if unknown:
            seat_text += f"，净额未知{unknown}条"
        parts.append(seat_text)
    if active:
        net_in = [i for i in active if i.net_amount is not None and i.net_amount > 0]
        parts.append(f"活跃营业部{len(active)}家，净买入{len(net_in)}家")
    if inst_detail:
        pos = [i for i in inst_detail if i.inst_net_amount is not None and i.inst_net_amount > 0]
        unknown = sum(i.inst_net_amount is None for i in inst_detail)
        detail_text = f"机构明细{len(inst_detail)}条，净买入{len(pos)}条"
        if unknown:
            detail_text += f"，净额未知{unknown}条"
        parts.append(detail_text)
    if inst_trace:
        pos = [i for i in inst_trace if i.net_amount is not None and i.net_amount > 0]
        parts.append(f"机构追踪{len(inst_trace)}只，净买入{len(pos)}只")
    if tag_summary:
        top_tags = "、".join(f"{k}{v}" for k, v in sorted(tag_summary.items(), key=lambda x: x[1], reverse=True)[:3])
        parts.append(f"席位标签：{top_tags}")
    return "；".join(parts) if parts else "无席位数据"
