from __future__ import annotations

import json
import logging
import subprocess

import pytest

from scripts import verify_offline_setup as setup


@pytest.fixture
def ok_launcher(monkeypatch):
    monkeypatch.setattr(setup, "_verify_launcher", lambda *_args, **_kwargs: True, raising=False)


def _doctor(count=10, version="0.2.3"):
    return {"success": True, "checks": {
        "server": "cn-stock-mcp", "tool_count": count, "version": version,
        "invalid_call_error": "INVALID_ARGUMENT", "successful_call": None,
        "tool_names": ["stock_quote", *(f"tool_{i}" for i in range(count - 1))],
    }}


def _reply(args, code, body):
    return subprocess.CompletedProcess(args, code, stdout=json.dumps(body).encode(), stderr=b"do not echo")


def test_setup_runs_real_contract_steps_in_order_with_fixed_scope(monkeypatch, capsys, ok_launcher):
    requests = []

    def run(args, **kwargs):
        assert kwargs["timeout"] == 25
        assert kwargs["capture_output"] is True
        requests.append((args, kwargs["input"]))
        if args[1] == "--doctor-stdio":
            return _reply(args, 0, _doctor())
        assert args[1:] == ["--validate-tool", "stock_quote", "--payload-file", "-"]
        age = json.loads(kwargs["input"])["max_quote_age_seconds"]
        if age == 180:
            return _reply(args, 0, {"valid": True, "tool": "stock_quote"})
        assert age == 0
        return _reply(args, 2, {"valid": False, "tool": "stock_quote", "error": {
            "error_code": "INVALID_ARGUMENT", "details": [{"loc": ["max_quote_age_seconds"], "type": "too_small"}],
        }})

    monkeypatch.setattr(setup.subprocess, "run", run)
    setup.main(["--command", "local path/cn-stock-mcp", "--expected-tools", "10", "--expected-version", "0.2.3"])
    output = capsys.readouterr()
    report = json.loads(output.out)
    assert report["status"] == "PASS"
    assert [stage["name"] for stage in report["checks"]] == ["mcp_stdio", "valid_stdin", "invalid_stdin"]
    assert requests[0] == (["local path/cn-stock-mcp", "--doctor-stdio", "--json"], b"")
    assert "local path" not in output.out
    assert "do not echo" not in output.out


@pytest.mark.parametrize("result,reason", [
    ("timeout", "TIMEOUT"),
    ("missing", "COMMAND_UNAVAILABLE"),
    ("malformed", "INVALID_JSON"),
    ("wrong-tools", "TOOL_COUNT_MISMATCH"),
    ("wrong-version", "VERSION_MISMATCH"),
])
def test_setup_stops_after_doctor_failure_without_printing_input(monkeypatch, result, reason, capsys):
    def run(args, **_kwargs):
        assert args[1] == "--doctor-stdio"
        if result == "timeout":
            raise subprocess.TimeoutExpired(args, 25, output=b"private")
        if result == "missing":
            raise FileNotFoundError("private")
        if result == "malformed":
            return subprocess.CompletedProcess(args, 0, stdout=b"private", stderr=b"private")
        return _reply(args, 0, _doctor(count=53) if result == "wrong-tools" else _doctor(version="999"))

    monkeypatch.setattr(setup.subprocess, "run", run)
    with pytest.raises(SystemExit) as exc:
        setup.main(["--command", "private location", "--expected-tools", "10", "--expected-version", "0.2.3"])
    output = capsys.readouterr()
    assert exc.value.code == 1
    assert "private" not in output.out + output.err
    report = json.loads(output.out)
    assert report["checks"][0]["error_code"] == reason
    assert [stage["status"] for stage in report["checks"]] == ["FAIL", "NOT_RUN", "NOT_RUN"]


def test_setup_will_not_pass_if_invalid_fixture_is_wrongly_accepted(monkeypatch, ok_launcher):
    def run(args, **_kwargs):
        if args[1] == "--doctor-stdio":
            return _reply(args, 0, _doctor())
        return _reply(args, 0, {"valid": True, "tool": "stock_quote"})

    monkeypatch.setattr(setup.subprocess, "run", run)
    report = setup.verify_offline_setup("cn-stock-mcp")
    assert report["status"] == "FAIL"
    assert report["checks"][-1]["error_code"] == "INVALID_INPUT_NOT_REJECTED"


@pytest.mark.parametrize("actual_counts,expected_status", [
    ((10, 53), "PASS"),
    ((10, 10), "FAIL"),  # parse error: safe retail fallback
    ((53, 53), "FAIL"),  # ignored file: implicit full profile
])
def test_synthetic_bom_config_isolated_and_requires_both_profiles(monkeypatch, actual_counts, expected_status, ok_launcher):
    from pathlib import Path

    for key in ("CN_STOCK_MCP_CONFIG", "zhitu_token_config_path", "TOOL_PROFILE", "ZHITU_TOKEN", "PYTHONPATH"):
        monkeypatch.setenv(key, "existing-private-setting")
    monkeypatch.setattr(setup.shutil, "which", lambda _command: "local install/cn-stock-mcp")
    directories = []

    def run(args, **kwargs):
        env = kwargs["env"]
        cwd = kwargs["cwd"]
        directories.append(cwd)
        assert Path(args[0]).is_absolute()
        assert not (cwd / ".env").exists()
        config = Path(env["CN_STOCK_MCP_CONFIG"])
        assert config.parent == cwd
        assert config.read_bytes().startswith(b"\xef\xbb\xbf")
        profile = json.loads(config.read_text(encoding="utf-8-sig").splitlines()[1])["tool_profile"]
        assert profile == ("retail_v1_preview" if len(directories) == 1 else "full")
        assert "existing-private-setting" not in env.values()
        if args[1] == "--doctor-stdio":
            return _reply(args, 0, _doctor(count=actual_counts[len(directories) - 1]))
        if json.loads(kwargs["input"])["max_quote_age_seconds"] == 180:
            return _reply(args, 0, {"valid": True, "tool": "stock_quote"})
        return _reply(args, 2, {"valid": False, "tool": "stock_quote", "error": {
            "error_code": "INVALID_ARGUMENT", "details": [{"loc": ["max_quote_age_seconds"]}],
        }})

    monkeypatch.setattr(setup.subprocess, "run", run)
    report = setup.verify_bom_config("cn-stock-mcp", expected_tools=53, expected_version="0.2.3")
    assert report["mode"] == "synthetic_bom_config"
    assert report["status"] == expected_status
    assert len(directories) == (4 if expected_status == "PASS" else (2 if actual_counts[0] == 10 else 1))
    assert all(not directory.exists() for directory in directories)
    if expected_status == "FAIL":
        failing_check = next(check for check in report["checks"] if check["status"] == "FAIL")
        assert failing_check["error_code"] == "TOOL_COUNT_MISMATCH"


def test_synthetic_bom_rejects_retail_count_as_non_evidence(capsys):
    with pytest.raises(SystemExit) as exc:
        setup.main(["--command", "unused", "--synthetic-bom-config", "--expected-tools", "10"])
    assert exc.value.code == 2
    assert "full profile" in capsys.readouterr().err


def test_setup_rejects_launcher_that_only_passes_its_module_doctor(monkeypatch):
    requests = []

    def run(args, **_kwargs):
        requests.append(args)
        assert args[1] == "--doctor-stdio"
        return _reply(args, 0, _doctor())

    def failed_launcher(command, **kwargs):
        assert command == "configured wrapper"
        assert kwargs["expected_tools"] == 10
        assert kwargs["expected_version"] == "0.2.3"
        assert kwargs["expected_tool_names"] == frozenset(_doctor()["checks"]["tool_names"])
        return False

    monkeypatch.setattr(setup.subprocess, "run", run)
    monkeypatch.setattr(setup, "_verify_launcher", failed_launcher, raising=False)
    report = setup.verify_offline_setup("configured wrapper")
    assert [step["status"] for step in report["checks"]] == ["FAIL", "NOT_RUN", "NOT_RUN"]
    assert report["checks"][0]["error_code"] == "STDIO_LAUNCHER_FAILED"
    assert len(requests) == 1


def test_launcher_probe_preserves_explicit_environment(monkeypatch, tmp_path):
    observed = []

    async def verify(**kwargs):
        observed.append(kwargs)

    monkeypatch.setattr(setup, "verify_stdio", verify)
    env = {"TOOL_PROFILE": "retail_v1_preview"}
    assert setup._verify_launcher("configured wrapper", expected_tools=10, expected_version="0.2.3", expected_tool_names=frozenset({"stock_quote"}), cwd=tmp_path, env=env)
    assert observed[0]["command"] == "configured wrapper"
    assert observed[0]["args"] == ["--stdio"]
    assert observed[0]["cwd"] == tmp_path
    assert observed[0]["expected_tool_names"] == frozenset({"stock_quote"})
    assert observed[0]["env"] == env
    assert observed[0]["inherit_verifier_environment"] is False
    assert observed[0].get("success_call") is None


def test_launcher_probe_suppresses_sdk_diagnostics_and_restores_logger(monkeypatch, caplog):
    logger = logging.getLogger("mcp.client.stdio")
    monkeypatch.setattr(logger, "disabled", False)

    async def verify(**_kwargs):
        logger.error("not for the acceptance report")
        raise RuntimeError("raw fixture error")

    monkeypatch.setattr(setup, "verify_stdio", verify)
    assert not setup._verify_launcher("configured wrapper", expected_tools=10, expected_version="0.2.3",
                                      expected_tool_names=frozenset({"stock_quote"}), cwd=None, env=None)
    assert "not for the acceptance report" not in caplog.text
    assert logger.disabled is False


@pytest.mark.parametrize("bad_names", [None, ["stock_quote"] * 10, [None] * 10, ["unknown"]])
def test_missing_or_malformed_reference_registry_cannot_certify_launcher(monkeypatch, ok_launcher, bad_names):
    def run(args, **_kwargs):
        assert args[1] == "--doctor-stdio"
        doctor = _doctor()
        doctor["checks"]["tool_names"] = bad_names
        return _reply(args, 0, doctor)

    monkeypatch.setattr(setup.subprocess, "run", run)
    report = setup.verify_offline_setup("configured wrapper")
    assert report["status"] == "FAIL"
    assert report["checks"][0]["error_code"] == "STDIO_CONTRACT_MISMATCH"
    assert "tool_names" not in report["checks"][0]
