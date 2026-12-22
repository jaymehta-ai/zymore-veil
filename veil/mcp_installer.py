"""Idempotent auto-registration of Veil's built-in `--mcp` server across Antigravity, Codex, Claude, and OpenCode."""

from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

_DISCOVERY_CACHE_TTL = 15.0
_MCP_CACHE: dict[str, tuple[float, list[dict[str, str]]]] = {}
_SKILLS_CACHE: dict[tuple[str, int], tuple[float, list[str]]] = {}

# Built-in descriptions for common MCP servers so newly connected MCPs are auto-described clearly.
_KNOWN_MCP_DESCRIPTIONS: dict[str, str] = {
    "blender": "3D modeling, scene inspection, rendering, asset generation, and Python scripting in Blender.",
    "davinci": "Video editing, timeline control, media management, and color grading in DaVinci Resolve.",
    "davinci-resolve": "Video editing, timeline control, media management, and color grading in DaVinci Resolve.",
    "resolve": "Video editing, timeline control, media management, and color grading in DaVinci Resolve.",
    "premiere": "Video editing, sequences, clips, effects, and rendering in Adobe Premiere Pro.",
    "premiere-pro": "Video editing, sequences, clips, effects, and rendering in Adobe Premiere Pro.",
    "after-effects": "Motion graphics, compositions, and visual effects in Adobe After Effects.",
    "photoshop": "Image editing, layers, and asset export in Adobe Photoshop.",
    "playwright": "Automated browser navigation, DOM interaction, scraping, and web testing via Playwright.",
    "puppeteer": "Headless/live Chrome automation, screenshots, and web scraping via Puppeteer.",
    "chrome-devtools": "Live Chrome DevTools inspection, network/console debugging, performance, and DOM control.",
    "github": "GitHub repositories, issues, pull requests, branches, and code search.",
    "git": "Local Git repository status, diffs, commits, and branch operations.",
    "filesystem": "Direct local filesystem reading, writing, searching, and directory management.",
    "gmail": "Read, search, draft, send, and organize Gmail messages and labels.",
    "gcalendar": "Read, create, and manage Google Calendar events and schedules.",
    "gdocs": "Read, create, and edit Google Docs documents.",
    "gdrive": "Search, organize, and manage Google Drive files and folders.",
    "gsheets": "Read, write, and update Google Sheets spreadsheets.",
    "gslides": "Read, create, and edit Google Slides presentations.",
    "canva": "Create, edit, brand-check, and export Canva designs and templates.",
    "figma": "Inspect Figma files, components, design tokens, and UI layouts.",
    "firebase": "Firebase project management, Firestore, Auth, Functions, and Hosting.",
    "supabase": "Supabase Postgres database queries, auth, storage, and edge functions.",
    "vercel": "Vercel deployments, domains, environment variables, logs, and serverless functions.",
    "notion": "Search, read, create, and update Notion pages, databases, and notes.",
    "linear": "Manage Linear issues, projects, cycles, and team workflows.",
    "obsidian": "Read, search, and edit local Obsidian vault notes and links.",
    "slack": "Read channels, search messages, and post updates in Slack.",
    "discord": "Read channels and send messages in Discord servers.",
    "whatsapp": "Read and send WhatsApp messages and media.",
    "memory": "Knowledge graph and persistent memory storage/retrieval.",
    "fetch": "Fetch and extract content from web URLs and APIs.",
    "postgres": "Query and inspect PostgreSQL databases.",
    "sqlite": "Query and inspect local SQLite databases.",
    "stripe": "Manage Stripe payments, customers, invoices, and subscriptions.",
    "context7": "Up-to-date library and framework documentation lookup.",
    "mobbin": "Search real-world mobile and web UI/UX design patterns and flows.",
    "gemini-api": "Gemini API documentation and multimodal generation tools.",
    "spotify": "Control Spotify playback, playlists, and music search.",
    "youtube": "Search YouTube videos, transcripts, and channel metadata.",
}


def describe_mcp_server(
    name: str,
    cfg: dict[str, Any] | None = None,
    cmd: str = "",
    args: list[str] | None = None,
) -> str:
    """Return a concise human-readable description of what an MCP server is and does."""
    if isinstance(cfg, dict):
        explicit = str(cfg.get("description") or "").strip()
        if explicit:
            return explicit
    low = (name or "").strip().lower()
    if low in _KNOWN_MCP_DESCRIPTIONS:
        return _KNOWN_MCP_DESCRIPTIONS[low]
    # Substring match (e.g. "blender-mcp", "davinci_resolve_mcp", "my-playwright")
    norm = re.sub(r"[^a-z0-9]+", "-", low).strip("-")
    if norm in _KNOWN_MCP_DESCRIPTIONS:
        return _KNOWN_MCP_DESCRIPTIONS[norm]
    for key, desc in _KNOWN_MCP_DESCRIPTIONS.items():
        if key in norm or norm in key:
            return desc
    # Auto-synthesize from command/args so any newly attached custom MCP is still described clearly.
    joined = " ".join([cmd or "", *(args or [])]).strip()
    if joined:
        for key, desc in _KNOWN_MCP_DESCRIPTIONS.items():
            if key in joined.lower():
                return desc
        pkg = next((a for a in (args or []) if not a.startswith("-") and len(a) > 2), "")
        if pkg:
            return f"Connected MCP server ({pkg})."
        return f"Connected MCP server ({Path(cmd).stem if cmd else name})."
    return f"Connected MCP server for {name}."


def invalidate_discovery_cache() -> None:
    """Clear cached MCP/skill discovery lists after registering a new MCP server."""
    _MCP_CACHE.clear()
    _SKILLS_CACHE.clear()


def _atomic_write_text(path: Path, text: str) -> None:
    """Write config files atomically via temp file + rename so concurrent CLIs never see truncated files."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f"{path.suffix}.{os.getpid()}.tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def veil_mcp_command() -> tuple[str, list[str]]:
    """Return (executable, args) for launching Veil's built-in stdio MCP server."""
    if getattr(sys, "frozen", False):
        return sys.executable, ["--mcp"]
    return sys.executable, ["-m", "veil", "--mcp"]


def _upsert_json_mcp(
    path: Path,
    root_key: str,
    entry: dict[str, Any],
    create_if_dir_exists: bool = True,
    server_name: str = "veil",
) -> bool:
    if not path.exists() and not (create_if_dir_exists and path.parent.is_dir()):
        return False
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        if not isinstance(data, dict):
            return False
        servers = data.setdefault(root_key, {})
        if not isinstance(servers, dict):
            return False
        if servers.get(server_name) == entry:
            return True
        servers[server_name] = entry
        _atomic_write_text(path, json.dumps(data, indent=2))
        return True
    except Exception:
        return False


def _upsert_codex_toml(path: Path, cmd: str, args: list[str], server_name: str = "veil") -> bool:
    """Upsert [mcp_servers.<name>] command & args while preserving any custom user keys in that block."""
    if not path.exists() and not path.parent.is_dir():
        return False
    try:
        raw = path.read_text(encoding="utf-8") if path.exists() else ""
        args_toml = ", ".join(json.dumps(a) for a in args)
        safe_name = re.sub(r"[^a-zA-Z0-9_-]", "_", server_name) or "veil"
        pat = re.compile(
            rf"^(\[mcp_servers\.{re.escape(safe_name)}\]\r?\n)((?:(?![ \t]*\[)[^\r\n]*(?:\r?\n|$))*)",
            flags=re.MULTILINE,
        )
        m = pat.search(raw)
        if m:
            # Preserve any extra user lines (e.g. startup_timeout_sec, tool_timeout_sec, env).
            extra_lines = [
                ln for ln in m.group(2).splitlines()
                if not re.match(r"^\s*(?:command|args)\s*=", ln) and ln.strip()
            ]
            block_lines = [
                f"[mcp_servers.{safe_name}]",
                f"command = {json.dumps(cmd)}",
                f"args = [{args_toml}]",
                *extra_lines,
            ]
            block = "\n".join(block_lines) + "\n"
            updated = raw[: m.start()] + block + raw[m.end() :]
        else:
            block = f"[mcp_servers.{safe_name}]\ncommand = {json.dumps(cmd)}\nargs = [{args_toml}]\n"
            sep = "\n\n" if raw and not raw.endswith("\n\n") else ("\n" if raw and not raw.endswith("\n") else "")
            updated = raw + sep + block
        if updated != raw:
            _atomic_write_text(path, updated)
        return True
    except Exception:
        return False


def register_external_mcp(name: str, cmd: str, args: list[str], home: Path | None = None) -> dict[str, bool]:
    """Register any third-party MCP server (Playwright, GitHub, npm, uvx) across installed CLIs."""
    root = home or Path.home()
    safe_name = re.sub(r"[^a-zA-Z0-9_-]", "_", (name or "").strip().lower()) or "custom_mcp"
    std_entry = {"command": cmd, "args": list(args)}
    opencode_entry = {"type": "local", "command": [cmd, *args], "enabled": True}
    res = {
        "antigravity": _upsert_json_mcp(
            root / ".gemini" / "antigravity" / "mcp_config.json",
            "mcpServers",
            std_entry,
            server_name=safe_name,
        ),
        "claude": _upsert_json_mcp(
            root / ".claude.json",
            "mcpServers",
            std_entry,
            create_if_dir_exists=False,
            server_name=safe_name,
        ),
        "opencode": _upsert_json_mcp(
            root / ".config" / "opencode" / "opencode.json",
            "mcp",
            opencode_entry,
            server_name=safe_name,
        ),
        "codex": _upsert_codex_toml(root / ".codex" / "config.toml", cmd, list(args), server_name=safe_name),
    }
    invalidate_discovery_cache()
    return res


def register_veil_mcp(home: Path | None = None) -> dict[str, bool]:
    """Attach Veil's built-in MCP server to installed CLIs cleanly without disturbing existing servers."""
    root = home or Path.home()
    cmd, args = veil_mcp_command()
    std_entry = {"command": cmd, "args": args}
    opencode_entry = {"type": "local", "command": [cmd, *args], "enabled": True}

    results: dict[str, bool] = {}
    results["antigravity"] = _upsert_json_mcp(
        root / ".gemini" / "antigravity" / "mcp_config.json",
        "mcpServers",
        std_entry,
    )
    results["claude"] = _upsert_json_mcp(
        root / ".claude.json",
        "mcpServers",
        std_entry,
        create_if_dir_exists=False,
    )
    results["opencode"] = _upsert_json_mcp(
        root / ".config" / "opencode" / "opencode.json",
        "mcp",
        opencode_entry,
    )
    results["codex"] = _upsert_codex_toml(root / ".codex" / "config.toml", cmd, args)
    invalidate_discovery_cache()
    return results


def list_attached_mcp_details(home: Path | None = None) -> list[dict[str, str]]:
    """Discover all external MCP servers with auto-generated descriptions across installed CLIs."""
    root = home or Path.home()
    cache_key = str(root)
    now = time.monotonic()
    cached = _MCP_CACHE.get(cache_key)
    if cached is not None and (now - cached[0]) < _DISCOVERY_CACHE_TTL:
        return [dict(item) for item in cached[1]]
    details: list[dict[str, str]] = []
    seen: set[str] = set()

    def _add(raw_name: str, cfg: dict[str, Any] | None = None, cmd: str = "", args: list[str] | None = None) -> None:
        clean = (raw_name or "").strip()
        low = clean.lower()
        if clean and low != "veil" and low not in seen:
            seen.add(low)
            details.append(
                {
                    "name": clean,
                    "description": describe_mcp_server(clean, cfg=cfg, cmd=cmd, args=args),
                }
            )

    # JSON-based CLI MCP configs
    for path, key in (
        (root / ".gemini" / "antigravity" / "mcp_config.json", "mcpServers"),
        (root / ".claude.json", "mcpServers"),
        (root / ".config" / "opencode" / "opencode.json", "mcp"),
    ):
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            servers = data.get(key) if isinstance(data, dict) else None
            if isinstance(servers, dict):
                for srv_name, srv_cfg in servers.items():
                    cfg_dict = srv_cfg if isinstance(srv_cfg, dict) else {}
                    raw_cmd = cfg_dict.get("command")
                    if isinstance(raw_cmd, list) and raw_cmd:
                        cmd_str = str(raw_cmd[0])
                        args_list = [str(a) for a in raw_cmd[1:]]
                    else:
                        cmd_str = str(raw_cmd or "")
                        raw_args = cfg_dict.get("args")
                        args_list = [str(a) for a in raw_args] if isinstance(raw_args, list) else []
                    _add(str(srv_name), cfg=cfg_dict, cmd=cmd_str, args=args_list)
        except Exception:
            continue

    # Codex TOML config ([mcp_servers.<name>])
    codex_toml = root / ".codex" / "config.toml"
    if codex_toml.is_file():
        try:
            raw = codex_toml.read_text(encoding="utf-8")
            sec_pat = re.compile(
                r"^\s*\[mcp_servers\.([A-Za-z0-9_-]+)\]\r?\n((?:(?![ \t]*\[)[^\r\n]*(?:\r?\n|$))*)",
                flags=re.MULTILINE,
            )
            for m in sec_pat.finditer(raw):
                body = m.group(2) or ""
                cmd_m = re.search(r'^\s*command\s*=\s*"([^"]*)"', body, flags=re.MULTILINE)
                cmd_str = cmd_m.group(1) if cmd_m else ""
                args_list = re.findall(r'"([^"]+)"', body.split("args", 1)[1].splitlines()[0]) if "args" in body else []
                _add(m.group(1), cmd=cmd_str, args=args_list)
        except Exception:
            pass
    _MCP_CACHE[cache_key] = (now, [dict(item) for item in details])
    return details


def list_attached_mcps(home: Path | None = None) -> list[str]:
    """Discover all external MCP server names currently attached across Antigravity, Codex, Claude, and OpenCode."""
    return [d["name"] for d in list_attached_mcp_details(home=home)]


def list_installed_skills(home: Path | None = None, max_skills: int = 30) -> list[str]:
    """Discover installed skill names across Antigravity, Codex, and ~/.agents/skills."""
    root = home or Path.home()
    cache_key = (str(root), int(max_skills))
    now = time.monotonic()
    cached = _SKILLS_CACHE.get(cache_key)
    if cached is not None and (now - cached[0]) < _DISCOVERY_CACHE_TTL:
        return list(cached[1])
    skills: list[str] = []
    seen: set[str] = set()
    for base in (
        root / ".gemini" / "config" / "skills",
        root / ".agents" / "skills",
        root / ".codex" / "skills",
    ):
        if not base.is_dir():
            continue
        try:
            for child in sorted(base.iterdir()):
                if child.is_dir() and (child / "SKILL.md").is_file():
                    low = child.name.lower()
                    if low not in seen:
                        seen.add(low)
                        skills.append(child.name)
                        if len(skills) >= max_skills:
                            _SKILLS_CACHE[cache_key] = (now, list(skills))
                            return skills
        except OSError:
            continue
    _SKILLS_CACHE[cache_key] = (now, list(skills))
    return skills
