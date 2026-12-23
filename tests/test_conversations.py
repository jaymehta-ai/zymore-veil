"""Tests for folder-based .veil/conversations/<id>/ storage and seamless cross-CLI handoff."""

from __future__ import annotations

from veil.conversations import ConversationStore


def test_conversation_persistence_in_workspace(tmp_path):
    store = ConversationStore(workspace_dir=str(tmp_path))
    cid = store.create_conversation(provider="claude_cli", title="Build API")
    store.append_turn(cid, "user", "Design the /health endpoint", provider="claude_cli")
    store.append_turn(cid, "assistant", "Added GET /health returning 200 OK.", provider="claude_cli")
    store.set_native_session(cid, "claude_cli", "claude-sess-123")

    cdir = tmp_path / ".veil" / "conversations" / cid
    assert (cdir / "meta.json").is_file()
    assert (cdir / "transcript.jsonl").is_file()
    assert store.get_native_session(cid, "claude_cli") == "claude-sess-123"
    assert len(store.read_transcript(cid)) == 2


def test_seamless_cross_cli_handoff(tmp_path):
    store = ConversationStore(workspace_dir=str(tmp_path))
    cid = store.create_conversation(provider="claude_cli", title="Refactor")
    store.append_turn(cid, "user", "Fix login timeout", provider="claude_cli")
    store.append_turn(cid, "assistant", "Updated timeout to 30s in auth.py.", provider="claude_cli")

    # Same provider -> no redundant handoff block
    assert store.build_handoff_context(cid, "claude_cli") == ""

    # Switching to Codex -> automatic handoff.md + recent turns
    handoff = store.build_handoff_context(cid, "codex")
    assert "[Cross-CLI Handoff from claude_cli to codex]" in handoff
    assert "Fix login timeout" in handoff
    assert "Updated timeout to 30s in auth.py." in handoff
    assert (tmp_path / ".veil" / "conversations" / cid / "handoff.md").is_file()

    # Switching again to Antigravity after Codex responds
    store.append_turn(cid, "user", "Add unit tests", provider="codex")
    store.append_turn(cid, "assistant", "Added test_auth.py.", provider="codex")
    handoff2 = store.build_handoff_context(cid, "antigravity")
    assert "[Cross-CLI Handoff from codex to antigravity]" in handoff2
    assert "Added test_auth.py." in handoff2
