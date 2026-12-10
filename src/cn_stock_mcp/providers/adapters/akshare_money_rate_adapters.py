from __future__ import annotations

import math
from datetime import date, datetime

from cn_stock_mcp.app.models.money_rate import (
    InterbankRateItem,
    RepoRateItem,
    ShiborItem,
)


def parse_observation_day(value: object) -> date | None:
    text = str(value).strip()
    try:
        if len(text) == 8 and text.isascii() and text.isdigit():
            return date.fromisoformat(text)
        if len(text) == 10 and text[4:5] == text[7:8] == "-":
            return date.fromisoformat(text)
        if len(text) > 10 and text[4:5] == text[7:8] == "-" and text[10] in {" ", "T"}:
            return datetime.fromisoformat(text).date()
    except ValueError:
        pass
    return None


def _to_float(value):
    if value is None or value == "":
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def adapt_shibor_row(row: dict) -> ShiborItem:
    return ShiborItem(
        date=str(row.get("日期", "")).strip(),
        overnight=_to_float(row.get("O/N-定价")),
        overnight_change=_to_float(row.get("O/N-涨跌幅")),
        week_1=_to_float(row.get("1W-定价")),
        week_1_change=_to_float(row.get("1W-涨跌幅")),
        week_2=_to_float(row.get("2W-定价")),
        week_2_change=_to_float(row.get("2W-涨跌幅")),
        month_1=_to_float(row.get("1M-定价")),
        month_1_change=_to_float(row.get("1M-涨跌幅")),
        month_3=_to_float(row.get("3M-定价")),
        month_3_change=_to_float(row.get("3M-涨跌幅")),
        month_6=_to_float(row.get("6M-定价")),
        month_6_change=_to_float(row.get("6M-涨跌幅")),
        month_9=_to_float(row.get("9M-定价")),
        month_9_change=_to_float(row.get("9M-涨跌幅")),
        year_1=_to_float(row.get("1Y-定价")),
        year_1_change=_to_float(row.get("1Y-涨跌幅")),
    )


def adapt_interbank_row(row: dict) -> InterbankRateItem:
    return InterbankRateItem(
        date=str(row.get("报告日", "")).strip(),
        rate=_to_float(row.get("利率")),
        change=_to_float(row.get("涨跌")),
    )


def adapt_repo_row(row: dict) -> RepoRateItem:
    return RepoRateItem(
        date=str(row.get("date", "")).strip(),
        FR001=_to_float(row.get("FR001")),
        FR007=_to_float(row.get("FR007")),
        FR014=_to_float(row.get("FR014")),
        FDR001=_to_float(row.get("FDR001")),
        FDR007=_to_float(row.get("FDR007")),
        FDR014=_to_float(row.get("FDR014")),
    )


def build_money_rate_summary_text(
    shibor: list[ShiborItem], interbank: list[InterbankRateItem], repo: list[RepoRateItem],
) -> str:
    parts = []
    if shibor:
        latest = shibor[-1] if shibor else None
        if latest and latest.overnight is not None:
            parts.append(f"SHIBOR O/N {latest.overnight}%")
        parts.append(f"SHIBOR曲线 {len(shibor)} 日")
    if interbank:
        latest = interbank[-1] if interbank else None
        if latest and latest.rate is not None:
            parts.append(f"拆借利率 {latest.rate}%")
    # The source may supply multiple rows for one day. Preserve those rows
    # in the payload, but don't use their arbitrary order as rate evidence.
    rates_by_day: dict[date, set[float]] = {}
    for item in repo:
        day = parse_observation_day(item.date)
        if day is not None:
            rates = rates_by_day.setdefault(day, set())
            if item.FR007 is not None and math.isfinite(item.FR007):
                rates.add(0.0 if item.FR007 == 0 else item.FR007)
    if rates_by_day:
        latest_day = max(rates_by_day)
        latest_rates = rates_by_day[latest_day]
        if len(latest_rates) == 1:
            parts.append(f"FR007 {next(iter(latest_rates))}%")
        elif len(latest_rates) > 1:
            parts.append(f"FR007（{latest_day.isoformat()}）同日记录冲突")
        parts.append(f"回购利率 {len(rates_by_day)} 日")
    if not parts:
        return "无货币市场利率数据"
    return "；".join(parts)
