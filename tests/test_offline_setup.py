from __future__ import annotations

import json
import subprocess

import pytest

from scripts import verify_offline_setup as setup


def _doctor(count=10, version="0.2.3"):
    return {"success": True, "checks": {
        "server": "cn-stock-mcp", "tool_count": count, "version": version,
        "invalid_call_error": "INVALID_ARGUMENT", "successful_call": None,
    }}


def _reply(args, code, body):
    return subprocess.CompletedProcess(args, code, stdout=json.dumps(body).encode(), stderr=b"do not echo")


def test_setup_runs_real_contract_steps_in_order_with_fixed_scope(monkeypatch, capsys):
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


def test_setup_will_not_pass_if_invalid_fixture_is_wrongly_accepted(monkeypatch):
    def run(args, **_kwargs):
        if args[1] == "--doctor-stdio":
            return _reply(args, 0, _doctor())
        return _reply(args, 0, {"valid": True, "tool": "stock_quote"})

    monkeypatch.setattr(setup.subprocess, "run", run)
    report = setup.verify_offline_setup("cn-stock-mcp")
    assert report["status"] == "FAIL"
    assert report["checks"][-1]["error_code"] == "INVALID_INPUT_NOT_REJECTED"
