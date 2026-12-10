from __future__ import annotations

import argparse
import json
import os
import sys
from functools import partial
from importlib import metadata
from math import isfinite
from pathlib import Path, PureWindowsPath

import anyio
from pydantic import ValidationError
from pydantic_settings import SettingsError

from cn_stock_mcp import __version__
from cn_stock_mcp.app.services.doctor import (
    DoctorCheck, DoctorReport, collect_doctor_report, render_doctor_json, render_doctor_report,
)
from cn_stock_mcp.infra.config import ConfigDestinationError, Settings, get_settings, initialize_user_config
from cn_stock_mcp.infra.logging import setup_logging
from cn_stock_mcp.server.transport import TransportApp
from cn_stock_mcp.server.stdio_check import verify_stdio
from cn_stock_mcp.infra.json_utils import dumps_json


def _installed_docs_path() -> Path | None:
    """Find the deployment documents belonging to the actual imported runtime."""
    module = Path(__file__).resolve()
    marker = ("share", "cn-stock-mcp", "docs", "CUSTOMER_DEPLOYMENT.md")
    try:
        installed = metadata.distribution("cn-stock-mcp")
    except metadata.PackageNotFoundError:
        installed = None
    if installed is not None and installed.locate_file("cn_stock_mcp/main.py").resolve() == module:
        for record in installed.files or ():
            if record.anchor or PureWindowsPath(str(record)).anchor:
                continue
            if tuple(record.parts[-len(marker):]) == marker:
                path = installed.locate_file(record).resolve()
                if path.is_file():
                    return path.parent
        # A stray installation in sys.prefix cannot stand in for this wheel.
        return None

    source_root = module.parents[2]
    if module == source_root / "src" / "cn_stock_mcp" / "main.py":
        docs = source_root / "docs"
        if (docs / marker[-1]).is_file():
            return docs
    return None


def _doctor(include_network: bool = False, json_output: bool = False) -> int:
    settings = get_settings()
    app = TransportApp()
    network_app = None
    if include_network and "provider_health" not in app.server.tools:
        # Keep provider_health hidden from the retail tool list while making it
        # available to the explicit diagnostic command.
        network_app = TransportApp(profile_override="full")
    report = collect_doctor_report(
        settings=settings,
        app=app,
        include_network=include_network,
        network_app=network_app,
    )
    print(render_doctor_json(report) if json_output else render_doctor_report(report))
    return report.exit_code


def _doctor_stdio(*, json_output: bool = False) -> int:
    """Verify the local MCP transport without a valid provider request."""
    try:
        registry = TransportApp().server
        with open(os.devnull, "w", encoding="utf-8") as errlog:
            details = anyio.run(partial(
                verify_stdio,
                command=sys.executable,
                args=["-m", "cn_stock_mcp.main", "--stdio"],
                expected_server=registry.name,
                expected_version=registry.version,
                expected_tools=len(registry.tools),
                expected_tool_names=frozenset(registry.tools),
                timeout_seconds=15,
                errlog=errlog,
            ))
        details["tool_names"] = sorted(registry.tools)
    except TimeoutError:
        details = {"error_code": "MCP_STDIO_TIMEOUT", "message": "Local MCP stdio check timed out"}
    except AssertionError as exc:
        # Verifier assertion messages are controlled or come only from the local package.
        details = {"error_code": "MCP_STDIO_CONTRACT", "message": str(exc)}
    except Exception:
        details = {"error_code": "MCP_STDIO_SUBPROCESS", "message": "Could not confirm the local MCP subprocess handshake"}
    success = "error_code" not in details
    if json_output:
        print(dumps_json({"success": success, "checks": details}, indent=2))
    elif success:
        print(f'MCP stdio OK: {details["server"]} {details["version"]}, '
              f'{details["tool_count"]} tools, protocol {details["protocol_version"]}')
    else:
        print(f'{details["error_code"]}: {details["message"]}', file=sys.stderr)
    return 0 if success else 1


def _reject_json_constant(_value: str) -> None:
    raise ValueError("Non-finite numbers are not JSON")


def _parse_json_float(value: str) -> float:
    parsed = float(value)
    if not isfinite(parsed):
        raise ValueError("JSON number is outside the finite floating-point range")
    return parsed


def _load_cli_json(text: str):
    return json.loads(text, parse_constant=_reject_json_constant, parse_float=_parse_json_float)


_MAX_PAYLOAD_FILE_BYTES = 1024 * 1024


def _read_payload_file(path: str, *, label: str) -> str:
    """Read a bounded UTF-8 file or standard input without echoing its contents."""
    try:
        if path == "-":
            data = sys.stdin.buffer.read(_MAX_PAYLOAD_FILE_BYTES + 1)
        else:
            source = Path(path)
            if not source.is_file():
                raise OSError
            with source.open("rb") as stream:
                data = stream.read(_MAX_PAYLOAD_FILE_BYTES + 1)
    except (OSError, ValueError):
        raise ValueError(f"Cannot read {label.lower()} file or standard input") from None
    if len(data) > _MAX_PAYLOAD_FILE_BYTES:
        raise ValueError(f"{label} file or standard input exceeds 1 MiB")
    try:
        return data.decode("utf-8-sig")
    except UnicodeError:
        raise ValueError(f"{label} must use UTF-8 encoding") from None


def _read_preflight_payload(inline: str | None, path: str | None) -> dict:
    """Read a validation JSON object with errors safe to print."""
    text = _read_payload_file(path, label="Validation payload") if path is not None else (inline if inline is not None else "{}")
    try:
        payload = _load_cli_json(text)
    except (ValueError, RecursionError):
        payload = None
    if not isinstance(payload, dict):
        raise ValueError("Invalid validation payload JSON; provide a JSON object")
    return payload


def _report_invalid_settings(args: argparse.Namespace, exc: Exception) -> None:
    message = "Invalid runtime settings; check the environment and local .env"
    if isinstance(exc, ValidationError):
        fields = sorted({
            loc[0] for detail in exc.errors(include_input=False, include_context=False, include_url=False)
            if (loc := detail["loc"]) and loc[0] in Settings.model_fields
        })
        if fields:
            message += ": " + ", ".join(fields)
    error = {"error_code": "INVALID_SETTINGS", "message": message}
    if args.doctor_stdio and args.json:
        print(dumps_json({"success": False, "checks": error}, indent=2))
    elif (args.doctor or args.doctor_network) and args.json:
        print(render_doctor_json(DoctorReport(
            title="cn-stock-mcp doctor", version=__version__,
            checks=[DoctorCheck("FAIL", "settings", message)],
        )))
    elif args.validate_tool is not None:
        print(dumps_json({"valid": False, "error": error}, indent=2))
    else:
        print(f"{error['error_code']}: {message}", file=sys.stderr)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="cn-stock-mcp")
    parser.add_argument("--version", action="store_true", help="Print version and exit")
    parser.add_argument("--doctor", action="store_true", help="Run local self-check and exit")
    parser.add_argument("--doctor-network", action="store_true", help="Run local self-check plus upstream network/provider verification")
    parser.add_argument("--doctor-stdio", action="store_true", help="Verify local MCP stdio handshake, tool registry and error response")
    parser.add_argument("--json", action="store_true", help="Render doctor output as JSON")
    parser.add_argument("--list-tools", action="store_true", help="List registered tools")
    parser.add_argument("--describe-tool", type=str, help="Describe one registered tool and its input schema")
    parser.add_argument("--tool", type=str, help="Tool name to invoke")
    parser.add_argument("--validate-tool", metavar="NAME", help="Validate a tool payload offline without invoking it")
    parser.add_argument("--payload", type=str, help="Inline JSON payload for tool invocation or validation")
    parser.add_argument("--payload-file", metavar="PATH",
                        help="For --tool (invokes the tool) or --validate-tool (offline): UTF-8 JSON file, or - for stdin")
    parser.add_argument("--stdio", action="store_true", help="Run MCP stdio transport")
    parser.add_argument("--init-config", action="store_true", help="Create the user token configuration template")
    parser.add_argument("--docs-path", action="store_true", help="Print the installed customer documentation directory")
    args = parser.parse_args(argv)

    if args.doctor_stdio:
        if any((args.tool is not None, args.stdio, args.doctor_network, args.doctor, args.version,
                args.list_tools, args.describe_tool is not None, args.init_config, args.docs_path,
                args.validate_tool is not None, args.payload_file is not None, args.payload is not None)):
            parser.error("--doctor-stdio cannot be combined with another command or payload")

    if args.payload_file is not None:
        if args.tool is None and args.validate_tool is None:
            parser.error("--payload-file requires --tool or --validate-tool")
        if args.payload is not None:
            parser.error("--payload-file cannot be combined with --payload")
        if args.tool is not None and any((
            args.stdio, args.doctor_network, args.doctor, args.version, args.list_tools,
            args.describe_tool is not None, args.init_config, args.docs_path, args.validate_tool is not None,
        )):
            parser.error("--tool with --payload-file cannot be combined with another command")

    if args.validate_tool is not None:
        if any((args.tool is not None, args.stdio, args.doctor_network, args.doctor, args.version,
                args.list_tools, args.describe_tool is not None, args.init_config, args.docs_path)):
            parser.error("--validate-tool cannot be combined with another command")

    # Keep offline recovery information available even if runtime settings
    # are invalid. argparse has already handled --help without loading them.
    if args.version:
        print(__version__)
        return
    if args.docs_path and not args.init_config:
        docs_path = _installed_docs_path()
        if docs_path is None:
            print("Customer documentation directory was not found", file=sys.stderr)
            raise SystemExit(2)
        print(docs_path)
        return

    try:
        settings = get_settings()
    except (ValidationError, SettingsError, UnicodeError) as exc:
        _report_invalid_settings(args, exc)
        raise SystemExit(1) from None
    setup_logging(settings.log_level)

    if args.doctor_stdio:
        raise SystemExit(_doctor_stdio(json_output=args.json))

    if args.validate_tool is not None:
        try:
            payload = _read_preflight_payload(args.payload, args.payload_file)
        except ValueError as exc:
            result = {"valid": False, "error": {
                "error_code": "INVALID_ARGUMENT",
                "message": str(exc),
            }}
        else:
            result = TransportApp().server.validate_tool(args.validate_tool, payload)
        print(dumps_json(result, indent=2))
        if not result["valid"]:
            raise SystemExit(2)
        return

    if args.init_config:
        try:
            path, created = initialize_user_config()
        except ConfigDestinationError as exc:
            print(f"Config initialization failed: {exc}", file=sys.stderr)
            raise SystemExit(1) from None
        except OSError:
            print("Could not initialize the user config; check the destination filename and folder permissions.", file=sys.stderr)
            raise SystemExit(1) from None
        state = "created" if created else "already exists"
        print(f"User config {state}: {path}")
        print("Add your Zhitu token to this file manually; it will not be echoed by cn-stock-mcp.")
        return

    if args.doctor_network:
        if args.json:
            raise SystemExit(_doctor(include_network=True, json_output=True))
        raise SystemExit(_doctor(include_network=True))

    if args.doctor:
        if args.json:
            raise SystemExit(_doctor(include_network=False, json_output=True))
        raise SystemExit(_doctor(include_network=False))

    app = TransportApp()

    if args.stdio:
        app.run_stdio()
        return

    if args.list_tools:
        print(dumps_json(app.list_tools(detailed=args.json), indent=2))
        return

    if args.describe_tool is not None:
        description = app.describe_tool(args.describe_tool)
        if description is None:
            print(
                dumps_json(
                    {
                        "error_code": "TOOL_NOT_FOUND",
                        "message": f"Tool not found: {args.describe_tool}",
                    },
                    indent=2,
                )
            )
            raise SystemExit(2)
        print(dumps_json(description, indent=2))
        return

    if args.tool is not None:
        text = args.payload if args.payload is not None else "{}"
        if args.payload_file is not None:
            try:
                text = _read_payload_file(args.payload_file, label="Tool payload")
            except ValueError as exc:
                print(str(exc), file=sys.stderr)
                raise SystemExit(2) from None
        try:
            payload = _load_cli_json(text)
        except (ValueError, RecursionError):
            print("Invalid --payload JSON; provide a JSON object", file=sys.stderr)
            raise SystemExit(2)
        if not isinstance(payload, dict):
            print("Invalid --payload JSON; the top-level value must be an object", file=sys.stderr)
            raise SystemExit(2)
        if not app.run_stdio_once(args.tool, payload):
            raise SystemExit(1)
        return

    print("cn-stock-mcp ready")


if __name__ == "__main__":
    main()
