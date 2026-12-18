"""User-configurable plugin registry for Veil that works across every attached CLI/model."""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path

from .config import default_config_dir


@dataclass
class VeilPlugin:
    id: str
    name: str
    description: str = ""
    instructions: str = ""
    command: str = ""
    enabled: bool = True

    @classmethod
    def sanitize_id(cls, raw: str) -> str:
        slug = re.sub(r"[^a-z0-9_-]+", "-", (raw or "").strip().lower()).strip("-")
        return slug[:48] or "custom-plugin"


class PluginStore:
    """Persists Veil plugins in %APPDATA%/Veil/plugins.json and runs CLI plugin tools."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (default_config_dir() / "plugins.json")
        self._plugins: list[VeilPlugin] = []
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            self._plugins = []
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            self._plugins = []
            return
        if not isinstance(raw, list):
            self._plugins = []
            return
        valid_fields = set(VeilPlugin.__dataclass_fields__.keys())
        loaded: list[VeilPlugin] = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            filtered = {k: v for k, v in item.items() if k in valid_fields}
            if not filtered.get("name") and not filtered.get("id"):
                continue
            pid = VeilPlugin.sanitize_id(str(filtered.get("id") or filtered.get("name") or ""))
            filtered["id"] = pid
            filtered.setdefault("name", pid)
            loaded.append(VeilPlugin(**filtered))
        self._plugins = loaded

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = [asdict(p) for p in self._plugins]
        self.path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def list_plugins(self) -> list[VeilPlugin]:
        return list(self._plugins)

    def enabled_plugins(self) -> list[VeilPlugin]:
        return [p for p in self._plugins if p.enabled]

    def get(self, plugin_id: str) -> VeilPlugin | None:
        target = VeilPlugin.sanitize_id(plugin_id)
        for p in self._plugins:
            if p.id == target or p.id == plugin_id.strip().lower():
                return p
        return None

    def upsert_plugin(
        self,
        name: str,
        description: str = "",
        instructions: str = "",
        command: str = "",
        enabled: bool = True,
        plugin_id: str = "",
    ) -> VeilPlugin:
        clean_name = (name or "").strip()[:80]
        if not clean_name:
            raise ValueError("Plugin name is required.")
        pid = VeilPlugin.sanitize_id(plugin_id or clean_name)
        plugin = VeilPlugin(
            id=pid,
            name=clean_name,
            description=(description or "").strip()[:280],
            instructions=(instructions or "").strip()[:4000],
            command=(command or "").strip()[:1000],
            enabled=bool(enabled),
        )
        for idx, existing in enumerate(self._plugins):
            if existing.id == pid:
                self._plugins[idx] = plugin
                self._save()
                return plugin
        self._plugins.append(plugin)
        self._save()
        return plugin

    def toggle_plugin(self, plugin_id: str, enabled: bool | None = None) -> VeilPlugin | None:
        target = self.get(plugin_id)
        if target is None:
            return None
        target.enabled = (not target.enabled) if enabled is None else bool(enabled)
        self._save()
        return target

    def delete_plugin(self, plugin_id: str) -> bool:
        before = len(self._plugins)
        target = VeilPlugin.sanitize_id(plugin_id)
        self._plugins = [p for p in self._plugins if p.id != target and p.id != plugin_id]
        if len(self._plugins) < before:
            self._save()
            return True
        return False

    def build_prompt_context(self) -> str:
        """Format enabled plugins so ANY attached CLI/LLM can follow instructions or invoke run_plugin."""
        enabled = self.enabled_plugins()
        if not enabled:
            return ""
        lines = ["Active User Plugins (compatible with all attached CLIs):"]
        for p in enabled:
            summary = f"- [{p.id}] {p.name}"
            if p.description:
                summary += f": {p.description}"
            lines.append(summary)
            if p.instructions:
                lines.append(f"  Skill rule: {p.instructions}")
            if p.command:
                lines.append(
                    f'  Callable CLI tool: emit {{"action":"run_plugin","target":"{p.id}","text":"<args>"}}'
                )
        return "\n".join(lines)

    def run_plugin(self, plugin_id: str, arg_text: str = "", timeout: float = 25.0) -> str:
        plugin = self.get(plugin_id)
        if plugin is None:
            raise RuntimeError(f"Plugin '{plugin_id}' not found.")
        if not plugin.enabled:
            raise RuntimeError(f"Plugin '{plugin.name}' is disabled.")
        if not plugin.command:
            raise RuntimeError(f"Plugin '{plugin.name}' has no executable CLI command.")

        arg = (arg_text or "").strip()
        cmd = plugin.command
        if "{input}" in cmd:
            cmd = cmd.replace("{input}", arg)
        elif arg:
            cmd = f"{cmd} {arg}"

        res = subprocess.run(
            cmd,
            shell=True,
            capture_output=True,
            text=True,
            timeout=timeout,
            encoding="utf-8",
            errors="replace",
        )
        out = ((res.stdout or "") + ("\n" + res.stderr if res.stderr else "")).strip()
        if res.returncode != 0:
            raise RuntimeError(f"Plugin '{plugin.name}' exited with {res.returncode}: {out[:600]}")
        return (out[:2000] if out else f"Plugin '{plugin.name}' completed cleanly.")
