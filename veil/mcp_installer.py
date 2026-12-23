"""Idempotent native auto-registration of Veil's `--mcp` server (and third-party MCPs) across installed CLIs."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from .connectors.antigravity import find_agy_cli
from .connectors.claude_cli import find_claude_cli
from .connectors.codex import find_codex_command
from .connectors.opencode_cli import find_opencode_cli
from .win32.subprocess_util import no_window_kwargs


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f"{path.suffix}.{os.getpid()}.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def veil_mcp_command() -> tuple[str, list[str]]:
    """Return (executable, args) for launching Veil's built-in stdio MCP server."""
    if getattr(sys, "frozen", False):
        return sys.executable, ["--mcp"]
    return sys.executable, ["-m", "veil", "--mcp"]


def _run_cli_mcp(argv: list[str], timeout: float = 12.0) -> bool:
    try:
        res = subprocess.run(
            argv,
            shell=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            **no_window_kwargs(),
        )
        return res.returncode == 0
    except Exception:
        return False


def _upsert_json_mcp(
    path: Path,
    root_key: str,
    entry: dict[str, Any],
    *,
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


def _remove_stale_json_mcp(path: Path, root_key: str, server_name: str = "veil") -> None:
    if not path.is_file():
        return
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get(root_key), dict) and server_name in data[root_key]:
            del data[root_key][server_name]
            _atomic_write_text(path, json.dumps(data, indent=2))
    except Exception:
        pass


def _upsert_codex_toml(path: Path, cmd: str, args: list[str], server_name: str = "veil", url: str = "") -> bool:
    if not path.exists() and not path.parent.is_dir():
        return False
    try:
        raw = path.read_text(encoding="utf-8") if path.exists() else ""
        safe_name = re.sub(r"[^a-zA-Z0-9_-]", "_", server_name) or "veil"
        pat = re.compile(
            rf"^(\[mcp_servers\.{re.escape(safe_name)}\]\r?\n)((?:(?![ \t]*\[)[^\r\n]*(?:\r?\n|$))*)",
            flags=re.MULTILINE,
        )
        if url:
            body_lines = [f"[mcp_servers.{safe_name}]", f"url = {json.dumps(url)}"]
        else:
            args_toml = ", ".join(json.dumps(a) for a in args)
            body_lines = [f"[mcp_servers.{safe_name}]", f"command = {json.dumps(cmd)}", f"args = [{args_toml}]"]

        m = pat.search(raw)
        if m:
            extra_lines = [
                ln
                for ln in m.group(2).splitlines()
                if not re.match(r"^\s*(?:command|args|url)\s*=", ln) and ln.strip()
            ]
            block = "\n".join([*body_lines, *extra_lines]) + "\n"
            updated = raw[: m.start()] + block + raw[m.end() :]
        else:
            block = "\n".join(body_lines) + "\n"
            sep = "\n\n" if raw and not raw.endswith("\n\n") else ("\n" if raw and not raw.endswith("\n") else "")
            updated = raw + sep + block
        if updated != raw:
            _atomic_write_text(path, updated)
        return True
    except Exception:
        return False


def register_external_mcp(
    name: str,
    cmd: str = "",
    args: list[str] | None = None,
    *,
    url: str = "",
    home: Path | None = None,
    use_cli_commands: bool = True,
) -> dict[str, bool]:
    """Register any stdio or HTTP/SSE MCP server across installed CLIs natively."""
    root = home or Path.home()
    safe_name = re.sub(r"[^a-zA-Z0-9_-]", "_", (name or "").strip().lower()) or "custom_mcp"
    arg_list = list(args or [])
    results: dict[str, bool] = {"antigravity": False, "codex": False, "claude": False, "opencode": False}

    # 1. Antigravity (`agy mcp add` + ~/.gemini/config/mcp_config.json)
    agy = find_agy_cli() if use_cli_commands else None
    if agy:
        if url:
            results["antigravity"] = _run_cli_mcp([agy, "mcp", "add", "--type", "http", safe_name, url])
        elif cmd:
            results["antigravity"] = _run_cli_mcp([agy, "mcp", "add", safe_name, "--", cmd, *arg_list])
    if not results["antigravity"]:
        entry = {"serverUrl": url} if url else {"command": cmd, "args": arg_list}
        results["antigravity"] = _upsert_json_mcp(
            root / ".gemini" / "config" / "mcp_config.json",
            "mcpServers",
            entry,
            server_name=safe_name,
        )

    # 2. Codex (`codex mcp add` + ~/.codex/config.toml fallback)
    codex = find_codex_command() if use_cli_commands else None
    if codex:
        if url:
            results["codex"] = _run_cli_mcp([*codex, "mcp", "add", safe_name, "--url", url])
        elif cmd:
            results["codex"] = _run_cli_mcp([*codex, "mcp", "add", safe_name, "--", cmd, *arg_list])
    if not results["codex"]:
        results["codex"] = _upsert_codex_toml(
            root / ".codex" / "config.toml", cmd, arg_list, server_name=safe_name, url=url
        )

    # 3. Claude Code (`claude mcp add` + ~/.claude.json fallback)
    claude = find_claude_cli() if use_cli_commands else None
    if claude:
        if url:
            results["claude"] = _run_cli_mcp([claude, "mcp", "add", "--transport", "http", safe_name, url])
        elif cmd:
            results["claude"] = _run_cli_mcp([claude, "mcp", "add", safe_name, "--", cmd, *arg_list])
    if not results["claude"]:
        entry = {"type": "http", "url": url} if url else {"command": cmd, "args": arg_list}
        results["claude"] = _upsert_json_mcp(
            root / ".claude.json",
            "mcpServers",
            entry,
            create_if_dir_exists=False,
            server_name=safe_name,
        )

    # 4. OpenCode (`opencode.json` mcp key)
    opencode_entry: dict[str, Any] = (
        {"type": "remote", "url": url, "enabled": True}
        if url
        else {"type": "local", "command": [cmd, *arg_list], "enabled": True}
    )
    results["opencode"] = _upsert_json_mcp(
        root / ".config" / "opencode" / "opencode.json",
        "mcp",
        opencode_entry,
        server_name=safe_name,
    )
    return results


def register_veil_mcp(home: Path | None = None, *, use_cli_commands: bool = True) -> dict[str, bool]:
    """Attach Veil's single built-in `--mcp` server natively to all installed CLIs and clean stale paths."""
    root = home or Path.home()
    cmd, args = veil_mcp_command()
    # Clean legacy stale entry from ~/.gemini/antigravity/mcp_config.json (agy reads ~/.gemini/config/mcp_config.json)
    _remove_stale_json_mcp(root / ".gemini" / "antigravity" / "mcp_config.json", "mcpServers", "veil")
    return register_external_mcp(
        "veil",
        cmd=cmd,
        args=args,
        home=root,
        use_cli_commands=use_cli_commands,
    )
