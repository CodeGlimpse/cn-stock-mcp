import pytest
from cn_stock_mcp.providers.adapters.akshare_limit_stat_adapters import (
    adapt_em_limit_up_item,
    adapt_em_broken_limit_item,
    adapt_em_previous_limit_item,
    build_limit_stat_summary,
    build_limit_stat_summary_text,
)
from cn_stock_mcp.app.models.limit_stat import (
    LimitUpItem,
    BrokenLimitItem,
    PreviousDayLimitItem,
    LimitStatSummary,
)


# ---- adapt_em_limit_up_item ----

def test_adapt_limit_up_item_basic():
    row = {
        "序号": 1,
        "代码": "000839",
        "名称": "国安股份",
        "涨跌幅": 10.16,
        "最新价": 3.36,
        "成交额": 171910711,
        "流通市值": 1.317e10,
        "总市值": 1.317e10,
        "换手率": 1.305,
        "封板资金": 160388585,
        "首次封板时间": "092500",
        "最后封板时间": "092500",
        "炸板次数": 0,
        "涨停统计": "1/1",
        "连板数": 1,
        "所属行业": "通信服务",
    }
    item = adapt_em_limit_up_item(row)

    assert isinstance(item, LimitUpItem)
    assert item.symbol == "000839.SZ"
    assert item.name == "国安股份"
    assert item.price == pytest.approx(3.36)
    assert item.change_percent == pytest.approx(10.16)
    assert item.consecutive_boards == 1
    assert item.board_burst_count == 0
    assert item.first_limit_time == "092500"
    assert item.sector == "通信服务"
    assert item.limit_stat == "1/1"


def test_adapt_limit_up_item_sh_code():
    row = {"代码": "601991", "名称": "大唐发电", "连板数": 3, "所属行业": "电力"}
    item = adapt_em_limit_up_item(row)
    assert item.symbol == "601991.SH"
    assert item.consecutive_boards == 3


def test_adapt_limit_up_item_missing_fields():
    row = {"代码": "000001"}
    item = adapt_em_limit_up_item(row)
    assert item.symbol == "000001.SZ"
    assert item.price is None
    assert item.consecutive_boards is None
    assert item.sector is None


# ---- adapt_em_broken_limit_item ----

def test_adapt_broken_limit_item_basic():
    row = {
        "代码": "601512",
        "名称": "中新集团",
        "涨跌幅": 2.604,
        "最新价": 10.64,
        "涨停价": 11.41,
        "成交额": 444263696,
        "流通市值": 1.594e10,
        "总市值": 1.594e10,
        "换手率": 2.728,
        "涨速": 0.094,
        "首次封板时间": "093000",
        "炸板次数": 1,
        "涨停统计": "0/0",
        "振幅": 8.582,
        "所属行业": "房地产开发",
    }
    item = adapt_em_broken_limit_item(row)

    assert isinstance(item, BrokenLimitItem)
    assert item.symbol == "601512.SH"
    assert item.limit_price == pytest.approx(11.41)
    assert item.board_burst_count == 1
    assert item.amplitude == pytest.approx(8.582)
    assert item.sector == "房地产开发"


# ---- adapt_em_previous_limit_item ----

def test_adapt_previous_limit_item_basic():
    row = {
        "代码": "000967",
        "名称": "盈峰环境",
        "涨跌幅": -0.731,
        "最新价": 16.30,
        "涨停价": 18.06,
        "成交额": 4995303424,
        "流通市值": 5.339e10,
        "总市值": 5.289e10,
        "换手率": 9.278,
        "涨速": 1.558,
        "振幅": 7.308,
        "昨日封板时间": "142912",
        "昨日连板数": 1,
        "涨停统计": "2/1",
        "所属行业": "环保设备",
    }
    item = adapt_em_previous_limit_item(row)

    assert isinstance(item, PreviousDayLimitItem)
    assert item.symbol == "000967.SZ"
    assert item.yesterday_consecutive_boards == 1
    assert item.yesterday_limit_time == "142912"
    assert item.limit_price == pytest.approx(18.06)
    assert item.sector == "环保设备"


# ---- build_limit_stat_summary ----

def test_build_summary_full():
    limit_up = [
        LimitUpItem(symbol="000839.SZ", name="A", consecutive_boards=1, sector="通信"),
        LimitUpItem(symbol="601991.SH", name="B", consecutive_boards=3, sector="电力"),
        LimitUpItem(symbol="002929.SZ", name="C", consecutive_boards=2, sector="通信"),
        LimitUpItem(symbol="600519.SH", name="D", consecutive_boards=1, sector="白酒"),
        LimitUpItem(symbol="000001.SZ", name="E", consecutive_boards=5, sector="银行"),
    ]
    broken = [
        BrokenLimitItem(symbol="601512.SH", name="F", sector="房地产"),
        BrokenLimitItem(symbol="603598.SH", name="G", sector="广告"),
    ]
    previous = [
        PreviousDayLimitItem(symbol="000839.SZ", name="A", change_percent=5.0, sector="通信"),  # observed in today's pool
        PreviousDayLimitItem(symbol="600726.SH", name="I", change_percent=-1.3, sector="电力"),  # doesn't
        PreviousDayLimitItem(symbol="600539.SH", name="J", change_percent=5.2, sector="互联网"),  # doesn't reach 9.5
    ]

    summary = build_limit_stat_summary("2026-05-08", limit_up, broken, previous, limit_down_count=3)

    assert isinstance(summary, LimitStatSummary)
    assert summary.limit_up_count == 5
    assert summary.broken_limit_count == 2
    assert summary.limit_down_count == 3
    assert summary.seal_rate == pytest.approx(5 / 7 * 100)  # 71.4%
    assert summary.max_consecutive_boards == 5
    assert summary.board_distribution[1] == 2
    assert summary.board_distribution[3] == 1
    assert summary.board_distribution[5] == 1
    assert summary.yesterday_limit_count == 3
    assert summary.yesterday_continue_limit_count == 1
    assert summary.yesterday_continue_rate == pytest.approx(1 / 3 * 100)
    assert summary.limit_up_by_sector["通信"] == 2
    assert summary.limit_up_by_sector["电力"] == 1
    assert summary.broken_limit_by_sector["房地产"] == 1


def test_build_summary_empty():
    summary = build_limit_stat_summary("2026-05-08", [], [], [])
    assert summary.limit_up_count == 0
    assert summary.seal_rate is None
    assert summary.max_consecutive_boards == 0
    assert summary.board_distribution == {}


def test_build_summary_cannot_confirm_empty_broken_pool():
    limit_up = [LimitUpItem(symbol="A", name="X", consecutive_boards=1)]
    summary = build_limit_stat_summary("2026-05-08", limit_up, [], [])
    assert summary.seal_rate is None
    assert summary.broken_limit_count == 0


def test_build_summary_consecutive_boards_none_defaults_to_1():
    limit_up = [LimitUpItem(symbol="A", name="X", consecutive_boards=None)]
    summary = build_limit_stat_summary("2026-05-08", limit_up, [], [])
    assert summary.board_distribution[1] == 1
    assert summary.avg_consecutive_boards == pytest.approx(1.0)


# ---- build_limit_stat_summary_text ----

def test_summary_text_basic():
    summary = LimitStatSummary(
        trade_date="2026-05-08",
        limit_up_count=98,
        broken_limit_count=17,
        seal_rate=85.2,
        limit_down_count=5,
        max_consecutive_boards=7,
        avg_consecutive_boards=1.8,
        board_distribution={1: 70, 2: 15, 3: 8, 7: 1},
        yesterday_limit_count=100,
        yesterday_continue_limit_count=35,
        yesterday_continue_rate=35.0,
        limit_up_by_sector={"电力": 12, "通信": 9, "军工": 7},
    )
    text = build_limit_stat_summary_text(summary)
    assert "2026-05-08" in text
    assert "涨停98只" in text
    assert "炸板17只" in text
    assert "封板率85.2%" in text
    assert "跌停5只" in text
    assert "最高7连板" in text
    assert "连板分布" in text
    assert "昨涨停今继续" in text
    assert "电力" in text


def test_summary_text_no_data():
    summary = LimitStatSummary(trade_date="2026-05-08")
    text = build_limit_stat_summary_text(summary)
    assert "无涨停数据" in text


# ---- Schema validation ----

def test_limit_stat_request_defaults():
    from cn_stock_mcp.server.schemas import LimitStatRequest

    req = LimitStatRequest()
    assert req.include == ["summary", "limit_up", "broken_limit", "previous_day"]
    assert req.trade_date is None
    assert req.min_consecutive_boards is None


def test_limit_stat_request_with_date():
    from cn_stock_mcp.server.schemas import LimitStatRequest

    req = LimitStatRequest(trade_date="2026-05-08")
    assert req.trade_date == "2026-05-08"


def test_limit_stat_request_invalid_date():
    from cn_stock_mcp.server.schemas import LimitStatRequest

    with pytest.raises(ValueError):
        LimitStatRequest(trade_date="not-a-date")


def test_limit_stat_request_empty_include_fails():
    from cn_stock_mcp.server.schemas import LimitStatRequest

    with pytest.raises(ValueError, match="at least one"):
        LimitStatRequest(include=[])


def test_limit_stat_request_dedup_include():
    from cn_stock_mcp.server.schemas import LimitStatRequest

    req = LimitStatRequest(include=["summary", "summary", "limit_up"])
    assert req.include == ["summary", "limit_up"]


def test_limit_stat_limit_down_error_is_unknown_and_request_local(monkeypatch):
    from unittest.mock import MagicMock
    from cn_stock_mcp.app.usecases.limit_stat import LimitStatUseCase
    from cn_stock_mcp.providers.errors import ProviderError
    from cn_stock_mcp.server.schemas import LimitStatRequest

    use_case = LimitStatUseCase()
    akshare, zhitu = MagicMock(), MagicMock()
    akshare.get_trading_calendar.return_value = {"is_trading_day": True}
    akshare.get_limit_up_pool.return_value = []
    akshare.get_broken_limit_pool.return_value = []
    zhitu.get_market_pool.side_effect = [
        ProviderError("PROVIDER_UNAVAILABLE", "fixture downtime", retryable=True),
        [],
    ]
    monkeypatch.setattr(use_case.router, "get_provider", {"akshare": akshare, "zhitu": zhitu}.__getitem__)

    def call(include):
        return use_case.execute(LimitStatRequest(include=include, trade_date="2026-05-13"))

    failed = call(["summary", "limit_down"])
    assert failed["partial_failure"]
    assert failed["limit_down_count"] is None and failed["stat"].limit_down_count is None
    assert failed["errors"][0]["section"] == "limit_down"
    assert "跌停数据不可用" in failed["summary_text"]

    omitted = call(["limit_up"])
    assert not omitted["partial_failure"] and omitted["errors"] == []
    assert "limit_down_count" not in omitted

    observed_zero = call(["summary", "limit_down"])
    assert not observed_zero["partial_failure"] and observed_zero["errors"] == []
    assert observed_zero["limit_down_count"] == observed_zero["stat"].limit_down_count == 0
    assert zhitu.get_market_pool.call_count == 2


def test_continuation_uses_same_symbol_in_today_pool_not_percent_threshold():
    previous = [
        PreviousDayLimitItem(symbol="000001.SZ", name="A", change_percent=5.0),
        PreviousDayLimitItem(symbol="300750.SZ", name="B", change_percent=9.9),
        PreviousDayLimitItem(symbol="600519.SH", name="C", change_percent=9.8),
    ]
    current = [LimitUpItem(symbol="000001.SZ", name="A")]
    summary = build_limit_stat_summary("2026-05-08", current, [], previous)
    assert summary.yesterday_continue_limit_count == 1
    assert summary.yesterday_continue_rate == pytest.approx(100/3)
    unknown_today = build_limit_stat_summary("2026-05-08", [], [], previous)
    assert unknown_today.yesterday_continue_limit_count is None
    disjoint_today = [LimitUpItem(symbol="600001.SH", name="another")]
    disjoint = build_limit_stat_summary("2026-05-08", disjoint_today, [], previous)
    assert disjoint.yesterday_continue_limit_count == 0
    assert "昨涨停今继续0%" in build_limit_stat_summary_text(disjoint)
    unknown_id = build_limit_stat_summary("2026-05-08", [LimitUpItem(symbol="", name="unknown")], [], previous)
    assert unknown_id.yesterday_limit_count == 3
    assert unknown_id.yesterday_continue_limit_count is None
    omitted = build_limit_stat_summary("2026-05-08", current, [], None)
    assert omitted.yesterday_limit_count is None
    assert omitted.yesterday_continue_limit_count is None
    assert omitted.yesterday_continue_rate is None



def test_limit_stat_future_request_avoids_calendar_and_pools(monkeypatch):
    from datetime import datetime
    from unittest.mock import MagicMock

    from cn_stock_mcp.app.usecases import limit_stat
    from cn_stock_mcp.providers.errors import ProviderError
    from cn_stock_mcp.server.schemas import LimitStatRequest

    monkeypatch.setattr(limit_stat, "as_shanghai_time", lambda: datetime.fromisoformat("2026-05-08T15:00:00+08:00"))
    use_case = limit_stat.LimitStatUseCase()
    source = MagicMock()
    monkeypatch.setattr(use_case.router, "get_provider", source)
    with pytest.raises(ProviderError, match="future date"):
        use_case.execute(LimitStatRequest(trade_date="2026-05-09"))
    source.assert_not_called()


@pytest.mark.parametrize(("date", "status", "previous", "next_day"), [
    ("2026-05-11", None, "2026-05-08", None),
    ("2026-05-01", None, None, "2026-05-04"),
    ("2026-05-07", None, None, None),
    ("2026-05-11", 0, "2026-05-08", None),
    ("2026-05-11", "true", "2026-05-08", None),
    (None, None, "2026-05-08", None),
])
def test_limit_stat_requires_evidence_before_fetching_any_pool(monkeypatch, date, status, previous, next_day):
    from datetime import datetime
    from unittest.mock import Mock

    from cn_stock_mcp.app.usecases import limit_stat
    from cn_stock_mcp.providers.errors import ProviderError
    from cn_stock_mcp.server.schemas import LimitStatRequest

    monkeypatch.setattr(limit_stat, "as_shanghai_time", lambda: datetime.fromisoformat("2026-05-12T15:00:00+08:00"))
    use_case = limit_stat.LimitStatUseCase()
    akshare = Mock()
    akshare.get_trading_calendar.return_value = {
        "is_trading_day": status,
        "previous_trading_day": previous,
        "next_trading_day": next_day,
    }
    get_provider = Mock(return_value=akshare)
    monkeypatch.setattr(use_case.router, "get_provider", get_provider)
    with pytest.raises(ProviderError, match="Trading calendar does not cover") as exc:
        use_case.execute(LimitStatRequest(trade_date=date, include=["summary", "previous_day", "limit_down"]))
    assert exc.value.code == "PROVIDER_UNAVAILABLE" and exc.value.retryable is True
    get_provider.assert_called_once_with("akshare")
    akshare.get_trading_calendar.assert_called_once_with(market="CN", date=date or "2026-05-12", recent_limit=5)
    akshare.get_limit_up_pool.assert_not_called()
    akshare.get_broken_limit_pool.assert_not_called()
    akshare.get_previous_day_limit_pool.assert_not_called()
    akshare.get_market_pool.assert_not_called()


@pytest.mark.parametrize(("requested", "status", "effective"), [
    ("2026-05-08", True, "2026-05-08"),
    ("20260509", False, "2026-05-08"),
])
def test_limit_stat_keeps_confirmed_session_and_closed_day_rollback(monkeypatch, requested, status, effective):
    from unittest.mock import Mock

    from cn_stock_mcp.app.usecases.limit_stat import LimitStatUseCase
    from cn_stock_mcp.server.schemas import LimitStatRequest

    use_case = LimitStatUseCase()
    akshare = Mock()
    akshare.get_trading_calendar.return_value = {
        "is_trading_day": status,
        "previous_trading_day": "2026-05-07" if status else "2026-05-08",
        "next_trading_day": "2026-05-11",
        "source": "akshare",
    }
    akshare.get_limit_up_pool.return_value = [LimitUpItem(symbol="600001.SH", name="Sample")]
    monkeypatch.setattr(use_case.router, "get_provider", {"akshare": akshare}.__getitem__)

    data = use_case.execute(LimitStatRequest(trade_date=requested, include=["limit_up"]))
    assert data["trade_date"] == effective
    assert data["requested_trade_date"] == ("2026-05-08" if status else "2026-05-09")
    assert data["calendar"]["requested_is_trading_day"] is status
    assert data["calendar"]["adjusted_to_previous_trading_day"] is (not status)
    assert data["limit_up_count"] == 1 and data["limit_up_items"][0].symbol == "600001.SH"
    assert data["partial_failure"] is False
    akshare.get_limit_up_pool.assert_called_once_with(effective)
