"""Idempotent auto-registration of Veil's built-in `--mcp` server across Antigravity, Codex, Claude, and OpenCode."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any


def veil_mcp_command() -> tuple[str, list[str]]:
    """Return (executable, args) for launching Veil's built-in stdio MCP server."""
    if getattr(sys, "frozen", False):
        return sys.executable, ["--mcp"]
    return sys.executable, ["-m", "veil", "--mcp"]


def _upsert_json_mcp(path: Path, root_key: str, entry: dict[str, Any], create_if_dir_exists: bool = True) -> bool:
    if not path.exists() and not (create_if_dir_exists and path.parent.is_dir()):
        return False
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        if not isinstance(data, dict):
            return False
        servers = data.setdefault(root_key, {})
        if not isinstance(servers, dict):
            return False
        if servers.get("veil") == entry:
            return True
        servers["veil"] = entry
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        return True
    except Exception:
        return False


def _upsert_codex_toml(path: Path, cmd: str, args: list[str]) -> bool:
    if not path.exists() and not path.parent.is_dir():
        return False
    try:
        raw = path.read_text(encoding="utf-8") if path.exists() else ""
        args_toml = ", ".join(json.dumps(a) for a in args)
        block = f'[mcp_servers.veil]\ncommand = {json.dumps(cmd)}\nargs = [{args_toml}]\n'
        pat = re.compile(r"^\[mcp_servers\.veil\]\r?\n(?:(?![ \t]*\[)[^\r\n]*(?:\r?\n|$))*", flags=re.MULTILINE)
        if pat.search(raw):
            updated = pat.sub(lambda _m: block, raw, count=1)
        else:
            sep = "\n\n" if raw and not raw.endswith("\n\n") else ("\n" if raw and not raw.endswith("\n") else "")
            updated = raw + sep + block
        if updated != raw:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(updated, encoding="utf-8")
        return True
    except Exception:
        return False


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
    return results
