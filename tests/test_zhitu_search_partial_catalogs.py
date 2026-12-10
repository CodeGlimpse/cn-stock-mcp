from types import SimpleNamespace

import pytest

from cn_stock_mcp.app.models.instrument import Instrument
from cn_stock_mcp.app.services.provider_types import ProviderSelection
from cn_stock_mcp.app.usecases.stock_search import StockSearchUseCase
from cn_stock_mcp.providers.errors import ProviderAuthError, ProviderError, ProviderRateLimitError, ProviderTimeoutError
from cn_stock_mcp.providers.zhitu_provider import ZhituProvider
from cn_stock_mcp.server.schemas import StockSearchRequest


STOCK_PATH = "/hs/list/all"
INDEX_PATH = "/hz/list/hszs"
FUND_PATH = "/fund/list/all"
STOCK = {"data": [{"dm": "600001.SH", "mc": "合成匹配股票", "jys": "sh"}]}
INDEX = {"items": [{"dm": "000001.SH", "mc": "合成匹配指数", "jys": "sh"}]}


def _setup(monkeypatch, payloads, alternate=None):
    provider = object.__new__(ZhituProvider)
    provider._instrument_name_cache = {}
    visited = []

    def fetch(path):
        visited.append(path)
        response = payloads[path]
        if isinstance(response, Exception):
            raise response
        return response

    monkeypatch.setattr(provider, "_get_json", fetch)
    search = StockSearchUseCase()
    search.router = SimpleNamespace(
        choose_provider=lambda **kwargs: ProviderSelection(primary="zhitu", fallback=["akshare"] if alternate else []),
        get_provider={"zhitu": provider, "akshare": alternate}.__getitem__,
    )
    return search, provider, visited


def _request(query="合成匹配", types=("stock", "index"), **kwargs):
    return StockSearchRequest(query=query, sec_types=list(types), provider="zhitu", **kwargs)


@pytest.mark.parametrize(("payloads", "missing", "available"), [
    ({STOCK_PATH: STOCK, INDEX_PATH: {"error": "private fixture body"}}, "index", "600001.SH"),
    ({STOCK_PATH: {"data": None}, INDEX_PATH: INDEX}, "stock", "000001.SH"),
])
def test_retail_uses_verified_sibling_matches_and_discloses_failed_catalog(monkeypatch, payloads, missing, available):
    def forbidden_backup(**kwargs):
        pytest.fail("A validated primary match should not cause a backup search")

    backup = SimpleNamespace(search_instruments=forbidden_backup)
    search, _, visited = _setup(monkeypatch, payloads, backup)
    output = search.execute(_request(limit=1))
    assert visited == [STOCK_PATH, INDEX_PATH]
    assert [item.symbol for item in output["items"]] == [available] and output["total"] == 1
    assert output["source"] == "zhitu" and output["meta"]["attempted"] == ["zhitu"]
    assert output["partial_failure"] and output["errors"] == [{
        "scope": "search_catalog", "sec_type": missing, "provider": "zhitu",
        "error_code": "PROVIDER_UNAVAILABLE", "message": "A requested search catalog could not be read",
        "retryable": True,
    }]


def test_strict_direct_search_still_fails_at_the_first_invalid_catalog(monkeypatch):
    _, provider, visited = _setup(monkeypatch, {STOCK_PATH: {"error": "private fixture body"}, INDEX_PATH: INDEX})
    with pytest.raises(ProviderError, match="no usable stock catalog"):
        provider.search_instruments("合成匹配", ["stock", "index"])
    assert visited == [STOCK_PATH]


def test_no_verified_match_with_failed_catalog_uses_existing_normal_backup(monkeypatch):
    backup_hit = Instrument(symbol="601100.SH", name="仅备用命中", sec_type="stock", source="akshare")
    backup = SimpleNamespace(search_instruments=lambda **kwargs: [backup_hit])
    search, _, visited = _setup(monkeypatch, {STOCK_PATH: STOCK, INDEX_PATH: {"data": None}}, backup)
    output = search.execute(_request(query="仅备用命中"))
    assert visited == [STOCK_PATH, INDEX_PATH]
    assert output["items"] == [backup_hit] and output["source"] == "akshare"
    assert output["meta"]["attempted"] == ["zhitu", "akshare"] and output["meta"]["used_fallback"]
    assert "partial_failure" not in output and "errors" not in output


@pytest.mark.parametrize("first_payload", [STOCK, {"data": None}])
def test_no_verified_match_with_failed_catalog_is_not_confirmed_empty(monkeypatch, first_payload):
    search, _, _ = _setup(monkeypatch, {STOCK_PATH: first_payload, INDEX_PATH: {"error": "private fixture body"}})
    with pytest.raises(ProviderError) as failure:
        search.execute(_request(query="无此匹配"))
    assert failure.value.retryable and failure.value.code == "PROVIDER_UNAVAILABLE"
    assert "private fixture body" not in str(failure.value)
    if first_payload != STOCK:
        assert "stock catalog" in str(failure.value)


@pytest.mark.parametrize("terminal", [
    ProviderAuthError("PROVIDER_AUTH_FAILED", "synthetic auth", retryable=False),
    ProviderRateLimitError("PROVIDER_RATE_LIMIT", "synthetic quota", retryable=True),
    ProviderTimeoutError("PROVIDER_TIMEOUT", "synthetic transport", retryable=True),
    ProviderError("PROVIDER_UNAVAILABLE", "synthetic upstream transport", retryable=True),
    ProviderError("INVALID_ARGUMENT", "synthetic terminal provider error", retryable=False),
])
def test_raised_provider_failure_does_not_read_later_catalogs_even_after_a_match(monkeypatch, terminal):
    search, _, visited = _setup(monkeypatch, {STOCK_PATH: STOCK, INDEX_PATH: terminal, FUND_PATH: []})
    with pytest.raises(ProviderError) as failure:
        search.execute(_request(types=("stock", "index", "fund")))
    assert failure.value is terminal
    assert visited == [STOCK_PATH, INDEX_PATH]


def test_healthy_catalogs_preserve_exact_name_priority_and_confirm_no_match(monkeypatch):
    search, _, _ = _setup(monkeypatch, {
        STOCK_PATH: STOCK, INDEX_PATH: {"items": [{"dm": "000001.SH", "mc": "合成匹配", "jys": "sh"}]},
    })
    ranked = search.execute(_request(limit=1))
    assert [item.symbol for item in ranked["items"]] == ["000001.SH"]
    assert "partial_failure" not in ranked
    empty = search.execute(_request(query="无此匹配"))
    assert empty["items"] == [] and empty["total"] == 0 and "partial_failure" not in empty
