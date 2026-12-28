"""Native CLI plugin manager + universal URL/GitHub/npm/HTTP-MCP installer (`shell=False`, confirmation-gated)."""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import threading
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import httpx

from .config import default_config_dir
from .connectors.antigravity import find_agy_cli
from .connectors.claude_cli import find_claude_cli
from .connectors.codex import find_codex_command
from .connectors.opencode_cli import find_opencode_cli
from .mcp_installer import register_external_mcp
from .win32.subprocess_util import no_window_kwargs


@dataclass
class VeilPlugin:
    id: str
    name: str
    kind: str = "mcp"  # native_plugin | mcp_stdio | mcp_http | skill
    source: str = ""
    description: str = ""
    cli: str = ""  # antigravity | codex | claude | opencode | all
    enabled: bool = True

    @classmethod
    def sanitize_id(cls, raw: str) -> str:
        slug = re.sub(r"[^a-z0-9_-]+", "-", (raw or "").strip().lower()).strip("-")
        return slug[:48] or "plugin"


@dataclass
class InstallPlan:
    spec: str
    name: str
    kind: str  # native_agy | native_codex | native_claude | native_opencode | mcp_stdio | mcp_http
    description: str
    argv: list[str]
    mcp_cmd: str = ""
    mcp_args: list[str] | None = None
    mcp_url: str = ""
    target_cli: str = "all"

    def preview_command(self) -> str:
        if self.argv:
            return " ".join(self.argv)
        if self.mcp_url:
            return f"register HTTP MCP '{self.name}' -> {self.mcp_url}"
        if self.mcp_cmd:
            return f"register stdio MCP '{self.name}' -> {self.mcp_cmd} {' '.join(self.mcp_args or [])}".strip()
        return self.spec


def _parse_github_repo(spec: str) -> tuple[str, str] | None:
    s = (spec or "").strip()
    m = re.match(r"^https?://github\.com/([^/\s]+)/([^/\s#?]+)", s, flags=re.IGNORECASE)
    if m:
        return m.group(1), m.group(2).removesuffix(".git")
    m2 = re.fullmatch(r"([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)", s)
    if m2 and not s.startswith("@"):
        return m2.group(1), m2.group(2).removesuffix(".git")
    return None


def _probe_github_metadata(owner: str, repo: str, timeout: float = 6.0) -> dict[str, Any]:
    """Inspect a GitHub repo for plugin.json, .claude-plugin/plugin.json, .codex-plugin/plugin.json, mcp.json, package.json, pyproject.toml, SKILL.md."""
    found: dict[str, Any] = {}
    files = (
        "plugin.json",
        ".claude-plugin/plugin.json",
        ".codex-plugin/plugin.json",
        "mcp.json",
        "package.json",
        "pyproject.toml",
        "SKILL.md",
    )
    try:
        with httpx.Client(timeout=timeout, follow_redirects=True) as client:
            for branch in ("main", "master"):
                for fname in files:
                    if fname in found:
                        continue
                    try:
                        r = client.get(f"https://raw.githubusercontent.com/{owner}/{repo}/{branch}/{fname}")
                        if r.status_code == 200 and r.text.strip():
                            found[fname] = r.text.strip()
                    except Exception:
                        continue
                if found:
                    break
    except Exception:
        pass
    return found


def inspect_install_spec(spec: str, *, fetch_remote: bool = True) -> InstallPlan:
    """Inspect any GitHub URL, owner/repo, git URL, npm/uvx package, or remote HTTP/SSE MCP URL."""
    raw = (spec or "").strip()
    if not raw:
        raise ValueError("Enter a GitHub URL, owner/repo, npm/uvx package, or remote MCP URL.")

    # 1. Remote HTTP / SSE MCP URL (non-GitHub http(s) URL)
    if re.match(r"^https?://", raw, flags=re.IGNORECASE) and not re.match(
        r"^https?://(?:www\.)?github\.com/", raw, flags=re.IGNORECASE
    ):
        host_slug = re.sub(r"[^a-z0-9_-]+", "-", raw.split("://", 1)[1].split("/")[0].lower()).strip("-") or "remote-mcp"
        return InstallPlan(
            spec=raw,
            name=host_slug,
            kind="mcp_http",
            description=f"Remote HTTP/SSE MCP server ({raw})",
            argv=[],
            mcp_url=raw,
            target_cli="all",
        )

    # 2. GitHub URL or owner/repo
    gh = _parse_github_repo(raw)
    if gh:
        owner, repo = gh
        gh_url = f"https://github.com/{owner}/{repo}"
        meta = _probe_github_metadata(owner, repo) if fetch_remote else {}

        # Native Antigravity plugin
        if "plugin.json" in meta and find_agy_cli():
            agy = find_agy_cli()
            assert agy is not None
            return InstallPlan(
                spec=raw,
                name=repo,
                kind="native_agy",
                description=f"Antigravity native plugin from {owner}/{repo}",
                argv=[agy, "plugin", "install", gh_url],
                target_cli="antigravity",
            )

        # Native Codex plugin
        if ".codex-plugin/plugin.json" in meta and find_codex_command():
            codex = find_codex_command()
            assert codex is not None
            return InstallPlan(
                spec=raw,
                name=repo,
                kind="native_codex",
                description=f"Codex native plugin from {owner}/{repo}",
                argv=[*codex, "plugin", "marketplace", "add", f"{owner}/{repo}"],
                target_cli="codex",
            )

        # Native Claude Code plugin (or agy import claude)
        if ".claude-plugin/plugin.json" in meta:
            if find_claude_cli():
                claude = find_claude_cli()
                assert claude is not None
                return InstallPlan(
                    spec=raw,
                    name=repo,
                    kind="native_claude",
                    description=f"Claude Code native plugin from {owner}/{repo}",
                    argv=[claude, "plugin", "marketplace", "add", gh_url],
                    target_cli="claude",
                )
            if find_agy_cli():
                agy = find_agy_cli()
                assert agy is not None
                return InstallPlan(
                    spec=raw,
                    name=repo,
                    kind="native_agy",
                    description=f"Install Claude-format plugin via agy from {owner}/{repo}",
                    argv=[agy, "plugin", "install", gh_url],
                    target_cli="antigravity",
                )

        # Generic MCP server (package.json -> npx, pyproject.toml -> uvx)
        if "package.json" in meta:
            try:
                pkg = json.loads(meta["package.json"])
                pkg_name = str(pkg.get("name") or repo).strip()
                desc = str(pkg.get("description") or f"MCP server from {owner}/{repo}")[:200]
                return InstallPlan(
                    spec=raw,
                    name=repo,
                    kind="mcp_stdio",
                    description=desc,
                    argv=[],
                    mcp_cmd="npx",
                    mcp_args=["-y", pkg_name],
                    target_cli="all",
                )
            except json.JSONDecodeError:
                pass

        if "pyproject.toml" in meta:
            return InstallPlan(
                spec=raw,
                name=repo,
                kind="mcp_stdio",
                description=f"Python MCP server from {owner}/{repo}",
                argv=[],
                mcp_cmd="uvx",
                mcp_args=["--from", f"git+{gh_url}", repo],
                target_cli="all",
            )

        # Fallback: install via installed native plugin CLI (agy or opencode)
        if find_agy_cli():
            agy = find_agy_cli()
            assert agy is not None
            return InstallPlan(
                spec=raw,
                name=repo,
                kind="native_agy",
                description=f"Install via Antigravity plugin installer ({owner}/{repo})",
                argv=[agy, "plugin", "install", gh_url],
                target_cli="antigravity",
            )
        if find_opencode_cli():
            oc = find_opencode_cli()
            assert oc is not None
            return InstallPlan(
                spec=raw,
                name=repo,
                kind="native_opencode",
                description=f"Install via OpenCode plugin installer ({owner}/{repo})",
                argv=[oc, "plugin", "add", f"github:{owner}/{repo}"],
                target_cli="opencode",
            )
        return InstallPlan(
            spec=raw,
            name=repo,
            kind="mcp_stdio",
            description=f"Register MCP server from {owner}/{repo}",
            argv=[],
            mcp_cmd="npx",
            mcp_args=["-y", gh_url],
            target_cli="all",
        )

    # 3. Direct npm / uvx / command spec
    parts = shlex.split(raw, posix=False)
    if not parts:
        raise ValueError("Empty install specification.")
    if parts[0].lower() in {"npx", "uvx", "node", "python"}:
        mcp_cmd = parts[0]
        mcp_args = parts[1:]
        pkg_label = parts[-1].split("/")[-1].lstrip("@")
    else:
        mcp_cmd = "npx"
        mcp_args = ["-y", *parts]
        pkg_label = parts[0].split("/")[-1].lstrip("@")
    return InstallPlan(
        spec=raw,
        name=pkg_label or "custom-mcp",
        kind="mcp_stdio",
        description=f"Stdio MCP server: {mcp_cmd} {' '.join(mcp_args)}",
        argv=[],
        mcp_cmd=mcp_cmd,
        mcp_args=mcp_args,
        target_cli="all",
    )


class PluginStore:
    """Tracks installed plugins/MCPs in %APPDATA%\\Veil\\plugins.json and runs native installers (`shell=False`)."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (default_config_dir() / "plugins.json")
        self._lock = threading.RLock()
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
        valid = set(VeilPlugin.__dataclass_fields__)
        out: list[VeilPlugin] = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            filtered = {k: v for k, v in item.items() if k in valid}
            if not filtered.get("name") and not filtered.get("id"):
                continue
            pid = VeilPlugin.sanitize_id(str(filtered.get("id") or filtered.get("name") or ""))
            filtered["id"] = pid
            filtered.setdefault("name", pid)
            out.append(VeilPlugin(**filtered))
        self._plugins = out

    def _save(self) -> None:
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(f".{os.getpid()}.tmp")
            tmp.write_text(json.dumps([asdict(p) for p in self._plugins], indent=2), encoding="utf-8")
            os.replace(tmp, self.path)

    def list_plugins(self) -> list[VeilPlugin]:
        with self._lock:
            return list(self._plugins)

    def upsert_plugin(self, plugin: VeilPlugin) -> VeilPlugin:
        with self._lock:
            for idx, existing in enumerate(self._plugins):
                if existing.id == plugin.id:
                    self._plugins[idx] = plugin
                    self._save()
                    return plugin
            self._plugins.append(plugin)
            self._save()
            return plugin

    def delete_plugin(self, plugin_id: str) -> bool:
        with self._lock:
            before = len(self._plugins)
            slug = VeilPlugin.sanitize_id(plugin_id)
            self._plugins = [p for p in self._plugins if p.id != slug and p.id != plugin_id]
            if len(self._plugins) < before:
                self._save()
                return True
            return False

    def execute_install_plan(
        self,
        plan: InstallPlan,
        *,
        confirmed: bool = False,
        timeout: float = 60.0,
    ) -> dict[str, Any]:
        """Execute a reviewed InstallPlan using `shell=False` argv lists only."""
        if not confirmed:
            return {
                "needs_confirmation": True,
                "name": plan.name,
                "kind": plan.kind,
                "preview": plan.preview_command(),
                "description": plan.description,
            }

        if plan.argv:
            res = subprocess.run(
                plan.argv,
                shell=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                **no_window_kwargs(),
            )
            out = ((res.stdout or "") + "\n" + (res.stderr or "")).strip()
            if res.returncode != 0:
                raise RuntimeError(f"Installer exited with {res.returncode}: {out[:300]}")
            plugin = self.upsert_plugin(
                VeilPlugin(
                    id=VeilPlugin.sanitize_id(plan.name),
                    name=plan.name,
                    kind="native_plugin",
                    source=plan.spec,
                    description=plan.description,
                    cli=plan.target_cli,
                    enabled=True,
                )
            )
            return {"ok": True, "plugin": asdict(plugin), "output": out[:400]}

        reg = register_external_mcp(
            plan.name,
            cmd=plan.mcp_cmd,
            args=plan.mcp_args or [],
            url=plan.mcp_url,
        )
        plugin = self.upsert_plugin(
            VeilPlugin(
                id=VeilPlugin.sanitize_id(plan.name),
                name=plan.name,
                kind=plan.kind,
                source=plan.spec,
                description=plan.description,
                cli="all",
                enabled=True,
            )
        )
        return {"ok": True, "plugin": asdict(plugin), "registered": reg}
