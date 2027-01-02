from __future__ import annotations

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
            return {"success": True, "error": None, "data": {"overall": "ok", "checks": [
                {"name": name, "status": "ok"} for name in (
                    "zhitu_token", "zhitu_quote_index", "zhitu_history_index", "zhitu_orderbook_star",
                    "akshare_search_stock", "akshare_history_stock",
                )
            ]}}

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


@pytest.mark.parametrize("payload", [
    '{"watchlist_name":"synthetic-private-input","min_return":NaN}',
    '{"watchlist_name":"synthetic-private-input","min_return":Infinity}',
    '{"watchlist_name":"synthetic-private-input","min_return":-Infinity}',
    '{"watchlist_name":"synthetic-private-input","min_return":1e999}',
    '{"watchlist_name":"synthetic-private-input","nested":[{"value":-1e999}]}',
    "",
    '{"nested":' + "[" * 128 + "0" + "]" * 128 + "}",
    '{"watchlist_name":"synthetic-private-input","nested":' + "[" * 2000 + "0" + "]" * 2000 + "}",
], ids=["nan", "infinity", "negative-infinity", "overflow", "nested-overflow", "empty", "depth-limit", "excessive-depth"])
def test_one_shot_rejects_invalid_json_before_dispatch(monkeypatch, capsys, payload):
    constructions = []

    class NoDispatch:
        def __init__(self):
            constructions.append(True)

        def run_stdio_once(self, *_args, **_kwargs):
            pytest.fail("invalid JSON must not dispatch a tool")

    monkeypatch.setattr(cli, "TransportApp", NoDispatch)
    with pytest.raises(SystemExit) as exc:
        cli.main(["--tool", "watchlist_review", "--payload", payload])
    assert exc.value.code == 2
    output = capsys.readouterr()
    assert output.out == ""
    assert "Invalid --payload JSON" in output.err
    assert "synthetic-private-input" not in output.err
    assert "Traceback" not in output.err
    assert constructions == []


@pytest.mark.parametrize(("arguments", "expected"), [
    ([], {}),
    (["--payload", "{}"], {}),
    (["--payload", '{"min_return":0,"max_return":1.25e1,"exact":9007199254740993}'],
     {"min_return": 0, "max_return": 12.5, "exact": 9007199254740993}),
])
def test_one_shot_accepts_finite_json_without_replacing_values(monkeypatch, arguments, expected):
    calls = []

    class SyntheticApp:
        def run_stdio_once(self, name, payload):
            calls.append((name, payload))

    monkeypatch.setattr(cli, "TransportApp", SyntheticApp)
    cli.main(["--tool", "watchlist_review", *arguments])
    assert calls == [("watchlist_review", expected)]


def test_one_shot_accepts_document_at_container_limit(monkeypatch):
    calls = []

    class SyntheticApp:
        def run_stdio_once(self, name, payload):
            calls.append((name, payload))

    monkeypatch.setattr(cli, "TransportApp", SyntheticApp)
    cli.main(["--tool", "watchlist_review", "--payload",
              '{"nested":' + "[" * 127 + "0" + "]" * 127 + "}"])
    assert len(calls) == 1
    node = calls[0][1]["nested"]
    for _ in range(127):
        assert isinstance(node, list) and len(node) == 1
        node = node[0]
    assert node == 0


@pytest.mark.parametrize("arguments", [["--help"], ["--version"], ["--docs-path"]])
def test_recovery_commands_do_not_read_invalid_runtime_settings(monkeypatch, tmp_path, capsys, arguments):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CACHE_TTL_QUOTE_SECONDS", "synthetic-private-invalid-setting")
    monkeypatch.setattr(cli, "_installed_docs_path", lambda: tmp_path)
    def forbidden():
        pytest.fail("recovery command must not load runtime settings")
    monkeypatch.setattr(cli, "get_settings", forbidden)
    if arguments == ["--help"]:
        with pytest.raises(SystemExit) as exc:
            cli.main(arguments)
        assert exc.value.code == 0
        assert "usage:" in capsys.readouterr().out
    else:
        cli.main(arguments)
        expected = __import__("cn_stock_mcp").__version__ if arguments == ["--version"] else str(tmp_path)
        assert capsys.readouterr().out.strip() == expected


@pytest.mark.parametrize("arguments", [["--doctor", "--json"], ["--doctor-network", "--json"],
                                         ["--doctor"], ["--stdio"], ["--list-tools"],
                                         ["--tool", "no_such_fixture", "--payload", "{}"], ["--init-config"]])
@pytest.mark.parametrize("source", ["environment", "dotenv-validation", "dotenv-unreadable"])
def test_invalid_settings_fail_with_bounded_diagnostics(monkeypatch, tmp_path, capsys, arguments, source):
    import json

    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("CACHE_TTL_QUOTE_SECONDS", raising=False)
    if source == "environment":
        monkeypatch.setenv("CACHE_TTL_QUOTE_SECONDS", "synthetic-private-invalid-setting")
    elif source == "dotenv-validation":
        (tmp_path / ".env").write_text("CACHE_TTL_QUOTE_SECONDS=synthetic-private-invalid-setting\n", encoding="utf-8")
    else:
        (tmp_path / ".env").write_bytes(b"CACHE_TTL_QUOTE_SECONDS=synthetic-private-invalid-setting\xff")
    def forbidden(*_args, **_kwargs):
        pytest.fail("invalid settings must not construct a transport")
    monkeypatch.setattr(cli, "TransportApp", forbidden)
    monkeypatch.setattr(cli, "initialize_user_config", forbidden)

    with pytest.raises(SystemExit) as exc:
        cli.main(arguments)
    assert exc.value.code == 1
    out, err = capsys.readouterr()
    assert "synthetic-private-invalid-setting" not in out + err
    assert "Traceback" not in out + err
    if "--json" in arguments:
        assert not err
        report = json.loads(out)
        assert report["result"] == "FAIL" and report["exit_code"] == 1
        assert report["checks"][0]["name"] == "settings"
        assert "INVALID_SETTINGS" in report["checks"][0]["detail"]
        diagnostic = report["checks"][0]["detail"]
    elif "--doctor" in arguments:
        assert not err and "Doctor result: FAIL" in out
        diagnostic = out
    else:
        assert not out and "INVALID_SETTINGS" in err
        diagnostic = err
    if source != "dotenv-unreadable":
        assert "cache_ttl_quote_seconds" in diagnostic


@pytest.mark.parametrize("flag", ["--tool", "--describe-tool"])
@pytest.mark.parametrize("name", ["", "   "])
def test_explicit_empty_tool_never_reports_ready(monkeypatch, capsys, flag, name):
    def forbidden(*_args, **_kwargs):
        pytest.fail("an empty tool name must not construct a transport")
    monkeypatch.setattr(cli, "TransportApp", forbidden)
    with pytest.raises(SystemExit) as exc:
        cli.main([flag, name])
    assert exc.value.code == 2
    out, err = capsys.readouterr()
    assert "ready" not in out + err
    assert "tool" in (out + err).lower()
