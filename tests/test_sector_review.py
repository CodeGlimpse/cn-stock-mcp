from types import SimpleNamespace

import pytest

from cn_stock_mcp.app.usecases.sector_review import SectorReviewUseCase


class _Member:
    def __init__(self, symbol, name):
        self.symbol = symbol
        self.name = name


class _SectorLookup:
    def execute(self, request):
        assert request.mode == "children"
        assert request.sector_name == "算力概念"
        return {
            "mode": "children",
            "sector_name": request.sector_name,
            "items": [
                _Member("000001.SZ", "平安银行"),
                _Member("300750.SZ", "宁德时代"),
                _Member("600519.SH", "贵州茅台"),
            ],
            "total": 3,
            "source": "zhitu",
            "meta": {"used_fallback": False},
        }


class _BatchReview:
    def execute(self, request):
        assert request.symbols == ["000001.SZ", "300750.SZ", "600519.SH"]
        return {
            "mode": "trade_date_review",
            "requested_trade_date": "2026-05-02",
            "requested_start_date": None,
            "requested_end_date": None,
            "sort_by": "relative_strength",
            "descending": True,
            "filters": {
                "min_relative_strength": None,
                "min_return": None,
                "max_drawdown_limit": None,
                "min_volume_ratio": None,
            },
            "items": [
                {
                    "symbol": "300750.SZ",
                    "return": 8.0,
                    "relative_strength": 5.0,
                    "max_drawdown": 3.0,
                    "volume_ratio": 1.5,
                    "tags": ["stronger_than_benchmark", "positive_return", "high_volume"],
                    "summary": "A",
                    "stats": {"up_streak": 2, "down_streak": 0},
                    "benchmark": {"symbol": "399006.SZ", "name": "创业板指", "return": 2.5},
                },
                {
                    "symbol": "600519.SH",
                    "return": 2.0,
                    "relative_strength": 1.0,
                    "max_drawdown": 4.0,
                    "volume_ratio": 1.1,
                    "tags": ["stronger_than_benchmark", "positive_return"],
                    "summary": "B",
                    "stats": {"up_streak": 0, "down_streak": 0},
                    "benchmark": {"symbol": "000001.SH", "name": "上证指数", "return": 1.2},
                },
                {
                    "symbol": "000001.SZ",
                    "return": -3.0,
                    "relative_strength": -1.0,
                    "max_drawdown": 9.0,
                    "volume_ratio": 0.8,
                    "tags": ["drawdown_risk"],
                    "summary": "C",
                    "stats": {"up_streak": 0, "down_streak": 2},
                    "benchmark": {"symbol": "399001.SZ", "name": "深证成指", "return": -0.5},
                },
            ],
            "groups": {
                "strong_candidates": 2,
                "risk_candidates": 1,
                "volume_focus": 1,
                "up_streak_candidates": 1,
            },
            "count": 3,
            "filtered_from": 3,
            "total_symbols": 3,
            "partial_failure": False,
            "errors": [],
            "summary": "batch done",
        }


class _RangeBatchReview:
    def execute(self, request):
        assert request.start_date == "2026-04-01"
        assert request.end_date == "2026-04-30"
        return {
            "mode": "range_review",
            "requested_trade_date": None,
            "requested_start_date": "2026-04-01",
            "requested_end_date": "2026-04-30",
            "sort_by": "relative_strength",
            "descending": True,
            "filters": {
                "min_relative_strength": None,
                "min_return": None,
                "max_drawdown_limit": None,
                "min_volume_ratio": None,
            },
            "items": [
                {
                    "symbol": "300750.SZ",
                    "return": 14.0,
                    "relative_strength": 9.0,
                    "max_drawdown": 4.0,
                    "volume_ratio": 1.6,
                    "tags": ["stronger_than_benchmark", "positive_return", "high_volume"],
                    "summary": "A",
                    "stats": {"up_streak": 3, "down_streak": 0},
                    "benchmark": {"symbol": "399006.SZ", "name": "创业板指", "return": 3.5},
                },
                {
                    "symbol": "600519.SH",
                    "return": -1.0,
                    "relative_strength": -0.5,
                    "max_drawdown": 6.0,
                    "volume_ratio": 0.9,
                    "tags": [],
                    "summary": "B",
                    "stats": {"up_streak": 0, "down_streak": 1},
                    "benchmark": {"symbol": "000001.SH", "name": "上证指数", "return": 1.2},
                },
                {
                    "symbol": "000001.SZ",
                    "return": -2.0,
                    "relative_strength": -1.5,
                    "max_drawdown": 8.5,
                    "volume_ratio": 0.7,
                    "tags": ["drawdown_risk"],
                    "summary": "C",
                    "stats": {"up_streak": 0, "down_streak": 2},
                    "benchmark": {"symbol": "399001.SZ", "name": "深证成指", "return": -0.5},
                },
                {
                    "symbol": "600763.SH",
                    "return": -3.5,
                    "relative_strength": -2.2,
                    "max_drawdown": 9.0,
                    "volume_ratio": 0.6,
                    "tags": ["drawdown_risk"],
                    "summary": "D",
                    "stats": {"up_streak": 0, "down_streak": 3},
                    "benchmark": {"symbol": "000001.SH", "name": "上证指数", "return": 1.2},
                },
            ],
            "groups": {
                "strong_candidates": 1,
                "risk_candidates": 2,
                "volume_focus": 1,
                "up_streak_candidates": 1,
            },
            "count": 4,
            "filtered_from": 4,
            "total_symbols": 4,
            "partial_failure": False,
            "errors": [],
            "summary": "range batch done",
        }


def _build_req():
    return type(
        "Req",
        (),
        {
            "sector_name": "算力概念",
            "trade_date": "2026-05-02",
            "start_date": None,
            "end_date": None,
            "adjust": "none",
            "provider": "zhitu",
            "sort_by": "relative_strength",
            "descending": True,
            "top_n": 2,
            "limit": 100,
            "min_relative_strength": None,
            "min_return": None,
            "max_drawdown_limit": None,
            "min_volume_ratio": None,
        },
    )()


def test_sector_review_aggregates_members_and_batch_review():
    uc = SectorReviewUseCase()
    uc.sector_lookup = _SectorLookup()
    uc.batch_review = _BatchReview()

    result = uc.execute(_build_req())

    assert result["subject_type"] == "sector"
    assert result["subject_name"] == "算力概念"
    assert result["sector_name"] == "算力概念"
    assert result["member_count"] == 3
    assert result["reviewed_count"] == 3
    assert result["leaders"][0]["symbol"] == "300750.SZ"
    assert result["laggards"][0]["symbol"] == "000001.SZ"
    assert result["breadth"]["positive_count"] == 2
    assert result["breadth"]["negative_count"] == 1
    assert result["stats"]["avg_return"] is not None
    assert result["summary"]


def test_sector_review_distinguishes_capped_member_lookup_from_price_date(monkeypatch):
    uc = SectorReviewUseCase()
    req = _build_req()
    req.limit = 1
    snapshot = _SectorLookup().execute(SimpleNamespace(mode="children", sector_name=req.sector_name))
    batch = _BatchReview().execute(SimpleNamespace(symbols=["000001.SZ", "300750.SZ", "600519.SH"]))

    def lookup(request):
        assert request.limit == 1
        assert not hasattr(request, "trade_date")
        assert not hasattr(request, "start_date")
        assert not hasattr(request, "end_date")
        return {**snapshot, "items": snapshot["items"][:1], "total": 1}

    def review(request):
        assert request.trade_date == "2026-05-02"
        assert request.symbols == ["000001.SZ"]
        card = {**batch["items"][-1], "trade_date": "2026-04-30"}
        return {**batch, "items": [card]}

    monkeypatch.setattr(uc.sector_lookup, "execute", lookup)
    monkeypatch.setattr(uc.batch_review, "execute", review)
    result = uc.execute(req)

    assert result["requested_trade_date"] == "2026-05-02"
    assert result["trade_date"] == "2026-04-30"
    assert result["member_count"] == result["reviewed_count"] == 1
    assert result["meta"]["sector_lookup"] == {
        "source": "zhitu", "total": 1, "returned_sample_count": 1, "requested_member_limit": 1,
        "membership_basis": "undated_provider_membership_lookup", "membership_as_of": None,
        "meta": {"used_fallback": False},
    }
    assert "成员样本 1 只" in result["summary"]
    assert "不能据此确定当时的板块成分" in result["summary"]


@pytest.mark.parametrize(
    "dates, expected, status",
    [
        (["2026-04-30", "2026-04-30"], "2026-04-30", "agreed"),
        (["2026-04-30", "2026-04-29"], None, "mixed"),
        (["2026-04-30", "20260430"], None, "partial"),
        ([], None, "unavailable"),
    ],
)
def test_sector_review_uses_sessions_of_aggregated_cards(monkeypatch, dates, expected, status):
    uc = SectorReviewUseCase()
    uc.sector_lookup = _SectorLookup()
    req = _build_req()
    req.top_n = 1
    batch = _BatchReview().execute(SimpleNamespace(symbols=["000001.SZ", "300750.SZ", "600519.SH"]))
    batch["items"] = [{**item, "trade_date": day} for item, day in zip(batch["items"], dates)]
    monkeypatch.setattr(uc.batch_review, "execute", lambda _: batch)

    result = uc.execute(req)

    assert result["requested_trade_date"] == "2026-05-02"
    assert result["trade_date"] == expected
    assert result["meta"]["trade_date_evidence"] == {
        "status": status,
        "basis": "filtered_review_sample",
        "observed_trade_dates": sorted({day for day in dates if day != "20260430"}),
        "dated_reviewed_count": sum(day != "20260430" for day in dates),
    }
    assert result["reviewed_count"] == len(dates)
    assert result["displayed_count"] == min(1, len(dates))
    if expected is not None:
        assert f"实际复盘交易日 {expected}" in result["summary"]
    else:
        assert "无法确认统一的实际复盘交易日" in result["summary"]


def test_sector_review_adds_sentiment_structure_rankings_and_buckets():
    uc = SectorReviewUseCase()
    uc.sector_lookup = _SectorLookup()
    uc.batch_review = _BatchReview()

    result = uc.execute(_build_req())

    assert result["sentiment"]["label"] in {"hot", "warm", "neutral", "cool", "cold"}
    assert result["sentiment"]["label_zh"]
    assert result["sentiment"]["score_semantics"] == "sentiment_temperature_v1"
    assert 0.0 <= result["sentiment"]["normalized_score"] <= 100.0
    assert result["rankings"]["leaders_by_return"][0]["symbol"] == "300750.SZ"
    assert result["rankings"]["leaders_by_relative_strength"][0]["symbol"] == "300750.SZ"
    assert result["rankings"]["leaders_by_volume_ratio"][0]["symbol"] == "300750.SZ"
    assert result["rankings"]["drawdown_risk"][0]["symbol"] == "000001.SZ"
    assert result["breadth"]["up_streak_count"] == 1
    assert result["breadth"]["down_streak_count"] == 1
    assert result["stats"]["median_volume_ratio"] is not None
    assert result["stats"]["avg_max_drawdown"] is not None
    assert result["stats"]["return_spread"] == 11.0
    assert result["stats"]["return_stddev"] is not None
    assert result["structure"]["coverage_ratio"] == 1.0
    assert "broad_strength" in result["structure"]["tags"]
    assert "high_dispersion" in result["structure"]["tags"]
    assert result["buckets"]["strong_candidates"][0]["symbol"] == "300750.SZ"
    assert result["buckets"]["risk_alerts"][0]["symbol"] == "000001.SZ"
    assert result["buckets"]["leaders"][0]["symbol"] == "300750.SZ"
    assert result["buckets"]["followers"][0]["symbol"] == "600519.SH"
    assert result["buckets"]["draggers"][0]["symbol"] == "000001.SZ"


def test_sector_review_adds_benchmark_summary_and_continuity():
    uc = SectorReviewUseCase()
    uc.sector_lookup = _SectorLookup()
    uc.batch_review = _BatchReview()

    result = uc.execute(_build_req())

    assert result["meta"]["review_envelope_schema"]["schema"] == "review_envelope_v1"
    assert result["benchmark_summary"]["dominant_benchmark_symbol"] in {"399006.SZ", "000001.SH", "399001.SZ"}
    assert result["benchmark_summary"]["dominant_member_count"] == 1
    assert result["benchmark_summary"]["avg_benchmark_return"] is not None
    assert len(result["benchmark_summary"]["benchmark_mix"]) == 3
    assert result["meta"]["sentiment_score_schema"]["schema"] == "sentiment_temperature_v1"
    assert result["meta"]["rotation_score_schema"]["schema"] == "rotation_signal_v1"
    assert result["continuity"]["max_up_streak"] == 2
    assert result["continuity"]["max_down_streak"] == 2
    assert result["continuity"]["sustained_strength_count"] == 1
    assert result["continuity"]["sustained_weakness_count"] == 1


def test_sector_review_adds_range_rotation_signals():
    uc = SectorReviewUseCase()
    uc.sector_lookup = _SectorLookup()
    uc.batch_review = _RangeBatchReview()

    req = type(
        "Req",
        (),
        {
            "sector_name": "算力概念",
            "trade_date": None,
            "start_date": "2026-04-01",
            "end_date": "2026-04-30",
            "adjust": "none",
            "provider": "zhitu",
            "sort_by": "relative_strength",
            "descending": True,
            "top_n": 2,
            "limit": 100,
            "min_relative_strength": None,
            "min_return": None,
            "max_drawdown_limit": None,
            "min_volume_ratio": None,
        },
    )()

    result = uc.execute(req)

    assert result["mode"] == "range_review"
    assert result["trade_date"] is None and result["requested_trade_date"] is None
    assert result["meta"]["trade_date_evidence"] is None
    assert result["rotation"]["range_mode"] is True
    assert result["rotation"]["label"] == "leader_driven"
    assert result["rotation"]["label_zh"] == "龙头驱动"
    assert isinstance(result["rotation"]["score"], float)
    assert result["rotation"]["top1_return_contribution"] is not None
    assert result["rotation"]["top1_return_contribution"] > 0.9
    assert result["rotation"]["negative_ratio"] > result["rotation"]["positive_ratio"]
    assert result["rotation"]["leader_symbols"][0] == "300750.SZ"
    assert "轮动 龙头驱动" in result["summary"]


@pytest.mark.parametrize(
    "case, status, sample_count, dated_count, boundary_count, expected_ranges, warning",
    [
        ("mixed", "mixed", 2, 2, 1, [("2026-04-01", "2026-04-30"), ("2026-04-20", "2026-04-28")], "不是同区间比较"),
        ("agreed", "agreed", 2, 2, 0, [("2026-04-01", "2026-04-30")], None),
        ("partial", "partial", 2, 1, 0, [("2026-04-01", "2026-04-30")], "不能确认统计和排行"),
        ("short", "agreed", 1, 1, 1, [("2026-04-20", "2026-04-28")], "未覆盖全部有效区间边界"),
        ("empty", "unavailable", 0, 0, 0, [], None),
    ],
)
def test_sector_review_qualifies_range_comparisons_using_aggregate_sample(
    monkeypatch, case, status, sample_count, dated_count, boundary_count, expected_ranges, warning
):
    from cn_stock_mcp.server.schemas import SectorReviewRequest

    usecase = SectorReviewUseCase()
    usecase.sector_lookup = _SectorLookup()
    req = SectorReviewRequest(sector_name="算力概念", start_date="2026-04-01", end_date="2026-04-30", top_n=1)
    batch = _RangeBatchReview().execute(req)
    full = {
        "observed_start_date": "2026-04-01", "observed_end_date": "2026-04-30",
        "start_observed": True, "end_observed": True,
    }
    short = {
        "observed_start_date": "2026-04-20", "observed_end_date": "2026-04-28",
        "start_observed": False, "end_observed": False,
    }
    days = {"mixed": [full, short], "agreed": [full, full], "partial": [full, None], "short": [short], "empty": []}[case]
    batch["items"] = [{**card, "daily_session_evidence": value} for card, value in zip(batch["items"], days)]
    monkeypatch.setattr(usecase.batch_review, "execute", lambda _: batch)

    result = usecase.execute(req)

    assert result["start_date"] == "2026-04-01" and result["end_date"] == "2026-04-30"
    assert result["reviewed_count"] == sample_count
    assert result["displayed_count"] == min(1, sample_count)
    assert result["meta"]["range_sample_evidence"] == {
        "basis": "filtered_review_sample_observed_daily_bar_date_bounds",
        "status": status,
        "sample_card_count": sample_count,
        "dated_card_count": dated_count,
        "missing_effective_boundary_count": boundary_count,
        "observed_ranges": [{"start_date": first, "end_date": last} for first, last in expected_ranges],
    }
    if warning:
        assert warning in result["summary"]
    else:
        assert "实际日线样本" not in result["summary"]
    if status == "agreed":
        assert "不证明区间内每个交易日都有数据" in result["summary"]
    if case == "empty":
        assert "无可用于区间比较的成员样本" in result["summary"]


def test_sector_review_raises_when_no_members_found():
    uc = SectorReviewUseCase()
    uc.sector_lookup = type("Lookup", (), {"execute": lambda self, request: {"items": [], "total": 0, "source": "zhitu", "meta": {}}})()
    uc.batch_review = _BatchReview()

    req = type(
        "Req",
        (),
        {
            "sector_name": "空板块",
            "trade_date": "2026-05-02",
            "start_date": None,
            "end_date": None,
            "adjust": "none",
            "provider": "zhitu",
            "sort_by": "relative_strength",
            "descending": True,
            "top_n": 2,
            "limit": 100,
            "min_relative_strength": None,
            "min_return": None,
            "max_drawdown_limit": None,
            "min_volume_ratio": None,
        },
    )()

    from cn_stock_mcp.providers.errors import ProviderError

    try:
        uc.execute(req)
        assert False, "expected ProviderError"
    except ProviderError as exc:
        assert exc.code == "EMPTY_RESULT"


def test_sector_display_limit_does_not_change_sample_or_hide_laggards():
    class CappedBatchReview(_BatchReview):
        def execute(self, request):
            data = super().execute(request)
            completed = len(data["items"])
            if request.min_return is not None:
                data["items"] = [item for item in data["items"] if item["return"] >= request.min_return]
            data["items"] = data["items"][:request.top_n]
            data["meta"] = {"completed_count": completed}
            return data

    use_case = SectorReviewUseCase()
    use_case.sector_lookup = _SectorLookup()
    use_case.batch_review = CappedBatchReview()
    request = _build_req()
    request.top_n = 1
    narrow = use_case.execute(request)
    request.top_n = 3
    wide = use_case.execute(request)
    assert narrow["breadth"] == wide["breadth"] == {
        "positive_count": 2, "negative_count": 1, "flat_count": 0,
        "stronger_than_benchmark_count": 2, "benchmark_comparison_count": 3, "high_volume_count": 1,
        "up_streak_count": 1, "down_streak_count": 1,
    }
    for key in ("stats", "sentiment", "structure", "benchmark_summary", "continuity"):
        assert narrow[key] == wide[key]
    assert narrow["rotation"]["score"] == wide["rotation"]["score"]
    assert narrow["laggards"][0]["symbol"] == "000001.SZ"
    assert narrow["reviewed_count"] == len(wide["items"]) == 3
    assert narrow["displayed_count"] == len(narrow["items"]) == 1

    request.top_n = 1
    request.min_return = 0
    filtered = use_case.execute(request)
    assert filtered["reviewed_count"] == 2
    assert filtered["breadth"]["negative_count"] == 0
    assert filtered["meta"]["batch_review"]["completed_count"] == 3
    assert filtered["meta"]["batch_review"]["aggregate_scope"] == "filtered_review_sample"

    assert filtered["displayed_count"] == 1
    request.min_return = 999
    empty = use_case.execute(request)
    assert empty["items"] == [] and empty["reviewed_count"] == 0
    assert empty["stats"]["avg_return"] is None
    assert empty["meta"]["batch_review"]["completed_count"] == 3


def test_sector_benchmark_return_and_comparison_counts_are_observed():
    states = [
        ([None, None, None], None, None, 0),
        ([0.0, None, None], 0.0, None, 1),
        ([0.0, 0.0, 0.0], 0.0, 0.0, 3),
    ]
    for measured, expected_average, expected_ratio, count in states:
        class BenchmarkedBatch(_BatchReview):
            def execute(self, request):
                result = super().execute(request)
                for item, value in zip(result["items"], measured):
                    item["relative_strength"] = value
                    # This is the actual StockReview response field. Explicit
                    # canonical null must not be replaced by a legacy alias.
                    item["benchmark"]["return_pct"] = value
                    item["benchmark"]["return"] = 99
                return result

        usecase = SectorReviewUseCase()
        usecase.sector_lookup = _SectorLookup()
        usecase.batch_review = BenchmarkedBatch()
        result = usecase.execute(_build_req())

        assert result["benchmark_summary"]["avg_benchmark_return"] == expected_average
        assert result["benchmark_summary"]["observed_benchmark_return_count"] == count
        assert result["structure"]["stronger_ratio"] == result["rotation"]["outperform_ratio"] == expected_ratio
        assert result["breadth"]["benchmark_comparison_count"] == count
        assert len(result["rankings"]["leaders_by_relative_strength"]) == min(count, 2)
        assert result["stats"]["avg_return"] is not None and result["reviewed_count"] == 3
