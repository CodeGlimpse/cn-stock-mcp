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


# The health use case emits these named observations for both providers.
# A disabled provider emits explicit skipped rows; absence is not a pass.
_PROVIDER_CHECKS = {
    "zhitu": ("zhitu_token", "zhitu_quote_index", "zhitu_history_index", "zhitu_orderbook_star"),
    "akshare": ("akshare_search_stock", "akshare_history_stock"),
}


def _check_provider_evidence(data: Any, *, zhitu_enabled: bool, akshare_enabled: bool) -> DoctorCheck:
    name = "provider_health"
    if not isinstance(data, dict) or data.get("overall") not in ("ok", "degraded"):
        return DoctorCheck("FAIL", name, "provider_health missing or invalid overall status")
    expected = {
        check: "ok" if enabled else "skipped"
        for provider, enabled in (("zhitu", zhitu_enabled), ("akshare", akshare_enabled))
        for check in _PROVIDER_CHECKS[provider]
    }
    items = data.get("checks")
    if not isinstance(items, list) or not items:
        return DoctorCheck("FAIL", name, "provider_health missing check evidence")
    observed: dict[str, str] = {}
    for item in items:
        if not isinstance(item, dict):
            return DoctorCheck("FAIL", name, "provider_health invalid check evidence")
        check, status = item.get("name"), item.get("status")
        if not isinstance(check, str) or check not in expected or check in observed or not isinstance(status, str):
            return DoctorCheck("FAIL", name, "provider_health invalid or duplicate check evidence")
        observed[check] = status
    failed = [check for check, status in expected.items() if observed.get(check) != status]
    if data["overall"] != "ok" or failed:
        detail = "provider_health degraded or incomplete"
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
                if isinstance(provider_health, dict) and provider_health.get("success") is True and provider_health.get("error") is None:
                    checks.append(_check_provider_evidence(
                        provider_health.get("data"), zhitu_enabled=zhitu_enabled, akshare_enabled=akshare_enabled,
                    ))
                else:
                    err = provider_health.get("error") if isinstance(provider_health, dict) else None
                    message = err.get("message") if isinstance(err, dict) else None
                    checks.append(DoctorCheck("FAIL", "provider_health", message if isinstance(message, str) and message else "provider_health failed"))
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
        zhitu_active = any(c.name == "zhitu_token" and c.status != "SKIP" for c in report.checks)
        if zhitu_active:
            lines.append("- If token is missing, run --init-config and add it manually to the reported user config file")
        lines.append("- If provider_health failed, check enabled providers and network access"
                     + ("; for Zhitu, verify upstream token validity" if zhitu_active else ""))
    elif report.has_warn:
        lines.append("This usually means local installation is usable, but some optional checks were skipped or incomplete.")

    return "\n".join(lines)


def render_doctor_json(report: DoctorReport) -> str:
    return json.dumps(report.to_dict(), ensure_ascii=False, indent=2)
