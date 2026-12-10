from types import SimpleNamespace

import pytest

from cn_stock_mcp.providers.akshare_provider import AKShareProvider


@pytest.mark.parametrize("endpoint", ["fund_exchange_nav_hist_em", "fund_etf_fund_info_em"])
def test_etf_nav_accepts_akshare_endpoint_names(monkeypatch, endpoint):
    rows = [{"净值日期": "2026-05-06", "单位净值": 1.0}]
    calls = []

    def fetch(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(to_dict=lambda **kw: rows)

    p = AKShareProvider()
    monkeypatch.setattr(p, "_require_ak", lambda: SimpleNamespace(**{endpoint: fetch}))
    assert p.get_etf_nav("159919", "20260501", "20260507") == rows
    assert calls == [{"fund": "159919", "start_date": "20260501", "end_date": "20260507"}]


@pytest.mark.parametrize("history_n", [1, 2])
def test_etf_nav_summary_keeps_dated_evidence_when_latest_unit_nav_is_missing(
    akshare_fixture_http, history_n
):
    from importlib import import_module
    import akshare

    from cn_stock_mcp.infra.json_utils import to_json_safe
    from cn_stock_mcp.server.mcp_server import create_server

    fn = getattr(akshare, "fund_exchange_nav_hist_em", None) or akshare.fund_etf_fund_info_em
    sdk = import_module(fn.__module__)
    rows = [
        {"FSRQ": "2030-02-03", "DWJZ": None, "LJJZ": "1.40", "JZZZL": "0",
         "SGZT": "开放申购", "SHZT": "开放赎回"},
        {"FSRQ": "2030-02-02", "DWJZ": "1.20", "LJJZ": "1.38", "JZZZL": "0.01",
         "SGZT": "开放申购", "SHZT": "开放赎回"},
    ]

    def fixture_get(url, *, params, headers):
        assert url.startswith("https://api.fund.eastmoney.com/") and params["fundCode"] == "159919"
        return SimpleNamespace(json=lambda: {"TotalCount": 2, "Data": {"LSJZList": rows}})

    akshare_fixture_http(sdk, get=fixture_get)
    result = to_json_safe(create_server(profile_override="full").call_tool(
        "etf_snapshot", {"symbol": "159919.SZ", "include": ["nav"], "history_n": history_n},
    ))
    assert result["success"], result["error"]
    data = result["data"]
    assert data["section_status"] == {"nav": "ok"} and not data["partial_failure"]
    assert data["nav_count"] == history_n
    assert [(r["date"], r["nav"], r["daily_growth"]) for r in data["nav"]] == [
        ("2030-02-02", 1.2, 0.01), ("2030-02-03", None, 0),
    ][-history_n:]
    assert "最新记录（2030-02-03）单位净值未提供" in data["summary"]
    assert "日增长0.00%" in data["summary"]
    assert "最新净值1.2000" not in data["summary"]
    assert ("返回记录中最近的已知单位净值1.2000（2030-02-02）" in data["summary"]) == (history_n == 2)


@pytest.mark.parametrize(
    ("latest", "expected_summary", "older_fallback"),
    [
        (
            [(1.01, -0.5), (1.27, 0.7)],
            "最新记录（2030-02-03）单位净值同日记录冲突，未采用，日增长率同日记录冲突，未采用", False,
        ),
        (
            [(1.27, 0.7), (1.01, -0.5)],
            "最新记录（2030-02-03）单位净值同日记录冲突，未采用，日增长率同日记录冲突，未采用", False,
        ),
        ([(0, 0), (None, None)], "最新净值0.0000（2030-02-03），日增长0.00%", False),
        ([(0, -0.5), (0, 0.7)], "最新净值0.0000（2030-02-03），日增长率同日记录冲突，未采用", False),
        (
            [(1.01, 0), (1.27, 0)],
            "最新记录（2030-02-03）单位净值同日记录冲突，未采用，日增长0.00%", False,
        ),
        ([(None, 0), (None, 0)], "最新记录（2030-02-03）单位净值未提供，日增长0.00%", True),
    ],
    ids=["conflict", "reverse", "zero-plus-blank", "growth-conflict-only", "nav-conflict-only", "missing-nav"],
)
def test_etf_nav_summary_reconciles_latest_day_before_history_limit(
    akshare_fixture_http, latest, expected_summary, older_fallback,
):
    from importlib import import_module
    import akshare

    from cn_stock_mcp.infra.json_utils import to_json_safe
    from cn_stock_mcp.server.mcp_server import create_server

    fn = getattr(akshare, "fund_exchange_nav_hist_em", None) or akshare.fund_etf_fund_info_em
    sdk = import_module(fn.__module__)
    older = ("2030-02-02", 1.2, 0.01)
    day = "2030-02-03"
    first, last = [(day, *entry) for entry in latest]
    source_rows = [
        {"FSRQ": d, "DWJZ": nav, "JZZZL": growth, "LJJZ": 2.30,
         "SGZT": "开放申购", "SHZT": "开放赎回"}
        for d, nav, growth in (first, older, last)
    ]

    def fixture_get(url, *, params, headers):
        assert url.startswith("https://api.fund.eastmoney.com/") and params["fundCode"] == "159919"
        return SimpleNamespace(json=lambda: {"TotalCount": len(source_rows), "Data": {"LSJZList": source_rows}})

    akshare_fixture_http(sdk, get=fixture_get)
    server = create_server(profile_override="full")
    for history_n in (1, 3):
        result = to_json_safe(server.call_tool(
            "etf_snapshot", {"symbol": "159919.SZ", "include": ["nav"], "history_n": history_n},
        ))
        assert result["success"], result["error"]
        data = result["data"]
        assert data["section_status"] == {"nav": "ok"} and not data["partial_failure"]
        assert data["nav_count"] == len(data["nav"]) == history_n
        assert [(r["date"], r["nav"], r["daily_growth"]) for r in data["nav"]] == [
            older, first, last,
        ][-history_n:]
        summary = expected_summary
        if older_fallback and history_n == 3:
            summary += "，返回记录中最近的已知单位净值1.2000（2030-02-02）"
        assert data["summary"] == summary
