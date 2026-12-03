from cn_stock_mcp.providers.akshare_provider import AKShareProvider


class _DF:
    def __init__(self, rows):
        self._rows = rows

    def to_dict(self, orient="records"):
        assert orient == "records"
        return list(self._rows)


class _Lib:
    def stock_info_a_code_name(self):
        return _DF(
            [
                {"code": "000001", "name": "平安银行"},
                {"code": "300750", "name": "宁德时代"},
            ]
        )

    def index_stock_info(self):
        return _DF(
            [
                {"index_code": "399006", "display_name": "创业板指"},
                {"index_code": "000001", "display_name": "上证指数"},
            ]
        )

    def fund_name_em(self):
        return _DF(
            [
                {"基金代码": "000001", "基金简称": "华夏成长混合"},
                {"基金代码": "159001", "基金简称": "货币ETF易方达"},
                {"基金代码": "001879", "基金简称": "长城创业板指数增强A"},
            ]
        )


class _Provider(AKShareProvider):
    def _require_ak(self):
        return _Lib()


def test_search_instruments_can_match_index_display_name():
    p = _Provider()

    items = p.search_instruments("创业板指", sec_types=["index", "fund"], limit=5)

    assert items[0].sec_type == "index"
    assert items[0].name == "创业板指"
    assert items[0].symbol == "399006.SZ"


def test_search_instruments_prefers_exact_symbol_match_and_keeps_related_results():
    p = _Provider()

    items = p.search_instruments("000001", sec_types=["stock", "index", "fund"], limit=5)

    assert items[0].sec_type == "stock"
    assert items[0].raw_symbol == "000001"
    assert items[0].name == "平安银行"
    assert any(item.sec_type == "index" and item.raw_symbol == "000001" for item in items)
    assert any(item.sec_type == "fund" and item.raw_symbol == "000001" for item in items)


def test_search_instruments_normalizes_fund_symbol_exchange():
    p = _Provider()

    items = p.search_instruments("159001", sec_types=["fund"], limit=5)

    assert items[0].symbol == "159001.SZ"


def test_search_by_exchange_prefix_with_overlapping_plain_codes():
    from cn_stock_mcp.providers.zhitu_provider import ZhituProvider

    class ZhituFixture(ZhituProvider):
        def _get_json(self, path, *args, **kwargs):
            return [{"dm": "000001", "jys": "SZ", "mc": "深圳标的"}] if path == "/hs/list/all" else [
                {"dm": "000001", "jys": "SH", "mc": "上海标的"},
            ]

    for provider in (_Provider(), ZhituFixture()):
        results = provider.search_instruments(" sz000001 ", sec_types=["stock", "index"])
        assert [(item.symbol, item.sec_type) for item in results] == [("000001.SZ", "stock")]
        results = provider.search_instruments("000001.sh", sec_types=["stock", "index"])
        assert [(item.symbol, item.sec_type) for item in results] == [("000001.SH", "index")]


def test_stock_search_does_not_report_a_catalog_outage_as_no_match(monkeypatch):
    import pytest

    from cn_stock_mcp.providers.errors import ProviderError

    class PartialCatalog(_Lib):
        def index_stock_info(self):
            raise RuntimeError("offline fixture")

    p = _Provider()
    monkeypatch.setattr(p, "_require_ak", lambda: PartialCatalog())

    with pytest.raises(ProviderError, match="index") as err:
        p.search_instruments("创业板指", sec_types=["stock", "index"])
    assert err.value.code == "PROVIDER_UNAVAILABLE" and err.value.retryable

    found = p.search_instruments("宁德时代", sec_types=["stock", "index"])
    assert [item.symbol for item in found] == ["300750.SZ"]
    assert p.search_instruments("没有这个名称", sec_types=["stock"]) == []
