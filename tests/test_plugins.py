"""Tests for universal GitHub/URL/npm/HTTP-MCP plugin installer with confirmation gate and shell=False."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from veil.plugins import PluginStore, inspect_install_spec


def test_inspect_remote_http_mcp_url():
    plan = inspect_install_spec("https://mcp.example.com/sse", fetch_remote=False)
    assert plan.kind == "mcp_http"
    assert plan.mcp_url == "https://mcp.example.com/sse"
    assert plan.argv == []


def test_inspect_npm_package():
    plan = inspect_install_spec("@playwright/mcp@latest", fetch_remote=False)
    assert plan.kind == "mcp_stdio"
    assert plan.mcp_cmd == "npx"
    assert plan.mcp_args == ["-y", "@playwright/mcp@latest"]


def test_confirmation_required_and_shell_false(tmp_path):
    store = PluginStore(path=tmp_path / "plugins.json")
    with patch("veil.plugins.find_agy_cli", return_value="agy.exe"), patch(
        "veil.plugins._probe_github_metadata", return_value={"plugin.json": '{"name":"demo"}'}
    ):
        plan = inspect_install_spec("owner/demo-plugin", fetch_remote=True)
        assert plan.kind == "native_agy"
        assert plan.argv == ["agy.exe", "plugin", "install", "https://github.com/owner/demo-plugin"]

        # Unconfirmed -> must NOT execute subprocess
        preview = store.execute_install_plan(plan, confirmed=False)
        assert preview["needs_confirmation"] is True

        # Confirmed -> executes with shell=False
        fake_proc = MagicMock(returncode=0, stdout="Installed", stderr="")
        with patch("veil.plugins.subprocess.run", return_value=fake_proc) as mock_run:
            out = store.execute_install_plan(plan, confirmed=True)
            assert out["ok"] is True
            assert mock_run.call_args.kwargs["shell"] is False
            assert mock_run.call_args.args[0] == ["agy.exe", "plugin", "install", "https://github.com/owner/demo-plugin"]
