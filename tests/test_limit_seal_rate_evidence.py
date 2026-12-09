"""Exercise observed seal-rate evidence through real AKShare and MCP dispatch."""
from importlib import import_module
from types import SimpleNamespace

import pytest

from cn_stock_mcp.app.services.market_session import as_shanghai_time
from cn_stock_mcp.app.services.provider_router import ProviderRouter
from cn_stock_mcp.providers.akshare_provider import AKShareProvider
from cn_stock_mcp.server.mcp_server import create_server


_UP = ["600000", "ignored", "Fixture U", 18000, 10.0, 240000, 1100, 1300, 0.21, 1,
       93041, 95041, 55000, 0, "Fixture Sector", {"days": 1, "ct": 1}]
_BROKEN = ["000001", "ignored", "Fixture B", 22000, 24000, 8.1, 4400, 4100, 8100, 0.7,
           101015, 3, 8.2, 0.11, {"days": 2, "ct": 1}, "Fixture Sector"]


@pytest.fixture
def call_limit_stat(monkeypatch, akshare_fixture_http):
    akshare = pytest.importorskip("akshare")
    sdk = import_module(akshare.stock_zt_pool_em.__module__)
    provider = AKShareProvider()
    today = as_shanghai_time().date().isoformat()

    def fake_calendar(*, market, date, recent_limit):
        assert (market, date, recent_limit) == ("CN", today, 5)
        return {"is_trading_day": True, "source": "synthetic-calendar"}

    monkeypatch.setattr(provider, "get_trading_calendar", fake_calendar)

    def call(include, *, up="observed", broken="observed", down=0):
        reads = []

        def fake_get(url, **kwargs):
            assert kwargs["params"]["date"] == today.replace("-", "")
            if url.endswith("/getTopicZTPool"):
                reads.append("up")
                state, values = up, _UP
            else:
                assert url.endswith("/getTopicZBPool"), url
                reads.append("broken")
                state, values = broken, _BROKEN
            if state == "missing":
                payload = {"data": None}
            elif state == "empty":
                payload = {"data": {"pool": []}}
            else:
                assert state == "observed"
                payload = {"data": {"pool": [dict(enumerate(values))]}}
            return SimpleNamespace(json=lambda: payload)

        def fake_down(*, pool_type, trade_date):
            assert (pool_type, trade_date) == ("limit_down", today)
            reads.append("down")
            return [object()] * down

        def fake_provider(_self, name):
            assert name in {"akshare", "zhitu"}
            return provider if name == "akshare" else SimpleNamespace(get_market_pool=fake_down)

        akshare_fixture_http(sdk, get=fake_get)
        monkeypatch.setattr(ProviderRouter, "get_provider", fake_provider)
        result = create_server(profile_override="full").call_tool("limit_stat", {
            "trade_date": today, "include": include,
        })
        assert result["success"], result
        data = result["data"]
        assert data["trade_date"] == data["requested_trade_date"] == today
        assert data["calendar"]["source"] == "synthetic-calendar"
        assert not data["partial_failure"] and not data["errors"]
        if "stat" in data:
            data["stat"] = data["stat"].model_dump()
        return data, reads

    return call


@pytest.mark.parametrize(
    ("section", "read", "present", "not_requested", "foreign_zero"), [
        ("limit_up", "up", "涨停1只", "未查询炸板池", "炸板0只"),
        ("broken_limit", "broken", "炸板1只", "未查询涨停池", "涨停0只"),
    ],
)
def test_single_requested_pool_does_not_estimate_a_seal_rate(
    call_limit_stat, section, read, present, not_requested, foreign_zero,
):
    data, reads = call_limit_stat([section])
    assert reads == [read] and data[f"{section}_count"] == 1
    assert "stat" not in data
    assert present in data["summary_text"] and not_requested in data["summary_text"]
    assert foreign_zero not in data["summary_text"] and "封板率" not in data["summary_text"]


@pytest.mark.parametrize("state", ["missing", "empty"])
@pytest.mark.parametrize("which", ["up", "broken"])
def test_collapsed_sdk_empty_pool_is_not_an_observed_seal_rate_denominator(call_limit_stat, state, which):
    data, reads = call_limit_stat(["summary"], **{which: state})
    assert reads == ["up", "broken", "down"]
    missing, observed = ("涨停", "炸板") if which == "up" else ("炸板", "涨停")
    assert data["stat"]["seal_rate"] is None
    assert (data["stat"]["limit_up_count"], data["stat"]["broken_limit_count"]) == (
        (0, 1) if which == "up" else (1, 0)
    )
    assert f"{missing}池未返回记录" in data["summary_text"]
    assert f"{observed}1只" in data["summary_text"] and f"{missing}0只" not in data["summary_text"]
    assert "封板率无法确认" in data["summary_text"]


def test_two_observed_pools_preserve_seal_rate_and_an_observed_down_zero(call_limit_stat):
    data, reads = call_limit_stat(["summary"])
    assert reads == ["up", "broken", "down"]
    assert data["stat"]["seal_rate"] == 50.0
    assert data["stat"]["limit_down_count"] == 0
    for label in ("涨停1只", "炸板1只", "封板率50.0%", "跌停0只"):
        assert label in data["summary_text"]


@pytest.mark.parametrize("down", [0, 2])
def test_down_only_summary_reports_its_observed_count_without_foreign_pool_claims(call_limit_stat, down):
    data, reads = call_limit_stat(["limit_down"], down=down)
    assert reads == ["down"] and data["limit_down_count"] == down
    assert data["summary_text"] == f"{data['trade_date']}，跌停{down}只"
