"""Record-and-replay deterministic automation macros (zero-LLM fast execution)."""

from __future__ import annotations

import json
import os
import re
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .config import default_config_dir


def parse_macro_params(arg_text: str, param_names: list[str] | None = None) -> dict[str, str]:
    """Parse macro parameter values from JSON, 'key=val; key2=val2', or positional 'val1 | val2'."""
    raw = (arg_text or "").strip()
    if not raw:
        return {}
    # 1. JSON object: {"contact": "Mom", "message": "Hi"}
    if raw.startswith("{"):
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return {str(k).strip().lower(): str(v) for k, v in parsed.items()}
        except json.JSONDecodeError:
            pass
    # 2. Key=value pairs separated by ';' or newlines
    if "=" in raw:
        out: dict[str, str] = {}
        for part in re.split(r"[;\n]+", raw):
            if "=" in part:
                k, v = part.split("=", 1)
                if k.strip():
                    out[k.strip().lower()] = v.strip()
        if out:
            return out
    # 3. Positional fallback separated by '|'
    if param_names:
        parts = [p.strip() for p in raw.split("|")]
        return {name.lower(): parts[i] for i, name in enumerate(param_names) if i < len(parts)}
    return {}


@dataclass
class VeilMacro:
    id: str
    name: str
    description: str = ""
    steps: list[dict[str, Any]] = field(default_factory=list)
    params: list[str] = field(default_factory=list)
    created_at: float = 0.0
    run_count: int = 0

    @classmethod
    def sanitize_id(cls, raw: str) -> str:
        slug = re.sub(r"[^a-z0-9_-]+", "-", (raw or "").strip().lower()).strip("-")
        return slug[:48] or "macro"

    def render_steps(self, values: dict[str, str] | None = None) -> list[dict[str, Any]]:
        vals = {str(k).lower(): str(v) for k, v in (values or {}).items()}
        out: list[dict[str, Any]] = []
        for raw_step in self.steps:
            step = dict(raw_step)
            for field_name in ("target", "text", "shortcut", "reason"):
                val = step.get(field_name)
                if isinstance(val, str) and "{{" in val:
                    step[field_name] = re.sub(
                        r"\{\{\s*([a-zA-Z0-9_]+)\s*\}\}",
                        lambda m: vals.get(m.group(1).lower(), m.group(0)),
                        val,
                    )
            out.append(step)
        return out


BUILTIN_ROUTINE_MACROS: list[dict[str, Any]] = [
    {
        "id": "whatsapp-send",
        "name": "WhatsApp Send",
        "description": "TEXT-ONLY message (NEVER use when sending/attaching a file, PDF, image, or document!). Open WhatsApp Desktop, search contact, focus chat, type plain text message, and send.",
        "params": ["contact", "message"],
        "steps": [
            {"action": "open", "target": "WhatsApp"},
            {"action": "press", "shortcut": "ctrl+f"},
            {"action": "type", "text": "{{contact}}"},
            {"action": "press", "shortcut": "enter"},
            {"action": "type", "text": "{{message}}"},
            {"action": "press", "shortcut": "enter", "risky": True, "reason": "Send WhatsApp message to {{contact}}"},
        ],
    },
]


class MacroStore:
    """Persists deterministic UIA/browser/app action macros in %APPDATA%/Veil/macros.json."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (default_config_dir() / "macros.json")
        self._lock = threading.RLock()
        self._macros: list[VeilMacro] = []
        self._load()

    def _load(self) -> None:
        """Load saved macros from disk and always ensure built-in routine macros exist."""
        loaded: list[VeilMacro] = []
        if self.path.exists():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                raw = []
            if isinstance(raw, list):
                valid = set(VeilMacro.__dataclass_fields__.keys())
                for item in raw:
                    if not isinstance(item, dict) or not (item.get("name") or item.get("id")):
                        continue
                    filtered = {k: v for k, v in item.items() if k in valid}
                    mid = VeilMacro.sanitize_id(str(filtered.get("id") or filtered.get("name") or ""))
                    filtered["id"] = mid
                    filtered.setdefault("name", mid)
                    loaded.append(VeilMacro(**filtered))
        self._macros = loaded
        self.ensure_builtin_routines()

    def ensure_builtin_routines(self) -> None:
        existing = {m.id for m in self._macros}
        added = False
        for tpl in BUILTIN_ROUTINE_MACROS:
            if tpl["id"] in existing:
                continue
            self._macros.append(
                VeilMacro(
                    id=tpl["id"],
                    name=tpl["name"],
                    description=tpl["description"],
                    steps=list(tpl["steps"]),
                    params=list(tpl.get("params") or []),
                    created_at=time.time(),
                    run_count=0,
                )
            )
            added = True
        if added and self.path.exists():
            self._save()

    def _save(self) -> None:
        """Atomically persist macros.json under lock."""
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(f".{os.getpid()}.tmp")
            tmp.write_text(json.dumps([asdict(m) for m in self._macros], indent=2), encoding="utf-8")
            tmp.replace(self.path)

    def list_macros(self) -> list[VeilMacro]:
        return list(self._macros)

    def get(self, macro_id_or_name: str) -> VeilMacro | None:
        slug = VeilMacro.sanitize_id(macro_id_or_name)
        low = (macro_id_or_name or "").strip().lower()
        for m in self._macros:
            if m.id == slug or m.name.lower() == low:
                return m
        return None

    def save_macro(
        self,
        name: str,
        steps: list[dict[str, Any]],
        description: str = "",
        macro_id: str = "",
        params: list[str] | None = None,
    ) -> VeilMacro:
        clean = (name or "").strip()[:80]
        if not clean:
            raise ValueError("Macro name is required.")
        if not steps:
            raise ValueError("Macro requires at least one recorded step.")
        mid = VeilMacro.sanitize_id(macro_id or clean)
        detected_params = list(params or [])
        if not detected_params:
            seen_p: list[str] = []
            for st in steps:
                for k in ("target", "text", "shortcut", "reason"):
                    v = st.get(k)
                    if isinstance(v, str):
                        for pname in re.findall(r"\{\{\s*([a-zA-Z0-9_]+)\s*\}\}", v):
                            if pname not in seen_p:
                                seen_p.append(pname)
            detected_params = seen_p
        macro = VeilMacro(
            id=mid,
            name=clean,
            description=(description or "").strip()[:240],
            steps=list(steps),
            params=detected_params,
            created_at=time.time(),
            run_count=0,
        )
        for idx, existing in enumerate(self._macros):
            if existing.id == mid:
                macro.run_count = existing.run_count
                macro.created_at = existing.created_at or macro.created_at
                self._macros[idx] = macro
                self._save()
                return macro
        self._macros.append(macro)
        self._save()
        return macro

    def bump_run_count(self, macro_id: str) -> None:
        m = self.get(macro_id)
        if m is not None:
            m.run_count += 1
            self._save()

    def build_prompt_context(self) -> str:
        """Format saved macros so ANY AI provider can discover and invoke them via `run_macro`."""
        if not self._macros:
            return ""
        lines = ["[Saved Macros — fast zero-LLM routines you can run via action:'run_macro']:"]
        for m in self._macros[:20]:
            p_hint = f" | params: {', '.join(m.params)}" if m.params else ""
            desc = f": {m.description}" if m.description else ""
            example_text = "; ".join(f"{p}=<value>" for p in m.params) if m.params else ""
            lines.append(
                f'- [{m.id}] {m.name}{desc}{p_hint} -> '
                f'emit {{"action":"run_macro","target":"{m.id}","text":"{example_text}"}}'
            )
        return "\n".join(lines)

    def delete_macro(self, macro_id: str) -> bool:
        before = len(self._macros)
        slug = VeilMacro.sanitize_id(macro_id)
        self._macros = [m for m in self._macros if m.id != slug and m.id != macro_id]
        if len(self._macros) < before:
            self._save()
            return True
        return False
