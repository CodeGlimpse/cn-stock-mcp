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


@pytest.mark.parametrize(
    ("raw", "error_code"),
    [
        pytest.param({}, "PROVIDER_EMPTY", id="empty-record"),
        pytest.param([], "PROVIDER_EMPTY", id="empty-list"),
        pytest.param({"unrecognized": "fixture"}, "PROVIDER_EMPTY", id="unrecognized-fields"),
        pytest.param({"instype": "  ", "rprice": "--", "idea": "--"}, "PROVIDER_EMPTY", id="only-placeholders"),
        pytest.param({"success": False, "error": "inert body marker"}, "PROVIDER_UNAVAILABLE", id="application-error"),
        pytest.param(None, "PROVIDER_BAD_RESPONSE", id="non-record"),
        pytest.param({"instype": ["inert body marker"]}, "PROVIDER_BAD_RESPONSE", id="malformed-supported-fields"),
    ],
)
def test_basic_profile_requires_source_evidence(raw, error_code):
    from cn_stock_mcp.providers.zhitu_provider import ZhituProvider

    provider = ZhituProvider.__new__(ZhituProvider)
    provider._get_json = MagicMock(return_value=raw)
    with pytest.raises(ProviderError) as captured:
        provider.get_profile("600001.SH", include=["profile"])
    assert captured.value.code == error_code
    assert captured.value.retryable is True
    assert "inert body marker" not in str(captured.value)
    provider._get_json.assert_called_once_with("/hs/gs/gsjj/600001")


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ({"instype": "Fixture classification"}, {"industry": "Fixture classification"}),
        ([{"name": "Fixture issuer"}], {"name": "Fixture issuer"}),
        ({"rprice": "0"}, {"registered_capital": "0"}),
        ({"ldate": "2025-03-31"}, {"list_date": "2025-03-31"}),
        ({"idea": "fixture-one, fixture-two"}, {"concepts": ["fixture-one", "fixture-two"]}),
    ],
)
def test_basic_profile_retains_sparse_observations(raw, expected):
    from cn_stock_mcp.providers.zhitu_provider import ZhituProvider

    provider = ZhituProvider.__new__(ZhituProvider)
    provider._get_json = MagicMock(return_value=raw)
    detail = provider.get_profile("600001.SH", include=["profile"])
    observed = detail.profile.model_dump(exclude={"source", "symbol"}, exclude_none=True)
    if not observed["concepts"]:
        observed.pop("concepts")
    assert observed == expected
    assert detail.profile.source == "zhitu"


@pytest.mark.parametrize("symbol", ["000001.SH", "sh000001", "510300.SH", "SH510300"])
def test_stock_profile_rejects_known_qualified_non_stock_before_provider_selection(symbol):
    use_case = StockProfileUseCase()
    router = use_case.router = MagicMock()
    router.choose_provider.return_value = ProviderSelection(primary="zhitu", fallback=[])
    # A source that only uses the bare code can still return valid-looking
    # company records; the guard must not depend on the provider's payload.
    router.get_provider.return_value.get_profile.return_value = StockProfileDetail(
        profile=StockProfile(symbol=symbol, name="Fixture issuer", source="zhitu"), source="zhitu",
    )
    with pytest.raises(ProviderError, match="stock_profile requires a stock symbol") as captured:
        use_case.execute(StockProfileRequest(symbol=symbol, include=["profile", "dividends"]))
    assert captured.value.code == "INVALID_ARGUMENT"
    assert captured.value.retryable is False
    assert router.mock_calls == []


@pytest.mark.parametrize(
    ("symbol", "resolved"),
    [
        ("000001.SZ", "000001.SZ"),
        ("sz000001", "000001.SZ"),
        ("000001", "000001.SZ"),
        ("600001.SH", "600001.SH"),
        ("510300", "510300"),
        ("123456.SH", "123456.SH"),
    ],
)
def test_stock_profile_preserves_qualified_stocks_and_legacy_symbol_routing(symbol, resolved):
    use_case = StockProfileUseCase()
    router = use_case.router = MagicMock()
    router.choose_provider.return_value = ProviderSelection(primary="zhitu", fallback=[])
    provider = router.get_provider.return_value
    provider.get_profile.return_value = StockProfileDetail(
        profile=StockProfile(symbol=resolved, name="Fixture issuer", source="zhitu"), source="zhitu",
    )
    result = use_case.execute(StockProfileRequest(symbol=symbol, include=["profile"]))
    assert result["resolved_symbol"] == result["profile"]["symbol"] == resolved
    assert result["profile"]["name"] == "Fixture issuer"
    router.choose_provider.assert_called_once_with(
        tool_name="stock_profile", symbol=resolved, sec_type="stock", preferred="zhitu",
    )
    provider.get_profile.assert_called_once_with(resolved, include=["profile"])
