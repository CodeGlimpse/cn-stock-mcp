from datetime import date, datetime, timezone

import pytest

from cn_stock_mcp.app.services.market_session import as_shanghai_time
from cn_stock_mcp.server.schemas import InsiderTradeRequest, ShareholderChangeRequest


@pytest.mark.parametrize("model", [ShareholderChangeRequest, InsiderTradeRequest])
@pytest.mark.parametrize("quarter", ["20241", "20261", "20262", "20263"])
def test_holding_report_windows_admit_supported_completed_quarters(monkeypatch, model, quarter):
    # Sep 30 16:01 UTC is Oct 1 in the reporting market.
    now = as_shanghai_time(datetime(2026, 9, 30, 16, 1, tzinfo=timezone.utc))
    monkeypatch.setattr("cn_stock_mcp.server.schema_defs._stock.as_shanghai_time", lambda: now, raising=False)
    assert model(symbol="600519.SH", quarter=quarter).quarter == quarter


@pytest.mark.parametrize("model", [ShareholderChangeRequest, InsiderTradeRequest])
@pytest.mark.parametrize("quarter", ["20234", "20264", "20271", "20265", "20260930", "2026Q3"])
def test_holding_report_windows_reject_unsupported_or_unfinished_quarters(monkeypatch, model, quarter):
    now = as_shanghai_time(datetime(2026, 9, 30, 16, 1, tzinfo=timezone.utc))
    monkeypatch.setattr("cn_stock_mcp.server.schema_defs._stock.as_shanghai_time", lambda: now, raising=False)
    with pytest.raises(ValueError):
        model(symbol="600519.SH", quarter=quarter)


def test_holder_auto_flips_only_at_shanghai_quarter_boundary(monkeypatch):
    from cn_stock_mcp.app.usecases.insider_trade import InsiderTradeUseCase
    from cn_stock_mcp.app.usecases.shareholder_change import ShareholderChangeUseCase

    for minute, expected in [(59, "20260630"), (60, "20260930")]:
        utc = datetime(2026, 9, 30, 15 + minute // 60, minute % 60, tzinfo=timezone.utc)
        monkeypatch.setattr("cn_stock_mcp.app.services.market_session.as_shanghai_time",
                            lambda: as_shanghai_time(utc))
        assert InsiderTradeUseCase._latest_quarter() == ShareholderChangeUseCase._latest_quarter() == expected
        market_time = as_shanghai_time(utc)
        monkeypatch.setattr("cn_stock_mcp.server.schema_defs._stock.as_shanghai_time",
                            lambda: market_time, raising=False)
        if market_time.date() == date(2026, 9, 30):
            with pytest.raises(ValueError):
                ShareholderChangeRequest(symbol="600519.SH", quarter="20263")
        else:
            assert ShareholderChangeRequest(symbol="600519.SH", quarter="20263").quarter == "20263"
