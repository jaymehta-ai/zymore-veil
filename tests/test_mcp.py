"""Tests for Veil's built-in stdio MCP server, localhost GUI bridge, and CLI auto-registration."""

from __future__ import annotations

import io
import json


def test_mcp_bridge_and_stdio_server(tmp_path):
    from veil.mcp_bridge import MCPBridgeServer
    from veil.mcp_server import run_mcp_stdio

    seen: list[tuple[str, dict]] = []
    bridge_file = tmp_path / "mcp_bridge.json"

    def handler(method: str, params: dict) -> dict:
        seen.append((method, params))
        if method == "notify":
            return {"notified": True}
        if method == "memory_remember":
            return {"stored": True, "key": "cli_test"}
        if method == "memory_search":
            return {"hits": [{"kind": "cli_fact", "text": "User builds Veil", "score": 0.99}]}
        if method == "screenshot":
            return {"image_b64": "AQID", "display_spec": "1920x1080"}
        return {}

    srv = MCPBridgeServer(handler, bridge_file=bridge_file)
    port = srv.start()
    assert port > 0
    assert bridge_file.is_file()
    try:
        reqs = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "veil_notify", "arguments": {"message": "Site ready"}}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "veil_memory_remember", "arguments": {"fact": "User builds Veil"}}},
            {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "veil_screenshot", "arguments": {}}},
        ]
        stdin = io.StringIO("\n".join(json.dumps(r) for r in reqs) + "\n")
        stdout = io.StringIO()
        assert run_mcp_stdio(stdin=stdin, stdout=stdout, bridge_file=bridge_file) == 0

        lines = [json.loads(ln) for ln in stdout.getvalue().strip().splitlines()]
        assert len(lines) == 5
        assert lines[0]["result"]["serverInfo"]["name"] == "veil"
        tool_names = {t["name"] for t in lines[1]["result"]["tools"]}
        assert {"veil_screenshot", "veil_desktop_act", "veil_notify", "veil_memory_search", "veil_memory_remember", "veil_cdp_eval"}.issubset(tool_names)
        assert any(m == "notify" and p.get("message") == "Site ready" and "_deadline_ts" in p for m, p in seen)
        assert lines[4]["result"]["content"][0]["type"] == "image"
    finally:
        srv.stop()
        assert not bridge_file.exists()


def test_mcp_installer_preserves_existing_configs(tmp_path):
    from veil.mcp_installer import register_veil_mcp

    # Pre-populate existing Antigravity & Codex configs
    agy_cfg = tmp_path / ".gemini" / "antigravity" / "mcp_config.json"
    agy_cfg.parent.mkdir(parents=True)
    agy_cfg.write_text(json.dumps({"mcpServers": {"other": {"command": "other.exe"}}}), encoding="utf-8")

    codex_cfg = tmp_path / ".codex" / "config.toml"
    codex_cfg.parent.mkdir(parents=True)
    codex_cfg.write_text('model = "gpt-5.4"\n\n[mcp_servers.other]\ncommand = "foo"\n', encoding="utf-8")

    claude_cfg = tmp_path / ".claude.json"
    claude_cfg.write_text(json.dumps({"mcpServers": {"existing": {"command": "bar"}}}), encoding="utf-8")

    res = register_veil_mcp(home=tmp_path)
    assert res["antigravity"] is True
    assert res["codex"] is True
    assert res["claude"] is True

    agy_data = json.loads(agy_cfg.read_text(encoding="utf-8"))
    assert "other" in agy_data["mcpServers"] and "veil" in agy_data["mcpServers"]

    codex_raw = codex_cfg.read_text(encoding="utf-8")
    assert "[mcp_servers.other]" in codex_raw and "[mcp_servers.veil]" in codex_raw
    # Idempotent second run produces valid TOML with no orphaned lines
    assert register_veil_mcp(home=tmp_path)["codex"] is True
    import tomllib

    parsed = tomllib.loads(codex_cfg.read_text(encoding="utf-8"))
    assert "veil" in parsed["mcp_servers"] and "other" in parsed["mcp_servers"]


def test_stale_bridge_detection_and_standalone_mcp_ask_user(monkeypatch, tmp_path):
    import veil.config as cfg_mod
    from veil.connectors.router import AgentRouter
    from veil.mcp_server import handle_rpc_request

    monkeypatch.setattr(cfg_mod, "default_config_dir", lambda: tmp_path)
    stale_file = tmp_path / "mcp_bridge.json"
    stale_file.write_text(
        json.dumps({"url": "http://127.0.0.1:59999/rpc", "health_url": "http://127.0.0.1:59999/health", "token": "bad"}),
        encoding="utf-8",
    )
    router = AgentRouter(cfg_mod.VeilConfig())
    try:
        assert router._is_mcp_bridge_live() is False
        assert not stale_file.exists()
    finally:
        router.close()

    # Standalone ask_user returns structured gui_required instead of raising
    resp = handle_rpc_request(
        {"jsonrpc": "2.0", "id": 9, "method": "tools/call", "params": {"name": "veil_ask_user", "arguments": {"question": "Proceed?"}}},
        bridge_file=tmp_path / "missing_bridge.json",
    )
    payload = json.loads(resp["result"]["content"][0]["text"])
    assert payload["gui_required"] is True and payload["approved"] is False

    # Bridge timeout must NOT fall through to standalone dispatch
    import httpx
    from veil.mcp_server import _call_bridge

    live_file = tmp_path / "live_bridge.json"
    live_file.write_text(json.dumps({"url": "http://127.0.0.1:59998/rpc", "token": "tok"}), encoding="utf-8")

    class TimeoutClient:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def post(self, *a, **kw):
            raise httpx.ReadTimeout("timed out")

    monkeypatch.setattr("veil.mcp_server.httpx.Client", TimeoutClient)
    try:
        _call_bridge("desktop_act", {"steps": [{"action": "click"}]}, bridge_file=live_file)
        assert False, "Expected RuntimeError on bridge timeout"
    except RuntimeError as exc:
        assert "timed out" in str(exc)

    # Per-provider MCP check skips providers without registered Veil MCP
    r2 = AgentRouter(cfg_mod.VeilConfig())
    try:
        r2._mcp_clients = {"codex": True, "antigravity": False}
        monkeypatch.setattr(r2, "_is_mcp_bridge_live", lambda: True)
        assert r2._is_mcp_active_for("codex") is True
        assert r2._is_mcp_active_for("antigravity") is False
        assert r2._is_mcp_active_for("gemini") is False
    finally:
        r2.close()


def test_mcp_busy_rejects_unrelated_caller_during_model_turn(monkeypatch):
    from types import SimpleNamespace
    from veil.ui.app import VeilApplication

    app = VeilApplication.__new__(VeilApplication)
    app._busy = True
    app.router = SimpleNamespace(
        _in_model_turn=True,
        _mcp_internal_token="secret-turn-tok",
        _active_provider_id="codex",
        _action_lock=SimpleNamespace(acquire=lambda timeout=5.0: True, release=lambda: None),
        _active_title=lambda: "Notepad",
        _needs_confirmation=lambda act: False,
        _execute_action=lambda act, shot=None, active_window="": "ok",
    )

    # External MCP caller without internal token is rejected even during _in_model_turn
    try:
        app._handle_mcp_rpc("desktop_act", {"steps": [{"action": "click", "x": 100, "y": 100}]})
        assert False, "Expected busy error for unrelated MCP caller"
    except RuntimeError as exc:
        assert "busy" in str(exc).lower()

    # Wrong caller_id is also rejected
    try:
        app._handle_mcp_rpc(
            "desktop_act",
            {"steps": [{"action": "click", "x": 100, "y": 100}], "_internal_token": "secret-turn-tok", "_caller_id": "claude_cli"},
        )
        assert False, "Expected busy error for mismatched caller_id"
    except RuntimeError as exc:
        assert "busy" in str(exc).lower()

    # Active provider's own MCP call succeeds
    res = app._handle_mcp_rpc(
        "desktop_act",
        {"steps": [{"action": "click", "x": 100, "y": 100}], "_internal_token": "secret-turn-tok", "_caller_id": "codex"},
    )
    assert res["executed"] == ["ok"]


def test_callveil_client_and_mcp_call_user(monkeypatch, tmp_path):
    from veil.call_agent import CallVeilClient, build_pair_url, ensure_callveil_credentials
    from veil.config import VeilConfig
    from veil.mcp_server import TOOLS

    assert any(t["name"] == "veil_call_user" for t in TOOLS)

    cfg = VeilConfig(callveil_url="https://callveil.zymore.tech")
    dev, sec = ensure_callveil_credentials(cfg)
    assert dev.startswith("veil-") and len(sec) >= 16
    pair_url = build_pair_url(cfg)
    assert "callveil.zymore.tech" in pair_url and dev in pair_url

    posted = []

    class FakeResp:
        status_code = 200

        def json(self):
            return {"ok": True, "notified": 1}

    class FakeHttp:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def post(self, url, json=None):
            posted.append((url, json))
            return FakeResp()

    monkeypatch.setattr("veil.call_agent.httpx.Client", FakeHttp)
    client = CallVeilClient(cfg)
    res = client.ring_phone("Approval needed for deploy")
    assert res["ok"] is True and res["channel"] == "callveil" and res["notified"] == 1
    assert posted[0][0] == "https://callveil.zymore.tech/api/push"
    assert posted[0][1]["device"] == dev and posted[0][1]["secret"] == sec
