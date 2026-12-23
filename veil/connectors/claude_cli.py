"""Anthropic Claude Code CLI (`claude`) direct pass-through connector."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Callable

from ..config import normalize_permission_mode, resolve_cli_permission_flags
from ..win32.subprocess_util import no_window_kwargs
from .base import ProviderStatus


def find_claude_cli() -> str | None:
    for name in ("claude", "claude.exe", "claude.cmd"):
        found = shutil.which(name)
        if found:
            return found
    home = Path.home()
    appdata = Path(os.environ.get("APPDATA", str(home / "AppData" / "Roaming")))
    local_app = Path(os.environ.get("LOCALAPPDATA", str(home / "AppData" / "Local")))
    for cand in (
        appdata / "npm" / "claude.cmd",
        home / ".local" / "bin" / "claude.exe",
        local_app / "Programs" / "claude" / "claude.exe",
        home / ".claude" / "local" / "claude.exe",
    ):
        if cand.is_file():
            return str(cand)
    return None


class ClaudeCLIConnector:
    """Direct pass-through connector for Anthropic Claude Code CLI."""

    id = "claude_cli"
    name = "Claude Code CLI"
    is_native_cli = True

    def __init__(
        self,
        model: str = "",
        permission_mode: str = "auto",
        effort: str = "low",
        workspace_dir: str = "",
        extra_env: dict[str, str] | None = None,
        timeout_sec: float = 120.0,
    ) -> None:
        self.model = model
        self.permission_mode = normalize_permission_mode(permission_mode)
        self.effort = (effort or "low").lower().strip()
        self.workspace_dir = (workspace_dir or "").strip()
        self.extra_env = dict(extra_env or {})
        self.timeout_sec = max(15.0, float(timeout_sec))
        self.on_progress: Callable[[str], None] | None = None
        self.on_turn_event: Callable[[dict[str, Any]], None] | None = None
        self._active_turn_id: str = ""
        self._proc: subprocess.Popen[str] | None = None
        self._primed = False
        self.last_session_id: str = ""
        self.last_flags: list[str] = []
        self.last_timing: dict[str, Any] = {}

    def status(self) -> ProviderStatus:
        cli = find_claude_cli()
        if cli:
            return ProviderStatus(id=self.id, name=self.name, available=True, detail=f"Claude CLI ({Path(cli).name})")
        return ProviderStatus(id=self.id, name=self.name, available=False, detail="Claude CLI not found.")

    def is_primed(self) -> bool:
        return self._primed

    def send_message(
        self,
        prompt: str,
        *,
        resume_id: str = "",
        timeout: float | None = None,
        turn_id: str = "",
        on_turn_event: Callable[[dict[str, Any]], None] | None = None,
    ) -> str:
        cli = find_claude_cli()
        if not cli:
            raise RuntimeError("Claude CLI is not installed on PATH.")
        eff_turn_id = turn_id or self._active_turn_id
        eff_turn_cb = on_turn_event or self.on_turn_event

        def _emit_te(evt: dict[str, Any]) -> None:
            if eff_turn_cb is None:
                return
            try:
                eff_turn_cb(evt)
            except Exception:
                pass

        perm_flags = resolve_cli_permission_flags("claude_cli", self.permission_mode)
        args = [cli, "-p", prompt, "--output-format", "json", *perm_flags]
        if self.model:
            args.extend(["--model", self.model])
        if self.effort:
            args.extend(["--effort", self.effort.replace("extra_high", "xhigh")])
        self.last_flags = list(args[4:])
        sid = (resume_id or self.last_session_id).strip()
        if sid:
            args.extend(["--resume", sid])

        cwd_arg = self.workspace_dir if (self.workspace_dir and os.path.isdir(self.workspace_dir)) else None
        t0 = time.monotonic()
        proc = subprocess.Popen(
            args,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            cwd=cwd_arg,
            env=({**os.environ, **self.extra_env} if self.extra_env else None),
            **no_window_kwargs(),
        )
        self._proc = proc
        spawn_ms = round((time.monotonic() - t0) * 1000.0, 1)
        try:
            out, err = proc.communicate(timeout=float(timeout or self.timeout_sec))
        except subprocess.TimeoutExpired as exc:
            proc.kill()
            proc.communicate()
            raise TimeoutError(f"Claude CLI timed out after {int(timeout or self.timeout_sec)}s") from exc
        finally:
            self._proc = None

        total_ms = round((time.monotonic() - t0) * 1000.0, 1)
        if proc.returncode != 0:
            raise RuntimeError(f"Claude CLI exited with {proc.returncode}: {(err or out).strip()[:300]}")

        reply = (out or "").strip()
        try:
            parsed = json.loads(reply)
            if isinstance(parsed, dict):
                if parsed.get("session_id"):
                    self.last_session_id = str(parsed["session_id"])
                if parsed.get("is_error"):
                    raise RuntimeError(str(parsed.get("result") or "Claude CLI error"))
                reply = str(parsed.get("result") or reply).strip()
        except json.JSONDecodeError:
            pass

        if reply:
            _emit_te({"event": "text_delta", "turn_id": eff_turn_id, "text": reply})

        self._primed = True
        self.last_timing = {
            "spawn_ms": spawn_ms,
            "first_token_ms": total_ms,
            "tool_call_ms": 0.0,
            "total_ms": total_ms,
            "conversation_id": self.last_session_id,
            "thinking_text": "",
            "thinking_ms": 0.0,
            "steps": [],
            "file_changes": [],
        }
        return reply

    def interrupt(self) -> None:
        p = self._proc
        if p is not None and p.poll() is None:
            try:
                p.terminate()
            except Exception:
                pass

    def reset_session(self) -> None:
        self.interrupt()
        self._primed = False
        self.last_session_id = ""

    def close(self) -> None:
        self.reset_session()
