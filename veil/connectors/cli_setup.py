"""One-click CLI installation and browser OAuth login helpers for new Veil users."""

from __future__ import annotations

import shutil
import subprocess
import webbrowser
from pathlib import Path
from typing import Any

from .antigravity import find_agy_cli
from .codex import find_codex_command


def _find_claude_cli() -> str | None:
    for name in ("claude", "claude.exe", "claude.cmd"):
        found = shutil.which(name)
        if found:
            return found
    return None


def cli_install_status() -> dict[str, dict[str, Any]]:
    """Return install & availability status for Codex, Claude, and Antigravity CLIs."""
    codex_cmd = find_codex_command()
    agy_cmd = find_agy_cli()
    claude_cmd = _find_claude_cli()
    return {
        "codex": {
            "id": "codex",
            "name": "ChatGPT (Codex CLI)",
            "installed": bool(codex_cmd),
            "detail": " ".join(codex_cmd) if codex_cmd else "Not installed",
        },
        "antigravity": {
            "id": "antigravity",
            "name": "Google Antigravity (agy)",
            "installed": bool(agy_cmd),
            "detail": agy_cmd or "Not installed",
        },
        "claude": {
            "id": "claude",
            "name": "Claude Code CLI",
            "installed": bool(claude_cmd),
            "detail": claude_cmd or "Not installed",
        },
    }


def launch_cli_install_and_login(cli_id: str) -> str:
    """Install the requested CLI if missing (with Node.js winget fallback) and launch browser login."""
    cid = (cli_id or "").strip().lower()
    if cid == "antigravity":
        agy = find_agy_cli()
        if not agy:
            webbrowser.open("https://antigravity.google/download")
            return "Opened Antigravity download page in your browser."
        subprocess.Popen(["cmd", "/c", "start", "Antigravity Login", "cmd", "/k", f'"{agy}" auth login'], shell=False)
        return "Launched Antigravity CLI login in terminal."

    if cid == "claude":
        existing = _find_claude_cli()
        if existing:
            subprocess.Popen(["cmd", "/c", "start", "Claude Login", "cmd", "/k", f'"{existing}"'], shell=False)
            return "Launched Claude CLI login in terminal."
        script = (
            "where npm >nul 2>nul || winget install -e --id OpenJS.NodeJS.LTS --accept-package-agreements --accept-source-agreements && "
            "npm install -g @anthropic-ai/claude-code && claude"
        )
        subprocess.Popen(["cmd", "/c", "start", "Install & Login Claude CLI", "cmd", "/k", script], shell=False)
        return "Installing Claude CLI and opening browser login..."

    # Default: codex
    existing_codex = find_codex_command()
    if existing_codex:
        cmd_str = " ".join(f'"{p}"' if " " in p else p for p in existing_codex)
        subprocess.Popen(["cmd", "/c", "start", "Codex ChatGPT Login", "cmd", "/k", f"{cmd_str} login"], shell=False)
        return "Opened Codex browser login — finish signing in with ChatGPT."

    script = (
        "where npm >nul 2>nul || winget install -e --id OpenJS.NodeJS.LTS --accept-package-agreements --accept-source-agreements && "
        "npm install -g @openai/codex && codex login"
    )
    subprocess.Popen(["cmd", "/c", "start", "Install & Login Codex CLI", "cmd", "/k", script], shell=False)
    return "Installing Codex CLI and opening ChatGPT browser login..."
