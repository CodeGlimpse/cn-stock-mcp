"""ETF quote fan-out uses the real Sina parsers in both supported SDKs."""
from importlib import import_module
from types import SimpleNamespace
from urllib.parse import urlparse

import pytest
from requests.exceptions import ProxyError, ReadTimeout

from cn_stock_mcp.app.usecases.stock_warrant import StockWarrantUseCase
from cn_stock_mcp.server.mcp_server import create_server


@pytest.fixture
def option_wire(monkeypatch, akshare_fixture_http):
    import akshare

    quote = getattr(akshare, "option_sse_realtime_sina", None) or akshare.option_sse_spot_price_sina
    module = import_module(quote.__module__)
    assert module.__name__ == akshare.option_sse_list_sina.__module__ == akshare.option_sse_codes_sina.__module__

    def setup(*, mode, etf_type=None):
        monkeypatch.setattr(StockWarrantUseCase, "_shared_cache", None)
        names = {None: ("50ETF", "510050"), "300ETF期权": ("300ETF", "510300")}
        cate, underlying = names.get(etf_type, names[None])
        reads = []

        def get(url, **kwargs):
            parsed = urlparse(url)
            if parsed.netloc == "stock.finance.sina.com.cn":
                assert parsed.path.endswith("StockOptionService.getStockName")
                assert kwargs["params"] == {"exchange": "null", "cate": cate}
                return SimpleNamespace(json=lambda: {"result": {"data": {"contractMonth": ["", "2026-12"]}}})
            assert parsed.netloc == "hq.sinajs.cn"
            key = parsed.path.split("=", 1)[1]
            if key == f"OP_UP_{underlying}2612":
                return SimpleNamespace(text=f'var hq_str_{key}="CON_OP_99000001,CON_OP_99000003,";')
            if key == f"OP_DOWN_{underlying}2612":
                return SimpleNamespace(text=f'var hq_str_{key}="CON_OP_99000002,CON_OP_99000004,";')

            assert key.startswith("CON_OP_9900000")
            index = int(key[-1])
            reads.append(index)
            if mode == "first_timeout" or (mode in {"late", "terms_only"} and index == 2):
                raise ReadTimeout("opaque transport diagnostic")
            if mode == "later" and index == 3:
                raise ReadTimeout("opaque transport diagnostic")
            if mode == "programming_error" and index == 2:
                raise ValueError("opaque programming diagnostic")
            if mode == "proxy_error" and index == 2:
                raise ProxyError("opaque configuration diagnostic")
            if mode == "terms_only" and index == 1:
                return SimpleNamespace(text=f'var hq_str_{key}=",,,,,,,2.5";')
            prices = {1: "0", 2: "0.25", 3: "0.375", 4: "0.45"}
            return SimpleNamespace(text=f'var hq_str_{key}="1,0.1,{prices[index]},0.2,0,1,0,2.5";')

        akshare_fixture_http(module, get=get)
        server = create_server(profile_override="full")
        req = {"etf_type": etf_type} if etf_type is not None else {}
        return server, req, reads

    return setup


@pytest.mark.parametrize("etf_type", [None, "300ETF期权"])
def test_late_transport_failure_preserves_prior_zero_without_cache_or_extra_requests(option_wire, etf_type):
    server, req, reads = option_wire(mode="late", etf_type=etf_type)
    for _ in range(2):
        result = server.call_tool("stock_warrant", req)
        assert result["success"], result["error"]
        data = result["data"]
        assert data["section_status"] == {"etf_option": "partial"} and data["partial_failure"]
        assert [(r["symbol"], r["latest_price"]) for r in data["etf_option"]] == [("99000001", 0)]
        assert data["etf_quote_coverage"] == {
            "attempted": 2, "observed_quotes": 1, "failed_attempts": 1, "unobserved_attempts": 0, "not_attempted": 2,
        }
        assert data["errors"][0]["error_code"] == "PROVIDER_UNAVAILABLE" and data["errors"][0]["retryable"]
        assert "传输中断" in data["summary"] and "opaque" not in str(result)
    assert reads == [1, 2, 1, 2]


def test_partial_coverage_is_measured_before_top_n(option_wire):
    server, req, reads = option_wire(mode="later")
    result = server.call_tool("stock_warrant", {**req, "top_n": 1})
    assert result["success"], result["error"]
    data = result["data"]
    assert data["etf_option_count"] == 1
    assert data["etf_quote_coverage"] == {
        "attempted": 3, "observed_quotes": 2, "failed_attempts": 1, "unobserved_attempts": 0, "not_attempted": 1,
    }
    assert reads == [1, 2, 3]


@pytest.mark.parametrize(("mode", "expected_reads"), [
    ("first_timeout", [1]), ("terms_only", [1, 2]),
    ("programming_error", [1, 2]), ("proxy_error", [1, 2]),
])
def test_no_partial_without_quote_evidence_or_for_nontransient_errors(option_wire, mode, expected_reads):
    server, req, reads = option_wire(mode=mode)
    result = server.call_tool("stock_warrant", req)
    assert not result["success"] and result["error"]["error_code"] == "PROVIDER_UNAVAILABLE"
    assert result["data"] is None and "opaque" not in str(result)
    assert reads == expected_reads


def test_healthy_sample_is_unchanged_and_invalid_instrument_does_not_reach_sdk(option_wire):
    server, req, reads = option_wire(mode="healthy")
    invalid = server.call_tool("stock_warrant", {**req, "etf_type": "未知标的"})
    assert invalid["error"]["error_code"] == "INVALID_ARGUMENT" and reads == []
    result = server.call_tool("stock_warrant", req)
    assert result["success"], result["error"]
    data = result["data"]
    assert data["section_status"] == {"etf_option": "ok"} and not data["partial_failure"]
    assert data["etf_option_count"] == 4 and "etf_quote_coverage" not in data
    assert reads == [1, 2, 3, 4]
