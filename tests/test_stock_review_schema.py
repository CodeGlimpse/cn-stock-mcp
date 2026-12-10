import pytest

from cn_stock_mcp.server.schemas import StockReviewBatchRequest, StockReviewRequest


def test_stock_review_request_defaults_trade_date_when_empty():
    req = StockReviewRequest(symbol="600519.SH")
    assert req.trade_date is not None
    assert req.start_date is None
    assert req.end_date is None


def test_stock_review_request_rejects_trade_date_with_range():
    try:
        StockReviewRequest(symbol="600519.SH", trade_date="2026-05-01", start_date="2026-04-01", end_date="2026-05-01")
        assert False, "expected validation error"
    except Exception as exc:
        assert "trade_date cannot be combined" in str(exc)


@pytest.mark.parametrize(("model", "fields"), [
    (StockReviewRequest, {"symbol": "600519.SH"}),
    (StockReviewBatchRequest, {"symbols": ["600519.SH", "600001.SH"]}),
])
@pytest.mark.parametrize(("utc_hour", "expected"), [(15, "2026-05-07"), (16, "2026-05-08")])
def test_stock_review_default_date_is_shanghai_day(monkeypatch, model, fields, utc_hour, expected):
    from datetime import date, datetime

    from cn_stock_mcp.app.services import market_session
    from cn_stock_mcp.server.schema_defs import _helpers

    clock = datetime.fromisoformat(f"2026-05-07T{utc_hour:02d}:05:00+00:00")

    class HostDate(date):
        @classmethod
        def today(cls):
            return clock.date()

    class MarketClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return clock.astimezone(tz) if tz else clock.replace(tzinfo=None)

    monkeypatch.setattr(_helpers, "dt_date", HostDate)
    monkeypatch.setattr(market_session, "datetime", MarketClock)
    assert model(**fields).trade_date == expected
    assert model(**fields, trade_date=None).trade_date == expected


@pytest.mark.parametrize(("model", "fields"), [
    (StockReviewRequest, {"symbol": "600519.SH"}),
    (StockReviewBatchRequest, {"symbols": ["600519.SH", "600001.SH"]}),
])
def test_stock_review_explicit_dates_do_not_consult_default_clock(monkeypatch, model, fields):
    from cn_stock_mcp.server.schema_defs import _stock

    def unexpected_clock():
        pytest.fail("explicit date or range must not use the default clock")

    monkeypatch.setattr(_stock, "as_shanghai_time", unexpected_clock)
    assert model(**fields, trade_date="20260508").trade_date == "20260508"
    date_range = model(**fields, start_date="20260508", end_date="2026-05-13")
    assert (date_range.trade_date, date_range.start_date, date_range.end_date) == (None, "20260508", "2026-05-13")
    with pytest.raises(ValueError, match="day is out of range"):
        model(**fields, trade_date="2026-02-30")
