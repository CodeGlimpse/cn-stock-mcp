from __future__ import annotations

from math import isfinite

from cn_stock_mcp.app.models.bar import Bar
from cn_stock_mcp.app.models.market_pool import MarketPoolItem
from cn_stock_mcp.app.models.quote import Quote
from cn_stock_mcp.infra.time_utils import detect_board, normalize_symbol, normalize_time_string


def _to_float(value):
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _first_observed_quote_metric(row: dict, *keys: str) -> float | None:
    # A zero can be an observed change, activity amount, ratio or valuation
    # metric. Pick by evidence rather than the truthiness of a source value.
    for key in keys:
        value = row.get(key)
        if value is None or isinstance(value, bool):
            continue
        try:
            observed = float(value)
        except (TypeError, ValueError, OverflowError):
            continue
        if isfinite(observed):
            return observed
    return None


def adapt_akshare_quote_row(row: dict, symbol: str, sec_type: str) -> Quote:
    return Quote(
        symbol=symbol,
        name=row.get("名称") or row.get("name") or row.get("证券简称"),
        market="CN",
        exchange=symbol.split(".", 1)[1] if "." in symbol else None,
        board=detect_board(symbol, sec_type),
        sec_type=sec_type,  # type: ignore[arg-type]
        price=_to_float(row.get("最新价") or row.get("price")),
        open=_to_float(row.get("今开") or row.get("开盘") or row.get("open")),
        high=_to_float(row.get("最高") or row.get("high")),
        low=_to_float(row.get("最低") or row.get("low")),
        prev_close=_to_float(row.get("昨收") or row.get("prev_close")),
        change=_first_observed_quote_metric(row, "涨跌额", "change"),
        change_percent=_first_observed_quote_metric(row, "涨跌幅", "change_percent"),
        amplitude=_first_observed_quote_metric(row, "振幅", "amplitude"),
        volume=_first_observed_quote_metric(row, "成交量", "volume"),
        turnover=_first_observed_quote_metric(row, "成交额", "turnover"),
        turnover_rate=_first_observed_quote_metric(row, "换手率", "turnover_rate"),
        pe=_to_float(row.get("市盈率-动态") or row.get("市盈率") or row.get("pe")),
        pb=_first_observed_quote_metric(row, "市净率", "pb"),
        market_cap=_to_float(row.get("总市值") or row.get("market_cap")),
        float_market_cap=_to_float(row.get("流通市值") or row.get("float_market_cap")),
        timestamp=normalize_time_string(row.get("时间") or row.get("timestamp")),
        source="akshare",
    )


def adapt_akshare_overview_index(row: dict, symbol: str) -> Quote | None:
    """Convert a confirmed major index row without inventing a source timestamp."""
    fields = {
        "price": "最新价", "open": "今开", "high": "最高", "low": "最低",
        "prev_close": "昨收", "change": "涨跌额", "change_percent": "涨跌幅",
        "amplitude": "振幅", "volume": "成交量", "turnover": "成交额",
    }
    values = {}
    for field, source_field in fields.items():
        number = _to_float(row.get(source_field))
        values[field] = number if number is not None and isfinite(number) else None
    if values["price"] is None or values["price"] <= 0:
        return None
    return Quote(
        symbol=symbol,
        name=row["名称"],
        exchange=symbol.split(".")[-1],
        sec_type="index",
        source="akshare",
        **values,
    )


def adapt_akshare_bar_row(row: dict) -> Bar:
    return Bar(
        time=normalize_time_string(row.get("日期") or row.get("时间") or row.get("date") or row.get("time")) or "",
        open=_to_float(row.get("开盘") or row.get("open")),
        high=_to_float(row.get("最高") or row.get("high")),
        low=_to_float(row.get("最低") or row.get("low")),
        close=_to_float(row.get("收盘") or row.get("close")),
        volume=_to_float(row.get("成交量") or row.get("volume")),
        turnover=_to_float(row.get("成交额") or row.get("turnover")),
        prev_close=_to_float(row.get("前收") or row.get("prev_close")),
    )


def akshare_history_trade_total(row: dict, *keys: str) -> float | None:
    """Return the first measured nonnegative total, including zero."""
    for key in keys:
        value = row.get(key)
        if isinstance(value, bool):
            continue
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError):
            continue
        if isfinite(number) and number >= 0:
            return number
    return None


def adapt_akshare_tx_bar_row(row: dict) -> Bar:
    return Bar(
        time=normalize_time_string(row.get("date") or row.get("日期") or row.get("time") or row.get("时间")) or "",
        open=_to_float(row.get("open") or row.get("开盘")),
        high=_to_float(row.get("high") or row.get("最高")),
        low=_to_float(row.get("low") or row.get("最低")),
        close=_to_float(row.get("close") or row.get("收盘")),
        volume=akshare_history_trade_total(row, "volume", "成交量"),
        turnover=akshare_history_trade_total(row, "amount", "成交额"),
        prev_close=_to_float(row.get("prev_close") or row.get("前收")),
    )



def _pool_streak_count(value) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value >= 0 else None
    try:
        count = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not isfinite(count) or count < 0 or not count.is_integer():
        return None
    return int(count)


def adapt_akshare_market_pool_row(row: dict, pool_type: str) -> MarketPoolItem:
    """Adapt an EastMoney limit-pool row to the provider-neutral model."""

    code = str(row.get("代码") or row.get("code") or "").strip()
    symbol = normalize_symbol(code)
    return MarketPoolItem(
        symbol=symbol,
        name=str(row.get("名称") or row.get("name") or ""),
        price=_to_float(row.get("最新价") or row.get("price")),
        change_percent=_first_observed_quote_metric(row, "涨跌幅", "change_percent"),
        turnover=_first_observed_quote_metric(row, "成交额", "turnover"),
        turnover_rate=_first_observed_quote_metric(row, "换手率", "转手率", "turnover_rate"),
        market_cap=_to_float(row.get("总市值") or row.get("market_cap")),
        float_market_cap=_to_float(row.get("流通市值") or row.get("float_market_cap")),
        extra={
            "pool_type": pool_type,
            "limit_price": _to_float(row.get("涨停价") or row.get("limit_price")),
            "limit_count": _pool_streak_count(row.get("连板数")),
            **({"stat": row["涨停统计"]} if "涨停统计" in row else {}),
            "first_limit_time": row.get("首次封板时间"),
            "last_limit_time": row.get("最后封板时间"),
            "industry": row.get("所属行业") or row.get("industry"),
        },
    )
