from __future__ import annotations

from math import isfinite

from cn_stock_mcp.app.models.orderbook import OrderBook, OrderBookLevel
from cn_stock_mcp.app.models.quote import Quote
from cn_stock_mcp.infra.time_utils import detect_board, normalize_time_string


def _to_float(value):
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _observed_quote_number(value) -> float | None:
    # bool is a subclass of int, but a provider placeholder is not a
    # measured zero or one. One invalid field must not discard its row.
    if isinstance(value, bool):
        return None
    try:
        number = _to_float(value)
    except OverflowError:
        return None
    return number if number is not None and isfinite(number) else None


def adapt_zhitu_quote(raw: dict, symbol: str, sec_type: str, exchange: str | None = None, board: str | None = None) -> Quote:
    return Quote(
        symbol=symbol,
        name=None,
        market="CN",
        exchange=exchange,
        board=board or detect_board(symbol, sec_type),
        sec_type=sec_type,
        price=_observed_quote_number(raw.get("p")),
        open=_observed_quote_number(raw.get("o")),
        high=_observed_quote_number(raw.get("h")),
        low=_observed_quote_number(raw.get("l")),
        prev_close=_observed_quote_number(raw.get("yc")),
        change=_observed_quote_number(raw.get("ud")),
        change_percent=_observed_quote_number(raw.get("pc")),
        amplitude=_observed_quote_number(raw.get("zf")),
        volume=_observed_quote_number(raw.get("v") if raw.get("v") is not None else raw.get("tv")),
        turnover=_observed_quote_number(raw.get("cje")),
        turnover_rate=_observed_quote_number(raw.get("tr") if raw.get("tr") is not None else raw.get("hs")),
        pe=_observed_quote_number(raw.get("pe")),
        pb=_observed_quote_number(raw.get("pb_ratio") if raw.get("pb_ratio") is not None else raw.get("sjl")),
        market_cap=_observed_quote_number(raw.get("sz") if raw.get("sz") is not None else raw.get("zsz")),
        float_market_cap=_observed_quote_number(raw.get("lt")),
        currency="CNY",
        trading_status=None,
        timestamp=normalize_time_string(raw.get("t")),
        source="zhitu",
    )


def adapt_zhitu_batch_quote(raw: dict, code: str, exchange: str) -> Quote:
    """Adapt a single item from /hs/public/ssjymore batch response.

    Batch response fields differ slightly from single-quote endpoint:
    - Uses 'dm' for code, 'mc' for name
    - No 'yc' (prev_close), no 'ud' (change), no 't' (timestamp)
    - Has 'fm' (5-min change %), 'lb' (volume ratio)
    """
    symbol = f"{code}.{exchange}"
    return Quote(
        symbol=symbol,
        name=raw.get("mc"),
        market="CN",
        exchange=exchange,
        board=detect_board(symbol, "stock"),
        sec_type="stock",
        price=_observed_quote_number(raw.get("p")),
        open=_observed_quote_number(raw.get("o")),
        high=_observed_quote_number(raw.get("h")),
        low=_observed_quote_number(raw.get("l")),
        prev_close=None,  # batch endpoint does not provide yc
        change=None,  # batch endpoint does not provide ud
        change_percent=_observed_quote_number(raw.get("pc")),
        amplitude=_observed_quote_number(raw.get("zf")),
        volume=_observed_quote_number(raw.get("v")),
        turnover=_observed_quote_number(raw.get("cje")),
        turnover_rate=_observed_quote_number(raw.get("hs")),
        pe=_observed_quote_number(raw.get("pe")),
        pb=_observed_quote_number(raw.get("sjl")),
        market_cap=_observed_quote_number(raw.get("sz")),
        float_market_cap=_observed_quote_number(raw.get("lt")),
        currency="CNY",
        trading_status=None,
        timestamp=None,  # batch endpoint does not provide timestamp
        source="zhitu",
    )


def _orderbook_levels(raw: dict, price_key: str, volume_key: str) -> list[OrderBookLevel]:
    def usable(pairs):
        result = []
        for raw_price, raw_volume in pairs:
            if isinstance(raw_price, bool) or isinstance(raw_volume, bool):
                continue
            try:
                price, volume = _to_float(raw_price), _to_float(raw_volume)
            except OverflowError:
                # An oversized JSON integer is an invalid level, not a bad book.
                continue
            if price is not None and volume is not None and isfinite(price) and isfinite(volume) and price > 0 and volume > 0:
                result.append(OrderBookLevel(price=price, volume=volume))
        return result

    prices, volumes = raw.get(price_key), raw.get(volume_key)
    if isinstance(prices, list) and isinstance(volumes, list):
        levels = usable(zip(prices, volumes))
        if levels:
            return levels
    for separator in ("", "_"):
        levels = usable(
            (raw.get(f"{price_key}{separator}{rank}"), raw.get(f"{volume_key}{separator}{rank}"))
            for rank in range(1, 6)
        )
        if levels:
            return levels
    return []


def adapt_zhitu_orderbook(raw: dict, symbol: str) -> OrderBook:
    return OrderBook(
        symbol=symbol,
        timestamp=normalize_time_string(raw.get("t")),
        bids=_orderbook_levels(raw, "pb", "vb"),
        asks=_orderbook_levels(raw, "ps", "vs"),
        source="zhitu",
    )
