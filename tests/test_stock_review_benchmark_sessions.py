from types import SimpleNamespace

import pytest

from cn_stock_mcp.app.usecases.stock_review import StockReviewUseCase
from test_stock_review_meta import _Bar, _Provider, _Resolver, _Router


def _bar(day, close, previous=99):
    return _Bar(day, 100, 120, 90, close, previous, 1000, 10000)


@pytest.mark.parametrize("trade_date", [None, "2026-05-02"])
@pytest.mark.parametrize(
    ("index_bars", "status", "relative"),
    [
        ([_bar("2026-04-28", 100), _bar("2026-04-29", 105)], "incomplete_endpoints", None),
        ([_bar("2026-04-29", 100), _bar("2026-05-02", 102)], "incomplete_endpoints", None),
        ([_bar("2026-04-28", 100), _bar("2026-05-02", 102)], "aligned_endpoints", 10.0),
        ([_bar("2026-04-28", 100), _bar("2026-05-01T16:00:00Z", 112)], "aligned_endpoints", 0.0),
        ([_bar("2026-04-28", 100), _bar("2026-05-02", 102), _bar("2026-05-02", 103)], "unusable_benchmark_endpoints", None),
        ([_bar("2026-04-28", 100), _bar("2026-05-02", 0)], "unusable_benchmark_endpoints", None),
    ],
)
def test_relative_strength_requires_matched_close_anchors(monkeypatch, trade_date, index_bars, status, relative):
    class FixtureProvider(_Provider):
        def get_history(self, symbol, sec_type, interval, start=None, end=None, **kwargs):
            if sec_type == "index":
                return index_bars
            return super().get_history(symbol, sec_type, interval, start=start, end=end, **kwargs)

    for cache in ("calendar", "history", "benchmark"):
        monkeypatch.setattr(StockReviewUseCase, f"_shared_{cache}_cache", None)
    uc = StockReviewUseCase()
    uc.router = _Router()
    uc.router.get_provider = lambda _: FixtureProvider()
    uc.resolver = _Resolver()
    request = SimpleNamespace(
        symbol="600519.SH", trade_date=trade_date, start_date="2026-04-28", end_date="2026-05-02",
        adjust="none", provider="akshare",
    )
    result = uc.execute(request)
    assert result["stats"]["return_pct"] == pytest.approx(15.463917525773196)
    assert result["benchmark"]["return_pct"] is not None
    assert result["benchmark"]["comparison"]["status"] == status
    assert result["benchmark"]["comparison"]["stock_close_return_pct"] == pytest.approx(12.0)
    actual = result["stats"]["relative_strength_pct"]
    if relative is None:
        assert actual is None
        assert "强弱" not in result["summary"]
    else:
        assert actual == pytest.approx(relative, abs=1e-10)
        assert "强弱" in result["summary"]
        if relative == 0.0:
            assert actual == 0.0


def test_stock_endpoint_validation_does_not_poison_cached_benchmark():
    uc = StockReviewUseCase()
    shared = {"return_pct": 2.0, "comparison": {
        "status": "aligned_endpoints", "start_date": "2026-04-28", "end_date": "2026-05-02",
        "benchmark_close_return_pct": 2.0,
    }}
    uc._build_benchmark_context = lambda *args, **kwargs: shared
    args = (None, "2026-04-28", "2026-05-02")
    invalid_cases = [
        [_bar("2026-05-02", 102)],
        [_bar("2026-04-28", 100), _bar("2026-05-02", 101), _bar("2026-05-02", 102)],
    ]
    for bars in invalid_cases:
        benchmark, relative = uc._compare_benchmark(args[0], bars, *args[1:], range_mode=True)
        assert relative is None
        assert benchmark["comparison"]["status"] == "unusable_stock_endpoints"
        assert benchmark["return_pct"] == 2.0
    assert shared["comparison"]["status"] == "aligned_endpoints"
    assert "stock_close_return_pct" not in shared["comparison"]
    _, relative = uc._compare_benchmark(
        args[0], [_bar("2026-04-28", 100), _bar("2026-05-02", 105)], *args[1:], range_mode=True,
    )
    assert relative == pytest.approx(3.0)
