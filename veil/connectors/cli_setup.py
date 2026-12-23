"""One-click CLI auto-detection, installation, login, and MCP registration helpers."""

from __future__ import annotations

import subprocess
import webbrowser
from typing import Any

from .antigravity import find_agy_cli
from .claude_cli import find_claude_cli
from .codex import find_codex_command
from .opencode_cli import find_opencode_cli


def cli_install_status() -> dict[str, dict[str, Any]]:
    """Return install & availability status for Antigravity, Codex, Claude Code, and OpenCode."""
    agy_cmd = find_agy_cli()
    codex_cmd = find_codex_command()
    claude_cmd = find_claude_cli()
    opencode_cmd = find_opencode_cli()
    return {
        "antigravity": {
            "id": "antigravity",
            "name": "Google Antigravity (agy)",
            "installed": bool(agy_cmd),
            "detail": agy_cmd or "Not installed",
        },
        "codex": {
            "id": "codex",
            "name": "ChatGPT (Codex CLI)",
            "installed": bool(codex_cmd),
            "detail": " ".join(codex_cmd) if codex_cmd else "Not installed",
        },
        "claude": {
            "id": "claude",
            "name": "Claude Code CLI",
            "installed": bool(claude_cmd),
            "detail": claude_cmd or "Not installed",
        },
        "opencode": {
            "id": "opencode",
            "name": "OpenCode CLI",
            "installed": bool(opencode_cmd),
            "detail": opencode_cmd or "Not installed",
        },
    }


def launch_cli_install_and_login(cli_id: str) -> str:
    """Install the requested CLI if missing and launch its native login flow, then register Veil MCP."""
    from ..mcp_installer import register_veil_mcp

    cid = (cli_id or "").strip().lower()
    if cid == "antigravity":
        agy = find_agy_cli()
        if not agy:
            webbrowser.open("https://antigravity.google/download")
            return "Opened Antigravity download page in your browser."
        register_veil_mcp()
        subprocess.Popen([agy, "login"], shell=False, creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
        return "Launched Antigravity CLI login in terminal."

    if cid == "claude":
        existing = find_claude_cli()
        if existing:
            register_veil_mcp()
            subprocess.Popen([existing], shell=False, creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
            return "Launched Claude CLI login in terminal."
        script = (
            "where npm >nul 2>nul || winget install -e --id OpenJS.NodeJS.LTS --accept-package-agreements --accept-source-agreements && "
            "npm install -g @anthropic-ai/claude-code && claude"
        )
        subprocess.Popen(["cmd", "/c", "start", "Install & Login Claude CLI", "cmd", "/k", script], shell=False)
        return "Installing Claude CLI and opening browser login..."

    if cid == "opencode":
        existing = find_opencode_cli()
        if existing:
            register_veil_mcp()
            subprocess.Popen([existing], shell=False, creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
            return "Launched OpenCode CLI in terminal."
        script = (
            "where npm >nul 2>nul || winget install -e --id OpenJS.NodeJS.LTS --accept-package-agreements --accept-source-agreements && "
            "npm install -g opencode-ai && opencode"
        )
        subprocess.Popen(["cmd", "/c", "start", "Install OpenCode CLI", "cmd", "/k", script], shell=False)
        return "Installing OpenCode CLI..."

    # Default: codex
    existing_codex = find_codex_command()
    if existing_codex:
        register_veil_mcp()
        subprocess.Popen([*existing_codex, "login"], shell=False, creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
        return "Opened Codex browser login — finish signing in with ChatGPT."

    script = (
        "where npm >nul 2>nul || winget install -e --id OpenJS.NodeJS.LTS --accept-package-agreements --accept-source-agreements && "
        "npm install -g @openai/codex && codex login"
    )
    subprocess.Popen(["cmd", "/c", "start", "Install & Login Codex CLI", "cmd", "/k", script], shell=False)
    return "Installing Codex CLI and opening ChatGPT browser login..."
