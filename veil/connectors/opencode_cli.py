"""OpenCode CLI (`opencode`) auto-detection, live model discovery, and non-interactive runner."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

from ..win32.screen import ScreenShot
from ..win32.subprocess_util import no_window_kwargs
from .base import AgentTurn, ProviderStatus, build_meet_prompt, build_system_prompt, parse_agent_turn

_OPENCODE_MODELS_CACHE: tuple[float, list[dict[str, Any]]] = (0.0, [])


def find_opencode_cli() -> str | None:
    """Locate an installed OpenCode CLI executable on Windows."""
    for name in ("opencode", "opencode.exe", "opencode.cmd"):
        found = shutil.which(name)
        if found:
            return found
    home = Path.home()
    appdata = Path(os.environ.get("APPDATA", str(home / "AppData" / "Roaming")))
    local_app = Path(os.environ.get("LOCALAPPDATA", str(home / "AppData" / "Local")))
    for cand in (
        appdata / "npm" / "opencode.cmd",
        home / ".opencode" / "bin" / "opencode.exe",
        home / ".local" / "bin" / "opencode.exe",
        local_app / "Programs" / "opencode" / "opencode.exe",
    ):
        if cand.is_file():
            return str(cand)
    return None


def list_opencode_models(force_refresh: bool = False, timeout: float = 8.0) -> list[dict[str, Any]]:
    """Query `opencode models` directly so Veil shows only real configured OpenCode models."""
    global _OPENCODE_MODELS_CACHE
    now = time.monotonic()
    if not force_refresh and _OPENCODE_MODELS_CACHE[1] and (now - _OPENCODE_MODELS_CACHE[0]) < 60.0:
        return list(_OPENCODE_MODELS_CACHE[1])

    cli = find_opencode_cli()
    if not cli:
        return []
    try:
        proc = subprocess.run(
            [cli, "models"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            **no_window_kwargs(),
        )
        raw = proc.stdout or ""
    except Exception:
        return list(_OPENCODE_MODELS_CACHE[1])

    found: list[dict[str, Any]] = []
    seen: set[str] = set()
    for line in raw.splitlines():
        tok = line.strip().split()[0] if line.strip() else ""
        if not tok or "/" not in tok or tok in seen:
            continue
        seen.add(tok)
        found.append(
            {
                "provider": "opencode_cli",
                "model": tok,
                "title": f"OpenCode · {tok}",
                "sub": "OpenCode CLI model",
                "available": True,
                "supports_effort": False,
            }
        )
    if found:
        _OPENCODE_MODELS_CACHE = (now, found)
    return found


class OpenCodeCLIConnector:
    """Connects Veil to an existing local OpenCode CLI (`opencode run`) installation."""

    id = "opencode_cli"
    name = "OpenCode CLI"

    def __init__(
        self,
        model: str = "",
        effort: str = "medium",
        low_token: bool = True,
        permission_mode: str = "auto",
        agent_name: str = "Veil",
        extra_env: dict[str, str] | None = None,
    ) -> None:
        self.model = model
        self.extra_env = dict(extra_env or {})
        self.effort = (effort or "medium").lower().strip()
        self.low_token = low_token
        self.permission_mode = permission_mode
        self.agent_name = agent_name

    def status(self) -> ProviderStatus:
        cli = find_opencode_cli()
        if cli:
            return ProviderStatus(
                id=self.id,
                name=self.name,
                available=True,
                detail=f"OpenCode CLI detected ({Path(cli).name})",
            )
        return ProviderStatus(
            id=self.id,
            name=self.name,
            available=False,
            detail="OpenCode CLI not found (npm install -g @opencode/cli)",
        )

    def answer_meet(self, transcript: str, recent_notes: list[str] | None = None) -> str:
        sys_text = build_meet_prompt(self.agent_name)
        notes_ctx = "\n".join(f"- {n}" for n in (recent_notes or [])[-5:])
        prompt_text = (
            f"{sys_text}\n\n"
            + (f"Recent meeting audio:\n{notes_ctx}\n\n" if notes_ctx else "")
            + f"Latest speaker prompt:\n{transcript}\n\nRespond quickly using **Answer:**, **Explanation:**, and **Key Tip:**."
        )
        return self._run_cli(prompt_text, None).reply

    def plan_step(
        self,
        prompt: str,
        screenshot: ScreenShot,
        controls_text: str,
        history: list[dict[str, str]],
    ) -> AgentTurn:
        sys_text = build_system_prompt(compact=self.low_token, agent_name=self.agent_name)
        hist_slice = history[-12:] if self.low_token else history[-24:]
        hist_text = "\n".join(f"{m['role']}: {m['content']}" for m in hist_slice)
        full_prompt = (
            f"{sys_text}\n\n"
            + (f"Recent context:\n{hist_text}\n\n" if hist_text else "")
            + f"{controls_text}\n"
            + f"Screen: {screenshot.width}x{screenshot.height}\n"
            + f"User request: {prompt}"
        )
        return self._run_cli(full_prompt, screenshot)

    def _run_cli(self, prompt_text: str, screenshot: ScreenShot | None = None) -> AgentTurn:
        cli = find_opencode_cli()
        if not cli:
            raise RuntimeError("OpenCode CLI is not installed on PATH.")
        tmp_img: str | None = None
        args = [cli, "run"]
        if self.model:
            args.extend(["--model", self.model])
        if self.permission_mode == "turbo":
            args.append("--auto")
        elif self.permission_mode == "request_review":
            args.extend(["--agent", "plan"])
        if screenshot is not None and screenshot.jpeg_bytes:
            try:
                fd, tmp_img = tempfile.mkstemp(prefix="veil_opencode_screen_", suffix=".jpg")
                with os.fdopen(fd, "wb") as f:
                    f.write(screenshot.jpeg_bytes)
                args.extend(["--file", tmp_img])
            except OSError:
                tmp_img = None
        args.append(prompt_text)

        ws_dir = (getattr(self, "workspace_dir", "") or "").strip()
        cwd_arg = ws_dir if (ws_dir and os.path.isdir(ws_dir)) else None
        try:
            proc = subprocess.run(
                args,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=300,
                cwd=cwd_arg,
                env=({**os.environ, **self.extra_env} if self.extra_env else None),
                **no_window_kwargs(),
            )
            if proc.returncode != 0:
                err = (proc.stderr or proc.stdout or "").strip()
                raise RuntimeError(f"OpenCode CLI returned {proc.returncode}: {err[:240]}")
            return parse_agent_turn(proc.stdout)
        finally:
            if tmp_img and os.path.exists(tmp_img):
                try:
                    os.remove(tmp_img)
                except OSError:
                    pass
