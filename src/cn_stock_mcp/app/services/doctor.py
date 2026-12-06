from __future__ import annotations

import json
import shutil
import sys
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path, PureWindowsPath
from typing import Any

from cn_stock_mcp import __file__ as _PACKAGE_FILE
from cn_stock_mcp.infra.config import Settings
from cn_stock_mcp.app.services.error_mapper import serialize_exception
from cn_stock_mcp.server.transport import TransportApp


@dataclass
class DoctorCheck:
    status: str
    name: str
    detail: str


@dataclass
class DoctorReport:
    title: str
    version: str
    checks: list[DoctorCheck]

    @property
    def has_fail(self) -> bool:
        return any(check.status == "FAIL" for check in self.checks)

    @property
    def has_warn(self) -> bool:
        return any(check.status == "WARN" for check in self.checks)

    @property
    def exit_code(self) -> int:
        return 1 if self.has_fail else 0

    @property
    def result_label(self) -> str:
        if self.has_fail:
            return "FAIL"
        if self.has_warn:
            return "WARN"
        return "OK"

    def to_dict(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "version": self.version,
            "result": self.result_label,
            "exit_code": self.exit_code,
            "checks": [
                {"status": check.status, "name": check.name, "detail": check.detail}
                for check in self.checks
            ],
        }


def _installed_commands() -> tuple[Path, ...]:
    """Locate launchers recorded by the distribution actually imported here."""
    try:
        installed = metadata.distribution("cn-stock-mcp")
        if installed.locate_file("cn_stock_mcp/__init__.py").resolve() != Path(_PACKAGE_FILE).resolve():
            return ()
        commands = set()
        for record in installed.files or ():
            if record.name.lower() not in {"cn-stock-mcp", "cn-stock-mcp.exe"}:
                continue
            if record.anchor or PureWindowsPath(str(record)).anchor:
                continue
            path = installed.locate_file(record).resolve()
            if path.is_file():
                commands.add(path)
        return tuple(sorted(commands))
    except (metadata.PackageNotFoundError, OSError, RuntimeError):
        return ()


def _command_check() -> DoctorCheck:
    hit = shutil.which("cn-stock-mcp")
    commands = _installed_commands()
    if not hit:
        detail = "cn-stock-mcp command not found in PATH"
        if commands:
            detail += f"; use the pinned runtime command by absolute path: {commands[0]}"
        return DoctorCheck("WARN", "command", detail)
    try:
        if Path(hit).resolve() in commands:
            return DoctorCheck("OK", "command", hit)
    except (OSError, RuntimeError):
        pass
    if commands:
        return DoctorCheck(
            "WARN", "command",
            f"PATH resolves a different installation ({hit}); use the pinned runtime command by absolute path: {commands[0]}",
        )
    return DoctorCheck("WARN", "command", f"PATH found {hit}, but its link to this runtime could not be verified")


def collect_doctor_report(
    settings: Settings,
    app: TransportApp,
    include_network: bool = False,
    network_app: TransportApp | None = None,
) -> DoctorReport:
    checks: list[DoctorCheck] = []

    checks.append(DoctorCheck("OK", "python", sys.executable))
    checks.append(DoctorCheck("OK", "package", f"{settings.mcp_server_name} {settings.mcp_server_version}"))

    checks.append(_command_check())

    zhitu_enabled = getattr(settings, "zhitu_enabled", True)
    akshare_enabled = getattr(settings, "akshare_enabled", True)
    token_count = 0
    if zhitu_enabled:
        token_count = len(settings.resolve_zhitu_tokens())
        token_status_fn = getattr(settings, "zhitu_token_config_status", None)
        if callable(token_status_fn):
            token_status = token_status_fn()
            if token_status.get("status") not in {"missing", "ok"}:
                checks.append(
                    DoctorCheck(
                        "WARN",
                        "zhitu_token_config",
                        f"{token_status.get('path')}: {token_status.get('message')}",
                    )
                )
        token_source_fn = getattr(settings, "zhitu_token_source_status", None)
        if callable(token_source_fn):
            token_source = token_source_fn()
            if token_source.get("environment_conflict"):
                checks.append(
                    DoctorCheck(
                        "WARN",
                        "zhitu_token_source",
                        "config file token takes precedence over a different legacy environment token; remove the stale environment value",
                    )
                )
            elif token_source.get("source") == "environment_compatibility_fallback":
                checks.append(
                    DoctorCheck(
                        "WARN",
                        "zhitu_token_source",
                        "using the legacy environment token fallback; place the token in the user config file instead",
                    )
                )
        checks.append(
            DoctorCheck(
                "OK" if token_count > 0 else "WARN",
                "zhitu_token",
                f"resolved tokens: {token_count}" if token_count > 0 else "no Zhitu token resolved from the user config or environment",
            )
        )

    else:
        checks.append(DoctorCheck("SKIP", "zhitu_token", "Zhitu disabled by configuration"))

    tools = app.list_tools()
    checks.append(DoctorCheck("OK" if len(tools) > 0 else "FAIL", "tool_registry", f"registered tools: {len(tools)}"))

    if include_network:
        if not zhitu_enabled and not akshare_enabled:
            checks.append(DoctorCheck("FAIL", "provider_health", "no enabled market data providers configured for network checks"))
        elif zhitu_enabled and token_count == 0:
            checks.append(DoctorCheck("FAIL", "provider_health", "network check requested but no ZHITU token found"))
        else:
            health_app = network_app or app
            try:
                provider_health = health_app.call_tool("provider_health", {})
                data = provider_health.get("data") if isinstance(provider_health, dict) else None
                overall = data.get("overall") if isinstance(data, dict) else None
                provider_ok = bool(provider_health.get("success")) and provider_health.get("error") is None
                # A successful envelope can still contain an explicitly
                # degraded health report. Treat that as a failed network gate
                # and include the failing check names in the guidance.
                if provider_ok and overall not in {None, "ok"}:
                    failed = [
                        str(item.get("name"))
                        for item in (data.get("checks") or [])
                        if isinstance(item, dict) and item.get("status") not in {"ok", "resolved", "skipped"}
                    ]
                    detail = "provider_health degraded"
                    if failed:
                        detail += f": {', '.join(failed)}"
                    checks.append(DoctorCheck("FAIL", "provider_health", detail))
                elif provider_ok:
                    checks.append(DoctorCheck("OK", "provider_health", "provider_health ok"))
                else:
                    err = provider_health.get("error") or {}
                    checks.append(DoctorCheck("FAIL", "provider_health", err.get("message", "provider_health failed")))
            except Exception as exc:
                err = serialize_exception(exc)
                checks.append(DoctorCheck("FAIL", "provider_health", err.get("message", "provider_health failed")))
    else:
        checks.append(DoctorCheck("WARN", "provider_health", "network check skipped; run --doctor-network to verify upstream access"))

    title = f"{settings.mcp_server_name} doctor"
    if include_network:
        title += " (network)"

    return DoctorReport(title=title, version=settings.mcp_server_version, checks=checks)


def render_doctor_report(report: DoctorReport) -> str:
    lines: list[str] = [report.title, f"version: {report.version}", ""]
    for check in report.checks:
        lines.append(f"[{check.status}] {check.name}: {check.detail}")
    lines.append("")
    lines.append(f"Doctor result: {report.result_label}")

    if report.has_fail:
        lines.append("Next steps:")
        lines.append("- If command is missing, reinstall the required fixed version (or use: python -m pip install -e . for local dev)")
        zhitu_active = any(check.name == "zhitu_token" and check.status != "SKIP" for check in report.checks)
        if zhitu_active:
            lines.append("- If token is missing, run --init-config and add it manually to the reported user config file")
        lines.append("- If provider_health failed, check provider configuration and network access" +
                     ("; for Zhitu, also verify the upstream token" if zhitu_active else ""))
    elif report.has_warn:
        lines.append("This usually means local installation is usable, but some optional checks were skipped or incomplete.")

    return "\n".join(lines)


def render_doctor_json(report: DoctorReport) -> str:
    return json.dumps(report.to_dict(), ensure_ascii=False, indent=2)
