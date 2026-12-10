from __future__ import annotations

from datetime import date
from math import isfinite

from cn_stock_mcp.app.services.market_session import as_shanghai_time

from cn_stock_mcp.app.models.profile import (
    StockProfile,
    DividendRecord,
    UnlockRecord,
    QuarterProfit,
)


def _to_float(value):
    if value is None or value == "" or value == "--":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _parse_concepts(idea: str | None) -> list[str]:
    if not idea:
        return []
    return [c.strip() for c in idea.split(",") if c.strip()]


def adapt_zhitu_profile(raw: dict, symbol: str) -> StockProfile:
    return StockProfile(
        symbol=symbol,
        name=raw.get("name"),
        ename=raw.get("ename"),
        market=raw.get("market"),
        list_date=raw.get("ldate"),
        issue_price=raw.get("sprice"),
        registered_capital=raw.get("rprice"),
        industry=raw.get("instype"),
        organization_type=raw.get("organ"),
        business_scope=raw.get("bscope"),
        description=raw.get("desc"),
        concepts=_parse_concepts(raw.get("idea")),
        address=raw.get("addr"),
        office_address=raw.get("oaddr"),
        website=raw.get("site"),
        email=raw.get("email"),
        phone=raw.get("phone"),
        secretary=raw.get("secre"),
        source="zhitu",
    )


def adapt_zhitu_dividend(raw: dict) -> DividendRecord:
    return DividendRecord(
        announce_date=raw.get("sdate"),
        bonus_per_10=_to_float(raw.get("give")),
        transfer_per_10=_to_float(raw.get("change")),
        dividend_per_10=_to_float(raw.get("send")),
        progress=raw.get("line"),
        ex_dividend_date=raw.get("cdate") if raw.get("cdate") and raw.get("cdate") != "--" else None,
        record_date=raw.get("edate") if raw.get("edate") and raw.get("edate") != "--" else None,
    )


def adapt_zhitu_unlock(raw: dict) -> UnlockRecord:
    amount = _to_float(raw.get("ramount"))
    value = _to_float(raw.get("rprice"))
    return UnlockRecord(
        unlock_date=raw.get("rdate"),
        unlock_amount=amount if amount is not None and isfinite(amount) else None,
        unlock_amount_unit="shares_10K",
        # The source reports unlocked float market value, not a stock price.
        unlock_value=value if value is not None and isfinite(value) else None,
        unlock_value_unit="CNY_100M",
        batch=raw.get("batch"),
        announce_date=raw.get("pdate"),
    )


def adapt_zhitu_quarter_profit(raw: dict) -> QuarterProfit:
    return QuarterProfit(
        period=raw.get("date"),
        revenue=_to_float(raw.get("reven")),
        net_profit=_to_float(raw.get("nprof")),
        eps=_to_float(raw.get("eps")),
    )


def build_dividend_summary(dividends: list[DividendRecord]) -> dict:
    if not dividends:
        return {"total_years": 0, "avg_dividend_per_10": None, "dividend_years": []}

    dividend_values = [d.dividend_per_10 for d in dividends if d.dividend_per_10 is not None and d.dividend_per_10 > 0]
    dividend_years = sorted(set(
        d.announce_date[:4] for d in dividends
        if d.announce_date and d.dividend_per_10 is not None and d.dividend_per_10 > 0
    ))

    return {
        "total_years": len(dividend_years),
        "avg_dividend_per_10": (sum(dividend_values) / len(dividend_values)) if dividend_values else None,
        "dividend_years": dividend_years,
        "latest_dividend": dividends[0].model_dump() if dividends else None,
    }


def build_unlock_risk(unlocks: list[UnlockRecord]) -> dict:
    """Summarize reported schedule rows on or after the Shanghai calendar day.

    A dated row evidences a schedule, not proof shares have been released.
    The value total covers only upcoming rows with known dates.
    """
    today = as_shanghai_time().date()
    dated = []
    unknown_date_count = 0
    for item in unlocks:
        try:
            release_date = date.fromisoformat(item.unlock_date) if item.unlock_date else None
        except ValueError:
            release_date = None
        if release_date is None:
            # An announcement or batch record without a usable schedule
            # cannot establish that the unlock is already past or absent.
            unknown_date_count += 1
        elif release_date >= today:
            dated.append((release_date, item))

    dated.sort(key=lambda pair: pair[0])
    upcoming = [item for _, item in dated]
    values = [item.unlock_value for item in upcoming]
    total_value = None
    if values and all(value is not None and isfinite(value) and value >= 0 for value in values):
        summed = sum(values)
        total_value = summed if isfinite(summed) else None
    reported_units = {item.unlock_value_unit for item in upcoming}
    total_unit = next(iter(reported_units)) if total_value is not None and len(reported_units) == 1 else None

    return {
        "has_future_unlock": True if upcoming else (None if unknown_date_count else False),
        "total_unlock_value": total_value,
        "total_unlock_value_unit": total_unit,
        "total_unlock_value_scope": "dated_upcoming_records",
        "upcoming_count": len(upcoming),
        "upcoming_unlocks": [u.model_dump() for u in upcoming[:5]],
        "unknown_unlock_date_count": unknown_date_count,
    }
