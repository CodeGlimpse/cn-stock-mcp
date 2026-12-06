from collections.abc import Iterable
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
