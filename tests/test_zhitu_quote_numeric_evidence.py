"""Keep malformed synthetic scalars separate from observed zeros."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import anyio
import pytest

from cn_stock_mcp.providers.errors import ProviderError
from cn_stock_mcp.providers.zhitu_provider import ZhituProvider


_OVERFLOW = 10 ** 400


class _SyntheticQuotes(ZhituProvider):
    def __init__(self, raw_single=None, raw_batch=None):
        self._instrument_name_cache = {}
        self.raw_single = raw_single
        self.raw_batch = raw_batch
        self.paths = []

    def _get_json(self, path, params=None):
        self.paths.append(path)
        if path == "/hs/public/ssjymore":
            return self.raw_batch
        if path == "/hs/real/ssjy/600519":
            return self.raw_single
        raise AssertionError("unexpected fixture request")

    def _fill_quote_name(self, quote, sec_type, symbol):
        return quote


@pytest.mark.parametrize("invalid", [False, True, "NaN", "Infinity", _OVERFLOW],
                         ids=["false", "true", "nan", "infinity", "overflow"])
def test_malformed_single_value_does_not_establish_market_evidence(invalid):
    provider = _SyntheticQuotes(raw_single={"p": invalid, "t": "2026-03-02 10:00:00"})
    with pytest.raises(ProviderError) as exc:
        provider.get_quote("600519.SH", "stock")
    assert exc.value.code == "PROVIDER_EMPTY" and exc.value.retryable
    assert provider.paths == ["/hs/real/ssjy/600519"]


def test_single_keeps_independent_real_observations_and_normalizes_bad_siblings():
    provider = _SyntheticQuotes(raw_single={
        "p": "12.5", "ud": "-0.25", "pc": "0", "v": False, "cje": "1e999", "pb_ratio": "0", "sjl": 2,
    })
    q = provider.get_quote("600519.SH", "stock")
    assert (q.price, q.change, q.change_percent, q.pb) == (12.5, -0.25, 0.0, 0.0)
    assert q.volume is None and q.turnover is None


def test_batch_boolean_shell_falls_back_only_for_affected_symbol():
    provider = _SyntheticQuotes(raw_batch=[
        {"dm": "600519.SH", "pc": False, "v": True},
        {"dm": "000001.SZ", "pc": 0, "v": "0"},
    ], raw_single={"p": 12.5, "pc": -1.0})
    quotes, metadata = provider.get_quotes_with_meta(["600519.SH", "000001.SZ"], "stock")
    assert [(q.symbol, q.price, q.change_percent) for q in quotes] == [
        ("600519.SH", 12.5, -1.0), ("000001.SZ", None, 0.0),
    ]
    assert metadata["per_symbol"]["600519.SH"]["batch_fallback_used"]
    assert not metadata["per_symbol"]["000001.SZ"]["batch_fallback_used"]
    assert quotes[1].volume == 0
    assert provider.paths == ["/hs/public/ssjymore", "/hs/real/ssjy/600519"]


def test_oversized_optional_batch_field_does_not_discard_either_valid_symbol():
    provider = _SyntheticQuotes(raw_batch=[
        {"dm": "600519.SH", "p": 12.5, "sz": _OVERFLOW},
        {"dm": "000001.SZ", "p": 10, "cje": 0},
    ])
    quotes, metadata = provider.get_quotes_with_meta(["600519.SH", "000001.SZ"], "stock")
    assert [(q.symbol, q.price) for q in quotes] == [("600519.SH", 12.5), ("000001.SZ", 10)]
    assert quotes[0].market_cap is None and quotes[1].turnover == 0
    assert not metadata["batch_failed"]
    assert provider.paths == ["/hs/public/ssjymore"]


def test_installed_mcp_distinguishes_measured_flat_change_from_a_boolean_placeholder(tmp_path: Path):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    launcher = '''
from cn_stock_mcp.main import main
from cn_stock_mcp.providers.zhitu_provider import ZhituProvider

def reply(self, path, params=None):
    assert path == "/hs/public/ssjymore"
    return [
        {"dm": "600519.SH", "mc": "合成甲", "p": 12.5, "pc": False, "cje": "Infinity", "v": 0},
        {"dm": "000001.SZ", "mc": "合成乙", "p": 10, "pc": "0", "v": True},
    ]

ZhituProvider._get_json = reply
main(["--stdio"])
'''
    root = Path(__file__).resolve().parents[1]
    env = {
        "CN_STOCK_MCP_CONFIG": str(tmp_path / "missing.json"),
        "TOOL_PROFILE": "full", "AKSHARE_ENABLED": "false", "ZHITU_ENABLED": "true",
        "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8",
    }
    if os.environ.get("CN_STOCK_MCP_USE_INSTALLED_WHEEL") != "1":
        env["PYTHONPATH"] = str(root / "src")
    params = StdioServerParameters(command=sys.executable, args=["-c", launcher], cwd=str(tmp_path), env=env)

    async def verify():
        with anyio.fail_after(25):
            async with stdio_client(params) as streams:
                async with ClientSession(*streams) as session:
                    await session.initialize()
                    response = await session.call_tool("stock_quote", {"symbols": ["600519.SH", "000001.SZ"]})
        assert not response.is_error
        envelope = response.structured_content
        assert envelope == json.loads(response.content[0].text)
        assert envelope["success"]
        first, second = envelope["data"]["items"]
        assert (first["price"], first["change_percent"], first["turnover"], first["volume"]) == (12.5, None, None, 0.0)
        assert (second["price"], second["change_percent"], second["volume"]) == (10.0, 0.0, None)

    anyio.run(verify)
