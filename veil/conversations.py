"""Canonical global conversation storage (%APPDATA%\\Veil\\conversations\\) with atomic index.json & zero truncation."""

from __future__ import annotations

import json
import os
import shutil
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from .config import default_config_dir
from .history import redact_pii


def conversations_root(workspace_dir: str = "", fallback_root: Path | None = None) -> Path:
    """Return canonical global conversations directory: %APPDATA%\\Veil\\conversations (or fallback_root/conversations)."""
    base = fallback_root if fallback_root is not None else default_config_dir()
    return base / "conversations"


def _auto_title(text: str) -> str:
    """Generate a clean 4-6 word title from the first user prompt."""
    clean = " ".join((text or "").strip().splitlines()[0].split()) if (text or "").strip() else ""
    if not clean:
        return "New Conversation"
    words = clean.split()
    if len(words) <= 6 and len(clean) <= 52:
        return clean
    return " ".join(words[:6])[:56].rstrip(" ,.;:-")


class ConversationStore:
    """Plain-file passive conversation store (`index.json`, `<id>/meta.json`, `transcript.jsonl`, `handoff.md`)."""

    def __init__(self, workspace_dir: str = "", fallback_root: Path | None = None) -> None:
        self._workspace_dir = (workspace_dir or "").strip()
        self._fallback_root = fallback_root
        self._lock = threading.RLock()
        self.root.mkdir(parents=True, exist_ok=True)
        if self._workspace_dir:
            self.migrate_legacy_workspace(self._workspace_dir)
        self._ensure_index()

    @property
    def root(self) -> Path:
        return conversations_root(self._workspace_dir, self._fallback_root)

    @property
    def index_path(self) -> Path:
        return self.root / "index.json"

    def set_workspace(self, workspace_dir: str) -> None:
        with self._lock:
            self._workspace_dir = (workspace_dir or "").strip()
            if self._workspace_dir:
                self.migrate_legacy_workspace(self._workspace_dir)

    def migrate_legacy_workspace(self, workspace_dir: str) -> int:
        """Migrate any legacy <workspace>/.veil/conversations/* folders into %APPDATA%\\Veil\\conversations\\."""
        ws = (workspace_dir or "").strip()
        if not ws:
            return 0
        legacy_root = Path(ws) / ".veil" / "conversations"
        if not legacy_root.is_dir():
            return 0
        migrated = 0
        with self._lock:
            self.root.mkdir(parents=True, exist_ok=True)
            try:
                for child in legacy_root.iterdir():
                    if not child.is_dir():
                        continue
                    dest = self.root / child.name
                    if dest.exists():
                        continue
                    try:
                        shutil.copytree(child, dest)
                        meta = self.get_meta(child.name)
                        if meta and not meta.get("workspace_path"):
                            meta["workspace_path"] = meta.get("workspace_dir") or ws
                            self.save_meta(child.name, meta)
                        migrated += 1
                    except OSError:
                        continue
            except OSError:
                return migrated
            if migrated:
                self._rebuild_index()
        return migrated

    def _conv_dir(self, conv_id: str) -> Path:
        safe = "".join(ch for ch in (conv_id or "") if ch.isalnum() or ch in "-_")[:64]
        if not safe:
            safe = f"conv-{int(time.time())}-{uuid.uuid4().hex[:6]}"
        return self.root / safe

    def _atomic_write(self, path: Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f"{path.suffix}.{os.getpid()}.{threading.get_ident()}.tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)

    def _load_index_raw(self) -> list[dict[str, Any]]:
        if not self.index_path.is_file():
            return []
        try:
            data = json.loads(self.index_path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except (OSError, json.JSONDecodeError):
            return []

    def _save_index_raw(self, items: list[dict[str, Any]]) -> None:
        items.sort(key=lambda x: (1 if x.get("pinned") else 0, float(x.get("updated_at") or 0.0)), reverse=True)
        self._atomic_write(self.index_path, json.dumps(items, indent=2, ensure_ascii=False))

    def _index_entry_from_meta(self, cid: str, meta: dict[str, Any], msg_count: int | None = None) -> dict[str, Any]:
        count = msg_count if msg_count is not None else int(meta.get("message_count") or 0)
        ws = str(meta.get("workspace_path") or meta.get("workspace_dir") or "")
        return {
            "id": cid,
            "tid": cid,
            "title": str(meta.get("title") or "New Conversation"),
            "created_at": float(meta.get("created_at") or time.time()),
            "updated_at": float(meta.get("updated_at") or time.time()),
            "workspace_path": ws,
            "provider": str(meta.get("provider") or meta.get("active_provider") or ""),
            "active_provider": str(meta.get("provider") or meta.get("active_provider") or ""),
            "model": str(meta.get("model") or ""),
            "message_count": count,
            "pinned": bool(meta.get("pinned", False)),
        }

    def _upsert_index(self, cid: str, meta: dict[str, Any], msg_count: int | None = None) -> None:
        items = [it for it in self._load_index_raw() if str(it.get("id") or "") != cid]
        items.append(self._index_entry_from_meta(cid, meta, msg_count=msg_count))
        self._save_index_raw(items)

    def _rebuild_index(self) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        if self.root.is_dir():
            for child in self.root.iterdir():
                if not child.is_dir():
                    continue
                meta = self.get_meta(child.name)
                if not meta:
                    continue
                cid = str(meta.get("id") or child.name)
                cnt = meta.get("message_count")
                if cnt is None:
                    cnt = len(self.read_transcript(cid))
                items.append(self._index_entry_from_meta(cid, meta, msg_count=int(cnt)))
        self._save_index_raw(items)
        return items

    def _ensure_index(self) -> None:
        with self._lock:
            if not self.index_path.is_file():
                self._rebuild_index()

    def create_conversation(
        self,
        provider: str = "",
        title: str = "",
        *,
        model: str = "",
        effort: str = "low",
        permission_mode: str = "auto",
        workspace_path: str | None = None,
    ) -> str:
        with self._lock:
            conv_id = f"conv-{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
            cdir = self._conv_dir(conv_id)
            cdir.mkdir(parents=True, exist_ok=True)
            now = time.time()
            ws = self._workspace_dir if workspace_path is None else (workspace_path or "").strip()
            clean_title = (title or "").strip()[:80] or "New Conversation"
            meta = {
                "id": conv_id,
                "title": clean_title,
                "created_at": now,
                "updated_at": now,
                "workspace_path": ws,
                "workspace_dir": ws,
                "provider": provider,
                "active_provider": provider,
                "last_provider": "",
                "model": model,
                "effort": effort,
                "permission_mode": permission_mode,
                "pinned": False,
                "message_count": 0,
                "native_sessions": {},
            }
            self._atomic_write(cdir / "meta.json", json.dumps(meta, indent=2, ensure_ascii=False))
            self._upsert_index(conv_id, meta, msg_count=0)
            return conv_id

    def get_meta(self, conv_id: str) -> dict[str, Any]:
        cdir = self._conv_dir(conv_id)
        mp = cdir / "meta.json"
        if not mp.is_file():
            return {}
        try:
            data = json.loads(mp.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}

    def save_meta(self, conv_id: str, meta: dict[str, Any]) -> None:
        with self._lock:
            cdir = self._conv_dir(conv_id)
            meta["id"] = conv_id
            meta["updated_at"] = time.time()
            self._atomic_write(cdir / "meta.json", json.dumps(meta, indent=2, ensure_ascii=False))
            self._upsert_index(conv_id, meta)

    def rename_conversation(self, conv_id: str, new_title: str) -> bool:
        clean = " ".join((new_title or "").strip().split())[:80]
        if not conv_id or not clean:
            return False
        with self._lock:
            meta = self.get_meta(conv_id)
            if not meta:
                return False
            meta["title"] = clean
            self.save_meta(conv_id, meta)
            return True

    def pin_conversation(self, conv_id: str, pinned: bool | None = None) -> bool:
        if not conv_id:
            return False
        with self._lock:
            meta = self.get_meta(conv_id)
            if not meta:
                return False
            meta["pinned"] = (not bool(meta.get("pinned", False))) if pinned is None else bool(pinned)
            self.save_meta(conv_id, meta)
            return True

    def set_native_session(self, conv_id: str, provider: str, session_id: str) -> None:
        if not conv_id or not provider or not session_id:
            return
        with self._lock:
            meta = self.get_meta(conv_id) or {"id": conv_id, "created_at": time.time(), "native_sessions": {}}
            sessions = meta.setdefault("native_sessions", {})
            if not isinstance(sessions, dict):
                sessions = {}
                meta["native_sessions"] = sessions
            sessions[provider] = session_id
            self.save_meta(conv_id, meta)

    def get_native_session(self, conv_id: str, provider: str) -> str:
        meta = self.get_meta(conv_id)
        sessions = meta.get("native_sessions")
        if isinstance(sessions, dict):
            return str(sessions.get(provider) or "")
        return ""

    def append_turn(
        self,
        conv_id: str,
        role: str,
        text: str,
        provider: str = "",
        *,
        model: str = "",
        effort: str = "",
        permission_mode: str = "",
        thinking_text: str = "",
        thinking_ms: float | None = None,
        steps: list[dict[str, Any]] | None = None,
        file_changes: list[dict[str, Any]] | None = None,
        duration_ms: float | None = None,
        error: str = "",
        redact: bool = True,
    ) -> str:
        """Append one complete, untruncated turn to transcript.jsonl and update meta.json + index.json."""
        with self._lock:
            if not conv_id:
                conv_id = self.create_conversation(
                    provider=provider,
                    title=_auto_title(text) if role == "user" else "New Conversation",
                    model=model,
                    effort=effort or "low",
                    permission_mode=permission_mode or "auto",
                )
            cdir = self._conv_dir(conv_id)
            cdir.mkdir(parents=True, exist_ok=True)
            # Never truncate stored message text!
            stored_text = redact_pii(text) if redact else text
            stored_thinking = (redact_pii(thinking_text) if redact else thinking_text) if thinking_text else ""
            entry: dict[str, Any] = {
                "id": f"msg-{int(time.time() * 1000)}-{uuid.uuid4().hex[:6]}",
                "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "role": role,
                "provider": provider,
                "model": model,
                "text": stored_text,
            }
            if stored_thinking:
                entry["thinking_text"] = stored_thinking
            if thinking_ms is not None and float(thinking_ms) > 0:
                entry["thinking_ms"] = round(float(thinking_ms), 1)
            if steps:
                entry["steps"] = steps
            if file_changes:
                entry["file_changes"] = file_changes
            if duration_ms is not None:
                entry["duration_ms"] = round(float(duration_ms), 1)
            if error:
                entry["error"] = error

            with open(cdir / "transcript.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
                f.flush()

            meta = self.get_meta(conv_id)
            if not meta:
                meta = {
                    "id": conv_id,
                    "title": _auto_title(stored_text) if role == "user" else "New Conversation",
                    "created_at": time.time(),
                    "workspace_path": self._workspace_dir,
                    "workspace_dir": self._workspace_dir,
                    "pinned": False,
                    "message_count": 0,
                    "native_sessions": {},
                }
            elif role == "user" and meta.get("title") in {"", "New conversation", "New Conversation", "Conversation", "Untitled Conversation"} and stored_text:
                meta["title"] = _auto_title(stored_text)

            if provider:
                meta["provider"] = provider
                meta["active_provider"] = provider
                if role == "assistant":
                    meta["last_provider"] = provider
            if model:
                meta["model"] = model
            if effort:
                meta["effort"] = effort
            if permission_mode:
                meta["permission_mode"] = permission_mode
            if self._workspace_dir and not meta.get("workspace_path"):
                meta["workspace_path"] = self._workspace_dir
                meta["workspace_dir"] = self._workspace_dir

            turns = self.read_transcript(conv_id)
            meta["message_count"] = len(turns)
            self.save_meta(conv_id, meta)

            if len(turns) >= 16 and len(turns) % 8 == 0:
                self.update_handoff(conv_id, turns=turns)
            return conv_id

    def upsert_assistant_turn(
        self,
        conv_id: str,
        text: str,
        provider: str = "",
        *,
        model: str = "",
        redact: bool = True,
    ) -> str:
        """Update the last assistant turn in place when `text` is a streaming prefix/extension, else append."""
        with self._lock:
            if not conv_id:
                return self.append_turn(conv_id, "assistant", text, provider=provider, model=model, redact=redact)
            tp = self._conv_dir(conv_id) / "transcript.jsonl"
            if not tp.is_file():
                return self.append_turn(conv_id, "assistant", text, provider=provider, model=model, redact=redact)
            try:
                raw_lines = [ln for ln in tp.read_text(encoding="utf-8").splitlines() if ln.strip()]
            except OSError:
                return self.append_turn(conv_id, "assistant", text, provider=provider, model=model, redact=redact)
            if not raw_lines:
                return self.append_turn(conv_id, "assistant", text, provider=provider, model=model, redact=redact)
            try:
                last = json.loads(raw_lines[-1])
            except json.JSONDecodeError:
                return self.append_turn(conv_id, "assistant", text, provider=provider, model=model, redact=redact)
            if not isinstance(last, dict) or last.get("role") != "assistant":
                return self.append_turn(conv_id, "assistant", text, provider=provider, model=model, redact=redact)

            stored_text = redact_pii(text) if redact else text
            prev_norm = " ".join(str(last.get("text") or "").split())
            new_norm = " ".join(stored_text.split())
            if not prev_norm or not new_norm:
                return self.append_turn(conv_id, "assistant", text, provider=provider, model=model, redact=redact)

            # Same message, stale shorter prefix, or streaming growth of the previous assistant bubble:
            if new_norm == prev_norm or prev_norm.startswith(new_norm):
                return conv_id
            if new_norm.startswith(prev_norm):
                last["text"] = stored_text
                last["ts"] = time.strftime("%Y-%m-%dT%H:%M:%S")
                if provider:
                    last["provider"] = provider
                if model:
                    last["model"] = model
                raw_lines[-1] = json.dumps(last, ensure_ascii=False)
                self._atomic_write(tp, "\n".join(raw_lines) + "\n")
                meta = self.get_meta(conv_id)
                if meta:
                    meta["message_count"] = len(raw_lines)
                    self.save_meta(conv_id, meta)
                return conv_id
            return self.append_turn(conv_id, "assistant", text, provider=provider, model=model, redact=redact)

    def read_transcript(self, conv_id: str, limit: int = 0) -> list[dict[str, Any]]:
        """Read complete, untruncated transcript turns from transcript.jsonl."""
        tp = self._conv_dir(conv_id) / "transcript.jsonl"
        if not tp.is_file():
            return []
        rows: list[dict[str, Any]] = []
        try:
            for line in tp.read_text(encoding="utf-8").splitlines():
                s = line.strip()
                if not s:
                    continue
                try:
                    obj = json.loads(s)
                    if isinstance(obj, dict):
                        rows.append(obj)
                except json.JSONDecodeError:
                    continue
        except OSError:
            return []
        return rows[-limit:] if limit > 0 else rows

    def update_handoff(self, conv_id: str, turns: list[dict[str, Any]] | None = None) -> str:
        """Write a compact rolling summary to handoff.md for seamless provider switches."""
        with self._lock:
            rows = turns if turns is not None else self.read_transcript(conv_id)
            if not rows:
                return ""
            meta = self.get_meta(conv_id)
            title = meta.get("title") or conv_id
            lines = [f"# Conversation Handoff: {title}", ""]
            older = rows[:-6] if len(rows) > 6 else rows
            for r in older[-16:]:
                role = str(r.get("role") or "user").upper()
                snippet = " ".join(str(r.get("text") or "").split())[:220]
                if snippet:
                    lines.append(f"- **{role}**: {snippet}")
            summary = "\n".join(lines).strip() + "\n"
            self._atomic_write(self._conv_dir(conv_id) / "handoff.md", summary)
            return summary

    def build_handoff_context(self, conv_id: str, new_provider: str, recent_turns: int = 6) -> str:
        """Return compact handoff context ONLY when switching from a different provider mid-conversation."""
        if not conv_id or not new_provider:
            return ""
        meta = self.get_meta(conv_id)
        last_provider = str(meta.get("last_provider") or "").strip()
        if not last_provider or last_provider == new_provider:
            return ""
        turns = self.read_transcript(conv_id)
        if not turns:
            return ""
        hp = self._conv_dir(conv_id) / "handoff.md"
        if hp.is_file():
            try:
                handoff_md = hp.read_text(encoding="utf-8").strip()
            except OSError:
                handoff_md = self.update_handoff(conv_id, turns=turns).strip()
        else:
            handoff_md = self.update_handoff(conv_id, turns=turns).strip()

        recent = turns[-recent_turns:]
        recent_lines = [
            f"{str(t.get('role') or 'user').upper()}: {str(t.get('text') or '').strip()[:500]}"
            for t in recent
            if str(t.get("text") or "").strip()
        ]
        parts = [f"[Cross-CLI Handoff from {last_provider} to {new_provider}]"]
        if handoff_md:
            parts.append(handoff_md)
        if recent_lines:
            parts.append("Recent turns:\n" + "\n".join(recent_lines))
        return "\n\n".join(parts)

    def list_conversations(self, limit: int = 100, query: str = "") -> list[dict[str, Any]]:
        with self._lock:
            items = self._load_index_raw()
            if not items and self.root.is_dir():
                items = self._rebuild_index()
            q = (query or "").strip().lower()
            if q:
                items = [
                    it for it in items
                    if q in str(it.get("title") or "").lower()
                    or q in str(it.get("workspace_path") or "").lower()
                    or q in str(it.get("provider") or "").lower()
                ]
            items.sort(key=lambda x: (1 if x.get("pinned") else 0, float(x.get("updated_at") or 0.0)), reverse=True)
            return items[:limit] if limit > 0 else items

    def delete_conversation(self, conv_id: str) -> bool:
        with self._lock:
            cdir = self._conv_dir(conv_id)
            existed = cdir.is_dir()
            if existed:
                shutil.rmtree(cdir, ignore_errors=True)
            items = [it for it in self._load_index_raw() if str(it.get("id") or "") != conv_id]
            self._save_index_raw(items)
            return existed

    def clear_all(self) -> None:
        with self._lock:
            if self.root.is_dir():
                shutil.rmtree(self.root, ignore_errors=True)
            self.root.mkdir(parents=True, exist_ok=True)
            self._save_index_raw([])
