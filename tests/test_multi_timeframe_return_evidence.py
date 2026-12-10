"""Verify review return admission through actual AKShare and EastMoney candles."""

from importlib import import_module
from types import SimpleNamespace

import pytest

from cn_stock_mcp.app.usecases.technical_indicator import TechnicalIndicatorUseCase
from cn_stock_mcp.infra.config import get_settings
from cn_stock_mcp.server.mcp_server import create_server


@pytest.fixture
def review(monkeypatch, akshare_fixture_http):
    import akshare

    def call(daily, weekly, **bounds):
        reads = []
        config = get_settings()
        monkeypatch.setattr(config, "zhitu_enabled", False)
        monkeypatch.setattr(TechnicalIndicatorUseCase, "_shared_indicator_cache", None)

        def get(url, *, params, **kwargs):
            assert url == "https://push2his.eastmoney.com/api/qt/stock/kline/get"
            assert params["secid"] == "1.510050" and params["fqt"] == "0"
            assert params["end"] == "20300114" and params["klt"] in {"101", "102"}
            reads.append((params["klt"], params["beg"], params["end"]))
            dates, values = (
                (["2030-01-07", "2030-01-08", "2030-01-09"], daily)
                if params["klt"] == "101"
                else (["2029-12-28", "2030-01-04", "2030-01-11"], weekly)
            )
            candles = [
                f"{day},10,{close},15,8,100,1000,1,-,-,1"
                for day, close in zip(dates, values, strict=False)
            ]
            return SimpleNamespace(json=lambda: {"data": {"klines": candles}})

        akshare_fixture_http(import_module(akshare.fund_etf_hist_em.__module__), get=get)
        result = create_server(profile_override="full").call_tool("multi_timeframe_review", {
            "symbol": "510050.SH", "sec_type": "fund", "intervals": ["1d", "1w"],
            "indicators": ["ma"], **(bounds or {"trade_date": "2030-01-14"}),
        })
        assert result["success"], result["error"]
        assert {x[0] for x in reads} == {"101", "102"}
        payload = result["data"]
        assert payload["reviewed_count"] == payload["member_count"] == 2
        assert not payload["partial_failure"], payload["errors"]
        assert all(card["source"]["history"] == "akshare" for card in payload["items"])
        return payload["stats"], {c["interval"]: c for c in payload["items"]}

    return call


@pytest.mark.parametrize("weekly", [
    ("-", 10),        # Only one closing observation.
    ("-", 10, 12),    # Interior observation must not replace the first slot.
    (10, 12, "-"),    # Interior observation must not replace the last slot.
    ("-", "-"),       # Two provider bars, no closing observations.
])
def test_missing_return_endpoint_does_not_hide_independent_timeframe(review, weekly):
    stats, cards = review((10, 11), weekly)
    assert cards["1d"]["timeframe_return"] == 10
    assert cards["1w"]["bar_count"] == len(weekly)
    assert cards["1w"]["timeframe_return"] is None
    if weekly == ("-", 10, 12):
        assert cards["1w"]["latest_slope"] == 20
    else:
        assert cards["1w"]["latest_slope"] is None
    assert stats["avg_timeframe_return"] == stats["median_timeframe_return"] == 10
    assert stats["observed_return_count"] == 1


def test_equal_positive_endpoints_preserve_genuine_flat_return(review):
    stats, cards = review((10, 11), (10, 10))
    assert cards["1d"]["timeframe_return"] == 10
    assert cards["1w"]["timeframe_return"] == cards["1w"]["latest_slope"] == 0
    assert stats["avg_timeframe_return"] == stats["median_timeframe_return"] == 5


def test_missing_interior_close_does_not_erase_verified_endpoints(review):
    stats, cards = review((10, 11), (10, "-", 12))
    assert cards["1w"]["bar_count"] == 3
    assert cards["1w"]["timeframe_return"] == 20
    assert cards["1w"]["latest_slope"] is None
    assert stats["avg_timeframe_return"] == stats["median_timeframe_return"] == 15


def test_requested_range_uses_only_reviewed_boundary_slots(review):
    stats, cards = review(
        (10, 11), (9, "-", 12), start_date="2030-01-01", end_date="2030-01-14",
    )
    assert cards["1w"]["bar_count"] == 2
    assert cards["1w"]["timeframe_return"] is None
    assert stats["avg_timeframe_return"] == stats["median_timeframe_return"] == 10


def test_return_coverage_explicitly_counts_zero_one_and_full_sample(review):
    none, _ = review(("-", "-"), ("-", "-"))
    one, _ = review(("-", 10), (10, 10))
    both, _ = review((10, 11), (10, 10))
    assert none["avg_timeframe_return"] is None and none["median_timeframe_return"] is None
    assert one["avg_timeframe_return"] == one["median_timeframe_return"] == 0
    assert [stats["observed_return_count"] for stats in (none, one, both)] == [0, 1, 2]
