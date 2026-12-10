from __future__ import annotations

from math import isfinite

from cn_stock_mcp.app.models.capital_flow import CapitalFlowRecord, MarketFundFlowSummary, SectorFundFlowItem


def _to_float(value) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _to_int(value) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def observed_flow_amount(value: float | None) -> float | None:
    return value if value is not None and isfinite(value) else None


def classify_main_net_flow(value: float | None) -> str | None:
    value = observed_flow_amount(value)
    if value is None:
        return None
    if value > 0:
        return "inflow"
    if value < 0:
        return "outflow"
    return "neutral"


def adapt_akshare_market_fund_flow(row: dict) -> CapitalFlowRecord:
    """Adapt a row from ak.stock_market_fund_flow() to CapitalFlowRecord."""
    date_val = str(row.get("日期", ""))[:10]
    return CapitalFlowRecord(
        date=date_val,
        close=_to_float(row.get("上证-收盘价")),
        change_percent=_to_float(row.get("上证-涨跌幅")),
        main_net_inflow=observed_flow_amount(_to_float(row.get("主力净流入-净额"))),
        main_net_inflow_pct=_to_float(row.get("主力净流入-净占比")),
        super_large_net_inflow=_to_float(row.get("超大单净流入-净额")),
        super_large_net_inflow_pct=_to_float(row.get("超大单净流入-净占比")),
        large_net_inflow=_to_float(row.get("大单净流入-净额")),
        large_net_inflow_pct=_to_float(row.get("大单净流入-净占比")),
        medium_net_inflow=_to_float(row.get("中单净流入-净额")),
        medium_net_inflow_pct=_to_float(row.get("中单净流入-净占比")),
        small_net_inflow=_to_float(row.get("小单净流入-净额")),
        small_net_inflow_pct=_to_float(row.get("小单净流入-净占比")),
    )


def adapt_akshare_individual_fund_flow(row: dict) -> CapitalFlowRecord:
    """Adapt a row from ak.stock_individual_fund_flow() to CapitalFlowRecord."""
    date_val = str(row.get("日期", ""))[:10]
    return CapitalFlowRecord(
        date=date_val,
        close=_to_float(row.get("收盘价")),
        change_percent=_to_float(row.get("涨跌幅")),
        main_net_inflow=observed_flow_amount(_to_float(row.get("主力净流入-净额"))),
        main_net_inflow_pct=_to_float(row.get("主力净流入-净占比")),
        super_large_net_inflow=_to_float(row.get("超大单净流入-净额")),
        super_large_net_inflow_pct=_to_float(row.get("超大单净流入-净占比")),
        large_net_inflow=_to_float(row.get("大单净流入-净额")),
        large_net_inflow_pct=_to_float(row.get("大单净流入-净占比")),
        medium_net_inflow=_to_float(row.get("中单净流入-净额")),
        medium_net_inflow_pct=_to_float(row.get("中单净流入-净占比")),
        small_net_inflow=_to_float(row.get("小单净流入-净额")),
        small_net_inflow_pct=_to_float(row.get("小单净流入-净占比")),
    )


def adapt_akshare_sector_fund_flow(row: dict) -> SectorFundFlowItem:
    """Adapt a row from ak.stock_fund_flow_industry/concept() to SectorFundFlowItem."""
    return SectorFundFlowItem(
        rank=_to_int(row.get("序号")),
        sector_name=str(row.get("行业", "")),
        sector_index=_to_float(row.get("行业指数")),
        sector_change_percent=_to_float(row.get("行业-涨跌幅")),
        inflow=_to_float(row.get("流入资金")),
        outflow=_to_float(row.get("流出资金")),
        net_amount=_to_float(row.get("净额")),
        company_count=_to_int(row.get("公司家数")),
        leading_stock=str(row.get("领涨股", "")) or None,
        leading_stock_change_percent=_to_float(row.get("领涨股-涨跌幅")),
        leading_stock_price=_to_float(row.get("当前价")),
    )


def _sector_rank_number(row: dict, primary_key: str, alias_key: str) -> float | None:
    primary_raw = row.get(primary_key)
    primary = _to_float(primary_raw)
    if primary is not None and isfinite(primary):
        return primary
    alias = _to_float(row.get(alias_key))
    if alias is not None and isfinite(alias):
        return alias
    # Preserve the existing missing-value representation passed to the
    # sector sorter when neither source field has a finite observation.
    return primary if primary_raw else alias


def adapt_akshare_sector_fund_flow_rank(row: dict) -> SectorFundFlowItem:
    """Adapt the newer stock_sector_fund_flow_rank endpoint.

    The rank endpoint does not expose every field of the legacy endpoint;
    unavailable fields remain null rather than being inferred.
    """
    return SectorFundFlowItem(
        rank=_to_int(row.get("序号")),
        sector_name=str(row.get("名称") or row.get("行业") or row.get("板块") or ""),
        sector_change_percent=_sector_rank_number(row, "今日涨跌幅", "行业-涨跌幅"),
        net_amount=_sector_rank_number(row, "今日主力净流入-净额", "净额"),
        leading_stock=str(row.get("今日主力净流入最大股") or row.get("领涨股") or "") or None,
    )


def reconcile_capital_flow_day_fields(
    records: list[CapitalFlowRecord], day: str, fields: tuple[str, ...],
) -> tuple[dict[str, float | None], tuple[str, ...]]:
    """Resolve each same-day field independently, without assuming revision order."""
    observations = [record for record in records if record.date == day]
    resolved: dict[str, float | None] = {}
    conflicts: list[str] = []
    for field in fields:
        values = {
            amount for record in observations
            if (amount := observed_flow_amount(getattr(record, field))) is not None
        }
        if len(values) > 1:
            conflicts.append(field)
            resolved[field] = None
        else:
            resolved[field] = next(iter(values), None)
    return resolved, tuple(conflicts)


def summarize_market_fund_flow_day(
    records: list[CapitalFlowRecord], day: str,
) -> tuple[MarketFundFlowSummary, tuple[str, ...]]:
    values, conflicts = reconcile_capital_flow_day_fields(
        records, day, ("main_net_inflow", "main_net_inflow_pct", "super_large_net_inflow",
                       "large_net_inflow", "medium_net_inflow", "small_net_inflow"),
    )
    main = values["main_net_inflow"]
    summary = MarketFundFlowSummary(
        total_main_net_inflow=main,
        avg_main_net_inflow_pct=values["main_net_inflow_pct"],
        total_super_large_net_inflow=values["super_large_net_inflow"],
        total_large_net_inflow=values["large_net_inflow"],
        total_medium_net_inflow=values["medium_net_inflow"],
        total_small_net_inflow=values["small_net_inflow"],
        main_inflow_direction=classify_main_net_flow(main),
    )
    return summary, conflicts


def build_market_fund_flow_summary(records: list[CapitalFlowRecord]) -> MarketFundFlowSummary:
    """Build a summary for the date of the latest selected market record."""
    if not records:
        return MarketFundFlowSummary()
    return summarize_market_fund_flow_day(records, records[-1].date)[0]
