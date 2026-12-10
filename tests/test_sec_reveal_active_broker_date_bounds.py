"""Exercise active-broker date precedence through real EastMoney SDK filters and MCP."""
from datetime import date
from importlib import import_module
import re
from types import SimpleNamespace

import pytest

from cn_stock_mcp.app.usecases import sec_reveal
from cn_stock_mcp.server.mcp_server import create_server


@pytest.fixture
def active_broker(monkeypatch, akshare_fixture_http):
    akshare = pytest.importorskip("akshare")
    sdk = import_module(akshare.stock_lhb_hyyyb_em.__module__)
    filters = []

    class FixedDate(date):
        @classmethod
        def today(cls):
            return cls(2026, 12, 10)

    def get(url, *, params):
        assert url.endswith("/api/data/v1/get")
        assert params["reportName"] == "RPT_OPERATEDEPT_ACTIVE"
        bounds = tuple(re.findall(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", params["filter"]))
        assert len(bounds) == 2
        filters.append(bounds)
        start, end = map(date.fromisoformat, bounds)
        # Preserve the actual SDK error for its existing zero-page contract.
        if start > end or end == date(2026, 10, 7):
            return SimpleNamespace(json=lambda: {"result": {"pages": 0, "data": []}})
        return SimpleNamespace(json=lambda: {"result": {"pages": 1, "data": [{
            "OPERATEDEPT_NAME": "营业部样本", "ONLIST_DATE": end.isoformat(),
            "BUYER_APPEAR_NUM": 1, "SELLER_APPEAR_NUM": 0,
            "TOTAL_BUYAMT": 100, "TOTAL_SELLAMT": 0, "TOTAL_NETAMT": 100,
            "unused_1": "", "OPERATEDEPT_CODE": "fixture-001", "SECURITY_NAME_ABBR": "样本股",
            "unused_2": "", "unused_3": "",
        }]}})

    akshare_fixture_http(sdk, get=get)
    monkeypatch.setattr(sec_reveal, "date", FixedDate)
    monkeypatch.setattr(sec_reveal.SecRevealUseCase, "_shared_cache", None)
    server = create_server(profile_override="full")

    def call(**args):
        filters.clear()
        result = server.call_tool("sec_reveal", {"include": ["active_broker"], **args})
        return result, list(filters)

    return call


@pytest.mark.parametrize(("date_args", "expected"), [
    pytest.param({"end_date": "2026-10-09"}, ("2026-10-09", "2026-10-09"), id="end-only-iso"),
    pytest.param({"end_date": "20261009"}, ("2026-10-09", "2026-10-09"), id="end-only-basic"),
    pytest.param({"start_date": "2026-10-09"}, ("2026-10-09", "2026-10-09"), id="start-only"),
    pytest.param({"start_date": "20261008", "end_date": "2026-10-09"}, ("2026-10-08", "2026-10-09"), id="full-range"),
    pytest.param({"trade_date": "2026-10-09"}, ("2026-10-09", "2026-10-09"), id="trade-date-only"),
    pytest.param({"trade_date": "20261008", "end_date": "2026-10-09"}, ("2026-10-08", "2026-10-09"), id="trade-date-start"),
    pytest.param(
        {"trade_date": "20261010", "start_date": "20261008", "end_date": "2026-10-09"},
        ("2026-10-08", "2026-10-09"), id="explicit-start-before-trade-date",
    ),
    pytest.param({}, ("2026-12-10", "2026-12-10"), id="default-today"),
])
def test_active_broker_dates_reach_sdk_without_inversion_or_extra_reads(active_broker, date_args, expected):
    result, filters = active_broker(**date_args)
    assert filters == [expected, expected]  # One SDK endpoint call: page count request and one result page.
    assert result["success"], result
    row, = result["data"]["active_broker"]
    assert row["trade_date"] == expected[1] and row["net_amount"] == 100
    assert result["data"]["active_broker_count"] == 1


def test_active_broker_provably_empty_provider_fixture_retains_existing_response(active_broker):
    explicit, same_day = active_broker(start_date="2026-10-07")
    end_only, from_end = active_broker(end_date="2026-10-07")
    assert same_day == from_end == [("2026-10-07", "2026-10-07")]
    assert explicit["error"]["error_code"] == end_only["error"]["error_code"] == "PROVIDER_UNAVAILABLE"
    assert explicit["data"] is None and end_only["data"] is None


def test_active_broker_end_only_and_equivalent_start_share_cache(active_broker):
    base, requests = active_broker(start_date="20261009")
    end, cached = active_broker(end_date="2026-10-09")
    assert base["success"] and end["success"]
    assert len(requests) == 2 and cached == []
    assert base["data"] == end["data"]


def test_active_broker_invalid_explicit_trade_date_bounds_still_fail_before_sdk(active_broker):
    result, filters = active_broker(trade_date="2026-10-10", end_date="2026-10-09")
    assert not filters
    assert result["error"]["error_code"] == "INVALID_ARGUMENT"


def test_active_broker_empty_provider_rows_stay_empty_not_inferred_activity(monkeypatch):
    from cn_stock_mcp.providers.akshare_provider import AKShareProvider

    calls = []

    def empty(_self, start_date, end_date):
        calls.append((start_date, end_date))
        return []

    monkeypatch.setattr(AKShareProvider, "get_lhb_active_broker", empty)
    monkeypatch.setattr(sec_reveal.SecRevealUseCase, "_shared_cache", None)
    result = create_server(profile_override="full").call_tool("sec_reveal", {
        "include": ["active_broker"], "start_date": "2026-10-07",
    })
    assert calls == [("20261007", "20261007")]
    assert result["success"], result
    assert result["data"]["active_broker"] == [] and result["data"]["active_broker_count"] == 0
    assert result["data"]["summary"] == "无席位数据"
