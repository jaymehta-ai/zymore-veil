"""Part 1 verification tests: Unified ACP client, Local WS Server, pyte voice leak fixes, OCR annotate, and UI guard."""

from __future__ import annotations

import asyncio
import json
import threading
from unittest.mock import patch

import httpx
from PIL import Image, ImageDraw, ImageFont
import pytest

from veil.connectors.acp_client import (
    ACPClient,
    ACPConnector,
    build_veil_mcp_server_entry,
    classify_acp_tool_kind,
    detect_acp_agents,
    resolve_acp_command,
)
from veil.connectors.pty_voice import HiddenConPTYVoice
from veil.server import LocalUnifiedServer
from veil.ui.annotate_overlay import AnnotateOverlay
from veil.ui.app import resolve_annotate_target_shapes
from veil.ui.dashboard_html import DASHBOARD_HTML
from veil.win32.screen import find_text_bbox_in_image


def test_acp_command_resolution_all_four_agents():
    # Antigravity -> agy acp
    with patch("veil.connectors.acp_client.find_agy_cli", return_value=r"C:\bin\agy.EXE"):
        argv, kind = resolve_acp_command("antigravity")
        assert argv == [r"C:\bin\agy.EXE", "acp"] and kind == "native"

    # OpenCode -> opencode acp
    with patch("veil.connectors.acp_client.shutil.which", side_effect=lambda b: r"C:\bin\opencode.exe" if b.startswith("opencode") else None):
        argv, kind = resolve_acp_command("opencode_cli")
        assert argv == [r"C:\bin\opencode.exe", "acp"] and kind == "native"

    # Claude Code native -> claude-agent-acp; fallback -> npx -y @agentclientprotocol/claude-agent-acp
    with patch("veil.connectors.acp_client.shutil.which", side_effect=lambda b: r"C:\bin\claude-agent-acp.exe" if b.startswith("claude-agent-acp") else None):
        argv, kind = resolve_acp_command("claude_cli")
        assert argv == [r"C:\bin\claude-agent-acp.exe"] and kind == "native"
    with patch("veil.connectors.acp_client.shutil.which", return_value=None), patch(
        "veil.connectors.acp_client._find_npx", return_value=r"C:\node\npx.cmd"
    ):
        argv, kind = resolve_acp_command("claude_cli")
        assert argv == [r"C:\node\npx.cmd", "-y", "@agentclientprotocol/claude-agent-acp"] and kind == "npx"
        argv_cx, kind_cx = resolve_acp_command("codex")
        assert argv_cx == [r"C:\node\npx.cmd", "-y", "@agentclientprotocol/codex-acp"] and kind_cx == "npx"

    # Codex native -> codex-acp
    with patch("veil.connectors.acp_client.shutil.which", side_effect=lambda b: r"C:\bin\codex-acp.exe" if b.startswith("codex-acp") else None):
        argv, kind = resolve_acp_command("codex")
        assert argv == [r"C:\bin\codex-acp.exe"] and kind == "native"

    agents = detect_acp_agents(allow_npx_fallback=True)
    assert set(agents.keys()) == {"antigravity", "opencode_cli", "claude_cli", "codex"}

    mcp_entry = build_veil_mcp_server_entry({"VEIL_TEST": "1"})
    assert mcp_entry["name"] == "veil"
    assert "--mcp" in mcp_entry["args"]
    assert {"name": "VEIL_TEST", "value": "1"} in mcp_entry["env"]


def test_acp_permission_policy_and_5_stage_update_mapping():
    assert classify_acp_tool_kind("execute", "Run pytest") == "run"
    assert classify_acp_tool_kind("edit", "Edit file") == "edit"
    assert classify_acp_tool_kind("other", "veil_screenshot") == "mcp"
    assert classify_acp_tool_kind("other", "veil_cdp_eval") == "browser"
    assert classify_acp_tool_kind("search", "grep codebase") == "search"

    # Permission policy bridging (auto / review / bypass)
    written: list[dict] = []
    cli = ACPClient(["fake-acp"], permission_mode="bypass")
    cli._write_json = lambda obj: written.append(obj)  # type: ignore[method-assign]
    opts = [
        {"optionId": "allow_opt", "kind": "allow_once"},
        {"optionId": "deny_opt", "kind": "reject_once"},
    ]
    cli._handle_agent_request(1, "session/request_permission", {"options": opts, "toolCall": {"title": "Run shell"}})
    assert written[-1]["result"]["outcome"]["optionId"] == "allow_opt"

    cli.permission_mode = "review"
    cli.confirm_callback = lambda _desc: False
    cli._handle_agent_request(2, "session/request_permission", {"options": opts, "toolCall": {"title": "Delete file"}})
    assert written[-1]["result"]["outcome"]["optionId"] == "deny_opt"

    cli.confirm_callback = lambda _desc: True
    cli._handle_agent_request(3, "session/request_permission", {"options": opts, "toolCall": {"title": "Edit file"}})
    assert written[-1]["result"]["outcome"]["optionId"] == "allow_opt"

    # 5-stage session/update mapping
    events: list[dict] = []
    conn = ACPConnector("antigravity")
    conn.on_turn_event = events.append
    conn._active_turn_id = "t-acp-1"
    conn._turn_t0 = 1.0
    conn._on_acp_update({"update": {"sessionUpdate": "agent_thought_chunk", "content": {"text": "Planning steps."}}})
    conn._on_acp_update({"update": {"sessionUpdate": "tool_call", "toolCallId": "tc1", "kind": "edit", "title": "Edit app.py", "status": "in_progress"}})
    conn._on_acp_update({
        "update": {
            "sessionUpdate": "tool_call_update",
            "toolCallId": "tc1",
            "status": "completed",
            "content": [{"type": "diff", "path": "veil/ui/app.py", "oldText": "a\n", "newText": "a\nb\nc\n"}],
        }
    })
    conn._on_acp_update({"update": {"sessionUpdate": "plan", "entries": [{"content": "Verify tests"}]}})
    conn._on_acp_update({"update": {"sessionUpdate": "agent_message_chunk", "content": {"text": "All done."}}})

    ev_types = [e["event"] for e in events]
    assert "thinking_delta" in ev_types
    assert "thinking_done" in ev_types
    assert "step_start" in ev_types
    assert "file_changes" in ev_types
    assert "step_done" in ev_types
    assert "text_delta" in ev_types
    assert "".join(e["text"] for e in events if e["event"] == "text_delta") == "All done."
    assert conn._file_changes["veil/ui/app.py"]["added"] == 2


def test_local_unified_server_http_and_ws_routing(tmp_path):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<html><body>Veil React</body></html>", encoding="utf-8")

    state_box = {"provider": "antigravity", "display_mode": "hybrid", "permission_mode": "auto", "conversations": []}
    actions_seen: list[tuple[str, dict]] = []

    def _handle_action(action: str, msg: dict):
        actions_seen.append((action, msg))
        if action == "set_permission":
            state_box["permission_mode"] = str(msg.get("permission_mode") or "auto")
            return {"permission_mode": state_box["permission_mode"]}
        if action == "set_display_mode":
            state_box["display_mode"] = str(msg.get("display_mode") or "hybrid")
            return {"display_mode": state_box["display_mode"]}
        return {"handled": action}

    srv = LocalUnifiedServer(get_state=lambda: dict(state_box), handle_action=_handle_action, frontend_dist=dist)
    port = srv.start()
    assert port > 0
    try:
        # HTTP endpoints + static dist serving
        health = httpx.get(f"http://127.0.0.1:{port}/api/health", timeout=3.0).json()
        assert health["ok"] is True and health["has_frontend"] is True
        st = httpx.get(f"http://127.0.0.1:{port}/api/state", timeout=3.0).json()
        assert st["state"]["provider"] == "antigravity"
        index_html = httpx.get(f"http://127.0.0.1:{port}/", timeout=3.0).text
        assert "Veil React" in index_html

        # WebSocket snapshot, actions, turn_event broadcast, and approval flow
        async def _ws_flow():
            from websockets.asyncio.client import connect

            async with connect(f"ws://127.0.0.1:{port}/ws") as ws:
                snap = json.loads(await asyncio.wait_for(ws.recv(), timeout=3.0))
                assert snap["type"] == "state_snapshot"
                assert snap["state"]["provider"] == "antigravity"

                for act, payload in [
                    ("send_message", {"text": "Hello"}),
                    ("new_chat", {}),
                    ("select_chat", {"conversation_id": "c1"}),
                    ("rename_chat", {"conversation_id": "c1", "title": "Renamed"}),
                    ("delete_chat", {"conversation_id": "c1"}),
                    ("set_permission", {"permission_mode": "review"}),
                    ("set_display_mode", {"display_mode": "off"}),
                ]:
                    await ws.send(json.dumps({"action": act, "request_id": act, **payload}))
                    resp = json.loads(await asyncio.wait_for(ws.recv(), timeout=3.0))
                    assert resp["type"] == "action_result" and resp["ok"] is True and resp["action"] == act

                # Broadcast turn_event
                srv.broadcast_turn_event({"event": "text_delta", "turn_id": "t1", "text": "Hi"})
                evt_msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=3.0))
                assert evt_msg["type"] == "turn_event" and evt_msg["text"] == "Hi"

                # Permission prompt + approve_action
                p_evt = threading.Event()
                p_box = [False]
                srv.register_approval("ap-1", p_evt, p_box, "Run command")
                p_msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=3.0))
                assert p_msg["type"] == "permission_prompt" and p_msg["id"] == "ap-1"

                await ws.send(json.dumps({"action": "approve_action", "approval_id": "ap-1", "approved": True}))
                assert p_evt.wait(timeout=2.0) is True
                assert p_box[0] is True

        asyncio.run(_ws_flow())
        assert [a for a, _ in actions_seen] == [
            "send_message",
            "new_chat",
            "select_chat",
            "rename_chat",
            "delete_chat",
            "set_permission",
            "set_display_mode",
        ]
        assert state_box["permission_mode"] == "review"
        assert state_box["display_mode"] == "off"
    finally:
        srv.stop()


def test_pyte_voice_parser_real_agy_leaks_4_turns_2_steps_zero_leaks():
    events: list[dict] = []
    transcripts: list[tuple[str, str]] = []
    voice = HiddenConPTYVoice(
        on_transcript=lambda role, text: transcripts.append((role, text)),
        on_turn_event=events.append,
    )
    voice._provider = "antigravity"
    voice._live_active = True

    fixture = (
        "\x1b[2J\x1b[H"
        "▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀\r\n"
        "▄▀▀ ▀▀▄  Antigravity\r\n"
        "auto · Gemini Hydrogen · low · ▃ 37%(5d)\r\n"
        "> /voice   Dictate a prompt or start live voice\r\n"
        "> /add-dir   Add a directory to the workspace\r\n"
        "Talk to the agent; typed prompts still work.\r\n"
        "f6 mutes the microphone · Esc on an empty prompt hangs up\r\n"
        "> [Veil Context] Mode: NORMAL\r\n"
        "Understood, I'll keep that in mind.\r\n"
        "> Check my inbox status\r\n"
        "● Calling veil_ui_controls (ctrl+o to expand)\r\n"
        "● Called veil_ui_controls (ctrl+o to expand)\r\n"
        "Inbox has 2 unread messages.\r\n"
        "> Search the repo for server.py\r\n"
        "● Exploring workspace (ctrl+o to expand)\r\n"
        "○ Explored workspace (ctrl+o to expand)\r\n"
        "Found veil/server.py.\r\n"
        "> Summarize the latest commit\r\n"
        "Latest commit adds unified ACP and WebSocket support.\r\n"
        "> Stop for now\r\n"
        "Okay, standing by.\r\n"
    )
    voice.feed_raw(fixture)
    voice.stop_live_voice(close_process=False)

    user_turns = [body for role, body in transcripts if role == "user"]
    assistant_turns = [body for role, body in transcripts if role == "assistant"]
    assert user_turns == [
        "Check my inbox status",
        "Search the repo for server.py",
        "Summarize the latest commit",
        "Stop for now",
    ]
    assert len(assistant_turns) == 4

    # Verify exactly 2 deduplicated tool steps across the transcript (Calling->Called & Exploring->Explored)
    step_starts = [e for e in events if e["event"] == "step_start"]
    step_dones = [e for e in events if e["event"] == "step_done"]
    assert len(step_starts) == 2
    assert len(step_dones) == 2

    all_output = "\n".join(body for _, body in transcripts)
    for forbidden in (
        "▀▀",
        "▄▀▀",
        "▃",
        "37%(5d)",
        "/voice",
        "/add-dir",
        "Dictate a prompt",
        "Add a directory",
        "Talk to the agent",
        "f6 mutes",
        "Esc on an empty prompt",
        "[Veil Context]",
        "Understood, I'll keep that in mind.",
        "ctrl+o to expand",
        "● Calling",
        "○ Explored",
    ):
        assert forbidden not in all_output, f"Leak detected: {forbidden!r}"


def test_ocr_find_text_bbox_and_annotate_norm_default():
    img = Image.new("RGB", (800, 400), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 28)
    except Exception:
        font = ImageFont.load_default()
    target = "Jay Mehta"
    pos = (320, 190)
    tb = draw.textbbox(pos, target, font=font)
    true_cx = (tb[0] + tb[2]) / 2.0
    true_cy = (tb[1] + tb[3]) / 2.0
    draw.text(pos, target, fill=(0, 0, 0), font=font)

    hit = find_text_bbox_in_image(img, target, origin_x=0, origin_y=0)
    assert hit is not None
    assert abs(hit["cx"] - true_cx) <= 3.0
    assert abs(hit["cy"] - true_cy) <= 3.0

    # resolve_annotate_target_shapes converts target_text into pixel-space circle/rect/arrow
    shapes, matched, err = resolve_annotate_target_shapes(
        {"operation": "draw", "target_text": target, "type": "circle", "label": "Name"},
        monitor_index=1,
        locate_fn=lambda _q, monitor_index=1: hit,
    )
    assert err is None and len(matched) == 1
    assert shapes[0]["coord_space"] == "pixel"
    assert abs(shapes[0]["x"] - hit["cx"]) <= 0.1
    assert abs(shapes[0]["y"] - hit["cy"]) <= 0.1

    # AnnotateOverlay defaults coord_space to "norm" (requires QApplication)
    from PySide6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])
    ov = AnnotateOverlay(stealth_enabled=False)
    assert ov._coord_space == "norm"

    # dashboard_html.py defines window.setWindowMaximized to avoid ReferenceError
    assert "window.setWindowMaximized" in DASHBOARD_HTML


def test_wm_nchittest_125_dpi_physical_rect_keeps_controls_and_close_clickable():
    from PySide6.QtWidgets import QApplication
    from veil.history import ActivityStore
    from veil.ui.dashboard import DashboardDialog

    _app = QApplication.instance() or QApplication([])
    dash = DashboardDialog(ActivityStore(), stealth_enabled=False, initial_width=1000, initial_height=720)
    dash.resize(1000, 720)
    dash.show()
    _app.processEvents()

    dpr = 1.25
    left_px, top_px = 100, 80
    # True physical window rect is 1000*1.25 x 720*1.25 = 1250 x 900
    right_px = left_px + int(round(1000 * dpr))
    bottom_px = top_px + int(round(720 * dpr))
    phys_rect = (left_px, top_px, right_px, bottom_px)

    # Outer 6px physical perimeter (8px at 125% DPI) triggers resize
    assert dash._hit_test_physical(left_px + 2, top_px + 200, rect=phys_rect, dpr=dpr) == 10  # HTLEFT
    assert dash._hit_test_physical(right_px - 2, top_px + 200, rect=phys_rect, dpr=dpr) == 11  # HTRIGHT
    assert dash._hit_test_physical(left_px + 200, bottom_px - 2, rect=phys_rect, dpr=dpr) == 15  # HTBOTTOM

    # Inner points near right/bottom edges (would have falsely triggered resize under logical-vs-physical bug!)
    # e.g. 950px inside a 1250px physical window (~76% across) and 20px inside the right/bottom physical edge
    assert dash._hit_test_physical(right_px - 20, top_px + 300, rect=phys_rect, dpr=dpr) == 1  # HTCLIENT
    assert dash._hit_test_physical(left_px + 600, bottom_px - 20, rect=phys_rect, dpr=dpr) == 1  # HTCLIENT
    assert dash._hit_test_physical(left_px + 995, top_px + 715, rect=phys_rect, dpr=dpr) == 1  # HTCLIENT

    # Close button -> HTCLIENT (1)
    cg = dash._btn_close.geometry()
    assert (
        dash._hit_test_physical(
            left_px + int(cg.center().x() * dpr),
            top_px + int(cg.center().y() * dpr),
            rect=phys_rect,
            dpr=dpr,
        )
        == 1
    )

    # Maximize button -> HTMAXBUTTON (9)
    mg = dash._btn_max.geometry()
    assert (
        dash._hit_test_physical(
            left_px + int(mg.center().x() * dpr),
            top_px + int(mg.center().y() * dpr),
            rect=phys_rect,
            dpr=dpr,
        )
        == 9
    )

    # Empty titlebar drag zone -> HTCAPTION (2)
    assert dash._hit_test_physical(left_px + int(200 * dpr), top_px + int(18 * dpr), rect=phys_rect, dpr=dpr) == 2
    dash.close()


def test_startup_greeting_name_extraction_rejects_bio_and_prompt_leaks(tmp_path):
    from veil.config import VeilConfig, save_profile_md
    from veil.connectors.base import build_startup_greeting_prompt
    from veil.connectors.pty_voice import _is_partial_or_internal_prompt

    save_profile_md(
        "Name: Jay Abhay Mehta (legal). Uses Jay Mehta professionally. Resume file: Jay_Mehta_CV_2026.pdf\n"
        "Role: Founder building Veil.\n",
        config_dir=tmp_path,
    )
    cfg = VeilConfig()
    short_name = cfg.resolve_preferred_address(config_dir=tmp_path)
    assert len(short_name.split()) <= 3
    assert len(short_name) <= 30
    assert "(" not in short_name
    assert "Resume" not in short_name
    assert "Uses Jay" not in short_name
    assert short_name == "Jay Abhay Mehta"

    # Explicit Preferred Name overrides Name
    save_profile_md(
        "Name: Jay Abhay Mehta (legal). Uses Jay Mehta professionally.\n"
        "Preferred Name: Mr. Mehta\n",
        config_dir=tmp_path,
    )
    assert cfg.resolve_preferred_address(config_dir=tmp_path) == "Mr. Mehta"

    greet = build_startup_greeting_prompt("Mr. Mehta")
    assert _is_partial_or_internal_prompt(greet) is True
    assert _is_partial_or_internal_prompt("voice live") is True
    assert _is_partial_or_internal_prompt("[V") is True
    assert _is_partial_or_internal_prompt("[Veil Conte") is True
    assert _is_partial_or_internal_prompt("Open Chrome for me") is False


def test_acp_mode_update_strings_never_create_assistant_messages():
    events: list[dict] = []
    conn = ACPConnector("antigravity", permission_mode="auto")
    conn.on_turn_event = events.append
    conn._active_turn_id = "t-mode-1"

    # Structured current_mode_update event updates permission_mode and emits ZERO text deltas
    conn._on_acp_update({"update": {"sessionUpdate": "current_mode_update", "currentModeId": "accept-edits"}})
    conn._on_acp_update({"update": {"sessionUpdate": "current_mode_update", "currentModeId": "default"}})
    assert conn.permission_mode == "review"
    conn._on_acp_update({"update": {"sessionUpdate": "current_mode_update", "currentModeId": "auto"}})
    assert conn.permission_mode == "auto"

    # Raw bare mode string chunk before any real prose is ignored
    conn._on_acp_update({"update": {"sessionUpdate": "agent_message_chunk", "content": {"text": "accept-edits"}}})
    conn._on_acp_update({"update": {"sessionUpdate": "agent_message_chunk", "content": {"text": "default"}}})
    assert [e for e in events if e["event"] == "text_delta"] == []
    assert conn._message_chunks == []

    # Real assistant reply still streams normally
    conn._on_acp_update({"update": {"sessionUpdate": "agent_message_chunk", "content": {"text": "Hello!"}}})
    assert [e["text"] for e in events if e["event"] == "text_delta"] == ["Hello!"]


def test_dashboard_render_process_terminated_auto_reloads():
    from unittest.mock import patch
    from PySide6.QtWebEngineCore import QWebEnginePage
    from PySide6.QtWidgets import QApplication
    from veil.history import ActivityStore
    from veil.ui.dashboard import DashboardDialog, _LoggingWebEnginePage

    _app = QApplication.instance() or QApplication([])
    dash = DashboardDialog(ActivityStore(), stealth_enabled=False)
    try:
        assert isinstance(dash.view.page(), _LoggingWebEnginePage)
        dash._frontend_url = "http://127.0.0.1:12345/"
        dash._using_react_ui = True
        scheduled: list[tuple[int, object]] = []
        with patch("veil.ui.dashboard.QTimer.singleShot", side_effect=lambda ms, fn: scheduled.append((ms, fn))):
            dash.view.page().renderProcessTerminated.emit(
                QWebEnginePage.RenderProcessTerminationStatus.CrashedTerminationStatus, 1
            )
        assert len(scheduled) == 1
        assert scheduled[0][0] == 300
    finally:
        dash.close()

