"""A reachable API without useful observations must fail the network doctor."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest


_FIXTURE = """
import socket
import sys
from types import SimpleNamespace as N

def deny(*args, **kwargs):
    raise AssertionError("synthetic provider smoke test cannot reach network")
socket.create_connection = socket.getaddrinfo = deny
socket.socket.connect = socket.socket.connect_ex = deny

from cn_stock_mcp.app.usecases import provider_health
from cn_stock_mcp.main import main
mode = sys.argv[1]
ok = mode == "valid"
zhitu = N(
    get_quote=lambda *a: N(price=100.0 if ok else None, timestamp=None),
    get_history=lambda *a, **kw: [N(close=100.0 if ok else float("nan"))],
    get_orderbook=lambda *a: N(bids=[N(price=100.0, volume=1 if ok else 0)], asks=[]),
)
akshare = N(
    search_instruments=lambda *a, **kw: [N(symbol="000001.SZ" if ok else "000002.SZ")],
    get_history=lambda *a, **kw: [N(close=100.0)] if ok else [],
)
provider_health.ProviderRouter = lambda: N(get_provider={"zhitu": zhitu, "akshare": akshare}.__getitem__)
main(["--doctor-network", "--json"])
"""


@pytest.mark.parametrize(("mode", "code"), [("valid", 0), ("placeholder", 1)])
def test_doctor_network_requires_usable_observations(tmp_path, mode, code):
    root = Path(__file__).resolve().parents[1]
    fake_token = "synthetic-provider-health-fixture"
    env = {key: os.environ[key] for key in ("PATH", "SystemRoot", "WINDIR") if key in os.environ}
    env.update(HOME=str(tmp_path), USERPROFILE=str(tmp_path), XDG_CONFIG_HOME=str(tmp_path),
               PYTHONPATH=str(root / "src"), ZHITU_TOKEN=fake_token, TOOL_PROFILE="full",
               CN_STOCK_MCP_CONFIG=str(tmp_path / "missing.json"))
    result = subprocess.run([sys.executable, "-c", _FIXTURE, mode], cwd=tmp_path, env=env,
                            capture_output=True, text=True, timeout=30, check=False)
    assert fake_token not in result.stdout + result.stderr
    report = json.loads(result.stdout)
    assert result.returncode == report["exit_code"] == code, report
    health = next(c for c in report["checks"] if c["name"] == "provider_health")
    assert health["status"] == ("OK" if code == 0 else "FAIL"), health
    if code:
        for name in ("zhitu_quote_index", "zhitu_history_index", "zhitu_orderbook_star",
                     "akshare_search_stock", "akshare_history_stock"):
            assert name in health["detail"]
