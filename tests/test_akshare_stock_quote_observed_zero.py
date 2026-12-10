import pytest

from cn_stock_mcp.providers.adapters.akshare_market_adapters import adapt_akshare_quote_row


FIELDS = [
    ("涨跌额", "change"),
    ("涨跌幅", "change_percent"),
    ("振幅", "amplitude"),
    ("成交量", "volume"),
    ("成交额", "turnover"),
    ("换手率", "turnover_rate"),
    ("市净率", "pb"),
]


@pytest.mark.parametrize(("native", "metric"), FIELDS)
def test_akshare_quote_keeps_numeric_zero_from_preferred_source_alias(native, metric):
    quote = adapt_akshare_quote_row({"最新价": 10, native: 0, metric: 5.0}, "920001.BJ", "stock")
    assert getattr(quote, metric) == 0.0
    assert quote.price == 10.0


@pytest.mark.parametrize(("native", "metric"), FIELDS)
def test_akshare_quote_considers_alternative_alias_only_when_preferred_has_no_value(native, metric):
    quote = adapt_akshare_quote_row({native: "-", metric: 0.0}, "688001.SH", "stock")
    assert getattr(quote, metric) == 0.0
    both_observed = adapt_akshare_quote_row({native: 2.5, metric: 0.0}, "688001.SH", "stock")
    assert getattr(both_observed, metric) == 2.5


@pytest.mark.parametrize("unknown", [None, "", "-", "unknown", float("nan"), float("inf"),
                                    float("-inf"), False, 10**400])
def test_akshare_unobserved_or_invalid_quote_fields_remain_unknown(unknown):
    quote = adapt_akshare_quote_row({"涨跌幅": unknown, "change_percent": "-"}, "920001.BJ", "stock")
    assert quote.change_percent is None


def test_akshare_quote_unrelated_fields_keep_existing_values_and_clock():
    row = {"名称": "对照", "最新价": 12, "今开": 11, "最高": 13, "最低": 10, "昨收": 11,
           "市盈率-动态": 7, "总市值": 5000, "流通市值": 3000, "时间": "2026-05-12 15:00:00"}
    quote = adapt_akshare_quote_row(row, "920001.BJ", "stock")
    assert (quote.name, quote.price, quote.open, quote.high, quote.low, quote.prev_close) == ("对照", 12, 11, 13, 10, 11)
    assert (quote.pe, quote.market_cap, quote.float_market_cap, quote.source) == (7, 5000, 3000, "akshare")
    assert quote.timestamp == "2026-05-12T15:00:00+08:00"
