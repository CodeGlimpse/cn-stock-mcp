from collections.abc import Iterable, Mapping
from math import isfinite

from pydantic import BaseModel


class Bar(BaseModel):
    time: str
    open: float | None = None
    high: float | None = None
    low: float | None = None
    close: float | None = None
    volume: float | None = None
    turnover: float | None = None
    prev_close: float | None = None


def has_observed_daily_bar(bar) -> bool:
    """A timestamp or previous close alone does not establish a day's observation."""
    for field in ("open", "high", "low", "close", "volume", "turnover"):
        value = bar.get(field) if isinstance(bar, Mapping) else getattr(bar, field, None)
        if type(value) in (int, float) and isfinite(value):
            return True
    return False


def observed_trade_total(values: Iterable[float | None]) -> float | None:
    """Sum a field only when every supplied constituent has observed evidence."""
    total = 0.0
    found = False
    for value in values:
        if value is None or not isfinite(value) or value < 0:
            return None
        total += value
        found = True
    return total if found and isfinite(total) else None
