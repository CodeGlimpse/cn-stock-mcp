"""Check an existing cn-stock-mcp installation without querying a data provider."""

from __future__ import annotations

import argparse
import json
import subprocess
from typing import Any


_TIMEOUT_SECONDS = 25
_TOOL = "stock_quote"
_VALID = b'{"symbols":["600519.SH"],"max_quote_age_seconds":180}'
_INVALID = b'{"symbols":["600519.SH"],"max_quote_age_seconds":0}'


def _run(command: str, args: list[str], stdin: bytes) -> tuple[int | None, Any, str | None]:
    try:
        result = subprocess.run(
            [command, *args],
            input=stdin,
            capture_output=True,
            timeout=_TIMEOUT_SECONDS,
            check=False,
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


def verify_offline_setup(
    command: str, *, expected_tools: int | None = None, expected_version: str | None = None,
) -> dict[str, Any]:
    """Return a bounded, machine-readable acceptance record; do not echo process output."""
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
    for name, args, stdin in steps:
        if report["status"] != "PASS":
            report["checks"].append({"name": name, "status": "NOT_RUN"})
            continue
        returncode, data, error = _run(command, args, stdin)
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
                    elif expected_version is not None and details.get("version") != expected_version:
                        error = "VERSION_MISMATCH"
                    else:
                        check["tool_count"] = count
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


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--command", required=True, help="Path to an existing cn-stock-mcp executable")
    parser.add_argument("--expected-tools", type=int)
    parser.add_argument("--expected-version")
    args = parser.parse_args(argv)
    if args.expected_tools is not None and args.expected_tools < 1:
        parser.error("--expected-tools must be positive")
    report = verify_offline_setup(args.command, expected_tools=args.expected_tools, expected_version=args.expected_version)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if report["status"] != "PASS":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
