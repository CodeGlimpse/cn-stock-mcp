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
