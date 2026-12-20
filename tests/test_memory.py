"""Tests for Veil's embedded SurrealDB (SurrealKV) agentic memory, per-conversation threads, and RAG."""

from __future__ import annotations


def test_surrealdb_memory_persistence_threads_and_rag(tmp_path):
    from veil.memory import AgentMemoryStore

    db_dir = tmp_path / "surreal_mem"
    store = AgentMemoryStore(db_dir=db_dir)
    assert "surrealdb" in store.backend_name

    # 1. Per-conversation threads stay isolated and restorable
    t1 = store.new_thread("Instagram Outreach")
    store.remember_turn(t1, "Remember that my primary browser is Chrome", "Noted, I'll use Chrome.")
    store.remember_turn(t1, "Open Instagram and check inbox", "Opened Instagram DMs.")

    t2 = store.new_thread("Video Editing")
    store.remember_turn(t2, "Open Premiere Pro", "Launched Premiere Pro.")

    threads = store.list_threads()
    assert len(threads) >= 2
    h1 = store.get_thread_history(t1)
    h2 = store.get_thread_history(t2)
    assert any("Instagram" in m["content"] for m in h1)
    assert all("Premiere" not in m["content"] for m in h1)
    assert any("Premiere" in m["content"] for m in h2)

    # 2. Fact upsert updates existing fact and RAG retrieves it
    store.upsert_fact("pref_editor", "Preferred editor is VS Code", category="preference", source_thread=t1)
    store.upsert_fact("pref_editor", "Preferred editor is Antigravity IDE", category="preference", source_thread=t1)
    rag = store.retrieve_context("Which editor and browser do I prefer?", thread_id=t2, limit=5)
    assert "Antigravity IDE" in rag
    assert "VS Code" not in rag
    assert "Chrome" in rag
    store.close()

    # 3. Re-opening SurrealKV on disk preserves all threads and facts
    reopened = AgentMemoryStore(db_dir=db_dir)
    hits = reopened.search_memory("Antigravity IDE", limit=5)
    assert any("Antigravity IDE" in h["text"] for h in hits)
    assert reopened.forget_fact("Antigravity IDE") >= 1
    reopened.close()


def test_router_per_thread_switch_and_rag_injection(monkeypatch, tmp_path):
    from veil.config import VeilConfig
    from veil.connectors.base import AgentTurn
    from veil.connectors.router import AgentRouter
    from veil.memory import AgentMemoryStore
    from veil.win32.screen import ScreenShot

    mem = AgentMemoryStore(db_dir=tmp_path / "router_surreal")
    seen_ctx: list[str] = []

    class StubScreen:
        def capture(self, **kwargs):
            return ScreenShot(1920, 1080, 0, 0, b"", b"SHOT", image_width=1280, image_height=720)

    class StubUIA:
        def foreground_info(self):
            return 1, "Desktop"

        def resolve_target_window(self, **kwargs):
            return 1, "Desktop"

        def list_open_windows(self):
            return []

        def list_controls(self, **kwargs):
            return "Desktop", []

    class FakeProv:
        id = "mock"
        name = "Mock"

        def status(self):
            return None

        def plan_step(self, prompt, shot, controls_text, history):
            seen_ctx.append(controls_text)
            return AgentTurn(reply="Got it.", actions=[], done=True)

    router = AgentRouter(VeilConfig(), uia=StubUIA(), screen=StubScreen(), memory_store=mem)
    monkeypatch.setattr(router, "_candidate_providers", lambda: [FakeProv()])

    router.run_command("Remember that my favorite coffee is espresso")
    first_tid = router.active_thread_id
    assert first_tid

    # Start a new conversation thread; RAG still recalls the fact from SurrealDB!
    router.reset_session()
    assert router.active_thread_id == ""
    router.run_command("What is my favorite coffee?")
    assert len(seen_ctx) == 2 and "espresso" in seen_ctx[1]

    # Switching back to first_tid restores its exact history
    restored = router.switch_thread(first_tid)
    assert any("espresso" in m["content"] for m in restored)
    router.close()


def test_surrealdb_restores_newest_turns_and_uses_active_window(tmp_path):
    from veil.memory import AgentMemoryStore

    store = AgentMemoryStore(db_dir=tmp_path / "newest_mem")
    tid = store.new_thread("Long Chat")
    for idx in range(1, 5):
        store.remember_turn(
            tid,
            f"Turn {idx} prompt",
            f"Turn {idx} reply",
            active_window="PremierePro" if idx == 4 else "Chrome",
        )
    # limit=2 must return Turn 3 and Turn 4 (newest), in chronological order [3, 4]
    recent = store.get_thread_history(tid, limit=2)
    contents = [m["content"] for m in recent]
    assert any("Turn 3" in c for c in contents) and any("Turn 4" in c for c in contents)
    assert not any("Turn 1" in c for c in contents)
    assert contents[0].startswith("Turn 3")

    hits = store.search_memory("PremierePro", limit=3)
    assert any("PremierePro" in h["text"] for h in hits)

    # active_window is PII-redacted when redact=True and episodes can be deleted
    store.remember_turn(tid, "Check mail", "Checked", active_window="Inbox - secret@example.com", redact=True)
    mail_hits = store.search_memory("Check mail", limit=5)
    assert all("secret@example.com" not in h["text"] for h in mail_hits)
    ep = next((h for h in mail_hits if h["kind"] == "episode" and h.get("key")), None)
    assert ep is not None and store.delete_memory_item("episode", ep["key"]) is True
    store.close()
