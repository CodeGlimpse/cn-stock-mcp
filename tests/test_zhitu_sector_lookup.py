from cn_stock_mcp.providers.zhitu_provider import ZhituProvider


class _Zhitu(ZhituProvider):
    def __init__(self):
        self._instrument_name_cache = {}
        self._concept_name_map = None

    def _get_json(self, path: str, params=None):
        self.last_path = path
        if path == "/hs/list/primary":
            return [
                {"dm": "1000医药", "mc": "1000医药"},
                {"dm": "1000信息", "mc": "1000信息"},
            ]
        if path == "/hs/list/sectors":
            return [
                {"dm": "101798.BKZS", "mc": "GN人工智能"},
                {"dm": "101999.BKZS", "mc": "概念指数"},
            ]
        if path == "/hs/sectors/1000医药":
            return {
                "sector_name": "1000医药",
                "count": 2,
                "stocks": [
                    {"dm": "300122.SZ", "mc": "智飞生物", "jys": "SZ"},
                    {"dm": "600276.SH", "mc": "恒瑞医药", "jys": "SH"},
                ],
            }
        if path == "/hs/sectors/概念指数":
            return {"sector_name": "概念指数", "count": 0, "stocks": []}
        if path == "/hs/sectors/GN人工智能":
            return {
                "sector_name": "GN人工智能",
                "count": 1,
                "stocks": [
                    {"dm": "300024.SZ", "mc": "机器人", "jys": "SZ"},
                ],
            }
        raise AssertionError(f"unexpected path: {path}")


def test_zhitu_sector_children_requires_sector_type():
    provider = _Zhitu()

    try:
        provider.get_sector_lookup(mode="children", sector_name="1000医药", limit=10)
        assert False, "expected ProviderError"
    except Exception as exc:
        assert "sector_type is required when mode=children" in str(exc)
        assert not hasattr(provider, "last_path")


def test_zhitu_sector_children_requires_sector_type_for_concept_name():
    provider = _Zhitu()

    try:
        provider.get_sector_lookup(mode="children", sector_name="概念指数", limit=10)
        assert False, "expected ProviderError"
    except Exception as exc:
        assert "sector_type is required when mode=children" in str(exc)
        assert not hasattr(provider, "last_path")


def test_zhitu_sector_children_primary_resolution_when_sector_type_explicit():
    provider = _Zhitu()

    items = provider.get_sector_lookup(mode="children", sector_type="primary", sector_name="医药", limit=10)

    assert provider.last_path == "/hs/sectors/1000医药"
    assert len(items) == 2
    assert items[0].symbol == "300122.SZ"


def test_zhitu_sector_children_concept_resolution_when_sector_type_explicit():
    provider = _Zhitu()

    items = provider.get_sector_lookup(mode="children", sector_type="concept", sector_name="人工智能", limit=10)

    assert provider.last_path == "/hs/sectors/GN人工智能"
    assert len(items) == 1
    assert items[0].symbol == "300024.SZ"


def test_sector_members_explicit_empty_is_not_an_upstream_payload_error(monkeypatch):
    import pytest
    from cn_stock_mcp.providers.errors import ProviderError

    provider = _Zhitu()
    original = provider._get_json
    for sector_type, name, suffix in [
        ("primary", "医药", "1000医药"), ("concept", "人工智能", "GN人工智能"),
    ]:
        for raw in ({"error": "temporary upstream 404"}, {}, {"stocks": None}, "invalid"):
            monkeypatch.setattr(provider, "_get_json",
                                lambda path, fallback=original: raw if path == f"/hs/sectors/{suffix}" else fallback(path))
            with pytest.raises(ProviderError) as exc:
                provider.get_sector_lookup(mode="children", sector_type=sector_type, sector_name=name)
            assert exc.value.code == "PROVIDER_UNAVAILABLE" and exc.value.retryable
        for payload in ([], {"stocks": [], "count": 0}):
            monkeypatch.setattr(provider, "_get_json",
                                lambda path, fallback=original: payload if path == f"/hs/sectors/{suffix}" else fallback(path))
            assert provider.get_sector_lookup(mode="children", sector_type=sector_type, sector_name=name) == []


def test_sector_members_skip_rows_without_real_member_identity(monkeypatch):
    import pytest
    from cn_stock_mcp.providers.errors import ProviderError

    provider = _Zhitu()
    original = provider._get_json
    bad = [{}, {"dm": None, "jys": "SZ"}, {"dm": " "}, {"dm": "--"}, {"dm": "错误"}]
    good = [
        {"dm": "300122.SZ", "mc": "有后缀", "jys": "SZ"},
        {"dm": "600276", "mc": "纯代码", "jys": "SH"},
        {"dm": "bj920001", "mc": "有前缀", "jys": "BJ"},
    ]

    def lookup(rows):
        monkeypatch.setattr(provider, "_get_json",
                            lambda path: {"stocks": rows} if path == "/hs/sectors/1000医药" else original(path))
        return provider.get_sector_lookup(mode="children", sector_type="primary", sector_name="医药")

    with pytest.raises(ProviderError) as exc:
        lookup(bad)
    assert exc.value.code == "PROVIDER_UNAVAILABLE" and exc.value.retryable
    assert [item.symbol for item in lookup([*bad, *good])] == ["300122.SZ", "600276.SH", "920001.BJ"]


def test_zhitu_sector_member_limit_counts_unique_security_identities(monkeypatch):
    provider = _Zhitu()
    original = provider._get_json
    rows = {"stocks": [
        {"dm": "300122.SZ", "mc": "第一条", "jys": "SZ"},
        {"dm": "sz300122", "mc": "同一证券的前缀别名", "jys": "SZ"},
        {"dm": "300122", "mc": "同一证券的纯代码别名", "jys": "SZ"},
        {"dm": "600276", "mc": "另一证券", "jys": "SH"},
    ]}

    def payload(path):
        if path in {"/hs/sectors/1000医药", "/hs/sectors/GN人工智能"}:
            return rows
        return original(path)

    monkeypatch.setattr(provider, "_get_json", payload)
    for sector_type, name in (("primary", "医药"), ("concept", "人工智能")):
        actual = provider.get_sector_lookup(mode="children", sector_type=sector_type, sector_name=name, limit=2)
        assert [item.symbol for item in actual] == ["300122.SZ", "600276.SH"]
        assert [item.name for item in actual] == ["第一条", "另一证券"]

    # A repeated row must not replace the first canonical member's cached name.
    assert provider._instrument_name_cache[("stock", "300122.SZ")] == "第一条"


def test_sector_member_exchange_conflicts_do_not_consume_limit_or_enter_cache(monkeypatch):
    import pytest
    from cn_stock_mcp.providers.errors import ProviderError

    provider = _Zhitu()
    original = provider._get_json
    conflicted = [
        {"dm": "300122.SZ", "mc": "Conflicting suffix", "jys": "sh"},
        {"dm": "SH600276", "mc": "Conflicting prefix", "jys": "SZ"},
        {"dm": "bj920001", "mc": "Conflicting third exchange", "jys": "SZ"},
    ]
    valid = [
        {"dm": "600001.SH", "mc": "First verified member", "jys": "sH"},
        {"dm": "SH600001", "mc": "Repeated alias", "jys": "SH"},
        {"dm": "600003", "mc": "Bare with exchange", "jys": "SH"},
        {"dm": "sh600004", "mc": "Only qualified identifier"},
        {"dm": "123456", "mc": "Bare with no exchange claim"},
    ]
    for sector_type, name, endpoint in (
        ("primary", "医药", "/hs/sectors/1000医药"),
        ("concept", "人工智能", "/hs/sectors/GN人工智能"),
    ):
        def lookup(rows, limit=10):
            monkeypatch.setattr(provider, "_get_json",
                                lambda path: {"stocks": rows} if path == endpoint else original(path))
            return provider.get_sector_lookup(mode="children", sector_type=sector_type, sector_name=name, limit=limit)

        assert [item.symbol for item in lookup([*conflicted, *valid], limit=1)] == ["600001.SH"]
        assert [(item.symbol, item.exchange) for item in lookup([*conflicted, *valid])] == [
            ("600001.SH", "SH"), ("600003.SH", "SH"), ("600004.SH", None), ("123456", None),
        ]
        assert provider._instrument_name_cache.get(("stock", "600001.SH")) == "First verified member"
        assert all(("stock", symbol) not in provider._instrument_name_cache for symbol in (
            "300122.SZ", "600276.SH", "920001.BJ",
        ))

        with pytest.raises(ProviderError, match="no usable rows") as exc:
            lookup(conflicted)
        assert exc.value.code == "PROVIDER_UNAVAILABLE" and exc.value.retryable
        assert lookup([]) == []
