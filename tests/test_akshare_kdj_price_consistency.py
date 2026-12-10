"""Exercise KDJ through actual EastMoney ETF kline parsing in both SDKs."""
from importlib import import_module
from types import SimpleNamespace

import pytest

from cn_stock_mcp.app.usecases.technical_indicator import TechnicalIndicatorUseCase
from cn_stock_mcp.server.mcp_server import create_server


def _row(day, high, low, close):
    return f"2026-12-{day:02d},10,{close},{high},{low},100,1000,1,0,0,1"


@pytest.fixture
def from_wire(monkeypatch, akshare_fixture_http):
    import akshare

    module = import_module(akshare.fund_etf_hist_em.__module__)
    monkeypatch.setattr(TechnicalIndicatorUseCase, "_shared_indicator_cache", None)

    def call(rows, *, indicator="kdj"):
        def get(url, *, params, **kwargs):
            assert url == "https://push2his.eastmoney.com/api/qt/stock/kline/get"
            assert (params["secid"], params["fqt"], params["klt"], params["end"]) == (
                "1.510050", "0", "101", "20261231",
            )
            return SimpleNamespace(json=lambda: {"data": {"klines": rows}})

        akshare_fixture_http(module, get=get)
        result = create_server(profile_override="full").call_tool("technical_indicator", {
            "symbol": "510050.SH", "sec_type": "fund", "provider": "akshare", "indicator": indicator,
            "interval": "1d", "end_date": "2026-12-31", "limit": 10,
        })
        assert result["success"], result["error"]
        assert result["data"]["source"] == "akshare_derived"
        return {item["time"]: item["values"] for item in result["data"]["items"]}

    return call


@pytest.mark.parametrize(("high", "low", "close"), [
    (8, 15, 11), (13, 8, 18), ("-", 8, 7),
])
def test_contradiction_neither_advances_kdj_nor_contaminates_next_range(from_wire, monkeypatch, high, low, close):
    first, last = _row(1, 11, 9, 10), _row(3, 11, 9, 9)
    clean = from_wire([first, _row(2, "-", "-", "-"), last])
    monkeypatch.setattr(TechnicalIndicatorUseCase, "_shared_indicator_cache", None)
    actual = from_wire([first, _row(2, high, low, close), last])
    assert list(actual) == ["2026-12-01", "2026-12-02", "2026-12-03"]
    assert actual["2026-12-02"] == {"k": None, "d": None, "j": None, "rsv": None}
    assert actual["2026-12-01"] == clean["2026-12-01"]
    assert actual["2026-12-03"] == clean["2026-12-03"]
    assert actual["2026-12-03"]["rsv"] == 0


def test_invalid_day_still_counts_as_elapsed_lookback_slot(from_wire):
    actual = from_wire([
        _row(1, 20, 5, 10), _row(2, 8, 15, 11), *(_row(day, 11, 9, 10) for day in range(3, 11)),
    ])
    assert actual["2026-12-02"]["rsv"] is None
    assert actual["2026-12-09"]["rsv"] == pytest.approx(100 / 3)
    assert actual["2026-12-10"]["rsv"] == 50


def test_a_missing_high_does_not_discard_the_independent_low(from_wire):
    actual = from_wire([_row(1, 11, 9, 10), _row(2, "-", 8, 9), _row(3, 11, 9, 9)])
    assert actual["2026-12-02"] == {"k": None, "d": None, "j": None, "rsv": None}
    assert actual["2026-12-03"]["rsv"] == pytest.approx(100 / 3)


def test_identical_source_path_still_uses_existing_close_only_ma(from_wire):
    actual = from_wire([
        _row(1, 11, 9, 10), _row(2, 13, 8, 18), _row(3, 11, 9, 9), _row(4, 11, 9, 10), _row(5, 11, 9, 10),
    ], indicator="ma")
    assert actual["2026-12-05"]["ma5"] == pytest.approx(57 / 5)



def test_identical_source_path_still_computes_close_only_macd_and_boll(from_wire):
    rows = [_row(day, 11, 9, 10) for day in range(1, 21)]
    rows[1] = _row(2, 13, 8, 18)
    # Use the same end and shape; the standard close-only BOLL still sees the close.
    boll = from_wire(rows, indicator="boll")
    assert boll["2026-12-20"]["mid"] == pytest.approx(10.4)
    macd = from_wire(rows[:2], indicator="macd")
    assert macd["2026-12-02"]["ema12"] == pytest.approx(10 + 8 * 2 / 13)


def test_valid_kdj_j_can_naturally_exceed_100(from_wire):
    actual = from_wire([_row(1, 11, 9, 11), _row(2, 11, 9, 11)])
    assert actual["2026-12-02"]["rsv"] == 100
    assert actual["2026-12-02"]["j"] > 100
