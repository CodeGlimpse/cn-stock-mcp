from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from math import isfinite

from cn_stock_mcp.app.models.derivatives_data import (
    FuturesHistItem,
    FuturesSpotItem,
    OptionContractItem,
    QVIXItem,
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


def _daily_history_date(value: object) -> str | None:
    # The SDK emits dates for QVIX and YYYY-MM-DD strings for Sina
    # daily futures. Reject NaT, impossible dates and misleading prefixes.
    day = str(value).strip()
    try:
        return day if date.fromisoformat(day).isoformat() == day else None
    except ValueError:
        return None


# ── Futures Spot ──────────────────────────────────────────────────

def adapt_futures_spot_row(row: dict) -> FuturesSpotItem:
    """Adapt a row from ak.futures_zh_realtime()."""
    return FuturesSpotItem(
        symbol=str(row.get("symbol", "")),
        exchange=str(row.get("exchange", "")) or None,
        name=str(row.get("name", "")) or None,
        price=_to_float(row.get("trade")),
        settlement=_to_float(row.get("settlement")),
        prev_settlement=_to_float(row.get("prevsettlement")) or _to_float(row.get("presettlement")),
        open=_to_float(row.get("open")),
        high=_to_float(row.get("high")),
        low=_to_float(row.get("low")),
        close=_to_float(row.get("close")),
        volume=_to_float(row.get("volume")),
        position=_to_float(row.get("position")),
        change_percent=_to_float(row.get("changepercent")),
        trade_date=str(row.get("tradedate", ""))[:10] or None,
        tick_time=str(row.get("ticktime", "")) or None,
    )


# ── Futures History ───────────────────────────────────────────────

def adapt_futures_hist_row(row: dict) -> FuturesHistItem | None:
    """Adapt a row from ak.futures_zh_daily_sina()."""
    day = _daily_history_date(row.get("date"))
    if day is None:
        return None
    return FuturesHistItem(
        date=day,
        open=_to_float(row.get("open")),
        high=_to_float(row.get("high")),
        low=_to_float(row.get("low")),
        close=_to_float(row.get("close")),
        volume=_to_float(row.get("volume")),
        position=_to_float(row.get("hold")),
        settle=_to_float(row.get("settle")),
    )


# ── Option List (SSE) ─────────────────────────────────────────────

def _option_label(value) -> str | None:
    if value is None:
        return None
    label = str(value).strip()
    return label if label and label.lower() not in {"nan", "nat", "none", "--", "-"} else None


def adapt_option_sse_row(row: dict) -> OptionContractItem:
    """Adapt a row from ak.option_current_day_sse()."""
    return OptionContractItem(
        code=str(row.get("合约编码", "")),
        contract_code=str(row.get("合约交易代码", "")) or None,
        name=str(row.get("合约简称", "")) or None,
        underlying=str(row.get("标的券名称及代码", "")) or None,
        option_type=_option_label(row.get("类型")),
        strike=_to_float(row.get("行权价")),
        unit=_to_int(row.get("合约单位")),
        expire_date=str(row.get("到期日", ""))[:10] or None,
        exchange="SSE",
    )


# ── Option List (SZSE) ───────────────────────────────────────────

def adapt_option_szse_row(row: dict) -> OptionContractItem:
    """Adapt a row from ak.option_current_day_szse()."""
    return OptionContractItem(
        code=str(row.get("合约编码", "")),
        contract_code=str(row.get("合约代码", "")) or None,
        name=str(row.get("合约简称", "")) or None,
        underlying=str(row.get("标的证券简称(代码)", "")) or None,
        option_type=_option_label(row.get("合约类型")),
        strike=_to_float(row.get("行权价")),
        unit=_to_int(row.get("合约单位")),
        expire_date=str(row.get("到期日", ""))[:10] or None,
        exchange="SZSE",
        upper_limit=_to_float(row.get("涨停价格")),
        lower_limit=_to_float(row.get("跌停价格")),
        prev_settle=_to_float(row.get("前结算价")),
        total_position=_to_float(row.get("合约总持仓")),
    )


# ── QVIX ─────────────────────────────────────────────────────────

def adapt_qvix_row(row: dict) -> QVIXItem | None:
    """Adapt a row from ak.index_option_*_qvix()."""
    day = _daily_history_date(row.get("date"))
    if day is None:
        return None
    return QVIXItem(
        date=day,
        open=_to_float(row.get("open")),
        high=_to_float(row.get("high")),
        low=_to_float(row.get("low")),
        close=_to_float(row.get("close")),
    )


# ── Summary ───────────────────────────────────────────────────────

def _latest_daily_close(
    history: Sequence[FuturesHistItem | QVIXItem],
) -> tuple[str, float | None, bool]:
    latest_day = history[-1].date
    closes = {
        0.0 if item.close == 0 else item.close
        for item in history
        if item.date == latest_day and item.close is not None and isfinite(item.close)
    }
    if len(closes) > 1:
        return latest_day, None, True
    return latest_day, next(iter(closes), None), False


def build_derivatives_summary_text(
    futures_spot: list[FuturesSpotItem],
    futures_hist: list[FuturesHistItem],
    option_list: list[OptionContractItem],
    qvix: list[QVIXItem],
) -> str:
    parts: list[str] = []

    if futures_spot:
        up = [f for f in futures_spot if f.change_percent is not None and f.change_percent > 0]
        down = [f for f in futures_spot if f.change_percent is not None and f.change_percent < 0]
        parts.append(f"PTA期货行情样本{len(futures_spot)}条（上涨{len(up)}条、下跌{len(down)}条）")

    if futures_hist:
        day, close, conflict = _latest_daily_close(futures_hist)
        if conflict:
            parts.append(f"最新收盘（{day}）同日记录冲突，未采用")
        elif close is not None:
            parts.append(f"最新收盘{close}")

    if option_list:
        call = sum(o.side == "call" for o in option_list)
        put = sum(o.side == "put" for o in option_list)
        unknown = len(option_list) - call - put
        counts = f"购{call}/沽{put}"
        if unknown:
            counts += f"/未知{unknown}"
        parts.append(f"期权合约{len(option_list)}只({counts})")

    if qvix:
        day, close, conflict = _latest_daily_close(qvix)
        if conflict:
            parts.append(f"QVIX收盘（{day}）同日记录冲突，未采用")
        elif close is not None:
            parts.append(f"QVIX{close:.2f}")

    return "，".join(parts) if parts else "衍生品数据暂无"
