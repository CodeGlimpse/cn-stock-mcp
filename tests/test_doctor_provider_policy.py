"""The installed CLI must diagnose only the explicitly enabled providers."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest


_SCRIPT = """
import socket
import sys
from types import SimpleNamespace as N

def deny(*args, **kwargs):
    raise AssertionError("network is forbidden in this fixture")
socket.create_connection = socket.getaddrinfo = deny
socket.socket.connect = socket.socket.connect_ex = deny
from cn_stock_mcp.infra.config import Settings
from cn_stock_mcp.providers.akshare_provider import AKShareProvider
from cn_stock_mcp.main import main

def forbidden_token(*args):
    raise AssertionError("disabled Zhitu token consulted")
Settings.resolve_zhitu_tokens = forbidden_token
Settings.zhitu_token_config_status = forbidden_token
Settings.zhitu_token_source_status = forbidden_token

def fake_search(*args, **kw):
    assert sys.argv[1] not in ("disabled", "local"), "unexpected AKShare probe"
    return [N(symbol="000001.SZ")]

def fake_history(*args, **kw):
    assert sys.argv[1] not in ("disabled", "local"), "unexpected AKShare probe"
    return [] if sys.argv[1] == "empty" else [N(close=100.0)]
AKShareProvider.search_instruments = fake_search
AKShareProvider.get_history = fake_history
main([("--doctor" if sys.argv[1] == "local" else "--doctor-network"), "--json"])
"""


@pytest.mark.parametrize(("case", "code", "detail"), [
    ("ok", 0, "provider_health ok"),
    ("empty", 1, "akshare_history_stock"),
    ("disabled", 1, "no enabled market data providers"),
    ("local", 0, "network check skipped"),
])
def test_doctor_respects_provider_settings(tmp_path, case, code, detail):
    root = Path(__file__).resolve().parents[1]
    env = {key: os.environ[key] for key in ("PATH", "SystemRoot", "WINDIR") if key in os.environ}
    env.update(HOME=str(tmp_path), USERPROFILE=str(tmp_path), XDG_CONFIG_HOME=str(tmp_path),
               PYTHONPATH=str(root / "src"), ZHITU_ENABLED="false",
               AKSHARE_ENABLED="false" if case == "disabled" else "true",
               CN_STOCK_MCP_CONFIG=str(tmp_path / "does-not-exist.json"))
    result = subprocess.run([sys.executable, "-c", _SCRIPT, case], cwd=tmp_path,
                            env=env, capture_output=True, text=True, timeout=30, check=False)
    assert result.stdout, result.stderr
    report = json.loads(result.stdout)
    assert result.returncode == report["exit_code"] == code, report
    by_name = {check["name"]: check for check in report["checks"]}
    assert by_name["zhitu_token"]["status"] == "SKIP"
    assert detail in by_name["provider_health"]["detail"]
