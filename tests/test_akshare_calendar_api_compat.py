from types import SimpleNamespace

import pytest
from pandas import DataFrame

from cn_stock_mcp.providers.akshare_provider import AKShareProvider


@pytest.mark.parametrize("endpoint", ["calendar_trade_date_hist_sina", "tool_trade_date_hist_sina"])
def test_akshare_calendar_accepts_current_and_legacy_endpoint(monkeypatch, endpoint):
    calls = []

    def fetch():
        calls.append(True)
        return DataFrame({"trade_date": ["2026-05-06", "2026-05-07", "2026-05-08"]})

    p = AKShareProvider()
    monkeypatch.setattr(p, "_require_ak", lambda: SimpleNamespace(**{endpoint: fetch}))
    for _ in range(2):
        result = p.get_trading_calendar(date="2026-05-07")
        assert result["is_trading_day"] is True
        assert result["previous_trading_day"] == "2026-05-06"
        assert result["next_trading_day"] == "2026-05-08"
    assert calls == [True]
