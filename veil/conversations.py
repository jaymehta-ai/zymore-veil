"""Folder-based conversation storage (.veil/conversations/<id>/) with seamless cross-CLI handoff."""

from __future__ import annotations

import json
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from .config import default_config_dir
from .history import redact_pii


def conversations_root(workspace_dir: str = "", fallback_root: Path | None = None) -> Path:
    """Return <workspace>/.veil/conversations when a workspace is active, else %APPDATA%\\Veil\\conversations."""
    ws = (workspace_dir or "").strip()
    if ws and Path(ws).is_dir():
        return Path(ws) / ".veil" / "conversations"
    return (fallback_root or default_config_dir()) / "conversations"


class ConversationStore:
    """Plain-file conversation persistence (`meta.json`, `transcript.jsonl`, `handoff.md`)."""

    def __init__(self, workspace_dir: str = "", fallback_root: Path | None = None) -> None:
        self._workspace_dir = (workspace_dir or "").strip()
        self._fallback_root = fallback_root
        self._lock = threading.RLock()

    @property
    def root(self) -> Path:
        return conversations_root(self._workspace_dir, self._fallback_root)

    def set_workspace(self, workspace_dir: str) -> None:
        with self._lock:
            self._workspace_dir = (workspace_dir or "").strip()

    def _conv_dir(self, conv_id: str) -> Path:
        safe = "".join(ch for ch in (conv_id or "") if ch.isalnum() or ch in "-_")[:64]
        if not safe:
            safe = f"conv-{int(time.time())}-{uuid.uuid4().hex[:6]}"
        return self.root / safe

    def _atomic_write(self, path: Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f"{path.suffix}.{os.getpid()}.tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)

    def create_conversation(self, provider: str = "", title: str = "") -> str:
        with self._lock:
            conv_id = f"conv-{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
            cdir = self._conv_dir(conv_id)
            cdir.mkdir(parents=True, exist_ok=True)
            now = time.time()
            meta = {
                "id": conv_id,
                "title": (title or "New conversation").strip()[:80],
                "created_at": now,
                "updated_at": now,
                "workspace_dir": self._workspace_dir,
                "active_provider": provider,
                "last_provider": "",
                "native_sessions": {},
            }
            self._atomic_write(cdir / "meta.json", json.dumps(meta, indent=2))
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
            self._atomic_write(cdir / "meta.json", json.dumps(meta, indent=2))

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
        redact: bool = True,
    ) -> str:
        """Append a single turn to transcript.jsonl and update meta.json."""
        with self._lock:
            if not conv_id:
                conv_id = self.create_conversation(provider=provider, title=text[:60] if role == "user" else "")
            cdir = self._conv_dir(conv_id)
            cdir.mkdir(parents=True, exist_ok=True)
            clean_text = redact_pii(text) if redact else text
            entry = {
                "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "role": role,
                "provider": provider,
                "text": clean_text,
            }
            with open(cdir / "transcript.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")

            meta = self.get_meta(conv_id)
            if not meta:
                meta = {
                    "id": conv_id,
                    "title": clean_text.splitlines()[0][:64] if role == "user" and clean_text else "Conversation",
                    "created_at": time.time(),
                    "workspace_dir": self._workspace_dir,
                    "native_sessions": {},
                }
            elif role == "user" and meta.get("title") in {"", "New conversation", "Conversation"} and clean_text:
                meta["title"] = clean_text.splitlines()[0][:64]
            if provider:
                meta["active_provider"] = provider
                if role == "assistant":
                    meta["last_provider"] = provider
            self.save_meta(conv_id, meta)

            # Refresh rolling handoff.md periodically when transcript grows long.
            turns = self.read_transcript(conv_id)
            if len(turns) >= 16 and len(turns) % 8 == 0:
                self.update_handoff(conv_id, turns=turns)
            return conv_id

    def read_transcript(self, conv_id: str, limit: int = 0) -> list[dict[str, Any]]:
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
            # Summarize earlier turns compactly; recent turns are appended verbatim on switch.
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

    def list_conversations(self, limit: int = 30) -> list[dict[str, Any]]:
        if not self.root.is_dir():
            return []
        items: list[dict[str, Any]] = []
        try:
            for child in self.root.iterdir():
                if not child.is_dir():
                    continue
                meta = self.get_meta(child.name)
                if not meta:
                    continue
                cid = str(meta.get("id") or child.name)
                items.append(
                    {
                        "id": cid,
                        "tid": cid,
                        "title": meta.get("title", child.name),
                        "updated_at": float(meta.get("updated_at") or 0.0),
                        "active_provider": meta.get("active_provider", ""),
                    }
                )
        except OSError:
            return []
        items.sort(key=lambda x: x["updated_at"], reverse=True)
        return items[:limit]

    def delete_conversation(self, conv_id: str) -> bool:
        import shutil

        with self._lock:
            cdir = self._conv_dir(conv_id)
            if not cdir.is_dir():
                return False
            shutil.rmtree(cdir, ignore_errors=True)
            return True

    def clear_all(self) -> None:
        import shutil

        with self._lock:
            if self.root.is_dir():
                shutil.rmtree(self.root, ignore_errors=True)
