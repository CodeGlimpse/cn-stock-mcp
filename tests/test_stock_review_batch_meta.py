import pytest

from cn_stock_mcp.app.usecases.stock_review_batch import StockReviewBatchUseCase


class _Single:
    def execute(self, req):
        mapping = {
            "600519.SH": {"relative_strength_pct": -3.0, "return_pct": -5.0, "max_drawdown_pct": 9.0, "volume_ratio": 1.2, "up_streak": 0, "down_streak": 2},
            "000001.SZ": {"relative_strength_pct": 2.5, "return_pct": 3.0, "max_drawdown_pct": 2.0, "volume_ratio": 0.9, "up_streak": 2, "down_streak": 0},
            "300750.SZ": {"relative_strength_pct": 5.0, "return_pct": 8.0, "max_drawdown_pct": 4.0, "volume_ratio": 1.5, "up_streak": 3, "down_streak": 0},
        }
        stats = mapping[req.symbol]
        return {
            "symbol": req.symbol,
            "mode": "trade_date_review",
            "trade_date": req.trade_date,
            "latest_bar": type("Bar", (), {"close": 100.0})(),
            "benchmark": {"symbol": "000001.SH", "name": "上证指数"},
            "stats": stats,
            "summary": f"summary for {req.symbol}",
            "source": "akshare",
        }


def test_stock_review_batch_sorts_by_relative_strength_desc():
    uc = StockReviewBatchUseCase()
    uc.single = _Single()

    req = type(
        "Req",
        (),
        {
            "symbols": ["600519.SH", "000001.SZ", "300750.SZ"],
            "trade_date": "2026-05-01",
            "start_date": None,
            "end_date": None,
            "adjust": "none",
            "provider": "akshare",
            "sort_by": "relative_strength",
            "descending": True,
            "top_n": 2,
            "min_relative_strength": None,
            "min_return": None,
            "max_drawdown_limit": None,
            "min_volume_ratio": None,
        },
    )()

    result = uc.execute(req)

    assert result["count"] == 2
    assert result["items"][0]["symbol"] == "300750.SZ"
    assert result["items"][1]["symbol"] == "000001.SZ"
    assert "high_volume" in result["items"][0]["tags"]
    assert result["groups"]["strong_candidates"] >= 1
    assert result["summary"]


def test_stock_review_batch_applies_filters():
    uc = StockReviewBatchUseCase()
    uc.single = _Single()

    req = type(
        "Req",
        (),
        {
            "symbols": ["600519.SH", "000001.SZ", "300750.SZ"],
            "trade_date": "2026-05-01",
            "start_date": None,
            "end_date": None,
            "adjust": "none",
            "provider": "akshare",
            "sort_by": "return",
            "descending": True,
            "top_n": 5,
            "min_relative_strength": 1.0,
            "min_return": 1.0,
            "max_drawdown_limit": 5.0,
            "min_volume_ratio": 1.0,
        },
    )()

    result = uc.execute(req)

    assert result["count"] == 1
    assert result["items"][0]["symbol"] == "300750.SZ"


def test_stock_review_batch_keeps_input_order_for_error_collection_with_concurrency():
    class _SingleMaybeFail:
        def execute(self, req):
            if req.symbol == "000001.SZ":
                raise Exception("boom")
            stats = {
                "relative_strength_pct": 1.0,
                "return_pct": 2.0,
                "max_drawdown_pct": 1.0,
                "volume_ratio": 1.0,
                "up_streak": 0,
                "down_streak": 0,
            }
            return {
                "symbol": req.symbol,
                "mode": "trade_date_review",
                "trade_date": req.trade_date,
                "latest_bar": type("Bar", (), {"close": 100.0})(),
                "benchmark": {"symbol": "000001.SH", "name": "上证指数"},
                "stats": stats,
                "summary": f"summary for {req.symbol}",
                "source": "akshare",
            }

    uc = StockReviewBatchUseCase()
    original_run_single = uc._run_single

    def _fake_run_single(symbol, request):
        req = type(
            "Req",
            (),
            {
                "symbol": symbol,
                "trade_date": request.trade_date,
                "start_date": request.start_date,
                "end_date": request.end_date,
                "adjust": request.adjust,
                "provider": request.provider,
            },
        )()
        try:
            return _SingleMaybeFail().execute(req)
        except Exception as exc:
            return exc

    uc._run_single = _fake_run_single

    req = type(
        "Req",
        (),
        {
            "symbols": ["600519.SH", "000001.SZ", "300750.SZ"],
            "trade_date": "2026-05-01",
            "start_date": None,
            "end_date": None,
            "adjust": "none",
            "provider": "akshare",
            "sort_by": "return",
            "descending": True,
            "top_n": 5,
            "min_relative_strength": None,
            "min_return": None,
            "max_drawdown_limit": None,
            "min_volume_ratio": None,
        },
    )()

    result = uc.execute(req)

    assert result["partial_failure"] is True
    assert result["errors"][0]["symbol"] == "000001.SZ"
    uc._run_single = original_run_single


@pytest.mark.parametrize(("bounds", "filters", "shown", "status", "source_date"), [
    ([("2026-05-06", "2026-05-07"), ("2026-05-06", "2026-05-08")],
     {}, 2, "mixed", "2026-05-08"),
    ([("2026-05-06", "2026-05-07"), ("2026-05-06", "2026-05-08")],
     {"top_n": 1}, 1, "agreed", "2026-05-07"),
    ([("2026-05-06", "2026-05-07"), ("2026-05-06", "2026-05-08")],
     {"min_return": 4}, 1, "agreed", "2026-05-07"),
    ([("2026-05-06", "2026-05-07"), None],
     {}, 2, "partial", "2026-05-07"),
    ([None, ("2026-05-08", "2026-05-07")],
     {}, 2, "unavailable", None),
    ([("2026-05-06", "2026-05-07"), ("2026-05-06", "2026-05-08")],
     {"min_return": 9}, 0, "unavailable", None),
])
def test_stock_review_batch_range_uses_returned_stock_observations_for_freshness(
    monkeypatch, bounds, filters, shown, status, source_date,
):
    from cn_stock_mcp.server.mcp_server import create_server

    symbols = ["600519.SH", "000001.SZ"]
    review_results = {}
    for i, (symbol, dates) in enumerate(zip(symbols, bounds, strict=True)):
        evidence = {} if dates is None else {
            "observed_start_date": dates[0], "observed_end_date": dates[1],
        }
        review_results[symbol] = {
            "symbol": symbol, "mode": "range_review",
            "start_date": "2026-05-06", "end_date": "2026-05-08",
            "stats": {"return_pct": 4.0-i},
            "benchmark": {"latest_bar": {"time": "2026-05-06"}},
            "meta": {"daily_session_evidence": evidence},
        }

    monkeypatch.setattr(StockReviewBatchUseCase, "_collect_reviews", lambda _self, _req: review_results)
    payload = create_server(profile_override="full").call_tool("stock_review_batch", {
        "symbols": symbols, "start_date": "2026-05-06", "end_date": "2026-05-09",
        "sort_by": "return", **filters,
    })
    assert payload["success"]
    data = payload["data"]
    assert data["requested_end_date"] == "2026-05-09"
    assert data["count"] == shown
    assert data["filtered_from"] == 2
    assert [row["return"] for row in data["items"]] == [4.0, 3.0][:shown]
    assert data["meta"]["source_date"] == payload["meta"]["freshness"]["as_of"] == source_date
    evidence = data["meta"]["range_sample_evidence"]
    assert evidence["status"] == status and evidence["sample_card_count"] == shown
    if shown:
        assert data["items"][0]["benchmark"]["latest_bar"]["time"] == "2026-05-06"


@pytest.mark.parametrize(("evidence", "values", "all_status", "rank_status", "summary"), [
    (["full", None], [2.0, 0.0], "partial", "partial", "无法核验"),
    ([None, "reversed"], [2.0, 0.0], "unavailable", "unavailable", "无法核验"),
    (["full", "full", "short"], [2.0, 0.0, None], "mixed", "agreed", "末位 000001.SZ"),
    (["short", "short"], [2.0, 0.0], "agreed", "agreed", "未覆盖有效区间边界"),
])
def test_batch_range_summary_requires_agreed_bounds_only_among_comparable_cards(
    monkeypatch, evidence, values, all_status, rank_status, summary,
):
    from cn_stock_mcp.server.mcp_server import create_server

    variants = {
        "full": dict(observed_start_date="2026-05-06", observed_end_date="2026-05-08",
                     start_observed=True, end_observed=True),
        "short": dict(observed_start_date="2026-05-06", observed_end_date="2026-05-07",
                      start_observed=True, end_observed=False),
        "reversed": dict(observed_start_date="2026-05-08", observed_end_date="2026-05-07"),
        None: None,
    }
    symbols = ["600519.SH", "000001.SZ", "300750.SZ"][:len(values)]
    replay = {
        symbol: {
            "symbol": symbol, "mode": "range_review",
            "start_date": "2026-05-06", "end_date": "2026-05-08",
            "stats": {"return_pct": metric},
            "meta": {"daily_session_evidence": variants[bounds]},
        }
        for symbol, metric, bounds in zip(symbols, values, evidence, strict=True)
    }
    monkeypatch.setattr(StockReviewBatchUseCase, "_collect_reviews", lambda _self, _req: replay)
    payload = create_server(profile_override="full").call_tool("stock_review_batch", {
        "symbols": symbols, "start_date": "2026-05-06", "end_date": "2026-05-08", "sort_by": "return",
    })
    assert payload["success"]
    data = payload["data"]
    assert [card["return"] for card in data["items"]] == values
    assert summary in data["summary"], data["summary"]
    if rank_status != "agreed":
        assert "首位" not in data["summary"] and "末位" not in data["summary"], data["summary"]
    else:
        assert "首位 600519.SH，末位 000001.SZ" in data["summary"]
    meta = data["meta"]
    assert meta["range_sample_evidence"]["status"] == all_status
    bounds = meta["sort_metric_evidence"]["range_boundaries"]
    assert bounds["status"] == rank_status
    assert bounds["sample_card_count"] == 2
    if rank_status == "partial":
        assert bounds["dated_card_count"] == 1
    if rank_status == "unavailable":
        assert bounds["observed_ranges"] == []
