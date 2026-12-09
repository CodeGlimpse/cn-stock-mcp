"""Tests for akshare_margin_trading_adapters: adapt, sort, summary."""
from __future__ import annotations

import pytest

from cn_stock_mcp.app.models.margin_trading import (
    MarginDetailItem,
    MarginSummaryItem,
)
from cn_stock_mcp.providers.adapters.akshare_margin_trading_adapters import (
    adapt_margin_sse_detail_row,
    adapt_margin_sse_summary_row,
    adapt_margin_szse_detail_row,
    adapt_margin_szse_summary_row,
    build_margin_summary_text,
)


# ── SSE Summary ──────────────────────────────────────────────────

class TestAdaptMarginSSESummaryRow:
    def test_basic(self):
        row = {
            "信用交易日期": "20250508",
            "融资余额": 911157862069,
            "融资买入额": 51393706214,
            "融券余量": 1927674798,
            "融券余量金额": 7986207629,
            "融券卖出量": 67795171,
            "融资融券余额": 919144069698,
        }
        item = adapt_margin_sse_summary_row(row)
        assert item.trade_date == "2025-05-08"
        assert item.financing_balance == pytest.approx(911157862069)
        assert item.financing_buy == pytest.approx(51393706214)
        assert item.securities_volume == pytest.approx(1927674798)
        assert item.total_balance == pytest.approx(919144069698)
        assert item.exchange == "SSE"

    def test_date_format(self):
        row = {"信用交易日期": "20250506", "融资余额": 0, "融资买入额": 0,
               "融券余量": 0, "融券余量金额": 0, "融券卖出量": 0, "融资融券余额": 0}
        item = adapt_margin_sse_summary_row(row)
        assert item.trade_date == "2025-05-06"


# ── SZSE Summary ──────────────────────────────────────────────────

class TestAdaptMarginSZSESummaryRow:
    def test_basic(self):
        row = {
            "融资买入额": 641.89,
            "融资余额": 8807.38,
            "融券卖出量": 0.27,
            "融券余量": 6.68,
            "融券余额": 36.22,
            "融资融券余额": 8843.61,
        }
        item = adapt_margin_szse_summary_row(row)
        assert item.financing_balance == pytest.approx(8807.38)
        assert item.total_balance == pytest.approx(8843.61)
        assert item.exchange == "SZSE"


# ── SSE Detail ────────────────────────────────────────────────────

class TestAdaptMarginSSEDetailRow:
    def test_basic(self):
        row = {
            "信用交易日期": "20250508",
            "标的证券代码": "510050",
            "标的证券简称": "50ETF",
            "融资余额": 3070721166,
            "融资买入额": 219558160,
            "融资偿还额": 213157229,
            "融券余量": 14647020,
            "融券卖出量": 4703500,
            "融券偿还量": 3519500,
        }
        item = adapt_margin_sse_detail_row(row)
        assert item.symbol == "510050.SH"
        assert item.name == "50ETF"
        assert item.financing_balance == pytest.approx(3070721166)
        assert item.financing_repay == pytest.approx(213157229)
        assert item.securities_repay == pytest.approx(3519500)
        assert item.exchange == "SSE"


# ── SZSE Detail ───────────────────────────────────────────────────

class TestAdaptMarginSZSEDetailRow:
    def test_basic(self):
        row = {
            "证券代码": "000001",
            "证券简称": "平安银行",
            "融资买入额": 139740114,
            "融资余额": 4664112415,
            "融券卖出量": 77300,
            "融券余量": 387800,
            "融券余额": 4296824,
            "融资融券余额": 4668409239,
        }
        item = adapt_margin_szse_detail_row(row)
        assert item.symbol == "000001.SZ"
        assert item.name == "平安银行"
        assert item.financing_balance == pytest.approx(4664112415)
        assert item.securities_amount == pytest.approx(4296824)
        assert item.total_balance == pytest.approx(4668409239)
        assert item.exchange == "SZSE"


# ── Summary ───────────────────────────────────────────────────────

class TestBuildMarginSummaryText:
    def test_summary_with_balance(self):
        summary = [
            MarginSummaryItem(
                trade_date="2025-05-08",
                financing_balance=911157862069,
                total_balance=919144069698,
                exchange="SSE",
            ),
        ]
        text = build_margin_summary_text(summary, [])
        assert "融资余额9112亿" in text
        assert "两融余额9191亿" in text

    def test_detail_with_top_buy(self):
        detail = [
            MarginDetailItem(symbol="600519.SH", name="贵州茅台", financing_buy=5e8),
            MarginDetailItem(symbol="000001.SZ", name="平安银行", financing_buy=1.4e8),
        ]
        text = build_margin_summary_text([], detail)
        assert "融资买入最多贵州茅台" in text

    def test_szse_small_values(self):
        summary = [
            MarginSummaryItem(financing_balance=8807.38, total_balance=8843.61, exchange="SZSE"),
        ]
        text = build_margin_summary_text(summary, [])
        assert "融资余额8807亿" in text

    def test_empty(self):
        text = build_margin_summary_text([], [])
        assert "暂无" in text


# ── UseCase: partial_failure and errors ───────────────────────────

class TestMarginTradingUseCasePartialFailure:
    def test_partial_failure_when_sse_summary_fails(self):
        from unittest.mock import MagicMock
        from cn_stock_mcp.app.usecases.margin_trading import MarginTradingUseCase

        uc = MarginTradingUseCase()
        provider = MagicMock()
        provider.get_margin_sse_summary.side_effect = Exception("SSE down")
        provider.get_margin_szse_summary.return_value = []
        uc.router.get_provider = lambda name: provider

        req = type("Req", (), {
            "include": ["summary"],
            "trade_date": "2026-05-09",
            "start_date": None,
            "end_date": None,
            "exchange": "both",
            "sort_by": "financing_buy",
            "descending": True,
            "top_n": None,
        })()

        result = uc.execute(req)
        assert result["partial_failure"] is True
        assert len(result["errors"]) == 1
        assert result["errors"][0]["exchange"] == "SSE"
        assert result["errors"][0]["section"] == "summary"

    def test_no_errors_when_all_succeed(self):
        from unittest.mock import MagicMock
        from cn_stock_mcp.app.usecases.margin_trading import MarginTradingUseCase

        uc = MarginTradingUseCase()
        provider = MagicMock()
        provider.get_margin_sse_summary.return_value = []
        provider.get_margin_szse_summary.return_value = []
        uc.router.get_provider = lambda name: provider

        req = type("Req", (), {
            "include": ["summary"],
            "trade_date": "2026-05-09",
            "start_date": None,
            "end_date": None,
            "exchange": "both",
            "sort_by": "financing_buy",
            "descending": True,
            "top_n": None,
        })()

        result = uc.execute(req)
        assert result["partial_failure"] is False
        assert result["errors"] == []

    def test_partial_failure_when_detail_exchange_fails(self):
        from unittest.mock import MagicMock
        from cn_stock_mcp.app.usecases.margin_trading import MarginTradingUseCase

        uc = MarginTradingUseCase()
        provider = MagicMock()
        provider.get_margin_sse_summary.return_value = []
        provider.get_margin_szse_summary.return_value = []
        provider.get_margin_sse_detail.side_effect = Exception("SSE detail down")
        provider.get_margin_szse_detail.return_value = []
        uc.router.get_provider = lambda name: provider

        req = type("Req", (), {
            "include": ["summary", "detail"],
            "trade_date": "2026-05-09",
            "start_date": None,
            "end_date": None,
            "exchange": "both",
            "sort_by": "financing_buy",
            "descending": True,
            "top_n": 10,
        })()

        result = uc.execute(req)
        assert result["partial_failure"] is True
        assert any(e["section"] == "detail" for e in result["errors"])


def test_margin_same_date_range_uses_requested_day_in_every_section(monkeypatch):
    from unittest.mock import MagicMock
    from cn_stock_mcp.app.usecases.margin_trading import MarginTradingUseCase
    from cn_stock_mcp.server.schemas import MarginTradingRequest

    provider = MagicMock()
    use_case = MarginTradingUseCase()
    monkeypatch.setattr(use_case.router, "get_provider", lambda _: provider)
    result = use_case.execute(MarginTradingRequest(start_date="2020-04-09", end_date="20200409"))
    assert not result["partial_failure"]
    provider.get_margin_sse_summary.assert_called_once_with(start_date="20200409", end_date="20200409")
    provider.get_margin_sse_detail.assert_called_once_with(date="20200409")
    provider.get_margin_szse_summary.assert_called_once_with(date="20200409")
    provider.get_margin_szse_detail.assert_called_once_with(date="20200409")


def test_margin_multiday_range_requires_sse_summary_only():
    import pytest
    from pydantic import ValidationError
    from cn_stock_mcp.server.schemas import MarginTradingRequest

    bounds = {"start_date": "2020-04-09", "end_date": "2020-04-10"}
    req = MarginTradingRequest(**bounds, exchange="SSE", include=["summary"])
    assert req.start_date == "2020-04-09" and req.end_date == "2020-04-10"
    for exchange, include in [("both", ["summary", "detail"]), ("SSE", ["detail"]), ("SZSE", ["summary"])]:
        with pytest.raises(ValidationError, match="only supported for SSE summary"):
            MarginTradingRequest(**bounds, exchange=exchange, include=include)


def test_margin_summary_uses_source_units_and_preserves_both_market_scopes():
    summary = [
        adapt_margin_sse_summary_row({"信用交易日期": "20260508", "融资余额": 50000000, "融资融券余额": 61000000}),
        adapt_margin_sse_summary_row({"信用交易日期": "20260507", "融资余额": 75000000, "融资融券余额": 79000000}),
        adapt_margin_szse_summary_row({"融资余额": 0.5, "融资融券余额": 0.61}),
    ]
    text = build_margin_summary_text(summary, [])
    assert "上交所2026-05-08" in text and "融资余额50000000元" in text
    assert "融资余额75000000元" not in text
    assert "深交所" in text and "融资余额0.5亿" in text
    assert summary[0].financing_balance == 50000000
    assert summary[0].amount_unit == "CNY"
    assert summary[2].financing_balance == 0.5
    assert summary[2].amount_unit == "CNY_100M"
    assert summary[2].volume_unit == "shares_or_units_100M"


@pytest.mark.parametrize(("value", "expected"), [
    ("2026-W19-5", None),
    ("2026-05-08oops", None),
    ("2026-02-30", None),
    ("20260508", "2026-05-08"),
    ("2026-05-08", "2026-05-08"),
])
def test_margin_sse_requires_calendar_date_field(value, expected):
    assert adapt_margin_sse_summary_row({"信用交易日期": value}).trade_date == expected


@pytest.mark.parametrize(("yuan", "expected"), [
    (0.5, "融资余额0.5元"),
    (0.000001, "融资余额0.000001元"),
    (0, "融资余额0元"),
    (50000000, "融资余额50000000元"),
])
def test_margin_sse_small_amounts_do_not_round_to_false_zero(yuan, expected):
    row = adapt_margin_sse_summary_row({"信用交易日期": "20260508", "融资余额": yuan})
    assert expected in build_margin_summary_text([row], [])


def test_margin_sse_explicit_window_verifies_dates_and_keeps_original_order(monkeypatch):
    from unittest.mock import MagicMock
    from cn_stock_mcp.app.usecases.margin_trading import MarginTradingUseCase
    from cn_stock_mcp.server.schemas import MarginTradingRequest

    provider = MagicMock()
    provider.get_margin_sse_summary.return_value = [
        {"信用交易日期": "20260513", "融资余额": 0},
        {"信用交易日期": "20260514", "融资余额": 96000},
        {"信用交易日期": "2026-05-12", "融资余额": 5000},
        {"信用交易日期": "2026-05-13", "融资余额": 0, "融资融券余额": 0},
        {"信用交易日期": "2026-05-13junk", "融资余额": 12},
        {"信用交易日期": "20260511", "融资余额": 8000},
    ]
    use_case = MarginTradingUseCase()
    monkeypatch.setattr(use_case.router, "get_provider", lambda _: provider)
    req = MarginTradingRequest(
        exchange="SSE", include=["summary"], start_date="20260512", end_date="2026-05-13",
    )

    result = use_case.execute(req)
    provider.get_margin_sse_summary.assert_called_once_with(start_date="20260512", end_date="20260513")
    assert not result["partial_failure"] and result["errors"] == []
    assert result["summary_count"] == 3
    assert [(r["trade_date"], r["financing_balance"]) for r in result["summary"]] == [
        ("2026-05-13", 0), ("2026-05-12", 5000), ("2026-05-13", 0),
    ]
    assert "上交所2026-05-13：融资余额0元" in result["summary_text"]


@pytest.mark.parametrize("date_value", ["20260512", "bad", None])
def test_margin_sse_point_without_a_verified_date_keeps_partial_error(monkeypatch, date_value):
    from unittest.mock import MagicMock
    from cn_stock_mcp.app.usecases.margin_trading import MarginTradingUseCase
    from cn_stock_mcp.server.schemas import MarginTradingRequest

    provider = MagicMock()
    provider.get_margin_sse_summary.return_value = [{"信用交易日期": date_value, "融资余额": 0}]
    provider.get_margin_szse_summary.return_value = [{"融资余额": 0.125}]
    use_case = MarginTradingUseCase()
    monkeypatch.setattr(use_case.router, "get_provider", lambda _: provider)

    result = use_case.execute(MarginTradingRequest(exchange="both", include=["summary"], trade_date="20260513"))
    provider.get_margin_sse_summary.assert_called_once_with(start_date="20260513", end_date="20260513")
    provider.get_margin_szse_summary.assert_called_once_with(date="20260513")
    assert result["partial_failure"] and len(result["errors"]) == 1
    err = result["errors"][0]
    assert (err["exchange"], err["section"], err["error_code"], err["retryable"]) == (
        "SSE", "summary", "PROVIDER_BAD_RESPONSE", True,
    )
    assert [(r["exchange"], r["trade_date"], r["financing_balance"]) for r in result["summary"]] == [
        ("SZSE", None, 0.125),
    ]
    assert "上交所" not in result["summary_text"]


@pytest.mark.parametrize(("date_arg", "unbounded"), [
    ({}, True),
    ({"trade_date": None}, True),
    ({"trade_date": "2026-06-03"}, False),
    ({"trade_date": "20260603"}, False),
])
def test_margin_sse_default_and_explicit_today_keep_distinct_date_intent(monkeypatch, date_arg, unbounded):
    from datetime import date
    from unittest.mock import MagicMock
    from cn_stock_mcp.app.usecases.margin_trading import MarginTradingUseCase
    from cn_stock_mcp.server.schema_defs import _helpers
    from cn_stock_mcp.server.schemas import MarginTradingRequest

    class FixedDate(date):
        @classmethod
        def today(cls):
            return cls(2026, 6, 3)

    monkeypatch.setattr(_helpers, "dt_date", FixedDate)
    provider = MagicMock()
    provider.get_margin_sse_summary.return_value = [{"信用交易日期": "20260602", "融资余额": 0}]
    use_case = MarginTradingUseCase()
    monkeypatch.setattr(use_case.router, "get_provider", lambda _: provider)
    request = MarginTradingRequest(exchange="SSE", include=["summary"], **date_arg)
    request = MarginTradingRequest.model_validate(request)

    result = use_case.execute(request)
    provider.get_margin_sse_summary.assert_called_once_with(start_date="20260603", end_date="20260603")
    assert request.model_dump()["trade_date"] == (date_arg.get("trade_date") or "2026-06-03")
    assert "_explicit_date_window" not in request.model_dump()
    if unbounded:
        assert not result["partial_failure"] and result["summary"][0]["trade_date"] == "2026-06-02"
    else:
        assert result["summary"] == [] and result["partial_failure"]
        assert result["errors"][0]["error_code"] == "PROVIDER_BAD_RESPONSE"
