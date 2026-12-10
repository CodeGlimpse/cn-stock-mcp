"""Tests for limit_up_pool usecase with mocked provider."""
from unittest.mock import MagicMock, patch

import pytest

from cn_stock_mcp.app.usecases.limit_up_pool import LimitUpPoolUseCase
from cn_stock_mcp.server.schemas import LimitUpPoolRequest


def _make_limit_up_rows():
    return [
        {"代码": "001259", "名称": "利仁科技", "涨跌幅": 10.011, "最新价": 50.00, "成交额": 29975000, "流通市值": 2377225000, "总市值": 3679444000, "换手率": 1.2609, "封板资金": 187875000, "首次封板时间": "092500", "最后封板时间": "092500", "炸板次数": 0, "涨停统计": "3/3", "连板数": 3, "所属行业": "小家电"},
        {"代码": "300965", "名称": "恒宇信通", "涨跌幅": 20.0, "最新价": 79.20, "成交额": 43290245, "流通市值": 4284225000, "总市值": 4752000000, "换手率": 1.0104, "封板资金": 240673435, "首次封板时间": "092500", "最后封板时间": "092500", "炸板次数": 0, "涨停统计": "1/1", "连板数": 1, "所属行业": "航空装备"},
        {"代码": "603123", "名称": "示例五板", "涨跌幅": 10.0, "最新价": 21.0, "成交额": 100000000, "流通市值": 3000000000, "总市值": 5000000000, "换手率": 8.0, "封板资金": 10000000, "首次封板时间": "100000", "最后封板时间": "145500", "炸板次数": 1, "涨停统计": "5/5", "连板数": 5, "所属行业": "示例行业"},
        {"代码": "605001", "名称": "行业缺失样本", "涨跌幅": 10.0, "最新价": 11.0, "成交额": 50000000, "流通市值": 1000000000, "总市值": 1500000000, "换手率": 5.0, "封板资金": 5000000, "首次封板时间": "093000", "最后封板时间": "145000", "炸板次数": 0, "涨停统计": "2/2", "连板数": 2, "所属行业": "--"},
    ]


def _make_limit_down_rows():
    return [
        {"代码": "301053", "名称": "远信工业", "涨跌幅": -19.996, "最新价": 49.29, "成交额": 559922432, "流通市值": 4311923000, "总市值": 4643305000, "动态市盈率": 68.77, "换手率": 12.65, "封单资金": 5050302, "最后封板时间": "141439", "板上成交额": 122929253, "连续跌停": 1, "开板次数": 22, "所属行业": "专用设备"},
    ]


def _make_strong_rows():
    return [
        {"代码": "300210", "名称": "森远股份", "涨跌幅": 20.02, "最新价": 12.05, "涨停价": 12.05, "成交额": 1227489408, "流通市值": 5834850000, "总市值": 5834850000, "换手率": 21.75, "涨速": 0.0, "是否新高": "是", "量比": 4.95, "涨停统计": "1/1", "入选理由": "60日新高", "所属行业": "环保设备"},
        {"代码": "300959", "名称": "线上线下", "涨跌幅": 20.00, "最新价": 133.79, "涨停价": 133.79, "成交额": 1463902560, "流通市值": 7000992000, "总市值": 10752410000, "换手率": 21.37, "涨速": 0.0, "是否新高": "是", "量比": 3.42, "涨停统计": "2/2", "入选理由": "60日新高且近期多次涨停", "所属行业": "通信服务"},
        {"代码": "688001", "名称": "未知行业强势", "涨跌幅": 12.0, "最新价": 88.0, "涨停价": 90.0, "成交额": 500000000, "流通市值": 9000000000, "总市值": 12000000000, "换手率": 9.5, "涨速": 0.5, "是否新高": "否", "量比": 1.5, "涨停统计": "1/1", "入选理由": "放量反弹", "所属行业": ""},
    ]


def _make_previous_rows():
    return [
        {"代码": "600488", "名称": "津药药业", "涨跌幅": -0.826, "最新价": 7.20, "涨停价": 7.99, "成交额": 1977141808, "流通市值": 7861584000, "总市值": 7861584000, "换手率": 24.23, "涨速": 0.98, "振幅": 10.74, "昨日封板时间": "130316", "昨日连板数": 2, "涨停统计": "3/2", "所属行业": "化学制药"},
        {"代码": "600999", "名称": "示例续涨", "涨跌幅": 3.2, "最新价": 10.50, "涨停价": 10.99, "成交额": 100000000, "流通市值": 5000000000, "总市值": 7000000000, "换手率": 10.0, "涨速": 0.2, "振幅": 5.0, "昨日封板时间": "101010", "昨日连板数": 1, "涨停统计": "1/1", "所属行业": "示例行业"},
    ]


def _make_sub_new_rows():
    return [
        {"代码": "301531", "名称": "C春光集", "涨跌幅": -3.456, "最新价": 110.61, "涨停价": None, "成交额": 2968160080, "流通市值": 5185801000, "总市值": 24304700000, "转手率": 57.93, "开板几日": 3, "开板日期": "2026-05-11", "上市日期": "2026-05-11", "是否新高": "否", "涨停统计": "0/0", "所属行业": "金属新材"},
    ]


def _make_broken_rows():
    return [
        {"代码": "301538", "名称": "骏鼎达", "涨跌幅": 14.544, "最新价": 99.31, "涨停价": 104.04, "成交额": 731034192, "流通市值": 3100426000, "总市值": 7785904000, "换手率": 23.25, "涨速": 0.0, "首次封板时间": "092500", "炸板次数": 2, "涨停统计": "0/0", "振幅": 8.12, "所属行业": "塑料"},
    ]


def test_limit_up_pool_limit_up():
    uc = LimitUpPoolUseCase()
    mock_provider = MagicMock()
    mock_provider.get_limit_up_pool_raw.return_value = _make_limit_up_rows()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = LimitUpPoolRequest(include=["limit_up"], trade_date="20260513")
        result = uc.execute(req)
    assert result["limit_up_count"] == 4
    item = result["limit_up"][0]
    assert item["code"] == "001259"
    assert item["consecutive_limit"] == 3
    assert item["seal_amount"] == 187875000


def test_limit_up_pool_all_categories():
    uc = LimitUpPoolUseCase()
    mock_provider = MagicMock()
    mock_provider.get_limit_up_pool_raw.return_value = _make_limit_up_rows()
    mock_provider.get_limit_down_pool.return_value = _make_limit_down_rows()
    mock_provider.get_strong_pool.return_value = _make_strong_rows()
    mock_provider.get_previous_limit_pool.return_value = _make_previous_rows()
    mock_provider.get_sub_new_pool.return_value = _make_sub_new_rows()
    mock_provider.get_broken_pool.return_value = _make_broken_rows()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = LimitUpPoolRequest(include=["limit_up", "limit_down", "strong", "previous", "sub_new", "broken"], trade_date="20260513")
        result = uc.execute(req)
    assert result["limit_up_count"] == 4
    assert result["limit_down_count"] == 1
    assert result["strong_count"] == 3
    assert result["previous_count"] == 2
    assert result["sub_new_count"] == 1
    assert result["broken_count"] == 1


def test_limit_up_pool_top_n():
    uc = LimitUpPoolUseCase()
    mock_provider = MagicMock()
    mock_provider.get_strong_pool.return_value = _make_strong_rows()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = LimitUpPoolRequest(include=["strong"], trade_date="20260513", top_n=1)
        result = uc.execute(req)
    assert result["strong_count"] == 1
    assert result["strong"][0]["name"] == "森远股份"
    assert result["sentiment"]["strong_total"] == 3


def test_limit_up_pool_uses_cache():
    uc = LimitUpPoolUseCase()
    raw = _make_limit_up_rows()
    uc.cache.set("limitup:zt:20260513", raw)
    mock_provider = MagicMock()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = LimitUpPoolRequest(include=["limit_up"], trade_date="20260513")
        result = uc.execute(req)
    mock_provider.get_limit_up_pool_raw.assert_not_called()
    assert result["limit_up_count"] == 4


def test_limit_up_pool_summary():
    uc = LimitUpPoolUseCase()
    mock_provider = MagicMock()
    mock_provider.get_limit_up_pool_raw.return_value = _make_limit_up_rows()
    mock_provider.get_limit_down_pool.return_value = _make_limit_down_rows()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = LimitUpPoolRequest(include=["limit_up", "limit_down"], trade_date="20260513")
        result = uc.execute(req)
    assert "涨停" in result["summary"]
    assert "跌停" in result["summary"]


def test_limit_up_pool_sentiment_uses_full_data_not_top_n():
    uc = LimitUpPoolUseCase()
    mock_provider = MagicMock()
    mock_provider.get_limit_up_pool_raw.return_value = _make_limit_up_rows()
    mock_provider.get_previous_limit_pool.return_value = _make_previous_rows()
    mock_provider.get_broken_pool.return_value = _make_broken_rows()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = LimitUpPoolRequest(include=["limit_up", "previous", "broken"], trade_date="20260513", top_n=1)
        result = uc.execute(req)

    assert result["limit_up_count"] == 1
    assert result["previous_count"] == 1
    assert result["broken_count"] == 1
    sentiment = result["sentiment"]
    assert sentiment["limit_up_total"] == 4
    assert sentiment["previous_total"] == 2
    assert sentiment["broken_total"] == 1
    assert sentiment["multi_limit_total"] == 3
    assert sentiment["highest_consecutive_limit"] == 5
    assert sentiment["previous_up_count"] == 1
    assert sentiment["previous_up_ratio"] == 0.5
    assert sentiment["broken_rate"] == 0.2
    assert sentiment["ladder"] == {"1": 1, "2": 1, "3": 1, "5+": 1}


def test_limit_up_pool_industry_sentiment_uses_full_data_and_unknown_bucket():
    uc = LimitUpPoolUseCase()
    mock_provider = MagicMock()
    mock_provider.get_limit_up_pool_raw.return_value = _make_limit_up_rows()
    mock_provider.get_limit_down_pool.return_value = _make_limit_down_rows()
    mock_provider.get_strong_pool.return_value = _make_strong_rows()
    mock_provider.get_previous_limit_pool.return_value = _make_previous_rows()
    mock_provider.get_sub_new_pool.return_value = _make_sub_new_rows()
    mock_provider.get_broken_pool.return_value = _make_broken_rows()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = LimitUpPoolRequest(include=["limit_up", "limit_down", "strong", "previous", "sub_new", "broken"], trade_date="20260513", top_n=1)
        result = uc.execute(req)

    rows = {row["industry"]: row for row in result["industry_sentiment"]}
    assert rows["示例行业"]["limit_up_count"] == 1
    assert rows["示例行业"]["multi_limit_count"] == 1
    assert rows["示例行业"]["highest_consecutive_limit"] == 5
    assert rows["示例行业"]["previous_count"] == 1
    assert rows["示例行业"]["previous_up_count"] == 1
    assert rows["unknown"]["limit_up_count"] == 1
    assert rows["unknown"]["multi_limit_count"] == 1
    assert rows["unknown"]["strong_count"] == 1
    assert rows["unknown"]["distinct_code_count"] == 2
    assert rows["塑料"]["broken_count"] == 1
    assert rows["专用设备"]["limit_down_count"] == 1
    assert result["limit_up_count"] == 1


def test_limit_up_pool_broken_rate_requires_both_observed_pools():
    from cn_stock_mcp.app.services.cache_service import CacheService

    use_case = LimitUpPoolUseCase()
    use_case.cache = CacheService(maxsize=16, ttl=30)
    provider = MagicMock()
    provider.get_limit_up_pool_raw.return_value = _make_limit_up_rows()
    provider.get_broken_pool.return_value = _make_broken_rows()

    def run(include, date="20260513"):
        with patch.object(use_case.router, "get_provider", return_value=provider):
            return use_case.execute(LimitUpPoolRequest(include=include, trade_date=date, top_n=1))["sentiment"]

    assert run(["limit_up"])["broken_rate"] is None
    assert run(["broken"])["broken_rate"] is None
    complete = run(["limit_up", "broken"])
    assert complete["broken_rate"] == .2
    assert complete["observed_pools"] == ["limit_up", "broken"]

    provider.get_broken_pool.return_value = []
    empty = run(["limit_up", "broken"], "20260514")
    assert empty["broken_rate"] == 0 and empty["broken_total"] == 0
    assert empty["observed_pools"] == ["limit_up", "broken"]
    provider.get_limit_up_pool_raw.return_value = []
    assert run(["limit_up", "broken"], "20260515")["broken_rate"] is None


@pytest.mark.parametrize(
    ("changes", "observed", "missing", "up", "ratio", "summary_detail"),
    [
        ([3, -2, 0, None], 3, 1, 1, None, "已观测涨跌 3/4"),
        ([None, "--"], 0, 2, 0, None, "未观测到涨跌幅"),
        ([0, -2, float("nan"), float("inf"), -float("inf")], 2, 3, 0, None, "已观测涨跌 2/5"),
        ([0, -2], 2, 0, 0, 0, "(续涨 0)"),
        ([3, -2, 0], 3, 0, 1, 1 / 3, "(续涨 1)"),
    ],
)
def test_previous_up_ratio_requires_observed_changes_for_full_cohort(
    changes, observed, missing, up, ratio, summary_detail,
):
    from cn_stock_mcp.app.services.cache_service import CacheService

    uc = LimitUpPoolUseCase()
    uc.cache = CacheService(maxsize=16, ttl=30)
    provider = MagicMock()
    provider.get_previous_limit_pool.return_value = [
        {**_make_previous_rows()[0], "代码": str(600001 + i), "涨跌幅": change}
        for i, change in enumerate(changes)
    ]
    with patch.object(uc.router, "get_provider", return_value=provider):
        result = uc.execute(LimitUpPoolRequest(include=["previous"], trade_date="20260513", top_n=1))

    sentiment = result["sentiment"]
    assert result["previous_count"] == 1
    assert sentiment["observed_pools"] == ["previous"]
    assert sentiment["previous_total"] == len(changes)
    assert sentiment["previous_up_ratio"] == ratio
    assert sentiment["previous_up_count"] == up
    assert sentiment["previous_observed_change_count"] == observed
    assert sentiment["previous_missing_change_count"] == missing
    assert summary_detail in result["summary"]
    assert ("比例未知" in result["summary"]) is bool(missing)
    if not observed:
        assert "续涨 0" not in result["summary"]


def test_previous_change_coverage_distinguishes_omitted_empty_and_unavailable():
    from cn_stock_mcp.app.services.cache_service import CacheService
    from cn_stock_mcp.providers.errors import ProviderError

    uc = LimitUpPoolUseCase()
    uc.cache = CacheService(maxsize=16, ttl=30)
    provider = MagicMock()
    provider.get_previous_limit_pool.return_value = []
    with patch.object(uc.router, "get_provider", return_value=provider):
        omitted = uc.execute(LimitUpPoolRequest(include=[], trade_date="20260513"))["sentiment"]
        provider.get_previous_limit_pool.assert_not_called()
        empty = uc.execute(LimitUpPoolRequest(include=["previous"], trade_date="20260513"))["sentiment"]
        provider.get_previous_limit_pool.side_effect = ProviderError("PROVIDER_UNAVAILABLE", "offline fixture", retryable=True)
        with pytest.raises(ProviderError) as error:
            uc.execute(LimitUpPoolRequest(include=["previous"], trade_date="20260514"))
        assert error.value.code == "PROVIDER_UNAVAILABLE"
    assert omitted["observed_pools"] == [] and empty["observed_pools"] == ["previous"]
    assert omitted["previous_up_ratio"] is None and empty["previous_up_ratio"] is None
    for key in ("previous_observed_change_count", "previous_missing_change_count"):
        assert omitted[key] is None and empty[key] == 0


@pytest.mark.parametrize(("hour", "expected_day", "supplied_day"), [
    (15, "20260506", None),  # Shanghai 23:05, still May 6.
    (16, "20260507", None),  # Shanghai 00:05, already May 7.
    (16, "20260504", "20260504"),
])
def test_limit_up_pool_default_date_follows_shanghai_clock(monkeypatch, hour, expected_day, supplied_day):
    from datetime import date, datetime
    from unittest.mock import call

    from cn_stock_mcp.app.services import market_session
    from cn_stock_mcp.app.services.cache_service import CacheService
    from cn_stock_mcp.app.usecases import limit_up_pool

    clock = datetime.fromisoformat(f"2026-05-06T{hour:02d}:05:00+00:00")

    class HostDate(date):
        @classmethod
        def today(cls):
            return clock.date()

    class MarketClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return clock.astimezone(tz) if tz else clock.replace(tzinfo=None)

    monkeypatch.setattr(limit_up_pool, "date", HostDate, raising=False)
    monkeypatch.setattr(market_session, "datetime", MarketClock)
    use_case = LimitUpPoolUseCase()
    use_case.cache = CacheService()
    provider = MagicMock()
    provider.get_limit_up_pool_raw.return_value = _make_limit_up_rows()
    provider.get_limit_down_pool.return_value = []
    monkeypatch.setattr(use_case.router, "get_provider", lambda name: provider)

    chosen = ["limit_up", "limit_down"]
    request = LimitUpPoolRequest(include=chosen, trade_date=supplied_day, top_n=1)
    result = use_case.execute(request)
    assert result["sentiment"]["trade_date"] == expected_day
    assert result["sentiment"]["observed_pools"] == chosen
    assert result["limit_up_count"] == 1
    assert result["limit_down_count"] == result["sentiment"]["limit_down_total"] == 0
    expected_calls = [call.get_limit_up_pool_raw(date=expected_day), call.get_limit_down_pool(date=expected_day)]
    assert provider.mock_calls == expected_calls
    assert use_case.execute(request) == result
    assert provider.mock_calls == expected_calls
