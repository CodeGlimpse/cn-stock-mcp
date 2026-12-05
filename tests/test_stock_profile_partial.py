from unittest.mock import MagicMock

import pytest

from cn_stock_mcp.app.models.profile import DividendRecord, StockProfile, StockProfileDetail
from cn_stock_mcp.app.services.provider_types import ProviderSelection
from cn_stock_mcp.app.usecases.stock_profile import StockProfileUseCase
from cn_stock_mcp.providers.errors import ProviderError
from cn_stock_mcp.server.schemas import StockProfileRequest


def test_stock_profile_retains_completed_and_later_sections_on_partial_failure():
    use_case = StockProfileUseCase()
    selection = ProviderSelection(primary="zhitu", fallback=[])
    router = MagicMock()
    router.choose_provider.return_value = selection

    def source(symbol, include):
        if "unlocks" in include:
            raise ProviderError("PROVIDER_UNAVAILABLE", "fixture unlock outage", retryable=True)
        return StockProfileDetail(
            profile=StockProfile(symbol=symbol, name="Fixture" if "profile" in include else None, source="zhitu"),
            dividends=[DividendRecord(dividend_per_10=0)] if "dividends" in include else [],
            source="zhitu",
        )

    router.get_provider.return_value.get_profile.side_effect = source
    use_case.router = router
    result = use_case.execute(StockProfileRequest(
        symbol="000001.SZ", include=["profile", "unlocks", "dividends", "profits"],
    ))
    assert result["profile"]["name"] == "Fixture"
    assert result["dividends"][0]["dividend_per_10"] == 0
    assert result["unlocks"] == [] and result["quarter_profits"] == []
    assert result["partial_failure"]
    assert result["meta"]["sections"] == {"profile": "ok", "unlocks": "error", "dividends": "ok", "profits": "ok"}
    assert result["errors"][0]["section"] == "unlocks"
    assert result["errors"][0]["retryable"]

    with pytest.raises(ProviderError, match="fixture unlock outage"):
        use_case.execute(StockProfileRequest(symbol="000001.SZ", include=["unlocks"]))
