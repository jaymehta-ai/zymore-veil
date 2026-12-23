"""Unit tests for default low effort, dynamic Model/Effort catalogs (AGY + mock Codex), and hidden ConPTY voice."""

from __future__ import annotations

from unittest.mock import patch

from veil.config import VeilConfig, clamp_effort, format_cli_command_preview
from veil.connectors.codex import CodexConnector
from veil.connectors.model_catalog import (
    parse_agy_models_output,
    parse_codex_models_json,
    resolve_agy_model_and_effort,
    resolve_codex_model_and_effort,
)
from veil.connectors.pty_voice import strip_ansi


def test_default_effort_is_low_everywhere():
    cfg = VeilConfig()
    assert cfg.thinking_effort == "low"
    assert cfg.local_voice_enabled is False
    assert clamp_effort("none", ["low", "medium", "high"]) == "low"
    assert clamp_effort("low", ["medium", "high"]) == "medium"
    assert "--effort low" in format_cli_command_preview("antigravity", "", "low", "auto")


def test_parse_agy_models_groups_families_and_maps_efforts():
    raw = "\n".join(
        [
            "gemini-helium-low\tGemini Helium (Low)",
            "gemini-helium-medium\tGemini Helium (Medium)",
            "gemini-helium-high\tGemini Helium (High)",
            "gemini-helium-xhigh\tGemini Helium (XHigh)",
            "gemini-pro-orchestrator-neon\tOrchestrator (Neon)",
        ]
    )
    items = parse_agy_models_output(raw)
    assert len(items) == 2
    helium = items[0]
    assert helium["title"] == "Gemini Helium"
    assert helium["supported_efforts"] == ["low", "medium", "high", "xhigh"]
    assert helium["model"] == "gemini-helium-low"  # defaults to lowest supported ('low')

    # Resolving family + effort swaps to baked slug without redundant --effort
    slug, eff = resolve_agy_model_and_effort("gemini-helium-low", "high", catalog=items)
    assert slug == "gemini-helium-high"
    assert eff == ""

    # Orchestrator includes /model note
    orch = items[1]
    assert "planner/executor" in orch["sub"]


def test_mock_codex_dynamic_catalog_and_unsupported_effort_clamping():
    # Mock-tested (Codex CLI is not installed locally on this machine)
    raw_json = {
        "models": [
            {
                "slug": "gpt-6.1-sol",
                "display_name": "GPT-6.1 Sol",
                "supported_reasoning_levels": [{"effort": "low"}, {"effort": "medium"}, {"effort": "high"}, {"effort": "xhigh"}],
            },
            {
                "slug": "gpt-6.2-astra",
                "display_name": "GPT-6.2 Astra",
                "supported_reasoning_levels": ["medium", "high", "max", "ultra"],
            },
            {
                "slug": "gpt-old-stale",
                "display_name": "Stale Model",
                "stale": True,
                "supported_reasoning_levels": ["low"],
            },
        ]
    }
    catalog = parse_codex_models_json(raw_json)
    assert [m["model"] for m in catalog] == ["gpt-6.1-sol", "gpt-6.2-astra"]

    # Rejects/clamps unsupported 'none' on gpt-6.1-sol -> 'low'
    slug, eff = resolve_codex_model_and_effort("gpt-6.1-sol", "none", catalog=catalog)
    assert slug == "gpt-6.1-sol"
    assert eff == "low"

    # Clamps unsupported 'low' on gpt-6.2-astra -> lowest supported ('medium')
    slug2, eff2 = resolve_codex_model_and_effort("gpt-6.2-astra", "low", catalog=catalog)
    assert slug2 == "gpt-6.2-astra"
    assert eff2 == "medium"

    # CodexConnector emits exact `-m <slug> -c model_reasoning_effort=<level>`
    codex = CodexConnector(model="gpt-6.1-sol", effort="none", permission_mode="auto")
    with patch("veil.connectors.codex.find_codex_command", return_value=["codex.exe"]):
        cmd = codex._build_cmd("hello", catalog=catalog)
        assert "-m" in cmd and "gpt-6.1-sol" in cmd
        assert "-c" in cmd and "model_reasoning_effort=low" in cmd
        assert "model_reasoning_effort=none" not in cmd


def test_strip_ansi_cleans_conpty_escape_sequences():
    raw = "\x1b[32mVoice live connected\x1b[0m\r\n\x1b]0;Antigravity\x07Listening..."
    clean = strip_ansi(raw)
    assert "\x1b" not in clean
    assert "Voice live connected" in clean
    assert "Listening..." in clean


def test_pyte_hidden_conpty_voice_strips_chrome_separates_thinking_and_deduplicates():
    """Feed a realistic noisy `agy /voice live` stream with split ANSI codes, spinners, footers,
    interleaved thoughts, and duplicate screen redraws; assert separated thinking + ONE clean assistant turn."""
    from veil.connectors.pty_voice import HiddenConPTYVoice

    events: list[dict] = []
    transcripts: list[tuple[str, str]] = []
    statuses: list[str] = []

    voice = HiddenConPTYVoice(
        on_status=statuses.append,
        on_transcript=lambda role, text: transcripts.append((role, text)),
        on_turn_event=events.append,
    )
    voice._provider = "antigravity"
    voice._live_active = True

    # Realistic noisy chunks: split CSI escape sequences across chunks, orphaned CSI fragment,
    # braille spinners, live footer, nav hints, horizontal rules, interleaved thought + response,
    # duplicate full-screen redraws, and hangup notice.
    chunks = [
        # Chunk 1: startup banner + split ANSI sequence ending mid-CSI
        "\x1b[2J\x1b[H"
        "Introducing Antigravity CLI\r\n"
        "────────────────────────────────────────────\r\n"
        "? for shortcuts  accept-edits mode  ctx 0%\r\n"
        "\x1b[38;2;122;162;",
        # Chunk 2: rest of split CSI + live footer + spinner + thought header & indented thought
        "247m● Live 01:08 · speaking · f6 mute · f7 hang up\x1b[0m\r\n"
        "⠋ Generating...\r\n"
        "▸ Thought for 2.4s\r\n"
        "  Checking the deployment status before answering.\r\n"
        "  All health checks are green.\r\n"
        "\r\n"
        "[38;2;122;162;247mEverything is deployed and healthy.\r\n",
        # Chunk 3: full-screen repaint (clear + cursor home) duplicating the exact same thought + response + adding 2nd line + chrome
        "\x1b[2J\x1b[H"
        "────────────────────────────────────────────\r\n"
        "● Live 01:09 · speaking · f6 mute · f7 hang up\r\n"
        "⠙ Generating...\r\n"
        "▸ Thought for 2.4s\r\n"
        "  Checking the deployment status before answering.\r\n"
        "  All health checks are green.\r\n"
        "\r\n"
        "Everything is deployed and healthy.\r\n"
        "Latency is steady at 42ms.\r\n"
        "ctx 0%\r\n"
        "↑/↓ Navigate · enter Select · tab Complete · esc to cancel\r\n"
        "↓ 5 more\r\n",
        # Chunk 4: another repaint on hangup using cursor home + clear-to-EOL per line + Stopped voice chat banner
        "\x1b[H"
        "● Live 01:10 · listening · f6 mute · f7 hang up\x1b[K\r\n"
        "▸ Thought for 2.4s\x1b[K\r\n"
        "  Checking the deployment status before answering.\x1b[K\r\n"
        "  All health checks are green.\x1b[K\r\n"
        "\x1b[K\r\n"
        "Everything is deployed and healthy.\x1b[K\r\n"
        "Latency is steady at 42ms.\x1b[K\r\n"
        "⎿ 🎤 Stopped voice chat\x1b[K\r\n"
        "ctx 0%  esc to cancel  ↓ 5 more\x1b[K\r\n"
        "\x1b[J",
    ]

    for ch in chunks:
        voice.feed_raw(ch)

    # Calling stop_live_voice after hangup must NOT duplicate the finalized turn
    voice.stop_live_voice(close_process=False)

    event_types = [e["event"] for e in events]
    assert "turn_start" in event_types
    assert "thinking_delta" in event_types
    assert "thinking_done" in event_types
    assert "text_delta" in event_types
    assert event_types.count("turn_done") == 1

    thinking_joined = "".join(e["text"] for e in events if e["event"] == "thinking_delta")
    text_joined = "".join(e["text"] for e in events if e["event"] == "text_delta")
    turn_done = next(e for e in events if e["event"] == "turn_done")

    # Thinking is strictly separated from assistant response
    assert "Checking the deployment status before answering." in thinking_joined
    assert "All health checks are green." in thinking_joined
    assert "Everything is deployed" not in thinking_joined
    assert "Checking the deployment status" not in text_joined

    # Response is clean, deduplicated, and free of ANSI/spinner/footer/chrome leaks
    expected_reply = "Everything is deployed and healthy.\nLatency is steady at 42ms."
    assert text_joined == expected_reply
    assert turn_done["full_text"] == expected_reply
    assert turn_done["thinking_ms"] == 2400.0
    for forbidden in (
        "\x1b",
        "[38;2;",
        "⠋",
        "⠙",
        "Generating...",
        "● Live",
        "f6 mute",
        "f7 hang up",
        "ctx 0%",
        "↑/↓ Navigate",
        "esc to cancel",
        "↓ 5 more",
        "Stopped voice chat",
        "───",
    ):
        assert forbidden not in turn_done["full_text"]
        assert forbidden not in turn_done["thinking_text"]

    # Exactly ONE clean finalized assistant transcript entry
    assistant_transcripts = [body for role, body in transcripts if role == "assistant"]
    assert assistant_transcripts == [expected_reply]


def test_antigravity_stream_json_routes_stages_and_persists_transcript(tmp_path):
    """Verify Antigravity stream-json strictly separates thinking, tool steps, file_changes, and prose,
    and AgentRouter persists + reloads all fields identically via ConversationStore."""
    import json
    from veil.connectors.antigravity import AntigravityConnector
    from veil.connectors.router import AgentRouter
    from veil.conversations import ConversationStore

    stream_lines = [
        json.dumps({"event": "init", "conversation_id": "agy-conv-99"}) + "\n",
        json.dumps(
            {
                "event": "step_update",
                "step_update": {
                    "step_type": "thought",
                    "state": "ACTIVE",
                    "thought_delta": "Inspecting router.py before editing.",
                },
            }
        )
        + "\n",
        json.dumps(
            {
                "event": "step_update",
                "step_update": {
                    "step_type": "thought",
                    "state": "DONE",
                    "tokens": 18,
                },
            }
        )
        + "\n",
        json.dumps(
            {
                "event": "step_update",
                "step_update": {
                    "step_id": "call-1",
                    "step_type": "mcp_tool",
                    "tool_name": "edit_file",
                    "state": "ACTIVE",
                    "detail": "veil/connectors/router.py",
                },
            }
        )
        + "\n",
        json.dumps(
            {
                "event": "step_update",
                "step_update": {
                    "step_id": "call-1",
                    "step_type": "mcp_tool",
                    "tool_name": "edit_file",
                    "state": "DONE",
                    "path": "veil/connectors/router.py",
                    "added": 14,
                    "removed": 2,
                    "status": "modified",
                },
            }
        )
        + "\n",
        json.dumps(
            {
                "event": "step_update",
                "step_update": {
                    "step_type": "assistant_message",
                    "state": "ACTIVE",
                    "text_delta": "Updated `router.py` ",
                },
            }
        )
        + "\n",
        json.dumps(
            {
                "event": "step_update",
                "step_update": {
                    "step_type": "assistant_message",
                    "state": "ACTIVE",
                    "text_delta": "with typed turn events.",
                },
            }
        )
        + "\n",
        json.dumps(
            {
                "event": "result",
                "result": {
                    "status": "SUCCESS",
                    "conversation_id": "agy-conv-99",
                    "response": "Updated `router.py` with typed turn events.",
                },
            }
        )
        + "\n",
    ]

    class _FakeStdin:
        def write(self, s):
            pass

        def flush(self):
            pass

        def close(self):
            pass

    class _FakeProc:
        def __init__(self):
            self.stdin = _FakeStdin()
            self.stdout = iter(stream_lines)
            self.stderr = iter([])
            self.returncode = 0

        def poll(self):
            return None

        def terminate(self):
            pass

        def wait(self, timeout=None):
            pass

    seen_events: list[dict] = []
    cfg = VeilConfig(provider="antigravity", execution_mode="off")
    store = ConversationStore(workspace_dir=str(tmp_path), fallback_root=tmp_path)
    router = AgentRouter(cfg, conversation_store=store, turn_event_callback=seen_events.append)
    agy = AntigravityConnector(permission_mode="auto")
    router._antigravity = agy

    with patch("veil.connectors.antigravity.find_agy_cli", return_value="agy.exe"), patch(
        "veil.connectors.antigravity.subprocess.Popen", return_value=_FakeProc()
    ):
        res = router.run_command("Wire turn events")

    assert res.reply == "Updated `router.py` with typed turn events."
    # Verify strict event ordering & separation
    ev_names = [e["event"] for e in seen_events]
    assert ev_names[0] == "turn_start"
    assert "thinking_delta" in ev_names
    assert "thinking_done" in ev_names
    assert "step_start" in ev_names
    assert "step_done" in ev_names
    assert "file_changes" in ev_names
    assert "text_delta" in ev_names
    assert ev_names[-1] == "turn_done"

    prose = "".join(e["text"] for e in seen_events if e["event"] == "text_delta")
    assert prose == "Updated `router.py` with typed turn events."
    assert "Inspecting router.py" not in prose

    # Reload via switch_conversation() and assert all rich fields round-trip intact
    conv_id = router.active_conversation_id
    reloaded = router.switch_conversation(conv_id)
    assert len(reloaded) == 2
    assistant_row = reloaded[1]
    assert assistant_row["text"] == "Updated `router.py` with typed turn events."
    assert assistant_row["thinking_text"] == "Inspecting router.py before editing."
    assert len(assistant_row["steps"]) == 1
    assert assistant_row["steps"][0]["label"] == "edit_file"
    assert assistant_row["steps"][0]["kind"] == "edit"
    assert assistant_row["file_changes"] == [
        {"path": "veil/connectors/router.py", "added": 14, "removed": 2, "status": "modified"}
    ]
