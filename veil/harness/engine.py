"""VeilHarness: Lean CLI pass-through engine, !cmd terminal, 3-part brief, SurrealDB RAG, and Meet Gist mode."""

from __future__ import annotations

import os
import secrets
import subprocess
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from ..config import VeilConfig
from ..history import ActivityStore
from ..memory import AgentMemoryStore
from ..win32.cdp import CDPClient
from ..win32.input import Win32Input
from ..win32.screen import ScreenCapture
from ..win32.subprocess_util import no_window_kwargs
from ..win32.uia import WindowsUIA
from .cli_runners import (
    APIRunner,
    AgyRunner,
    CodexRunner,
    GenericCLIRunner,
    detect_providers,
    launch_native_cli_voice,
)
from .mcp_hub import list_all_mcps


@dataclass
class HarnessResult:
    reply: str
    provider: str = ""
    actions: list[str] = field(default_factory=list)
    elapsed_ms: float = 0.0
    cancelled: bool = False


class VeilHarness:
    """Thin, zero-overhead CLI harness connecting Veil UI <-> Local CLIs <-> Veil 11-tool MCP + SurrealDB RAG."""

    def __init__(
        self,
        config: VeilConfig,
        *,
        activity_store: ActivityStore | None = None,
        memory_store: AgentMemoryStore | None = None,
        on_stream: Callable[[str], None] | None = None,
        on_status: Callable[[str], None] | None = None,
    ) -> None:
        self.config = config
        self.activity_store = activity_store or ActivityStore()
        self.memory = memory_store or AgentMemoryStore()
        self.on_stream = on_stream
        self.on_status = on_status

        # Win32 primitives used by the 11 Veil MCP tools via the HTTP bridge
        self.screen = ScreenCapture()
        self.uia = WindowsUIA()
        self.input = Win32Input()
        self.cdp = CDPClient(port=int(getattr(config, "cdp_port", 9222) or 9222))
        self.callveil: Any = None

        self.active_thread_id: str = ""
        self.history: list[dict[str, str]] = []
        self.state: str = "idle"  # idle | running | cancelled
        self._cancel_requested = False
        self._in_model_turn = False
        self._active_provider_id = ""
        self._mcp_internal_token = secrets.token_urlsafe(24)
        self._mcp_actions_this_turn: list[str] = []
        self._action_lock = threading.RLock()
        self._active_runner: Any = None
        self._agy_runner: AgyRunner | None = None

    def update_config(self, config: VeilConfig) -> None:
        self.config = config
        self.cdp.port = int(getattr(config, "cdp_port", 9222) or 9222)
        if self._agy_runner is not None:
            self._agy_runner.model = config.model
            self._agy_runner.effort = getattr(config, "thinking_effort", "low")
            self._agy_runner.permission_mode = getattr(config, "permission_mode", "auto")
            self._agy_runner.workspace_dir = getattr(config, "workspace_dir", "")

    def reset_session(self) -> None:
        self.history.clear()
        self.active_thread_id = ""
        if self._agy_runner is not None:
            self._agy_runner.close()
            self._agy_runner = None

    def switch_thread(self, thread_id: str) -> list[dict[str, str]]:
        self.reset_session()
        self.active_thread_id = (thread_id or "").strip()
        if self.active_thread_id:
            self.history = self.memory.get_thread_history(self.active_thread_id, limit=60)
        return list(self.history)

    def cancel(self) -> None:
        """Immediately kill/interrupt any running CLI turn or terminal command."""
        self._cancel_requested = True
        self.state = "cancelled"
        if self._active_runner is not None:
            try:
                self._active_runner.interrupt()
            except Exception:
                pass

    def close(self) -> None:
        self.cancel()
        if self._agy_runner is not None:
            self._agy_runner.close()
            self._agy_runner = None

    def _mcp_caller_env(self, provider_id: str) -> dict[str, str]:
        return {
            "VEIL_INTERNAL_TOKEN": self._mcp_internal_token,
            "VEIL_CALLER_ID": provider_id,
        }

    def build_three_part_brief(self, *, source: str = "Text") -> str:
        """Build the lean 3-part Veil harness brief: (1) Personal Context & RAG, (2) Connected MCPs, (3) Persona."""
        agent_who = (self.config.agent_name or "Veil").strip()
        first = (getattr(self.config, "profile_first_name", "") or "").strip()
        last = (getattr(self.config, "profile_last_name", "") or "").strip()
        nick = (getattr(self.config, "user_nickname", "") or "").strip()
        full_name = " ".join(x for x in (first, last) if x).strip()
        if full_name:
            addr = f"{nick} / sir" if (nick and nick.lower() != "sir") else "sir"
            who_line = f"Hi, this is {full_name} (address as {addr}). Your name is {agent_who}."
        elif nick:
            who_line = f"Hi, this is {nick} (address as {nick} / sir). Your name is {agent_who}."
        else:
            who_line = f"Your name is {agent_who}."

        mcps = list_all_mcps()
        mcp_lines = [f"- {m['name']}: {m['description']}" for m in mcps]
        exec_mode = (getattr(self.config, "execution_mode", "hybrid") or "hybrid").strip().upper()
        ws = (getattr(self.config, "workspace_dir", "") or "").strip()

        channel = (
            f"3. Persona & Voice: Talking live via Veil ({source}) — act naturally and sharply like Jarvis / Friday."
            if source in {"Voice", "CallVeil"}
            else f"3. Persona & CLI Chat: Direct CLI terminal harness as {agent_who} — respond fast and naturally."
        )
        meta = [f"Mode: {exec_mode}"] + ([f"Workspace: {ws}"] if ws else [])
        return "\n".join(
            [
                f"[Veil Harness | {' | '.join(meta)}]",
                f"1. Personal Context & SurrealDB RAG: {who_line} Access `veil_get_profile` & `veil_memory_*` whenever needed.",
                f"2. Connected MCPs ({len(mcps)} active):",
                *mcp_lines,
                channel,
            ]
        )

    def _select_runner(self) -> Any:
        pref = (self.config.provider or "auto").strip().lower()
        if pref == "auto":
            for st in detect_providers(self.config):
                if st.available:
                    pref = st.id
                    break
        ws = (getattr(self.config, "workspace_dir", "") or "").strip()
        if pref == "antigravity":
            if self._agy_runner is None:
                self._agy_runner = AgyRunner(
                    model=self.config.model,
                    effort=getattr(self.config, "thinking_effort", "low"),
                    permission_mode=getattr(self.config, "permission_mode", "auto"),
                    workspace_dir=ws,
                    extra_env=self._mcp_caller_env("antigravity"),
                )
            else:
                self._agy_runner.model = self.config.model
                self._agy_runner.effort = getattr(self.config, "thinking_effort", "low")
                self._agy_runner.permission_mode = getattr(self.config, "permission_mode", "auto")
                self._agy_runner.workspace_dir = ws
            return self._agy_runner
        if pref == "codex":
            _, codex_home, cmd_ov = self.config.resolve_codex_target()
            return CodexRunner(
                model=self.config.model,
                command_override=cmd_ov,
                codex_home=codex_home,
                workspace_dir=ws,
                extra_env=self._mcp_caller_env("codex"),
            )
        if pref in {"claude_cli", "opencode_cli"}:
            return GenericCLIRunner(pref, model=self.config.model, workspace_dir=ws, extra_env=self._mcp_caller_env(pref))
        return APIRunner(
            pref,
            api_key=self.config.resolve_api_key(pref),
            model=self.config.model or (self.config.ollama_model if pref == "ollama" else ""),
            ollama_url=self.config.ollama_url,
        )

    def run_terminal_command(self, shell_cmd: str, raw_prompt: str, source: str = "Text") -> HarnessResult:
        """Run a direct `!cmd` or `$ cmd` PowerShell command in the workspace with live stdout streaming."""
        t0 = time.monotonic()
        ws = (getattr(self.config, "workspace_dir", "") or "").strip()
        cwd = ws if (ws and os.path.isdir(ws)) else None
        try:
            proc = subprocess.Popen(
                ["powershell", "-NoProfile", "-Command", shell_cmd],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                cwd=cwd,
                **no_window_kwargs(),
            )
            lines: list[str] = []
            assert proc.stdout is not None
            for line in proc.stdout:
                if self._cancel_requested:
                    proc.terminate()
                    break
                lines.append(line)
                if self.on_stream:
                    self.on_stream(line)
            proc.wait(timeout=60)
            out = "".join(lines).strip() or f"(exit code {proc.returncode})"
            self._persist_turn(source, "Terminal", raw_prompt, out, [f"shell({shell_cmd[:48]})"])
            return HarnessResult(reply=out, provider="Terminal", actions=[f"shell({shell_cmd[:48]})"], elapsed_ms=round((time.monotonic() - t0) * 1000, 1))
        except Exception as exc:
            msg = f"Terminal error: {exc}"
            self._persist_turn(source, "Terminal", raw_prompt, msg, [])
            return HarnessResult(reply=msg, provider="Terminal", elapsed_ms=round((time.monotonic() - t0) * 1000, 1))

    def launch_voice(self, preset: str = "default") -> str:
        """Launch the active CLI's own native interactive voice mode directly from Veil."""
        return launch_native_cli_voice(
            self.config.provider,
            workspace_dir=getattr(self.config, "workspace_dir", ""),
            preset=preset,
            agent_name=self.config.agent_name,
        )

    def run_meet_task(self, speaker_prompt: str) -> str:
        """Execute an interviewer/meeting question or demo task natively and return a concise Gist for the translucent overlay."""
        prompt = (
            "[Meet Mode — Native Execution & Translucent Gist]\n"
            "An interviewer or speaker just asked:\n"
            f"{speaker_prompt}\n\n"
            "If they asked to show/code/demonstrate something (e.g. recursion in Python), perform it natively if helpful, "
            "then reply with a crisp, scannable **Gist** (short answer, clean code block if relevant, and 2-3 bullet points)."
        )
        res = self.run(prompt, source="Meeting")
        return res.reply

    def run(self, text: str, source: str = "Text") -> HarnessResult:
        """Execute a prompt directly through the active CLI/API harness with millisecond streaming."""
        cmd = (text or "").strip()
        if not cmd:
            return HarnessResult(reply="")
        self._cancel_requested = False
        self.state = "running"

        # Direct PowerShell/CMD terminal pass-through (`!cmd` or `$ cmd`)
        if source == "Text" and (cmd.startswith("!") or cmd.startswith("$ ")):
            shell_cmd = cmd[1:].strip()
            if shell_cmd:
                try:
                    return self.run_terminal_command(shell_cmd, raw_prompt=cmd, source=source)
                finally:
                    self.state = "idle"

        t0 = time.monotonic()
        runner = self._select_runner()
        self._active_runner = runner
        self._in_model_turn = True
        self._active_provider_id = getattr(runner, "id", "")
        self._mcp_actions_this_turn = []
        brief = self.build_three_part_brief(source=source)
        if self.on_status:
            self.on_status(f"Running ({runner.name})…")

        try:
            reply = runner.run_turn(
                cmd,
                brief=brief,
                on_stream=self.on_stream,
                on_status=self.on_status,
            )
            actions = list(self._mcp_actions_this_turn)
            self._persist_turn(source, runner.name, cmd, reply, actions)
            return HarnessResult(
                reply=reply,
                provider=runner.name,
                actions=actions,
                elapsed_ms=round((time.monotonic() - t0) * 1000, 1),
                cancelled=self._cancel_requested,
            )
        finally:
            self._in_model_turn = False
            self._active_provider_id = ""
            self._active_runner = None
            self._mcp_actions_this_turn = []
            self.state = "idle"

    def _persist_turn(self, source: str, provider: str, prompt: str, reply: str, actions: list[str]) -> None:
        self.history.append({"role": "user", "content": prompt})
        if reply:
            self.history.append({"role": "assistant", "content": reply})
        self.history = self.history[-40:]
        try:
            self.activity_store.add(source, provider, prompt, reply, actions, save_screenshot=False)
        except Exception:
            pass
        try:
            if not self.active_thread_id:
                self.active_thread_id = self.memory.new_thread(prompt[:52])
            self.memory.remember_turn(self.active_thread_id, prompt, reply)
        except Exception:
            pass
