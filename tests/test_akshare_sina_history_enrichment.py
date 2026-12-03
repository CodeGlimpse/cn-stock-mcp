from types import SimpleNamespace

import pytest
from pandas import DataFrame

from cn_stock_mcp.providers.akshare_provider import AKShareProvider


@pytest.mark.parametrize("endpoint", ["stock_zh_a_hist_sina", "stock_zh_a_daily"])
def test_stock_history_keeps_sina_turnover_for_both_api_versions(monkeypatch, endpoint):
    calls = []

    def tx(**kwargs):
        return DataFrame([{"date": "2026-05-06", "close": 12, "amount": 7}])

    def sina(**kwargs):
        calls.append(kwargs)
        return DataFrame([{"date": "2026-05-06", "close": 99, "volume": 123, "amount": 456}])

    p = AKShareProvider()
    monkeypatch.setattr(p, "_require_ak", lambda: SimpleNamespace(stock_zh_a_hist_tx=tx, **{endpoint: sina}))
    bars = p.get_history("600000.SH", "stock", "1d", "2026-05-06", "2026-05-06")
    assert len(bars) == 1
    assert bars[0].close == 12
    assert bars[0].turnover == 456
    assert bars[0].volume == 123
    expected = dict(symbol="sh600000", start_date="20260426", end_date="20260506", adjust="")
    if endpoint == "stock_zh_a_hist_sina":
        expected["period"] = "daily"
    assert calls == [expected]
