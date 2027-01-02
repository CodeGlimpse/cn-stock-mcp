import pytest

from cn_stock_mcp.infra.security import redact_sensitive_text, redact_sensitive_value
from cn_stock_mcp.app.services.error_mapper import serialize_exception


def test_redact_sensitive_text_removes_query_and_assignment_values():
    value = "https://api.example.test?q=1&token=TOKEN_A api_key=KEY_A"

    result = redact_sensitive_text(value, secrets=["TOKEN_A"])

    assert "TOKEN_A" not in result
    assert "KEY_A" not in result
    assert "token=<redacted>" in result


def test_redact_sensitive_text_does_not_change_normal_diagnostics():
    assert redact_sensitive_text("bars=2") == "bars=2"


def test_redact_sensitive_text_handles_json_keys_bearer_and_access_token():
    value = '{"access_token":"ACCESS", "authorization":"Bearer SECRET", "ok": "x"}'

    result = redact_sensitive_text(value)

    assert "ACCESS" not in result
    assert "Bearer SECRET" not in result
    assert '"ok": "x"' in result


def test_redact_sensitive_text_masks_percent_encoded_secret():
    result = redact_sensitive_text("https://example.test/?token=abc%2B123", ["abc+123"])

    assert "abc%2B123" not in result
    assert "<redacted>" in result


def test_redact_sensitive_value_does_not_echo_nested_secret_fields():
    result = redact_sensitive_value(
        {"zhitu_token": "TOKEN", "nested": {"api_key": "KEY", "count": 1}}
    )

    assert result["zhitu_token"] != "TOKEN"
    assert result["nested"]["api_key"] == "<redacted>"
    assert result["nested"]["count"] == 1


def test_exception_mapper_removes_known_token_even_without_label(monkeypatch, tmp_path):
    monkeypatch.setenv("CN_STOCK_MCP_CONFIG", str(tmp_path / "missing.json"))
    monkeypatch.setenv("ZHITU_TOKEN", "UNLABELED_SECRET_VALUE")

    result = serialize_exception(RuntimeError("failed UNLABELED_SECRET_VALUE upstream"))

    assert "UNLABELED_SECRET_VALUE" not in result["message"]


def test_cli_log_handler_never_emits_raw_transport_or_credential_urls(monkeypatch, capsys):
    import logging

    from cn_stock_mcp.infra.logging import log_event, setup_logging

    root = logging.getLogger()
    monkeypatch.setattr(root, "handlers", [])
    monkeypatch.setattr(root, "level", root.level)
    setup_logging("DEBUG")

    markers = ["synthetic-query-secret", "synthetic-proxy-secret", "synthetic-header-secret", "synthetic-fragment-secret"]
    for name in ("httpx", "httpcore.http11", "httpx2", "httpcore2", "urllib3.connectionpool"):
        logger = logging.getLogger(name)
        logger.info("HTTP Request: GET https://fixture.invalid/quote?token=%s", markers[0])
        logger.debug("headers=%r", [(b"x-fixture", markers[2])])
    app = logging.getLogger("cn_stock_mcp.fixture")
    try:
        raise RuntimeError(
            f"https://fixture-user:{markers[1]}@fixture.invalid/connect?signature={markers[0]}#{markers[3]}"
        )
    except RuntimeError:
        app.exception("synthetic operation failed")
    log_event(app, "tool_call_success", request_id="req_fixture", tool="stock_orderbook")
    captured = capsys.readouterr()
    assert not captured.out
    assert all(marker not in captured.err for marker in markers)
    assert "HTTP Request" not in captured.err and "headers=" not in captured.err
    assert "synthetic operation failed" in captured.err and "<redacted-url>" in captured.err
    assert "tool_call_success" in captured.err and "req_fixture" in captured.err

@pytest.mark.parametrize("log_level", ["INFO", "DEBUG"])
def test_real_cli_quote_does_not_log_mock_transport_token(tmp_path, log_level):
    """Exercise the normal CLI, router, real provider and HTTPX logger without network."""
    import json
    import os
    from pathlib import Path
    import subprocess
    import sys

    import cn_stock_mcp

    token = "synthetic-cli-transport-token"
    # A fresh process avoids pytest's handlers and previous settings. It uses
    # the exact imported runtime, never the caller's real provider credentials.
    env = {
        key: value for key, value in os.environ.items()
        if key.upper() in {"PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "TEMP", "TMP", "LANG", "LC_ALL"}
    }
    env.update({
        "HOME": str(tmp_path), "USERPROFILE": str(tmp_path),
        "XDG_CONFIG_HOME": str(tmp_path), "LOCALAPPDATA": str(tmp_path),
        "CN_STOCK_MCP_CONFIG": str(tmp_path / "missing.json"),
        "PYTHONPATH": str(Path(cn_stock_mcp.__file__).resolve().parents[1]),
        "PYTHONUTF8": "1", "ZHITU_TOKEN": token, "ZHITU_ENABLED": "true",
        "ZHITU_BASE_URL": "https://fixture.invalid", "AKSHARE_ENABLED": "false",
        "ENABLE_PROVIDER_FALLBACK": "false", "PROVIDER_TRUST_ENV": "false",
        "LOG_LEVEL": log_level, "TOOL_PROFILE": "retail_v1_preview",
    })
    program = """
import json
import os
import socket
import httpx
from cn_stock_mcp.providers import zhitu_provider
from cn_stock_mcp.main import main

def no_network(*args, **kwargs):
    raise AssertionError("network is forbidden in this synthetic CLI test")
socket.socket.connect = socket.socket.connect_ex = socket.getaddrinfo = no_network

paths = []
def mock(request):
    assert request.url.host == "fixture.invalid"
    assert request.url.params["token"] == os.environ["ZHITU_TOKEN"]
    paths.append(request.url.path)
    if request.url.path == "/hs/real/ssjy/600519":
        return httpx.Response(200, json={"p": 10.5, "t": "2026-01-05 15:00:00", "yc": 10.0})
    if request.url.path == "/hs/list/all":
        return httpx.Response(200, json=[{"dm": "600519", "mc": "synthetic-only", "jys": "sh"}])
    raise AssertionError("unexpected fixture request")
zhitu_provider.build_http_client = lambda *args, **kwargs: httpx.Client(transport=httpx.MockTransport(mock), trust_env=False)
main(["--tool", "stock_quote", "--payload", json.dumps({"symbols": ["600519.SH"], "sec_type": "stock", "provider": "zhitu"})])
assert "/hs/real/ssjy/600519" in paths
"""
    completed = subprocess.run(
        [sys.executable, "-c", program], cwd=tmp_path, env=env,
        capture_output=True, text=True, encoding="utf-8", timeout=30,
    )
    assert completed.returncode == 0, completed.stderr
    response = json.loads(completed.stdout)
    assert response["success"] is True
    assert response["data"]["items"][0]["price"] == 10.5
    assert response["data"]["items"][0]["source"] == "zhitu"
    assert token not in completed.stdout
    assert token not in completed.stderr
    assert "HTTP Request:" not in completed.stderr
    assert "tool_call_success" in completed.stderr


def test_redacts_unquoted_authorization_header_and_preserves_other_lines():
    result = redact_sensitive_text(
        "HTTP 401\nAuthorization: Bearer SYNTHETIC_BEARER_01\nstatus=401"
    )

    assert "SYNTHETIC_BEARER_01" not in result
    assert "HTTP 401" in result
    assert "status=401" in result


def test_redacts_basic_proxy_authorization_header():
    result = redact_sensitive_text(
        "proxy failure\r\nProxy-Authorization: Basic SYNTHETIC_BASIC_02\r\nstatus=407"
    )

    assert "SYNTHETIC_BASIC_02" not in result
    assert "status=407" in result


def test_redacts_authorization_scheme_in_assignment_diagnostics():
    for scheme in ("Bearer", "Basic", "Digest", "Negotiate"):
        result = redact_sensitive_text(f"Authorization={scheme} SYNTHETIC_AUTH_03")
        assert "SYNTHETIC_AUTH_03" not in result


def test_redacts_all_cookie_values_not_just_the_first():
    for header in ("Cookie:", "Set-Cookie:", "Cookie="):
        result = redact_sensitive_text(
            f"{header} session=SYNTHETIC_FIRST_04; refresh=SYNTHETIC_SECOND_04\nstatus=403"
        )
        assert "SYNTHETIC_FIRST_04" not in result
        assert "SYNTHETIC_SECOND_04" not in result
        assert "status=403" in result


def test_redaction_preserves_unrelated_query_parameter():
    result = redact_sensitive_text("https://example.test/?authorization=SYNTHETIC_QUERY_05&symbol=TEST")
    assert "SYNTHETIC_QUERY_05" not in result
    assert "symbol=TEST" in result


def test_redacts_bearer_before_generic_assignment_can_consume_scheme():
    result = redact_sensitive_text("token=Bearer SYNTHETIC_GENERIC_06")
    assert "SYNTHETIC_GENERIC_06" not in result


@pytest.mark.parametrize("scheme", ["http", "https", "socks5", "socks5h"])
def test_exception_mapper_redacts_url_userinfo_but_retains_host_and_query(monkeypatch, scheme):
    from cn_stock_mcp.app.services import error_mapper
    monkeypatch.setattr(error_mapper, "_known_secrets", lambda: [])
    value = f"connect {scheme}://FIXTURE_PROXY_USER:FIXTURE_PROXY_PASSWORD%40X@fixture.invalid:1234/path?q=normal failed"
    result = serialize_exception(RuntimeError(value))
    assert "FIXTURE_PROXY_USER" not in result["message"]
    assert "FIXTURE_PROXY_PASSWORD" not in result["message"]
    assert "fixture.invalid:1234/path?q=normal failed" in result["message"]


def test_quoted_credential_with_escaped_quote_does_not_leak_tail():
    import json
    value = json.dumps({"password": 'SYNTHETIC_QUOTED_PREFIX"SYNTHETIC_QUOTED_TAIL', "status": 401})
    redacted = redact_sensitive_text(value)
    assert "SYNTHETIC_QUOTED_PREFIX" not in redacted
    assert "SYNTHETIC_QUOTED_TAIL" not in redacted
    assert json.loads(redacted) == {"password": "<redacted>", "status": 401}


def test_single_quoted_credential_with_escaped_quote_preserves_next_field():
    value = r"{'api_key': 'SYNTHETIC_QUOTED_PREFIX\'SYNTHETIC_QUOTED_TAIL', 'status': 401}"
    result = redact_sensitive_text(value)
    assert "SYNTHETIC_QUOTED_PREFIX" not in result
    assert "SYNTHETIC_QUOTED_TAIL" not in result
    assert result == "{'api_key': '<redacted>', 'status': 401}"


def test_url_without_userinfo_and_quoted_safe_fields_unchanged():
    value = 'https://fixture.invalid/path?q=plain {"status": "ok"}'
    assert redact_sensitive_text(value) == value


def test_percent_encoded_userinfo_and_ipv6_host_are_separated():
    value = "http://SYNTHETIC_USER%40EXAMPLE:SYNTHETIC_PASS%2F%40@[::1]:8080/path"
    result = redact_sensitive_text(value, ["SYNTHETIC_PASS/@"])
    assert result == "http://<redacted>@[::1]:8080/path"


def test_at_sign_in_url_path_or_query_is_not_userinfo():
    value = "https://fixture.invalid/path@marker?q=mail@example.test"
    assert redact_sensitive_text(value) == value


def test_quoted_secret_with_escaped_backslashes_and_multiple_keys():
    import json
    value = json.dumps({"api_key": "SYNTHETIC\\", "password": 'SYNTHETIC"TAIL', "message": "ok"})
    assert json.loads(redact_sensitive_text(value)) == {
        "api_key": "<redacted>", "password": "<redacted>", "message": "ok",
    }
