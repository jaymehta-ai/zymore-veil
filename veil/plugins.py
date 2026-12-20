"""User-configurable plugin registry for Veil that works across every attached CLI/model."""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path

from .config import default_config_dir
from .win32.subprocess_util import no_window_kwargs


MARKETPLACE_CATALOG: list[dict[str, str]] = [
    {
        "id": "playwright",
        "name": "Playwright Headless Browser MCP",
        "category": "Desktop & Browser",
        "badge": "MCP Server",
        "color": "#22C55E",
        "description": "Independent headless browser MCP (@playwright/mcp) for web research without touching your main Chrome window.",
        "instructions": "Use Playwright MCP browser tools for background web research, reading pages, and scraping without hijacking the user's desktop.",
        "command": "npx -y @playwright/mcp@latest --headless",
        "mcp_command": "npx",
        "mcp_args": "-y,@playwright/mcp@latest,--headless",
    },
    {
        "id": "chrome-cdp",
        "name": "Chrome DevTools CDP",
        "category": "Desktop & Browser",
        "badge": "Featured",
        "color": "#38BDF8",
        "description": "Fast DOM & ARIA automation across open Chrome/Edge tabs when debugging port 9222 is active.",
        "instructions": "Prefer CDP DOM navigation and attribute/aria-label targeting before pixel coordinate clicks whenever Chrome CDP is active.",
        "command": "",
    },
    {
        "id": "git-copilot",
        "name": "Git & Repo CLI",
        "category": "Developer CLI",
        "badge": "CLI Tool",
        "color": "#F97316",
        "description": "Inspect git status cleanly across any workspace via attached CLI or slash /git-copilot.",
        "instructions": "Use git status and concise commit diff summaries when helping with repository tasks.",
        "command": "git status --short",
    },
    {
        "id": "workspace-coder",
        "name": "Workspace IDE Rules",
        "category": "Developer CLI",
        "badge": "Prompt Skill",
        "color": "#818CF8",
        "description": "Context-aware coding formatting and terminal-free IDE control across VS Code & Antigravity.",
        "instructions": "When working inside VS Code, Cursor, or Antigravity, use keyboard shortcuts and exact identifier casing; avoid spawning unnecessary PowerShell windows.",
        "command": "",
    },
    {
        "id": "meeting-brief",
        "name": "Executive Brief",
        "category": "Productivity",
        "badge": "Prompt Skill",
        "color": "#34D399",
        "description": "Distill screen content or overheard meeting topics into 3 concise executive bullets.",
        "instructions": "Summarize the active topic in at most 3 crisp bullet points with key action items.",
        "command": "",
    },
    {
        "id": "design-critic",
        "name": "UI Layout Reviewer",
        "category": "Productivity",
        "badge": "Prompt Skill",
        "color": "#F472B6",
        "description": "Audit active app screenshots for spacing, hierarchy, contrast, and alignment fixes.",
        "instructions": "Inspect visual spacing, contrast, and alignment from the current screen capture and list actionable UI improvements.",
        "command": "",
    },
    {
        "id": "system-health",
        "name": "System Process Probe",
        "category": "Developer CLI",
        "badge": "CLI Tool",
        "color": "#A855F7",
        "description": "Quick Python CPU/GPU & Python version diagnostic runnable via /system-health on any CLI.",
        "instructions": "Run the system-health plugin tool when the user asks about GPU, Python environment, or resource state.",
        "command": 'python -c "import platform, sys; print(platform.platform(), sys.version.split()[0])"',
    },
    {
        "id": "zoneminder",
        "name": "ZoneMinder NVR",
        "category": "Security & Cameras",
        "badge": "API Tool",
        "color": "#EF4444",
        "description": "Query ZoneMinder monitors, live camera status, and motion events via ZONEMINDER_URL.",
        "instructions": "Use ZoneMinder REST API (/api/monitors.json, /api/events.json, /api/host/getVersion.json) against ZONEMINDER_URL (default http://localhost/zm) to inspect cameras and motion alerts.",
        "command": 'python -c "import os, urllib.request; u=os.environ.get(\'ZONEMINDER_URL\',\'http://localhost/zm\').rstrip(\'/\'); print(urllib.request.urlopen(u+\'/api/host/getVersion.json\',timeout=4).read().decode())"',
    },
]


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
            **no_window_kwargs(),
        )
        out = ((res.stdout or "") + ("\n" + res.stderr if res.stderr else "")).strip()
        if res.returncode != 0:
            raise RuntimeError(f"Plugin '{plugin.name}' exited with {res.returncode}: {out[:600]}")
        return out

    def install_from_github_or_mcp(self, spec: str) -> VeilPlugin:
        """Install any GitHub MCP/skill repo URL or npm/uvx MCP package across all Veil CLIs."""
        import shlex
        import httpx
        from .mcp_installer import register_external_mcp

        raw = (spec or "").strip()
        if not raw:
            raise ValueError("Enter a GitHub URL or MCP package command.")

        name = ""
        desc = ""
        instructions = ""
        mcp_cmd = ""
        mcp_args: list[str] = []

        m_gh = re.match(r"^https?://github\.com/([^/]+)/([^/#?]+)", raw, flags=re.IGNORECASE)
        if m_gh:
            owner, repo = m_gh.group(1), m_gh.group(2).removesuffix(".git")
            name = repo
            desc = f"Installed from github.com/{owner}/{repo}"
            with httpx.Client(timeout=8.0, follow_redirects=True) as client:
                for branch in ("main", "master"):
                    for fname in ("SKILL.md", "README.md", "package.json"):
                        try:
                            r = client.get(f"https://raw.githubusercontent.com/{owner}/{repo}/{branch}/{fname}")
                            if r.status_code != 200 or not r.text.strip():
                                continue
                            if fname == "package.json":
                                pkg = json.loads(r.text)
                                pkg_name = str(pkg.get("name") or "").strip()
                                if pkg.get("description"):
                                    desc = str(pkg["description"])[:240]
                                if pkg_name and not mcp_cmd:
                                    mcp_cmd = "npx"
                                    mcp_args = ["-y", pkg_name]
                            elif fname == "SKILL.md" and not instructions:
                                instructions = r.text.strip()[:3500]
                            elif fname == "README.md" and not instructions:
                                instructions = r.text.strip()[:1800]
                        except Exception:
                            pass
                    if instructions or mcp_cmd:
                        break
            if not instructions:
                instructions = f"Follow repository skill/MCP from https://github.com/{owner}/{repo}."
        else:
            parts = shlex.split(raw, posix=False)
            if parts[0] in {"npx", "uvx", "node", "python"}:
                mcp_cmd = parts[0]
                mcp_args = parts[1:]
                name = parts[-1].split("/")[-1].lstrip("@")
            else:
                mcp_cmd = "npx"
                mcp_args = ["-y", *parts]
                name = parts[0].split("/")[-1].lstrip("@")
            desc = f"External MCP server: {mcp_cmd} {' '.join(mcp_args)}"
            instructions = f"Use the '{name}' MCP server tools when relevant."

        if mcp_cmd:
            register_external_mcp(name, mcp_cmd, mcp_args)

        return self.upsert_plugin(
            name=name,
            description=desc,
            instructions=instructions,
            command=f"{mcp_cmd} {' '.join(mcp_args)}".strip() if mcp_cmd else "",
            enabled=True,
        )
        return (out[:2000] if out else f"Plugin '{plugin.name}' completed cleanly.")
