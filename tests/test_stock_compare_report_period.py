"""Period evidence belongs to each financial observation, not outer freshness."""
from unittest.mock import patch

import pytest

from cn_stock_mcp.app.models.financial import FinancialSnapshot
from cn_stock_mcp.app.usecases.stock_compare import StockCompareUseCase
from cn_stock_mcp.server.schemas import StockCompareRequest


LEFT, RIGHT = "600001.SH", "000001.SZ"
NOTE = "财务指标来自不同报告期结束日"
UNKNOWN = {"financial_report_date": None, "financial_quarter_name": None}


def typed(symbol, date, label, revenue):
    return FinancialSnapshot(
        symbol=symbol, report_date=date, quarter_name=label, operating_revenue=revenue,
    )


def run_compare(raw, symbols, include=None):
    use_case = StockCompareUseCase()
    request = StockCompareRequest(symbols=symbols, include=include or ["financial"])
    with patch.object(use_case.router, "get_provider") as get:
        abstract = get.return_value.get_financial_abstract
        abstract.side_effect = lambda *, symbol: raw[symbol]
        result = use_case.execute(request)
    assert [call.kwargs["symbol"] for call in abstract.call_args_list] == [s.split(".")[0] for s in symbols]
    return result


@pytest.mark.parametrize("symbols", ([LEFT, RIGHT], [RIGHT, LEFT]))
def test_different_periods_keep_exact_symbol_links_and_values(symbols):
    raw = {
        "600001": ([], typed(LEFT, "2026-03-31", "2026一季报", 0.0), []),
        "000001": {"snapshot": typed(RIGHT, "2025-12-31", "2025年报", 500.0)},
    }
    result = run_compare(raw, symbols)

    assert NOTE in result["summary"]
    assert result["partial_failure"] is False
    assert [row["symbol"] for row in result["items"]] == symbols
    assert {item["symbol"]: item["revenue"] for item in result["items"]} == {LEFT: 0.0, RIGHT: 500.0}
    assert result["meta"]["layers"]["financial"] == {
        "provider": "akshare",
        "report_periods_by_symbol": {
            LEFT: {"financial_report_date": "2026-03-31", "financial_quarter_name": "2026一季报"},
            RIGHT: {"financial_report_date": "2025-12-31", "financial_quarter_name": "2025年报"},
        },
    }


def test_same_period_with_missing_label_does_not_infer_one():
    result = run_compare({
        "600001": typed(LEFT, "2026-03-31", "2026一季报", 0.0),
        "000001": ([], typed(RIGHT, "2026-03-31", " \t", 15.0), []),
    }, [LEFT, RIGHT])
    assert NOTE not in result["summary"]
    assert not result["partial_failure"]
    assert result["meta"]["layers"]["financial"]["report_periods_by_symbol"][RIGHT] == {
        "financial_report_date": "2026-03-31", "financial_quarter_name": None,
    }


@pytest.mark.parametrize("raw, partial, expected_revenue", [
    ([], True, None),
    (([], typed(RIGHT, "invalid", None, 7.0), []), False, 7.0),
    ([{"指标": "营业总收入", "20251231": 11.0}], False, 11.0),
    (([], typed(RIGHT, "2025-12-31", "2025年报", None), []), True, None),
])
def test_unverified_period_stays_unknown_without_touching_values(raw, partial, expected_revenue):
    result = run_compare({
        "600001": ([], typed(LEFT, "2026-03-31", "2026一季报", 0.0), []),
        "000001": raw,
    }, [LEFT, RIGHT])
    assert NOTE not in result["summary"]
    assert result["partial_failure"] is partial
    assert result["items"][0]["revenue"] == 0.0
    assert result["items"][1]["revenue"] == expected_revenue
    assert result["meta"]["layers"]["financial"]["report_periods_by_symbol"][RIGHT] == UNKNOWN
