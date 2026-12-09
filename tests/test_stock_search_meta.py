import pytest

from cn_stock_mcp.app.usecases.stock_search import StockSearchUseCase


class _Provider:
    def __init__(self, should_fail: bool, result=None):
        self.should_fail = should_fail
        self.result = result if result is not None else [{"symbol": "000001.SZ"}]

    def search_instruments(self, **kwargs):
        if self.should_fail:
            from cn_stock_mcp.providers.errors import ProviderError

            raise ProviderError("PROVIDER_UNAVAILABLE", "search failed", retryable=True)
        return self.result


class _Router:
    def __init__(self):
        self.providers = {
            "akshare": _Provider(should_fail=True),
            "zhitu": _Provider(should_fail=False),
        }

    def choose_provider(self, **kwargs):
        from cn_stock_mcp.app.services.provider_types import ProviderSelection

        return ProviderSelection(primary="akshare", fallback=["zhitu"])

    def get_provider(self, name: str):
        return self.providers[name]


def test_search_request_strips_edge_whitespace_without_altering_name_tokens():
    from cn_stock_mcp.server.mcp_server import create_server
    from cn_stock_mcp.server.schemas import StockSearchRequest

    assert StockSearchRequest(query=" \t合成  ETF\u3000\n").query == "合成  ETF"
    assert StockSearchRequest(query=" 合成ETF ").query == "合成ETF"
    assert StockSearchRequest(query=" \t000001.SH ").query == "000001.SH"

    server = create_server(profile_override="retail_v1_preview")
    server.tools["stock_search"].handler = lambda _request: pytest.fail("blank should not reach the provider")
    for query in ("", " \t\u3000\n"):
        error = server.call_tool("stock_search", {"query": query})["error"]
        assert error["error_code"] == "INVALID_ARGUMENT"
        assert error["details"][0]["loc"] == ["query"]


def test_stock_search_response_contains_meta_and_fallback_source():
    uc = StockSearchUseCase()
    uc.router = _Router()

    req = type("Req", (), {"query": "平安", "sec_types": ["stock"], "market": "CN", "limit": 10, "provider": None})()
    result = uc.execute(req)

    assert result["total"] == 1
    assert result["source"] == "zhitu"
    assert result["meta"]["used_fallback"] is True


@pytest.mark.parametrize("partial_success", [True, False])
def test_search_catalog_failures_only_describe_the_provider_results_returned(partial_success):
    from cn_stock_mcp.server.schemas import StockSearchRequest

    class AkShare(_Provider):
        def search_instruments_with_catalog_status(self, **kwargs):
            return self.search_instruments(**kwargs), ["index"]

    akshare = AkShare(should_fail=not partial_success, result=[{"symbol": "510300.SH"}])
    zhitu = _Provider(should_fail=False, result=[{"symbol": "000003.SH"}, {"symbol": "510300.SH"}])
    uc = StockSearchUseCase()
    uc.router = _Router()
    uc.router.providers = {"akshare": akshare, "zhitu": zhitu}
    args = StockSearchRequest(query="合成", sec_types=["index", "fund"])
    result = uc.execute(args)
    assert result["items"] == (akshare.result if partial_success else zhitu.result)
    if partial_success:
        assert result["source"] == "akshare" and result["meta"]["attempted"] == ["akshare"]
        assert result["partial_failure"] is True
        assert result["errors"] == [{
            "scope": "search_catalog", "sec_type": "index", "provider": "akshare",
            "error_code": "PROVIDER_UNAVAILABLE", "message": "A requested search catalog could not be read",
            "retryable": True,
        }]
    else:
        assert result["source"] == "zhitu" and result["meta"]["attempted"] == ["akshare", "zhitu"]
        assert "partial_failure" not in result and "errors" not in result


def test_stock_search_empty_primary_result_falls_back_to_secondary():
    uc = StockSearchUseCase()
    router = _Router()
    router.providers = {
        "akshare": _Provider(should_fail=False, result=[]),
        "zhitu": _Provider(should_fail=False, result=[{"symbol": "000001.SZ"}]),
    }
    uc.router = router

    req = type("Req", (), {"query": "平安", "sec_types": ["stock"], "market": "CN", "limit": 10, "provider": None})()
    result = uc.execute(req)

    assert result["total"] == 1
    assert result["source"] == "zhitu"
    assert result["meta"]["used_fallback"] is True
    assert result["meta"]["attempted"] == ["akshare", "zhitu"]


@pytest.mark.parametrize("failed_provider", ["akshare", "zhitu", None])
def test_stock_search_distinguishes_route_failure_from_confirmed_no_matches(failed_provider):
    from cn_stock_mcp.providers.errors import ProviderError

    uc = StockSearchUseCase()
    router = _Router()
    router.providers = {
        name: _Provider(should_fail=name == failed_provider, result=[])
        for name in ("akshare", "zhitu")
    }
    uc.router = router
    req = type("Req", (), {"query": "no-match", "sec_types": ["stock"], "market": "CN", "limit": 10})()
    if failed_provider:
        with pytest.raises(ProviderError) as caught:
            uc.execute(req)
        assert caught.value.code == "PROVIDER_UNAVAILABLE" and caught.value.retryable
        assert "search failed" not in caught.value.message
    else:
        result = uc.execute(req)
        assert result["total"] == 0 and result["items"] == []
        assert result["meta"]["attempted"] == ["akshare", "zhitu"]


def test_zhitu_search_keeps_distinct_instruments_under_catalog_limit(monkeypatch):
    from cn_stock_mcp.providers.zhitu_provider import ZhituProvider

    provider = object.__new__(ZhituProvider)
    provider._instrument_name_cache = {}
    payloads = {
        "/hs/list/all": {"data": [
            {"dm": "000001", "jys": "sz", "mc": "Stock fixture"},
            {"dm": "sz000001", "jys": "sz", "mc": "Duplicate stock alias"},
        ]},
        "/hz/list/hszs": [{"dm": "000001.SH", "jys": "sh", "mc": "Index fixture"}],
    }
    monkeypatch.setattr(provider, "_get_json", lambda path: payloads[path])
    results = provider.search_instruments("000001", ["stock", "index"], limit=2)
    assert [(item.sec_type, item.symbol, item.name) for item in results] == [
        ("stock", "000001.SZ", "Stock fixture"), ("index", "000001.SH", "Index fixture")
    ]
    assert provider.search_instruments("SZ000001", ["stock", "index"])[0].symbol == "000001.SZ"
    assert provider.search_instruments("absent", ["stock", "index"]) == []


@pytest.mark.parametrize("malformed", [
    {"error": "raw fixture message"},
    {"data": None},
    {"unexpected": []},
    [{}],
])
def test_zhitu_search_unusable_catalog_invokes_stock_search_fallback(monkeypatch, malformed):
    from cn_stock_mcp.providers.zhitu_provider import ZhituProvider
    from cn_stock_mcp.app.services.provider_types import ProviderSelection

    provider = object.__new__(ZhituProvider)
    provider._instrument_name_cache = {}
    monkeypatch.setattr(provider, "_get_json", lambda path: malformed)
    usecase = StockSearchUseCase()
    usecase.router = _Router()
    usecase.router.providers = {"zhitu": provider, "akshare": _Provider(should_fail=False)}
    monkeypatch.setattr(usecase.router, "choose_provider", lambda **_: ProviderSelection(primary="zhitu", fallback=["akshare"]))
    request = type("Req", (), {"query": "000001", "sec_types": ["stock"], "market": "CN", "limit": 10})()
    result = usecase.execute(request)
    assert result["source"] == "akshare" and result["meta"]["used_fallback"]
    assert result["total"] == 1


def test_zhitu_catalog_error_is_not_empty_when_fallback_is_disabled(monkeypatch):
    from cn_stock_mcp.app.services.provider_types import ProviderSelection
    from cn_stock_mcp.providers.errors import ProviderError
    from cn_stock_mcp.providers.zhitu_provider import ZhituProvider

    provider = object.__new__(ZhituProvider)
    provider._instrument_name_cache = {}
    usecase = StockSearchUseCase()
    usecase.router = _Router()
    usecase.router.providers = {"zhitu": provider}
    monkeypatch.setattr(usecase.router, "choose_provider", lambda **_: ProviderSelection(primary="zhitu", fallback=[]))
    request = type("Req", (), {"query": "absent", "sec_types": ["stock"], "market": "CN", "limit": 10})()
    for raw in ({"error": "private fixture"}, [{"dm": None}], {"data": None},
                [{"dm": "000001", "jys": ["sz"]}], [{"dm": "000001", "jys": "unknown"}]):
        monkeypatch.setattr(provider, "_get_json", lambda path: raw)
        with pytest.raises(ProviderError) as error:
            usecase.execute(request)
        assert error.value.code == "PROVIDER_UNAVAILABLE" and error.value.retryable
        assert "private fixture" not in str(error.value)

    monkeypatch.setattr(provider, "_get_json", lambda path: {"items": []})
    assert usecase.execute(request)["total"] == 0


def test_zhitu_search_prefers_exact_normalized_name_before_limit_without_reordering_substrings(monkeypatch):
    from cn_stock_mcp.providers.zhitu_provider import ZhituProvider

    provider = object.__new__(ZhituProvider)
    provider._instrument_name_cache = {}
    rows = [
        {"dm": "159919.SZ", "jys": "sz", "mc": "沪深300ETF甲基金"},
        {"dm": "510300.SH", "jys": "sh", "mc": "  沪深300ETF  "},
        {"dm": "sh510300", "jys": "sh", "mc": "沪深300ETF重复别名"},
        {"dm": "510330.SH", "jys": "sh", "mc": "沪深300ETF乙基金"},
    ]
    monkeypatch.setattr(provider, "_get_json", lambda path: {"data": rows})

    assert [item.symbol for item in provider.search_instruments("沪深300ETF", ["fund"], limit=1)] == ["510300.SH"]
    assert [item.symbol for item in provider.search_instruments("沪深300ETF", ["fund"], limit=3)] == [
        "510300.SH", "159919.SZ", "510330.SH",
    ]
    assert [item.symbol for item in provider.search_instruments("沪深300", ["fund"], limit=3)] == [
        "159919.SZ", "510300.SH", "510330.SH",
    ]


@pytest.mark.parametrize(("catalog", "path", "code", "wrong", "right", "symbol"), [
    ("stock", "/hs/list/all", "600001.SH", "sz", "SH", "600001.SH"),
    ("index", "/hz/list/hszs", "sz399001", "sh", "SZ", "399001.SZ"),
    ("fund", "/fund/list/all", "SH510300", "sz", "sh", "510300.SH"),
    ("stock", "/hs/list/all", "920001.BJ", "sz", "bj", "920001.BJ"),
])
def test_zhitu_search_discards_conflicting_identity_before_names_and_dedup(
    monkeypatch, catalog, path, code, wrong, right, symbol,
):
    from cn_stock_mcp.providers.zhitu_provider import ZhituProvider

    provider = object.__new__(ZhituProvider)
    provider._instrument_name_cache = {}
    payloads = {path: [
        {"dm": code, "jys": wrong, "mc": "Fixture conflict"},
        {"dm": symbol[:6], "jys": right, "mc": "Fixture coherent"},
        {"dm": symbol, "jys": right, "mc": "Fixture verified alias duplicate"},
    ]}
    monkeypatch.setattr(provider, "_get_json", lambda requested: payloads[requested])
    found = provider.search_instruments(symbol, [catalog], limit=1)
    assert [(r.symbol, r.exchange, r.name) for r in found] == [(symbol, right.upper(), "Fixture coherent")]
    assert provider._instrument_name_cache == {(catalog, symbol): "Fixture coherent"}
    assert provider.search_instruments("Fixture conflict", [catalog]) == []


def test_zhitu_search_all_conflicting_identities_are_unavailable_not_empty(monkeypatch):
    from cn_stock_mcp.providers.errors import ProviderError
    from cn_stock_mcp.providers.zhitu_provider import ZhituProvider

    provider = object.__new__(ZhituProvider)
    provider._instrument_name_cache = {}
    monkeypatch.setattr(provider, "_get_json", lambda _: [
        {"dm": "510300.SH", "jys": "sz", "mc": "Fixture not a verified venue"}
    ])
    with pytest.raises(ProviderError) as failure:
        provider.search_instruments("510300.SH", ["fund"])
    assert failure.value.code == "PROVIDER_UNAVAILABLE" and failure.value.retryable
    assert "Fixture" not in failure.value.message and provider._instrument_name_cache == {}

    monkeypatch.setattr(provider, "_get_json", lambda _: {"data": []})
    assert provider.search_instruments("510300.SH", ["fund"]) == []
