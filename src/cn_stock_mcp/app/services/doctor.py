from __future__ import annotations

import json
import shutil
import sys
from dataclasses import dataclass
from typing import Any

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


def _check_provider_evidence(data: Any) -> DoctorCheck:
    name = "provider_health"
    if not isinstance(data, dict) or data.get("overall") not in ("ok", "degraded"):
        return DoctorCheck("FAIL", name, "provider_health missing or invalid overall status")

    items = data.get("checks")
    if not isinstance(items, list) or not items or any(
        not isinstance(item, dict)
        or not isinstance(item.get("name"), str)
        or not item["name"].strip()
        or not isinstance(item.get("status"), str)
        or not item["status"].strip()
        for item in items
    ):
        return DoctorCheck("FAIL", name, "provider_health missing or invalid check evidence")

    failed = [item["name"] for item in items if item["status"] not in ("ok", "resolved")]
    if data["overall"] != "ok" or failed:
        detail = "provider_health degraded"
        if failed:
            detail += f": {', '.join(failed)}"
        return DoctorCheck("FAIL", name, detail)
    return DoctorCheck("OK", name, "provider_health ok")


def collect_doctor_report(
    settings: Settings,
    app: TransportApp,
    include_network: bool = False,
    network_app: TransportApp | None = None,
) -> DoctorReport:
    checks: list[DoctorCheck] = []

    checks.append(DoctorCheck("OK", "python", sys.executable))
    checks.append(DoctorCheck("OK", "package", f"{settings.mcp_server_name} {settings.mcp_server_version}"))

    cn_cmd = shutil.which("cn-stock-mcp")
    checks.append(
        DoctorCheck(
            "OK" if cn_cmd else "WARN",
            "command",
            cn_cmd or "cn-stock-mcp command not found in PATH (this is normal in some local source/dev environments; installed package users should see OK)",
        )
    )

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

    tools = app.list_tools()
    checks.append(DoctorCheck("OK" if len(tools) > 0 else "FAIL", "tool_registry", f"registered tools: {len(tools)}"))

    if include_network:
        if token_count == 0:
            checks.append(DoctorCheck("FAIL", "provider_health", "network check requested but no ZHITU token found"))
        else:
            health_app = network_app or app
            try:
                provider_health = health_app.call_tool("provider_health", {})
                if isinstance(provider_health, dict) and provider_health.get("success") is True and provider_health.get("error") is None:
                    checks.append(_check_provider_evidence(provider_health.get("data")))
                else:
                    err = provider_health.get("error") if isinstance(provider_health, dict) else None
                    message = err.get("message") if isinstance(err, dict) else None
                    checks.append(DoctorCheck("FAIL", "provider_health", message or "provider_health failed"))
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
        lines.append("- If token is missing, run --init-config and add it manually to the reported user config file")
        lines.append("- If provider_health failed, check network access and upstream token validity")
    elif report.has_warn:
        lines.append("This usually means local installation is usable, but some optional checks were skipped or incomplete.")

    return "\n".join(lines)


def render_doctor_json(report: DoctorReport) -> str:
    return json.dumps(report.to_dict(), ensure_ascii=False, indent=2)
