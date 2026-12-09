from pathlib import Path

import pytest

from cn_stock_mcp.infra.config import Settings
from cn_stock_mcp.infra.config import initialize_user_config
from cn_stock_mcp import __version__


def test_resolve_zhitu_tokens_reads_default_first_and_keeps_others(tmp_path: Path):
    config_path = tmp_path / "zhitu_tokens.json"
    config_path.write_text(
        '\n'.join([
            '# comment line',
            '{',
            '  "default": "secondary",',
            '  "tokens": {',
            '    "primary": "TOKEN_A",',
            '    "secondary": "TOKEN_B"',
            '  }',
            '}',
        ]),
        encoding='utf-8',
    )

    settings = Settings(zhitu_token_config_path=str(config_path), zhitu_token="")

    assert settings.resolve_zhitu_tokens() == ["TOKEN_B", "TOKEN_A"]
    assert settings.resolve_zhitu_token() == "TOKEN_B"


def test_token_config_status_reports_invalid_json_without_exposing_content(tmp_path: Path):
    config_path = tmp_path / "zhitu_tokens.json"
    config_path.write_text('{"tokens":', encoding="utf-8")

    settings = Settings(zhitu_token_config_path=str(config_path), zhitu_token="")
    status = settings.zhitu_token_config_status()

    assert status["status"] == "invalid"
    assert "line" in status["message"]
    assert "tokens" not in status["message"]
    assert settings.resolve_zhitu_tokens() == []


def test_token_config_status_reports_invalid_shape(tmp_path: Path):
    config_path = tmp_path / "zhitu_tokens.json"
    config_path.write_text('{"tokens": []}', encoding="utf-8")

    settings = Settings(zhitu_token_config_path=str(config_path), zhitu_token="")

    assert settings.zhitu_token_config_status()["status"] == "invalid_shape"


def test_nested_user_config_reads_token_and_tool_profile(tmp_path: Path):
    config_path = tmp_path / "config.json"
    config_path.write_text(
        '{"tool_profile":"retail_v1_preview","zhitu":{"token":"TOKEN_NESTED"}}',
        encoding="utf-8",
    )

    settings = Settings(zhitu_token_config_path=str(config_path), zhitu_token="")

    assert settings.resolve_zhitu_tokens() == ["TOKEN_NESTED"]
    assert settings.resolve_tool_profile() == "retail_v1_preview"


def test_initialize_user_config_is_idempotent_and_contains_no_token(tmp_path: Path):
    config_path = tmp_path / "config.json"

    first_path, first_created = initialize_user_config(str(config_path))
    second_path, second_created = initialize_user_config(str(config_path))

    assert first_path == second_path == config_path
    assert first_created is True
    assert second_created is False
    assert '"primary": ""' in config_path.read_text(encoding="utf-8")


def test_package_version_cannot_be_overridden_by_environment(monkeypatch):
    monkeypatch.setenv("MCP_SERVER_VERSION", "9.9.9")

    assert Settings().mcp_server_version == __version__


def test_file_token_takes_precedence_over_legacy_environment_value(tmp_path: Path):
    config_path = tmp_path / "config.json"
    config_path.write_text('{"zhitu":{"token":"FILE_TOKEN"}}', encoding="utf-8")

    settings = Settings(zhitu_token_config_path=str(config_path), zhitu_token="ENV_TOKEN")

    assert settings.resolve_zhitu_token() == "FILE_TOKEN"


def test_posix_permission_check_flags_group_readable_token_file(tmp_path: Path, monkeypatch):
    from cn_stock_mcp.infra import config as config_module

    path = tmp_path / "config.json"
    path.write_text("{}", encoding="utf-8")
    path.chmod(0o644)
    monkeypatch.setattr(config_module.os, "name", "posix")

    status, _message = config_module._config_permission_status(path)

    assert status == "insecure"


def test_windows_acl_hardening_keeps_interactive_user_access(tmp_path: Path, monkeypatch):
    from types import SimpleNamespace
    from cn_stock_mcp.infra import config as config_module

    path = tmp_path / "config.json"
    path.write_text("{}", encoding="utf-8")
    calls = []

    def fake_run(args, **kwargs):
        calls.append(args)
        return SimpleNamespace(stdout="DESKTOP\\Sandbox\n")

    monkeypatch.setattr(config_module.os, "name", "nt")
    monkeypatch.setenv("USERDOMAIN", "DESKTOP")
    monkeypatch.setenv("USERNAME", "Customer")
    monkeypatch.setattr(config_module.subprocess, "run", fake_run)

    config_module._harden_config_permissions(path)

    assert len(calls) == 2
    acl_args = calls[1]
    assert "DESKTOP\\Customer:F" in acl_args
    assert "SYSTEM:F" in acl_args


def test_non_string_token_values_are_ignored(tmp_path: Path):
    config_path = tmp_path / "config.json"
    config_path.write_text('{"zhitu":{"tokens":{"bad":{"value":1},"ok":"TOKEN"}}}', encoding="utf-8")

    settings = Settings(zhitu_token_config_path=str(config_path))

    assert settings.resolve_zhitu_tokens() == ["TOKEN"]


def test_invalid_config_fails_closed_to_retail_profile(tmp_path: Path):
    config_path = tmp_path / "config.json"
    config_path.write_text('{"tool_profile":', encoding="utf-8")

    settings = Settings(zhitu_token_config_path=str(config_path), tool_profile="full")

    assert settings.resolve_tool_profile() == "retail_v1_preview"


def test_token_source_status_reports_environment_conflict_without_values(tmp_path: Path):
    config_path = tmp_path / "config.json"
    config_path.write_text('{"zhitu":{"token":"FILE_TOKEN"}}', encoding="utf-8")

    settings = Settings(zhitu_token_config_path=str(config_path), zhitu_token="ENV_TOKEN")
    status = settings.zhitu_token_source_status()

    assert status["source"] == "config_file"
    assert status["file_token_count"] == 1
    assert status["environment_token_present"] is True
    assert status["environment_conflict"] is True
    assert "TOKEN" not in str(status)


def test_utf8_bom_preserves_profile_and_tokens(tmp_path: Path):
    config_path = tmp_path / "config.json"
    config_path.write_text(
        '# comment line\n{"tool_profile":"full","zhitu":{"token":"SYNTHETIC_TEST_TOKEN"}}',
        encoding="utf-8-sig",
    )
    config_path.chmod(0o600)
    settings = Settings(zhitu_token_config_path=str(config_path), zhitu_token="")

    assert settings.zhitu_token_config_status()["status"] == "ok"
    assert settings.resolve_tool_profile() == "full"
    assert settings.resolve_zhitu_tokens() == ["SYNTHETIC_TEST_TOKEN"]


def test_malformed_optional_default_selector_does_not_break_other_config(tmp_path: Path):
    import json

    path = tmp_path / "config.json"
    for nested in (False, True):
        for selector in (["private-fixture-selector"], {"private-fixture-selector": 1}, 3):
            source = {"default": selector, "tokens": {
                "primary": "private-first-token", "secondary": "private-second-token",
            }}
            data = {"tool_profile": "retail_v1_preview", **({"zhitu": source} if nested else source)}
            path.write_text(json.dumps(data), encoding="utf-8")
            path.chmod(0o600)
            settings = Settings(zhitu_token_config_path=str(path), zhitu_token="private-environment-token")
            assert settings.resolve_zhitu_tokens() == [
                "private-first-token", "private-second-token", "private-environment-token",
            ]
            assert settings.resolve_tool_profile() == "retail_v1_preview"
            status = settings.zhitu_token_config_status()
            assert status["status"] == "invalid_default_selector"
            assert "default" in status["message"]
            assert "private-" not in status["message"]
            assert settings.zhitu_token_source_status()["source"] == "config_file"


@pytest.mark.parametrize("nested", [True, False], ids=["nested", "legacy"])
def test_token_config_status_reports_unconfigured_default_name_without_changing_order(tmp_path, monkeypatch, nested):
    import json

    from cn_stock_mcp.infra import config as config_module

    source = {
        "default": "private-fixture-selector",
        "tokens": {"backup": "private-fixture-first", "primary": "private-fixture-second"},
    }
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"zhitu": source} if nested else source), encoding="utf-8")
    path.chmod(0o600)
    settings = Settings(zhitu_token_config_path=str(path), zhitu_token="")
    monkeypatch.setattr(config_module, "_config_permission_status", lambda _path: ("secure", "owner only"))

    status = settings.zhitu_token_config_status()
    assert status["status"] == "invalid_default_selector"
    assert "does not name an entry" in status["message"]
    assert "private-fixture" not in status["message"]
    assert settings.resolve_zhitu_tokens() == ["private-fixture-first", "private-fixture-second"]

    monkeypatch.setattr(config_module, "_config_permission_status", lambda _path: ("insecure", "fixture permissions"))
    status = settings.zhitu_token_config_status()
    assert status["status"] == "insecure_permissions"
    assert "fixture permissions" in status["message"]
    assert "private-fixture" not in status["message"]

def test_init_config_refuses_directory_without_changing_its_permissions(tmp_path: Path):
    import stat

    import pytest

    target = tmp_path / "configuration-directory"
    target.mkdir(mode=0o750)
    initial = stat.S_IMODE(target.stat().st_mode)
    try:
        with pytest.raises(ValueError, match="regular file"):
            initialize_user_config(str(target))
        assert stat.S_IMODE(target.stat().st_mode) == initial
        assert target.is_dir() and list(target.iterdir()) == []
    finally:
        target.chmod(initial)


def test_init_config_refuses_symlink_without_touching_target(tmp_path: Path):
    import stat

    import pytest

    existing = tmp_path / "existing.json"
    existing.write_text("{}", encoding="utf-8")
    existing.chmod(0o640)
    before = stat.S_IMODE(existing.stat().st_mode)
    target = tmp_path / "alias.json"
    try:
        target.symlink_to(existing)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are not available")
    with pytest.raises(ValueError, match="regular file"):
        initialize_user_config(str(target))
    assert stat.S_IMODE(existing.stat().st_mode) == before
    assert existing.read_text(encoding="utf-8") == "{}"


def test_posix_token_config_hardening_uses_open_file_descriptors(tmp_path: Path, monkeypatch):
    import os
    import stat

    import pytest

    if os.name == "nt":
        pytest.skip("POSIX descriptor permissions")
    calls = []
    original = os.fchmod

    def record_descriptor(descriptor, mode):
        calls.append((stat.S_ISREG(os.fstat(descriptor).st_mode), mode))
        return original(descriptor, mode)

    monkeypatch.setattr(os, "fchmod", record_descriptor)
    target = tmp_path / "ordinary.json"
    assert initialize_user_config(str(target)) == (target, True)
    before = target.read_bytes()
    assert initialize_user_config(str(target)) == (target, False)
    assert target.read_bytes() == before
    assert calls == [(True, 0o600), (True, 0o600)]


@pytest.mark.parametrize("source", ["environment", "dotenv"])
def test_initialize_user_config_uses_runtime_path_precedence(tmp_path, monkeypatch, source):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("ZHITU_TOKEN_CONFIG_PATH", raising=False)
    monkeypatch.delenv("zhitu_token_config_path", raising=False)
    monkeypatch.setenv("TOOL_PROFILE", "full")
    fallback = tmp_path / "fallback.json"
    monkeypatch.setenv("CN_STOCK_MCP_CONFIG", str(fallback))
    (tmp_path / ".env").write_text("ZHITU_TOKEN_CONFIG_PATH=dot-env/config.json\n", encoding="utf-8")
    dotenv_path = tmp_path / "dot-env" / "config.json"
    if source == "environment":
        monkeypatch.setenv("ZHITU_TOKEN_CONFIG_PATH", "environment/config.json")
        expected = tmp_path / "environment" / "config.json"
    else:
        expected = dotenv_path

    assert initialize_user_config() == (expected, True)
    assert Settings().resolve_tool_profile() == "retail_v1_preview"
    assert not fallback.exists()
    if source == "environment":
        assert not dotenv_path.exists()
    original = b'{ "tool_profile": "retail_v1_preview" }\n'
    expected.write_bytes(original)
    assert initialize_user_config() == (expected, False)
    assert expected.read_bytes() == original


def test_initialize_user_config_explicit_path_still_wins_over_configured_path(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ZHITU_TOKEN_CONFIG_PATH", "environment.json")
    monkeypatch.setenv("CN_STOCK_MCP_CONFIG", str(tmp_path / "fallback.json"))
    explicit = tmp_path / "explicit.json"
    assert initialize_user_config(str(explicit)) == (explicit, True)
    assert not (tmp_path / "environment.json").exists()
    assert not (tmp_path / "fallback.json").exists()
