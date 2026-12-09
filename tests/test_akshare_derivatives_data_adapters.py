"""Tests for akshare_derivatives_data_adapters: adapt, summary."""
from __future__ import annotations

import pytest

from cn_stock_mcp.app.models.derivatives_data import (
    FuturesHistItem,
    FuturesSpotItem,
    OptionContractItem,
    QVIXItem,
)
from cn_stock_mcp.providers.adapters.akshare_derivatives_data_adapters import (
    adapt_futures_hist_row,
    adapt_futures_spot_row,
    adapt_option_sse_row,
    adapt_option_szse_row,
    adapt_qvix_row,
    build_derivatives_summary_text,
)


# ── FuturesSpot ───────────────────────────────────────────────────

class TestAdaptFuturesSpotRow:
    def test_basic(self):
        row = {
            "symbol": "TA0",
            "exchange": "czce",
            "name": "PTA连续",
            "trade": 6352.0,
            "settlement": 0.0,
            "presettlement": 6386.0,
            "open": 6362.0,
            "high": 6370.0,
            "low": 6308.0,
            "close": 0.0,
            "volume": 268143,
            "position": 1060455,
            "changepercent": -0.005324,
            "tradedate": "2025-05-08",
            "ticktime": "23:00:00",
        }
        item = adapt_futures_spot_row(row)
        assert item.symbol == "TA0"
        assert item.exchange == "czce"
        assert item.name == "PTA连续"
        assert item.price == pytest.approx(6352.0)
        assert item.prev_settlement == pytest.approx(6386.0)
        assert item.volume == pytest.approx(268143)
        assert item.position == pytest.approx(1060455)
        assert item.change_percent == pytest.approx(-0.005324)


# ── FuturesHist ───────────────────────────────────────────────────

class TestAdaptFuturesHistRow:
    def test_basic(self):
        row = {
            "date": "2026-05-08",
            "open": 3272.0,
            "high": 3285.0,
            "low": 3261.0,
            "close": 3263.0,
            "volume": 824912,
            "hold": 2144541,
            "settle": 3275.0,
        }
        item = adapt_futures_hist_row(row)
        assert item.date == "2026-05-08"
        assert item.open == pytest.approx(3272.0)
        assert item.close == pytest.approx(3263.0)
        assert item.position == pytest.approx(2144541)
        assert item.settle == pytest.approx(3275.0)


# ── Option SSE ───────────────────────────────────────────────────

class TestAdaptOptionSSERow:
    def test_basic(self):
        row = {
            "合约编码": "10011381",
            "合约交易代码": "510050C2605M02700",
            "合约简称": "50ETF购5月2700",
            "标的券名称及代码": "50ETF(510050)",
            "类型": "认购",
            "行权价": 2.700,
            "合约单位": 10000,
            "到期日": "20260527",
        }
        item = adapt_option_sse_row(row)
        assert item.code == "10011381"
        assert item.name == "50ETF购5月2700"
        assert item.underlying == "50ETF(510050)"
        assert item.option_type == "认购"
        assert item.strike == pytest.approx(2.700)
        assert item.unit == 10000
        assert item.exchange == "SSE"


# ── Option SZSE ───────────────────────────────────────────────────

class TestAdaptOptionSZSERow:
    def test_basic(self):
        row = {
            "合约编码": "90006441",
            "合约代码": "159901C2606M003100A",
            "合约简称": "深证100ETF购6月3025A",
            "标的证券简称(代码)": "深证100ETF易方达(159901)",
            "合约类型": "认购",
            "行权价": 3.025,
            "合约单位": 10248,
            "到期日": "2026-06-24",
            "涨停价格": 1.2686,
            "跌停价格": 0.4900,
            "前结算价": 0.8793,
            "合约总持仓": 21.0,
        }
        item = adapt_option_szse_row(row)
        assert item.code == "90006441"
        assert item.underlying == "深证100ETF易方达(159901)"
        assert item.exchange == "SZSE"
        assert item.upper_limit == pytest.approx(1.2686)
        assert item.prev_settle == pytest.approx(0.8793)
        assert item.total_position == pytest.approx(21.0)


# ── QVIX ──────────────────────────────────────────────────────────

class TestAdaptQVIXRow:
    def test_basic(self):
        row = {
            "date": "2026-04-30",
            "open": 14.10,
            "high": 15.00,
            "low": 14.00,
            "close": 14.57,
        }
        item = adapt_qvix_row(row)
        assert item.date == "2026-04-30"
        assert item.open == pytest.approx(14.10)
        assert item.close == pytest.approx(14.57)


# ── Summary ───────────────────────────────────────────────────────

class TestBuildDerivativesSummaryText:
    def test_futures_spot_summary_counts_only_the_returned_pta_sample(self):
        items = [
            FuturesSpotItem(symbol="TA2612", change_percent=-0.5, position=20),
            FuturesSpotItem(symbol="TA2701", change_percent=1.2, position=12),
            FuturesSpotItem(symbol="TA2702", change_percent=0, volume=0, position=0),
            FuturesSpotItem(symbol="TA2703", change_percent=None),
        ]
        text = build_derivatives_summary_text(items, [], [], [])
        assert text == "PTA期货行情样本4条（上涨1条、下跌1条）"

    def test_futures_hist(self):
        hist = [
            FuturesHistItem(date="2026-05-08", close=3263.0),
        ]
        text = build_derivatives_summary_text([], hist, [], [])
        assert "最新收盘3263.0" in text

    def test_option_list(self):
        opts = [
            OptionContractItem(code="1", option_type="认购"),
            OptionContractItem(code="2", option_type="认沽"),
        ]
        text = build_derivatives_summary_text([], [], opts, [])
        assert "期权合约2只" in text
        assert "购1/沽1" in text

    def test_qvix(self):
        qvix = [
            QVIXItem(date="2026-04-30", close=14.57),
        ]
        text = build_derivatives_summary_text([], [], [], qvix)
        assert "QVIX14.57" in text

    def test_empty(self):
        text = build_derivatives_summary_text([], [], [], [])
        assert "暂无" in text


@pytest.mark.parametrize("endpoint_name", ["futures_zh_realtime_sina", "futures_zh_realtime"])
def test_derivatives_tool_supports_same_sina_pta_spot_on_both_akshare_versions(monkeypatch, endpoint_name):
    from types import SimpleNamespace
    from cn_stock_mcp.app.usecases.derivatives_data import DerivativesDataUseCase
    from cn_stock_mcp.providers.akshare_provider import AKShareProvider
    from cn_stock_mcp.server.schemas import DerivativesDataRequest

    seen = []

    def fetch(symbol="PTA"):
        seen.append(symbol)
        return SimpleNamespace(to_dict=lambda *, orient: [{"symbol": "TA0", "trade": 5000, "position": 12}])

    monkeypatch.setattr(AKShareProvider, "_require_ak", lambda self: SimpleNamespace(**{endpoint_name: fetch}))
    result = DerivativesDataUseCase().execute(DerivativesDataRequest(include=["futures_spot"]))
    assert seen == ["PTA"]
    assert result["futures_spot_count"] == 1
    row, = result["futures_spot"]
    assert (row["symbol"], row["price"], row["position"]) == ("TA0", 5000, 12)


def test_derivatives_option_side_filters_exchange_codes_and_chinese_labels(monkeypatch):
    from types import SimpleNamespace
    from cn_stock_mcp.app.usecases.derivatives_data import DerivativesDataUseCase
    from cn_stock_mcp.server.schemas import DerivativesDataRequest

    uc = DerivativesDataUseCase()
    provider = SimpleNamespace(
        get_option_list_sse=lambda: [
            {"合约编码": "SSE-C", "类型":"C"}, {"合约编码": "SSE-P", "类型":"P"},
            {"合约编码": "SSE-unknown", "类型": None},
        ],
        get_option_list_szse=lambda: [
            {"合约编码": "SZSE-C", "合约类型":"认购期权"},
            {"合约编码": "SZSE-P", "合约类型":"认沽"},
            {"合约编码": "SZSE-unknown", "合约类型":"非认购"},
        ],
    )
    monkeypatch.setattr(uc.router, "get_provider", lambda _: provider)
    for side, expected in [("call", ["SSE-C","SZSE-C"]),("put",["SSE-P","SZSE-P"])]:
        result = uc.execute(DerivativesDataRequest(include=["option_list"], option_exchange="both", option_type_filter=side))
        assert [row["code"] for row in result["option_list"]] == expected
        assert {row["side"] for row in result["option_list"]} == {side}
    all_rows = uc.execute(DerivativesDataRequest(include=["option_list"], option_exchange="both"))
    assert all_rows["option_list"][0]["option_type"] == "C"
    assert all_rows["option_list"][2]["option_type"] is None
    assert [row["side"] for row in all_rows["option_list"]] == ["call","put",None,"call","put",None]
    assert "购2/沽2/未知2" in all_rows["summary"]


def test_derivatives_preserves_completed_exchange_and_qvix_after_sse_failure(monkeypatch):
    from types import SimpleNamespace

    from cn_stock_mcp.app.usecases.derivatives_data import DerivativesDataUseCase
    from cn_stock_mcp.providers.errors import ProviderError
    from cn_stock_mcp.server.schemas import DerivativesDataRequest

    def offline():
        raise ProviderError("PROVIDER_UNAVAILABLE", "private fixture URL", retryable=True)

    use_case = DerivativesDataUseCase()
    provider = SimpleNamespace(
        get_option_list_sse=offline,
        get_option_list_szse=lambda: [{"合约编码": "90006441", "合约类型": "认沽"}],
        get_qvix=lambda underlying: [{"date": "2026-04-30", "close": 0}],
    )
    monkeypatch.setattr(use_case.router, "get_provider", lambda _: provider)
    result = use_case.execute(DerivativesDataRequest(include=["option_list", "qvix"], option_type_filter="put"))
    assert result["partial_failure"] and len(result["errors"]) == 1
    assert result["errors"][0]["section"] == "option_list.SSE"
    assert result["errors"][0]["retryable"] and "private" not in result["errors"][0]["message"]
    assert result["section_status"] == {"option_list.SSE": "error", "option_list.SZSE": "ok", "qvix": "ok"}
    assert [item["code"] for item in result["option_list"]] == ["90006441"]
    assert result["qvix"][0]["close"] == 0
    assert "部分" in result["summary"]

    result = use_case.execute(DerivativesDataRequest(include=["option_list"], option_type_filter="call"))
    assert result["option_list"] == [] and result["section_status"]["option_list.SZSE"] == "ok"

    provider.get_option_list_szse = lambda: []
    result = use_case.execute(DerivativesDataRequest(include=["option_list"]))
    assert result["option_list"] == [] and result["section_status"]["option_list.SZSE"] == "empty"

    with pytest.raises(ProviderError) as error:
        use_case.execute(DerivativesDataRequest(include=["option_list"], option_exchange="SSE"))
    assert error.value.code == "PROVIDER_UNAVAILABLE" and error.value.retryable
    assert "private" not in error.value.message
