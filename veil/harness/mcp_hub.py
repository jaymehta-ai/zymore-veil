"""1-Click Universal MCP Hub: install or remove any MCP once and sync across agy, Codex, Claude, and OpenCode."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from ..mcp_installer import (
    _atomic_write_text,
    invalidate_discovery_cache,
    list_attached_mcp_details,
    register_external_mcp,
    register_veil_mcp,
)

# Curated 1-click MCP catalog that installs into ALL connected CLIs simultaneously.
MCP_CATALOG: list[dict[str, Any]] = [
    {
        "id": "playwright",
        "name": "Playwright Browser",
        "description": "Automated browser navigation, scraping, form filling, and web testing.",
        "command": "npx",
        "args": ["-y", "@playwright/mcp@latest"],
        "color": "#34D399",
    },
    {
        "id": "blender",
        "name": "Blender 3D",
        "description": "3D modeling, scene inspection, rendering, and Python scripting in Blender.",
        "command": "uvx",
        "args": ["blender-mcp"],
        "color": "#FB923C",
    },
    {
        "id": "filesystem",
        "name": "Filesystem",
        "description": "Direct high-speed local file reading, writing, and search.",
        "command": "npx",
        "args": ["-y", "@modelcontextprotocol/server-filesystem", str(Path.home())],
        "color": "#38BDF8",
    },
    {
        "id": "github",
        "name": "GitHub",
        "description": "Manage repositories, issues, pull requests, and code search on GitHub.",
        "command": "npx",
        "args": ["-y", "@modelcontextprotocol/server-github"],
        "color": "#A78BFA",
    },
    {
        "id": "chrome-devtools",
        "name": "Chrome DevTools",
        "description": "Inspect live Chrome tabs, console logs, network requests, and DOM.",
        "command": "npx",
        "args": ["-y", "chrome-devtools-mcp@latest"],
        "color": "#60A5FA",
    },
    {
        "id": "context7",
        "name": "Context7 Docs",
        "description": "Up-to-date library and framework documentation lookup.",
        "command": "npx",
        "args": ["-y", "@upstash/context7-mcp"],
        "color": "#F472B6",
    },
    {
        "id": "fetch",
        "name": "Web Fetch",
        "description": "Fetch and extract clean markdown content from any web URL.",
        "command": "uvx",
        "args": ["mcp-server-fetch"],
        "color": "#FBBF24",
    },
    {
        "id": "davinci",
        "name": "DaVinci Resolve",
        "description": "Video editing, timeline control, media management, and color grading.",
        "command": "uvx",
        "args": ["davinci-resolve-mcp"],
        "color": "#2DD4BF",
    },
]


def ensure_veil_mcp_synced(home: Path | None = None) -> dict[str, bool]:
    """Ensure Veil's built-in 11-tool MCP server is registered across all installed CLIs."""
    return register_veil_mcp(home=home)


def install_mcp_all(
    name: str,
    command: str,
    args: list[str],
    home: Path | None = None,
) -> dict[str, bool]:
    """Install one MCP server across Antigravity, Codex, Claude, and OpenCode in a single click."""
    res = register_external_mcp(name=name, cmd=command, args=list(args or []), home=home)
    invalidate_discovery_cache()
    return res


def install_catalog_mcp(catalog_id: str, home: Path | None = None) -> dict[str, bool]:
    """Install a curated catalog MCP across all installed CLIs by catalog id."""
    entry = next((c for c in MCP_CATALOG if c["id"] == catalog_id), None)
    if entry is None:
        raise ValueError(f"Unknown MCP catalog id: {catalog_id}")
    return install_mcp_all(entry["id"], entry["command"], entry["args"], home=home)


def remove_mcp_all(name: str, home: Path | None = None) -> dict[str, bool]:
    """Remove an external MCP server from Antigravity, Codex, Claude, and OpenCode configs."""
    root = home or Path.home()
    safe_name = re.sub(r"[^a-zA-Z0-9_-]", "_", (name or "").strip().lower())
    if not safe_name or safe_name == "veil":
        return {}
    removed: dict[str, bool] = {}

    for cli_key, path, root_key in (
        ("antigravity", root / ".gemini" / "antigravity" / "mcp_config.json", "mcpServers"),
        ("claude", root / ".claude.json", "mcpServers"),
        ("opencode", root / ".config" / "opencode" / "opencode.json", "mcp"),
    ):
        ok = False
        if path.is_file():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                servers = data.get(root_key) if isinstance(data, dict) else None
                if isinstance(servers, dict):
                    hit = next((k for k in list(servers.keys()) if k.lower() in {safe_name, name.lower()}), None)
                    if hit is not None:
                        del servers[hit]
                        _atomic_write_text(path, json.dumps(data, indent=2))
                        ok = True
            except Exception:
                pass
        removed[cli_key] = ok

    codex_toml = root / ".codex" / "config.toml"
    codex_ok = False
    if codex_toml.is_file():
        try:
            raw = codex_toml.read_text(encoding="utf-8")
            pat = re.compile(
                rf"^\[mcp_servers\.{re.escape(safe_name)}\]\r?\n(?:(?![ \t]*\[)[^\r\n]*(?:\r?\n|$))*",
                flags=re.MULTILINE,
            )
            updated, count = pat.subn("", raw)
            if count > 0:
                _atomic_write_text(codex_toml, updated.strip() + "\n")
                codex_ok = True
        except Exception:
            pass
    removed["codex"] = codex_ok
    invalidate_discovery_cache()
    return removed


def list_all_mcps(home: Path | None = None) -> list[dict[str, Any]]:
    """Return Veil's built-in MCP plus every external MCP server connected across installed CLIs."""
    items: list[dict[str, Any]] = [
        {
            "name": "veil",
            "description": "Built-in Veil MCP (11 tools: screenshot, UI controls, desktop actions, Chrome CDP, CallVeil phone ring/notify/cut, RAG memory, profile).",
            "builtin": True,
        }
    ]
    for d in list_attached_mcp_details(home=home):
        items.append({"name": d["name"], "description": d["description"], "builtin": False})
    return items
