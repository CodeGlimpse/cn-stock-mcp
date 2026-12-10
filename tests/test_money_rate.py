"""Tests for money_rate usecase with mocked provider."""
from unittest.mock import MagicMock, patch

import pytest

from cn_stock_mcp.app.usecases.money_rate import MoneyRateUseCase
from cn_stock_mcp.server.schemas import MoneyRateRequest


def _make_shibor_rows():
    return [
        {
            "日期": "2026-05-12",
            "O/N-定价": 1.255, "O/N-涨跌幅": 3.4,
            "1W-定价": 1.308, "1W-涨跌幅": -3.2,
            "2W-定价": 1.343, "2W-涨跌幅": -1.2,
            "1M-定价": 1.394, "1M-涨跌幅": -0.1,
            "3M-定价": 1.412, "3M-涨跌幅": -0.2,
            "6M-定价": 1.438, "6M-涨跌幅": -0.3,
            "9M-定价": 1.457, "9M-涨跌幅": 0.0,
            "1Y-定价": 1.469, "1Y-涨跌幅": 0.0,
        },
        {
            "日期": "2026-05-13",
            "O/N-定价": 1.267, "O/N-涨跌幅": 1.2,
            "1W-定价": 1.299, "1W-涨跌幅": -0.9,
            "2W-定价": 1.338, "2W-涨跌幅": -0.5,
            "1M-定价": 1.391, "1M-涨跌幅": -0.3,
            "3M-定价": 1.409, "3M-涨跌幅": -0.3,
            "6M-定价": 1.436, "6M-涨跌幅": -0.2,
            "9M-定价": 1.456, "9M-涨跌幅": -0.1,
            "1Y-定价": 1.468, "1Y-涨跌幅": -0.1,
        },
    ]


def _make_interbank_rows():
    return [
        {"报告日": "2026-05-12", "利率": 1.255, "涨跌": 3.4},
        {"报告日": "2026-05-13", "利率": 1.267, "涨跌": 1.2},
    ]


def _make_repo_rows():
    return [
        {"date": "2026-05-12", "FR001": 1.3, "FR007": 1.36, "FR014": 1.37, "FDR001": 1.26, "FDR007": 1.30, "FDR014": 1.33},
        {"date": "2026-05-13", "FR001": 1.3, "FR007": 1.35, "FR014": 1.36, "FDR001": 1.27, "FDR007": 1.29, "FDR014": 1.31},
    ]


def test_money_rate_shibor():
    uc = MoneyRateUseCase()
    mock_provider = MagicMock()
    mock_provider.get_shibor_all.return_value = _make_shibor_rows()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = MoneyRateRequest(include=["shibor"], shibor_days=10)
        result = uc.execute(req)
    assert result["shibor_count"] == 2
    latest = result["shibor"][-1]
    assert latest["overnight"] == 1.267
    assert latest["week_1"] == 1.299
    assert latest["year_1"] == 1.468


def test_money_rate_interbank():
    uc = MoneyRateUseCase()
    mock_provider = MagicMock()
    mock_provider.get_interbank_rate.return_value = _make_interbank_rows()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = MoneyRateRequest(include=["interbank"], interbank_indicator="隔夜")
        result = uc.execute(req)
    assert result["interbank_count"] == 2
    latest = result["interbank"][-1]
    assert latest["rate"] == 1.267
    assert latest["change"] == 1.2


def test_money_rate_repo_latest():
    uc = MoneyRateUseCase()
    mock_provider = MagicMock()
    mock_provider.get_repo_rate_latest.return_value = _make_repo_rows()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = MoneyRateRequest(include=["repo"], repo_mode="latest")
        result = uc.execute(req)
    assert result["repo_count"] == 2
    latest = result["repo"][-1]
    assert latest["FR007"] == 1.35
    assert latest["FDR007"] == 1.29


def test_money_rate_repo_hist():
    uc = MoneyRateUseCase()
    mock_provider = MagicMock()
    mock_provider.get_repo_rate_hist.return_value = _make_repo_rows()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = MoneyRateRequest(include=["repo"], repo_mode="hist", start_date="2026-05-01", end_date="2026-05-13")
        result = uc.execute(req)
    assert result["repo_count"] == 2
    mock_provider.get_repo_rate_hist.assert_called_once_with(start_date="2026-05-01", end_date="2026-05-13")


def test_money_rate_repo_hist_requires_start_date():
    from pydantic import ValidationError
    try:
        MoneyRateRequest(include=["repo"], repo_mode="hist")
        assert False, "Should have raised ValidationError"
    except ValidationError as e:
        assert "start_date" in str(e)


def test_money_rate_summary():
    uc = MoneyRateUseCase()
    mock_provider = MagicMock()
    mock_provider.get_shibor_all.return_value = _make_shibor_rows()
    mock_provider.get_repo_rate_latest.return_value = _make_repo_rows()
    with patch.object(uc.router, "get_provider", return_value=mock_provider):
        req = MoneyRateRequest(include=["shibor", "repo"])
        result = uc.execute(req)
    assert "SHIBOR" in result["summary"]
    assert "FR007" in result["summary"]


def test_money_rate_accepts_renamed_akshare_endpoints(monkeypatch):
    from types import SimpleNamespace
    from cn_stock_mcp.providers.akshare_provider import AKShareProvider

    calls = []
    def endpoint(name, row):
        def fetch(**kwargs):
            calls.append((name, kwargs))
            return SimpleNamespace(to_dict=lambda *, orient: [row])
        return fetch

    endpoints = SimpleNamespace(
        interest_rate_shibor_js=endpoint("shibor", {"日期": "2026-10-16", "O/N-定价": 1.2}),
        interest_rate_interbank_em=endpoint("interbank", {"报告日": "2026-10-16", "利率": 1.3}),
        interest_rate_repo_query_cm=endpoint("repo", {"date": "2026-10-16", "FR007": 1.4}),
        interest_rate_repo_hist_cm=endpoint("history", {"date": "2026-10-16", "FDR007": 1.5}),
    )
    monkeypatch.setattr(AKShareProvider, "_require_ak", lambda self: endpoints)
    uc = MoneyRateUseCase()
    data = uc.execute(MoneyRateRequest(include=["shibor", "interbank", "repo"], interbank_indicator="1周"))
    assert (data["shibor"][0]["overnight"], data["interbank"][0]["rate"], data["repo"][0]["FR007"]) == (1.2, 1.3, 1.4)
    assert calls == [("shibor", {}), ("interbank", {
        "market": "上海银行同业拆借市场", "symbol": "Shibor人民币", "indicator": "1周",
    }), ("repo", {"symbol": "回购定盘利率"})]
    data = uc.execute(MoneyRateRequest(include=["repo"], repo_mode="hist",
                                       start_date="2026-10-01", end_date="2026-10-20"))
    assert data["repo"][0]["FDR007"] == 1.5
    assert calls[-1] == ("history", {"start_date": "20261001", "end_date": "20261020"})


def test_money_rate_repo_hist_without_end_uses_bounded_window(monkeypatch):
    from datetime import datetime
    from cn_stock_mcp.app.usecases import money_rate

    monkeypatch.setattr(money_rate, "as_shanghai_time",
                        lambda: datetime.fromisoformat("2027-01-08T00:30:00+08:00"), raising=False)
    uc = MoneyRateUseCase()
    provider = MagicMock()
    provider.get_repo_rate_hist.return_value = []
    monkeypatch.setattr(uc.router, "get_provider", lambda _: provider)

    for start, end in [("20250101", "20250128"), ("2027-01-04", "20270108")]:
        uc.execute(MoneyRateRequest(include=["repo"], repo_mode="hist", start_date=start))
        assert provider.get_repo_rate_hist.call_args.kwargs == {"start_date": start, "end_date": end}


def test_money_rate_repo_hist_rejects_invalid_or_reversed_dates():
    import pytest
    from pydantic import ValidationError

    for start, end in [("2027-02-29", None), ("2027-01-10", "20270109"), ("not-a-date", None)]:
        with pytest.raises(ValidationError):
            MoneyRateRequest(include=["repo"], repo_mode="hist", start_date=start, end_date=end)


@pytest.mark.parametrize(
    "raw, expected",
    [
        pytest.param(float("nan"), None, id="nan"),
        pytest.param("Infinity", None, id="positive-infinity"),
        pytest.param(float("-inf"), None, id="negative-infinity"),
        pytest.param("--", None, id="unparseable"),
        pytest.param(None, None, id="missing"),
        pytest.param("0", 0.0, id="measured-zero"),
        pytest.param("0.625", 0.625, id="measured-positive"),
        pytest.param(-0.125, -0.125, id="measured-negative"),
    ],
)
def test_money_rate_headlines_use_finite_observations_only(raw, expected):
    from cn_stock_mcp.providers.adapters.akshare_money_rate_adapters import (
        adapt_interbank_row,
        adapt_repo_row,
        adapt_shibor_row,
        build_money_rate_summary_text,
    )

    obs_date = "2025-01-03"
    shibor = adapt_shibor_row({"日期": obs_date, "O/N-定价": raw, "O/N-涨跌幅": raw})
    interbank = adapt_interbank_row({"报告日": obs_date, "利率": raw, "涨跌": raw})
    repo = adapt_repo_row({"date": obs_date, "FR007": raw, "FDR007": 0.6})
    assert shibor.date == interbank.date == repo.date == obs_date
    assert repo.FDR007 == 0.6
    summary = build_money_rate_summary_text([shibor], [interbank], [repo])
    if expected is None:
        assert summary == "SHIBOR曲线 1 日；回购利率 1 日"
    else:
        assert summary == f"SHIBOR O/N {expected}%；SHIBOR曲线 1 日；拆借利率 {expected}%；FR007 {expected}%；回购利率 1 日"
    assert shibor.overnight == shibor.overnight_change == interbank.rate == interbank.change == repo.FR007 == expected


@pytest.mark.parametrize("repo_mode", ["latest", "hist"])
@pytest.mark.parametrize("observed", [True, False])
def test_money_rate_limits_and_headlines_require_dated_observations(
    monkeypatch, akshare_fixture_http, akshare_fixture_csv, repo_mode, observed
):
    from importlib import import_module
    from io import BytesIO
    from types import SimpleNamespace

    import akshare

    from cn_stock_mcp.server.mcp_server import create_server

    def sdk(modern, legacy):
        function = getattr(akshare, modern, None) or getattr(akshare, legacy)
        return import_module(function.__module__)

    def response(payload):
        return SimpleNamespace(json=lambda: payload)

    def quotes(rate):
        return {k: [rate, 0] for k in ("O/N", "1W", "2W", "1M", "3M", "6M", "9M", "1Y")}

    def interbank_row(day, rate):
        return {
            "REPORT_DATE": day, "REPORT_PERIOD": "隔夜", "IR_RATE": rate, "CHANGE_RATE": 0,
            "INDICATOR_ID": "001", "LATEST_RECORD": 0, "MARKET": "合成",
            "MARKET_CODE": "001", "CURRENCY": "CNY", "CURRENCY_CODE": "CNY",
        }

    def repo_row(day, rate):
        return {"frValueMap": {"date": day, "FR001": 1.3, "FR007": rate, "FR014": 1.4,
                               "FDR001": 1.1, "FDR007": 1.2, "FDR014": 1.3}}

    stored_shibor = {"zz-invalid": quotes(9)}
    interbank_data = [interbank_row(None, 8)]
    # Each selected source contributes a different invalid date value and valid rate.
    repo_csv = ["not-a-date,1.3,7,1.4"]
    repo_history = [repo_row("not-a-date", 7)]
    if observed:
        stored_shibor.update({"2030-01-02": quotes(0), "2030-01-01": quotes(1.2)})
        interbank_data.extend([interbank_row("2030-01-02", -0.25), interbank_row("2030-01-01", 1.2)])
        repo_csv += ["2030-01-02,1.3,1.35,1.4", "2030-01-01,1.3,1.2,1.4"]
        repo_history += [repo_row("2030-01-02", 0), repo_row("2030-01-01", 1.2)]
    akshare_fixture_http(
        sdk("interest_rate_shibor_js", "macro_china_shibor_all"),
        get=lambda **_kwargs: response({"values": stored_shibor}),
    )
    interbank_module = sdk("interest_rate_interbank_em", "rate_interbank")
    akshare_fixture_http(
        interbank_module,
        get=lambda *_args, **_kwargs: response({"result": {"pages": 1, "data": interbank_data}}),
    )
    monkeypatch.setattr(interbank_module, "get_tqdm", lambda: (lambda rows, **_kwargs: rows))
    if repo_mode == "latest":
        akshare_fixture_csv(
            sdk("interest_rate_repo_query_cm", "repo_rate_query"),
            lambda _url: BytesIO(("\n".join(repo_csv) + "\n").encode()),
        )
    else:
        akshare_fixture_http(
            sdk("interest_rate_repo_hist_cm", "repo_rate_hist"),
            post=lambda *_args, **_kwargs: response({"records": repo_history}),
        )
    request = {"include": ["shibor", "interbank", "repo"], "shibor_days": 1,
               "interbank_days": 1, "repo_mode": repo_mode}
    if repo_mode == "hist":
        request.update(start_date="2030-01-01", end_date="2030-01-02")
    result = create_server(profile_override="full").call_tool("money_rate", request)
    assert result["success"], result["error"]
    data = result["data"]
    if not observed:
        assert [data[k] for k in ("shibor", "interbank", "repo")] == [[], [], []]
        assert data["shibor_count"] == data["interbank_count"] == data["repo_count"] == 0
        assert data["summary"] == "无货币市场利率数据"
        return
    assert data["shibor_count"] == data["interbank_count"] == 1
    assert data["repo_count"] == 2
    assert [(r["date"], r["overnight"]) for r in data["shibor"]] == [("2030-01-02", 0)]
    assert [(r["date"], r["rate"]) for r in data["interbank"]] == [("2030-01-02", -0.25)]
    expected_repo = 1.35 if repo_mode == "latest" else 0.0
    assert [(r["date"], r["FR007"]) for r in data["repo"]] == [
        ("2030-01-01", 1.2), ("2030-01-02", expected_repo),
    ]
    assert data["summary"] == (
        f"SHIBOR O/N 0.0%；SHIBOR曲线 1 日；拆借利率 -0.25%；FR007 {expected_repo}%；回购利率 2 日"
    )


@pytest.mark.parametrize(
    ("start_date", "end_date", "sdk_range", "raw_rates", "expected_rates", "expected_summary"),
    [
        (
            "20260506", "2026-05-08", ("2026-05-06", "2026-05-08"),
            [("2026-05-09", 9.25), ("2026-05-05", 8.5), ("2026-05-08", 0),
             ("2026-05-07", None), ("2026-05-06", 1.35), ("not-a-date", 7)],
            [("2026-05-06", 1.35), ("2026-05-07", None), ("2026-05-08", 0)],
            "FR007 0.0%；回购利率 3 日",
        ),
        (
            "2026-05-10", "20260510", ("2026-05-10", "2026-05-10"),
            [("2026-05-09", 9.25), ("2026-05-11", 8.5)], [],
            "无货币市场利率数据",
        ),
        (
            "20260501", None, ("2026-05-01", "2026-05-28"),
            [("2026-05-29", 9.25), ("2026-05-28", 0)], [("2026-05-28", 0)],
            "FR007 0.0%；回购利率 1 日",
        ),
    ],
    ids=["inclusive-explicit", "all-outside", "implicit-bounded-end"],
)
def test_money_rate_historical_repo_scope_is_checked_on_sdk_rows(
    monkeypatch, akshare_fixture_http, start_date, end_date, sdk_range,
    raw_rates, expected_rates, expected_summary,
):
    from datetime import datetime
    from importlib import import_module
    from types import SimpleNamespace

    import akshare

    from cn_stock_mcp.app.usecases import money_rate
    from cn_stock_mcp.server.mcp_server import create_server

    monkeypatch.setattr(money_rate, "as_shanghai_time", lambda: datetime(2026, 5, 30, 12))
    endpoint = getattr(akshare, "interest_rate_repo_hist_cm", None) or akshare.repo_rate_hist
    module = import_module(endpoint.__module__)
    calls = []

    def post(_url, *, params, headers):
        calls.append((params["startDate"], params["endDate"]))
        return SimpleNamespace(json=lambda: {
            "records": [
                {"frValueMap": {"date": day, "FR001": 1.3, "FR007": rate, "FR014": 1.4,
                                "FDR001": 1.1, "FDR007": 0, "FDR014": 1.3}}
                for day, rate in raw_rates
            ]
        })

    akshare_fixture_http(module, post=post)
    response = create_server(profile_override="full").call_tool(
        "money_rate",
        {"include": ["repo"], "repo_mode": "hist", "start_date": start_date, "end_date": end_date},
    )
    assert calls == [sdk_range]
    assert response["success"], response["error"]
    data = response["data"]
    assert [(row["date"], row["FR007"]) for row in data["repo"]] == expected_rates
    assert all(row["FDR007"] == 0 for row in data["repo"])
    assert data["repo_count"] == len(expected_rates)
    assert data["summary"] == expected_summary


@pytest.mark.parametrize("mode", ["latest", "hist"])
@pytest.mark.parametrize(
    ("older", "latest_rates", "expected_summary"),
    [
        (True, [0, 9.25], "FR007（2026-05-08）同日记录冲突；回购利率 2 日"),
        (True, [9.25, 0], "FR007（2026-05-08）同日记录冲突；回购利率 2 日"),
        (True, [0, 0], "FR007 0.0%；回购利率 2 日"),
        (True, [0, None], "FR007 0.0%；回购利率 2 日"),
        (False, [0, None], "FR007 0.0%；回购利率 1 日"),
        (True, [None, None], "回购利率 2 日"),
    ],
    ids=["conflict", "reversed-conflict", "agree-zero", "zero-with-missing", "one-day", "missing-latest"],
)
def test_money_rate_repo_summary_uses_distinct_days_and_agreement(
    akshare_fixture_http, akshare_fixture_csv, mode, older, latest_rates, expected_summary,
):
    from importlib import import_module
    from io import BytesIO
    from types import SimpleNamespace

    import akshare

    from cn_stock_mcp.server.mcp_server import create_server

    first, last = latest_rates
    rows = [("2026-05-08", first)]
    if older:
        rows.append(("2026-05-07", 1.35))
    rows.append(("2026-05-08", last))
    args = {"include": ["repo"], "repo_mode": mode}

    if mode == "latest":
        endpoint = getattr(akshare, "interest_rate_repo_query_cm", None) or akshare.repo_rate_query
        # '-' is a provider placeholder, not a value; AKShare parses it to NaN.
        content = "\n".join(f"{day},1.3,{rate if rate is not None else '-'},1.4" for day, rate in rows)
        akshare_fixture_csv(import_module(endpoint.__module__), lambda _url: BytesIO(content.encode()))
    else:
        endpoint = getattr(akshare, "interest_rate_repo_hist_cm", None) or akshare.repo_rate_hist
        raw_rows = [
            {"frValueMap": {"date": day, "FR001": 1.3, "FR007": rate, "FR014": 1.4,
                            "FDR001": 1.1, "FDR007": 0, "FDR014": 1.3}}
            for day, rate in rows
        ]
        akshare_fixture_http(
            import_module(endpoint.__module__),
            post=lambda _url, **_kwargs: SimpleNamespace(json=lambda: {"records": raw_rows}),
        )
        args.update(start_date="2026-05-07", end_date="2026-05-08")

    response = create_server(profile_override="full").call_tool("money_rate", args)
    assert response["success"], response["error"]
    data = response["data"]
    assert data["repo_count"] == len(rows)
    assert [(row["date"], row["FR007"]) for row in data["repo"]] == sorted(rows, key=lambda row: row[0])
    assert data["summary"] == expected_summary
