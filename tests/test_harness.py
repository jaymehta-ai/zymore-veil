"""End-to-end tests for Veil v0.4.0 Lean CLI Harness, 1-Click Universal MCP Hub, and 11 Core MCP Tools."""

from __future__ import annotations

import json


def test_all_11_core_veil_mcp_tools_present():
    from veil import mcp_server

    names = {t["name"] for t in mcp_server.TOOLS}
    expected = {
        "veil_ask_user",
        "veil_call_user",
        "veil_cdp_eval",
        "veil_desktop_act",
        "veil_get_profile",
        "veil_memory_forget",
        "veil_memory_remember",
        "veil_memory_search",
        "veil_notify",
        "veil_screenshot",
        "veil_ui_controls",
    }
    assert expected == names


def test_universal_mcp_hub_one_click_sync_and_remove(tmp_path):
    from veil.harness.mcp_hub import ensure_veil_mcp_synced, install_catalog_mcp, list_all_mcps, remove_mcp_all

    # Prepare empty CLI config dirs for all 4 CLIs
    (tmp_path / ".gemini" / "antigravity").mkdir(parents=True)
    (tmp_path / ".codex").mkdir(parents=True)
    (tmp_path / ".config" / "opencode").mkdir(parents=True)
    (tmp_path / ".claude.json").write_text("{}", encoding="utf-8")

    synced = ensure_veil_mcp_synced(home=tmp_path)
    assert synced["antigravity"] and synced["codex"] and synced["claude"] and synced["opencode"]

    res = install_catalog_mcp("blender", home=tmp_path)
    assert res["antigravity"] and res["codex"] and res["claude"] and res["opencode"]

    mcps = {m["name"]: m["description"] for m in list_all_mcps(home=tmp_path)}
    assert "veil" in mcps
    assert "blender" in mcps and "3D modeling" in mcps["blender"]

    removed = remove_mcp_all("blender", home=tmp_path)
    assert removed["antigravity"] and removed["codex"] and removed["claude"] and removed["opencode"]
    mcps_after = {m["name"] for m in list_all_mcps(home=tmp_path)}
    assert "blender" not in mcps_after and "veil" in mcps_after


def test_harness_three_part_brief_and_direct_terminal_streaming(tmp_path):
    from veil.config import VeilConfig
    from veil.harness.engine import VeilHarness
    from veil.history import ActivityStore
    from veil.memory import AgentMemoryStore

    cfg = VeilConfig(
        agent_name="Friday",
        profile_first_name="Jay",
        profile_last_name="Mehta",
        user_nickname="sir",
    )
    chunks: list[str] = []
    harness = VeilHarness(
        cfg,
        activity_store=ActivityStore(path=tmp_path / "act.json"),
        memory_store=AgentMemoryStore(in_memory=True),
        on_stream=chunks.append,
    )
    brief = harness.build_three_part_brief(source="Voice")
    assert "Hi, this is Jay Mehta (address as sir). Your name is Friday." in brief
    assert "1. Personal Context & SurrealDB RAG" in brief
    assert "2. Connected MCPs (" in brief
    assert "Jarvis / Friday" in brief

    res = harness.run("!Write-Output veil_v4_ok", source="Text")
    assert "veil_v4_ok" in res.reply
    assert res.provider == "Terminal"
    assert any("veil_v4_ok" in c for c in chunks)


def test_agy_runner_flags_and_provider_detection():
    from veil.harness.cli_runners import AgyRunner, detect_providers

    auto_r = AgyRunner(model="gemini-helium-low", effort="low", permission_mode="auto")
    assert auto_r._build_flags() == ["--model", "gemini-helium-low", "--mode", "accept-edits", "--dangerously-skip-permissions"]

    plan_r = AgyRunner(model="gemini-helium-low", effort="low", permission_mode="request_review")
    assert plan_r._build_flags() == ["--model", "gemini-helium-low", "--mode", "plan"]

    providers = {p.id: p for p in detect_providers()}
    assert {"antigravity", "codex", "claude_cli", "opencode_cli", "gemini", "openai", "openrouter", "ollama"}.issubset(providers.keys())
    assert providers["antigravity"].supports_native_voice is True
    assert providers["codex"].supports_native_voice is True


def test_mcp_rpc_handler_offline_guard_and_memory(tmp_path):
    from types import SimpleNamespace
    from veil.config import VeilConfig
    from veil.harness.engine import VeilHarness
    from veil.history import ActivityStore
    from veil.memory import AgentMemoryStore
    from veil.ui.app import VeilApplication

    app = VeilApplication.__new__(VeilApplication)
    app.config = VeilConfig(agent_name="Friday", profile_first_name="Jay", execution_mode="offline")
    app._shutting_down = False
    app.bridge = SimpleNamespace(status_text=SimpleNamespace(emit=lambda s: None))
    app.harness = VeilHarness(
        app.config,
        activity_store=ActivityStore(path=tmp_path / "act.json"),
        memory_store=AgentMemoryStore(in_memory=True),
    )
    app.callveil = SimpleNamespace(ring_phone=lambda reason, mode="ring": {"ok": True, "mode": mode})

    # Profile & RAG memory work in Offline mode
    prof = app._handle_mcp_rpc("get_profile", {})
    assert prof["agent_name"] == "Friday"
    stored = app._handle_mcp_rpc("memory_remember", {"content": "Passport is in D:\\visa2", "kind": "fact"})
    assert stored["stored"] is True
    hits = app._handle_mcp_rpc("memory_search", {"query": "Passport"})
    assert any("visa2" in json.dumps(h) for h in hits["results"])
    assert app._handle_mcp_rpc("call_user", {"mode": "ring", "reason": "Done"})["ok"] is True

    # Display MCP tools are blocked in Offline mode
    try:
        app._handle_mcp_rpc("screenshot", {})
        assert False, "Expected Offline mode block"
    except RuntimeError as exc:
        assert "offline" in str(exc).lower()
