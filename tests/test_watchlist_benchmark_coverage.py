import pytest

from cn_stock_mcp.app.usecases.watchlist_review import WatchlistReviewUseCase
from cn_stock_mcp.server.schema_defs._analytics import WatchlistReviewRequest


SYMBOLS = ["600519.SH", "600036.SH", "601318.SH", "600000.SH"]


@pytest.mark.parametrize(
    ("samples", "return_mode", "top_n", "expected_ratio", "expected_observed", "expected_size"),
    [
        ([4.0, None, 0.0, 2.0], "full", 4, None, 3, 4),
        ([None] * 4, "full", 4, None, 0, 4),
        ([0.0] * 4, "full", 4, 0.0, 4, 4),
        ([4.0, -2.0, 0.0, 2.0], "full", 4, 0.5, 4, 4),
        ([4.0, None, 0.0, 2.0], "ranked_only", 2, None, 3, 2),
        ([], "full", 4, None, 0, 0),
    ],
)
def test_benchmark_claims_respect_filtered_sample_coverage(samples, return_mode, top_n, expected_ratio, expected_observed, expected_size):
    items = [{"symbol": symbol, "relative_strength": strength, "return": 2.0}
             for symbol, strength in zip(SYMBOLS, samples)]

    class FixtureBatch:
        def execute(self, request):
            assert request.symbols == SYMBOLS
            return {"items": items, "mode": "trade_date_review", "requested_trade_date": "2026-05-06"}

    uc = WatchlistReviewUseCase()
    uc.batch_review = FixtureBatch()
    result = uc.execute(WatchlistReviewRequest(
        symbols=SYMBOLS, trade_date="2026-05-06", sort_by="relative_strength",
        top_n=top_n, return_mode=return_mode,
    ))
    assert not result["partial_failure"]
    assert len(result["items"]) == result["displayed_count"] == expected_size
    assert result["meta"]["filtered_count"] == len(samples)
    assert result["structure"]["stronger_ratio"] == expected_ratio
    assert result["breadth"]["benchmark_comparison_count"] == expected_observed
    assert ("benchmark_outperform" in result["structure"]["tags"]) == (expected_ratio is not None and expected_ratio >= 0.5)
    ranked = result["rankings"]["leaders_by_relative_strength"]
    assert len(ranked) == min(expected_observed, top_n)
    assert all(card["relative_strength"] is not None for card in ranked)
    assert f"（{expected_observed}/{len(samples)} 只）" in result["summary"]
    if samples and all(value == 0 for value in samples):
        assert result["stats"]["avg_relative_strength"] == 0
