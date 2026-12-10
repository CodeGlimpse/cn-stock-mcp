"""Exercise daily history dates through real AKShare CSV/JSONP and MCP."""
from importlib import import_module
from io import BytesIO
import json
from types import SimpleNamespace

import pytest

from cn_stock_mcp.server.mcp_server import create_server


@pytest.fixture(params=["qvix", "futures_hist"])
def call_history(request, akshare_fixture_http, akshare_fixture_csv):
    akshare = pytest.importorskip("akshare")
    section = request.param
    rows = []

    if section == "qvix":
        sdk_module = import_module(akshare.index_option_50etf_qvix.__module__)
        load_daily = getattr(sdk_module, "__get_optbbs_daily")
        load_daily.cache_clear()

        def fixture_get_buffer(url):
            assert url.endswith("/d/csv/d/k.csv")
            csv = "日期,开盘,最高,最低,收盘\n" + "".join(
                f"{day},10,40,0,{close}\n" for day, close in rows
            )
            return BytesIO(csv.encode("gbk"))

        akshare_fixture_csv(sdk_module, fixture_get_buffer)
    else:
        sdk_module = import_module(akshare.futures_zh_daily_sina.__module__)

        def fixture_get(url, *, params):
            assert url.endswith("/InnerFuturesNewService.getDailyKLine")
            assert params["symbol"] == "TA0"
            records = [
                {"d": day, "o": 10, "h": 40, "l": 0, "c": close, "v": 2, "p": 4, "s": 6}
                for day, close in rows
            ]
            return SimpleNamespace(text="var fixture=(" + json.dumps(records) + ");")

        akshare_fixture_http(sdk_module, get=fixture_get)

    server = create_server(profile_override="full")

    def call(fixture, history_n=1):
        rows[:] = fixture
        if section == "qvix":
            load_daily.cache_clear()
        result = server.call_tool("derivatives_data", {
            "include": [section], "futures_symbol": "TA0", "qvix_underlying": "50etf",
            "history_n": history_n,
        })
        assert result["success"], result
        return section, result["data"]

    yield call

    if section == "qvix":
        load_daily.cache_clear()


def test_daily_history_limits_to_newest_verified_dates(call_history):
    section, result = call_history([
        ("2026-12-02", 33),
        ("2026-12-01", 23),
        ("2026-11-30", 11),
        ("2026-13-03", 93),
        ("2026-12-03 not a date", 94),
    ], history_n=2)
    assert result["section_status"] == {section: "ok"}
    assert result[f"{section}_count"] == 2
    assert [(x["date"], x["close"]) for x in result[section]] == [("2026-12-01", 23), ("2026-12-02", 33)]
    assert result["summary"] == ("QVIX33.00" if section == "qvix" else "最新收盘33.0")


def test_daily_history_contains_no_observation_if_all_dates_invalid(call_history):
    section, result = call_history([("2026-13-03", 93)])
    assert result["section_status"] == {section: "empty"}
    assert result[section] == [] and result[f"{section}_count"] == 0
    assert result["summary"] == "衍生品数据暂无"
    assert not result["partial_failure"] and not result["errors"]


def test_latest_dated_missing_close_does_not_borrow_older_close(call_history):
    section, result = call_history([("2026-12-02", ""), ("2026-12-01", 23)])
    latest, = result[section]
    assert latest["date"] == "2026-12-02" and latest["close"] is None
    assert result["section_status"] == {section: "ok"}
    assert result["summary"] == "衍生品数据暂无"


def test_latest_verified_observed_zero_is_preserved(call_history):
    section, result = call_history([("2026-12-01", 23), ("2026-12-02", 0)])
    latest, = result[section]
    assert latest["date"] == "2026-12-02" and latest["close"] == 0
    assert result["summary"] == ("QVIX0.00" if section == "qvix" else "最新收盘0.0")


@pytest.mark.parametrize(
    ("latest", "expected_kind"),
    [
        ([11, 33], "conflict"), ([33, 11], "conflict"),
        ([0, ""], "zero"), ([0, 0], "zero"), (["", ""], "missing"),
    ],
    ids=["conflict", "reversed", "zero-and-blank", "agree-zero", "missing-latest"],
)
def test_latest_day_close_evidence_precedes_output_limit(call_history, latest, expected_kind):
    older = ("2026-12-01", 23)
    first, last = [("2026-12-02", close) for close in latest]
    expected_rows = [older, *[(day, None if close == "" else close) for day, close in (first, last)]]
    for history_n in (1, 3):
        section, result = call_history([first, older, last], history_n=history_n)
        assert result["section_status"] == {section: "ok"}
        assert not result["partial_failure"] and not result["errors"]
        assert result[f"{section}_count"] == len(result[section]) == history_n
        assert [(row["date"], row["close"]) for row in result[section]] == expected_rows[-history_n:]
        if expected_kind == "conflict":
            label = "QVIX收盘" if section == "qvix" else "最新收盘"
            assert result["summary"] == f"{label}（2026-12-02）同日记录冲突，未采用"
        elif expected_kind == "zero":
            assert result["summary"] == ("QVIX0.00" if section == "qvix" else "最新收盘0.0")
        else:
            assert result["summary"] == "衍生品数据暂无"
