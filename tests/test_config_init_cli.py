"""Exercise the real local config-initialization CLI with fixture-only paths."""
from __future__ import annotations

import json
import os
import stat
import subprocess
import sys

import pytest


def _run_cli(tmp_path, *args, **overrides):
    allowed = ("PATH", "SYSTEMROOT", "WINDIR", "TMP", "TEMP", "TMPDIR", "LD_LIBRARY_PATH")
    env = {key: os.environ[key] for key in allowed if key in os.environ}
    env.update({
        "HOME": str(tmp_path),
        "USERPROFILE": str(tmp_path),
        "LOCALAPPDATA": str(tmp_path / "appdata"),
        "XDG_CONFIG_HOME": str(tmp_path / "xdg"),
        "CN_STOCK_MCP_CONFIG": str(tmp_path / "fallback.json"),
        "PYTHONUTF8": "1",
        "TOOL_PROFILE": "full",
        "AKSHARE_ENABLED": "false",
        "ZHITU_ENABLED": "false",
    })
    env.update(overrides)
    return subprocess.run(
        [sys.executable, "-m", "cn_stock_mcp.main", *args],
        cwd=tmp_path, env=env, capture_output=True, text=True, encoding="utf-8",
        timeout=45, check=False
    )


@pytest.mark.parametrize("source", ["environment", "dotenv"])
def test_cli_initializes_the_runtime_config_and_preserves_existing_bytes(tmp_path, source):
    (tmp_path / ".env").write_text("ZHITU_TOKEN_CONFIG_PATH=fixture-from-envfile/config.json\n", encoding="utf-8")
    overrides = {"ZHITU_TOKEN_CONFIG_PATH": "fixture-from-env/config.json"} if source == "environment" else {}
    target = tmp_path / ("fixture-from-env" if overrides else "fixture-from-envfile") / "config.json"
    result = _run_cli(tmp_path, "--init-config", **overrides)
    assert result.returncode == 0, result.stderr
    assert str(target) in result.stdout
    assert target.is_file()
    assert not (tmp_path / "fallback.json").exists()
    config = json.loads(target.read_text(encoding="utf-8"))
    assert config == {"tool_profile": "retail_v1_preview", "zhitu": {"default": "primary", "tokens": {"primary": ""}}}
    result = _run_cli(tmp_path, "--list-tools", **overrides)
    assert result.returncode == 0, result.stderr
    assert len(json.loads(result.stdout)) == 10
    original = b'{ "tool_profile": "retail_v1_preview", "zhitu": { "tokens": {} } }\n'
    target.write_bytes(original)
    again = _run_cli(tmp_path, "--init-config", **overrides)
    assert again.returncode == 0, again.stderr
    assert "already exists" in again.stdout
    assert target.read_bytes() == original


def test_cli_rejects_directory_without_hardening_it(tmp_path):
    target = tmp_path / "directory"
    target.mkdir(mode=0o750)
    before = stat.S_IMODE(target.stat().st_mode)
    try:
        result = _run_cli(tmp_path, "--init-config", CN_STOCK_MCP_CONFIG=str(target))
        assert result.returncode == 1
        assert "regular file" in result.stderr
        assert "Traceback" not in result.stderr
        assert "User config" not in result.stdout
        assert stat.S_IMODE(target.stat().st_mode) == before
        assert list(target.iterdir()) == []
    finally:
        target.chmod(before)


def test_cli_rejects_symlink_without_modifying_its_target(tmp_path):
    target = tmp_path / "ordinary.json"
    target.write_bytes(b"{}")
    target.chmod(0o640)
    initial = stat.S_IMODE(target.stat().st_mode)
    alias = tmp_path / "alias.json"
    try:
        alias.symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are not available")
    result = _run_cli(tmp_path, "--init-config", CN_STOCK_MCP_CONFIG=str(alias))
    assert result.returncode == 1
    assert "regular file" in result.stderr
    assert "Traceback" not in result.stderr
    assert target.read_bytes() == b"{}"
    assert stat.S_IMODE(target.stat().st_mode) == initial
