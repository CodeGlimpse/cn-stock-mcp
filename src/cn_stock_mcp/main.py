from __future__ import annotations

import argparse
import json
import sys
from math import isfinite
from pathlib import Path

from pydantic import ValidationError
from pydantic_settings import SettingsError

from cn_stock_mcp import __version__
from cn_stock_mcp.app.services.doctor import (
    DoctorCheck, DoctorReport, collect_doctor_report, render_doctor_json, render_doctor_report,
)
from cn_stock_mcp.infra.config import ConfigDestinationError, Settings, get_settings, initialize_user_config
from cn_stock_mcp.infra.logging import setup_logging
from cn_stock_mcp.server.transport import TransportApp
from cn_stock_mcp.infra.json_utils import dumps_json


def _reject_json_constant(_value: str) -> None:
    raise ValueError("Non-finite numbers are not JSON")


def _parse_json_float(value: str) -> float:
    parsed = float(value)
    if not isfinite(parsed):
        raise ValueError("JSON number is outside the finite floating-point range")
    return parsed


_MAX_CLI_JSON_CONTAINERS = 128


def _load_cli_json(text: str):
    payload = json.loads(text, parse_constant=_reject_json_constant, parse_float=_parse_json_float)
    # CPython versions and decoders have different recursion limits. Bound
    # nested containers explicitly before sending the value to validation.
    pending = [(payload, 0)]
    while pending:
        value, depth = pending.pop()
        if isinstance(value, (dict, list)):
            if depth >= _MAX_CLI_JSON_CONTAINERS:
                raise ValueError("JSON container nesting limit exceeded")
            children = value.values() if isinstance(value, dict) else value
            pending.extend((child, depth + 1) for child in children)
    return payload


def _installed_docs_path() -> Path | None:
    """Locate customer documentation in a wheel install or source checkout."""

    candidates = [
        Path(sys.prefix) / "share" / "cn-stock-mcp" / "docs",
        Path(__file__).resolve().parents[2] / "docs",
    ]
    return next((path for path in candidates if (path / "CUSTOMER_DEPLOYMENT.md").is_file()), None)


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


def _report_invalid_settings(args: argparse.Namespace, exc: Exception) -> None:
    # Never stringify the exception: Pydantic errors may contain the input
    # value and dotenv I/O errors can contain private paths or raw bytes.
    message = "INVALID_SETTINGS: Check runtime environment variables and local .env"
    if isinstance(exc, ValidationError):
        fields = sorted({
            loc[0] for detail in exc.errors(include_input=False, include_context=False, include_url=False)
            if (loc := detail["loc"]) and loc[0] in Settings.model_fields
        })
        if fields:
            message += ": " + ", ".join(fields)
    if not args.init_config and not args.docs_path and (args.doctor or args.doctor_network):
        report = DoctorReport(
            title="cn-stock-mcp doctor", version=__version__,
            checks=[DoctorCheck("FAIL", "settings", message)],
        )
        if args.json:
            print(render_doctor_json(report))
        else:
            print(f"{report.title}\nversion: {report.version}\n\n[FAIL] settings: {message}\n"
                  "\nDoctor result: FAIL\n\nNext steps:\n- Correct the invalid settings, then rerun --doctor.")
    else:
        print(message, file=sys.stderr)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="cn-stock-mcp")
    parser.add_argument("--version", action="store_true", help="Print version and exit")
    parser.add_argument("--doctor", action="store_true", help="Run local self-check and exit")
    parser.add_argument("--doctor-network", action="store_true", help="Run local self-check plus upstream network/provider verification")
    parser.add_argument("--json", action="store_true", help="Render doctor output as JSON")
    parser.add_argument("--list-tools", action="store_true", help="List registered tools")
    parser.add_argument("--describe-tool", type=str, help="Describe one registered tool and its input schema")
    parser.add_argument("--tool", type=str, help="Tool name to invoke")
    parser.add_argument("--payload", type=str, help="Inline JSON payload for tool invocation")
    parser.add_argument("--stdio", action="store_true", help="Run MCP stdio transport")
    parser.add_argument("--init-config", action="store_true", help="Create the user token configuration template")
    parser.add_argument("--docs-path", action="store_true", help="Print the installed customer documentation directory")
    args = parser.parse_args(argv)

    if args.version:
        print(__version__)
        return

    # Help, version and documentation are recovery commands. They neither
    # load settings nor construct the transport, even if .env is broken.
    if args.docs_path and not args.init_config:
        docs_path = _installed_docs_path()
        if docs_path is None:
            print("Customer documentation directory was not found", file=sys.stderr)
            raise SystemExit(2)
        print(docs_path)
        return

    try:
        settings = get_settings()
    except (ValidationError, SettingsError, UnicodeError, OSError) as exc:
        _report_invalid_settings(args, exc)
        raise SystemExit(1) from None
    setup_logging(settings.log_level)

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

    # Preserve the precedence of the existing CLI modes. For a one-shot request,
    # reject malformed numbers before constructing a transport or dispatching.
    if not (args.stdio or args.list_tools) and args.describe_tool is not None and not args.describe_tool.strip():
        print(dumps_json({"error_code": "TOOL_NOT_FOUND", "message": "Provide a nonempty tool name"}, indent=2))
        raise SystemExit(2)
    if args.tool is not None and not (args.stdio or args.list_tools or args.describe_tool is not None):
        if not args.tool.strip():
            print("INVALID_ARGUMENT: --tool requires a nonempty tool name", file=sys.stderr)
            raise SystemExit(2)
        try:
            payload = _load_cli_json(args.payload if args.payload is not None else "{}")
        except (ValueError, RecursionError):
            print("Invalid --payload JSON; provide a JSON object", file=sys.stderr)
            raise SystemExit(2) from None
        if not isinstance(payload, dict):
            print("Invalid --payload JSON; the top-level value must be an object", file=sys.stderr)
            raise SystemExit(2)
        TransportApp().run_stdio_once(args.tool, payload)
        return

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

    print("cn-stock-mcp ready")


if __name__ == "__main__":
    main()
