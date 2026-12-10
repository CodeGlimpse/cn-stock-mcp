import pytest

from cn_stock_mcp.providers.errors import ProviderError
from cn_stock_mcp.providers.zhitu_provider import ZhituProvider


class _Zhitu(ZhituProvider):
    def __init__(self):
        self._instrument_name_cache = {}
        self.paths = []

    def _get_json(self, path: str, params=None):
        self.paths.append(path)
        if path == "/hs/real/ssjy/600519":
            return {
                "t": "2026-04-30 15:05:05",
                "p": 1384.79,
                "pc": -1.17,
                "ud": -16.38,
                "v": 5.28,
                "cje": 7316111748.0,
                "zf": 1.51,
                "hs": 0.42,
                "pe": 15.91,
                "h": 1401.17,
                "l": 1380.0,
                "o": 1400.0,
                "yc": 1401.17,
                "sz": 1734131271030.0,
                "lt": 1734131271030.0,
                "sjl": 6.4,
            }
        if path == "/hs/list/all":
            return [
                {"dm": "600519", "mc": "贵州茅台", "jys": "sh"},
            ]
        raise AssertionError(f"unexpected path: {path}")


def test_zhitu_stock_main_quote_route_uses_hs_real_ssjy():
    provider = _Zhitu()

    quote = provider.get_quote("600519.SH", "stock")

    assert "/hs/real/ssjy/600519" in provider.paths
    assert quote.symbol == "600519.SH"
    assert quote.name == "贵州茅台"
    assert quote.sec_type == "stock"
    assert quote.exchange == "SH"
    assert quote.board == "main"
    assert quote.price == 1384.79
    assert quote.source == "zhitu"


def test_zhitu_rejects_metadata_only_single_quote_instead_of_reporting_success(monkeypatch):
    provider = _Zhitu()
    monkeypatch.setattr(provider, "_get_json", lambda *a, **kw: {"data": {"t": "2026-04-30 15:05:05", "p": "nan"}})
    with pytest.raises(ProviderError) as exc:
        provider.get_quote("600519.SH", "stock")
    assert exc.value.code == "PROVIDER_EMPTY" and exc.value.retryable


def test_metadata_only_batch_row_uses_single_quote_and_preserves_zero(monkeypatch):
    provider = _Zhitu()
    paths = []

    def response(path, **kwargs):
        paths.append(path)
        if path == "/hs/public/ssjymore":
            return [{"dm": "sh600519", "mc": "A"}, {"dm": "sz000001", "mc": "B", "pc": 0}]
        if path == "/hs/real/ssjy/600519":
            return {"p": 10}
        if path == "/hs/list/all":
            return [{"dm": "600519", "mc": "A", "jys": "sh"}]
        raise AssertionError(path)

    monkeypatch.setattr(provider, "_get_json", response)
    quotes, meta = provider.get_quotes_with_meta(["600519.SH", "000001.SZ"], "stock")
    assert [quote.price for quote in quotes] == [10, None]
    assert quotes[1].change_percent == 0
    assert "/hs/real/ssjy/600519" in paths and "/hs/real/ssjy/000001" not in paths
    assert meta["per_symbol"]["600519.SH"]["batch_fallback_used"] is True


def test_star_single_quote_rejects_incompatible_exchange_without_request():
    provider = _Zhitu()
    for alias in ("688001.SZ", "688001.BJ", "bj688001"):
        with pytest.raises(ProviderError) as exc:
            provider.get_quote(alias, "stock")
        assert exc.value.code == "INVALID_ARGUMENT"
    assert provider.paths == []



@pytest.mark.parametrize(
    "identity",
    [
        {"dm": "sz000001"}, {"dm": "000001"}, {"dm": "600519.SZ"},
        {"dm": "600519", "jys": "SZ"}, {"dm": "SH600519", "jys": "SZ"}, {"jys": " bJ "},
    ],
)
def test_single_quote_rejects_explicit_different_instrument_before_name_lookup(monkeypatch, identity):
    provider = _Zhitu()
    paths = []

    def response(path):
        paths.append(path)
        assert path == "/hs/real/ssjy/600519"
        return {"data": {**identity, "p": 93.25}}

    monkeypatch.setattr(provider, "_get_json", response)
    with pytest.raises(ProviderError) as exc:
        provider.get_quote("600519.SH", "stock")
    assert exc.value.code == "PROVIDER_BAD_RESPONSE" and exc.value.retryable
    assert paths == ["/hs/real/ssjy/600519"]


@pytest.mark.parametrize(
    "identity",
    [
        {}, {"dm": "--", "jys": "unidentified"}, {"dm": "600519"},
        {"dm": "Sh600519", "jys": " sh "}, {"dm": "600519.SH", "jys": "SH"},
    ],
)
def test_single_quote_keeps_matching_or_omitted_identity_and_real_zero(monkeypatch, identity):
    provider = _Zhitu()

    def response(path):
        if path == "/hs/real/ssjy/600519":
            return {"data": [{**identity, "p": 0}]}
        assert path == "/hs/list/all"
        return [{"dm": "600519", "mc": "示例", "jys": "sh"}]

    monkeypatch.setattr(provider, "_get_json", response)
    result = provider.get_quote("600519.SH", "stock")
    assert (result.symbol, result.name, result.price, result.source) == ("600519.SH", "示例", 0, "zhitu")
