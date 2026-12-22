"""Persistent activity log storing prompts, responses, actions, and screenshots with optional PII redaction."""

from __future__ import annotations

import json
import re
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .config import default_config_dir

_PII_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    # Common cloud & AI API keys (OpenAI, Google, GitHub, AWS, Slack, HuggingFace, Groq)
    (
        re.compile(
            r"\b("
            r"sk-[A-Za-z0-9_-]{16,}"
            r"|AIza[0-9A-Za-z_-]{20,}"
            r"|gh[pousr]_[A-Za-z0-9]{20,}"
            r"|github_pat_[A-Za-z0-9_]{20,}"
            r"|AKIA[0-9A-Z]{16}"
            r"|xox[baprs]-[A-Za-z0-9-]{10,}"
            r"|hf_[A-Za-z0-9]{20,}"
            r"|gsk_[A-Za-z0-9]{20,}"
            r")\b"
        ),
        "[REDACTED_KEY]",
    ),
    # JWT tokens & PEM private key blocks
    (re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"), "[REDACTED_JWT]"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"), "[REDACTED_PRIVATE_KEY]"),
    (re.compile(r"\bBearer\s+[A-Za-z0-9._-]{12,}\b", re.IGNORECASE), "Bearer [REDACTED]"),
    (re.compile(r"\b(password|passwd|secret|api_key|token)\s*[:=]\s*['\"]?([^\s'\",;]{6,})['\"]?", re.IGNORECASE), r"\1=[REDACTED]"),
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[REDACTED_EMAIL]"),
)


def redact_pii(text: str) -> str:
    if not text:
        return ""
    out = text
    for pat, repl in _PII_PATTERNS:
        out = pat.sub(repl, out)
    return out


@dataclass
class ActivityEntry:
    id: str
    timestamp: str
    source: str  # Voice | Text | Meeting
    provider: str
    prompt: str
    reply: str
    actions: list[str] = field(default_factory=list)
    screenshot_b64: str = ""


class ActivityStore:
    """Thread-safe JSON store for Veil chat history, prompts, and turn screenshots."""

    def __init__(self, path: Path | None = None, max_entries: int = 60) -> None:
        self.path = path or (default_config_dir() / "activity.json")
        self.max_entries = max_entries
        self._lock = threading.Lock()
        self._entries: list[ActivityEntry] = self._load()

    def _load(self) -> list[ActivityEntry]:
        if not self.path.exists():
            return []
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []
        if not isinstance(raw, list):
            return []
        out: list[ActivityEntry] = []
        valid = {f for f in ActivityEntry.__dataclass_fields__}
        for item in raw:
            if isinstance(item, dict):
                out.append(ActivityEntry(**{k: v for k, v in item.items() if k in valid}))
        return out[-self.max_entries :]

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = [asdict(e) for e in self._entries[-self.max_entries :]]
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    def add(
        self,
        source: str,
        provider: str,
        prompt: str,
        reply: str,
        actions: list[str] | None = None,
        screenshot_b64: str = "",
        redact: bool = False,
        save_screenshot: bool = True,
    ) -> ActivityEntry:
        clean_prompt = redact_pii(prompt) if redact else prompt
        clean_reply = redact_pii(reply) if redact else reply
        clean_actions = [redact_pii(a) if redact else a for a in (actions or [])]
        entry = ActivityEntry(
            id=f"{int(time.time() * 1000)}-{uuid.uuid4().hex[:6]}",
            timestamp=time.strftime("%Y-%m-%d %H:%M:%S"),
            source=source,
            provider=provider,
            prompt=clean_prompt,
            reply=clean_reply,
            actions=clean_actions,
            screenshot_b64=screenshot_b64 if save_screenshot else "",
        )
        with self._lock:
            self._entries.append(entry)
            if len(self._entries) > self.max_entries:
                self._entries = self._entries[-self.max_entries :]
            self._save()
        return entry

    def list_entries(self) -> list[ActivityEntry]:
        with self._lock:
            return list(reversed(self._entries))

    def delete_entry(self, entry_id: str) -> bool:
        target = (entry_id or "").strip()
        if not target:
            return False
        with self._lock:
            before = len(self._entries)
            self._entries = [e for e in self._entries if e.id != target]
            if len(self._entries) == before:
                return False
            self._save()
            return True

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()
            self._save()
