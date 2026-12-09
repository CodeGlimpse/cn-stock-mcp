"""Exercise THS report dates through the installed AKShare parser and MCP tool."""
from importlib import import_module
from types import SimpleNamespace

import pytest

from cn_stock_mcp.app.services.provider_router import ProviderRouter
from cn_stock_mcp.providers.akshare_provider import AKShareProvider
from cn_stock_mcp.server.mcp_server import create_server


def test_stock_financial_requires_complete_valid_provider_report_dates(monkeypatch):
    akshare = pytest.importorskip("akshare")
    if not callable(getattr(akshare, "stock_financial_key_indicator_ths", None)):
        pytest.skip("installed AKShare predates the modern THS SDK parser")
    ths = import_module(akshare.stock_financial_key_indicator_ths.__module__)
    monkeypatch.delattr(akshare, "stock_financial_abstract_new_ths", raising=False)

    def report(day, label, profit, revenue=None):
        return {
            "date": day,
            "report_name": label,
            "report": label,
            "quarter_name": label,
            "index_list": {
                "parent_holder_net_profit": {"value": profit},
                "operating_income_total": {"value": revenue},
            },
        }

    bad_newer = report("2026-09-30 99:99:99", "invalid newer time", 55, 99)
    bad_duplicate = report("2026-06-30 24:00:00", "invalid duplicate time", 44)
    bad_suffix = report("2026-12-31T00:00:00Zjunk", "invalid terminal suffix", 13)
    reports = [
        bad_newer,
        report("2026-06-30T00:00:00.123456789+08:00", "verified June", 0, 11),
        bad_duplicate,
        report("20260331", "verified compact March", 0, 8),
        report("2025-12-31 23:59:59-05:30", "verified December", 2, 9),
    ]
    reads = []

    def fixture_get(url, *, headers, params):
        assert url.endswith("/basicapi/finance/index/v1/app_data/")
        assert params["code"] == "600519" and params["period"] == "0"
        assert params["id"] == "client_stock_importance"
        reads.append(params["id"])
        return SimpleNamespace(json=lambda: {"data": {"data": reports}})

    provider = AKShareProvider()

    def fixture_provider(self, name):
        assert name == "akshare"
        return provider

    monkeypatch.setattr(ths.http, "get", fixture_get)
    monkeypatch.setattr(ProviderRouter, "get_provider", fixture_provider)
    server = create_server(profile_override="full")

    def call(**arguments):
        response = server.call_tool("stock_financial", {"symbol": "600519.SH", **arguments})
        assert response["success"], response
        return response["data"], response["meta"]["freshness"]["as_of"]

    latest, as_of = call(history_n=1)
    june = latest["snapshot"]
    assert june["report_date"] == as_of == "2026-06-30"
    assert june["net_profit"] == 0 and june["operating_revenue"] == 11
    assert june["conflicting_fields"] == []
    assert latest["history"][0]["report_date"] == "2026-06-30"
    assert latest["history"][0]["net_profit"] == 0
    assert latest["history"][0]["conflicting_fields"] == []
    assert len(latest["history"]) == 1
    assert "净利0.00" in latest["summary"] and "冲突" not in latest["summary"]

    unreported, as_of = call(report_date="2026-09-30", include=["snapshot"])
    assert unreported["snapshot"]["report_date"] is as_of is None
    assert unreported["snapshot"]["net_profit"] is None

    compact, as_of = call(report_date="20260331", include=["snapshot"])
    assert compact["snapshot"]["report_date"] == as_of == "2026-03-31"
    assert compact["snapshot"]["net_profit"] == 0

    december, as_of = call(report_date="2025-12-31", include=["snapshot"])
    assert december["snapshot"]["report_date"] == as_of == "2025-12-31"
    assert december["snapshot"]["net_profit"] == 2

    reports[:] = [bad_newer, bad_duplicate, bad_suffix]
    unknown, as_of = call()
    assert unknown["snapshot"]["report_date"] is as_of is None
    assert unknown["snapshot"]["net_profit"] is None
    assert unknown["history"] == []
    assert "财务数据暂无" in unknown["summary"]
    assert len(reads) == 5
