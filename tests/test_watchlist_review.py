import pytest

from cn_stock_mcp.app.usecases.watchlist_review import WatchlistReviewUseCase


class _BatchReview:
    def execute(self, request):
        assert request.symbols == ["600519.SH", "300750.SZ", "000001.SZ", "002594.SZ"]
        return {
            "mode": "trade_date_review",
            "requested_trade_date": "2026-05-06",
            "requested_start_date": None,
            "requested_end_date": None,
            "sort_by": "relative_strength",
            "descending": True,
            "items": [
                {
                    "symbol": "300750.SZ",
                    "mode": "trade_date_review",
                    "trade_date": "2026-05-06",
                    "close": 100.0,
                    "relative_strength": 8.0,
                    "return": 12.0,
                    "max_drawdown": 3.0,
                    "volume_ratio": 1.8,
                    "tags": ["stronger_than_benchmark", "positive_return", "high_volume", "up_streak"],
                    "benchmark": {"symbol": "399006.SZ", "name": "创业板指", "return_pct": 2.0},
                    "stats": {"up_streak": 3, "down_streak": 0},
                    "summary": "A",
                    "source": "akshare",
                },
                {
                    "symbol": "002594.SZ",
                    "mode": "trade_date_review",
                    "trade_date": "2026-05-06",
                    "close": 90.0,
                    "relative_strength": 3.0,
                    "return": 5.0,
                    "max_drawdown": 4.0,
                    "volume_ratio": 1.3,
                    "tags": ["stronger_than_benchmark", "positive_return", "high_volume"],
                    "benchmark": {"symbol": "399001.SZ", "name": "深证成指", "return_pct": 1.0},
                    "stats": {"up_streak": 1, "down_streak": 0},
                    "summary": "B",
                    "source": "akshare",
                },
                {
                    "symbol": "600519.SH",
                    "mode": "trade_date_review",
                    "trade_date": "2026-05-06",
                    "close": 80.0,
                    "relative_strength": -1.0,
                    "return": 1.0,
                    "max_drawdown": 2.0,
                    "volume_ratio": 0.9,
                    "tags": [],
                    "benchmark": {"symbol": "000001.SH", "name": "上证指数", "return_pct": 1.5},
                    "stats": {"up_streak": 0, "down_streak": 0},
                    "summary": "C",
                    "source": "akshare",
                },
                {
                    "symbol": "000001.SZ",
                    "mode": "trade_date_review",
                    "trade_date": "2026-05-06",
                    "close": 70.0,
                    "relative_strength": -12.0,
                    "return": -6.0,
                    "max_drawdown": 10.0,
                    "volume_ratio": 1.4,
                    "tags": ["drawdown_risk", "high_volume", "down_streak"],
                    "benchmark": {"symbol": "399001.SZ", "name": "深证成指", "return_pct": 1.0},
                    "stats": {"up_streak": 0, "down_streak": 3},
                    "summary": "D",
                    "source": "akshare",
                },
            ],
            "count": 4,
            "filtered_from": 4,
            "total_symbols": 4,
            "partial_failure": False,
            "errors": [],
            "summary": "batch done",
        }


def test_watchlist_review_builds_statuses_rankings_and_buckets():
    uc = WatchlistReviewUseCase()
    uc.batch_review = _BatchReview()

    req = type(
        "Req",
        (),
        {
            "symbols": ["600519.SH", "300750.SZ", "000001.SZ", "002594.SZ"],
            "watchlist_name": "核心池",
            "trade_date": "2026-05-06",
            "start_date": None,
            "end_date": None,
            "adjust": "none",
            "provider": "akshare",
            "sort_by": "watchlist_score",
            "descending": True,
            "top_n": 3,
            "min_watchlist_score": None,
            "min_relative_strength": None,
            "min_return": None,
            "max_drawdown_limit": None,
            "min_volume_ratio": None,
        },
    )()

    result = uc.execute(req)

    assert result["subject_type"] == "watchlist"
    assert result["subject_name"] == "核心池"
    assert result["member_count"] == 4
    assert result["reviewed_count"] == 4
    assert result["items"][0]["symbol"] == "300750.SZ"
    assert result["items"][0]["status_label"] == "focus"
    assert result["items"][-1]["status_label"] == "risk_alert"
    assert result["breadth"]["focus_count"] == 1
    assert result["breadth"]["monitor_count"] >= 1
    assert result["breadth"]["risk_alert_count"] == 1
    assert result["buckets"]["focus"][0]["symbol"] == "300750.SZ"
    assert result["buckets"]["risk_alerts"][0]["symbol"] == "000001.SZ"
    assert result["rankings"]["leaders_by_watchlist_score"][0]["symbol"] == "300750.SZ"
    assert result["meta"]["watchlist_score_schema"]["schema"] == "watchlist_score_v1"
    assert result["meta"]["review_envelope_schema"]["schema"] == "review_envelope_v1"


def test_watchlist_review_applies_filters():
    uc = WatchlistReviewUseCase()
    uc.batch_review = _BatchReview()

    req = type(
        "Req",
        (),
        {
            "symbols": ["600519.SH", "300750.SZ", "000001.SZ", "002594.SZ"],
            "watchlist_name": None,
            "trade_date": "2026-05-06",
            "start_date": None,
            "end_date": None,
            "adjust": "none",
            "provider": "akshare",
            "sort_by": "watchlist_score",
            "descending": True,
            "top_n": 10,
            "min_watchlist_score": 3.0,
            "min_relative_strength": 2.0,
            "min_return": 3.0,
            "max_drawdown_limit": 5.0,
            "min_volume_ratio": 1.2,
        },
    )()

    result = uc.execute(req)

    assert result["structure"]["coverage_ratio"] == 1.0
    assert result["structure"]["returned_ratio"] == 0.5
    assert len(result["items"]) == 2
    assert result["items"][0]["symbol"] == "300750.SZ"
    assert result["items"][1]["symbol"] == "002594.SZ"


@pytest.mark.parametrize("partial", [False, True])
def test_watchlist_return_mode_ranked_only(partial):

    class _Batch:
        def execute(self, req):
            return {
                "mode": "trade_date_review",
                "requested_trade_date": "2026-05-08",
                "requested_start_date": None,
                "requested_end_date": None,
                "items": [
                    {"symbol": "A", "relative_strength": 2, "return": 3, "max_drawdown": 1, "volume_ratio": 1.1, "tags": [], "stats": {}},
                    {"symbol": "B", "relative_strength": 1, "return": 2, "max_drawdown": 2, "volume_ratio": 1.0, "tags": [], "stats": {}},
                ],
                "partial_failure": partial,
                "errors": [{"symbol": "C", "error_code": "PROVIDER_TIMEOUT"}] if partial else [],
            }

    uc = WatchlistReviewUseCase()
    uc.batch_review = _Batch()
    req = type("Req", (), {"symbols":["A","B","C"] if partial else ["A","B"],"watchlist_name":None,"trade_date":"2026-05-08","start_date":None,"end_date":None,"adjust":"none","provider":"akshare","sort_by":"watchlist_score","descending":True,"top_n":1,"min_watchlist_score":None,"min_relative_strength":None,"min_return":None,"max_drawdown_limit":None,"min_volume_ratio":None,"return_mode":"ranked_only"})()
    result = uc.execute(req)
    member_count = 3 if partial else 2
    assert result["reviewed_count"] == 2
    assert result["partial_failure"] is partial
    assert result["structure"]["coverage_ratio"] == 2 / member_count
    assert result["structure"]["returned_ratio"] == 1 / member_count
    assert result["stats"]["avg_return"] == 3
    assert len(result["items"]) == 1
    assert result["meta"]["filters"]["return_mode"] == "ranked_only"


def test_watchlist_aliases_do_not_double_count_same_security(monkeypatch):
    from cn_stock_mcp.app.services.symbol_resolver import SymbolResolver
    from cn_stock_mcp.app.usecases.stock_review import StockReviewUseCase
    from cn_stock_mcp.server.schemas import WatchlistReviewRequest

    calls = []

    def review(self, request):
        symbol = SymbolResolver().resolve(request.symbol, "stock").symbol
        calls.append(symbol)
        return {
            "symbol": symbol, "mode": "trade_date_review", "trade_date": request.trade_date,
            "stats": {"return_pct": 9.0 if symbol == "600000.SH" else 0.0},
        }

    monkeypatch.setattr(StockReviewUseCase, "execute", review)
    symbols = ["600000", "sh600000", "600000.SH", "000001.SZ"]
    result = WatchlistReviewUseCase().execute(WatchlistReviewRequest(symbols=symbols, trade_date="2026-05-08"))

    assert sorted(calls) == ["000001.SZ", "600000.SH"]
    assert result["member_count"] == result["reviewed_count"] == 2
    assert result["stats"]["avg_return"] == 4.5
    assert result["meta"]["watchlist"]["requested_symbols"] == symbols
    assert result["meta"]["watchlist"]["resolved_symbols"] == ["600000.SH", "000001.SZ"]


@pytest.mark.parametrize("scenario", ["observed", "filtered", "unavailable"])
def test_watchlist_named_rankings_only_use_observations(monkeypatch, scenario):
    from cn_stock_mcp.server.schemas import WatchlistReviewRequest

    tool = WatchlistReviewUseCase()
    symbols = ["600519.SH", "000001.SZ", "000002.SZ"]
    items = [
        {"symbol": symbol, "mode": "range_review", "return": value, "relative_strength": rs,
         "volume_ratio": volume, "stats": {}, "source": "zhitu"}
        for symbol, value, rs, volume in zip(symbols, (None, 0.0, -2.0), (None, 0.0, None), (None, None, 1.2))
    ]
    unavailable = scenario == "unavailable"
    monkeypatch.setattr(tool.batch_review, "execute", lambda _: {
        "mode": "range_review", "items": [] if unavailable else items,
        "partial_failure": unavailable,
        "errors": [{"error_code": "PROVIDER_UNAVAILABLE"}] if unavailable else [],
    })
    result = tool.execute(WatchlistReviewRequest(
        symbols=symbols, start_date="2026-05-05", end_date="2026-05-06", top_n=3,
        min_return=10 if scenario == "filtered" else None,
    ))
    assert result["partial_failure"] is unavailable
    assert result["reviewed_count"] == (0 if unavailable else 3)
    rankings = result["rankings"]
    if scenario == "observed":
        assert len(result["items"]) == 3
        assert [row["return"] for row in rankings["leaders_by_return"]] == [0.0, -2.0]
        assert [row["relative_strength"] for row in rankings["leaders_by_relative_strength"]] == [0.0]
        assert [row["volume_ratio"] for row in rankings["leaders_by_volume_ratio"]] == [1.2]
        assert result["sentiment"]["label"] != "unknown"
        assert [row["symbol"] for row in rankings["leaders_by_watchlist_score"]] == [symbols[1], symbols[2]]
        assert next(row for row in result["items"] if row["symbol"] == symbols[1])["watchlist_score"] == 0.0
        assert result["breadth"]["unknown_count"] == 1
    else:
        assert not result["items"]
        assert all(not group for group in rankings.values())
        assert result["sentiment"]["label"] == "unknown"
        assert result["sentiment"]["score"] is None and result["sentiment"]["normalized_score"] is None
        assert "情绪 未知" in result["summary"]
        assert "sentiment_neutral" not in result["structure"]["tags"]


@pytest.mark.parametrize(("relative", "compared", "stronger", "ratio"), [
    ([1.0, None], 1, 1, None),
    ([None, None], 0, 0, None),
    ([float("inf"), float("nan")], 0, 0, None),
    ([0.0, 0.0], 2, 0, 0.0),
    ([-1.0, -2.0], 2, 0, 0.0),
    ([1.0, -2.0], 2, 1, 0.5),
    ([1.0, 2.0], 2, 2, 1.0),
])
def test_watchlist_outperform_ratio_requires_complete_returned_benchmark_comparisons(
    monkeypatch, relative, compared, stronger, ratio,
):
    from cn_stock_mcp.server.schemas import WatchlistReviewRequest

    symbols = ["600519.SH", "000001.SZ"]
    usecase = WatchlistReviewUseCase()
    monkeypatch.setattr(usecase.batch_review, "execute", lambda _: {
        "mode": "trade_date_review", "requested_trade_date": "2026-05-06",
        "items": [
            {"symbol": symbol, "trade_date": "2026-05-06", "relative_strength": value, "return": 0.0}
            for symbol, value in zip(symbols, relative)
        ],
    })
    result = usecase.execute(WatchlistReviewRequest(
        symbols=symbols, trade_date="2026-05-06", sort_by="return",
    ))
    assert [item["symbol"] for item in result["items"]] == symbols
    assert result["breadth"]["benchmark_comparison_count"] == compared
    assert result["breadth"]["stronger_than_benchmark_count"] == stronger
    assert result["structure"]["stronger_ratio"] == ratio
    assert ("benchmark_outperform" in result["structure"]["tags"]) is (ratio in (0.5, 1.0))


def test_watchlist_card_with_no_scoring_evidence_stays_unranked(monkeypatch):
    from cn_stock_mcp.server.schemas import WatchlistReviewRequest

    usecase = WatchlistReviewUseCase()
    card = {"symbol": "000001.SZ", "close": 10, "return": None,
            "relative_strength": None, "max_drawdown": None, "volume_ratio": None,
            "stats": {"up_streak": 0, "down_streak": 0}}
    monkeypatch.setattr(usecase.batch_review, "execute", lambda _: {
        "items": [card], "mode": "trade_date_review", "requested_trade_date": "2025-11-25",
    })
    args = {"symbols": ["000001.SZ"], "trade_date": "2025-11-25"}
    result = usecase.execute(WatchlistReviewRequest(**args))

    assert result["reviewed_count"] == 1 and not result["partial_failure"]
    assert result["items"][0]["close"] == 10
    assert result["items"][0]["watchlist_score"] is None
    assert result["items"][0]["status_label"] == "unknown"
    assert result["breadth"]["unknown_count"] == 1 and result["breadth"]["observe_count"] == 0
    assert not result["leaders"] and not result["laggards"]
    assert result["stats"]["avg_watchlist_score"] is None
    assert result["sentiment"]["label"] == "unknown"
    assert not usecase.execute(WatchlistReviewRequest(**args, min_watchlist_score=0))["items"]


@pytest.mark.parametrize("dates,expected,status", [
    (["2025-11-21", "2025-11-21"], "2025-11-21", "agreed"),
    (["2025-11-21"], "2025-11-21", "agreed"),
    (["2025-11-21", "2025-11-20"], None, "mixed"),
    (["2025-11-21", None], None, "partial"),
    (["2025-11-21", "2025-11-21garbage"], None, "partial"),
    ([], None, "unavailable"),
])
def test_watchlist_separates_requested_date_from_reviewed_session(monkeypatch, dates, expected, status):
    from cn_stock_mcp.server.schemas import WatchlistReviewRequest

    tool = WatchlistReviewUseCase()
    symbols = ["000001.SZ", "000002.SZ"]
    items = [
        {"symbol": symbol, "mode": "trade_date_review", "trade_date": day, "stats": {}, "return": 0}
        for symbol, day in zip(symbols, dates)
    ]
    monkeypatch.setattr(tool.batch_review, "execute", lambda _: {
        "mode": "trade_date_review", "items": items,
        "requested_trade_date": "2025-11-23",
        "partial_failure": len(items) < len(symbols),
    })
    result = tool.execute(WatchlistReviewRequest(
        symbols=symbols, trade_date="2025-11-23", return_mode="ranked_only", top_n=1,
    ))
    assert result["requested_trade_date"] == "2025-11-23"
    assert result["trade_date"] == expected
    assert result["meta"]["trade_date_evidence"]["status"] == status
    assert result["partial_failure"] is (len(dates) < len(symbols))
    assert len(result["items"]) == min(1, len(dates))


def test_watchlist_range_reports_actual_bounds_for_each_visible_ranking_sample():
    from cn_stock_mcp.server.schemas import WatchlistReviewRequest

    class SingleRangeReview:
        def execute(self, request):
            short = request.symbol == "000001.SZ"
            return {
                "symbol": request.symbol,
                "mode": "range_review", "start_date": request.start_date, "end_date": request.end_date,
                "stats": {"return_pct": 0.0 if short else 5.0},
                "meta": {"daily_session_evidence": {
                    "observed_start_date": "2026-04-28" if short else request.start_date,
                    "observed_end_date": "2026-04-29" if short else request.end_date,
                    "start_observed": not short, "end_observed": not short,
                }},
            }

    usecase = WatchlistReviewUseCase()
    usecase.batch_review.single = SingleRangeReview()
    req = WatchlistReviewRequest(
        symbols=["000001.SZ", "600519.SH"],
        start_date="2026-04-27", end_date="2026-04-30",
        top_n=1, sort_by="return",
    )
    result = usecase.execute(req)
    assert result["start_date"] == "2026-04-27" and result["end_date"] == "2026-04-30"
    assert result["stats"]["avg_return"] == 2.5
    assert result["rankings"]["leaders_by_return"][0]["symbol"] == "600519.SH"
    assert result["items"][1]["return"] == 0
    assert result["items"][1]["daily_session_evidence"]["observed_start_date"] == "2026-04-28"
    assert result["items"][1]["daily_session_evidence"]["observed_end_date"] == "2026-04-29"
    assert result["meta"]["range_sample_evidence"] == {
        "status": "mixed",
        "basis": "returned_cards_observed_daily_bar_date_bounds",
        "returned_card_count": 2,
        "dated_card_count": 2,
        "missing_effective_boundary_count": 1,
        "observed_ranges": [
            {"start_date": "2026-04-27", "end_date": "2026-04-30"},
            {"start_date": "2026-04-28", "end_date": "2026-04-29"},
        ],
    }
    assert "实际日线样本区间不一致" in result["summary"]

    ranked = usecase.execute(req.model_copy(update={"return_mode": "ranked_only"}))
    assert ranked["stats"]["avg_return"] == 5
    assert ranked["meta"]["range_sample_evidence"]["status"] == "agreed"
    assert ranked["meta"]["range_sample_evidence"]["returned_card_count"] == 1
    assert ranked["meta"]["range_sample_evidence"]["missing_effective_boundary_count"] == 0
    assert "实际日线样本区间不一致" not in ranked["summary"]


def test_range_watchlist_freshness_uses_returned_stock_bars_not_benchmarks():
    from cn_stock_mcp.server.mcp_server import MCPServerStub, MCPTool
    from cn_stock_mcp.server.schemas import WatchlistReviewRequest

    class SingleRangeReview:
        def execute(self, request):
            old = request.symbol == "000001.SZ"
            return {
                "symbol": request.symbol,
                "mode": "range_review",
                "start_date": request.start_date,
                "end_date": request.end_date,
                "stats": {"return_pct": 5 if old else 1},
                "benchmark": {"latest_bar": {"time": "2026-04-28"}},
                "meta": {"daily_session_evidence": {
                    "observed_start_date": "2026-04-28" if old else request.start_date,
                    "observed_end_date": "2026-04-29" if old else request.end_date,
                    "start_observed": not old,
                    "end_observed": not old,
                }},
            }

    usecase = WatchlistReviewUseCase()
    usecase.batch_review.single = SingleRangeReview()
    server = MCPServerStub(name="test", version="1")
    server.register_tool(MCPTool(
        name="watchlist_review", description="", input_model=WatchlistReviewRequest, handler=usecase.execute,
    ))
    request = {
        "symbols": ["000001.SZ", "600519.SH"],
        "start_date": "2026-04-27", "end_date": "2026-04-30",
        "top_n": 1, "sort_by": "return",
    }
    for options, expected, state in (
        ({}, "2026-04-30", "mixed"),
        ({"return_mode": "ranked_only"}, "2026-04-29", "agreed"),
        ({"min_return": 10}, None, "unavailable"),
    ):
        result = server.call_tool("watchlist_review", {**request, **options})
        assert result["success"]
        assert result["meta"]["freshness"]["as_of"] == expected
        assert result["data"]["meta"]["source_date"] == expected
        assert result["data"]["meta"]["range_sample_evidence"]["status"] == state
        assert result["data"]["trade_date"] is None
        assert result["data"]["reviewed_count"] == 2


@pytest.mark.parametrize(("ratios", "descending", "expected"), [
    ([0.0, None], True, ["600001.SH"]),
    ([None, None], False, []),
    ([0.0, 2.0], True, ["600002.SH", "600001.SH"]),
    ([0.0, 2.0], False, ["600001.SH", "600002.SH"]),
])
def test_watchlist_ranked_only_uses_cards_with_observed_requested_metric(monkeypatch, ratios, descending, expected):
    from cn_stock_mcp.server.schemas import WatchlistReviewRequest

    usecase = WatchlistReviewUseCase()
    symbols = ["600001.SH", "600002.SH"]
    cards = [
        {
            "symbol": symbol, "mode": "range_review", "return": 1.0,
            "max_drawdown": 0.0, "volume_ratio": ratio, "stats": {},
            "daily_session_evidence": {"observed_start_date": "2026-05-06", "observed_end_date": "2026-05-13",
                                       "start_observed": True, "end_observed": True},
        }
        for symbol, ratio in zip(symbols, ratios)
    ]
    monkeypatch.setattr(usecase.batch_review, "execute", lambda _: {
        "mode": "range_review", "items": cards, "partial_failure": False,
        "requested_start_date": "2026-05-06", "requested_end_date": "2026-05-13",
    })
    req = WatchlistReviewRequest(
        symbols=symbols, start_date="2026-05-06", end_date="2026-05-13", sort_by="volume_ratio",
        descending=descending, top_n=2, return_mode="ranked_only",
    )
    ranked = usecase.execute(req)
    assert [item["symbol"] for item in ranked["items"]] == expected
    assert ranked["meta"]["ranked_count"] == len(expected)
    assert ranked["meta"]["filtered_count"] == ranked["reviewed_count"] == 2 and not ranked["partial_failure"]
    assert ranked["structure"]["coverage_ratio"] == 1.0
    assert ranked["structure"]["returned_ratio"] == len(expected) / 2
    assert ranked["meta"]["range_sample_evidence"]["returned_card_count"] == len(expected)
    assert ranked["meta"]["source_date"] == ("2026-05-13" if expected else None)
    assert ranked["stats"]["avg_return"] == (1.0 if expected else None)
    assert (ranked["sentiment"]["label"] == "unknown") is (not expected)
    full = usecase.execute(req.model_copy(update={"return_mode": "full"}))
    assert {item["symbol"] for item in full["items"]} == set(symbols)
    assert full["meta"]["ranked_count"] == full["meta"]["filtered_count"] == 2
    assert full["structure"]["coverage_ratio"] == full["structure"]["returned_ratio"] == 1.0
