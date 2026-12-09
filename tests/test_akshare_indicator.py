import pytest

from cn_stock_mcp.app.models.bar import Bar
from cn_stock_mcp.providers.akshare_provider import AKShareProvider


def _bars(count: int = 80) -> list[Bar]:
    return [
        Bar(
            time=f"2026-01-{(index % 28) + 1:02d}",
            open=100.0 + index,
            high=102.0 + index,
            low=99.0 + index,
            close=101.0 + index,
            volume=1000.0 + index,
        )
        for index in range(count)
    ]


def test_akshare_derived_indicator_supports_all_public_types(monkeypatch):
    provider = AKShareProvider()
    monkeypatch.setattr(provider, "get_history", lambda **kwargs: _bars())

    for indicator in ("ma", "macd", "boll", "kdj"):
        series = provider.get_indicator(
            "510050.SH", "fund", "1d", indicator, limit=5
        )
        assert series.source == "akshare_derived"
        assert series.sec_type == "fund"
        assert len(series.items) == 5
        assert series.items[-1].values


def test_akshare_derived_ma_has_expected_latest_average(monkeypatch):
    provider = AKShareProvider()
    bars = _bars()
    monkeypatch.setattr(provider, "get_history", lambda **kwargs: bars)

    series = provider.get_indicator("600519.SH", "stock", "1d", "ma", limit=1)

    expected = sum(float(bar.close) for bar in bars[-5:]) / 5
    assert series.items[-1].values["ma5"] == expected


@pytest.mark.parametrize("unusable_close", [None, 0.0, -1.0, float("nan"), float("inf"), float("-inf")])
def test_akshare_macd_does_not_emit_or_advance_without_an_observed_close(unusable_close):
    from datetime import date, timedelta

    def values(closes):
        bars = [
            Bar(time=(date(2026, 5, 11) + timedelta(days=index)).isoformat(), close=close, open=10.0)
            for index, close in enumerate(closes)
        ]
        return AKShareProvider._calculate_indicator_values(bars, "macd")

    points = values([10.0, 13.0, unusable_close, 14.0])
    observed_only = values([10.0, 13.0, 14.0])
    assert set(points[2]) == {"dif", "dea", "macd", "ema12", "ema26"}
    assert all(value is None for value in points[2].values())
    assert points[:2] + points[3:] == observed_only
    assert points[1]["macd"] > 0 and points[3]["macd"] > 0


def test_akshare_macd_retains_a_genuine_flat_zero():
    points = AKShareProvider._calculate_indicator_values(
        [Bar(time="2026-05-12", close=10.0), Bar(time="2026-05-13", close=10.0)], "macd"
    )
    assert points[-1] == {"dif": 0.0, "dea": 0.0, "macd": 0.0, "ema12": 10.0, "ema26": 10.0}
