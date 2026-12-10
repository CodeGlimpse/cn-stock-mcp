"""Exercise valuation source clocks through raw Zhitu data and the retail MCP tool."""
from datetime import datetime, timezone

import pytest

from cn_stock_mcp.app.services import data_freshness
from cn_stock_mcp.app.usecases import stock_snapshot
from cn_stock_mcp.infra.json_utils import to_json_safe
from cn_stock_mcp.providers.zhitu_provider import ZhituProvider
from cn_stock_mcp.server.mcp_server import create_server


_SYMBOL = "000001.SZ"


@pytest.fixture
def snapshot(monkeypatch):
    class FixedClock(datetime):
        @classmethod
        def now(cls, tz=None):
            instant = datetime(2026, 12, 10, 6, 30, tzinfo=timezone.utc)
            return instant.replace(tzinfo=None) if tz is None else instant.astimezone(tz)

    monkeypatch.setattr(data_freshness, "datetime", FixedClock)
    monkeypatch.setattr(stock_snapshot, "datetime", FixedClock)
    server = create_server(profile_override="retail_v1_preview")

    def call(quote, include=None, **args):
        paths = []
        def raw(_self, path, *, params=None):
            paths.append(path)
            if path == "/hs/list/all":
                return {"data": [{"dm": "000001", "jys": "sz", "mc": "合成标的"}]}
            if path.startswith(f"/hs/history/{_SYMBOL}/"):
                return {"data": [{"t": "2026-12-09", "c": 99}, {"t": "2026-12-10", "c": 101}]}
            assert path == "/hs/real/ssjy/000001", path
            return {"data": quote}

        monkeypatch.setattr(ZhituProvider, "_get_json", raw)
        reply = to_json_safe(server.call_tool("stock_snapshot", {
            "symbols": [_SYMBOL], "provider": "zhitu", "include": include or ["valuation"], **args,
        }))
        assert reply["success"], reply
        assert paths.count("/hs/real/ssjy/000001") == 1
        return reply

    return call


@pytest.mark.parametrize("wire,normalized,expected_as_of,state,age,warning", [
    ("2026-12-10 14:29:50", "2026-12-10T14:29:50+08:00", "2026-12-10T06:29:50Z", "fresh", 10, []),
    ("2026-12-01 09:31:00", "2026-12-01T09:31:00+08:00", "2026-12-01T01:31:00Z", "stale", 795540, []),
    ("2026-12-10", "2026-12-10", None, "unknown", None, []),
    ("not-a-clock", "not-a-clock", None, "unknown", None, []),
    ("2026-12-10 14:31:00", "2026-12-10T14:31:00+08:00", None, "unknown", None, ["source_time_in_future"]),
    (None, None, None, "unknown", None, []),
])
def test_valuation_has_only_its_own_admitted_quote_clock(
    snapshot, wire, normalized, expected_as_of, state, age, warning,
):
    result = snapshot({"p": 100, "pe": 12, "pb_ratio": 0, "t": wire})
    data = result["data"]
    value, = data["items"]
    valuation = value["valuation"]
    assert (valuation["price"], valuation["pe"], valuation["pb"]) == (100, 12, 0)
    assert valuation.get("source_quote_timestamp") == normalized
    assert ("source_quote_timestamp" in valuation) is (normalized is not None)
    assert "timestamp" not in valuation and "report_date" not in valuation
    clock = data["meta"]["section_freshness"][_SYMBOL]["valuation"]
    assert clock["as_of"] == expected_as_of
    assert clock["age_seconds"] == age and clock["warnings"] == warning
    if normalized is not None:
        assert clock["scope"] == "valuation_source_quote_observation" and clock["state"] == state
        assert clock["present"] and clock["max_quote_age_seconds"] == 60
    else:
        assert clock["status"] == "unknown" and "scope" not in clock and "state" not in clock
    assert not data["partial_failure"]
    assert result["meta"]["freshness"]["status"] == "unknown"
    assert result["meta"]["freshness"]["as_of"] is None


def test_valuation_never_borrows_newer_history_clock(snapshot):
    result = snapshot({"p": 100, "pb_ratio": 0}, include=["valuation", "history"])
    clocks = result["data"]["meta"]["section_freshness"][_SYMBOL]
    assert clocks["history"]["as_of"] == "2026-12-10"
    assert clocks["valuation"]["as_of"] is None and clocks["valuation"]["status"] == "unknown"
    assert "scope" not in clocks["valuation"]
    assert result["meta"]["freshness"]["as_of"] == "2026-12-10"


def test_valuation_source_quote_does_not_relabel_combined_snapshot(snapshot):
    result = snapshot(
        {"p": 100, "pb_ratio": 0, "t": "2026-12-10 14:29:50"}, include=["valuation", "history"],
    )
    clocks = result["data"]["meta"]["section_freshness"][_SYMBOL]
    assert clocks["valuation"]["as_of"] == "2026-12-10T06:29:50Z"
    assert clocks["valuation"]["state"] == "fresh" and clocks["history"]["status"] == "dated"
    assert result["meta"]["freshness"]["as_of"] == "2026-12-10"
    assert result["meta"]["freshness"]["status"] == "dated"


def test_valuation_source_time_uses_the_requested_quote_age_without_refreshing(snapshot):
    quote = {"p": 100, "pb_ratio": 0, "t": "2026-12-10 14:28:30"}
    for threshold, state in ((60, "stale"), (120, "fresh")):
        result = snapshot(quote, max_quote_age_seconds=threshold)
        clock = result["data"]["meta"]["section_freshness"][_SYMBOL]["valuation"]
        assert clock["state"] == state and clock["age_seconds"] == 90
        assert clock["max_quote_age_seconds"] == threshold


def test_timed_activity_does_not_become_valuation(snapshot):
    result = snapshot({"v": 123, "pc": 0, "t": "2026-12-10 14:29:50"})
    data = result["data"]
    item, = data["items"]
    assert item["valuation"] is None and data["partial_failure"]
    assert data["meta"]["section_coverage"][_SYMBOL]["valuation"] == {"present": False}
    clock = data["meta"]["section_freshness"][_SYMBOL]["valuation"]
    assert clock["as_of"] is None and "scope" not in clock
    assert result["meta"]["freshness"]["as_of"] is None


def test_standard_valuation_temporal_evidence_keeps_existing_scope(monkeypatch):
    from cn_stock_mcp.app.usecases.stock_profile import StockProfileUseCase

    monkeypatch.setattr(StockProfileUseCase, "execute", lambda _self, _request: {
        "valuation": {"price": 100, "pb": 0, "as_of_date": "2026-12-01"},
    })
    result = create_server(profile_override="retail_v1_preview").call_tool("stock_snapshot", {
        "symbols": [_SYMBOL], "include": ["valuation"],
    })
    assert result["success"], result
    clock = result["data"]["meta"]["section_freshness"][_SYMBOL]["valuation"]
    assert clock["as_of"] == "2026-12-01" and clock["status"] == "dated" and "scope" not in clock
    assert result["meta"]["freshness"]["as_of"] == "2026-12-01"
