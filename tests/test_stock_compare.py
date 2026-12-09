"""Tests for stock_compare usecase with mocked providers."""
from unittest.mock import MagicMock, patch

import pytest

from cn_stock_mcp.app.usecases.stock_compare import StockCompareUseCase
from cn_stock_mcp.server.schemas import StockCompareRequest


def _make_sina_rows():
    return [
        {"代码": "sh600519", "名称": "贵州茅台", "最新价": 1800.0, "涨跌额": 10.0, "涨跌幅": 0.56, "买入": 1800.0, "卖出": 1800.1, "昨收": 1790.0, "今开": 1795.0, "最高": 1810.0, "最低": 1790.0, "成交量": 5000000.0, "成交额": 9000000000.0, "时间戳": "15:00:00"},
        {"代码": "sz000858", "名称": "五粮液", "最新价": 140.5, "涨跌额": 2.1, "涨跌幅": 1.52, "买入": 140.5, "卖出": 140.51, "昨收": 138.4, "今开": 139.0, "最高": 141.0, "最低": 138.5, "成交量": 30000000.0, "成交额": 4200000000.0, "时间戳": "15:00:00"},
    ]


def _make_zhitu_quotes():
    from cn_stock_mcp.app.models.quote import Quote
    return {
        "600519.SH": Quote(symbol="600519.SH", name="贵州茅台", sec_type="stock", source="zhitu", price=1800.0, change_percent=0.56, pe=32.5, pb=10.1, market_cap=2.26e12, float_market_cap=1.8e12, turnover_rate=0.35, volume=5000000, turnover=9e9),
        "000858.SZ": Quote(symbol="000858.SZ", name="五粮液", sec_type="stock", source="zhitu", price=140.5, change_percent=1.52, pe=22.1, pb=6.3, market_cap=5.5e11, float_market_cap=4.2e11, turnover_rate=0.82, volume=30000000, turnover=4.2e9),
    }


def _make_financial_rows():
    return [
        {"选项": "常用指标", "指标": "营业总收入", "20260331": 5.47e10, "20251231": 1.72e11},
        {"选项": "常用指标", "指标": "归母净利润", "20260331": 2.72e10, "20251231": 8.23e10},
        {"选项": "常用指标", "指标": "净资产收益率", "20260331": 12.5, "20251231": 34.2},
        {"选项": "常用指标", "指标": "毛利率", "20260331": 91.2, "20251231": 91.5},
        {"选项": "常用指标", "指标": "资产负债率", "20260331": 19.3, "20251231": 18.9},
    ]


def test_stock_compare_quote():
    uc = StockCompareUseCase()
    # Pre-fill stock_screen cache
    from cn_stock_mcp.app.usecases.stock_screen import StockScreenUseCase
    screen_uc = StockScreenUseCase()
    screen_uc.spot_cache.set("screen:spot_all", _make_sina_rows())

    try:
        req = StockCompareRequest(symbols=["600519.SH", "000858.SZ"], include=["quote"], provider="akshare")
        result = uc.execute(req)
    finally:
        # Clear cache to avoid polluting other tests
        screen_uc.spot_cache.set("screen:spot_all", None)
    assert result["total_count"] == 2
    item1 = result["items"][0]
    assert item1["symbol"] == "600519.SH"
    assert item1["latest_price"] == 1800.0
    assert item1["change_pct"] == 0.56
    assert item1["source_quote"] == "akshare_sina"


def test_stock_compare_valuation():
    uc = StockCompareUseCase()
    mock_zhitu = MagicMock()
    mock_zhitu.get_quotes.return_value = _make_zhitu_quotes()
    with patch.object(uc.router, "get_provider", return_value=mock_zhitu):
        req = StockCompareRequest(symbols=["600519.SH", "000858.SZ"], include=["valuation"])
        result = uc.execute(req)
    assert result["total_count"] == 2
    item1 = result["items"][0]
    assert item1["pe"] == 32.5
    assert item1["pb"] == 10.1
    assert item1["market_cap"] == 2.26e12
    assert item1["source_valuation"] == "zhitu"
    assert item1["latest_price"] == 1800.0 and not item1["source_quote"]


def test_stock_compare_financial():
    uc = StockCompareUseCase()
    mock_ak = MagicMock()
    mock_ak.get_financial_abstract.return_value = _make_financial_rows()
    with patch.object(uc.router, "get_provider", return_value=mock_ak):
        req = StockCompareRequest(symbols=["600519.SH", "000858.SZ"], include=["financial"])
        result = uc.execute(req)
    assert result["total_count"] == 2
    item = result["items"][0]
    assert item["revenue"] == 5.47e10
    assert item["net_profit"] == 2.72e10
    assert item["roe"] == 12.5
    assert item["gross_margin"] == 91.2
    assert item["debt_ratio"] == 19.3


def test_stock_compare_combined():
    uc = StockCompareUseCase()
    # Fill Sina cache
    from cn_stock_mcp.app.usecases.stock_screen import StockScreenUseCase
    screen_uc = StockScreenUseCase()
    screen_uc.spot_cache.set("screen:spot_all", _make_sina_rows())

    mock_zhitu = MagicMock()
    mock_zhitu.get_quotes.return_value = _make_zhitu_quotes()
    mock_zhitu.get_quote.side_effect = lambda symbol, _st: _make_zhitu_quotes()[symbol]

    def mock_get_provider(name):
        if name == "zhitu":
            return mock_zhitu
        return MagicMock()

    try:
        with patch.object(uc.router, "get_provider", side_effect=mock_get_provider):
            req = StockCompareRequest(symbols=["600519.SH", "000858.SZ"], include=["quote", "valuation"])
            result = uc.execute(req)
    finally:
        screen_uc.spot_cache.set("screen:spot_all", None)
    assert result["total_count"] == 2
    item1 = result["items"][0]
    # Has both quote and valuation data
    assert item1["latest_price"] == 1800.0  # from Zhitu under the default route
    assert item1["pe"] == 32.5  # from Zhitu


def test_stock_compare_min_2_symbols():
    from pydantic import ValidationError
    try:
        StockCompareRequest(symbols=["600519.SH"])
        assert False
    except ValidationError as e:
        assert "at least 2" in str(e) or "min_length" in str(e)


def test_stock_compare_max_10_symbols():
    from pydantic import ValidationError
    try:
        StockCompareRequest(symbols=[f"{i:06d}.SH" for i in range(11)])
        assert False
    except ValidationError as e:
        assert "at most 10" in str(e) or "max_length" in str(e)


def test_stock_compare_requires_two_distinct_symbols_and_nonempty_layers():
    from pydantic import ValidationError

    with pytest.raises(ValidationError, match="2 distinct"):
        StockCompareRequest(symbols=["600519.SH", " 600519.SH "])
    with pytest.raises(ValidationError, match="comparison layer"):
        StockCompareRequest(symbols=["600519.SH", "000858.SZ"], include=[])


def test_stock_compare_summary():
    uc = StockCompareUseCase()
    mock_zhitu = MagicMock()
    mock_zhitu.get_quotes.return_value = _make_zhitu_quotes()
    with patch.object(uc.router, "get_provider", return_value=mock_zhitu):
        req = StockCompareRequest(symbols=["600519.SH", "000858.SZ"], include=["valuation"])
        result = uc.execute(req)
    assert "对比" in result["summary"]


def test_stock_compare_valuation_accepts_provider_list_contract():
    uc = StockCompareUseCase()
    mock_zhitu = MagicMock()
    mock_zhitu.get_quotes.return_value = list(_make_zhitu_quotes().values())
    with patch.object(uc.router, "get_provider", return_value=mock_zhitu):
        req = StockCompareRequest(symbols=["600519.SH", "000858.SZ"], include=["valuation"])
        result = uc.execute(req)

    assert result["partial_failure"] is False
    assert result["items"][0]["pe"] == 32.5
    assert result["items"][1]["pb"] == 6.3


def test_stock_compare_valuation_reports_fallback_source():
    uc = StockCompareUseCase()
    from cn_stock_mcp.app.models.quote import Quote

    class _Router:
        def choose_provider(self, *args, **kwargs):
            from cn_stock_mcp.app.services.provider_types import ProviderSelection
            return ProviderSelection(primary="zhitu", fallback=["akshare"])

        def get_provider(self, name):
            if name == "zhitu":
                raise __import__("cn_stock_mcp.providers.errors", fromlist=["ProviderError"]).ProviderError(
                    "PROVIDER_UNAVAILABLE", "offline", retryable=True
                )
            return type(
                "Fallback",
                (),
                {"get_quotes": lambda self, symbols, sec_type=None: [
                    Quote(symbol=symbol, sec_type="stock", source="akshare", pe=1.0)
                    for symbol in symbols
                ]},
            )()

    uc.router = _Router()
    result = uc.execute(StockCompareRequest(symbols=["600519.SH", "000858.SZ"], include=["valuation"]))

    assert {item["source_valuation"] for item in result["items"]} == {"akshare"}


def test_stock_compare_financial_accepts_current_tuple_snapshot_contract():
    from cn_stock_mcp.app.models.financial import FinancialSnapshot

    uc = StockCompareUseCase()
    mock_ak = MagicMock()
    mock_ak.get_financial_abstract.return_value = (
        [],
        FinancialSnapshot(
            symbol="600519.SH",
            report_date="2026-06-30",
            operating_revenue=100.0,
            net_profit=20.0,
            roe_weighted=0.125,
            sale_gross_margin=0.45,
            assets_debt_ratio=0.4,
            basic_eps=1.2,
        ),
        [],
    )
    with patch.object(uc.router, "get_provider", return_value=mock_ak):
        req = StockCompareRequest(symbols=["600519.SH", "000858.SZ"], include=["financial"])
        result = uc.execute(req)

    # The first symbol is populated from the snapshot; the second is an
    # explicit partial failure because the mock has no second-period result.
    assert result["items"][0]["revenue"] == 100.0
    assert result["items"][0]["roe"] == 12.5
    assert result["partial_failure"] is False


def test_stock_compare_financial_accepts_normalized_abstract_rows():
    from cn_stock_mcp.providers.adapters.akshare_stock_compare_adapters import merge_financial
    from cn_stock_mcp.app.models.stock_compare import StockCompareItem

    item = StockCompareItem(symbol="600519.SH", name="")
    rows = [
        {"report_date": "2026-06-30", "metric_name": "operating_income_total", "value": 100.0},
        {"report_date": "2026-06-30", "metric_name": "index_weighted_avg_roe", "value": 0.1},
    ]

    merged = merge_financial(item, rows)

    assert merged.revenue == 100.0
    assert merged.roe == 10.0
    assert merged.source_financial == "akshare"


def test_stock_compare_quote_cache_miss_is_reported_instead_of_silent_success():
    uc = StockCompareUseCase()
    with patch.object(uc.router, "choose_provider", side_effect=RuntimeError("offline")):
        req = StockCompareRequest(symbols=["600519.SH", "000858.SZ"], include=["quote"])
        result = uc.execute(req)

    assert result["partial_failure"] is True
    assert len(result["errors"]) == 2


def test_stock_compare_quote_honors_requested_provider():
    uc = StockCompareUseCase()
    with patch.object(uc.router, "choose_provider", side_effect=RuntimeError("offline")) as choose:
        request = StockCompareRequest(
            symbols=["600519.SH", "000858.SZ"],
            include=["quote"],
            provider="akshare",
        )
        uc.execute(request)

    assert choose.call_count == 2
    assert all(call.kwargs["preferred"] == "akshare" for call in choose.call_args_list)


def test_stock_compare_valuation_does_not_overwrite_claimed_quote_source():
    from cn_stock_mcp.app.usecases.stock_screen import StockScreenUseCase
    from cn_stock_mcp.app.models.quote import Quote

    use_case = StockCompareUseCase()
    screen = StockScreenUseCase()
    screen.spot_cache.set("screen:spot_all", _make_sina_rows())
    provider = MagicMock()
    provider.get_quotes.return_value = {
        "600519.SH": Quote(symbol="600519.SH", name="估值侧名称", sec_type="stock",
                           source="zhitu", price=1234, change_percent=9, turnover=12,
                           amplitude=8, pe=42),
    }
    from cn_stock_mcp.providers.errors import ProviderError
    primary = MagicMock()
    primary.get_quotes.side_effect = ProviderError("PROVIDER_UNAVAILABLE", "synthetic offline", retryable=True)
    try:
        with patch.object(use_case.router, "get_provider", side_effect=lambda name: primary if name == "akshare" else provider):
            result = use_case.execute(StockCompareRequest(
                symbols=["600519.SH", "000858.SZ"], include=["quote", "valuation"], provider="akshare",
            ))
    finally:
        screen.spot_cache.set("screen:spot_all", None)
    item = result["items"][0]
    assert item["source_quote"] == "akshare_sina"
    assert item["source_valuation"] == "zhitu" and item["pe"] == 42
    assert item["latest_price"] == 1800 and item["change_pct"] == .56
    assert item["turnover"] == 9000000000 and item["amplitude"] is None
    assert item["name"] == "贵州茅台"


@pytest.mark.parametrize("preferred,akshare_enabled,fallback,expected", [
    ("zhitu", True, False, "zhitu"),
    (None, True, True, "zhitu"),
    ("akshare", False, True, "zhitu"),
    ("akshare", True, True, "akshare_sina"),
])
def test_warm_sina_quote_cache_cannot_override_effective_route(preferred, akshare_enabled, fallback, expected):
    from cn_stock_mcp.app.usecases.stock_screen import StockScreenUseCase

    use_case = StockCompareUseCase()
    screen = StockScreenUseCase()
    zhitu = MagicMock()
    zhitu.get_quote.side_effect = lambda symbol, _st: _make_zhitu_quotes()[symbol]
    settings = MagicMock(zhitu_enabled=True, akshare_enabled=akshare_enabled, enable_provider_fallback=fallback)
    try:
        screen.spot_cache.set("screen:spot_all", _make_sina_rows())
        with patch.object(use_case.router, "_settings", settings), patch.object(
            use_case.router, "get_provider", return_value=zhitu
        ):
            result = use_case.execute(StockCompareRequest(
                symbols=["600519.SH", "000858.SZ"], include=["quote"], provider=preferred,
            ))
    finally:
        screen.spot_cache.set("screen:spot_all", None)
    assert [item["source_quote"] for item in result["items"]] == [expected, expected]
    assert zhitu.get_quote.call_count == (2 if expected == "zhitu" else 0)
    assert result["meta"]["layers"]["quote"] == {
        "cached": 2 if expected == "akshare_sina" else 0,
        "fetched": 2 if expected == "zhitu" else 0,
    }


def test_compare_dividend_cold_loads_once_and_shared_cache_preserves_observed_zero(monkeypatch):
    from cn_stock_mcp.app.usecases.dividend_rank import DividendRankUseCase
    from cn_stock_mcp.server.schemas import DividendRankRequest

    monkeypatch.setattr(DividendRankUseCase, "_shared_rank_cache", None)
    provider = MagicMock()
    provider.get_dividend_history_rank.return_value = [
        {"代码": "600519", "名称": "甲", "年均股息": 0},
        {"代码": "000858", "名称": "乙", "年均股息": 2.75},
        {"代码": "600000", "名称": "丙", "年均股息": float("inf")},
    ]
    uc = StockCompareUseCase()
    monkeypatch.setattr(uc.router, "get_provider", lambda _: provider)
    request = StockCompareRequest(symbols=["600519.SH", "000858.SZ", "600000.SH"], include=["dividend"])
    for expected_cache in (False, True):
        result = uc.execute(request)
        assert [item["dividend_yield"] for item in result["items"]] == [0.0, 2.75, None]
        assert result["partial_failure"] is True
        assert len(result["errors"]) == 1 and result["errors"][0]["symbol"] == "600000.SH"
        layer = result["meta"]["layers"]["dividend"]
        assert layer["cache_hit"] is expected_cache
        assert layer["basis"] == "historical_annual_average"
        assert layer["unit"] == "percent"
    rank_uc = DividendRankUseCase()
    monkeypatch.setattr(rank_uc.router, "get_provider", lambda _: provider)
    rank_uc.execute(DividendRankRequest(include=["rank"]))
    provider.get_dividend_history_rank.assert_called_once_with()


def test_compare_dividend_does_not_use_warm_cache_if_source_disabled(monkeypatch):
    from cn_stock_mcp.app.usecases.dividend_rank import DividendRankUseCase

    monkeypatch.setattr(DividendRankUseCase, "_shared_rank_cache", None)
    DividendRankUseCase().rank_cache.set("dividend:history_rank", [{"代码": "600519", "年均股息": 2}])
    uc = StockCompareUseCase()
    monkeypatch.setattr(uc.router._settings, "akshare_enabled", False)
    result = uc.execute(StockCompareRequest(symbols=["600519.SH", "000858.SZ"], include=["dividend"]))
    assert result["partial_failure"] is True
    assert result["errors"][0]["error_code"] == "PROVIDER_DISABLED"
    assert all(item["dividend_yield"] is None for item in result["items"])


def test_compare_without_dividend_layer_never_fetches_dividend_history(monkeypatch):
    uc = StockCompareUseCase()
    provider = MagicMock()
    provider.get_quotes.return_value = _make_zhitu_quotes()
    monkeypatch.setattr(uc.router, "get_provider", lambda _: provider)
    result = uc.execute(StockCompareRequest(symbols=["600519.SH", "000858.SZ"], include=["valuation"]))
    assert "dividend" not in result["meta"]["layers"]
    provider.get_dividend_history_rank.assert_not_called()


@pytest.mark.parametrize("primary_pe,fallback_enabled,expected_sources,expected_calls", [
    (None, True, ["akshare", "akshare"], ["zhitu", "akshare"]),
    (None, False, ["", ""], ["zhitu"]),
    (0.0, True, ["zhitu", ""], ["zhitu"]),
])
def test_compare_reports_only_observed_valuation(monkeypatch, primary_pe, fallback_enabled, expected_sources, expected_calls):
    from cn_stock_mcp.app.models.quote import Quote
    from cn_stock_mcp.app.services.provider_types import ProviderSelection

    uc = StockCompareUseCase()
    symbols = ["600519.SH", "000858.SZ"]
    providers = {"zhitu": MagicMock(), "akshare": MagicMock()}
    providers["zhitu"].get_quotes.return_value = [
        Quote(symbol=symbol, sec_type="stock", source="zhitu", price=11, pe=primary_pe if i == 0 else float("inf"))
        for i, symbol in enumerate(symbols)
    ]
    providers["akshare"].get_quotes.return_value = [
        Quote(symbol=symbol, sec_type="stock", source="akshare", price=12, pe=-2)
        for symbol in symbols
    ]
    monkeypatch.setattr(uc.router, "choose_provider", lambda *args, **kwargs:
                        ProviderSelection(primary="zhitu", fallback=["akshare"] if fallback_enabled else []))
    calls = []
    def get_provider(name):
        calls.append(name)
        return providers[name]
    monkeypatch.setattr(uc.router, "get_provider", get_provider)

    result = uc.execute(StockCompareRequest(symbols=symbols, include=["valuation"]))
    assert [item["source_valuation"] for item in result["items"]] == expected_sources
    assert [item["latest_price"] for item in result["items"]] == [12 if "akshare" in calls else 11] * 2
    assert [item["pe"] for item in result["items"]] == (
        [-2, -2] if "akshare" in calls else [primary_pe, None]
    )
    missing = [symbol for symbol, source in zip(symbols, expected_sources) if not source]
    assert result["partial_failure"] is bool(missing)
    assert [error["symbol"] for error in result["errors"]] == missing
    assert all(error["layer"] == "valuation" for error in result["errors"])
    assert calls == expected_calls


@pytest.mark.parametrize("fallback_error,expected_code", [
    (RuntimeError("private backend traceback detail"), "INTERNAL_ERROR"),
    ("timeout", "PROVIDER_TIMEOUT"),
])
def test_compare_retains_price_only_rows_when_valuation_fallback_fails(monkeypatch, fallback_error, expected_code):
    from cn_stock_mcp.app.models.quote import Quote
    from cn_stock_mcp.app.services.provider_types import ProviderSelection
    from cn_stock_mcp.providers.errors import ProviderError

    uc = StockCompareUseCase()
    symbols = ["600519.SH", "000858.SZ"]
    primary, backup = MagicMock(), MagicMock()
    primary.get_quotes.return_value = [
        Quote(symbol=symbol, sec_type="stock", source="zhitu", name="Sample", price=i + 11)
        for i, symbol in enumerate(symbols)
    ]
    backup.get_quotes.side_effect = (ProviderError("PROVIDER_TIMEOUT", "timed out", retryable=True)
                                     if fallback_error == "timeout" else fallback_error)
    monkeypatch.setattr(uc.router, "choose_provider", lambda *args, **kwargs:
                        ProviderSelection(primary="zhitu", fallback=["akshare"]))
    monkeypatch.setattr(uc.router, "get_provider", lambda name: primary if name == "zhitu" else backup)

    result = uc.execute(StockCompareRequest(symbols=symbols, include=["valuation"]))
    assert [(item["latest_price"], item["name"], item["source_valuation"]) for item in result["items"]] == [
        (11, "Sample", ""), (12, "Sample", ""),
    ]
    layer = result["meta"]["layers"]["valuation"]
    assert layer["attempted"] == ["zhitu", "akshare"]
    assert layer["final_provider"] == "zhitu" and not layer["used_fallback"]
    assert result["partial_failure"]
    assert result["errors"][0]["error_code"] == expected_code and result["errors"][0]["provider"] == "akshare"
    assert result["errors"][0]["retryable"] is (fallback_error == "timeout")
    assert "private backend traceback detail" not in str(result)
    assert [error["symbol"] for error in result["errors"][1:]] == symbols


def test_quote_comparison_does_not_treat_unobserved_cache_row_as_hit():
    from cn_stock_mcp.app.usecases.stock_screen import StockScreenUseCase

    uc = StockCompareUseCase()
    cache = StockScreenUseCase().spot_cache
    cache.set("screen:spot_all", [
        {"代码": "sh600519", "名称": "名称不是行情", "最新价": float("nan"), "涨跌幅": float("inf")},
        {"代码": "sz000858", "名称": "实测零", "涨跌幅": 0, "成交量": 0},
    ])
    fallback = MagicMock()
    fallback.get_quote.return_value = _make_zhitu_quotes()["600519.SH"]
    try:
        with patch.object(uc.router, "get_provider", return_value=fallback):
            result = uc.execute(StockCompareRequest(
                symbols=["600519.SH", "000858.SZ"], include=["quote"], provider="akshare",
            ))
    finally:
        cache.set("screen:spot_all", None)
    assert result["meta"]["layers"]["quote"] == {"cached": 1, "fetched": 1}
    assert [item["source_quote"] for item in result["items"]] == ["zhitu", "akshare_sina"]
    assert result["items"][0]["latest_price"] == 1800.0
    assert result["items"][1]["change_pct"] == result["items"][1]["volume"] == 0
    fallback.get_quote.assert_called_once_with("600519.SH", "stock")


@pytest.mark.parametrize(
    ("ratios", "expected"),
    [
        pytest.param((-1.25, 0.333, 1.5), (-125.0, 33.3, 150.0), id="negative-roe-and-debt-over-100"),
        pytest.param((1.5, -1.25, 1.0), (150.0, -125.0, 100.0), id="large-and-exact-100"),
        pytest.param((0.0, None, 0.5), (0.0, None, 50.0), id="measured-zero-and-missing"),
        pytest.param((1e308, -1e308, 0.75), (None, None, 75.0), id="conversion-overflow"),
    ],
)
def test_stock_compare_uses_fraction_unit_for_normalized_snapshot(ratios, expected):
    from cn_stock_mcp.app.models.financial import FinancialSnapshot
    from cn_stock_mcp.app.models.stock_compare import StockCompareItem
    from cn_stock_mcp.providers.adapters.akshare_stock_compare_adapters import merge_financial

    item = StockCompareItem(symbol="600001.SH", name="")
    snapshot = FinancialSnapshot(
        symbol=item.symbol, report_date="2025-12-31",
        roe_weighted=ratios[0], sale_gross_margin=ratios[1], assets_debt_ratio=ratios[2],
        operating_revenue=120_000_000, net_profit=0, basic_eps=0,
    )
    result = merge_financial(item, ([], snapshot, []))
    assert result.roe == (None if expected[0] is None else pytest.approx(expected[0]))
    assert result.gross_margin == (None if expected[1] is None else pytest.approx(expected[1]))
    assert result.debt_ratio == (None if expected[2] is None else pytest.approx(expected[2]))
    assert (result.revenue, result.net_profit, result.eps, result.source_financial) == (120_000_000, 0, 0, "akshare")


def test_stock_compare_legacy_financial_units_remain_compatible():
    from cn_stock_mcp.app.models.stock_compare import StockCompareItem
    from cn_stock_mcp.providers.adapters.akshare_stock_compare_adapters import merge_financial

    item = StockCompareItem(symbol="600001.SH", name="")
    for legacy in (
        [
            {"指标": "净资产收益率", "20251231": -1.25},
            {"指标": "毛利率", "20251231": 0.25},
            {"指标": "资产负债率", "20251231": 35.0},
        ],
        {"snapshot": {"roe_weighted": -1.25, "sale_gross_margin": 0.25, "assets_debt_ratio": 35.0}},
    ):
        result = merge_financial(item, legacy)
        assert (result.roe, result.gross_margin, result.debt_ratio) == (-1.25, 25.0, 35.0)
