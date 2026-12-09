from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from cn_stock_mcp.app.models.index_compose import IndexComposeSummary, IndexConstituentItem
from cn_stock_mcp.app.models.profile import StockProfile, StockProfileDetail
from cn_stock_mcp.app.models.quote import Quote
from cn_stock_mcp.app.usecases.index_enhance import IndexEnhanceUseCase
from cn_stock_mcp.server.schemas import IndexEnhanceRequest


class _Compose:
    def execute(self, request):
        return {
            "summary": IndexComposeSummary(index_code=request.index_code, index_name="沪深300", constituent_count=3).model_dump(),
            "items": [
                IndexConstituentItem(symbol="600519", name="贵州茅台", exchange="SH", weight=6.0).model_dump(),
                IndexConstituentItem(symbol="300750", name="宁德时代", exchange="SZ", weight=4.0).model_dump(),
                IndexConstituentItem(symbol="000858", name="五粮液", exchange="SZ", weight=2.0).model_dump(),
            ],
            "used_fallback_endpoint": False,
        }


class _History:
    def execute(self, request):
        assert request.symbol == "000300.SH"
        assert request.sec_type == "index"
        return {"items": [SimpleNamespace(close=101.0, prev_close=100.0)]}


def _quotes():
    return {
        "600519.SH": Quote(symbol="600519.SH", name="贵州茅台", sec_type="stock", price=1600, change_percent=2.0, source="mock"),
        "300750.SZ": Quote(symbol="300750.SZ", name="宁德时代", sec_type="stock", price=250, change_percent=-1.0, source="mock"),
        "000858.SZ": Quote(symbol="000858.SZ", name="五粮液", sec_type="stock", price=150, change_percent=3.0, source="mock"),
    }


def _industry_detail(symbol, industry):
    return StockProfileDetail(profile=StockProfile(symbol=symbol, industry=industry, source="mock"), source="mock")


def test_index_enhance_weighted_compare():
    uc = IndexEnhanceUseCase()
    uc.index_compose = _Compose()
    uc.stock_history = _History()
    uc._get_quotes = MagicMock(return_value=_quotes())
    uc._get_industries = MagicMock(return_value={
        "600519.SH": "白酒",
        "300750.SZ": "电池",
        "000858.SZ": "白酒",
    })

    result = uc.execute(IndexEnhanceRequest(index_code="000300", top_n=3, weighting="weight"))

    assert result["summary"]["benchmark_return"] == 1.0
    assert round(result["summary"]["enhanced_return"], 4) == 1.1667
    assert round(result["summary"]["excess_return"], 4) == 0.1667
    assert result["summary"]["outperform_count"] == 2
    assert result["summary"]["underperform_count"] == 1
    assert result["members"][0]["industry"] == "白酒"
    assert result["weight_exposure"]["top1_weight_percent"] == 50.0
    assert result["weight_exposure"]["top3_weight_percent"] == 100.0
    assert result["industry_coverage"]["known_count"] == 3
    assert result["industry_coverage"]["unknown_count"] == 0
    industries = {x["industry"]: x for x in result["industry_exposure"]}
    assert industries["白酒"]["member_count"] == 2
    assert industries["白酒"]["weight_sum"] == 8.0
    assert round(industries["白酒"]["contribution_sum"], 4) == 0.18
    assert "日期未核实的快照估算" in result["summary_text"]
    assert "跑赢" not in result["summary_text"]


def test_index_enhance_equal_weight():
    uc = IndexEnhanceUseCase()
    uc.index_compose = _Compose()
    uc.stock_history = _History()
    uc._get_quotes = MagicMock(return_value=_quotes())
    uc._get_industries = MagicMock(return_value={})

    result = uc.execute(IndexEnhanceRequest(index_code="000300.SH", top_n=3, weighting="equal"))

    assert round(result["summary"]["enhanced_return"], 4) == 1.3333
    assert result["summary"]["total_weight"] is None
    assert result["summary"]["method"] == "top_weight_equal_quote"
    assert result["industry_coverage"]["known_count"] == 0
    assert result["industry_coverage"]["unknown_count"] == 3


def test_index_return_uses_first_and_last_bar_for_a_range():
    from cn_stock_mcp.providers.adapters.index_enhance_adapters import calc_index_return

    assert calc_index_return(
        [SimpleNamespace(close=100.0), SimpleNamespace(close=110.0)]
    ) == 10.0


def test_index_enhance_schema_rejects_empty_index_code():
    try:
        IndexEnhanceRequest(index_code="  ")
    except ValueError as exc:
        assert "index_code is required" in str(exc)
    else:
        raise AssertionError("expected ValueError")


def test_index_enhance_get_industries_uses_cache():
    uc = IndexEnhanceUseCase()
    uc.profile_cache.set("index_enhance:industry:600519.SH", "白酒")
    provider = MagicMock()
    provider.get_profile.return_value = _industry_detail("300750.SZ", "电池")
    uc.router.choose_provider = MagicMock(return_value=SimpleNamespace(primary="zhitu", fallback=[]))
    uc.router.get_provider = MagicMock(return_value=provider)

    industries = uc._get_industries(["600519.SH", "300750.SZ"])

    assert industries == {"600519.SH": "白酒", "300750.SZ": "电池"}
    provider.get_profile.assert_called_once_with("300750.SZ", include=["profile"])


def test_index_enhance_does_not_compare_historical_index_with_live_member_quotes():
    class History:
        def execute(self, req):
            assert req.start_date == "2026-05-06" and req.end_date == "2026-05-08"
            return {"items": [SimpleNamespace(close=100.0), SimpleNamespace(close=110.0)]}

    usecase = IndexEnhanceUseCase()
    usecase.index_compose = _Compose()
    usecase.stock_history = History()
    usecase._get_quotes = MagicMock(return_value=_quotes())
    usecase._get_industries = MagicMock(return_value={})
    result = usecase.execute(IndexEnhanceRequest(index_code="000300", top_n=3,
        start_date="2026-05-06", end_date="2026-05-08"))

    assert result["summary"]["benchmark_return"] == 10.0
    assert result["summary"]["excess_return"] is None
    assert result["summary"]["enhanced_return"] is None
    assert result["weight_exposure"]["total_weight"] == 12.0
    assert all(item["change_percent"] is None and item["excess_vs_index"] is None for item in result["members"])
    assert result["meta"]["constituent_basis"] == "current_provider_snapshot"
    usecase._get_quotes.assert_not_called()


def test_index_enhance_does_not_report_equal_returns_as_index_weighted():
    class UnweightedCompose(_Compose):
        def execute(self, request):
            result = super().execute(request)
            for row in result["items"]:
                row["weight"] = None
            result["used_fallback_endpoint"] = True
            return result

    uc = IndexEnhanceUseCase()
    uc.index_compose = UnweightedCompose()
    uc.stock_history = _History()
    uc._get_quotes = MagicMock(return_value=_quotes())
    uc._get_industries = MagicMock(return_value={})
    result = uc.execute(IndexEnhanceRequest(index_code="000300", top_n=3, weighting="weight"))
    summary = result["summary"]
    assert summary["enhanced_return"] is summary["excess_return"] is None
    assert summary["total_weight"] is None
    assert summary["benchmark_return"] == 1.0
    assert summary["method"] == "weighted_quote_unavailable"
    assert result["members"][0]["change_percent"] == 2.0
    assert result["compose_used_fallback_endpoint"] is True
    assert "未计算" in result["summary_text"]
    equal = uc.execute(IndexEnhanceRequest(index_code="000300", top_n=3, weighting="equal"))
    assert round(equal["summary"]["enhanced_return"], 4) == 1.3333
    assert equal["summary"]["method"] == "top_weight_equal_quote"


def test_index_weighted_sample_excludes_nonfinite_and_invalid_inputs():
    from cn_stock_mcp.app.models.index_enhance import IndexEnhanceMemberItem
    from cn_stock_mcp.providers.adapters.index_enhance_adapters import calc_enhanced_return

    invalid = [
        IndexEnhanceMemberItem(symbol="A", weight=float("inf"), change_percent=30),
        IndexEnhanceMemberItem(symbol="B", weight=-1, change_percent=40),
        IndexEnhanceMemberItem(symbol="C", weight=2, change_percent=float("nan")),
        IndexEnhanceMemberItem(symbol="D", weight=None, change_percent=90),
    ]
    assert calc_enhanced_return(invalid, "weight") == (None, None)
    assert calc_enhanced_return([
        *invalid, IndexEnhanceMemberItem(symbol="E", weight=0, change_percent=10),
    ], "weight") == (None, 0.0)
    assert calc_enhanced_return([
        *invalid, IndexEnhanceMemberItem(symbol="E", weight=2, change_percent=0),
    ], "weight") == (0.0, 2.0)


def test_index_enhance_labels_partial_weighted_sample():
    class PartiallyWeightedCompose(_Compose):
        def execute(self, request):
            result = super().execute(request)
            result["items"][1]["weight"] = None
            result["items"][2]["weight"] = 0.0
            return result

    uc = IndexEnhanceUseCase()
    uc.index_compose = PartiallyWeightedCompose()
    uc.stock_history = _History()
    uc._get_quotes = MagicMock(return_value=_quotes())
    uc._get_industries = MagicMock(return_value={})
    result = uc.execute(IndexEnhanceRequest(index_code="000300", top_n=3))
    assert result["summary"]["enhanced_return"] == 2.0
    assert result["summary"]["total_weight"] == 6.0
    assert result["meta"]["weighting_coverage"] == "partial_sample"
    assert result["meta"]["weighted_member_count"] == 1
    assert result["meta"]["returned_member_count"] == 3
    assert "1/3" in result["summary_text"]


@pytest.mark.parametrize(
    ("benchmark_day", "timestamps", "expected_days"),
    [
        pytest.param("2025-12-30", ["2025-12-31"] * 3, ["2025-12-31"], id="newer-quotes"),
        pytest.param("2025-12-31", ["2025-12-30"] * 3, ["2025-12-30"], id="older-quotes"),
        pytest.param("2025-12-31", ["2025-12-31", "2025-12-30", None], ["2025-12-30", "2025-12-31"], id="mixed-quotes"),
        pytest.param("2025-12-31", ["2025-12-30T16:01:00Z"] * 3, None, id="offset-aligned"),
        pytest.param("20251231", [None, "not-a-date", "2025-12-31"], None, id="unknown-compatibility"),
        pytest.param("NaT", ["2025-12-31"] * 3, None, id="unknown-benchmark-time"),
    ],
)
def test_index_enhance_does_not_compare_known_mismatched_observation_days(benchmark_day, timestamps, expected_days):
    uc = IndexEnhanceUseCase()
    uc.index_compose = _Compose()
    uc.stock_history = MagicMock()
    uc.stock_history.execute.return_value = {
        "items": [{"time": "2025-12-29", "close": 100.0}, {"time": benchmark_day, "close": 101.0}],
    }
    uc._get_quotes = MagicMock(return_value={
        sym: quote.model_copy(update={"timestamp": ts})
        for (sym, quote), ts in zip(_quotes().items(), timestamps, strict=True)
    })
    uc._get_industries = MagicMock(return_value={})

    result = uc.execute(IndexEnhanceRequest(index_code="000300", top_n=3))
    summary = result["summary"]
    assert summary["benchmark_return"] == 1.0
    assert summary["enhanced_return"] == pytest.approx(7 / 6)
    assert result["meta"]["weighting_coverage"] == "complete_sample"
    assert all(member["weighted_contribution"] is not None for member in result["members"])
    if expected_days is None:
        assert summary["excess_return"] == pytest.approx(1 / 6)
        assert "comparison_unavailable_reason" not in result["meta"]
        if benchmark_day == "2025-12-31":
            assert "跑赢" in result["summary_text"]
            assert "comparison_date_evidence" not in result["meta"]
    else:
        assert "comparison_date_evidence" not in result["meta"]
        assert summary["excess_return"] is None
        assert (summary["outperform_count"], summary["underperform_count"]) == (0, 0)
        assert all(m["excess_vs_index"] is None for m in result["members"])
        assert all(i["excess_contribution_sum"] is None for i in result["industry_exposure"])
        assert "不计算超额收益" in result["summary_text"]
        assert all(s not in result["summary_text"] for s in ("跑赢", "跑输"))
        assert result["meta"]["comparison_unavailable_reason"] == "benchmark_quote_date_mismatch"
        assert result["meta"]["compared_member_count"] == 0
        assert result["meta"]["benchmark_observation_date"] == benchmark_day
        assert result["meta"]["observed_member_quote_dates"] == expected_days
        assert ("不代表同日组合" in result["summary_text"]) == (len(expected_days) > 1)


@pytest.mark.parametrize(("benchmark_raw", "timestamps", "benchmark_day", "known_days", "undated", "weighting"), [
    ("2025-12-31", [None, None, None], "2025-12-31", [], 3, "weight"),
    ("20251231", [None, "not-a-date", "2025-12-31"], "2025-12-31", ["2025-12-31"], 2, "equal"),
    ("NaT", ["2025-12-31"] * 3, None, ["2025-12-31"], 0, "weight"),
])
def test_index_enhance_unverified_dates_keep_numeric_estimates_but_qualify_summary(
    benchmark_raw, timestamps, benchmark_day, known_days, undated, weighting,
):
    uc = IndexEnhanceUseCase()
    uc.index_compose = _Compose()
    uc.stock_history = MagicMock()
    uc.stock_history.execute.return_value = {"items": [
        {"time": "2025-12-30", "close": 100.0}, {"time": benchmark_raw, "close": 101.0},
    ]}
    uc._get_quotes = MagicMock(return_value={
        symbol: quote.model_copy(update={"timestamp": timestamp})
        for (symbol, quote), timestamp in zip(_quotes().items(), timestamps, strict=True)
    })
    uc._get_industries = MagicMock(return_value={})
    data = uc.execute(IndexEnhanceRequest(index_code="000300", top_n=3, weighting=weighting))

    assert data["summary"]["benchmark_return"] == 1.0
    assert data["summary"]["excess_return"] == pytest.approx(1 / 6 if weighting == "weight" else 1 / 3)
    assert [row["excess_vs_index"] for row in data["members"]] == [1.0, -2.0, 2.0]
    assert data["industry_exposure"][0]["excess_contribution_sum"] is not None
    if weighting == "weight":
        assert data["meta"]["weighting_coverage"] == "complete_sample"
    assert data["meta"]["comparison_date_evidence"] == {
        "status": "unverified",
        "benchmark_observation_date": benchmark_day,
        "observed_member_quote_dates": known_days,
        "finite_member_quote_count": 3,
        "undated_member_quote_count": undated,
    }
    text = data["summary_text"]
    assert "日期未核实的快照估算" in text and "估算差值" in text
    assert ("基准日期不可核实" in text) is (benchmark_day is None)
    assert (f"{undated}/3 只参与成分比较的报价日期不可核实" in text) is (undated > 0)
    assert "跑赢" not in text and "跑输" not in text


def test_zero_weight_quote_with_unknown_date_is_only_a_member_estimate():
    class ZeroWeightCompose(_Compose):
        def execute(self, request):
            result = super().execute(request)
            for item in result["items"]:
                item["weight"] = 0
            return result

    uc = IndexEnhanceUseCase()
    uc.index_compose = ZeroWeightCompose()
    uc.stock_history = MagicMock()
    uc.stock_history.execute.return_value = {"items": [
        {"time": "2025-12-30", "close": 100.0}, {"time": "2025-12-31", "close": 101.0},
    ]}
    quote = _quotes()["600519.SH"].model_copy(update={"change_percent": 0.0})
    uc._get_quotes = MagicMock(return_value={quote.symbol: quote})
    uc._get_industries = MagicMock(return_value={})
    data = uc.execute(IndexEnhanceRequest(index_code="000300", top_n=3))

    assert data["summary"]["enhanced_return"] is data["summary"]["excess_return"] is None
    assert data["meta"]["weighting_coverage"] == "unavailable"
    assert data["members"][0]["change_percent"] == 0.0 and data["members"][0]["excess_vs_index"] == -1.0
    assert data["meta"]["comparison_date_evidence"]["undated_member_quote_count"] == 1
    assert "未计算指数权重收益" in data["summary_text"]
    assert "成分比较仅为日期未核实的快照估算" in data["summary_text"]
    assert "跑赢" not in data["summary_text"] and "跑输" not in data["summary_text"]


@pytest.mark.parametrize("benchmark_available", [True, False])
def test_no_date_estimate_without_finite_benchmark_and_member_change(benchmark_available):
    uc = IndexEnhanceUseCase()
    uc.index_compose = _Compose()
    uc.stock_history = MagicMock()
    uc.stock_history.execute.return_value = {"items": (
        [{"time": "NaT", "close": 100.0}, {"time": "NaT", "close": 101.0}] if benchmark_available else []
    )}
    uc._get_quotes = MagicMock(return_value={} if benchmark_available else _quotes())
    uc._get_industries = MagicMock(return_value={})
    data = uc.execute(IndexEnhanceRequest(index_code="000300", top_n=3))

    assert data["summary"]["excess_return"] is None
    assert "comparison_date_evidence" not in data["meta"]
    assert "日期未核实的快照估算" not in data["summary_text"]
