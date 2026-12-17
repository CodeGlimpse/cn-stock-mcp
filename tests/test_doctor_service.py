from __future__ import annotations

import sys
import sysconfig

import pytest

from cn_stock_mcp.app.services import doctor
from cn_stock_mcp.app.services.doctor import collect_doctor_report, render_doctor_report


class _AppOK:
    def list_tools(self):
        return [{"name": "provider_health"}]

    def call_tool(self, name, payload):
        return {
            "success": True,
            "error": None,
            "data": {"overall": "ok", "checks": [{"name": "zhitu_quote_index", "status": "ok"}]},
        }


class _AppFail:
    def list_tools(self):
        return []

    def call_tool(self, name, payload):
        return {"success": False, "error": {"message": "provider down"}}


class _AppRetail:
    def list_tools(self):
        return [{"name": "stock_quote"}]

    def call_tool(self, name, payload):
        return {
            "success": False,
            "error": {
                "error_code": "TOOL_NOT_FOUND",
                "message": "Tool not found: provider_health",
            },
        }


class _Settings:
    mcp_server_name = "cn-stock-mcp"
    mcp_server_version = "0.1.0"

    def __init__(self, tokens=None):
        self._tokens = tokens or []

    def resolve_zhitu_tokens(self):
        return list(self._tokens)

    def zhitu_token_config_status(self):
        return {"path": "config/zhitu_tokens.json", "status": "ok", "message": "token config parsed"}


class _AppDegraded:
    def list_tools(self):
        return [{"name": "provider_health"}]

    def call_tool(self, name, payload):
        return {
            "success": True,
            "error": None,
            "data": {
                "overall": "degraded",
                "checks": [{"name": "zhitu_history_index", "status": "error"}],
            },
        }


def test_collect_doctor_report_local_warns_but_does_not_fail_without_token():
    report = collect_doctor_report(settings=_Settings(tokens=[]), app=_AppOK(), include_network=False)
    assert report.has_fail is False
    assert report.has_warn is True
    assert report.exit_code == 0
    text = render_doctor_report(report)
    assert "Doctor result: WARN" in text
    assert "network check skipped" in text


def test_collect_doctor_report_network_fails_without_token():
    report = collect_doctor_report(settings=_Settings(tokens=[]), app=_AppOK(), include_network=True)
    assert report.has_fail is True
    assert report.exit_code == 1
    text = render_doctor_report(report)
    assert "Doctor result: FAIL" in text
    assert "no ZHITU token found" in text or "network check requested but no ZHITU token found" in text


def test_doctor_guidance_uses_user_config_instead_of_host_environment():
    report = collect_doctor_report(settings=_Settings(tokens=[]), app=_AppOK(), include_network=True)

    text = render_doctor_report(report)

    assert "--init-config" in text
    assert "MCP host config env block" not in text


def test_collect_doctor_report_network_ok_with_token_and_provider_ok():
    report = collect_doctor_report(settings=_Settings(tokens=["abc"]), app=_AppOK(), include_network=True)
    assert report.has_fail is False
    text = render_doctor_report(report)
    assert "provider_health ok" in text


def test_collect_doctor_report_uses_full_network_app_for_hidden_provider_health():
    report = collect_doctor_report(
        settings=_Settings(tokens=["abc"]),
        app=_AppRetail(),
        network_app=_AppOK(),
        include_network=True,
    )

    assert report.has_fail is False
    assert "provider_health ok" in render_doctor_report(report)


def test_collect_doctor_report_fails_when_tool_registry_empty():
    report = collect_doctor_report(settings=_Settings(tokens=["abc"]), app=_AppFail(), include_network=False)
    assert report.has_fail is True
    text = render_doctor_report(report)
    assert "registered tools: 0" in text


def test_collect_doctor_report_warns_on_invalid_token_config():
    settings = _Settings(tokens=["abc"])
    settings.zhitu_token_config_status = lambda: {
        "path": "config/zhitu_tokens.json",
        "status": "invalid",
        "message": "token config JSON is invalid at line 1, column 2",
    }

    report = collect_doctor_report(settings=settings, app=_AppOK(), include_network=False)

    assert any(check.name == "zhitu_token_config" and check.status == "WARN" for check in report.checks)
    assert "config/zhitu_tokens.json" in render_doctor_report(report)


def test_collect_doctor_report_fails_on_successful_but_degraded_health_report():
    report = collect_doctor_report(settings=_Settings(tokens=["abc"]), app=_AppDegraded(), include_network=True)

    assert report.has_fail is True
    assert any(check.name == "provider_health" and check.status == "FAIL" for check in report.checks)
    assert "degraded" in render_doctor_report(report)


def test_collect_doctor_report_warns_on_legacy_environment_token():
    settings = _Settings(tokens=["abc"])
    settings.zhitu_token_source_status = lambda: {
        "source": "environment_compatibility_fallback",
        "environment_conflict": False,
    }

    report = collect_doctor_report(settings=settings, app=_AppOK(), include_network=False)

    assert any(check.name == "zhitu_token_source" and check.status == "WARN" for check in report.checks)
    text = render_doctor_report(report)
    assert "legacy environment token fallback" in text


@pytest.mark.parametrize(
    "response",
    [
        {"success": True, "error": None},
        {"success": True, "error": None, "data": {"checks": [{"name": "quote", "status": "ok"}]}},
        {"success": True, "error": None, "data": {"overall": "ok", "checks": []}},
        {"success": True, "error": None, "data": {"overall": "ok", "checks": [{"status": "ok"}]}},
        {"success": True, "error": None, "data": {"overall": "ok", "checks": [{"name": "quote", "status": "error"}]}},
        {"success": "true", "error": None, "data": {"overall": "ok", "checks": [{"name": "quote", "status": "ok"}]}},
    ],
    ids=["no-data", "no-overall", "no-checks", "unnamed-check", "contradictory-check", "non-boolean-success"],
)
def test_doctor_network_does_not_pass_without_positive_evidence(response):
    class _App(_AppOK):
        def call_tool(self, name, payload):
            assert name == "provider_health"
            return response

    report = collect_doctor_report(settings=_Settings(tokens=["synthetic-token"]), app=_App(), include_network=True)

    assert report.exit_code == 1
    assert [c.status for c in report.checks if c.name == "provider_health"] == ["FAIL"]
    assert "provider_health ok" not in render_doctor_report(report)


@pytest.mark.parametrize(("installed", "path_target", "status", "message"), [
    (True, "other", "WARN", "not this Python environment's launcher"),
    (True, None, "OK", "not on PATH"),
    (True, "current", "OK", ""),
    (False, "other", "WARN", "unverified launcher"),
    (False, None, "WARN", "launcher not found"),
])
def test_doctor_uses_current_environment_launcher(monkeypatch, tmp_path, installed, path_target, status, message):
    name = "cn-stock-mcp.exe" if sys.platform == "win32" else "cn-stock-mcp"
    current = tmp_path / "target runtime" / name
    other = tmp_path / "old runtime" / name
    for item in [other, *([current] if installed else [])]:
        item.parent.mkdir()
        # An inert fixture: the diagnostic should never execute it.
        item.write_bytes(b"launcher")
    resolved = {"current": str(current), "other": str(other), None: None}
    original_get_path = sysconfig.get_path
    monkeypatch.setattr(sysconfig, "get_path",
                        lambda kind: str(current.parent) if kind == "scripts" else original_get_path(kind))
    monkeypatch.setattr(doctor.shutil, "which", lambda _name: resolved[path_target])

    report = collect_doctor_report(settings=_Settings(), app=_AppOK())
    command = next(check for check in report.checks if check.name == "command")
    assert command.status == status
    assert message in command.detail
    assert str(current) in command.detail
    if path_target == "other":
        assert str(other) in command.detail
