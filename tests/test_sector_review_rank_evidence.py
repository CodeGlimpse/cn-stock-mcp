from types import SimpleNamespace

import pytest

from cn_stock_mcp.app.usecases.sector_review import SectorReviewUseCase
from cn_stock_mcp.server.schemas import SectorReviewRequest


DAY = "2026-05-12"


def _card(symbol, ret, volume, drawdown, relative):
    return {
        "symbol": symbol, "trade_date": DAY, "return": ret, "close": 10.0,
        "volume_ratio": volume, "max_drawdown": drawdown, "relative_strength": relative,
        "stats": {}, "source": "akshare",
    }


def _review(items, *, top_n=5):
    usecase = SectorReviewUseCase()
    usecase.sector_lookup = SimpleNamespace(execute=lambda req: {
        "items": [SimpleNamespace(symbol=card["symbol"]) for card in items], "source": "zhitu",
    })
    usecase.batch_review = SimpleNamespace(execute=lambda req: {
        "items": items, "mode": "trade_date_review", "requested_trade_date": DAY,
    })
    return usecase.execute(SectorReviewRequest(sector_name="有限样本", trade_date=DAY, top_n=top_n))


def _symbols(items):
    return [row["symbol"] for row in items]


def test_sector_review_unknown_metrics_do_not_fill_rankings():
    unknown = _card("600001.SH", None, None, None, None)
    rising = _card("600002.SH", 10.0, None, 0.0, 2.0)
    flat = _card("600003.SH", 0.0, 0.0, 0.0, 0.0)
    falling = _card("600004.SH", -4.0, 1.5, 3.0, -2.0)
    result = _review([unknown, rising, flat, falling])
    assert result["items"] == [unknown, rising, flat, falling]
    assert result["reviewed_count"] == 4 and not result["partial_failure"]
    assert result["trade_date"] == DAY and result["stats"]["avg_return"] == 2.0
    assert result["breadth"]["flat_count"] == 1
    expected = {
        "leaders_by_return": ["600002.SH", "600003.SH", "600004.SH"],
        "laggards_by_return": ["600004.SH", "600003.SH", "600002.SH"],
        "leaders_by_relative_strength": ["600002.SH", "600003.SH", "600004.SH"],
        "leaders_by_volume_ratio": ["600004.SH", "600003.SH"],
        "drawdown_risk": ["600004.SH", "600002.SH", "600003.SH"],
    }
    assert {name: _symbols(rows) for name, rows in result["rankings"].items()} == expected
    assert _symbols(result["leaders"]) == result["rotation"]["leader_symbols"] == expected["leaders_by_return"]
    assert _symbols(result["laggards"]) == result["rotation"]["laggard_symbols"] == expected["laggards_by_return"]
    assert "仅 3/4 只" in result["summary"]


def test_sector_review_no_return_evidence_cannot_name_a_leader_or_laggard():
    result = _review([_card("600001.SH", None, None, None, None), _card("600002.SH", None, None, None, None)])
    assert result["reviewed_count"] == 2 and len(result["items"]) == 2
    assert result["stats"]["avg_return"] is None
    assert all(rows == [] for rows in result["rankings"].values())
    assert result["leaders"] == result["laggards"] == []
    assert result["rotation"]["leader_symbols"] == result["rotation"]["laggard_symbols"] == []
    assert "无可用于排序的收益" in result["summary"]
    assert "600001.SH" not in result["summary"] and "600002.SH" not in result["summary"]


def test_sector_review_reports_one_observed_return_without_relative_extremes():
    result = _review([_card("600001.SH", None, None, None, None), _card("600002.SH", 0.0, None, None, None)])
    assert _symbols(result["leaders"]) == _symbols(result["laggards"]) == ["600002.SH"]
    assert result["leaders"][0]["return"] == 0.0
    assert "仅 600002.SH 有可用收益，不作成员间收益比较" in result["summary"]
    assert "收益领涨" not in result["summary"] and "落后" not in result["summary"]


def test_display_limit_does_not_reduce_the_observed_ranking_sample():
    cards = [_card("600001.SH", None, None, None, None), _card("600002.SH", -1.0, 0.0, 0.0, 0.0),
             _card("600003.SH", 2.0, None, None, None)]
    result = _review(cards, top_n=1)
    assert result["items"] == cards[:1] and result["reviewed_count"] == 3
    assert _symbols(result["leaders"]) == ["600003.SH"] and _symbols(result["laggards"]) == ["600002.SH"]
    assert "仅 2/3 只" in result["summary"] and "不作成员间收益比较" not in result["summary"]


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf"), "1", False])
def test_non_numeric_or_non_finite_metric_does_not_consume_ranking_limit(value):
    cards = [_card("600001.SH", value, value, value, value), _card("600002.SH", 0.0, 0.0, 0.0, 0.0)]
    result = SectorReviewUseCase()._build_rankings(cards, top_n=2)
    assert all(_symbols(rows) == ["600002.SH"] for rows in result.values())
