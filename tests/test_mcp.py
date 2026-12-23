"""Tests for Veil --mcp server, Display Access hard-block, native MCP auto-registration, and no-deadlock bridge."""

from __future__ import annotations

import json
import threading
import time

from veil.mcp_bridge import MCPBridgeServer
from veil.mcp_installer import register_veil_mcp
from veil.mcp_server import TOOLS, handle_rpc_request


def test_mcp_exposes_exact_seven_raw_tools_no_memory():
    names = [t["name"] for t in TOOLS]
    assert names == [
        "veil_screenshot",
        "veil_ui_controls",
        "veil_desktop_act",
        "veil_cdp_eval",
        "veil_annotate",
        "veil_get_profile",
        "veil_call_user",
    ]
    assert not any("memory" in n for n in names)


def test_display_access_off_hard_blocks_in_bridge(tmp_path):
    bf = tmp_path / "mcp_bridge.json"
    called = []
    bridge = MCPBridgeServer(
        lambda m, p: called.append(m) or {"ok": True},
        bridge_file=bf,
        is_display_allowed=lambda: False,
    )
    bridge.start()
    try:
        for tool in ("veil_screenshot", "veil_ui_controls", "veil_desktop_act", "veil_cdp_eval", "veil_annotate"):
            args = (
                {"operation": "draw", "shapes": [{"type": "dot", "x": 10, "y": 10}]}
                if tool == "veil_annotate"
                else ({"steps": [{"action": "wait"}]} if tool == "veil_desktop_act" else {"action": "dom"})
            )
            resp = handle_rpc_request(
                {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": args}},
                bridge_file=bf,
            )
            body = json.loads(resp["result"]["content"][0]["text"])
            assert body["blocked"] is True
            assert "Display access is turned off" in body["reason"]
        assert called == []

        # Non-display tool (veil_get_profile) still succeeds when Display Access is OFF
        resp_prof = handle_rpc_request(
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "veil_get_profile", "arguments": {}}},
            bridge_file=bf,
        )
        assert json.loads(resp_prof["result"]["content"][0]["text"]) == {"ok": True}
        assert called == ["get_profile"]
    finally:
        bridge.stop()


def test_no_deadlock_concurrent_bridge_callbacks(tmp_path):
    bf = tmp_path / "mcp_bridge.json"

    def _handler(method, params):
        time.sleep(0.03)
        return {"echo": method, "n": params.get("n")}

    bridge = MCPBridgeServer(_handler, bridge_file=bf, is_display_allowed=lambda: True)
    bridge.start()
    try:
        results = []

        def _call(idx):
            resp = handle_rpc_request(
                {"jsonrpc": "2.0", "id": idx, "method": "tools/call", "params": {"name": "veil_get_profile", "arguments": {"n": idx}}},
                bridge_file=bf,
            )
            results.append(json.loads(resp["result"]["content"][0]["text"]))

        threads = [threading.Thread(target=_call, args=(i,)) for i in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=5.0)
        assert len(results) == 4
    finally:
        bridge.stop()


def test_native_mcp_auto_registration_writes_configs_and_cleans_stale(tmp_path):
    (tmp_path / ".gemini" / "config").mkdir(parents=True)
    stale_dir = tmp_path / ".gemini" / "antigravity"
    stale_dir.mkdir(parents=True)
    (stale_dir / "mcp_config.json").write_text(json.dumps({"mcpServers": {"veil": {"command": "old"}}}), encoding="utf-8")
    (tmp_path / ".codex").mkdir(parents=True)
    (tmp_path / ".claude.json").write_text("{}", encoding="utf-8")
    (tmp_path / ".config" / "opencode").mkdir(parents=True)

    res = register_veil_mcp(home=tmp_path, use_cli_commands=False)
    assert res == {"antigravity": True, "codex": True, "claude": True, "opencode": True}

    agy_cfg = json.loads((tmp_path / ".gemini" / "config" / "mcp_config.json").read_text(encoding="utf-8"))
    assert "veil" in agy_cfg["mcpServers"]
    stale_cfg = json.loads((stale_dir / "mcp_config.json").read_text(encoding="utf-8"))
    assert "veil" not in stale_cfg["mcpServers"]
    assert "[mcp_servers.veil]" in (tmp_path / ".codex" / "config.toml").read_text(encoding="utf-8")


def test_mcp_bridge_rejects_invalid_bearer_token(tmp_path):
    import httpx

    bf = tmp_path / "mcp_bridge.json"
    bridge = MCPBridgeServer(lambda m, p: {"ok": True}, bridge_file=bf, is_display_allowed=lambda: True)
    port = bridge.start()
    try:
        resp = httpx.post(
            f"http://127.0.0.1:{port}/rpc",
            headers={"Authorization": "Bearer wrong-token"},
            json={"method": "get_profile", "params": {}},
            trust_env=False,
        )
        assert resp.status_code == 401
    finally:
        bridge.stop()


def test_mcp_installer_preserves_existing_servers(tmp_path):
    cfg_dir = tmp_path / ".gemini" / "config"
    cfg_dir.mkdir(parents=True)
    cfg_file = cfg_dir / "mcp_config.json"
    cfg_file.write_text(json.dumps({"mcpServers": {"blender": {"command": "uvx", "args": ["mcp-for-blender"]}}}), encoding="utf-8")
    register_veil_mcp(home=tmp_path, use_cli_commands=False)
    data = json.loads(cfg_file.read_text(encoding="utf-8"))
    assert "blender" in data["mcpServers"]
    assert "veil" in data["mcpServers"]


def test_mcp_stdio_exits_cleanly_on_closed_pipe():
    import io
    from veil.mcp_server import run_mcp_stdio

    class _BrokenStdout:
        def write(self, _data):
            return len(_data)

        def flush(self):
            raise OSError(22, "Invalid argument")

    inp = io.StringIO('{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}\n')
    assert run_mcp_stdio(stdin=inp, stdout=_BrokenStdout()) == 0
