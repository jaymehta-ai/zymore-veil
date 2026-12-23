"""Tests for canonical global %APPDATA%\\Veil\\conversations\\ retention, zero-truncation round-trip, and cross-CLI handoff."""

from __future__ import annotations

import json

from veil.conversations import ConversationStore


def test_conversation_persistence_and_index_crud(tmp_path):
    store = ConversationStore(workspace_dir=str(tmp_path / "proj"), fallback_root=tmp_path)
    cid = store.create_conversation(provider="claude_cli", title="")
    store.append_turn(cid, "user", "Design the /health endpoint cleanly", provider="claude_cli")
    store.append_turn(cid, "assistant", "Added GET /health returning 200 OK.", provider="claude_cli", duration_ms=850.0)
    store.set_native_session(cid, "claude_cli", "claude-sess-123")

    assert (tmp_path / "conversations" / "index.json").is_file()
    cdir = tmp_path / "conversations" / cid
    assert (cdir / "meta.json").is_file()
    assert (cdir / "transcript.jsonl").is_file()
    assert store.get_native_session(cid, "claude_cli") == "claude-sess-123"
    assert len(store.read_transcript(cid)) == 2

    # Rename, pin, search, and reload from a brand new store instance (simulates app restart)
    assert store.rename_conversation(cid, "Health Endpoint Plan") is True
    assert store.pin_conversation(cid, True) is True

    reloaded = ConversationStore(fallback_root=tmp_path)
    listed = reloaded.list_conversations(query="Health")
    assert len(listed) == 1
    assert listed[0]["title"] == "Health Endpoint Plan"
    assert listed[0]["pinned"] is True
    assert listed[0]["message_count"] == 2
    assert reloaded.delete_conversation(cid) is True
    assert reloaded.list_conversations() == []


def test_long_multiturn_untruncated_roundtrip_and_legacy_migration(tmp_path):
    # 1. Seed a legacy workspace .veil/conversations folder and verify clean migration
    legacy_ws = tmp_path / "legacy_repo"
    legacy_dir = legacy_ws / ".veil" / "conversations" / "conv-legacy-01"
    legacy_dir.mkdir(parents=True, exist_ok=True)
    (legacy_dir / "meta.json").write_text(json.dumps({"id": "conv-legacy-01", "title": "Legacy Thread", "updated_at": 100.0}), encoding="utf-8")
    (legacy_dir / "transcript.jsonl").write_text(json.dumps({"role": "user", "text": "Old message"}) + "\n", encoding="utf-8")

    store = ConversationStore(workspace_dir=str(legacy_ws), fallback_root=tmp_path)
    assert any(t["id"] == "conv-legacy-01" for t in store.list_conversations())

    # 2. Save a > 6,000-char assistant response with multiple sections, fenced code, quotes, <angle> tags & tool steps
    long_body = "\n\n".join(
        [
            "# Architecture Audit",
            'Quotes "double" and \'single\' plus raw <div class="raw">angle <T> brackets</div>.',
            "```python\ndef check(x: list[int]) -> bool:\n    return len(x) > 0 and x[0] < 42\n```",
            *[f"## Section {i}\n" + ("Detailed verification line with exact tokens. " * 14) for i in range(1, 12)],
        ]
    )
    assert len(long_body) > 6000

    cid = store.create_conversation(provider="antigravity", title="Long Roundtrip", model="gemini-neon", effort="low")
    store.append_turn(cid, "user", "Give me the full audit.", provider="antigravity", redact=False)
    store.append_turn(
        cid,
        "assistant",
        long_body,
        provider="antigravity",
        model="gemini-neon",
        steps=[{"type": "mcp_tool", "label": "veil_screenshot", "duration_ms": 140.0}],
        duration_ms=2400.0,
        redact=False,
    )

    # Re-instantiate store and assert exact character-for-character equality
    reloaded = ConversationStore(fallback_root=tmp_path)
    turns = reloaded.read_transcript(cid, limit=0)
    assert len(turns) == 2
    assert turns[1]["text"] == long_body
    assert turns[1]["steps"][0]["label"] == "veil_screenshot"
    assert turns[1]["duration_ms"] == 2400.0


def test_seamless_cross_cli_handoff(tmp_path):
    store = ConversationStore(workspace_dir=str(tmp_path), fallback_root=tmp_path)
    cid = store.create_conversation(provider="claude_cli", title="Refactor")
    store.append_turn(cid, "user", "Fix login timeout", provider="claude_cli")
    store.append_turn(cid, "assistant", "Updated timeout to 30s in auth.py.", provider="claude_cli")

    assert store.build_handoff_context(cid, "claude_cli") == ""

    handoff = store.build_handoff_context(cid, "codex")
    assert "[Cross-CLI Handoff from claude_cli to codex]" in handoff
    assert "Fix login timeout" in handoff
    assert "Updated timeout to 30s in auth.py." in handoff
    assert (tmp_path / "conversations" / cid / "handoff.md").is_file()

    store.append_turn(cid, "user", "Add unit tests", provider="codex")
    store.append_turn(cid, "assistant", "Added test_auth.py.", provider="codex")
    handoff2 = store.build_handoff_context(cid, "antigravity")
    assert "[Cross-CLI Handoff from codex to antigravity]" in handoff2
    assert "Added test_auth.py." in handoff2
