from importlib import import_module
from types import SimpleNamespace

import pytest

from cn_stock_mcp.providers.adapters.akshare_market_adapters import adapt_akshare_market_pool_row
from cn_stock_mcp.providers.akshare_provider import AKShareProvider


@pytest.mark.parametrize(("primary", "localized_alternate", "alias"), [
    ("涨跌幅", "涨跌幅", "change_percent"),
    ("成交额", "成交额", "turnover"),
    ("换手率", "转手率", "turnover_rate"),
])
def test_akshare_pool_metrics_keep_observed_zero_and_fall_through_unusable_aliases(
    primary, localized_alternate, alias,
):
    def metric(fields):
        item = adapt_akshare_market_pool_row({"代码": "600004", "最新价": 13, **fields}, "strong")
        assert item.price == 13
        return getattr(item, alias)

    assert metric({primary: 0, alias: 7}) == 0
    assert metric({primary: "-", alias: 7}) == 7
    assert metric({primary: "inf", alias: 0}) == 0
    assert metric({primary: "-", alias: None}) is None
    assert metric({primary: 1.5, alias: 7}) == 1.5
    if localized_alternate != primary:
        assert metric({primary: "-", localized_alternate: 0, alias: 7}) == 0


def test_akshare_strong_pool_keeps_distinct_values_in_the_actual_wire_shape(akshare_fixture_http):
    import akshare

    sdk = import_module(akshare.stock_zt_pool_strong_em.__module__)
    template = dict(c="600004", m=1, n="示例", p=13000, ztp=14000, f2=1,
                    zdp=0, amount=0, ltsz=10000, totsz=11000, hs=0, nh=1,
                    reason=2, lb=0, zs=0, zttj={"days": 3, "ct": 1}, hybk="示例行业")
    rows = [
        template,
        {**template, "c": "600005", "p": 14000, "zdp": "-", "amount": "-", "hs": "-"},
        {**template, "c": "600006", "p": 15000, "zdp": 1.5, "amount": 120, "hs": 2.5},
    ]

    def get(url, *, params):
        assert url.endswith("/getTopicQSPool") and params["date"] == "20500101"
        return SimpleNamespace(json=lambda: {"data": {"pool": rows}})

    akshare_fixture_http(sdk, get=get)
    items = AKShareProvider().get_market_pool(pool_type="strong", trade_date="2050-01-01")
    assert [(r.symbol, r.price, r.change_percent, r.turnover, r.turnover_rate) for r in items] == [
        ("600004.SH", 13, 0, 0, 0),
        ("600005.SH", 14, None, None, None),
        ("600006.SH", 15, 1.5, 120, 2.5),
    ]
