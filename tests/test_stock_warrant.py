"""Tests for stock_warrant usecase with mocked provider."""
from unittest.mock import MagicMock, patch

from cn_stock_mcp.app.usecases.stock_warrant import StockWarrantUseCase
from cn_stock_mcp.server.schemas import StockWarrantRequest


def _make_etf_rows():
    return [
        {"合约名称": "50ETF购5月2600", "最新价": 0.0825, "涨跌幅": -12.77, "涨跌额": -0.0121, "成交量": 1205, "持仓量": 35200, "行权价": 2.60, "到期日": "2026-05-28"},
        {"合约名称": "50ETF沽5月2600", "最新价": 0.0134, "涨跌幅": 32.67, "涨跌额": 0.0033, "成交量": 890, "持仓量": 28400, "行权价": 2.60, "到期日": "2026-05-28"},
        {"合约名称": "50ETF购6月2700", "最新价": 0.0456, "涨跌幅": -8.42, "涨跌额": -0.0042, "成交量": 3200, "持仓量": 56000, "行权价": 2.70, "到期日": "2026-06-25"},
    ]


def _make_commodity_rows():
    return [
        {"合约名称": "SR607C6200", "最新价": 175, "涨跌幅": -5.41, "涨跌额": -10, "成交量": 56, "持仓量": 1250, "行权价": 6200, "到期日": "2026-07-07"},
        {"合约名称": "SR607P6200", "最新价": 35, "涨跌幅": 16.67, "涨跌额": 5, "成交量": 28, "持仓量": 890, "行权价": 6200, "到期日": "2026-07-07"},
    ]


def _make_index_rows():
    return [
        {"代码": "IO2606C3900", "名称": "沪深300购6月3900", "现价": 245.6, "涨跌": -12.8, "涨跌幅": -4.95, "总成交量": 120, "空盘量": 850, "执行价格": 3900, "最后交易日": "2026-06-19"},
        {"代码": "IO2606P3900", "名称": "沪深300沽6月3900", "现价": 46.2, "涨跌": 5.8, "涨跌幅": 14.36, "总成交量": 85, "空盘量": 620, "执行价格": 3900, "最后交易日": "2026-06-19"},
    ]


def test_stock_warrant_etf():
    uc = StockWarrantUseCase()
    mock_provider = MagicMock()
    mock_provider.get_etf_option.return_value = _make_etf_rows()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = StockWarrantRequest(include=["etf_option"])
        result = uc.execute(req)
    assert result["etf_option_count"] == 3
    item = result["etf_option"][0]
    assert "50ETF" in item["symbol"]
    assert item["latest_price"] == 0.0825
    assert item["strike"] == 2.60


def test_stock_warrant_commodity():
    uc = StockWarrantUseCase()
    mock_provider = MagicMock()
    mock_provider.get_commodity_option.return_value = _make_commodity_rows()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = StockWarrantRequest(include=["commodity_option"], commodity_exchange="大商所")
        result = uc.execute(req)
    assert result["commodity_option_count"] == 2
    item = result["commodity_option"][0]
    assert item["symbol"] == "SR607C6200"


def test_stock_warrant_index():
    uc = StockWarrantUseCase()
    mock_provider = MagicMock()
    mock_provider.get_index_option.return_value = _make_index_rows()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = StockWarrantRequest(include=["index_option"])
        result = uc.execute(req)
    assert result["index_option_count"] == 2
    item = result["index_option"][0]
    assert item["latest_price"] == 245.6


def test_stock_warrant_top_n():
    uc = StockWarrantUseCase()
    mock_provider = MagicMock()
    mock_provider.get_etf_option.return_value = _make_etf_rows()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = StockWarrantRequest(include=["etf_option"], top_n=2)
        result = uc.execute(req)
    assert result["etf_option_count"] == 2


def test_stock_warrant_uses_cache():
    uc = StockWarrantUseCase()
    raw = _make_etf_rows()
    uc.cache.set("warrant:etf:50ETF期权", raw)
    mock_provider = MagicMock()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = StockWarrantRequest(include=["etf_option"])
        result = uc.execute(req)
    mock_provider.get_etf_option.assert_not_called()
    assert result["etf_option_count"] == 3


def test_stock_warrant_summary():
    uc = StockWarrantUseCase()
    mock_provider = MagicMock()
    mock_provider.get_etf_option.return_value = _make_etf_rows()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = StockWarrantRequest(include=["etf_option"])
        result = uc.execute(req)
    assert "ETF期权" in result["summary"]


def test_etf_option_modern_sina_contract_reads_both_sides(monkeypatch):
    from types import SimpleNamespace
    import pandas as pd
    from cn_stock_mcp.providers.akshare_provider import AKShareProvider

    monkeypatch.setattr(StockWarrantUseCase, "_shared_cache", None)
    calls = []
    def codes(*, symbol, trade_date, underlying):
        calls.append((symbol, trade_date, underlying))
        return pd.DataFrame({"期权代码": [{"看涨期权": "10000001", "看跌期权": "10000002"}[symbol]]})

    def quote(*, symbol):
        return pd.DataFrame({"字段": ["期权合约简称", "最新价"], "值": [
            {"10000001": "模拟购", "10000002": "模拟沽"}[symbol], "0.125",
        ]})

    endpoints = SimpleNamespace(
        option_sse_list_sina=lambda **_: pd.DataFrame({"到期月份": ["202612"]}),
        option_sse_codes_sina=codes, option_sse_realtime_sina=quote,
    )
    monkeypatch.setattr(AKShareProvider, "_require_ak", lambda self: endpoints)
    data = StockWarrantUseCase().execute(StockWarrantRequest(include=["etf_option"], etf_type="500ETF期权"))
    assert calls == [("看涨期权", "202612", "510500"), ("看跌期权", "202612", "510500")]
    assert [(x["symbol"], x["option_type"], x["latest_price"]) for x in data["etf_option"]] == [
        ("10000001", "认购", 0.125), ("10000002", "认沽", 0.125),
    ]


def test_stock_warrant_preserves_independent_available_sections(monkeypatch):
    from types import SimpleNamespace

    from cn_stock_mcp.providers.errors import ProviderError

    monkeypatch.setattr(StockWarrantUseCase, "_shared_cache", None)
    uc = StockWarrantUseCase()
    etf = MagicMock(return_value=_make_etf_rows())
    commodity = MagicMock(side_effect=ProviderError(
        "PROVIDER_UNAVAILABLE", "raw provider diagnostic must not leak", retryable=True,
    ))
    index = MagicMock(return_value=[])
    monkeypatch.setattr(uc.router, "get_provider", lambda _: SimpleNamespace(
        get_etf_option=etf, get_commodity_option=commodity, get_index_option=index,
    ))
    request = StockWarrantRequest(include=["etf_option", "commodity_option", "index_option"], top_n=1)
    for _ in range(2):
        result = uc.execute(request)
        assert result["etf_option_count"] == 1
        assert result["etf_option"][0]["latest_price"] == 0.0825
        assert result["commodity_option_count"] == result["index_option_count"] == 0
        assert result["section_status"] == {"etf_option": "ok", "commodity_option": "error", "index_option": "empty"}
        assert result["partial_failure"] is True
        assert result["errors"][0]["section"] == "commodity_option"
        assert result["errors"][0]["retryable"] is True
        assert "raw provider diagnostic" not in str(result)
    assert etf.call_count == index.call_count == 1
    assert commodity.call_count == 2


def test_stock_warrant_all_failed_returns_typed_redacted_error(monkeypatch):
    import pytest

    from cn_stock_mcp.providers.errors import ProviderError

    monkeypatch.setattr(StockWarrantUseCase, "_shared_cache", None)
    uc = StockWarrantUseCase()
    provider = MagicMock()
    provider.get_etf_option.side_effect = RuntimeError("raw provider diagnostic must not leak")
    monkeypatch.setattr(uc.router, "get_provider", lambda _: provider)
    with pytest.raises(ProviderError) as exc:
        uc.execute(StockWarrantRequest(include=["etf_option"]))
    assert exc.value.code == "INTERNAL_ERROR"
    assert "raw provider diagnostic" not in str(exc.value)


def test_missing_legacy_akshare_option_endpoints_are_not_retryable(monkeypatch):
    from types import SimpleNamespace

    import pytest

    from cn_stock_mcp.providers.akshare_provider import AKShareProvider
    from cn_stock_mcp.providers.errors import ProviderError

    provider = AKShareProvider()
    monkeypatch.setattr(provider, "_require_ak", lambda: SimpleNamespace())
    for method in (provider.get_commodity_option, provider.get_index_option):
        with pytest.raises(ProviderError) as exc:
            method()
        assert exc.value.code == "PROVIDER_ENDPOINT_UNAVAILABLE"
        assert not exc.value.retryable


def test_warrant_blank_etf_quote_is_not_counted_or_preferred_over_observed_zero(monkeypatch):
    from types import SimpleNamespace

    import pandas as pd

    from cn_stock_mcp.providers.akshare_provider import AKShareProvider

    monkeypatch.setattr(StockWarrantUseCase, "_shared_cache", None)
    calls = []

    def quote(*, symbol):
        calls.append(symbol)
        rows = {
            "99000001": [("买量", " \t")],
            "99000002": [("最新价", 0), ("成交量", "0")],
            "99000003": [("行权价", "2.4")],
        }[symbol]
        return pd.DataFrame(rows, columns=["字段", "值"])

    def codes(*, symbol, **_):
        values = ["99000001", "99000003"] if symbol == "看涨期权" else ["99000002"]
        return pd.DataFrame({"期权代码": values})

    endpoints = SimpleNamespace(
        option_sse_list_sina=lambda **_: ["202512"],
        option_sse_codes_sina=codes,
        option_sse_spot_price_sina=quote,
    )
    monkeypatch.setattr(AKShareProvider, "_require_ak", lambda _: endpoints)
    use_case = StockWarrantUseCase()
    all_rows = use_case.execute(StockWarrantRequest())
    capped = use_case.execute(StockWarrantRequest(top_n=1))
    assert calls == ["99000001", "99000002", "99000003"]
    assert all_rows["section_status"] == {"etf_option": "ok"}
    assert all_rows["etf_option_count"] == 2 and all_rows["summary"] == "ETF期权 2 只"
    assert [(r["symbol"], r["latest_price"], r["volume"], r["strike"]) for r in all_rows["etf_option"]] == [
        ("99000002", 0, 0, None), ("99000003", None, None, 2.4)
    ]
    assert capped["etf_option"] == all_rows["etf_option"][:1] and capped["etf_option_count"] == 1


def test_warrant_all_listed_but_blank_etf_quotes_are_unavailable_not_empty(monkeypatch):
    from types import SimpleNamespace

    import pandas as pd
    import pytest

    from cn_stock_mcp.providers.akshare_provider import AKShareProvider
    from cn_stock_mcp.providers.errors import ProviderError

    monkeypatch.setattr(StockWarrantUseCase, "_shared_cache", None)
    endpoints = SimpleNamespace(
        option_sse_list_sina=lambda **_: ["202512"],
        option_sse_codes_sina=lambda **_: pd.DataFrame({"期权代码": ["99000001"]}),
        option_sse_spot_price_sina=lambda **_: pd.DataFrame({"字段": ["买量"], "值": [""]}),
        option_cffex_cks=lambda: pd.DataFrame({"代码": ["Fixture"], "现价": [0]}),
    )
    monkeypatch.setattr(AKShareProvider, "_require_ak", lambda _: endpoints)
    use_case = StockWarrantUseCase()
    with pytest.raises(ProviderError) as exc:
        use_case.execute(StockWarrantRequest())
    assert exc.value.code == "PROVIDER_UNAVAILABLE" and exc.value.retryable
    result = use_case.execute(StockWarrantRequest(include=["etf_option", "index_option"]))
    assert result["section_status"] == {"etf_option": "error", "index_option": "ok"}
    assert result["etf_option_count"] == 0 and result["partial_failure"]
    assert result["index_option"][0]["latest_price"] == 0
    assert result["errors"] == [
        {"section": "etf_option", "error_code": "PROVIDER_UNAVAILABLE",
         "message": "Option section could not be loaded", "retryable": True, "provider": "akshare"}
    ]

    endpoints.option_sse_list_sina = lambda **_: []
    empty = use_case.execute(StockWarrantRequest())
    assert empty["section_status"] == {"etf_option": "empty"}
    assert empty["etf_option"] == [] and not empty["errors"]


def test_etf_option_pandas_scalar_absence_does_not_make_a_quote_available(monkeypatch):
    from types import SimpleNamespace

    import pandas as pd
    import pytest

    from cn_stock_mcp.providers.akshare_provider import AKShareProvider
    from cn_stock_mcp.providers.errors import ProviderError

    provider = AKShareProvider()
    endpoints = SimpleNamespace(
        option_sse_list_sina=lambda **_: ["202512"],
        option_sse_codes_sina=lambda **_: pd.DataFrame({"期权代码": ["99000001"]}),
        option_sse_spot_price_sina=lambda **_: pd.DataFrame(
            {"字段": ["买量", "持仓量", "行情时间", "最新价"],
             "值": pd.Series([float("nan"), pd.NA, pd.NaT, None], dtype="object")}
        ),
    )
    monkeypatch.setattr(provider, "_require_ak", lambda: endpoints)
    with pytest.raises(ProviderError) as exc:
        provider.get_etf_option()
    assert exc.value.code == "PROVIDER_UNAVAILABLE" and exc.value.retryable
