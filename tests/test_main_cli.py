from __future__ import annotations

import os

import pytest

from cn_stock_mcp import main as cli


def test_main_version_flag(capsys):
    cli.main(["--version"])
    captured = capsys.readouterr()
    assert captured.out.strip() == __import__("cn_stock_mcp").__version__


def test_main_doctor_flag_dispatches_without_network(monkeypatch):
    called: dict[str, bool] = {}

    def fake_doctor(*, include_network: bool = False) -> int:
        called["include_network"] = include_network
        return 0

    monkeypatch.setattr(cli, "_doctor", fake_doctor)

    with pytest.raises(SystemExit) as exc:
        cli.main(["--doctor"])

    assert exc.value.code == 0
    assert called == {"include_network": False}


def test_main_doctor_network_flag_dispatches_and_propagates_exit_code(monkeypatch):
    called: dict[str, bool] = {}

    def fake_doctor(*, include_network: bool = False) -> int:
        called["include_network"] = include_network
        return 1

    monkeypatch.setattr(cli, "_doctor", fake_doctor)

    with pytest.raises(SystemExit) as exc:
        cli.main(["--doctor-network"])

    assert exc.value.code == 1
    assert called == {"include_network": True}


def test_main_doctor_json_dispatches_json_output(monkeypatch):
    called: dict[str, bool] = {}

    def fake_doctor(*, include_network: bool = False, json_output: bool = False) -> int:
        called["include_network"] = include_network
        called["json_output"] = json_output
        return 0

    monkeypatch.setattr(cli, "_doctor", fake_doctor)

    with pytest.raises(SystemExit) as exc:
        cli.main(["--doctor", "--json"])

    assert exc.value.code == 0
    assert called == {"include_network": False, "json_output": True}


def test_doctor_network_keeps_hidden_provider_health_available(monkeypatch, capsys):
    class _Server:
        def __init__(self, full=False):
            self.tools = {"provider_health": object()} if full else {"stock_quote": object()}

    class _App:
        def __init__(self, profile_override=None):
            self.server = _Server(profile_override == "full")

        def list_tools(self):
            return [{"name": name} for name in self.server.tools]

        def call_tool(self, name, payload):
            assert name == "provider_health"
            return {"success": True, "error": None}

    class _Settings:
        mcp_server_name = "cn-stock-mcp"
        mcp_server_version = "0.2.0"

        def resolve_zhitu_tokens(self):
            return ["configured-but-never-printed"]

        def zhitu_token_config_status(self):
            return {"path": "config.json", "status": "ok", "message": "token config parsed"}

    monkeypatch.setattr(cli, "get_settings", lambda: _Settings())
    monkeypatch.setattr(cli, "TransportApp", _App)

    assert cli._doctor(include_network=True, json_output=True) == 0
    output = capsys.readouterr().out
    assert '"provider_health"' in output


def test_main_list_tools_json_requests_detailed_catalog(monkeypatch, capsys):
    class _App:
        def list_tools(self, detailed=False):
            assert detailed is True
            return [{"name": "stock_snapshot", "input_schema": {}}]

    monkeypatch.setattr(cli, "TransportApp", _App)

    cli.main(["--list-tools", "--json"])

    assert '"stock_snapshot"' in capsys.readouterr().out


def test_main_describe_tool_prints_catalog_entry(monkeypatch, capsys):
    class _App:
        def describe_tool(self, name):
            assert name == "stock_quote"
            return {"name": name, "description": "quote"}

    monkeypatch.setattr(cli, "TransportApp", _App)

    cli.main(["--describe-tool", "stock_quote"])

    assert '"name": "stock_quote"' in capsys.readouterr().out



@pytest.mark.parametrize("tool", ["", "no_such_local_tool"], ids=["blank", "unknown"])
def test_main_describe_missing_tool_prints_json_and_fails(tool, capsys):
    import json

    with pytest.raises(SystemExit) as exc:
        cli.main(["--describe-tool", tool])
    assert exc.value.code == 2
    assert json.loads(capsys.readouterr().out)["error_code"] == "TOOL_NOT_FOUND"


@pytest.mark.parametrize("tool", ["", "no_such_local_tool"], ids=["blank", "unknown"])
def test_main_call_missing_tool_prints_json_and_fails(tool, capsys):
    import json

    with pytest.raises(SystemExit) as exc:
        cli.main(["--tool", tool, "--payload", "{}"])
    assert exc.value.code == 1
    result = json.loads(capsys.readouterr().out)
    assert result["success"] is False
    assert result["error"]["error_code"] == "TOOL_NOT_FOUND"


def test_main_without_command_prints_ready(capsys):
    cli.main([])
    assert capsys.readouterr().out == "cn-stock-mcp ready\n"


def test_main_docs_path_prints_customer_docs_location(monkeypatch, capsys, tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "CUSTOMER_DEPLOYMENT.md").write_text("# docs", encoding="utf-8")
    monkeypatch.setattr(cli, "_installed_docs_path", lambda: docs)

    cli.main(["--docs-path"])

    assert str(docs) in capsys.readouterr().out


def test_main_rejects_invalid_tool_payload_without_echoing_input(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["--tool", "stock_quote", "--payload", "not-json-SECRET_TOKEN"])

    assert exc.value.code == 2
    assert "SECRET_TOKEN" not in capsys.readouterr().err


def test_offline_preflight_uses_registry_without_calling_tool(monkeypatch, capsys):
    import json

    from cn_stock_mcp.server.mcp_server import create_server

    registry = create_server(profile_override="retail_v1_preview")
    tool = registry.tools["stock_quote"]
    def never_run(_request):
        pytest.fail("validation must never call the tool handler")
    tool.handler = never_run
    monkeypatch.setattr(cli, "TransportApp", lambda: type("App", (), {"server": registry})())

    cli.main(["--validate-tool", "stock_quote", "--payload",
              '{"symbols":["600519.SH"],"max_quote_age_seconds":180}'])
    assert json.loads(capsys.readouterr().out) == {"valid": True, "tool": "stock_quote"}

    with pytest.raises(SystemExit) as exc:
        cli.main(["--validate-tool", "provider_health"])
    assert exc.value.code == 2
    assert json.loads(capsys.readouterr().out)["error"]["error_code"] == "TOOL_NOT_FOUND"


def test_offline_preflight_warns_about_ignored_keys_without_echoing_them(monkeypatch, capsys):
    import json

    from cn_stock_mcp.server.mcp_server import create_server

    registry = create_server(profile_override="retail_v1_preview")

    def never_run(_request):
        pytest.fail("preflight must not execute the tool")

    registry.tools["stock_quote"].handler = never_run
    monkeypatch.setattr(cli, "TransportApp", lambda: type("App", (), {"server": registry})())
    cli.main(["--validate-tool", "stock_quote", "--payload", json.dumps({
        "symbols": ["600519.SH"], "max_quote_age_second": 180,
        "PRIVATE_KEY_NAME": {"nested": "PRIVATE_VALUE"},
    })])
    output = capsys.readouterr()
    assert output.err == ""
    assert "PRIVATE_" not in output.out and "max_quote_age_second" not in output.out
    assert json.loads(output.out) == {
        "valid": True,
        "tool": "stock_quote",
        "warnings": [{
            "code": "UNKNOWN_ARGUMENTS_IGNORED",
            "count": 2,
            "message": "Unrecognized top-level arguments would be ignored; check --describe-tool.",
        }],
    }


def test_offline_preflight_does_not_flag_an_accepted_alias_or_extra():
    from pydantic import BaseModel, Field

    from cn_stock_mcp.server.mcp_server import MCPTool, create_server

    class AliasedRequest(BaseModel):
        value: int = Field(validation_alias="alternate")

    class ExtraRequest(BaseModel):
        model_config = {"extra": "allow"}

    registry = create_server(profile_override="retail_v1_preview")
    for model, payload in [(AliasedRequest, {"alternate": 0}), (ExtraRequest, {"extra_key": 0})]:
        registry.register_tool(MCPTool(
            name="fixture_tool", description="Synthetic only",
            input_model=model, handler=lambda _request: pytest.fail("preflight must not execute the tool"),
        ))
        assert registry.validate_tool("fixture_tool", payload) == {"valid": True, "tool": "fixture_tool"}


def test_offline_preflight_returns_schema_errors_without_echoing_input(capsys):
    import json

    args = ["--validate-tool", "stock_quote", "--payload"]
    with pytest.raises(SystemExit) as exc:
        cli.main([*args, '{"symbols":["600519.SH"],"fields":["UNTRUSTED_VALUE"]}'])
    result = capsys.readouterr()
    assert exc.value.code == 2
    assert "UNTRUSTED_VALUE" not in result.out + result.err
    assert json.loads(result.out)["error"]["details"] == [{"type": "value_error", "loc": []}]

    with pytest.raises(SystemExit) as exc:
        cli.main([*args, '{"symbols":["600519.SH"],"max_quote_age_seconds":0}'])
    assert exc.value.code == 2
    result = json.loads(capsys.readouterr().out)
    assert result["error"]["error_code"] == "INVALID_ARGUMENT"
    assert result["error"]["details"][0]["loc"] == ["max_quote_age_seconds"]


@pytest.mark.parametrize("payload", ('[1,2]', 'null', '{"count":NaN}', 'not-json-UNTRUSTED_VALUE'))
def test_offline_preflight_rejects_malformed_json_object(payload, capsys):
    import json

    with pytest.raises(SystemExit) as exc:
        cli.main(["--validate-tool", "stock_quote", "--payload", payload])
    assert exc.value.code == 2
    response = capsys.readouterr()
    assert "UNTRUSTED_VALUE" not in response.out + response.err
    assert json.loads(response.out)["error"]["error_code"] == "INVALID_ARGUMENT"


def test_offline_preflight_cannot_be_combined_with_network_action(monkeypatch, capsys):
    def never_run(**_kwargs):
        pytest.fail("validation must never call the network doctor")

    monkeypatch.setattr(cli, "_doctor", never_run)
    with pytest.raises(SystemExit) as exc:
        cli.main(["--validate-tool", "stock_quote", "--doctor-network"])
    assert exc.value.code == 2
    assert "cannot be combined" in capsys.readouterr().err


def test_offline_preflight_validates_utf8_bom_file(tmp_path, capsys):
    import json

    payload = tmp_path / "查询 参数.json"
    payload.write_text('{"symbols":["600519.SH"],"max_quote_age_seconds":180}', encoding="utf-8-sig")
    cli.main(["--validate-tool", "stock_quote", "--payload-file", str(payload)])
    assert json.loads(capsys.readouterr().out) == {"valid": True, "tool": "stock_quote"}


def test_offline_preflight_accepts_stdin(monkeypatch, capsys):
    import io
    import json
    import sys

    stream = io.TextIOWrapper(io.BytesIO(b'{"symbols":["600519.SH"],"max_quote_age_seconds":180}'))
    monkeypatch.setattr(sys, "stdin", stream)
    cli.main(["--validate-tool", "stock_quote", "--payload-file", "-"])
    assert json.loads(capsys.readouterr().out)["valid"] is True
    assert not stream.closed


@pytest.mark.parametrize("sample", (None, b"\xff\xff", b'{"symbol":UNTRUSTED_VALUE}', b" " * (1024 * 1024 + 1)))
def test_offline_preflight_reports_file_errors_without_echo(tmp_path, sample, capsys):
    import json

    payload = tmp_path / "PRIVATE_PATH.json"
    if sample is not None:
        payload.write_bytes(sample)
    with pytest.raises(SystemExit) as exc:
        cli.main(["--validate-tool", "stock_quote", "--payload-file", str(payload)])
    result = capsys.readouterr()
    assert exc.value.code == 2
    assert "PRIVATE_PATH" not in result.out + result.err
    assert "UNTRUSTED_VALUE" not in result.out + result.err
    assert json.loads(result.out)["error"]["error_code"] == "INVALID_ARGUMENT"


@pytest.mark.parametrize("args", (
    ["--payload-file", "-"],
    ["--validate-tool", "stock_quote", "--payload-file", "-", "--payload", "{}"],
    ["--tool", "stock_quote", "--payload-file", "-", "--payload", "{}"],
    ["--tool", "stock_quote", "--payload-file", "-", "--stdio"],
    ["--tool", "stock_quote", "--payload-file", "-", "--doctor-network"],
))
def test_offline_preflight_refuses_ambiguous_file_input(monkeypatch, args):
    def forbidden():
        pytest.fail("file mode must not instantiate transport on invalid command")
    monkeypatch.setattr(cli, "TransportApp", forbidden)
    with pytest.raises(SystemExit) as exc:
        cli.main(args)
    assert exc.value.code == 2


@pytest.mark.parametrize("from_stdin", [False, True])
def test_one_shot_tool_accepts_the_same_utf8_bom_payload_file_as_preflight(monkeypatch, tmp_path, from_stdin):
    import io
    import sys

    source = tmp_path / "查询 参数.json"
    text = '{"symbols":["600000.SH"],"provider":"zhitu"}'
    source.write_text(text, encoding="utf-8-sig")
    expected = {"symbols": ["600000.SH"], "provider": "zhitu"}
    calls = []

    class App:
        def run_stdio_once(self, name, payload):
            calls.append((name, payload))
            return True

    monkeypatch.setattr(cli, "TransportApp", App)
    stream = io.TextIOWrapper(io.BytesIO(source.read_bytes()))
    if from_stdin:
        monkeypatch.setattr(sys, "stdin", stream)
    cli.main(["--tool", "stock_quote", "--payload-file", "-" if from_stdin else str(source)])
    assert calls == [("stock_quote", expected)]
    assert not stream.closed


@pytest.mark.parametrize(("sample", "message"), [
    (None, "Cannot read tool payload file or standard input"),
    (b"PRIVATE_PAYLOAD" + bytes([255]), "Tool payload must use UTF-8 encoding"),
    (b'{"symbols": [PRIVATE_PAYLOAD]}', "Invalid --payload JSON; provide a JSON object"),
    (b"[]", "Invalid --payload JSON; the top-level value must be an object"),
    (b" " * (1024 * 1024 + 1), "Tool payload file or standard input exceeds 1 MiB"),
])
def test_one_shot_tool_rejects_invalid_file_without_dispatch_or_input_echo(
    monkeypatch, capsys, tmp_path, sample, message,
):
    class App:
        def run_stdio_once(self, *args):
            pytest.fail("invalid file must not dispatch a tool")

    monkeypatch.setattr(cli, "TransportApp", App)
    source = tmp_path / "PRIVATE_PATH.json"
    if sample is not None:
        source.write_bytes(sample)
    with pytest.raises(SystemExit) as exc:
        cli.main(["--tool", "stock_quote", "--payload-file", str(source)])
    result = capsys.readouterr()
    assert exc.value.code == 2
    assert not result.out
    assert message in result.err
    assert "PRIVATE_" not in result.err


def test_offline_preflight_stdin_size_limit(monkeypatch, capsys):
    import io
    import json
    import sys

    stream = io.TextIOWrapper(io.BytesIO(b" " * (1024 * 1024 + 1)))
    monkeypatch.setattr(sys, "stdin", stream)
    with pytest.raises(SystemExit) as exc:
        cli.main(["--validate-tool", "stock_quote", "--payload-file", "-"])
    assert exc.value.code == 2
    assert "1 MiB" in json.loads(capsys.readouterr().out)["error"]["message"]


def test_doctor_stdio_uses_real_subprocess_and_retail_profile(monkeypatch, capsys, tmp_path):
    import json

    from cn_stock_mcp.app.services.tool_profiles import RETAIL_V1_PREVIEW

    config = tmp_path / "retail-config.json"
    config.write_text('{"tool_profile":"retail_v1_preview"}', encoding="utf-8")
    monkeypatch.setenv("CN_STOCK_MCP_CONFIG", str(config))
    monkeypatch.delenv("TOOL_PROFILE", raising=False)
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit) as exc:
        cli.main(["--doctor-stdio", "--json"])
    assert exc.value.code == 0
    output = capsys.readouterr()
    result = json.loads(output.out)
    assert result["success"] is True
    assert result["checks"]["tool_count"] == 10
    assert result["checks"]["tool_names"] == sorted(RETAIL_V1_PREVIEW)
    assert result["checks"]["invalid_call_error"] == "INVALID_ARGUMENT"
    assert result["checks"]["successful_call"] is None
    assert "retail-config.json" not in output.out + output.err


@pytest.mark.skipif(os.name == "nt", reason="XDG is used by the POSIX config resolution path")
def test_doctor_stdio_keeps_xdg_config_root_in_the_real_subprocess(monkeypatch, capsys, tmp_path):
    import json

    from cn_stock_mcp.app.services.tool_profiles import RETAIL_V1_PREVIEW

    home = tmp_path / "home root"
    home.mkdir()
    xdg = tmp_path / "local config root"
    config = xdg / "cn-stock-mcp" / "config.json"
    config.parent.mkdir(parents=True)
    config.write_text('{"tool_profile":"retail_v1_preview"}', encoding="utf-8")
    for name in list(os.environ):
        if name.lower() in {"tool_profile", "zhitu_token_config_path", "cn_stock_mcp_config"}:
            monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(xdg))
    monkeypatch.chdir(tmp_path)

    with pytest.raises(SystemExit) as exc:
        cli.main(["--doctor-stdio", "--json"])
    output = capsys.readouterr()
    result = json.loads(output.out)
    assert result["success"] is True, result
    assert exc.value.code == 0
    assert result["checks"]["tool_names"] == sorted(RETAIL_V1_PREVIEW)
    assert result["checks"]["invalid_call_error"] == "INVALID_ARGUMENT"
    assert str(xdg) not in output.out + output.err


@pytest.mark.parametrize("exception,error_code", [
    (TimeoutError(), "MCP_STDIO_TIMEOUT"),
    (AssertionError("MCP tool names do not match"), "MCP_STDIO_CONTRACT"),
    (OSError("private subprocess detail"), "MCP_STDIO_SUBPROCESS"),
])
def test_doctor_stdio_reports_failure_without_subprocess_inputs(monkeypatch, exception, error_code, capsys):
    import json

    async def fail(**kwargs):
        assert kwargs["timeout_seconds"] == 15
        assert kwargs["expected_tool_names"]
        raise exception
    monkeypatch.setattr(cli, "verify_stdio", fail)
    with pytest.raises(SystemExit) as exc:
        cli.main(["--doctor-stdio", "--json"])
    assert exc.value.code == 1
    output = capsys.readouterr()
    payload = json.loads(output.out)
    assert payload["success"] is False
    assert payload["checks"]["error_code"] == error_code
    assert "private subprocess detail" not in output.out + output.err


def test_doctor_stdio_cannot_be_combined_with_network_action(monkeypatch, capsys):
    def forbidden(**_kwargs):
        pytest.fail("no doctor should run for conflicting actions")
    monkeypatch.setattr(cli, "_doctor", forbidden)
    monkeypatch.setattr(cli, "_doctor_stdio", forbidden)
    with pytest.raises(SystemExit) as exc:
        cli.main(["--doctor-stdio", "--doctor-network"])
    assert exc.value.code == 2
    assert "cannot be combined" in capsys.readouterr().err


def test_docs_path_tracks_active_wheel_records_outside_prefix(monkeypatch, tmp_path):
    from importlib.metadata import PackagePath
    from types import SimpleNamespace

    modules = tmp_path / "user" / "lib" / "python3.13" / "site-packages"
    package = modules / "cn_stock_mcp" / "main.py"
    package.parent.mkdir(parents=True)
    package.touch()
    record = PackagePath("../../../share/cn-stock-mcp/docs/CUSTOMER_DEPLOYMENT.md")
    delivered = (modules / record).resolve()
    delivered.parent.mkdir(parents=True)
    delivered.write_text("# installed from active user wheel", encoding="utf-8")
    stale = tmp_path / "prefix" / "share" / "cn-stock-mcp" / "docs" / delivered.name
    stale.parent.mkdir(parents=True)
    stale.write_text("# wrong runtime prefix", encoding="utf-8")
    monkeypatch.setattr(cli, "__file__", str(package))
    monkeypatch.setattr(cli.sys, "prefix", str(tmp_path / "prefix"))
    monkeypatch.setattr("importlib.metadata.distribution", lambda name: SimpleNamespace(
        files=[PackagePath("cn_stock_mcp/main.py"), PackagePath(stale.as_posix()), record],
        locate_file=lambda path: modules / path,
    ))
    assert cli._installed_docs_path() == delivered.parent
    delivered.unlink()
    assert cli._installed_docs_path() is None


def test_stdio_check_preserves_user_python_install_scheme_without_provider_credentials(monkeypatch):
    from cn_stock_mcp.server.stdio_check import _server_environment

    monkeypatch.setenv("PYTHONUSERBASE", "/fixture/custom-user-root")
    monkeypatch.setenv("XDG_CONFIG_HOME", "/fixture/custom-config-root")
    monkeypatch.setenv("UNRELATED_ENV_CANARY", "do-not-forward-arbitrary-environment")
    monkeypatch.setenv("PYTHONNOUSERSITE", "1")
    monkeypatch.setenv("ZHITU_TOKEN", "never-include-this")
    env = _server_environment()
    assert env["PYTHONUSERBASE"] == "/fixture/custom-user-root"
    assert env["XDG_CONFIG_HOME"] == "/fixture/custom-config-root"
    assert "UNRELATED_ENV_CANARY" not in env
    assert env["PYTHONNOUSERSITE"] == "1"
    assert "ZHITU_TOKEN" not in env and "never-include-this" not in env.values()


@pytest.mark.parametrize("tool,payload,error_code", [
    ("unknown_cli_test_tool", "{}", "TOOL_NOT_FOUND"),
    ("stock_quote", '{"symbols":[]}', "INVALID_ARGUMENT"),
])
def test_one_shot_tool_failure_preserves_json_and_returns_nonzero(monkeypatch, capsys, tool, payload, error_code):
    import json
    from cn_stock_mcp.server.transport import TransportApp

    monkeypatch.setattr(cli, "TransportApp", lambda: TransportApp(profile_override="retail_v1_preview"))
    with pytest.raises(SystemExit) as exc:
        cli.main(["--tool", tool, "--payload", payload])
    assert exc.value.code == 1
    value = json.loads(capsys.readouterr().out)
    assert value["success"] is False and value["error"]["error_code"] == error_code


def test_one_shot_tool_success_keeps_partial_evidence_and_calls_once(monkeypatch, capsys):
    import json
    from cn_stock_mcp.server.response_envelope import ok_response
    from cn_stock_mcp.server.transport import TransportApp

    calls = []

    def synthetic(self, name, payload):
        calls.append((name, payload))
        return ok_response({"partial_failure": True, "items": []})

    monkeypatch.setattr(TransportApp, "call_tool", synthetic)
    assert cli.main(["--tool", "stock_quote", "--payload", '{"symbols":["000001.SZ"]}']) is None
    assert calls == [("stock_quote", {"symbols": ["000001.SZ"]})]
    value = json.loads(capsys.readouterr().out)
    assert value["success"] is True and value["data"]["partial_failure"] is True


def test_recovery_commands_do_not_load_runtime_settings(monkeypatch, tmp_path, capsys):
    def fail():
        pytest.fail("recovery commands do not require runtime settings")

    monkeypatch.setattr(cli, "get_settings", fail)
    monkeypatch.setattr(cli, "_installed_docs_path", lambda: tmp_path)
    cli.main(["--version"])
    assert capsys.readouterr().out.strip() == __import__("cn_stock_mcp").__version__
    cli.main(["--docs-path"])
    assert capsys.readouterr().out.strip() == str(tmp_path)
    with pytest.raises(SystemExit) as exc:
        cli.main(["--help"])
    assert exc.value.code == 0


@pytest.mark.parametrize("arguments", [["--doctor", "--json"], ["--doctor-stdio", "--json"], ["--stdio"]])
def test_invalid_settings_diagnostic_is_bounded_and_keeps_stdio_clean(monkeypatch, capsys, arguments):
    import json
    from cn_stock_mcp.infra.config import Settings

    monkeypatch.setattr(cli, "get_settings", lambda: Settings(cache_ttl_quote_seconds="invalid-private-fixture", _env_file=None))
    with pytest.raises(SystemExit) as exc:
        cli.main(arguments)
    assert exc.value.code == 1
    captured = capsys.readouterr()
    assert "invalid-private-fixture" not in captured.out + captured.err
    if arguments == ["--stdio"]:
        assert not captured.out and "cache_ttl_quote_seconds" in captured.err
    else:
        value = json.loads(captured.out)
        if arguments[0] == "--doctor":
            assert value["result"] == "FAIL" and value["checks"][0]["name"] == "settings"
        else:
            assert value["success"] is False and value["checks"]["error_code"] == "INVALID_SETTINGS"
        assert "cache_ttl_quote_seconds" in captured.out


def test_one_shot_tool_prints_to_console_when_worker_still_redirects_stdout(monkeypatch, capsys):
    import json
    from contextlib import redirect_stdout
    from io import StringIO
    from threading import Event, Thread
    from cn_stock_mcp.server.response_envelope import ok_response
    from cn_stock_mcp.server.transport import TransportApp

    writing = Event()
    release = Event()
    worker_output = StringIO()

    def slow_provider():
        with redirect_stdout(worker_output):
            writing.set()
            release.wait(timeout=10)

    thread = Thread(target=slow_provider)

    def synthetic(self, name, payload):
        thread.start()
        assert writing.wait(timeout=5)
        return ok_response({"partial_failure": True, "errors": [{"error_code": "REQUEST_TIMEOUT"}]})

    monkeypatch.setattr(TransportApp, "call_tool", synthetic)
    try:
        assert cli.main(["--tool", "stock_snapshot", "--payload", '{"symbols":["000001.SZ"]}']) is None
        assert writing.is_set() and thread.is_alive()
    finally:
        release.set()
        thread.join(timeout=5)
    assert not thread.is_alive()
    value = json.loads(capsys.readouterr().out)
    assert value["success"] is True and value["data"]["partial_failure"] is True
    assert value["data"]["errors"][0]["error_code"] == "REQUEST_TIMEOUT"
    assert worker_output.getvalue() == ""


@pytest.mark.parametrize("number", ["NaN", "Infinity", "-Infinity", "1e999", "-1e999"])
def test_cli_preflight_and_one_shot_reject_nonfinite_filters_before_dispatch(monkeypatch, capsys, number):
    import json

    class NoDispatch:
        def run_stdio_once(self, *_args, **_kwargs):
            pytest.fail("invalid JSON must not dispatch a tool")

        @property
        def server(self):
            pytest.fail("invalid JSON must not reach schema validation")

    monkeypatch.setattr(cli, "TransportApp", NoDispatch)
    payload = '{"symbols":["000001.SZ"],"min_return":' + number + ',"watchlist_name":"synthetic private input"}'
    for mode in ("--validate-tool", "--tool"):
        with pytest.raises(SystemExit) as exc:
            cli.main([mode, "watchlist_review", "--payload", payload])
        output = capsys.readouterr()
        assert exc.value.code == 2
        assert "synthetic private input" not in output.out + output.err
        if mode == "--validate-tool":
            assert json.loads(output.out)["error"]["error_code"] == "INVALID_ARGUMENT"
        else:
            assert not output.out and "Invalid --payload JSON" in output.err


@pytest.mark.parametrize("flag", ["doctor", "doctor-stdio", "validate-tool", "stdio", "version"])
def test_invalid_configured_proxy_uses_safe_startup_diagnostics(monkeypatch, tmp_path, capsys, flag):
    import json

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CN_STOCK_MCP_CONFIG", str(tmp_path / "absent.json"))
    monkeypatch.setenv("PROVIDER_PROXY_URL", "malformed-synthetic-canary.invalid")
    if flag == "version":
        cli.main(["--version"])
        assert capsys.readouterr().out.strip() == __import__("cn_stock_mcp").__version__
        return

    arguments = [f"--{flag}"]
    if flag in {"doctor", "doctor-stdio"}:
        arguments.append("--json")
    if flag == "validate-tool":
        arguments.extend(["stock_quote", "--payload", '{"symbols":["600001.SH"]}'])

    with pytest.raises(SystemExit) as exc:
        cli.main(arguments)
    assert exc.value.code == 1
    out, err = capsys.readouterr()
    assert "malformed-synthetic-canary" not in out + err
    assert "Traceback" not in out + err

    if flag == "stdio":
        assert not out and "INVALID_SETTINGS" in err and "provider_proxy_url" in err
    else:
        assert not err
        report = json.loads(out)
        if flag == "doctor":
            assert report["result"] == "FAIL" and report["checks"][0]["name"] == "settings"
            assert "provider_proxy_url" in report["checks"][0]["detail"]
        else:
            details = report["checks"] if flag == "doctor-stdio" else report["error"]
            assert details["error_code"] == "INVALID_SETTINGS" and "provider_proxy_url" in details["message"]


@pytest.mark.parametrize("value", ["", "http://fixture.invalid:8080", "https://fixture.invalid:8443"])
def test_valid_explicit_proxy_values_are_not_rewritten(monkeypatch, tmp_path, value):
    from cn_stock_mcp.infra.config import Settings

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PROVIDER_PROXY_URL", value)
    assert Settings().provider_proxy_url == value
