"""Verify installed stock_review through MCP stdio with synthetic SDK rows."""
import json
import os
from pathlib import Path
import sys

import anyio
import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


_FIXTURE = """
import json
import socket
import sys

import pandas as pd
import cn_stock_mcp.providers.akshare_provider as akp
from cn_stock_mcp.main import main

def reject_network(*args, **kwargs):
    raise AssertionError("fixture must not reach a real provider")

socket.create_connection = socket.getaddrinfo = reject_network
socket.socket.connect = socket.socket.connect_ex = reject_network
spec = json.loads(sys.argv[1])

def row(day, close, volume, open_, high, low):
    return dict(date=day, open=open_, high=high, low=low, close=close, volume=volume)

start, last, after = "2026-05-06", "2026-05-07", "2026-05-08"
rows = [row(start, 10, 100, 9, 10, 8)]
rows += [row(last, value, spec["volume"], 10, 13, 8) for value in spec["closes"]]
if spec["after"]:
    rows.append(row(after, 12, 300, 11, 14, 9))

def tx(**kwargs):
    assert kwargs["symbol"] == "sh600519"
    return pd.DataFrame(rows)

def totals(**kwargs):
    return pd.DataFrame([
        dict(date=start, amount=1000), dict(date=last, amount=spec["volume"] * 10),
        dict(date=after, amount=3000),
    ])

def calendar():
    return pd.DataFrame({"trade_date": [start, last, after]})

def index(**kwargs):
    return pd.DataFrame([
        {"日期": start, "收盘": 100},
        {"日期": last, "收盘": 104},
        {"日期": after, "收盘": 105},
    ])

akp.ak.stock_zh_a_hist_tx = tx
akp.ak.stock_zh_a_hist_sina = akp.ak.stock_zh_a_daily = totals
akp.ak.calendar_trade_date_hist_sina = akp.ak.tool_trade_date_hist_sina = calendar
akp.ak.index_zh_hist_em = akp.ak.index_zh_a_hist = index
main(["--stdio"])
"""


@pytest.mark.parametrize(("closes", "mode", "after", "expected"), [
    ([9, 11], "day", False, None),
    ([11, 9], "day", False, None),
    ([9, 11], "range", False, None),
    ([11, 9], "range", False, None),
    ([9, 11], "day", True, None),
    ([11, 9], "day", True, None),
    ([11], "day", False, 10),
    ([11, 11], "day", False, 10),
    ([10], "day", False, 0),
])
def test_review_daily_session_evidence_stdio(tmp_path, closes, mode, after, expected):
    root = Path(__file__).resolve().parents[1]
    volume = 7 if closes == [11, 11] else 0
    env = {
        "PYTHONPATH": "" if os.environ.get("STOCK_TEST_USE_INSTALLED") == "1" else str(root / "src"),
        "CN_STOCK_MCP_CONFIG": str(tmp_path / "missing.json"),
        "AKSHARE_ENABLED": "true",
        "ZHITU_ENABLED": "false",
        "ENABLE_PROVIDER_FALLBACK": "false",
        "TOOL_PROFILE": "full",
    }
    launch = StdioServerParameters(
        command=sys.executable,
        args=["-c", _FIXTURE, json.dumps(dict(closes=closes, after=after, volume=volume))],
        cwd=str(tmp_path),
        env=env,
    )
    requested_end = "2026-05-08" if after else "2026-05-07"
    args = {"symbol": "600519.SH"}
    if mode == "range":
        args.update(start_date="2026-05-06", end_date=requested_end)
    else:
        args["trade_date"] = requested_end

    async def call():
        async with stdio_client(launch) as streams:
            async with ClientSession(*streams) as session:
                await session.initialize()
                return await session.call_tool("stock_review", args)

    result = anyio.run(call)
    assert not result.is_error, result.structured_content
    envelope = result.structured_content
    assert envelope == json.loads(result.content[0].text)
    data = envelope["data"]
    daily = data["windows"]["daily"]
    assert [row["time"] for row in daily] == ["2026-05-06", "2026-05-07"] + ([requested_end] if after else [])
    evidence = data["meta"]["history"]["daily"].get("session_conflicts", [])
    if expected is None:
        assert evidence == [{"session_date": "2026-05-07", "source_row_count": 2, "fields": ["close"]}]
        assert "冲突" in data["summary"]
        assert (daily[1]["open"], daily[1]["close"], daily[1]["volume"], daily[1]["turnover"]) == (10, None, 0, 0)
        assert data["stats"]["max_drawdown_pct"] is None
        if not after:
            assert data["stats"]["return_pct"] is None
            assert data["stats"]["relative_strength_pct"] is None
        if mode == "day":
            assert data["daily_change_percent"] is None
            assert data["daily_change"] is None
            if after:
                assert data["latest_bar"]["prev_close"] is None
                assert data["latest_bar"]["close"] == 12
                assert data["benchmark"]["comparison"]["stock_close_return_pct"] == 20
    else:
        assert not evidence
        assert data["daily_change_percent"] == expected
        assert data["latest_bar"]["close"] == closes[-1]
        assert data["latest_bar"]["volume"] == volume
    for period in ("weekly", "monthly"):
        assert data["windows"][period][-1]["volume"] == (400 if after else 100) + volume
        assert data["windows"][period][-1]["turnover"] == (4000 if after else 1000) + volume * 10


def test_review_does_not_cache_conflicts_and_limits_distinct_sessions(monkeypatch):
    from cn_stock_mcp.app.models.bar import Bar
    from cn_stock_mcp.app.services.cache_service import CacheService
    from cn_stock_mcp.app.services.provider_types import ProviderSelection
    from cn_stock_mcp.app.usecases.stock_review import StockReviewUseCase

    class Provider:
        calls = 0

        def get_daily_history_for_validation(self, **kwargs):
            self.calls += 1
            assert kwargs["limit"] == 2
            return [
                Bar(time="2026-05-06", close=9),
                Bar(time="2026-05-07", close=10, volume=0),
                Bar(time="2026-05-06T16:00:00+00:00", close=11 if self.calls == 1 else 10, volume=0),
            ]

    uc = StockReviewUseCase()
    uc.history_cache = CacheService()
    provider = Provider()
    monkeypatch.setattr(uc.router, "choose_provider", lambda **_: ProviderSelection(primary="akshare", fallback=[]))
    monkeypatch.setattr(uc.router, "get_provider", lambda _: provider)

    def fetch():
        return uc._fetch_history("600519.SH", "1d", end_date="2026-05-07", limit=2)

    first, meta = fetch()
    assert [bar.time for bar in first] == ["2026-05-06", "2026-05-07"]
    assert [bar.close for bar in first] == [9, None]
    assert meta["session_conflicts"] == [{"session_date": "2026-05-07", "source_row_count": 2, "fields": ["close"]}]
    corrected, meta = fetch()
    assert [bar.close for bar in corrected] == [9, 10]
    assert "session_conflicts" not in meta
    assert fetch() == (corrected, meta)
    assert provider.calls == 2


@pytest.mark.parametrize(("field", "contradiction"), [("high", 15), ("low", 7), ("volume", 2), ("turnover", 20)])
def test_aggregate_does_not_hide_field_conflict_between_distinct_sessions(field, contradiction):
    from cn_stock_mcp.app.models.bar import Bar
    from cn_stock_mcp.app.usecases.stock_review import StockReviewUseCase

    uc = StockReviewUseCase()
    later = Bar(time="2026-06-02", open=10, close=11, high=12, low=9, volume=0, turnover=0)
    first = Bar(time="2026-05-05", open=10, close=9, high=11, low=8, volume=3, turnover=30)
    second = first.model_copy(update={"time": "2026-05-06", "volume": 0, "turnover": 0})
    duplicate = second.model_copy(update={field: contradiction})
    rows, conflicts = uc._reconcile_daily_sessions([first, second, duplicate, later], 20)
    assert conflicts == [{"session_date": "2026-05-06", "source_row_count": 2, "fields": [field]}]
    dates = uc._conflict_dates({"session_conflicts": conflicts})
    assert rows[1].close == 9
    assert getattr(rows[1], field) is None
    for interval in ("1w", "1M"):
        earlier, unaffected = uc._aggregate_bars(rows, interval, dates)
        assert getattr(earlier, field) is None
        assert unaffected.time == later.time
        assert getattr(unaffected, field) == getattr(later, field)
        assert earlier.close == 9
        if field != "volume":
            assert earlier.volume == 3
    stat = {"high": uc._max_field, "low": uc._min_field,
            "volume": uc._avg_field, "turnover": uc._avg_field}[field]
    assert stat(rows, field, dates) is None
    assert stat([later], field, dates) == getattr(later, field)
