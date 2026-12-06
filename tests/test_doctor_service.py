from __future__ import annotations

from cn_stock_mcp.app.services.doctor import collect_doctor_report, render_doctor_report


class _AppOK:
    def list_tools(self):
        return [{"name": "provider_health"}]

    def call_tool(self, name, payload):
        return {"success": True, "error": None}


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


def test_doctor_akshare_only_never_reads_disabled_zhitu_credentials():
    settings = _Settings()
    settings.zhitu_enabled = False
    settings.akshare_enabled = True

    def unexpected():
        raise AssertionError("disabled provider credentials should not be loaded")
    settings.resolve_zhitu_tokens = unexpected
    settings.zhitu_token_config_status = unexpected

    report = collect_doctor_report(settings, app=_AppRetail(), include_network=True, network_app=_AppOK())
    checks = {check.name: check for check in report.checks}
    assert checks["zhitu_token"].status == "SKIP"
    assert checks["provider_health"].status == "OK"
    assert report.exit_code == 0


def test_doctor_both_disabled_reports_configuration_failure_without_network():
    settings = _Settings()
    settings.zhitu_enabled = settings.akshare_enabled = False

    class NoNetwork(_AppOK):
        def call_tool(self, name, payload):
            raise AssertionError("must not probe with both providers disabled")

    report = collect_doctor_report(settings, app=NoNetwork(), include_network=True)
    assert report.exit_code == 1
    assert "no enabled market data providers" in render_doctor_report(report)
    assert "--init-config" not in render_doctor_report(report)


def test_doctor_warns_when_path_command_runs_a_different_installation(monkeypatch, tmp_path):
    from importlib import metadata
    from importlib.metadata import PackagePath

    from cn_stock_mcp.app.services import doctor

    installed = tmp_path / "expected"
    foreign = tmp_path / "other"
    for directory in (installed, foreign):
        directory.mkdir()
        (directory / "cn-stock-mcp").write_text("synthetic command; not executed")
    package_file = installed / "cn_stock_mcp" / "__init__.py"

    class Distribution:
        files = [PackagePath("cn_stock_mcp/__init__.py"), PackagePath("cn-stock-mcp")]

        def locate_file(self, record):
            return installed / record

    monkeypatch.setattr(metadata, "distribution", lambda _: Distribution())
    monkeypatch.setattr(doctor, "_PACKAGE_FILE", package_file, raising=False)
    command = foreign / "cn-stock-mcp"
    monkeypatch.setattr(doctor.shutil, "which", lambda _: str(command))
    report = collect_doctor_report(_Settings(), _AppOK())
    check = next(check for check in report.checks if check.name == "command")
    assert check.status == "WARN"
    assert "different installation" in check.detail
    assert str(installed / "cn-stock-mcp") in check.detail

    command = installed / "cn-stock-mcp"
    report = collect_doctor_report(_Settings(), _AppOK())
    assert next(check for check in report.checks if check.name == "command").status == "OK"
