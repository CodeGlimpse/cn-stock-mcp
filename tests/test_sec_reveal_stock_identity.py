"""Keep an explicitly qualified security from aliasing an unrelated seat list."""

import re
from importlib import import_module
from types import SimpleNamespace

import pytest

from cn_stock_mcp.app.usecases.sec_reveal import SecRevealUseCase
from cn_stock_mcp.server.mcp_server import create_server


@pytest.fixture
def seats(monkeypatch, akshare_fixture_http):
    import akshare

    reads = []

    def get(url, *, params):
        assert url.endswith("/api/data/v1/get")
        report = params["reportName"]
        assert report in {"RPT_BILLBOARD_DAILYDETAILSBUY", "RPT_BILLBOARD_DAILYDETAILSSELL"}
        pattern = r"""\(TRADE_DATE='2030-01-02'\)\(SECURITY_CODE="([0-9]{6})"\)"""
        match = re.fullmatch(pattern, params["filter"])
        assert match is not None
        code = match.group(1)
        reads.append((report, code))

        # Both SDKs see provider-shaped rows; some versions parse SELL by
        # position. The SDK accepts only a numeric security code and drops
        # instrument identity after selecting the seat-list fields.
        row = {
            "SECURITY_CODE": code, "SECURITY_NAME_ABBR": "合成股票",
            "TRADE_DATE": "2030-01-02", "OPERATEDEPT_CODE": "fixture",
            "OPERATEDEPT_NAME": "合成席位", "EXPLANATION": "fixture only",
            "MOCK7": None, "MOCK8": None, "MOCK9": None, "MOCK10": None,
            "BUY": 100, "SELL": 100, "NET": 0, "MOCK14": None, "MOCK15": None,
            "MOCK16": None, "MOCK17": None, "TOTAL_BUYRIO": 0.1,
            "TOTAL_SELLRIO": 0.1, "MOCK19": None,
        }
        return SimpleNamespace(json=lambda: {"result": {"data": [row]}})

    akshare_fixture_http(import_module(akshare.stock_lhb_stock_detail_em.__module__), get=get)
    monkeypatch.setattr(SecRevealUseCase, "_shared_cache", None)
    server = create_server(profile_override="full")

    def call(symbol):
        return server.call_tool("sec_reveal", {
            "include": ["stock_seat_detail"], "symbol": symbol, "trade_date": "2030-01-02",
        })

    return call, reads


@pytest.mark.parametrize("symbol", ["000001.SH", "000001.sh", "600000.SZ", "830799.SH"])
def test_seats_reject_contradictory_qualified_exchange_before_sdk(seats, symbol):
    call, reads = seats
    result = call(symbol)
    assert not result["success"], result
    assert result["error"]["error_code"] == "INVALID_ARGUMENT"
    assert result["data"] is None
    assert reads == []


@pytest.mark.parametrize(("symbol", "code"), [
    ("000001", "000001"),
    ("000001.SZ", "000001"),
    ("000001.sz", "000001"),
    ("600000.SH", "600000"),
    ("113001.SH", "113001"),  # Exchange inferred only for known A-share families.
])
def test_seats_preserve_legacy_valid_forms_and_real_zero(seats, symbol, code):
    call, reads = seats
    result = call(symbol)
    assert result["success"], result
    assert reads == [("RPT_BILLBOARD_DAILYDETAILSBUY", code), ("RPT_BILLBOARD_DAILYDETAILSSELL", code)]
    assert [row["net_amount"] for row in result["data"]["stock_seat_buy"]] == [0]
    assert [row["net_amount"] for row in result["data"]["stock_seat_sell"]] == [0]


def test_seats_conflicting_exchange_cannot_hit_a_warm_stock_cache(seats):
    call, reads = seats
    good = call("000001.SZ")
    assert good["success"], good
    assert len(reads) == 2
    cached = call("000001")
    assert cached["success"] and cached["data"] == good["data"], cached
    assert len(reads) == 2
    wrong = call("000001.SH")
    assert not wrong["success"], wrong
    assert wrong["error"]["error_code"] == "INVALID_ARGUMENT"
    assert len(reads) == 2


@pytest.fixture
def institutions(monkeypatch, akshare_fixture_http):
    import akshare

    reads = []

    def table(headers, rows):
        return ("<table><thead><tr>" + "".join(f"<th>{h}</th>" for h in headers)
                + "</tr></thead><tbody>"
                + "".join("<tr>" + "".join(f"<td>{value}</td>" for value in row) + "</tr>" for row in rows)
                + "</tbody></table>")

    detail = table(
        ["股票代码", "股票名称", "交易日期", "机构席位买入额(万)", "机构席位卖出额(万)", "类型"],
        [("000001", "合成深市股票", "2030-01-02", 20, 20, "明细"),
         ("600000", "合成沪市股票", "2030-01-02", 30, 15, "明细")],
    )
    trace = table(
        ["股票代码", "股票名称", "当前价", "涨跌幅", "累积买入额(万元)", "买入次数", "累积卖出额(万元)", "卖出次数", "净额(万元)"],
        [("000001", "合成深市股票", 12, 1, 20, 1, 20, 1, 0),
         ("600000", "合成沪市股票", 13, 2, 30, 1, 15, 1, 15)],
    )

    def get(url, *, params):
        assert url.startswith("https://vip.stock.finance.sina.com.cn/")
        assert str(params["p"]) == "1"
        if "/jgmx/" in url:
            reads.append("institution_detail")
            return SimpleNamespace(text=detail)
        assert "/jgzz/" in url and params["last"] == "5"
        reads.append("institution_trace")
        return SimpleNamespace(text=trace)

    akshare_fixture_http(import_module(akshare.stock_lhb_jgmx_sina.__module__), get=get)
    monkeypatch.setattr(SecRevealUseCase, "_shared_cache", None)
    return create_server(profile_override="full"), reads


@pytest.fixture
def active_broker(akshare_fixture_http):
    import akshare

    reads = []

    def get(url, *, params):
        assert url.endswith("/api/data/v1/get")
        assert params["reportName"] == "RPT_OPERATEDEPT_ACTIVE"
        assert "SECURITY_CODE" not in params["filter"]
        reads.append(params["filter"])
        return SimpleNamespace(json=lambda: {"result": {"pages": 1, "data": [{
            "OPERATEDEPT_NAME": "合成营业部", "ONLIST_DATE": "2030-01-02",
            "BUYER_APPEAR_NUM": 0, "SELLER_APPEAR_NUM": 0,
            "TOTAL_BUYAMT": 100, "TOTAL_SELLAMT": 100, "TOTAL_NETAMT": 0,
            "unused_1": "", "OPERATEDEPT_CODE": "fixture", "SECURITY_NAME_ABBR": "合成股票",
            "unused_2": "", "unused_3": "",
        }]}})

    akshare_fixture_http(import_module(akshare.stock_lhb_hyyyb_em.__module__), get=get)
    return reads


@pytest.mark.parametrize("include", [
    ["institution_detail"], ["institution_trace"],
    ["institution_trace", "institution_detail"], ["active_broker", "institution_detail"],
])
def test_sec_reveal_rejects_wrong_instrument_before_any_section_fetch(institutions, active_broker, include):
    server, reads = institutions
    result = server.call_tool("sec_reveal", {
        "include": include, "symbol": "000001.SH", "trade_date": "2030-01-02",
    })
    assert not result["success"], result
    assert result["error"]["error_code"] == "INVALID_ARGUMENT"
    assert reads == active_broker == []


@pytest.mark.parametrize("symbol", ["000001", "000001.SZ", "000001.sz", None])
def test_sec_reveal_preserves_sina_institution_filters_and_zero(institutions, symbol):
    server, reads = institutions
    result = server.call_tool("sec_reveal", {
        "include": ["institution_detail", "institution_trace"], "symbol": symbol,
    })
    assert result["success"], result
    both = [("000001", 0), ("600000", 15)]
    for section, net_key, unfiltered in [
        ("institution_detail", "inst_net_amount", both),
        ("institution_trace", "net_amount", list(reversed(both))),
    ]:
        rows = result["data"][section]
        assert [(row["code"], row[net_key]) for row in rows] == ([("000001", 0)] if symbol else unfiltered)
    assert reads == ["institution_detail"] * 2 + ["institution_trace"] * 2


def test_sec_reveal_active_broker_alone_does_not_interpret_unused_symbol(monkeypatch, active_broker):
    monkeypatch.setattr(SecRevealUseCase, "_shared_cache", None)
    result = create_server(profile_override="full").call_tool("sec_reveal", {
        "include": ["active_broker"], "symbol": "000001.SH", "trade_date": "2030-01-02",
    })
    assert result["success"], result
    assert len(active_broker) == 2
    assert [row["net_amount"] for row in result["data"]["active_broker"]] == [0]
