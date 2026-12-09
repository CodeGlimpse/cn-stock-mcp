import json

import pytest

from cn_stock_mcp.app.services.tool_profiles import RETAIL_V1_PREVIEW, select_tool_names
from cn_stock_mcp.server.mcp_server import create_server


def test_retail_preview_is_bounded_and_contains_high_level_tools():
    assert len(RETAIL_V1_PREVIEW) == 10
    assert {"stock_search", "market_brief", "stock_snapshot", "stock_quote"} <= RETAIL_V1_PREVIEW


def test_full_profile_preserves_all_names():
    names = {"stock_quote", "stock_history", "provider_health"}
    assert select_tool_names(names, "full") == names


def test_unknown_profile_falls_back_to_bounded_retail_surface():
    names = {"stock_quote", "provider_health"}
    assert select_tool_names(names, "future_profile") == {"stock_quote"}


def test_server_applies_profile_from_user_config(tmp_path, monkeypatch):
    config_path = tmp_path / "config.json"
    config_path.write_text('{"tool_profile":"retail_v1_preview"}', encoding="utf-8")
    monkeypatch.setenv("CN_STOCK_MCP_CONFIG", str(config_path))

    server = create_server()

    assert set(server.tools) == RETAIL_V1_PREVIEW
    assert server.version == __import__("cn_stock_mcp").__version__


@pytest.mark.parametrize("selector", ["   ", "\t "], ids=["spaces", "tab"])
def test_whitespace_environment_selector_preserves_saved_retail_profile(tmp_path, monkeypatch, selector):
    config_path = tmp_path / "config.json"
    config_path.write_text('{"tool_profile":"retail_v1_preview"}', encoding="utf-8")
    monkeypatch.setenv("CN_STOCK_MCP_CONFIG", str(config_path))
    monkeypatch.setenv("TOOL_PROFILE", selector)
    monkeypatch.setenv("ZHITU_TOKEN_CONFIG_PATH", "")
    monkeypatch.chdir(tmp_path)

    assert set(create_server().tools) == RETAIL_V1_PREVIEW

@pytest.mark.parametrize("selector", [None, False, 3, ["full"], {"profile": "full"}, "", "   "])
def test_invalid_present_tool_profile_in_user_config_keeps_registry_bounded(tmp_path, monkeypatch, selector):
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps({"tool_profile": selector}), encoding="utf-8")
    monkeypatch.setenv("CN_STOCK_MCP_CONFIG", str(config_path))
    monkeypatch.setenv("TOOL_PROFILE", "full")
    monkeypatch.setenv("ZHITU_TOKEN_CONFIG_PATH", "")
    monkeypatch.chdir(tmp_path)

    assert set(create_server().tools) == RETAIL_V1_PREVIEW


@pytest.mark.parametrize("config", [{}, {"tool_profile": "full"}])
def test_missing_file_selector_and_explicit_full_keep_legacy_registry(tmp_path, monkeypatch, config):
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps(config), encoding="utf-8")
    monkeypatch.setenv("CN_STOCK_MCP_CONFIG", str(config_path))
    monkeypatch.setenv("TOOL_PROFILE", "full")
    monkeypatch.setenv("ZHITU_TOKEN_CONFIG_PATH", "")
    monkeypatch.chdir(tmp_path)

    assert "provider_health" in create_server().tools


def test_explicit_retail_env_and_registry_override_still_narrow_full_file(tmp_path, monkeypatch):
    config_path = tmp_path / "config.json"
    config_path.write_text('{"tool_profile":"full"}', encoding="utf-8")
    monkeypatch.setenv("CN_STOCK_MCP_CONFIG", str(config_path))
    monkeypatch.setenv("ZHITU_TOKEN_CONFIG_PATH", "")
    monkeypatch.setenv("TOOL_PROFILE", "retail_v1_preview")
    monkeypatch.chdir(tmp_path)
    assert set(create_server().tools) == RETAIL_V1_PREVIEW

    monkeypatch.setenv("TOOL_PROFILE", "full")
    assert set(create_server(profile_override="retail_v1_preview").tools) == RETAIL_V1_PREVIEW
