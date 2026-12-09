"""Exercise ratio scoring with actual AKShare THS parsing and MCP."""
from importlib import import_module
from types import SimpleNamespace

import pytest

from cn_stock_mcp.server.mcp_server import create_server


_FIELDS = {
    "net_profit": "parent_holder_net_profit",
    "deduct_net_profit": "index_deduct_holder_net_profit",
    "basic_eps": "basic_eps",
    "per_operating_cash_flow": "index_per_operating_cash_flow_net",
    "roe_weighted": "index_weighted_avg_roe",
}


@pytest.mark.parametrize(
    ("values", "ratios", "score", "label", "tags"),
    [
        ((-100, -100, -1, -1.5, None), (None, None), None, "unknown", ["missing_score_inputs"]),
        ((0, -100, 0, -1.5, None), (None, None), None, "unknown", ["missing_score_inputs"]),
        ((100, -100, 1, -1.5, None), (-1, -1.5), 18, "poor", ["low_deduct_ratio", "weak_cash_conversion"]),
        ((100, 0, 1, 0, None), (0, 0), 18, "poor", ["low_deduct_ratio", "weak_cash_conversion"]),
        ((100, 100, 1, 1.5, None), (1, 1.5), 90, "excellent", ["high_deduct_ratio", "strong_cash_conversion"]),
        ((-100, -100, 1, 1.5, None), (None, 1.5), 70, "good", ["strong_cash_conversion"]),
        ((100, 100, -1, -1.5, None), (1, None), 70, "good", ["high_deduct_ratio"]),
        ((-100, -100, -1, -1.5, 0.12), (None, None), 58, "fair", ["good_roe"]),
    ],
)
def test_only_positive_reported_ratio_bases_are_scored(monkeypatch, values, ratios, score, label, tags):
    akshare = pytest.importorskip("akshare")
    if not callable(getattr(akshare, "stock_financial_key_indicator_ths", None)):
        pytest.skip("installed AKShare predates the modern THS SDK parser")
    ths = import_module(akshare.stock_financial_key_indicator_ths.__module__)
    monkeypatch.delattr(akshare, "stock_financial_abstract_new_ths", raising=False)
    payload = {
        "date": "2026-06-30",
        "report_name": "2026-06-30",
        "report": "2026-06-30",
        "quarter_name": "2026半年报",
        "index_list": {_FIELDS[key]: {"value": value} for key, value in zip(_FIELDS, values)},
    }
    reads = []

    def fixture_get(url, *, headers, params):
        assert url.endswith("/basicapi/finance/index/v1/app_data/")
        assert params["code"] == "600519" and params["period"] == "0"
        assert params["id"] == "client_stock_importance"
        reads.append(params["id"])
        return SimpleNamespace(json=lambda: {"data": {"data": [payload]}})

    monkeypatch.setattr(ths.http, "get", fixture_get)
    response = create_server(profile_override="full").call_tool("earnings_quality", {"symbol": "600519.SH"})
    assert response["success"], response
    result = response["data"]
    assert result["report_date"] == "2026-06-30"
    assert tuple(result["metrics"][key] for key in _FIELDS) == values
    names = ("deduct_profit_ratio", "cash_eps_ratio")
    assert tuple(result["metrics"][name] for name in names) == ratios
    for name, ratio in zip(names, ratios):
        if ratio is None:
            assert name not in result["diagnostics"]
        else:
            assert result["diagnostics"][name] == ratio
    assert (result["score"], result["label"], result["reason_tags"]) == (score, label, tags)
    if values[-1] is not None:
        assert result["diagnostics"]["roe_weighted"] == values[-1]
    if score is None:
        assert "盈利质量数据不足" in result["summary"]
    assert len(reads) == 1
