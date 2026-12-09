import pytest
from cn_stock_mcp.providers.adapters.akshare_financial_adapters import (
    build_financial_snapshot_from_abstract,
    build_financial_history_from_abstract,
    adapt_akshare_financial_detail_row,
    build_financial_summary_text,
    normalize_report_date,
)
from cn_stock_mcp.app.models.financial import (
    FinancialSnapshot,
    FinancialHistoryPoint,
    FinancialDetailItem,
)


# ---- Sample data mimicking stock_financial_abstract_new_ths ----

def _make_abstract_rows(report_date: str = "2026-03-31", quarter_name: str = "2026一季度") -> list[dict]:
    """Generate sample abstract rows for testing."""
    base_metrics = {
        "operating_income_total": 352.77e8,
        "parent_holder_net_profit": 145.23e8,
        "index_deduct_holder_net_profit": 144.88e8,
        "basic_eps": 0.67,
        "calc_per_net_assets": 22.15,
        "per_capital_reserve": 1.46,
        "per_undistributed_profits": 13.52,
        "index_per_operating_cash_flow_net": 1.95,
        "index_weighted_avg_roe": 0.0305,
        "index_full_diluted_roe": 0.0298,
        "sale_gross_margin": 0.4532,
        "sale_net_interest_ratio": 0.1201,
        "assets_debt_ratio": 0.9175,
        "equity_ratio": 0.28,
        "current_ratio": 1.02,
        "quick_ratio": 1.02,
        "conservative_quick_ratio": 1.02,
        "inventory_turnover_days": 0,
        "inventory_turnover_ratio": 0,
        "receive_accounts_turnover_days": 0,
        "business_cycle": 0,
    }
    yoy_metrics = {
        "calculate_parent_holder_net_profit_yoy_growth_ratio": -0.0618,
        "deduct_net_profit_yoy_growth_ratio": 3.1688,
        "calculate_operating_income_total_yoy_growth_ratio": -0.0352,
    }
    rows = []
    for metric_name, value in base_metrics.items():
        rows.append({
            "report_date": report_date,
            "report_name": "2026一季报",
            "report_period": "2026-1",
            "quarter_name": quarter_name,
            "metric_name": metric_name,
            "value": value,
            "single": value,
            "yoy": None,
            "mom": None,
            "single_yoy": None,
        })
    for metric_name, value in yoy_metrics.items():
        rows.append({
            "report_date": report_date,
            "report_name": "2026一季报",
            "report_period": "2026-1",
            "quarter_name": quarter_name,
            "metric_name": metric_name,
            "value": value,
            "single": value,
            "yoy": None,
            "mom": None,
            "single_yoy": None,
        })
    return rows


def _make_multi_period_rows() -> list[dict]:
    """Generate sample abstract rows across two periods."""
    rows = _make_abstract_rows("2026-03-31", "2026一季度")
    rows2 = _make_abstract_rows("2025-12-31", "2025年报")
    # Override some values for the second period
    for row in rows2:
        if row["metric_name"] == "operating_income_total":
            row["value"] = 1314.42e8
        elif row["metric_name"] == "parent_holder_net_profit":
            row["value"] = 426.33e8
        elif row["metric_name"] == "index_weighted_avg_roe":
            row["value"] = 0.0938
    return rows + rows2


@pytest.mark.parametrize("reported,expected", [
    ("2026-03-31", "2026-03-31"),
    (20260331, "2026-03-31"),
    (" 20260331 ", "2026-03-31"),
    ("2026-06-30 00:00:00", "2026-06-30"),
    ("2026-06-30T00:00:00.123456789+08:00", "2026-06-30"),
    ("2026-03-31 23:59:59-0530", "2026-03-31"),
    ("2026-03-31T00:00:00Z", "2026-03-31"),
    ("2026-06-31 00:00:00", None),
    ("2026-06-30 24:00:00", None),
    ("2026-06-30 13:60:00", None),
    ("2026-06-30T00:00:00+00:60", None),
    ("2026-06-30T00:00:00-24:00", None),
    ("2026-06-30T00:00:00Zjunk", None),
    ("2026-06-30?", None),
    ("2026-06-30X00:00:00", None),
    ("2026-W27-2", None),
])
def test_normalize_report_date_requires_valid_full_provider_value(reported, expected):
    assert normalize_report_date(reported) == expected


def test_financial_detail_never_assigns_malformed_timestamp_to_a_report_day():
    detail = adapt_akshare_financial_detail_row({
        "report_date": "2026-06-30T24:00:00", "metric_name": "total_current_assets", "value": 0,
    })
    # The existing string field still represents an unknown report date as blank.
    assert detail.report_date == ""
    assert detail.value == 0


# ---- build_financial_snapshot_from_abstract ----

def test_snapshot_basic():
    rows = _make_abstract_rows()
    snap = build_financial_snapshot_from_abstract("000001.SZ", rows)

    assert isinstance(snap, FinancialSnapshot)
    assert snap.symbol == "000001.SZ"
    assert snap.report_date == "2026-03-31"
    assert snap.quarter_name == "2026一季度"
    assert snap.operating_revenue == pytest.approx(352.77e8)
    assert snap.net_profit == pytest.approx(145.23e8)
    assert snap.deduct_net_profit == pytest.approx(144.88e8)
    assert snap.basic_eps == pytest.approx(0.67)
    assert snap.per_net_assets == pytest.approx(22.15)
    assert snap.roe_weighted == pytest.approx(0.0305)
    assert snap.sale_net_margin == pytest.approx(0.1201)
    assert snap.assets_debt_ratio == pytest.approx(0.9175)
    assert snap.net_profit_yoy == pytest.approx(-0.0618)
    assert snap.deduct_net_profit_yoy == pytest.approx(3.1688)
    assert snap.revenue_yoy == pytest.approx(-0.0352)


def test_snapshot_specific_report_date():
    rows = _make_multi_period_rows()
    snap = build_financial_snapshot_from_abstract("000001.SZ", rows, report_date="2025-12-31")

    assert snap.report_date == "2025-12-31"
    assert snap.operating_revenue == pytest.approx(1314.42e8)
    assert snap.net_profit == pytest.approx(426.33e8)


def test_snapshot_uses_latest_when_no_report_date():
    rows = _make_multi_period_rows()
    snap = build_financial_snapshot_from_abstract("000001.SZ", rows)

    # Should use the latest date
    assert snap.report_date == "2026-03-31"


def test_snapshot_empty_rows():
    snap = build_financial_snapshot_from_abstract("000001.SZ", [])
    assert snap.symbol == "000001.SZ"
    assert snap.report_date is None
    assert snap.operating_revenue is None


# ---- build_financial_history_from_abstract ----

def test_history_basic():
    rows = _make_multi_period_rows()
    history = build_financial_history_from_abstract(rows, recent_n=8)

    assert len(history) == 2
    assert all(isinstance(h, FinancialHistoryPoint) for h in history)
    # Sorted descending by date
    assert history[0].report_date == "2026-03-31"
    assert history[1].report_date == "2025-12-31"
    assert history[0].operating_revenue == pytest.approx(352.77e8)
    assert history[1].operating_revenue == pytest.approx(1314.42e8)


def test_history_limits_to_recent_n():
    rows = _make_multi_period_rows()
    history = build_financial_history_from_abstract(rows, recent_n=1)
    assert len(history) == 1
    assert history[0].report_date == "2026-03-31"


def test_history_empty():
    history = build_financial_history_from_abstract([], recent_n=8)
    assert history == []


# ---- adapt_akshare_financial_detail_row ----

def test_adapt_detail_row():
    row = {
        "report_date": "2026-03-31",
        "report_name": "2026一季报",
        "report_period": "2026-1",
        "quarter_name": "2026一季度",
        "metric_name": "total_current_assets",
        "value": 5.2e12,
        "single": 5.2e12,
        "yoy": 0.05,
        "mom": -0.02,
        "single_yoy": 0.04,
    }
    item = adapt_akshare_financial_detail_row(row)

    assert isinstance(item, FinancialDetailItem)
    assert item.report_date == "2026-03-31"
    assert item.report_name == "2026一季报"
    assert item.quarter_name == "2026一季度"
    assert item.metric_name == "total_current_assets"
    assert item.value == pytest.approx(5.2e12)
    assert item.yoy == pytest.approx(0.05)
    assert item.mom == pytest.approx(-0.02)


def test_adapt_detail_row_missing_fields():
    row = {"report_date": "2026-03-31", "report_name": "", "quarter_name": "", "metric_name": "test", "value": None}
    item = adapt_akshare_financial_detail_row(row)
    assert item.value is None
    assert item.yoy is None


def test_adapt_detail_row_false_value():
    row = {"report_date": "2026-03-31", "metric_name": "test", "value": False}
    item = adapt_akshare_financial_detail_row(row)
    assert item.value is None


# ---- build_financial_summary_text ----

def test_summary_text_full():
    snap = FinancialSnapshot(
        symbol="000001.SZ",
        report_date="2026-03-31",
        quarter_name="2026一季度",
        operating_revenue=352.77e8,
        revenue_yoy=-0.0352,
        net_profit=145.23e8,
        net_profit_yoy=-0.0618,
        roe_weighted=0.0305,
        sale_net_margin=0.1201,
        assets_debt_ratio=0.9175,
        basic_eps=0.67,
    )
    text = build_financial_summary_text(snap, "000001.SZ")
    assert "000001.SZ" in text
    assert "2026一季度" in text
    assert "营收" in text
    assert "净利" in text
    assert "ROE" in text
    assert "EPS" in text


def test_summary_text_empty():
    text = build_financial_summary_text(None, "000001.SZ")
    assert "000001.SZ" in text
    assert "暂无" in text


def test_summary_text_no_report_date():
    snap = FinancialSnapshot(symbol="000001.SZ")
    text = build_financial_summary_text(snap, "000001.SZ")
    assert "暂无" in text


# ---- Schema validation ----

def test_stock_financial_request_defaults():
    from cn_stock_mcp.server.schemas import StockFinancialRequest

    req = StockFinancialRequest(symbol="000001.SZ")
    assert req.symbol == "000001.SZ"
    assert req.include == ["snapshot", "history"]
    assert req.statement == "income"
    assert req.history_n == 8


def test_stock_financial_request_details_only():
    from cn_stock_mcp.server.schemas import StockFinancialRequest

    req = StockFinancialRequest(symbol="000001.SZ", include=["details"], statement="balance")
    assert req.include == ["details"]
    assert req.statement == "balance"


def test_stock_financial_request_empty_include_fails():
    from cn_stock_mcp.server.schemas import StockFinancialRequest

    with pytest.raises(ValueError, match="at least one"):
        StockFinancialRequest(symbol="000001.SZ", include=[])


def test_stock_financial_request_invalid_report_date():
    from cn_stock_mcp.server.schemas import StockFinancialRequest

    with pytest.raises(ValueError):
        StockFinancialRequest(symbol="000001.SZ", report_date="not-a-date")


def test_stock_financial_request_dedup_include():
    from cn_stock_mcp.server.schemas import StockFinancialRequest

    req = StockFinancialRequest(symbol="000001.SZ", include=["snapshot", "snapshot", "history"])
    assert req.include == ["snapshot", "history"]


def test_financial_tool_accepts_modern_akshare_statement_contract(monkeypatch):
    from types import SimpleNamespace

    from cn_stock_mcp.app.usecases.stock_financial import StockFinancialUseCase
    from cn_stock_mcp.providers.akshare_provider import AKShareProvider
    from cn_stock_mcp.server.schemas import StockFinancialRequest

    calls = []

    def endpoint(name, rows):
        def fetch(*, symbol, indicator):
            calls.append((name, symbol, indicator))
            return SimpleNamespace(to_dict=lambda *, orient: rows)
        return fetch

    rows = _make_abstract_rows()
    endpoints = SimpleNamespace(
        stock_financial_key_indicator_ths=endpoint("abstract", rows),
        stock_profit_sheet_ths=endpoint("income", rows),
        stock_balance_sheet_ths=endpoint("balance", rows),
        stock_cash_flow_sheet_ths=endpoint("cashflow", rows),
    )
    monkeypatch.setattr(AKShareProvider, "_require_ak", lambda self: endpoints)
    usecase = StockFinancialUseCase()
    for statement in ("income", "balance", "cashflow"):
        data = usecase.execute(StockFinancialRequest(
            symbol="600519.SH", statement=statement, include=["snapshot", "history", "details"],
        ))
        assert data["snapshot"]["operating_revenue"] == rows[0]["value"]
        assert data["history"][0]["report_date"] == rows[0]["report_date"]
        assert data["detail_statement"] == statement
        assert data["details"][0]["metric_name"] == rows[0]["metric_name"]
        assert data["details"][0]["value"] == rows[0]["value"]
        assert calls[-2:] == [("abstract", "600519", "按报告期"), (statement, "600519", "按报告期")]


def test_financial_detail_legacy_income_does_not_require_unrelated_statements(monkeypatch):
    from types import SimpleNamespace

    from cn_stock_mcp.providers.akshare_provider import AKShareProvider
    from cn_stock_mcp.providers.errors import ProviderError

    def benefit(*, symbol):
        assert symbol == "600519"
        return SimpleNamespace(to_dict=lambda *, orient: [
            {"报告期": "2026-03-31", "报表核心指标": "一季报", "营业收入": 4},
        ])

    endpoints = SimpleNamespace(stock_financial_benefit_ths=benefit)
    monkeypatch.setattr(AKShareProvider, "_require_ak", lambda self: endpoints)
    provider = AKShareProvider()
    detail, = provider.get_financial_detail("600519.SH", "income")
    assert (detail.report_date, detail.metric_name, detail.value) == ("2026-03-31", "营业收入", 4)
    with pytest.raises(ProviderError) as missing:
        provider.get_financial_detail("600519.SH", "cashflow")
    assert missing.value.code == "PROVIDER_UNAVAILABLE"


def test_stock_financial_honors_history_window_above_eight(monkeypatch):
    from types import SimpleNamespace
    from cn_stock_mcp.app.usecases.stock_financial import StockFinancialUseCase
    from cn_stock_mcp.providers.akshare_provider import AKShareProvider
    from cn_stock_mcp.server.schemas import StockFinancialRequest

    dates = [f"{year}-12-31" for year in range(2014, 2027)]
    rows = [row for date in dates for row in _make_abstract_rows(report_date=date)]
    endpoint = lambda *, symbol: SimpleNamespace(to_dict=lambda *, orient: rows)
    monkeypatch.setattr(AKShareProvider, "_require_ak", lambda self: SimpleNamespace(
        stock_financial_abstract_new_ths=endpoint,
    ))
    uc = StockFinancialUseCase()
    for limit in (12, 30, 3, 8):
        result = uc.execute(StockFinancialRequest(
            symbol="600519.SH", include=["history"], history_n=limit,
        ))
        assert [point["report_date"] for point in result["history"]] == dates[::-1][:limit]
        assert result["snapshot"] is None


@pytest.mark.parametrize("requested,matched", [
    ("2025-12-31", True), ("2024-12-31", False), ("20251231", True),
])
def test_financial_requested_report_date_requires_matching_snapshot_and_details(monkeypatch, requested, matched):
    from types import SimpleNamespace

    from cn_stock_mcp.app.usecases.stock_financial import StockFinancialUseCase
    from cn_stock_mcp.providers.akshare_provider import AKShareProvider
    from cn_stock_mcp.server.schemas import StockFinancialRequest

    rows = _make_abstract_rows() + _make_abstract_rows(report_date="20251231")
    endpoints = SimpleNamespace(
        stock_financial_abstract_new_ths=lambda **_: SimpleNamespace(to_dict=lambda *, orient: rows),
        stock_financial_debt_new_ths=lambda **_: SimpleNamespace(to_dict=lambda *, orient: rows),
    )
    monkeypatch.setattr(AKShareProvider, "_require_ak", lambda self: endpoints)
    uc = StockFinancialUseCase()
    result = uc.execute(StockFinancialRequest(symbol="600519.SH", statement="balance",
        include=["snapshot", "history", "details"], report_date=requested))
    if matched:
        assert result["snapshot"]["report_date"] == "2025-12-31"
        assert result["snapshot"]["operating_revenue"] is not None
        assert {item["report_date"] for item in result["details"]} == {"2025-12-31"}
    else:
        assert result["snapshot"]["report_date"] is None
        assert result["details"] == []
        assert "财务数据暂无" in result["summary"]
    assert [point["report_date"] for point in result["history"]] == ["2026-03-31", "2025-12-31"]


def test_financial_nan_values_are_unavailable_not_rendered_metrics():
    import math

    from cn_stock_mcp.providers.adapters.akshare_financial_adapters import (
        adapt_akshare_financial_detail_row,
        build_financial_history_from_abstract,
        build_financial_snapshot_from_abstract,
    )

    rows = [
        {"report_date": "2026-03-31", "quarter_name": "2026一季度", "metric_name": key, "value": value}
        for key, value in (
            ("operating_income_total", 230000000.0),
            ("calculate_operating_income_total_yoy_growth_ratio", math.nan),
            ("parent_holder_net_profit", 0.0),
            ("calculate_parent_holder_net_profit_yoy_growth_ratio", -0.125),
            ("index_weighted_avg_roe", math.inf),
            ("sale_net_interest_ratio", 0.0),
            ("assets_debt_ratio", -math.inf),
        )
    ]
    snap = build_financial_snapshot_from_abstract("600000.SH", rows)
    history = build_financial_history_from_abstract(rows)[0]
    detail = adapt_akshare_financial_detail_row({**rows[1], "single": 0, "yoy": True})
    for result in (snap, history):
        assert result.revenue_yoy is None
        assert result.roe_weighted is None
        assert result.assets_debt_ratio is None
        assert result.net_profit == result.sale_net_margin == 0.0
        assert result.net_profit_yoy == -0.125
    assert detail.value is None
    assert detail.single == 0
    assert detail.yoy is None
    summary = build_financial_summary_text(snap, "600000.SH")
    assert "nan" not in summary and "inf" not in summary
    assert "净利率0.00%" in summary and "同比-12.5%" in summary


def test_financial_abstract_keeps_zero_when_duplicate_row_lacks_value():
    rows = [
        {"report_date": "2026-09-30", "quarter_name": "三季报", "metric_name": "parent_holder_net_profit", "value": 0},
        {"report_date": "2026-09-30", "quarter_name": "三季报", "metric_name": "parent_holder_net_profit", "value": None},
    ]
    for supplied in (rows, rows[::-1]):
        snapshot = build_financial_snapshot_from_abstract("000001.SZ", supplied)
        history = build_financial_history_from_abstract(supplied)
        assert snapshot.net_profit == history[0].net_profit == 0
        assert snapshot.conflicting_fields == history[0].conflicting_fields == []


def test_financial_abstract_conflicting_finite_values_are_order_independent():
    rows = [
        {"report_date": "2026-09-30", "quarter_name": "三季报", "metric_name": metric, "value": value}
        for metric, value in [
            ("operating_income_total", 100), ("basic_eps", 1.5),
            ("operating_income_total", 200), ("basic_eps", "1.5"),
        ]
    ]
    for supplied in (rows, rows[::-1]):
        snapshot = build_financial_snapshot_from_abstract("000001.SZ", supplied)
        history = build_financial_history_from_abstract(supplied)
        for point in (snapshot, history[0]):
            assert point.operating_revenue is None
            assert point.basic_eps == 1.5
            assert point.conflicting_fields == ["operating_revenue"]
        summary = build_financial_summary_text(snapshot, "000001.SZ")
        assert "存在冲突" in summary and "营收" not in summary


@pytest.mark.parametrize("missing_label", [None, "", " \t ", float("nan")])
def test_financial_abstract_missing_label_keeps_report_date_and_values(missing_label):
    rows = [
        {"report_date": "2025-12-31", "report_name": "2025年报", "quarter_name": missing_label,
         "metric_name": "parent_holder_net_profit", "value": 0},
        {"report_date": "2025-09-30", "quarter_name": "2025三季度",
         "metric_name": "operating_income_total", "value": 630e6},
    ]
    snapshot = build_financial_snapshot_from_abstract("600001.SH", rows, report_date="2025-12-31")
    history = build_financial_history_from_abstract(rows)
    assert [point.report_date for point in history] == ["2025-12-31", "2025-09-30"]
    assert snapshot.report_date == history[0].report_date == "2025-12-31"
    assert snapshot.quarter_name is history[0].quarter_name is None
    assert snapshot.net_profit == history[0].net_profit == 0
    assert history[1].quarter_name == "2025三季度"
    assert history[1].operating_revenue == 630e6
    summary = build_financial_summary_text(snapshot, "600001.SH")
    assert summary == "600001.SH 2025-12-31，净利0.00"


def test_financial_abstract_retains_observed_period_label_without_reformatting():
    rows = [
        {"report_date": "2025-12-31", "quarter_name": float("nan"),
         "metric_name": "operating_income_total", "value": 960e6},
        {"report_date": "2025-12-31", "quarter_name": " 2025年报 ",
         "metric_name": "parent_holder_net_profit", "value": 0},
    ]
    snapshot = build_financial_snapshot_from_abstract("600001.SH", rows)
    history = build_financial_history_from_abstract(rows)
    assert snapshot.quarter_name == history[0].quarter_name == " 2025年报 "
    assert snapshot.operating_revenue == history[0].operating_revenue == 960e6
    assert snapshot.net_profit == history[0].net_profit == 0
