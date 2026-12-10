"""Check real retail brief evidence against synthetic timestamped provider rows."""
from datetime import datetime, timezone

import pytest

from cn_stock_mcp.app.services import data_freshness
from cn_stock_mcp.app.usecases import market_brief
from cn_stock_mcp.infra.json_utils import to_json_safe
from cn_stock_mcp.providers.akshare_provider import AKShareProvider
from cn_stock_mcp.providers.zhitu_provider import ZhituProvider
from cn_stock_mcp.server.mcp_server import create_server
from scripts.verify_retail_acceptance import assess


_SYMBOLS = ("000001.SH", "399001.SZ", "399006.SZ", "899050.BJ")


@pytest.fixture
def retail_brief(monkeypatch):
    class FixedClock(datetime):
        @classmethod
        def now(cls, tz=None):
            instant = datetime(2026, 12, 10, 6, 30, tzinfo=timezone.utc)
            return instant.replace(tzinfo=None) if tz is None else instant.astimezone(tz)

    monkeypatch.setattr(data_freshness, "datetime", FixedClock)
    monkeypatch.setattr(market_brief, "datetime", FixedClock)
    monkeypatch.setattr(
        AKShareProvider, "_load_trade_dates", lambda _self: ["2026-12-08", "2026-12-09", "2026-12-10"],
    )
    server = create_server(profile_override="retail_v1_preview")

    def call(scenario, **options):
        observations = []
        missing = _SYMBOLS[-1] if scenario in {"mixed_missing", "fresh_missing"} else None
        def raw(_self, path, *, params=None):
            observations.append(path)
            if path == "/hz/list/hszs":
                return [
                    {"dm": symbol.split(".")[0], "jys": symbol.split(".")[1].lower()}
                    for symbol in _SYMBOLS if symbol != missing
                ]
            if path in {"/hs/pool/ztgc/2026-12-10", "/hs/pool/qsgc/2026-12-10"}:
                assert scenario in {"empty_pool_unverified", "empty_pool_confirmed"}
                return {"data": None if scenario == "empty_pool_unverified" else []}
            if path == "/hs/pool/dtgc/2026-12-10":
                assert scenario in {"empty_pool_unverified", "empty_pool_confirmed"}
                return {"data": [{"dm": "sh600000", "mc": "示例跌停", "p": 12.5, "zf": -10}]}
            if path.startswith("/hz/history/fsjy/"):
                assert scenario == "historical" and params["et"] == "20261209"
                return {"data": [{"t": "2026-12-08", "c": 100}, {"t": "2026-12-09", "c": 101}]}
            if path == "/bj/index/real/ssjy/899050":
                symbol = _SYMBOLS[-1]
            else:
                assert path.startswith("/hz/real/ssjy/"), path
                symbol = path.split("/")[-1]
            assert symbol in _SYMBOLS
            index = _SYMBOLS.index(symbol)
            old = scenario == "stale" or (scenario in {"mixed", "mixed_missing"} and index == 0)
            when = "2026-12-10 09:31:00" if old else "2026-12-10 14:29:50"
            return {"data": {"p": 100 + index, "pc": 8 if index == 0 else 0, "t": when}}

        monkeypatch.setattr(ZhituProvider, "_get_json", raw)
        args = {"provider": "zhitu", "brief_type": "intraday", "include_pools": False, **options}
        result = to_json_safe(server.call_tool("market_brief", args))
        assert result["success"], result
        return result, observations

    return call


@pytest.mark.parametrize("case,coverage,fresh,stale,missing,age", [
    ("mixed", "mixed", 3, 1, 0, 10),
    ("fresh", "fresh", 4, 0, 0, 10),
    ("stale", "stale", 0, 4, 0, 17940),
    ("mixed_missing", "mixed", 2, 1, 1, 10),
    ("fresh_missing", "mixed", 3, 0, 1, 10),
])
def test_current_brief_proves_time_coverage_without_rewriting_rankings(
    retail_brief, case, coverage, fresh, stale, missing, age,
):
    result, observations = retail_brief(case)
    data, meta = result["data"], result["meta"]
    evidence = meta["freshness"]
    assert data["mode"] == "realtime_brief"
    assert len(observations) == len(data["index_ranking"]) + 1 == 5 - missing
    assert data["leaders"][0]["symbol"] == "000001.SH"
    assert [(row["symbol"], row["change_percent"]) for row in data["index_ranking"]] == (
        [(_SYMBOLS[0], 8)] + [(symbol, 0) for symbol in _SYMBOLS[1:4 - missing]]
    )
    assert data["partial_failure"] is bool(missing)
    review = assess("market_brief", result, elapsed_ms=1)
    assert review["status"] == ("PARTIAL" if stale or missing else "PASS")
    assert ("stale_quotes" in meta["data_quality"]["flags"]) is bool(stale)
    assert evidence == data["meta"]["quote_freshness"]
    assert evidence["status"] == "realtime" and evidence["age_seconds"] == age
    assert evidence["as_of"] == ("2026-12-10T01:31:00Z" if age == 17940 else "2026-12-10T06:29:50Z")
    assert evidence["as_of_scope"] == "latest_verified_benchmark_observation"
    assert evidence["coverage_scope"] == "expected_benchmark_indices"
    assert evidence["coverage"] == coverage
    assert evidence["availability"] == {"requested": 4, "returned": 4 - missing, "missing": missing}
    assert evidence["counts"] == {"fresh": fresh, "stale": stale, "unknown": missing}
    by_symbol = {item["symbol"]: item for item in evidence["per_item"]}
    assert list(by_symbol) == list(_SYMBOLS)
    assert by_symbol[_SYMBOLS[0]]["age_seconds"] == (17940 if stale else 10)
    assert by_symbol[_SYMBOLS[-1]]["present"] is not bool(missing)
    assert ("已超过 60 秒" in data["summary"]) is bool(stale)
    assert ("不能视为全部当前行情" in data["summary"]) is bool(stale)


def test_explicit_historical_brief_keeps_dated_evidence_without_realtime_policy(retail_brief):
    result, observations = retail_brief("historical", trade_date="2026-12-09", brief_type="close")
    data, meta = result["data"], result["meta"]
    assert data["mode"] == "trade_date_review" and data["reviewed_count"] == 4
    assert all(path.startswith("/hz/history/fsjy/") for path in observations) and len(observations) == 4
    assert meta["freshness"]["status"] == "dated" and meta["freshness"]["as_of"] == "2026-12-09"
    assert "quote_freshness" not in data["meta"] and "coverage_scope" not in meta["freshness"]
    assert "stale_quotes" not in meta["data_quality"]["flags"]
    assert "已超过 60 秒" not in data["summary"]



@pytest.mark.parametrize("confirmed", [False, True])
def test_brief_never_counts_ambiguous_sdk_pool_as_a_measured_zero(
    monkeypatch, akshare_fixture_http, retail_brief, confirmed,
):
    from importlib import import_module
    from types import SimpleNamespace

    import akshare

    sdk = import_module(akshare.stock_zt_pool_em.__module__)
    monkeypatch.setattr(sdk, "datetime", market_brief.datetime)
    fallback_urls = []

    def get(url, *, params):
        assert params["date"] == "20261210"
        fallback_urls.append(url)
        return SimpleNamespace(json=lambda: {"data": None})

    akshare_fixture_http(sdk, get=get)
    payload, _ = retail_brief(
        "empty_pool_confirmed" if confirmed else "empty_pool_unverified", include_pools=True, provider="mixed",
    )
    data = payload["data"]
    assert data["pools"]["limit_down"]["count"] == 1
    assert data["pools"]["limit_down"]["available"]
    assert data["pools"]["limit_up"]["count"] == data["pools"]["strong"]["count"] == (0 if confirmed else None)
    assert data["pools"]["limit_up"]["available"] == data["pools"]["strong"]["available"] == confirmed
    assert data["breadth"]["limit_up_down_spread"] == (-1 if confirmed else None)
    assert data["breadth"]["limit_up_down_ratio"] == (0 if confirmed else None)
    assert data["breadth"]["limit_up_down_ratio_defined"] == confirmed
    assert data["partial_failure"] is not confirmed
    assert len(fallback_urls) == (0 if confirmed else 2)
    assert data["summary"].count("未知 家") == (0 if confirmed else 2)
    if not confirmed:
        assert {err["pool_type"]: err["error_code"] for err in data["errors"]} == {
            "limit_up": "PROVIDER_EMPTY", "strong": "PROVIDER_EMPTY",
        }
