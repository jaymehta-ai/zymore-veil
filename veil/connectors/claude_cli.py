"""Anthropic Claude CLI (`claude`) auto-detection and prompt/vision execution connector."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from ..win32.screen import ScreenShot
from ..win32.subprocess_util import no_window_kwargs
from .base import AgentTurn, ProviderStatus, build_meet_prompt, build_system_prompt, parse_agent_turn


def find_claude_cli() -> str | None:
    """Locate an installed Claude CLI executable on Windows."""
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
    """Connects Veil to an existing local Anthropic Claude CLI session."""

    id = "claude_cli"
    name = "Claude CLI"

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
        self.effort = (effort or "medium").lower().strip()
        self.low_token = low_token
        self.permission_mode = permission_mode
        self.agent_name = agent_name
        self.extra_env = dict(extra_env or {})

    def status(self) -> ProviderStatus:
        cli = find_claude_cli()
        if cli:
            return ProviderStatus(
                id=self.id,
                name=self.name,
                available=True,
                detail=f"Claude CLI detected ({Path(cli).name})",
            )
        return ProviderStatus(
            id=self.id,
            name=self.name,
            available=False,
            detail="Claude CLI not found (install @anthropic-ai/claude-code)",
        )

    def _effort_flag(self) -> str:
        return {
            "low": "low",
            "medium": "medium",
            "high": "high",
            "extra_high": "max",
            "xhigh": "max",
        }.get(self.effort, "medium")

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
        hist_slice = history[-6:] if self.low_token else history[-20:]
        hist_text = "\n".join(f"{m['role']}: {m['content']}" for m in hist_slice)
        full_prompt = (
            f"{sys_text}\n\n"
            + f"[Thinking effort: {self.effort}]\n"
            + (f"Recent context:\n{hist_text}\n\n" if hist_text else "")
            + f"{controls_text}\n"
            + f"Screen: {screenshot.width}x{screenshot.height}\n"
            + f"User request: {prompt}"
        )
        return self._run_cli(full_prompt, screenshot)

    def _run_cli(self, prompt_text: str, screenshot: ScreenShot | None = None) -> AgentTurn:
        cli = find_claude_cli()
        if not cli:
            raise RuntimeError("Claude CLI is not installed on PATH.")
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        tmp_img: str | None = None
        full_prompt = prompt_text
        if screenshot is not None and screenshot.jpeg_bytes:
            try:
                fd, tmp_img = tempfile.mkstemp(prefix="veil_claude_screen_", suffix=".jpg")
                with os.fdopen(fd, "wb") as f:
                    f.write(screenshot.jpeg_bytes)
                full_prompt = f"{prompt_text}\n[Current screenshot image file for inspection: {tmp_img}]"
            except OSError:
                tmp_img = None

        args = [cli, "-p", full_prompt, "--output-format", "text"]
        if self.model:
            args.extend(["--model", self.model])
        if self.permission_mode == "turbo":
            args.append("--dangerously-skip-permissions")
        ws_dir = (getattr(self, "workspace_dir", "") or "").strip()
        cwd_arg = ws_dir if (ws_dir and os.path.isdir(ws_dir)) else None
        try:
            proc = subprocess.run(
                args,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=300,
                cwd=cwd_arg,
                env=({**os.environ, **self.extra_env} if self.extra_env else None),
                **no_window_kwargs(),
            )
            if proc.returncode != 0:
                err = (proc.stderr or proc.stdout or "").strip()
                raise RuntimeError(f"Claude CLI returned {proc.returncode}: {err[:240]}")
            return parse_agent_turn(proc.stdout)
        finally:
            if tmp_img and os.path.exists(tmp_img):
                try:
                    os.remove(tmp_img)
                except OSError:
                    pass
