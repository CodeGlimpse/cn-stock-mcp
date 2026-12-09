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


@pytest.mark.parametrize("field", ["high", "low", "close"])
@pytest.mark.parametrize("unusable", [None, 0, -1, float("nan"), float("inf"), float("-inf")])
def test_akshare_kdj_does_not_emit_at_a_bar_without_observed_current_hlc(field, unusable):
    observed = Bar(time="2025-12-22", high=11, low=9, close=10)
    incomplete = Bar(time="2025-12-23", high=12, low=9, close=12).model_copy(update={field: unusable})
    warmup, gap = AKShareProvider._calculate_indicator_values([observed, incomplete], "kdj")
    assert warmup == {"k": 50, "d": 50, "j": 50, "rsv": 50}
    assert gap == {"k": None, "d": None, "j": None, "rsv": None}


def test_akshare_kdj_does_not_advance_at_missing_current_range_and_preserves_measured_zero():
    observed = Bar(time="2025-12-22", high=11, low=9, close=10)
    gap = Bar(time="2025-12-23", high=float("nan"), low=9, close=12)
    resumed = Bar(time="2025-12-24", high=13, low=9, close=12)
    values = AKShareProvider._calculate_indicator_values([observed, gap, resumed], "kdj")
    unchanged_state = AKShareProvider._calculate_indicator_values([observed, resumed], "kdj")
    assert values[1] == {"k": None, "d": None, "j": None, "rsv": None}
    assert [values[0], values[2]] == unchanged_state
    assert values[2]["rsv"] == 75

    fully_observed_zero = Bar(time="2025-12-23", high=11, low=9, close=9)
    zero = AKShareProvider._calculate_indicator_values([observed, fully_observed_zero], "kdj")
    assert zero[1]["rsv"] == 0


@pytest.mark.parametrize(("field", "unusable"), [
    ("high", float("nan")), ("high", float("inf")), ("low", float("nan")), ("low", 0),
])
def test_akshare_kdj_missing_extreme_stays_excluded_when_it_reaches_front_of_window(field, unusable):
    from datetime import date, timedelta

    bars = [
        Bar(time=(date(2025, 12, 10) + timedelta(days=index)).isoformat(), high=13, low=9, close=12)
        for index in range(12)
    ]
    gap = 2
    comparable_gap = bars[gap].model_copy(update={field: None})
    reference = AKShareProvider._calculate_indicator_values([*bars[:gap], comparable_gap, *bars[gap + 1:]], "kdj")
    bars[gap] = bars[gap].model_copy(update={field: unusable})
    points = AKShareProvider._calculate_indicator_values(bars, "kdj")
    assert points == reference
    assert points[gap] == {"k": None, "d": None, "j": None, "rsv": None}
    assert points[gap + 8]["rsv"] == points[gap + 9]["rsv"] == 75
