"""Check an existing cn-stock-mcp installation without querying a data provider."""

from __future__ import annotations

import argparse
import json
import logging
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from functools import partial
from typing import Any

import anyio

from cn_stock_mcp.app.services.tool_profiles import RETAIL_V1_PREVIEW
from cn_stock_mcp.server.stdio_check import verify_stdio


_TIMEOUT_SECONDS = 25
_TOOL = "stock_quote"
_VALID = b'{"symbols":["600519.SH"],"max_quote_age_seconds":180}'
_RETAIL_PROFILE = "retail_v1_preview"
_RETAIL_TOOL_COUNT = len(RETAIL_V1_PREVIEW)
_INVALID = b'{"symbols":["600519.SH"],"max_quote_age_seconds":0}'


def _run(
    command: str, args: list[str], stdin: bytes, *,
    cwd: Path | None, env: dict[str, str] | None,
) -> tuple[int | None, Any, str | None]:
    try:
        result = subprocess.run(
            [command, *args],
            input=stdin,
            capture_output=True,
            timeout=_TIMEOUT_SECONDS,
            check=False,
            cwd=cwd,
            env=env,
        )
    except subprocess.TimeoutExpired:
        return None, None, "TIMEOUT"
    except (OSError, ValueError):
        return None, None, "COMMAND_UNAVAILABLE"
    try:
        payload = json.loads(result.stdout)
    except (ValueError, RecursionError):
        return result.returncode, None, "INVALID_JSON"
    if not isinstance(payload, dict):
        return result.returncode, None, "INVALID_JSON"
    return result.returncode, payload, None


def _verify_launcher(
    command: str, *, expected_tools: int, expected_version: str, expected_tool_names: frozenset[str],
    cwd: Path | None, env: dict[str, str] | None,
) -> bool:
    # The launcher's offline doctor probes a Python module. The host instead
    # invokes this exact command directly, so the module probe is not enough.
    # The SDK may log rejected stdout frames and their validation errors.
    # This offline CLI emits only a bounded status, not child-supplied output.
    wire_logger = logging.getLogger("mcp.client.stdio")
    logger_was_disabled = wire_logger.disabled
    wire_logger.disabled = True
    try:
        with open(os.devnull, "w", encoding="utf-8") as errlog:
            anyio.run(partial(
                verify_stdio, command=command, args=["--stdio"],
                expected_tools=expected_tools, expected_version=expected_version,
                expected_server="cn-stock-mcp", expected_tool_names=expected_tool_names, cwd=cwd, env=env,
                inherit_verifier_environment=env is None,
                timeout_seconds=_TIMEOUT_SECONDS, errlog=errlog,
            ))
    except Exception:
        # Never expose output from a failed launcher or MCP child.
        return False
    finally:
        wire_logger.disabled = logger_was_disabled
    return True


def verify_offline_setup(
    command: str, *, expected_tools: int | None = None, expected_version: str | None = None,
    cwd: Path | None = None, env: dict[str, str] | None = None, stdio_only: bool = False,
    expected_profile: str | None = None,
) -> dict[str, Any]:
    """Return a bounded, machine-readable acceptance record; do not echo process output."""
    if expected_profile not in (None, _RETAIL_PROFILE):
        raise ValueError("Unsupported expected tool profile")
    validate_args = ["--validate-tool", _TOOL, "--payload-file", "-"]
    steps = [
        ("mcp_stdio", ["--doctor-stdio", "--json"], b""),
        ("valid_stdin", validate_args, _VALID),
        ("invalid_stdin", validate_args, _INVALID),
    ]
    report: dict[str, Any] = {
        "schema": "cn-stock-mcp-offline-setup-v1",
        "status": "PASS",
        "checks": [],
    }
    for name, args, stdin in (steps[:1] if stdio_only else steps):
        if report["status"] != "PASS":
            report["checks"].append({"name": name, "status": "NOT_RUN"})
            continue
        returncode, data, error = _run(command, args, stdin, cwd=cwd, env=env)
        check: dict[str, Any] = {"name": name, "status": "PASS"}
        if error is None:
            if name == "mcp_stdio":
                details = data.get("checks")
                if returncode != 0 or data.get("success") is not True or not isinstance(details, dict):
                    error = "STDIO_DOCTOR_FAILED"
                else:
                    count = details.get("tool_count")
                    if (
                        details.get("server") != "cn-stock-mcp"
                        or not isinstance(count, int) or isinstance(count, bool) or count <= 0
                        or details.get("invalid_call_error") != "INVALID_ARGUMENT"
                        or "successful_call" not in details or details["successful_call"] is not None
                    ):
                        error = "STDIO_CONTRACT_MISMATCH"
                    elif expected_tools is not None and count != expected_tools:
                        error = "TOOL_COUNT_MISMATCH"
                    elif not isinstance(version := details.get("version"), str) or not version:
                        error = "STDIO_CONTRACT_MISMATCH"
                    elif expected_version is not None and version != expected_version:
                        error = "VERSION_MISMATCH"
                    elif (
                        not isinstance(names := details.get("tool_names"), list)
                        or len(names) != count
                        or any(not isinstance(name, str) or not name for name in names)
                        or len(set(names)) != count
                        or _TOOL not in names
                    ):
                        error = "STDIO_CONTRACT_MISMATCH"
                    elif expected_profile == _RETAIL_PROFILE and frozenset(names) != RETAIL_V1_PREVIEW:
                        error = "TOOL_PROFILE_MISMATCH"
                    elif not _verify_launcher(
                        command, expected_tools=count, expected_version=version,
                        expected_tool_names=frozenset(names), cwd=cwd, env=env,
                    ):
                        error = "STDIO_LAUNCHER_FAILED"
                    else:
                        check["tool_count"] = count
                        check["registry_verification"] = expected_profile or "launcher_matches_doctor"
                        # Keep the report shareable: never echo an arbitrary
                        # version supplied by the launcher or SDK.
                        if expected_version is not None and re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,6}){2}", expected_version):
                            check["verified_version"] = expected_version
            elif name == "valid_stdin":
                if returncode != 0 or data.get("valid") is not True or data.get("tool") != _TOOL:
                    error = "VALID_INPUT_REJECTED"
            else:
                detail = data.get("error")
                if (
                    returncode != 2 or data.get("valid") is not False or data.get("tool") != _TOOL
                    or not isinstance(detail, dict) or detail.get("error_code") != "INVALID_ARGUMENT"
                    or not any(
                        isinstance(item, dict) and item.get("loc") == ["max_quote_age_seconds"]
                        for item in (detail.get("details") if isinstance(detail.get("details"), list) else [])
                    )
                ):
                    error = "INVALID_INPUT_NOT_REJECTED"
        if error is not None:
            check.update(status="FAIL", error_code=error)
            report["status"] = "FAIL"
        report["checks"].append(check)
    return report


def verify_bom_config(command: str, *, expected_tools: int, expected_version: str | None) -> dict[str, Any]:
    """Prove both profiles are read from a disposable UTF-8 BOM file, not user settings."""
    executable = shutil.which(command)
    if executable is None:
        return {"schema": "cn-stock-mcp-offline-setup-v1", "status": "FAIL", "mode": "synthetic_bom_config",
                "checks": [{"name": "mcp_stdio", "status": "FAIL", "error_code": "COMMAND_UNAVAILABLE"}]}
    absolute = os.path.abspath(executable)
    try:
        with tempfile.TemporaryDirectory(prefix="cn-stock-mcp offline ") as directory:
            root = Path(directory).resolve()
            config = root / "synthetic config.json"
            # Keep only OS variables needed by local processes (notably Windows SystemRoot).
            allowed = {"systemroot", "windir", "systemdrive", "comspec", "pathext", "path"}
            env = {key: value for key, value in os.environ.items() if key.lower() in allowed}
            env.update({
                "CN_STOCK_MCP_CONFIG": str(config),
                "HOME": str(root),
                "USERPROFILE": str(root),
                "APPDATA": str(root),
                "LOCALAPPDATA": str(root),
                "XDG_CONFIG_HOME": str(root),
                "TMP": str(root), "TEMP": str(root), "TMPDIR": str(root),
                "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8", "PYTHONNOUSERSITE": "1",
            })
            def write_fixture(profile: str) -> None:
                data = {"tool_profile": profile, "zhitu": {"tokens": {}}}
                config.write_text("# 合成测试配置\n" + json.dumps(data), encoding="utf-8-sig")

            # A missing file defaults to full, while a parse error falls back to retail.
            # Exercise both values so neither ignoring the file nor misreading the BOM passes.
            write_fixture(_RETAIL_PROFILE)
            retail = verify_offline_setup(absolute, expected_tools=_RETAIL_TOOL_COUNT,
                                          expected_version=expected_version, cwd=root, env=env, stdio_only=True,
                                          expected_profile=_RETAIL_PROFILE)
            retail["checks"][0]["name"] = "bom_retail_mcp_stdio"
            if retail["status"] == "PASS":
                write_fixture("full")
                report = verify_offline_setup(absolute, expected_tools=expected_tools, expected_version=expected_version,
                                              cwd=root, env=env)
                report["checks"][:0] = retail["checks"]
            else:
                report = retail
    except OSError:
        report = {"schema": "cn-stock-mcp-offline-setup-v1", "status": "FAIL",
                  "checks": [{"name": "bom_fixture", "status": "FAIL", "error_code": "FIXTURE_UNAVAILABLE"}]}
    report["mode"] = "synthetic_bom_config"
    return report


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--command", required=True, help="Path to an existing cn-stock-mcp executable")
    parser.add_argument("--expected-tools", type=int)
    parser.add_argument("--expected-version")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--synthetic-bom-config", action="store_true",
                       help="Use a disposable UTF-8 BOM config to verify retail and full, not user settings")
    modes.add_argument("--expected-profile", choices=(_RETAIL_PROFILE,),
                       help="Require the profile's exact tool names without changing the installed configuration")
    args = parser.parse_args(argv)
    if args.expected_tools is not None and args.expected_tools < 1:
        parser.error("--expected-tools must be positive")
    if args.expected_profile is not None and args.expected_tools not in (None, _RETAIL_TOOL_COUNT):
        parser.error(f"--expected-profile {_RETAIL_PROFILE} requires --expected-tools {_RETAIL_TOOL_COUNT} if supplied")
    if args.synthetic_bom_config:
        if args.expected_tools is None or args.expected_tools <= _RETAIL_TOOL_COUNT:
            parser.error(f"--synthetic-bom-config requires --expected-tools for the full profile (>{_RETAIL_TOOL_COUNT})")
        report = verify_bom_config(args.command, expected_tools=args.expected_tools, expected_version=args.expected_version)
    else:
        report = verify_offline_setup(args.command, expected_tools=args.expected_tools, expected_version=args.expected_version,
                                      expected_profile=args.expected_profile)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if report["status"] != "PASS":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
