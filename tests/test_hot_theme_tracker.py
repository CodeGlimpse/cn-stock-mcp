import pytest

from cn_stock_mcp.app.usecases.hot_theme_tracker import HotThemeTrackerUseCase
from cn_stock_mcp.providers.errors import ProviderError
from cn_stock_mcp.server.schemas import HotThemeTrackerRequest


class _SectorLookup:
    def execute(self, request):
        return {
            "items": [
                {"name": "1000信息"},
                {"name": "1000工业"},
                {"name": "1000医药"},
            ],
            "total": 3,
            "source": "zhitu",
            "meta": {},
        }


class _SectorRotation:
    def execute(self, request):
        assert request.top_n >= 3
        return {
            "mode": "trade_date_review",
            "trade_date": "2026-05-06",
            "start_date": None,
            "end_date": None,
            "partial_failure": False,
            "errors": [],
            "rotation": {"label": "focused_leadership", "score": 2.4},
            "sentiment": {"label": "warm", "normalized_score": 68.0},
            "items": [
                {
                    "sector_name": "1000信息",
                    "avg_return": 4.2,
                    "avg_relative_strength": 2.8,
                    "positive_ratio": 0.75,
                    "stronger_ratio": 0.75,
                    "rotation": {"score": 2.8},
                    "sentiment": {"normalized_score": 76.0},
                    "structure_tags": ["broad_strength"],
                    "leaders": [{"symbol": "300750.SZ"}],
                    "laggards": [{"symbol": "002230.SZ"}],
                    "summary": "信息偏强",
                },
                {
                    "sector_name": "1000工业",
                    "avg_return": 1.5,
                    "avg_relative_strength": 0.5,
                    "positive_ratio": 0.55,
                    "stronger_ratio": 0.5,
                    "rotation": {"score": 1.2},
                    "sentiment": {"normalized_score": 58.0},
                    "structure_tags": ["mixed"],
                    "leaders": [{"symbol": "002594.SZ"}],
                    "laggards": [{"symbol": "601766.SH"}],
                    "summary": "工业中性偏强",
                },
                {
                    "sector_name": "1000医药",
                    "avg_return": -1.2,
                    "avg_relative_strength": -0.8,
                    "positive_ratio": 0.33,
                    "stronger_ratio": 0.33,
                    "rotation": {"score": -0.5},
                    "sentiment": {"normalized_score": 38.0},
                    "structure_tags": ["weak_breadth"],
                    "leaders": [{"symbol": "600276.SH"}],
                    "laggards": [{"symbol": "300122.SZ"}],
                    "summary": "医药偏弱",
                },
            ],
        }


class _MarketPool:
    def execute(self, request):
        if request.pool_type == "limit_up":
            return {
                "items": [{"symbol": "300750.SZ"}, {"symbol": "002594.SZ"}],
                "count": 2,
            }
        return {
            "items": [{"symbol": "300750.SZ"}, {"symbol": "600519.SH"}, {"symbol": "002594.SZ"}],
            "count": 3,
        }


def test_hot_theme_tracker_request_normalizes_and_defaults():
    req = HotThemeTrackerRequest(sector_names=[" 1000信息 ", "1000工业", "1000信息"])

    assert req.trade_date is not None
    assert req.sector_names == ["1000信息", "1000工业"]
    assert req.sector_type == "primary"
    assert req.top_n == 5


def test_hot_theme_tracker_requires_two_distinct_sector_names_when_provided():
    try:
        HotThemeTrackerRequest(sector_names=["1000信息", " 1000信息 "])
        assert False, "expected validation error"
    except Exception as exc:
        assert "at least 2 distinct" in str(exc)


def test_hot_theme_tracker_builds_ranked_themes_and_pool_snapshot():
    uc = HotThemeTrackerUseCase()
    uc.sector_lookup = _SectorLookup()
    uc.sector_rotation = _SectorRotation()
    uc.market_pool = _MarketPool()

    req = type(
        "Req",
        (),
        {
            "sector_names": None,
            "sector_type": "primary",
            "watch_name": "主线观察",
            "trade_date": "2026-05-06",
            "start_date": None,
            "end_date": None,
            "adjust": "none",
            "provider": "zhitu",
            "sort_by": "avg_relative_strength",
            "descending": True,
            "top_n": 2,
            "sector_limit": 5,
            "member_limit": 10,
            "member_top_n": 1,
            "pool_top_n": 2,
            "include_pool_snapshot": True,
            "min_relative_strength": None,
            "min_return": None,
            "max_drawdown_limit": None,
            "min_volume_ratio": None,
        },
    )()

    result = uc.execute(req)

    assert result["subject_type"] == "hot_theme_tracker"
    assert result["subject_name"] == "主线观察"
    assert result["member_count"] == 3
    assert result["reviewed_count"] == 3
    assert result["leaders"][0]["sector_name"] == "1000信息"
    assert result["laggards"][0]["sector_name"] == "1000医药"
    assert result["themes"][0]["theme_label"] in {"hot", "warm"}
    assert result["pool_snapshot"]["limit_up"]["count"] == 2
    assert result["pool_snapshot"]["strong"]["count"] == 3
    assert result["meta"]["theme_score_schema"]["schema"] == "theme_score_v1"
    assert result["meta"]["source_sector_names"] == ["1000信息", "1000工业", "1000医药"]


def test_hot_theme_tracker_raises_when_resolved_sectors_too_few():
    uc = HotThemeTrackerUseCase()

    class _TinyLookup:
        def execute(self, request):
            return {"items": [{"name": "1000信息"}], "total": 1, "source": "zhitu", "meta": {}}

    uc.sector_lookup = _TinyLookup()
    uc.sector_rotation = _SectorRotation()
    uc.market_pool = _MarketPool()

    req = type(
        "Req",
        (),
        {
            "sector_names": None,
            "sector_type": "primary",
            "watch_name": None,
            "trade_date": "2026-05-06",
            "start_date": None,
            "end_date": None,
            "adjust": "none",
            "provider": "zhitu",
            "sort_by": "avg_relative_strength",
            "descending": True,
            "top_n": 2,
            "sector_limit": 5,
            "member_limit": 10,
            "member_top_n": 1,
            "pool_top_n": 2,
            "include_pool_snapshot": False,
            "min_relative_strength": None,
            "min_return": None,
            "max_drawdown_limit": None,
            "min_volume_ratio": None,
        },
    )()

    try:
        uc.execute(req)
        assert False, "expected ProviderError"
    except ProviderError as exc:
        assert exc.code == "INVALID_ARGUMENT"


def test_hot_theme_tracker_pool_failure_is_partial_not_total_failure():
    class _FailPool:
        def execute(self, request):
            raise ProviderError("PROVIDER_UNAVAILABLE", "pool offline", retryable=True)

    uc = HotThemeTrackerUseCase()
    uc.sector_lookup = _SectorLookup()
    uc.sector_rotation = _SectorRotation()
    uc.market_pool = _FailPool()
    req = HotThemeTrackerRequest(
        sector_names=["1000信息", "1000工业"],
        trade_date="2026-05-06",
        include_pool_snapshot=True,
    )

    result = uc.execute(req)

    assert result["themes"]
    assert result["partial_failure"] is True
    assert result["pool_snapshot"]["limit_up"]["count"] is None
    assert len(result["errors"]) == 2


def test_historical_theme_range_pins_pool_to_range_end():
    class RangeRotation(_SectorRotation):
        def execute(self, request):
            return {
                **super().execute(request),
                "mode": "range_review",
                "trade_date": None,
                "start_date": request.start_date,
                "end_date": request.end_date,
            }

    requested_dates = []

    class DatedPool:
        def execute(self, request):
            requested_dates.append(request.trade_date)
            # As in MarketPool, an omitted date would mean the current day,
            # while a weekend end date may resolve to the preceding session.
            date = "2026-05-08" if request.trade_date == "2026-05-09" else "2026-12-03"
            return {"items": [], "count": 0, "trade_date": date}

    uc = HotThemeTrackerUseCase()
    uc.sector_rotation = RangeRotation()
    uc.market_pool = DatedPool()
    result = uc.execute(HotThemeTrackerRequest(
        sector_names=["1000信息", "1000工业", "1000医药"],
        start_date="2026-05-04", end_date="2026-05-09",
    ))

    assert requested_dates == ["2026-05-09", "2026-05-09"]
    assert result["pool_snapshot"]["strong"]["trade_date"] == "2026-05-08"
    assert result["pool_snapshot"]["strong"]["requested_trade_date"] == "2026-05-09"


def test_theme_score_requires_observed_components_and_keeps_real_zero():
    class MixedRotation(_SectorRotation):
        def execute(self, request):
            result = super().execute(request)
            complete, zero, missing = result["items"]
            zero.update(avg_return=0, avg_relative_strength=0, positive_ratio=0, stronger_ratio=0,
                        rotation={"score": 0}, sentiment={"normalized_score": 0})
            missing.update(avg_relative_strength=None, sentiment={"normalized_score": float("inf")})
            return result

    uc = HotThemeTrackerUseCase()
    uc.sector_rotation = MixedRotation()
    result = uc.execute(HotThemeTrackerRequest(
        sector_names=["1000信息", "1000工业", "1000医药"], trade_date="2026-05-06",
        include_pool_snapshot=False, top_n=3,
    ))
    complete, zero, missing = result["themes"]
    assert (complete["theme_score"], zero["theme_score"]) == (100, 30)
    assert (missing["theme_score"], missing["theme_label"]) == (None, None)
    assert missing["missing_score_components"] == ["avg_relative_strength", "sentiment_normalized"]
    assert result["reviewed_count"] == 3
    assert result["scored_count"] == 2
    assert all(item["theme_score"] is not None for key in ("leaders", "laggards") for item in result[key])
    assert all(item["theme_score"] is not None for bucket in result["buckets"].values() for item in bucket)


def test_theme_tracker_returns_unranked_cards_when_all_scores_unknown():
    class UnscoredRotation(_SectorRotation):
        def execute(self, request):
            result = super().execute(request)
            for item in result["items"]:
                item["avg_return"] = None
            return result

    uc = HotThemeTrackerUseCase()
    uc.sector_rotation = UnscoredRotation()
    result = uc.execute(HotThemeTrackerRequest(
        sector_names=["1000信息", "1000工业", "1000医药"], trade_date="2026-05-06",
        include_pool_snapshot=False,
    ))
    assert len(result["themes"]) == 3
    assert result["scored_count"] == 0
    assert result["leaders"] == result["laggards"] == []
    assert not any(result["buckets"].values())
    assert "主线偏向" not in result["summary"]
    assert "相对偏弱" not in result["summary"]


def test_discovery_reads_real_sector_models_without_changing_explicit_names(monkeypatch):
    from cn_stock_mcp.providers.adapters.zhitu_instrument_adapters import (
        adapt_zhitu_primary_sector_item, adapt_zhitu_sector_list_item,
    )

    usecase = HotThemeTrackerUseCase()
    calls = []

    def lookup(request):
        calls.append((request.mode, request.sector_type, request.limit))
        adapt = adapt_zhitu_primary_sector_item if request.sector_type == "primary" else adapt_zhitu_sector_list_item
        return {"items": [adapt({"dm": "101798.BKZS", "mc": "  Fixture A  "}),
                          adapt({"dm": "101798.BKZS", "mc": "Fixture A"}),
                          {"name": 123}, adapt({"dm": "101799.BKZS", "mc": "Fixture B"}),
                          adapt({"dm": "101800.BKZS", "mc": "Fixture C"})]}

    monkeypatch.setattr(usecase.sector_lookup, "execute", lookup)
    for sector_type in ("primary", "concept"):
        req = HotThemeTrackerRequest(sector_type=sector_type, sector_limit=2)
        assert usecase._resolve_sector_names(req) == ["Fixture A", "Fixture B"]

    explicit = HotThemeTrackerRequest(sector_names=["Fixture Z", "Fixture A"])
    assert usecase._resolve_sector_names(explicit) == ["Fixture Z", "Fixture A"]
    assert calls == [("list", "primary", 2), ("list", "concept", 2)]


def test_hot_theme_tracker_preserves_sector_member_failure_scope(monkeypatch):
    usecase = HotThemeTrackerUseCase()

    def rotation(request):
        result = _SectorRotation().execute(request)
        result["partial_failure"] = True
        result["items"][0].update(partial_failure=True, errors=[{
            "symbol": "300122.SZ",
            "error_code": "PROVIDER_EMPTY",
            "retryable": True,
            "provider": None,
            "message": "private synthetic input that must not cross the projection",
        }])
        return result

    monkeypatch.setattr(usecase.sector_rotation, "execute", rotation)
    response = usecase.execute(HotThemeTrackerRequest(
        sector_names=["1000信息","1000工业","1000医药"], trade_date="2026-05-06", include_pool_snapshot=False,
    ))
    assert response["partial_failure"] and response["reviewed_count"] == 3
    assert response["errors"] == [{
        "scope": "sector_member_review",
        "sector_name": "1000信息",
        "symbol": "300122.SZ",
        "error_code": "PROVIDER_EMPTY",
        "message": "A member of this sector could not be reviewed",
        "retryable": True,
        "provider": None,
    }]


@pytest.mark.parametrize(("short_sample", "undated", "status", "warning"), [
    (True, False, "mixed", "实际日线样本区间不一致"),
    (False, True, "partial", "不能确认统计和排行按同一区间比较"),
    (True, True, "unavailable", "不能确认统计和排行按同一区间比较"),
    (False, False, "agreed", None),
])
def test_hot_theme_range_keeps_actual_member_bounds_beyond_display(short_sample, undated, status, warning):
    from cn_stock_mcp.app.services.review_sessions import summarize_range_samples

    start, end = "2026-05-06", "2026-05-13"
    full = {"daily_session_evidence": {"observed_start_date": start, "observed_end_date": end,
                                      "start_observed": True, "end_observed": True}}
    short = {"daily_session_evidence": {"observed_start_date": "2026-05-07", "observed_end_date": end,
                                       "start_observed": False, "end_observed": True}}
    first = {} if undated and short_sample else summarize_range_samples([full])
    second_samples = [{}, {}] if undated else [full, short if short_sample else full]
    second = summarize_range_samples(second_samples)
    if not first:
        first = summarize_range_samples([{}])

    class SectorReview:
        def execute(self, request):
            left = request.sector_name == "1000信息"
            return {
                "mode": "range_review", "start_date": start, "end_date": end,
                "sector_name": request.sector_name, "reviewed_count": 1 if left else 2,
                "stats": {"avg_return": 1 if left else 0, "avg_relative_strength": 0},
                "breadth": {"positive_count": 1 if left else 0},
                "structure": {"stronger_ratio": 0},
                "rotation": {"score": 0}, "sentiment": {"normalized_score": 50},
                "leaders": [{"symbol": "600001.SH" if left else "600002.SH"}],
                "meta": {"range_sample_evidence": first if left else second},
            }

    uc = HotThemeTrackerUseCase()
    uc.sector_rotation.sector_review = SectorReview()
    response = uc.execute(HotThemeTrackerRequest(sector_names=["1000信息", "1000工业"],
        start_date=start, end_date=end, include_pool_snapshot=False, top_n=1, member_top_n=1))
    assert response["meta"]["range_sample_evidence"] == {
        "basis": "returned_theme_members_observed_daily_bar_date_bounds", "status": status,
        "sample_card_count": 3, "dated_card_count": (0 if short_sample else 1) if undated else 3,
        "missing_effective_boundary_count": int(short_sample and not undated),
        "observed_ranges": second["observed_ranges"] if not undated else first["observed_ranges"],
    }
    assert [item["range_sample_evidence"] for item in response["themes"]] == [first, second]
    assert len(response["leaders"]) == 1
    assert [item["theme_score"] for item in response["themes"]] == [63.0, 40.0]
    headline = "热点跟踪；主线偏向 1000信息(warm, 63.0)；相对偏弱 1000工业(cool, 40.0)"
    assert response["summary"].startswith(headline)
    if warning:
        assert warning in response["summary"]
    else:
        assert response["summary"] == headline
