from cn_stock_mcp.providers.adapters.zhitu_profile_adapters import (
    adapt_zhitu_profile,
    adapt_zhitu_dividend,
    adapt_zhitu_unlock,
    adapt_zhitu_quarter_profit,
    build_dividend_summary,
    build_unlock_risk,
)


def test_adapt_zhitu_profile():
    raw = {
        "name": "平安银行股份有限公司",
        "ename": "Ping An Bank Co.,Ltd.",
        "market": "深圳证券交易所",
        "ldate": "1991-04-03",
        "sprice": "40.00",
        "rprice": "1940590万元(CNY)",
        "instype": "股份制商业银行",
        "organ": "民营企业",
        "bscope": "人民币、外币存贷款;国际、国内结算;票据贴现;外汇买卖;提供担保及信用证服务;提供保管箱服务等。",
        "desc": "本行系在对深圳经济特区原六家信用社改组的同时...",
        "idea": "本月解禁,外资背景,证金汇金,区块链,融资融券,券商重仓,保险重仓,深圳本地,大盘,MSCI中国,基金重仓,社保重仓",
        "addr": "广东省深圳市罗湖区深南东路5047号",
        "site": "http://www.bank.pingan.com",
        "email": "PAB_db@pingan.com.cn",
        "phone": "0755-82080387",
        "secre": "周强",
    }
    profile = adapt_zhitu_profile(raw, "000001.SZ")

    assert profile.symbol == "000001.SZ"
    assert profile.name == "平安银行股份有限公司"
    assert profile.ename == "Ping An Bank Co.,Ltd."
    assert profile.list_date == "1991-04-03"
    assert len(profile.concepts) > 0
    assert "区块链" in profile.concepts
    assert profile.source == "zhitu"


def test_adapt_zhitu_dividend():
    raw = {
        "sdate": "2024-09-26",
        "give": "0",
        "change": "0",
        "send": "2.46",
        "line": "实施",
        "cdate": "2024-10-10",
        "edate": "2024-10-09",
        "hdate": "--",
    }
    dividend = adapt_zhitu_dividend(raw)

    assert dividend.announce_date == "2024-09-26"
    assert dividend.bonus_per_10 == 0.0
    assert dividend.transfer_per_10 == 0.0
    assert dividend.dividend_per_10 == 2.46
    assert dividend.progress == "实施"
    assert dividend.ex_dividend_date == "2024-10-10"
    assert dividend.record_date == "2024-10-09"


def test_adapt_zhitu_dividend_with_none_dates():
    raw = {
        "sdate": "2011-02-25",
        "give": "",
        "change": "",
        "send": "",
        "line": "不分配",
        "cdate": "--",
        "edate": "--",
    }
    dividend = adapt_zhitu_dividend(raw)

    assert dividend.announce_date == "2011-02-25"
    assert dividend.dividend_per_10 is None
    assert dividend.progress == "不分配"
    assert dividend.ex_dividend_date is None
    assert dividend.record_date is None


def test_adapt_zhitu_unlock():
    raw = {
        "rdate": "2018-05-21",
        "ramount": 25224.8,
        "rprice": 27.2932,
        "batch": 15,
        "pdate": "2015-05-20",
    }
    unlock = adapt_zhitu_unlock(raw)

    assert unlock.unlock_date == "2018-05-21"
    assert unlock.unlock_amount == 25224.8
    assert unlock.unlock_value == 27.2932
    assert unlock.unlock_amount_unit == "shares_10K"
    assert unlock.unlock_value_unit == "CNY_100M"
    assert unlock.batch == 15
    assert unlock.announce_date == "2015-05-20"


def test_adapt_zhitu_quarter_profit():
    raw = {
        "date": "2024-09-30",
        "reven": 1000000000.0,
        "nprof": 200000000.0,
        "eps": 1.0,
    }
    profit = adapt_zhitu_quarter_profit(raw)

    assert profit.period == "2024-09-30"
    assert profit.revenue == 1000000000.0
    assert profit.net_profit == 200000000.0
    assert profit.eps == 1.0


def test_build_dividend_summary():
    dividends = [
        adapt_zhitu_dividend({"sdate": "2024-09-26", "send": "2.46", "line": "实施"}),
        adapt_zhitu_dividend({"sdate": "2024-06-06", "send": "7.19", "line": "实施"}),
        adapt_zhitu_dividend({"sdate": "2023-06-07", "send": "2.85", "line": "实施"}),
    ]
    summary = build_dividend_summary(dividends)

    assert summary["total_years"] == 2  # 2024, 2023
    assert summary["avg_dividend_per_10"] is not None
    assert "2024" in summary["dividend_years"]
    assert "2023" in summary["dividend_years"]


def test_build_dividend_summary_empty():
    summary = build_dividend_summary([])

    assert summary["total_years"] == 0
    assert summary["avg_dividend_per_10"] is None
    assert summary["dividend_years"] == []


def test_build_unlock_risk(monkeypatch):
    from datetime import datetime
    from cn_stock_mcp.providers.adapters import zhitu_profile_adapters as adapters

    monkeypatch.setattr(adapters, "as_shanghai_time",
                        lambda: datetime.fromisoformat("2025-06-01T00:00:00+08:00"))
    unlocks = [
        adapt_zhitu_unlock({"rdate": "2025-06-01", "ramount": 1000, "rprice": 50000}),
        adapt_zhitu_unlock({"rdate": "2025-12-01", "ramount": 2000, "rprice": 100000}),
    ]
    risk = build_unlock_risk(unlocks)

    assert risk["has_future_unlock"] is True
    assert risk["total_unlock_value"] == 150000
    assert risk["upcoming_count"] == 2
    assert len(risk["upcoming_unlocks"]) == 2


def test_build_unlock_risk_empty():
    risk = build_unlock_risk([])

    assert risk["has_future_unlock"] is False
    assert risk["total_unlock_value"] is None


def test_stock_profile_valuation_snapshot_fields():
    from cn_stock_mcp.providers.zhitu_provider import ZhituProvider

    provider = ZhituProvider.__new__(ZhituProvider)
    # monkeypatch minimal internals for deterministic valuation mapping
    def fake_get_quote(symbol, sec_type):
        from types import SimpleNamespace
        return SimpleNamespace(price=12.3, pe=15.6, pb=2.1, market_cap=123456.0, float_market_cap=65432.0, source='zhitu')
    provider.get_quote = fake_get_quote
    provider._get_json = lambda path, params=None: [{'name': '测试公司'}] if 'gsjj' in path else []
    profile = provider.get_profile('000001.SZ', include=['valuation'])
    assert profile.valuation is not None
    assert profile.valuation.price == 12.3
    assert profile.valuation.pe == 15.6
    assert profile.valuation.source == 'zhitu'


def test_unlock_risk_separates_historical_unknown_and_upcoming_evidence(monkeypatch):
    from datetime import datetime
    from cn_stock_mcp.providers.adapters import zhitu_profile_adapters as adapters

    monkeypatch.setattr(adapters, "as_shanghai_time",
                        lambda: datetime.fromisoformat("2026-12-05T00:01:00+08:00"), raising=False)
    records = [
        adapt_zhitu_unlock({"rdate": "2026-12-07", "ramount": 20, "rprice": 4}),
        adapt_zhitu_unlock({"rdate": "2026-12-04", "ramount": 40, "rprice": 5}),
        adapt_zhitu_unlock({"rdate": "2026-12-05", "ramount": 10, "rprice": 0}),
        adapt_zhitu_unlock({"rdate": "--", "ramount": 30, "rprice": 6}),
    ]
    result = build_unlock_risk(records)
    assert result["has_future_unlock"] is True
    assert result["upcoming_count"] == 2
    assert [row["unlock_date"] for row in result["upcoming_unlocks"]] == ["2026-12-05", "2026-12-07"]
    assert result["unknown_unlock_date_count"] == 1
    assert result["total_unlock_value"] == 4
    assert build_unlock_risk(records[1:2])["has_future_unlock"] is False
    assert build_unlock_risk(records[-1:])["has_future_unlock"] is None
    additional = adapt_zhitu_unlock({"rdate": "2026-12-06", "ramount": 100})
    assert build_unlock_risk([*records, additional])["total_unlock_value"] is None


def test_unlock_future_schedule_does_not_require_reported_quantity(monkeypatch):
    from datetime import datetime
    from cn_stock_mcp.providers.adapters import zhitu_profile_adapters as adapters

    monkeypatch.setattr(adapters, "as_shanghai_time",
                        lambda: datetime.fromisoformat("2026-12-05T00:01:00+08:00"))
    scheduled = [
        adapt_zhitu_unlock({"rdate": "2026-12-07", "ramount": "NaN", "rprice": 30}),
        adapt_zhitu_unlock({"rdate": "2026-12-06", "rprice": 20}),
        adapt_zhitu_unlock({"rdate": "--", "rprice": 90}),
    ]
    risk = build_unlock_risk(scheduled)
    assert risk["has_future_unlock"] is True and risk["upcoming_count"] == 2
    assert risk["unknown_unlock_date_count"] == 1
    assert risk["total_unlock_value"] == 50
    assert risk["total_unlock_value_scope"] == "dated_upcoming_records"
    assert build_unlock_risk(scheduled[-1:])["has_future_unlock"] is None

    dated_only = adapt_zhitu_unlock({"rdate": "2026-12-05"})
    date_only_risk = build_unlock_risk([dated_only])
    assert date_only_risk["has_future_unlock"] is True
    assert date_only_risk["total_unlock_value"] is None


def test_corporate_history_requires_observed_lists_and_redacts_invalid_envelopes():
    import pytest

    from cn_stock_mcp.providers.errors import ProviderError
    from cn_stock_mcp.providers.zhitu_provider import ZhituProvider

    rows = ZhituProvider._corporate_history_rows
    fields = {"send", "cdate"}
    assert rows([], "dividend", fields) == []
    assert rows({"success": True, "data": []}, "dividend", fields) == []
    value = {"send": 0, "cdate": "2026-05-06"}
    assert rows({"data": [value]}, "dividend", fields) == [value]
    assert rows([{}, value], "dividend", fields) == [value]
    for malformed in (None, {"data": None}, {"data": {}, "items": []}, {"unexpected": []},
                      {"error": "synthetic sensitive body", "data": []},
                      {"success": False, "data": []}, [{}], [None, "bad"]):
        with pytest.raises(ProviderError) as exc:
            rows(malformed, "dividend", fields)
        assert exc.value.code == "PROVIDER_UNAVAILABLE" and exc.value.retryable
        assert "synthetic sensitive body" not in str(exc.value)


def test_stock_profile_requires_observed_valuation_not_just_a_valid_quote():
    import pytest

    from cn_stock_mcp.providers.errors import ProviderError
    from cn_stock_mcp.providers.zhitu_provider import ZhituProvider

    provider = ZhituProvider.__new__(ZhituProvider)
    provider._instrument_name_cache = {("stock", "000001.SZ"): "fixture"}
    raw = {"pc": 0, "v": 25, "t": "2026-12-04 11:00:00"}
    paths = []

    def get_json(path, params=None):
        paths.append(path)
        return {"data": raw}

    provider._get_json = get_json
    quote = provider.get_quote("000001.SZ", "stock")
    assert quote.volume == 25 and quote.change_percent == 0
    with pytest.raises(ProviderError) as caught:
        provider.get_profile("000001.SZ", include=["valuation"])
    assert caught.value.code == "PROVIDER_EMPTY"
    assert caught.value.retryable is True

    # Zero can be independently reported. It is not missing, and an invalid
    # sibling field must not become a metric or invalidate usable evidence.
    raw.update({"pe": "NaN", "pb_ratio": 0})
    valuation = provider.get_profile("000001.SZ", include=["valuation"]).valuation
    assert valuation is not None
    assert valuation.pb == 0 and valuation.pe is None
    assert valuation.price is None and valuation.source == "zhitu"
    assert paths == ["/hs/real/ssjy/000001"] * 3


def test_reported_unlock_row_without_schedule_is_not_evidence_of_no_future_unlock():
    rows = [
        {"pdate": "2000-12-01", "batch": 7},
        {"rdate": "--", "ramount": 0, "rprice": 0},
        {"rdate": "not-a-date", "ramount": "NaN", "rprice": "inf"},
    ]
    risk = build_unlock_risk([adapt_zhitu_unlock(row) for row in rows])

    assert risk["has_future_unlock"] is None
    assert risk["unknown_unlock_date_count"] == 3
    assert risk["upcoming_count"] == 0
    assert risk["total_unlock_value"] is None



def test_unlock_market_value_unit_requires_a_measured_total_from_known_units(monkeypatch):
    from datetime import datetime

    from cn_stock_mcp.app.models.profile import UnlockRecord
    from cn_stock_mcp.providers.adapters import zhitu_profile_adapters as adapters

    monkeypatch.setattr(adapters, "as_shanghai_time", lambda: datetime(2026, 12, 10, 15))
    source_zero = adapt_zhitu_unlock({"rdate": "2026-12-10", "ramount": 0, "rprice": 0})
    past = adapt_zhitu_unlock({"rdate": "2026-12-09", "ramount": 2.75, "rprice": 9.25})
    undated = adapt_zhitu_unlock({"pdate": "2026-12-09", "ramount": None, "rprice": None})
    assert (source_zero.unlock_amount, source_zero.unlock_value) == (0, 0)
    assert (undated.unlock_amount, undated.unlock_value) == (None, None)
    assert (undated.unlock_amount_unit, undated.unlock_value_unit) == ("shares_10K", "CNY_100M")
    summary = build_unlock_risk([past, undated, source_zero])
    assert summary["total_unlock_value"] == 0
    assert summary["total_unlock_value_unit"] == "CNY_100M"
    assert summary["unknown_unlock_date_count"] == summary["upcoming_count"] == 1
    assert summary["total_unlock_value_scope"] == "dated_upcoming_records"
    assert summary["upcoming_unlocks"][0]["unlock_value_unit"] == "CNY_100M"

    missing = adapt_zhitu_unlock({"rdate": "2026-12-11", "rprice": None})
    incomplete = build_unlock_risk([source_zero, missing])
    assert incomplete["total_unlock_value"] is incomplete["total_unlock_value_unit"] is None
    unverified = UnlockRecord(unlock_date="2026-12-11", unlock_value=4)
    native_compatibility = build_unlock_risk([source_zero, unverified])
    assert native_compatibility["total_unlock_value"] == 4
    assert native_compatibility["total_unlock_value_unit"] is None
