"""Synthetic search catalog availability, through the use case and MCP registry."""
import asyncio
import json

import pytest
from mcp import types

from cn_stock_mcp.app.services.provider_types import ProviderSelection
from cn_stock_mcp.app.usecases.stock_search import StockSearchUseCase
from cn_stock_mcp.providers.akshare_provider import AKShareProvider
from cn_stock_mcp.providers.errors import ProviderError
from cn_stock_mcp.server.mcp_server import MCPServerStub, MCPTool
from cn_stock_mcp.server.schemas import StockSearchRequest
from cn_stock_mcp.server.stdio_server import _build_mcp_handlers
from scripts.verify_retail_acceptance import assess


class Frame:
    def __init__(self, rows):
        self.rows = rows

    def to_dict(self, orient="records"):
        assert orient == "records"
        return list(self.rows)


class Catalogs:
    def __init__(self, index="healthy"):
        self.index = index

    def stock_info_a_code_name(self):
        return Frame([{"code": "300750", "name": "合成公司"}])

    def index_stock_info(self):
        if self.index == "failed":
            raise RuntimeError("SECRET_DIAGNOSTIC")
        return Frame([{"index_code": "399006", "display_name": "合成指数"}])


class AkShare(AKShareProvider):
    def __init__(self, catalogs):
        super().__init__()
        self.catalogs = catalogs

    def _require_ak(self):
        return self.catalogs


class Alternate:
    def __init__(self, result=None, error=None):
        self.result = [] if result is None else result
        self.error = error
        self.calls = 0

    def search_instruments(self, **kwargs):
        self.calls += 1
        if self.error:
            raise self.error
        return self.result


class Router:
    def __init__(self, primary, fallback=None):
        self.primary = primary
        self.fallback = fallback

    def choose_provider(self, **kwargs):
        return ProviderSelection(primary="akshare", fallback=["zhitu"] if self.fallback is not None else [])

    def get_provider(self, name):
        return self.primary if name == "akshare" else self.fallback


def search(primary, fallback, query):
    use_case = StockSearchUseCase()
    use_case.router = Router(primary, fallback)
    registry = MCPServerStub(name="fixture", version="1")
    registry.register_tool(MCPTool(name="stock_search", description="Offline fixture", input_model=StockSearchRequest, handler=use_case.execute))
    _, call = _build_mcp_handlers(registry)
    response = asyncio.run(call(None, types.CallToolRequestParams(
        name="stock_search", arguments={"query": query, "sec_types": ["stock", "index"]},
    )))
    payload = json.loads(response.content[0].text)
    assert response.structured_content == payload
    assert response.is_error is (not payload["success"])
    return payload


@pytest.mark.parametrize("fallback_mode", ["disabled", "empty", "timeout"])
def test_catalog_failure_is_not_confirmed_no_match(fallback_mode):
    fallback = {
        "disabled": None,
        "empty": Alternate(),
        "timeout": Alternate(error=ProviderError("PROVIDER_TIMEOUT", "Provider timed out", retryable=True)),
    }[fallback_mode]
    result = search(AkShare(Catalogs("failed")), fallback, "不存在")
    assert result["success"] is False
    assert result["error"]["error_code"] in {"PROVIDER_UNAVAILABLE", "PROVIDER_TIMEOUT"}
    assert result["error"]["retryable"] is True
    assert "SECRET_DIAGNOSTIC" not in str(result)


def test_partial_catalog_returns_existing_matches_and_explicit_evidence():
    backup = Alternate()
    result = search(AkShare(Catalogs("failed")), backup, "合成")
    assert result["success"] is True
    data = result["data"]
    assert data["total"] == 1 and data["items"][0]["symbol"] == "300750.SZ"
    assert data["partial_failure"] is True
    assert data["errors"] == [{
        "scope": "search_catalog", "sec_type": "index", "provider": "akshare",
        "error_code": "PROVIDER_UNAVAILABLE", "message": "A requested search catalog could not be read",
        "retryable": True,
    }]
    assert "partial_failure" in result["meta"]["data_quality"]["flags"]
    assert assess("stock_search", result, elapsed_ms=1)["status"] == "PARTIAL"
    assert backup.calls == 0
    assert "SECRET_DIAGNOSTIC" not in str(result)


def test_missing_index_endpoint_is_unavailable_not_empty():
    catalogs = type("MissingIndex", (), {"stock_info_a_code_name": Catalogs().stock_info_a_code_name})()
    result = search(AkShare(catalogs), None, "不存在")
    assert result["success"] is False
    assert result["error"]["error_code"] == "PROVIDER_UNAVAILABLE"


def test_healthy_primary_empty_and_failed_alternate_is_not_confirmed_no_match():
    fallback = Alternate(error=ProviderError("PROVIDER_TIMEOUT", "SECRET_DIAGNOSTIC", retryable=True))
    result = search(AkShare(Catalogs()), fallback, "不存在")
    assert result["success"] is False
    assert result["error"]["error_code"] == "PROVIDER_TIMEOUT"
    assert "SECRET_DIAGNOSTIC" not in str(result)


def test_two_healthy_empty_catalogs_are_valid_no_match():
    result = search(AkShare(Catalogs()), Alternate(), "不存在")
    assert result["success"] is True
    assert result["data"]["total"] == 0 and result["data"]["items"] == []
    assert "errors" not in result["data"]


def test_successful_alternate_uses_its_own_data_not_primary_catalog_failure():
    result = search(AkShare(Catalogs("failed")), Alternate([{"symbol": "399006.SZ"}]), "合成指数")
    assert result["success"] is True
    assert result["data"]["source"] == "zhitu"
    assert result["data"]["items"] == [{"symbol": "399006.SZ"}]
    assert "partial_failure" not in result["data"]
