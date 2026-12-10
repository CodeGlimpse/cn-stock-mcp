"""Minute-history verification also honors documented Zhitu timestamp bounds."""
import pytest

from cn_stock_mcp.app.services.provider_types import ProviderSelection
from cn_stock_mcp.app.usecases.stock_history import StockHistoryUseCase
from cn_stock_mcp.providers.errors import ProviderError
from cn_stock_mcp.providers.zhitu_provider import ZhituProvider
from cn_stock_mcp.server.schemas import StockHistoryRequest


@pytest.mark.parametrize(("symbol", "path"), [
    ("600000.SH", "/hs/history/600000.SH/5/n"), ("000001.SH", "/hz/history/fsjy/000001.SH/5"),
])
def test_minute_history_accepts_inclusive_clock_bounds_before_local_limit(monkeypatch, symbol, path):
    source = ZhituProvider()
    usecase = StockHistoryUseCase()
    monkeypatch.setattr(usecase.router, "choose_provider",
                        lambda **_kwargs: ProviderSelection(primary="zhitu", fallback=[]))
    monkeypatch.setattr(usecase.router, "get_provider", lambda _name: source)
    rows = [
        {"t": "2026-12-09 14:55:00", "c": 5},
        {"t": "2026-12-10 09:30:00", "c": 10},
        {"t": "2026-12-10 09:35:00", "c": 11, "v": 0, "a": 0},
        {"t": "2026-12-10T01:40:00Z", "c": 12},
        {"t": "2026-12-10 09:45:00", "c": 13},
        {"t": "2026-12-10", "c": 19},
        {"t": "2026-12-11 09:35:00", "c": 90},
    ]
    calls = []

    def fetch(url, *, params):
        calls.append((url, params))
        return {"data": rows}

    monkeypatch.setattr(source, "_get_json", fetch)

    def query(start, end, limit=99):
        return usecase.execute(StockHistoryRequest(
            symbol=symbol, interval="5m", start_date=start, end_date=end, limit=limit,
        ))

    exact = query("20261210093500", "20261210094000")
    assert [item.close for item in exact["items"]] == [11, 12]
    assert exact["items"][0].volume == exact["items"][0].turnover == 0
    assert exact["meta"]["date_scope"] == {
        "basis": "observed_intraday_bar_timestamp", "timezone": "Asia/Shanghai",
        "start_date": None, "end_date": None, "excluded_rows_across_attempts": 5,
        "start_timestamp": "2026-12-10T09:35:00+08:00", "end_timestamp": "2026-12-10T09:40:00+08:00",
    }
    assert calls[0] == (path, {"st": "20261210093500", "et": "20261210094000", "lt": 99})

    assert [item.close for item in query("20261210093500", "20261210094000", 1)["items"]] == [12]
    assert [item.close for item in query("2026-12-10", "20261210093500")["items"]] == [10, 11]
    assert [item.close for item in query("20261210093500", "2026-12-10")["items"]] == [11, 12, 13]
    assert [item.close for item in query(None, "20261210093000")["items"]] == [5, 10]
    assert [item.close for item in query("20261210", "2026-12-10")["items"]] == [10, 11, 12, 13]
    assert "date_scope" not in query("legacy-input", None, 1)["meta"]

    rows[:] = [{"t": "2026-12-10", "c": 19}, {"t": "2026-12-11 09:35:00", "c": 90}]
    with pytest.raises(ProviderError) as error:
        query("20261210093500", "20261210094000")
    assert error.value.code == "PROVIDER_BAD_RESPONSE" and error.value.retryable


@pytest.mark.parametrize(("start", "end"), [
    ("20261210", "2026-12-10"),
    ("20261210093000", "20261210094500"),
])
def test_bounded_stock_minute_placeholders_do_not_count_as_observations(monkeypatch, start, end):
    source = ZhituProvider()
    usecase = StockHistoryUseCase()
    monkeypatch.setattr(usecase.router, "choose_provider",
                        lambda **_kwargs: ProviderSelection(primary="zhitu", fallback=[]))
    monkeypatch.setattr(usecase.router, "get_provider", lambda _name: source)
    rows = [
        {"t": "2026-12-10 09:30:00", "c": 10.0, "v": 3, "a": 30, "pc": 10.0, "sf": 0},
        {"t": "2026-12-10 09:35:00", "c": None, "v": 0, "a": 0, "pc": 10.0, "sf": 1},
        {"t": "2026-12-10 09:40:00", "c": None, "v": None, "a": None, "pc": 10.0, "sf": 1},
        {"t": "2026-12-10 09:45:00", "c": None, "v": None, "a": None, "pc": 10.0, "sf": 1},
    ]

    def fetch(path, *, params):
        assert path == "/hs/history/600000.SH/5/n"
        assert params == {"st": start.replace("-", ""), "et": end.replace("-", ""), "lt": params["lt"]}
        return {"data": rows}

    monkeypatch.setattr(source, "_get_json", fetch)

    def query(limit):
        return usecase.execute(StockHistoryRequest(
            symbol="600000.SH", interval="5m", start_date=start, end_date=end, limit=limit,
        ))

    result = query(1)
    minute, = result["items"]
    assert minute.time == "2026-12-10T09:35:00+08:00"
    assert (minute.volume, minute.turnover, minute.close) == (0, 0, None)
    assert result["meta"]["unobserved_intraday_rows_across_attempts"] == 2
    assert result["meta"]["date_scope"]["excluded_rows_across_attempts"] == 0
    assert [item.close for item in query(99)["items"]] == [10, None]

    rows[:] = rows[-2:]
    with pytest.raises(ProviderError) as error:
        query(1)
    assert error.value.code == "PROVIDER_BAD_RESPONSE" and error.value.retryable
    assert "usable market observations" in error.value.message
