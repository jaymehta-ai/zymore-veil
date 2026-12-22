"""Embedded SurrealDB (SurrealKV) Agentic Memory, Per-Conversation Threads, and Hybrid Vector RAG."""

from __future__ import annotations

import hashlib
import os
import re
import threading
import time
from pathlib import Path
from typing import Any

import numpy as np

from .config import default_config_dir
from .history import redact_pii

_EMBED_DIM = 128
_TOKEN_RE = re.compile(r"[a-z0-9_@.-]{2,}")
_REMEMBER_RE = re.compile(
    r"^\s*(?:please\s+)?(?:remember\s+(?:that\s+)?|note\s+that\s+|keep\s+in\s+mind\s+(?:that\s+)?)(.+)$",
    flags=re.IGNORECASE,
)
_PREF_RE = re.compile(
    r"\b(i\s+(?:prefer|always\s+use|use|live\s+in|work\s+at|am\s+building|am\s+the\s+founder\s+of)|my\s+(?:name|email|phone|number|company|project|timezone|browser)\s+is)\b",
    flags=re.IGNORECASE,
)


def embed_text(text: str, dim: int = _EMBED_DIM) -> list[float]:
    """Fast zero-latency local semantic vector using hashed word + character-trigram projections."""
    clean = (text or "").lower().strip()
    if not clean:
        return [0.0] * dim
    vec = np.zeros(dim, dtype=np.float32)
    tokens = _TOKEN_RE.findall(clean)
    for tok in tokens:
        h = int(hashlib.blake2b(tok.encode("utf-8"), digest_size=8).hexdigest(), 16)
        idx = h % dim
        sign = 1.0 if ((h >> 8) & 1) == 0 else -1.0
        vec[idx] += sign * 1.5
        if len(tok) >= 4:
            for i in range(len(tok) - 2):
                tri = tok[i : i + 3]
                th = int(hashlib.blake2b(tri.encode("utf-8"), digest_size=8).hexdigest(), 16)
                vec[th % dim] += (1.0 if ((th >> 8) & 1) == 0 else -1.0) * 0.4
    norm = float(np.linalg.norm(vec))
    if norm > 1e-8:
        vec /= norm
    return [round(float(x), 5) for x in vec]


def _cosine_sim(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    va = np.asarray(a, dtype=np.float32)
    vb = np.asarray(b, dtype=np.float32)
    na = float(np.linalg.norm(va))
    nb = float(np.linalg.norm(vb))
    if na < 1e-8 or nb < 1e-8:
        return 0.0
    return float(np.dot(va, vb) / (na * nb))


def _slug_id(raw: str) -> str:
    slug = re.sub(r"[^a-z0-9_]+", "_", (raw or "").lower()).strip("_")
    return slug[:48] or f"id_{int(time.time() * 1000)}"


def _rows(res: Any) -> list[dict[str, Any]]:
    if not isinstance(res, list):
        return []
    if res and isinstance(res[0], list):
        res = res[0]
    return [r for r in res if isinstance(r, dict)]


class AgentMemoryStore:
    """Thread-safe embedded SurrealDB (SurrealKV) store for per-conversation threads and agentic RAG."""

    def __init__(self, db_dir: Path | None = None, *, in_memory: bool = False) -> None:
        self.db_dir = db_dir or (default_config_dir() / "surreal_memory")
        self.in_memory = in_memory
        self._lock = threading.RLock()
        self._db: Any = None
        self.backend_name: str = "uninitialized"
        self._fallback_threads: dict[str, dict[str, Any]] = {}
        self._fallback_turns: list[dict[str, Any]] = []
        self._fallback_facts: dict[str, dict[str, Any]] = {}
        self._seq_counter = 0
        self._init_db()

    def _surreal_url(self) -> str:
        """Return an absolute SurrealKV URI (no process-wide os.chdir needed)."""
        if self.in_memory:
            return "mem://"
        self.db_dir.mkdir(parents=True, exist_ok=True)
        return f"surrealkv://{self.db_dir.resolve().as_posix()}"

    def _init_db(self) -> None:
        with self._lock:
            try:
                from surrealdb import Surreal

                url = self._surreal_url()
                db = Surreal(url)
                db.use("veil", "jarvis_memory")
                db.query(
                    """
                    DEFINE TABLE IF NOT EXISTS thread SCHEMALESS;
                    DEFINE TABLE IF NOT EXISTS memory_turn SCHEMALESS;
                    DEFINE TABLE IF NOT EXISTS memory_fact SCHEMALESS;
                    DEFINE TABLE IF NOT EXISTS has_turn TYPE RELATION;
                    DEFINE TABLE IF NOT EXISTS updated_fact TYPE RELATION;
                    """
                ).execute()
                self._db = db
                self.backend_name = f"surrealdb ({'mem' if url == 'mem://' else 'surrealkv'})"
            except Exception:
                self._db = None
                self.backend_name = "in_memory_fallback"

    def close(self) -> None:
        with self._lock:
            if self._db is not None:
                try:
                    self._db.close()
                except Exception:
                    pass
                self._db = None

    def new_thread(self, title: str = "New Conversation") -> str:
        tid = f"conv_{int(time.time() * 1000)}"
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        clean_title = (title or "New Conversation").strip()[:64]
        with self._lock:
            if self._db is not None:
                self._db.query(
                    "CREATE $rec SET tid = $tid, title = $title, created_at = $now, updated_at = $now, turn_count = 0;",
                    {"rec": self._rec("thread", tid), "tid": tid, "title": clean_title, "now": now},
                ).execute()
            else:
                self._fallback_threads[tid] = {
                    "tid": tid,
                    "title": clean_title,
                    "created_at": now,
                    "updated_at": now,
                    "turn_count": 0,
                }
        return tid

    def list_threads(self, limit: int = 30) -> list[dict[str, Any]]:
        with self._lock:
            if self._db is not None:
                rows = self._db.query(
                    "SELECT tid, title, created_at, updated_at, turn_count FROM thread ORDER BY updated_at DESC LIMIT $lim;",
                    {"lim": int(limit)},
                ).execute()
                return _rows(rows)
            items = list(self._fallback_threads.values())
            items.sort(key=lambda r: str(r.get("updated_at") or ""), reverse=True)
            return items[:limit]

    def get_thread_history(self, thread_id: str, limit: int = 24) -> list[dict[str, str]]:
        if not thread_id:
            return []
        with self._lock:
            if self._db is not None:
                rows = self._db.query(
                    "SELECT prompt, reply, created_at, seq FROM memory_turn WHERE thread_id = $tid ORDER BY seq DESC, created_at DESC LIMIT $lim;",
                    {"tid": thread_id, "lim": int(limit)},
                ).execute()
                items = _rows(rows)
                items.reverse()
            else:
                items = [t for t in self._fallback_turns if t.get("thread_id") == thread_id][-limit:]

        hist: list[dict[str, str]] = []
        for row in items:
            p = str(row.get("prompt") or "").strip()
            r = str(row.get("reply") or "").strip()
            if p:
                hist.append({"role": "user", "content": p})
            if r:
                hist.append({"role": "assistant", "content": r})
        return hist

    @staticmethod
    def _rec(table: str, key: str):
        from surrealdb import RecordID

        return RecordID(table, key)

    def upsert_fact(
        self,
        fact_key: str,
        content: str,
        category: str = "fact",
        source_thread: str = "",
        redact: bool = True,
    ) -> None:
        raw = (content or "").strip()
        if not raw:
            return
        # Never redact explicit user profile records (where email/phone are intentional autofill fields).
        clean = redact_pii(raw) if (redact and category != "profile") else raw
        key = _slug_id(fact_key)
        vec = embed_text(clean)
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        with self._lock:
            if self._db is not None:
                f_rec = self._rec("memory_fact", key)
                self._db.query(
                    """
                    UPSERT $rec SET
                        fact_key = $key,
                        category = $cat,
                        content = $content,
                        embedding = $vec,
                        source_thread = $tid,
                        updated_at = $now;
                    """,
                    {"rec": f_rec, "key": key, "cat": category, "content": clean, "vec": vec, "tid": source_thread, "now": now},
                ).execute()
                if source_thread:
                    try:
                        self._db.query(
                            "RELATE $t->updated_fact->$f SET updated_at = $now;",
                            {"t": self._rec("thread", source_thread), "f": f_rec, "now": now},
                        ).execute()
                    except Exception:
                        pass
            else:
                self._fallback_facts[key] = {
                    "fact_key": key,
                    "category": category,
                    "content": clean,
                    "embedding": vec,
                    "source_thread": source_thread,
                    "updated_at": now,
                }

    def forget_fact(self, query_or_key: str) -> int:
        q = (query_or_key or "").strip().lower()
        if not q:
            return 0
        removed = 0
        with self._lock:
            if self._db is not None:
                rows = self._db.query("SELECT fact_key, content FROM memory_fact;").execute()
                for row in _rows(rows):
                    fk = str(row.get("fact_key") or "")
                    ct = str(row.get("content") or "").lower()
                    if q in fk.lower() or q in ct:
                        self._db.query("DELETE $rec;", {"rec": self._rec("memory_fact", fk)}).execute()
                        removed += 1
            else:
                for fk in list(self._fallback_facts):
                    ct = str(self._fallback_facts[fk].get("content") or "").lower()
                    if q in fk.lower() or q in ct:
                        del self._fallback_facts[fk]
                        removed += 1
        return removed

    def clear_threads(self) -> None:
        """Delete all conversation threads and episode turns while preserving saved personal facts."""
        with self._lock:
            if self._db is not None:
                try:
                    self._db.query("DELETE thread; DELETE memory_turn;").execute()
                except Exception:
                    pass
            self._fallback_threads.clear()
            self._fallback_turns.clear()

    def delete_memory_item(self, kind: str, key: str) -> bool:
        """Delete a single fact or stored conversation turn by key/turn_id."""
        clean_key = (key or "").strip()
        if not clean_key:
            return False
        with self._lock:
            if (kind or "") == "episode":
                if self._db is not None:
                    self._db.query("DELETE $rec;", {"rec": self._rec("memory_turn", clean_key)}).execute()
                    return True
                before = len(self._fallback_turns)
                self._fallback_turns = [t for t in self._fallback_turns if t.get("turn_id") != clean_key]
                return len(self._fallback_turns) < before
            if self._db is not None:
                self._db.query("DELETE $rec;", {"rec": self._rec("memory_fact", clean_key)}).execute()
                return True
            return self._fallback_facts.pop(clean_key, None) is not None

    def _extract_and_update_facts(self, thread_id: str, prompt: str, reply: str) -> None:
        m = _REMEMBER_RE.match(prompt or "")
        if m:
            fact_text = m.group(1).strip()
            self.upsert_fact(f"explicit_{fact_text[:32]}", fact_text, category="explicit", source_thread=thread_id)
            return
        if _PREF_RE.search(prompt or ""):
            self.upsert_fact(f"pref_{prompt[:32]}", prompt.strip(), category="preference", source_thread=thread_id)

    def remember_turn(
        self,
        thread_id: str,
        prompt: str,
        reply: str,
        actions: list[str] | None = None,
        active_window: str = "",
        redact: bool = True,
    ) -> str:
        clean_p = redact_pii(prompt) if redact else prompt
        clean_r = redact_pii(reply) if redact else reply
        clean_win = redact_pii(active_window) if redact else active_window
        acts = [redact_pii(a) if redact else a for a in (actions or [])]
        # Create the thread AFTER redacting prompt so secrets never leak into thread titles.
        tid = thread_id or self.new_thread(clean_p[:48])
        summary_text = f"User: {clean_p}\nAssistant: {clean_r}" + (
            f"\nActions: {', '.join(acts[:8])}" if acts else ""
        )
        vec = embed_text(summary_text)
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        with self._lock:
            self._seq_counter += 1
            seq_val = int(time.time() * 1000) * 1000 + (self._seq_counter % 1000)
        turn_id = f"turn_{seq_val}_{os.getpid()}"
        title_snippet = (clean_p or "Conversation").strip().splitlines()[0][:52]

        with self._lock:
            if self._db is not None:
                th_rec = self._rec("thread", tid)
                tr_rec = self._rec("memory_turn", turn_id)
                self._db.query(
                    """
                    UPSERT $th_rec SET
                        tid = $tid,
                        title = title ?? $title,
                        created_at = created_at ?? $now,
                        updated_at = $now,
                        turn_count = (turn_count ?? 0) + 1;
                    CREATE $tr_rec SET
                        turn_id = $turn_id,
                        thread_id = $tid,
                        seq = $seq,
                        prompt = $prompt,
                        reply = $reply,
                        actions = $actions,
                        active_window = $win,
                        embedding = $vec,
                        created_at = $now;
                    RELATE $th_rec->has_turn->$tr_rec SET created_at = $now;
                    """,
                    {
                        "th_rec": th_rec,
                        "tr_rec": tr_rec,
                        "turn_id": turn_id,
                        "tid": tid,
                        "seq": seq_val,
                        "title": title_snippet,
                        "now": now,
                        "prompt": clean_p,
                        "reply": clean_r,
                        "actions": acts,
                        "win": clean_win[:64],
                        "vec": vec,
                    },
                ).execute()
            else:
                th = self._fallback_threads.setdefault(
                    tid,
                    {"tid": tid, "title": title_snippet, "created_at": now, "updated_at": now, "turn_count": 0},
                )
                th["updated_at"] = now
                th["turn_count"] = int(th.get("turn_count") or 0) + 1
                self._fallback_turns.append(
                    {
                        "turn_id": turn_id,
                        "thread_id": tid,
                        "prompt": clean_p,
                        "reply": clean_r,
                        "actions": acts,
                        "active_window": clean_win[:64],
                        "embedding": vec,
                        "created_at": now,
                    }
                )
            self._extract_and_update_facts(tid, clean_p, clean_r)
        return tid

    def search_memory(self, query: str, thread_id: str = "", limit: int = 5) -> list[dict[str, Any]]:
        q_clean = (query or "").strip()
        if not q_clean:
            return []
        q_vec = embed_text(q_clean)
        q_toks = set(_TOKEN_RE.findall(q_clean.lower()))

        candidates: list[dict[str, Any]] = []
        with self._lock:
            if self._db is not None:
                facts = _rows(
                    self._db.query(
                        "SELECT fact_key, category, content, updated_at, vector::similarity::cosine(embedding, $q) AS sim FROM memory_fact;",
                        {"q": q_vec},
                    ).execute()
                )
                turns = _rows(
                    self._db.query(
                        "SELECT turn_id, thread_id, prompt, reply, active_window, created_at, vector::similarity::cosine(embedding, $q) AS sim FROM memory_turn ORDER BY created_at DESC LIMIT 80;",
                        {"q": q_vec},
                    ).execute()
                )
            else:
                facts = [
                    {**f, "sim": _cosine_sim(q_vec, f.get("embedding") or [])}
                    for f in self._fallback_facts.values()
                ]
                turns = [
                    {**t, "sim": _cosine_sim(q_vec, t.get("embedding") or [])}
                    for t in self._fallback_turns[-80:]
                ]

        for f in (facts or []) if isinstance(facts, list) else []:
            txt = str(f.get("content") or "")
            toks = set(_TOKEN_RE.findall(txt.lower()))
            kw = len(q_toks & toks) / max(1, len(q_toks))
            score = float(f.get("sim") or 0.0) * 0.7 + kw * 0.3 + 0.12  # boost durable facts
            candidates.append(
                {
                    "kind": f.get("category") or "fact",
                    "key": f.get("fact_key") or "",
                    "text": txt,
                    "timestamp": f.get("updated_at") or "",
                    "score": round(score, 4),
                }
            )

        for t in (turns or []) if isinstance(turns, list) else []:
            p = str(t.get("prompt") or "")
            r = str(t.get("reply") or "")
            win = str(t.get("active_window") or "").strip()
            win_tag = f"[{win}] " if win else ""
            txt = f"{win_tag}User asked: {p} -> Assistant: {r}"
            toks = set(_TOKEN_RE.findall(txt.lower()))
            kw = len(q_toks & toks) / max(1, len(q_toks))
            same_thread_boost = 0.08 if (thread_id and t.get("thread_id") == thread_id) else 0.0
            score = float(t.get("sim") or 0.0) * 0.7 + kw * 0.3 + same_thread_boost
            if score < 0.18:
                continue
            candidates.append(
                {
                    "kind": "episode",
                    "key": t.get("turn_id") or "",
                    "thread_id": t.get("thread_id") or "",
                    "text": txt[:240],
                    "timestamp": t.get("created_at") or "",
                    "score": round(score, 4),
                }
            )

        candidates.sort(key=lambda item: item["score"], reverse=True)
        return candidates[:limit]

    def retrieve_context(self, query: str, thread_id: str = "", limit: int = 5) -> str:
        hits = self.search_memory(query, thread_id=thread_id, limit=limit)
        if not hits:
            return ""
        lines = ["[Agentic RAG Memory (SurrealDB) — verified persistent facts & past context]"]
        for h in hits:
            lines.append(f"- ({h['kind']}) {h['text']}")
        return "\n".join(lines)
