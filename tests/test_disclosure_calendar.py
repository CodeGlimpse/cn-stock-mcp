"""Tests for disclosure_calendar usecase with mocked provider."""
from unittest.mock import MagicMock, patch

import pytest

from cn_stock_mcp.app.usecases.disclosure_calendar import DisclosureCalendarUseCase
from cn_stock_mcp.server.schemas import DisclosureCalendarRequest


def _make_rows():
    return [
        {"股票代码": "000001", "股票简称": "平安银行", "首次预约": "2025-03-15", "初次变更": None, "二次变更": None, "三次变更": None, "实际披露": "2025-03-15"},
        {"股票代码": "000002", "股票简称": "万科A", "首次预约": "2025-03-29", "初次变更": "2025-04-01", "二次变更": None, "三次变更": None, "实际披露": "2025-04-01"},
        {"股票代码": "600519", "股票简称": "贵州茅台", "首次预约": "2025-04-26", "初次变更": None, "二次变更": None, "三次变更": None, "实际披露": None},
    ]


def test_disclosure_calendar_all():
    uc = DisclosureCalendarUseCase()
    mock_provider = MagicMock()
    mock_provider.get_disclosure_calendar.return_value = _make_rows()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = DisclosureCalendarRequest(period="2024年报")
        result = uc.execute(req)
    assert result["total_count"] == 3


def test_disclosure_calendar_filter_disclosed():
    uc = DisclosureCalendarUseCase()
    mock_provider = MagicMock()
    mock_provider.get_disclosure_calendar.return_value = _make_rows()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = DisclosureCalendarRequest(period="2024年报", status="disclosed")
        result = uc.execute(req)
    # 平安银行 and 万科A have actual_date
    assert result["total_count"] == 2


def test_disclosure_calendar_filter_pending():
    uc = DisclosureCalendarUseCase()
    mock_provider = MagicMock()
    mock_provider.get_disclosure_calendar.return_value = _make_rows()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = DisclosureCalendarRequest(period="2024年报", status="pending")
        result = uc.execute(req)
    # Only 茅台 has no actual_date
    assert result["total_count"] == 1
    assert result["items"][0]["symbol"] == "600519.SH"


def test_disclosure_calendar_filter_changed():
    uc = DisclosureCalendarUseCase()
    mock_provider = MagicMock()
    mock_provider.get_disclosure_calendar.return_value = _make_rows()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = DisclosureCalendarRequest(period="2024年报", status="changed")
        result = uc.execute(req)
    # 万科A has change_1
    assert result["total_count"] == 1


def test_disclosure_calendar_auto_period():
    uc = DisclosureCalendarUseCase()
    mock_provider = MagicMock()
    mock_provider.get_disclosure_calendar.return_value = _make_rows()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = DisclosureCalendarRequest(period="auto")
        result = uc.execute(req)
    # period should be resolved
    assert result["period"] != "auto"


def test_disclosure_calendar_top_n():
    uc = DisclosureCalendarUseCase()
    mock_provider = MagicMock()
    mock_provider.get_disclosure_calendar.return_value = _make_rows()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = DisclosureCalendarRequest(period="2024年报", top_n=2)
        result = uc.execute(req)
    assert result["total_count"] == 2


def test_disclosure_calendar_uses_cache():
    uc = DisclosureCalendarUseCase()
    raw = _make_rows()
    uc.cache.set("disclosure:沪深京:2024年报", raw)
    mock_provider = MagicMock()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = DisclosureCalendarRequest(period="2024年报")
        result = uc.execute(req)
    mock_provider.get_disclosure_calendar.assert_not_called()
    assert result["total_count"] == 3


def test_disclosure_summary():
    uc = DisclosureCalendarUseCase()
    mock_provider = MagicMock()
    mock_provider.get_disclosure_calendar.return_value = _make_rows()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = DisclosureCalendarRequest(period="2024年报")
        result = uc.execute(req)
    assert "披露日历" in result["summary"]


def test_disclosure_calendar_translates_quarter_and_beijing_parameters(monkeypatch):
    from types import SimpleNamespace

    from pandas import DataFrame

    from cn_stock_mcp.providers.akshare_provider import AKShareProvider

    calls = []
    def calendar(*, market, period):
        assert market == "北交所"
        assert period in {"2026一季", "2026半年报", "2026三季", "2026年报"}
        calls.append(period)
        return DataFrame(_make_rows())

    p = AKShareProvider()
    monkeypatch.setattr(p, "_require_ak", lambda: SimpleNamespace(stock_report_disclosure=calendar))
    for user_period in ("2026一季", "2026半年", "2026三季", "2026年报"):
        assert len(p.get_disclosure_calendar(market="京市", period=user_period)) == 3
    assert calls == ["2026一季", "2026半年报", "2026三季", "2026年报"]


def test_disclosure_top_n_prioritizes_known_dates_in_both_directions(monkeypatch):
    rows = _make_rows()
    rows.append({"股票代码": "600000", "股票简称": "unknown"})

    monkeypatch.setattr(DisclosureCalendarUseCase, "_shared_cache", None)
    uc = DisclosureCalendarUseCase()
    mock_provider = MagicMock()
    mock_provider.get_disclosure_calendar.return_value = rows
    monkeypatch.setattr(uc.router, "get_provider", lambda name: mock_provider)

    for field, descending, expected in (
        ("actual_date", False, "000001.SZ"),
        ("actual_date", True, "000002.SZ"),
        ("first_schedule", False, "000001.SZ"),
        ("first_schedule", True, "600519.SH"),
    ):
        req = DisclosureCalendarRequest(period="2024年报", sort_by=field,
            descending=descending, top_n=1)
        assert [item["symbol"] for item in uc.execute(req)["items"]] == [expected]

        full = uc.execute(DisclosureCalendarRequest(period="2024年报",
            sort_by=field, descending=descending))["items"]
        assert len(full) == 4
        assert full[-1][field] is None


def test_disclosure_pending_uses_last_reported_revision_not_largest_calendar_day():
    from cn_stock_mcp.app.services.cache_service import CacheService

    uc = DisclosureCalendarUseCase()
    uc.cache = CacheService(maxsize=16, ttl=30)
    provider = MagicMock()
    provider.get_disclosure_calendar.return_value = [
        {"股票代码":"000001", "股票简称":"Missing first", "二次变更":"2026-04-19", "三次变更":"2026-04-15"},
        {"股票代码":"000002", "股票简称":"Unchanged", "首次预约":"2026-04-16"},
        {"股票代码":"600519", "股票简称":"Already disclosed", "首次预约":"2026-04-17", "实际披露":"2026-04-18"},
    ]
    with patch.object(uc.router, "get_provider", return_value=provider):
        pending = uc.execute(DisclosureCalendarRequest(period="2025年报", status="pending"))
        changed = uc.execute(DisclosureCalendarRequest(period="2025年报", status="changed"))
        ranked = uc.execute(DisclosureCalendarRequest(period="2025年报", status="pending", sort_by="latest_schedule", top_n=1))
    assert {row["symbol"] for row in pending["items"]} == {"000001.SZ", "000002.SZ"}
    assert [row["symbol"] for row in changed["items"]] == ["000001.SZ"]
    assert changed["items"][0]["latest_schedule"] == "2026-04-15"
    assert "变更日期 1" in changed["summary"]
    assert [row["symbol"] for row in ranked["items"]] == ["000001.SZ"]


def test_disclosure_date_malformed_revision_and_actual_are_not_evidence():
    from cn_stock_mcp.providers.adapters.akshare_disclosure_calendar_adapters import adapt_disclosure_row

    item = adapt_disclosure_row({
        "股票代码": "000001", "股票简称": "Fixture", "首次预约": "2026-04-09 00:00:00",
        "初次变更": "2026-04-10", "三次变更": "2026-04-13garbage", "实际披露": "--",
    })
    assert item.first_schedule == "2026-04-09"
    assert item.latest_schedule == "2026-04-10"
    assert item.change_3 is None and item.actual_date is None


@pytest.mark.parametrize(("shanghai_time", "expected"), [
    ("2026-04-30T23:55:00+08:00", "2025年报"),
    ("2026-05-01T00:05:00+08:00", "2026一季"),
    ("2026-10-31T23:55:00+08:00", "2026三季"),
    ("2026-11-01T00:05:00+08:00", "2026年报"),
])
def test_disclosure_calendar_auto_period_uses_shanghai_month(monkeypatch, shanghai_time, expected):
    from datetime import datetime

    from cn_stock_mcp.server.schema_defs import _market

    calls = []

    def market_clock():
        calls.append(True)
        return datetime.fromisoformat(shanghai_time)

    monkeypatch.setattr(_market, "as_shanghai_time", market_clock, raising=False)
    assert DisclosureCalendarRequest().period == expected
    assert DisclosureCalendarRequest(period="auto").period == expected
    assert calls == [True, True]


def test_disclosure_calendar_explicit_period_ignores_auto_clock(monkeypatch):
    from cn_stock_mcp.server.schema_defs import _market

    def unexpected_clock():
        pytest.fail("explicit reporting period must not use the auto clock")

    monkeypatch.setattr(_market, "as_shanghai_time", unexpected_clock, raising=False)
    request = DisclosureCalendarRequest(period="2026半年", market="沪市", status="pending", top_n=1)
    assert (request.period, request.market, request.status, request.top_n) == ("2026半年", "沪市", "pending", 1)
