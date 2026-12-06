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
