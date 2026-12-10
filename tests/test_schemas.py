import pytest
from pydantic import ValidationError

from cn_stock_mcp.server.schemas import HotThemeTrackerRequest, MultiTimeframeReviewRequest, WatchlistReviewRequest, StockCandidateScanRequest, SectorRotationReviewRequest, StockHistoryRequest, StockQuoteRequest, TechnicalIndicatorRequest, MarketPoolRequest, StockProfileRequest, EventCalendarRequest, SectorLeadersRequest


def test_stock_history_interval_alias_normalization():
    req = StockHistoryRequest(symbol="000001.SH", sec_type="index", interval="d")
    assert req.interval == "1d"

    req2 = StockHistoryRequest(symbol="000001.SH", sec_type="index", interval="15")
    assert req2.interval == "15m"


def test_stock_history_rejects_1m_interval():
    with pytest.raises(ValidationError) as exc:
        StockHistoryRequest(symbol="000001.SH", sec_type="index", interval="1m")
    assert "1m is not supported" in str(exc.value)


def test_monthly_canonical_interval_1M_is_accepted():
    req = StockHistoryRequest(symbol="000001.SH", sec_type="index", interval="1M")
    assert req.interval == "1M"


def test_stock_quote_rejects_unknown_fields_and_deduplicates_symbols():
    request = StockQuoteRequest(symbols=["600519.SH", " 600519.SH "], fields=["price", "price"])
    assert request.symbols == ["600519.SH"]
    assert request.fields == ["price"]
    with pytest.raises(ValidationError, match="unknown quote fields"):
        StockQuoteRequest(symbols=["600519.SH"], fields=["not_a_field"])


def test_technical_indicator_alias_normalization():
    req = TechnicalIndicatorRequest(symbol="000001.SH", sec_type="index", interval="m", indicator="MACD")
    assert req.interval == "1M"
    assert req.indicator == "macd"


def test_technical_indicator_rejects_1m_interval():
    with pytest.raises(ValidationError) as exc:
        TechnicalIndicatorRequest(symbol="000001.SH", sec_type="index", interval="1m", indicator="macd")

    assert "1m is not supported" in str(exc.value)


def test_sector_rotation_review_rejects_duplicate_or_blank_sector_list():
    with pytest.raises(ValidationError) as exc:
        SectorRotationReviewRequest(sector_names=["电力设备", " 电力设备 ", ""], trade_date="2026-05-06")

    assert "at least 2 distinct" in str(exc.value)


def test_stock_candidate_scan_requires_one_universe_source():
    with pytest.raises(ValidationError) as exc:
        StockCandidateScanRequest()

    assert "at least one of symbols/sector_names/pool_type" in str(exc.value)


def test_stock_candidate_scan_normalizes_pool_and_deduplicates_inputs():
    req = StockCandidateScanRequest(
        symbols=["600519.SH", "600519.SH", " 000001.SZ "],
        sector_names=[" 1000信息 ", "1000信息", "1000工业"],
        pool_type="涨停",
        trade_date="2026-05-06",
    )

    assert req.pool_type == "limit_up"
    assert req.symbols == ["600519.SH", "000001.SZ"]
    assert req.sector_names == ["1000信息", "1000工业"]


def test_ranked_only_return_mode_is_part_of_public_candidate_and_watchlist_contract():
    candidate = StockCandidateScanRequest(symbols=["600519.SH"], return_mode="ranked_only")
    watchlist = WatchlistReviewRequest(symbols=["600519.SH"], return_mode="ranked_only")

    assert candidate.return_mode == "ranked_only"
    assert watchlist.return_mode == "ranked_only"


def test_market_pool_request_supports_new_pool_aliases():
    sub_new = MarketPoolRequest(pool_type="次新")
    broken_limit = MarketPoolRequest(pool_type="zbgc")

    assert sub_new.pool_type == "sub_new"
    assert broken_limit.pool_type == "broken_limit"


def test_watchlist_review_normalizes_symbols_and_defaults_trade_date():
    req = WatchlistReviewRequest(symbols=[" 600519.SH ", "600519.SH", "000001.SZ"], watchlist_name="  核心池  ")
    assert req.symbols == ["600519.SH", "000001.SZ"]
    assert req.watchlist_name == "核心池"
    assert req.trade_date is not None


def test_watchlist_review_rejects_trade_date_with_range():
    with pytest.raises(ValidationError) as exc:
        WatchlistReviewRequest(symbols=["600519.SH"], trade_date="2026-05-06", start_date="2026-04-01", end_date="2026-05-01")

    assert "trade_date cannot be combined" in str(exc.value)


def test_multi_timeframe_review_normalizes_intervals_and_defaults_indicators():
    req = MultiTimeframeReviewRequest(symbol="600519.SH", intervals=["15", "d", "w", "15"])
    assert req.intervals == ["15m", "1d", "1w"]
    assert req.indicators == ["macd", "ma", "kdj"]


def test_multi_timeframe_review_requires_two_distinct_intervals():
    with pytest.raises(ValidationError) as exc:
        MultiTimeframeReviewRequest(symbol="600519.SH", intervals=["d", "1d"])

    assert "at least 2 distinct" in str(exc.value)


def test_stock_candidate_scan_request_new_filter_fields():
    from cn_stock_mcp.server.schemas import StockCandidateScanRequest

    req = StockCandidateScanRequest(
        symbols=["600519.SH"],
        require_source_tags=[" pool:strong ", "pool:strong"],
        exclude_risk_flags=[" weak_relative_strength ", ""],
        min_up_streak=2,
        max_down_streak=3,
    )

    assert req.require_source_tags == ["pool:strong"]
    assert req.exclude_risk_flags == ["weak_relative_strength"]


def test_stock_candidate_scan_request_reason_tag_filters():
    from cn_stock_mcp.server.schemas import StockCandidateScanRequest

    req = StockCandidateScanRequest(
        symbols=["600519.SH"],
        must_have_reason_tags=[" strong_return ", "high_volume", "strong_return"],
        exclude_reason_tags=[" slight_positive_return ", ""],
    )

    assert req.must_have_reason_tags == ["strong_return", "high_volume"]
    assert req.exclude_reason_tags == ["slight_positive_return"]


def test_hot_theme_tracker_request_requires_two_distinct_sector_names_when_provided():
    with pytest.raises(ValidationError) as exc:
        HotThemeTrackerRequest(sector_names=["1000信息", " 1000信息 "])

    assert "at least 2 distinct" in str(exc.value)


def test_stock_profile_request_supports_valuation_include():
    req = StockProfileRequest(symbol='000001.SZ', include=['profile', 'valuation'])
    assert req.include == ['profile', 'valuation']


def test_event_calendar_request_validation():
    req = EventCalendarRequest(symbols=["600519.SH"], event_types=["dividend", "dividend", "unlock"], start_date="2026-05-01", end_date="2026-05-31")
    assert req.event_types == ["dividend", "unlock"]


def test_sector_leaders_request_defaults():
    req = SectorLeadersRequest(sector_name="1000信息")
    assert req.top_n == 3
    assert req.trade_date is not None


def test_event_calendar_request_next_event_only():
    req = EventCalendarRequest(symbols=["600519.SH"], next_event_only=True)
    assert req.next_event_only is True


def test_event_calendar_request_event_priority():
    req = EventCalendarRequest(symbols=["600519.SH"], event_priority=["unlock", "dividend", "unlock"])
    assert req.event_priority == ["unlock", "dividend"]


@pytest.mark.parametrize("value", ["2026-05-07", "20260507", " 20260507 "])
def test_market_pool_schema_canonicalizes_supported_date_formats(value):
    assert MarketPoolRequest(pool_type="limit_up", trade_date=value).trade_date == "2026-05-07"


@pytest.mark.parametrize("value", ["2026-02-30", "2026-W19-4", "2026-05-07T00:00:00", ""])
def test_market_pool_schema_rejects_invalid_date_or_other_iso_forms(value):
    with pytest.raises(ValidationError) as failure:
        MarketPoolRequest(pool_type="limit_up", trade_date=value)
    assert failure.value.errors()[0]["loc"] == ("trade_date",)


@pytest.mark.parametrize("value", ["2026-05-08", "20260508", " 20260508 "])
def test_market_brief_schema_canonicalizes_historical_trade_date(value):
    from cn_stock_mcp.server.schemas import MarketBriefRequest

    assert MarketBriefRequest(trade_date=value).trade_date == "2026-05-08"


@pytest.mark.parametrize("value", ["", "   ", "2026-02-30", "20260230", "tomorrow", "2026-05-08T12:00:00", "2026-W19-5"])
def test_market_brief_schema_rejects_invalid_explicit_trade_dates(value):
    from cn_stock_mcp.server.schemas import MarketBriefRequest

    with pytest.raises(ValidationError) as failure:
        MarketBriefRequest(trade_date=value)
    assert failure.value.errors()[0]["loc"] == ("trade_date",)


def test_market_brief_schema_keeps_omitted_and_null_trade_date_for_realtime():
    from cn_stock_mcp.server.schemas import MarketBriefRequest

    assert MarketBriefRequest().trade_date is None
    assert MarketBriefRequest(trade_date=None).trade_date is None


@pytest.mark.parametrize("date_args", [{}, {"trade_date": None}])
def test_watchlist_review_default_uses_one_shanghai_day(monkeypatch, date_args):
    from datetime import datetime

    from cn_stock_mcp.server.schema_defs import _analytics

    calls = []

    def market_clock():
        calls.append(True)
        return datetime.fromisoformat("2026-05-08T00:05:00+08:00")

    monkeypatch.setattr(_analytics, "as_shanghai_time", market_clock, raising=False)
    req = WatchlistReviewRequest(symbols=["600001.SH", "600002.SH"], **date_args)
    assert req.trade_date == "2026-05-08"
    assert calls == [True]


def test_watchlist_review_explicit_date_or_range_does_not_use_default_clock(monkeypatch):
    from cn_stock_mcp.server.schema_defs import _analytics

    def unexpected_clock():
        pytest.fail("explicit watchlist date or range must not use the default clock")

    monkeypatch.setattr(_analytics, "as_shanghai_time", unexpected_clock, raising=False)
    symbols = ["600001.SH", "600002.SH"]
    assert WatchlistReviewRequest(symbols=symbols, trade_date="20260508").trade_date == "20260508"
    range_request = WatchlistReviewRequest(symbols=symbols, start_date="20260509", end_date="2026-05-13")
    assert (range_request.trade_date, range_request.start_date, range_request.end_date) == (None, "20260509", "2026-05-13")
    with pytest.raises(ValidationError, match="day is out of range"):
        WatchlistReviewRequest(symbols=symbols, trade_date="2026-02-30")
