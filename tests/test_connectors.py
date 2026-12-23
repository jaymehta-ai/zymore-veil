"""Tests for direct pass-through connectors, agy wire protocol & timeouts, narrow local commands, and voice routing."""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest

from veil.config import VeilConfig
from veil.connectors.antigravity import AntigravityConnector, _PersistentAgySession
from veil.connectors.claude_cli import ClaudeCLIConnector
from veil.connectors.codex import CodexConnector
from veil.connectors.local_commands import match_local_command
from veil.connectors.opencode_cli import OpenCodeCLIConnector
from veil.connectors.router import AgentRouter
from veil.conversations import ConversationStore
from veil.ui.app import route_voice_backend


def test_narrow_local_commands_never_hijack_natural_sentences():
    assert match_local_command("/hide").ui_command == "hide"
    assert match_local_command("/display off").ui_command == "display_off"
    assert match_local_command("show numbers").ui_command == "show_numbers"
    assert match_local_command("click 3").actions[0].action == "click_number"

    # Natural spoken sentences MUST pass straight through to the CLI
    assert match_local_command("open WhatsApp and send hi to Mom").handled is False
    assert match_local_command("can you open Chrome and search for flights").handled is False
    assert match_local_command("click the send button").handled is False
    assert match_local_command("type hello world").handled is False


def test_voice_backend_routing_native_first():
    assert route_voice_backend("antigravity", "auto", False)[0] == "cli_native"
    assert route_voice_backend("codex", "auto", False)[0] == "cli_native"
    # Claude /voice is dictation-only -> unavailable unless local voice opted in
    assert route_voice_backend("claude_cli", "auto", False)[0] == "unavailable"
    assert route_voice_backend("claude_cli", "auto", True)[0] == "veil_local"
    assert route_voice_backend("opencode_cli", "auto", False)[0] == "unavailable"
    assert route_voice_backend("opencode_cli", "auto", True)[0] == "veil_local"


def test_agy_stream_json_never_uses_minus_p_and_sends_event_user():
    sess = _PersistentAgySession("agy.exe", ["--mode", "auto"], print_timeout_sec=30)
    written = []

    class _FakeStdin:
        def write(self, s):
            written.append(s)

        def flush(self):
            pass

        def close(self):
            pass

    class _FakeProc:
        def __init__(self):
            self.stdin = _FakeStdin()
            self.stdout = iter(
                [
                    json.dumps({"event": "init", "conversation_id": "conv-abc"}) + "\n",
                    json.dumps({"event": "result", "result": {"status": "SUCCESS", "response": "PONG"}}) + "\n",
                ]
            )
            self.stderr = iter([])
            self.returncode = 0

        def poll(self):
            return None

        def terminate(self):
            pass

        def wait(self, timeout=None):
            pass

    with patch("veil.connectors.antigravity.subprocess.Popen", return_value=_FakeProc()) as mock_popen:
        reply, timing = sess.send_turn("ping", timeout=15.0)
        cmd = mock_popen.call_args.args[0]
        assert "-p" not in cmd
        assert "--input-format" in cmd and "stream-json" in cmd
        assert "--print-timeout" in cmd
        sent = json.loads(written[0])
        assert sent["event"] == "user"
        assert sent["message"]["content"] == "ping"
        assert reply == "PONG"
        assert timing["conversation_id"] == "conv-abc"
        assert "spawn_ms" in timing and "first_token_ms" in timing and "total_ms" in timing


def test_agy_explicit_timeout_fails_loudly():
    sess = _PersistentAgySession("agy.exe", ["--mode", "auto"], print_timeout_sec=15)

    class _HangingProc:
        def __init__(self):
            self.stdin = MagicMock()
            self.stdout = iter([])  # blocks via empty queue below
            self.stderr = iter(["MCP init stalled\n"])
            self.returncode = None

        def poll(self):
            return None

        def terminate(self):
            pass

        def wait(self, timeout=None):
            pass

    with patch("veil.connectors.antigravity.subprocess.Popen", return_value=_HangingProc()):
        # Override queue to stay empty and verify TimeoutError fires cleanly
        sess._ensure_started()
        sess._lines = MagicMock()
        sess._lines.get.side_effect = __import__("queue").Empty
        with pytest.raises(TimeoutError):
            sess.send_turn("hang", timeout=0.05)


def test_mock_codex_claude_opencode_direct_passthrough_flags(tmp_path):
    # Mock-tested (not live-verified on this machine since only agy 1.6.2 is installed)
    codex = CodexConnector(permission_mode="auto")
    with patch("veil.connectors.codex.find_codex_command", return_value=["codex.exe"]):
        cmd = codex._build_cmd("hello")
        assert "--sandbox" in cmd and "workspace-write" in cmd
        assert "--full-auto" not in cmd

    claude = ClaudeCLIConnector(permission_mode="bypass")
    fake_proc = MagicMock(returncode=0)
    fake_proc.communicate.return_value = (json.dumps({"result": "Hi", "session_id": "s1"}), "")
    with patch("veil.connectors.claude_cli.find_claude_cli", return_value="claude.exe"), patch(
        "veil.connectors.claude_cli.subprocess.Popen", return_value=fake_proc
    ) as mp:
        assert claude.send_message("hello") == "Hi"
        assert "--permission-mode" in mp.call_args.args[0]
        assert "bypassPermissions" in mp.call_args.args[0]

    oc = OpenCodeCLIConnector(permission_mode="auto")
    fake_oc = MagicMock(returncode=0)
    fake_oc.communicate.return_value = ("Done", "")
    with patch("veil.connectors.opencode_cli.find_opencode_cli", return_value="opencode.exe"), patch(
        "veil.connectors.opencode_cli.subprocess.Popen", return_value=fake_oc
    ) as mp2:
        assert oc.send_message("hello") == "Done"
        assert "--auto" in mp2.call_args.args[0]


def test_router_cross_cli_handoff_end_to_end(tmp_path):
    cfg = VeilConfig(provider="claude_cli", execution_mode="hybrid")
    store = ConversationStore(workspace_dir=str(tmp_path))
    router = AgentRouter(cfg, conversation_store=store)

    class _FakeCLI:
        is_native_cli = True

        def __init__(self, pid):
            self.id = pid
            self.name = pid
            self.seen = []
            self.last_session_id = f"sess-{pid}"
            self.last_timing = {"spawn_ms": 1.0, "first_token_ms": 2.0, "tool_call_ms": 0.0, "total_ms": 3.0}

        def status(self):
            return MagicMock(available=True)

        def is_primed(self):
            return bool(self.seen)

        def send_message(self, prompt, resume_id="", timeout=None):
            self.seen.append(prompt)
            return f"reply-from-{self.id}"

        def close(self):
            pass

        def reset_session(self):
            pass

    c1 = _FakeCLI("claude_cli")
    c2 = _FakeCLI("antigravity")
    router._claude = c1
    router._antigravity = c2

    r1 = router.run_command("Start task X")
    assert r1.reply == "reply-from-claude_cli"

    # Switch provider mid-conversation
    router.config.provider = "antigravity"
    r2 = router.run_command("Continue task X")
    assert r2.reply == "reply-from-antigravity"
    assert "[Cross-CLI Handoff from claude_cli to antigravity]" in c2.seen[0]
    assert "Start task X" in c2.seen[0]
