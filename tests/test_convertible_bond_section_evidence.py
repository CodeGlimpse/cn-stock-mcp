import pytest

from cn_stock_mcp.app.usecases.convertible_bond import ConvertibleBondUseCase
from cn_stock_mcp.providers.errors import ProviderError
from cn_stock_mcp.server.schemas import ConvertibleBondRequest


@pytest.mark.parametrize("index_rows,expected_status", [
    ([{"price_dt": "2025-11-24", "price": 1250, "volume": 0}], "ok"),
    ([], "empty"),
])
def test_bond_returns_index_despite_failed_redemption(monkeypatch, index_rows, expected_status):
    class Provider:
        def get_cb_redeem(self):
            raise ProviderError("PROVIDER_TIMEOUT", "raw synthetic provider details", retryable=True)

        def get_cb_index(self):
            return index_rows

    tool = ConvertibleBondUseCase()
    monkeypatch.setattr(tool.router, "get_provider", lambda _: Provider())
    result = tool.execute(ConvertibleBondRequest(include=["redeem", "index"]))
    assert result["section_status"] == {"redeem": "error", "index": expected_status}
    assert result["partial_failure"] and result["redeem_count"] == 0
    assert result["index_count"] == len(index_rows)
    assert result["errors"][0]["error_code"] == "PROVIDER_TIMEOUT"
    assert result["errors"][0]["retryable"] is True
    assert "raw synthetic provider details" not in str(result)
    if index_rows:
        assert result["index"][0]["volume"] == 0
    else:
        assert result["index_evidence"]["latest_returned_date"] is None


def test_bond_unexpected_failure_is_not_healthy_empty(monkeypatch):
    class Provider:
        def get_cb_redeem(self):
            raise RuntimeError("raw synthetic traceback details")

    tool = ConvertibleBondUseCase()
    monkeypatch.setattr(tool.router, "get_provider", lambda _: Provider())
    with pytest.raises(ProviderError) as caught:
        tool.execute(ConvertibleBondRequest(include=["redeem"]))
    assert caught.value.code == "INTERNAL_ERROR" and not caught.value.retryable
    assert "raw synthetic traceback details" not in str(caught.value)
