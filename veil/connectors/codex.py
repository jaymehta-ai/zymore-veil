"""OpenAI Codex CLI (`codex`) direct pass-through connector with per-CLI permission mapping."""

from __future__ import annotations

import json
import os
import queue
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Callable

from ..config import normalize_permission_mode, resolve_cli_permission_flags
from ..win32.subprocess_util import no_window_kwargs
from .base import ProviderStatus
from .model_catalog import fetch_codex_catalog, resolve_codex_model_and_effort


def find_codex_command(command_override: str = "") -> list[str] | None:
    """Locate an installed Codex CLI executable (or user command override)."""
    override = (command_override or "").strip()
    if override:
        import shlex

        parts = shlex.split(override, posix=False)
        if parts:
            return parts
    for name in ("codex", "codex.exe", "codex.cmd"):
        found = shutil.which(name)
        if found:
            return [found]
    appdata = Path(os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming")))
    for cand in (
        appdata / "npm" / "codex.cmd",
        Path.home() / ".local" / "bin" / "codex.exe",
    ):
        if cand.is_file():
            return [str(cand)]
    return None


def login_codex_profile(codex_home: str = "", command_override: str = "") -> subprocess.Popen[str]:
    cmd = find_codex_command(command_override) or ["codex"]
    env = dict(os.environ)
    if codex_home:
        Path(codex_home).mkdir(parents=True, exist_ok=True)
        env["CODEX_HOME"] = codex_home
    return subprocess.Popen([*cmd, "login"], env=env, shell=False)


class CodexConnector:
    """Direct pass-through connector for OpenAI Codex CLI (no _codex_exec barrier loops)."""

    id = "codex"
    name = "Codex CLI"
    is_native_cli = True

    def __init__(
        self,
        model: str = "",
        permission_mode: str = "auto",
        effort: str = "low",
        workspace_dir: str = "",
        codex_home: str = "",
        command_override: str = "",
        extra_env: dict[str, str] | None = None,
        timeout_sec: float = 120.0,
    ) -> None:
        self.model = model
        self.permission_mode = normalize_permission_mode(permission_mode)
        self.effort = (effort or "low").lower().strip()
        self.workspace_dir = (workspace_dir or "").strip()
        self.codex_home = (codex_home or "").strip()
        self.command_override = (command_override or "").strip()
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
        cmd = find_codex_command(self.command_override)
        if cmd:
            return ProviderStatus(id=self.id, name=self.name, available=True, detail=f"Codex CLI ({cmd[0]})")
        return ProviderStatus(id=self.id, name=self.name, available=False, detail="Codex CLI not found on PATH.")

    def _build_env(self) -> dict[str, str]:
        env = dict(os.environ)
        env.update(self.extra_env)
        if self.codex_home:
            Path(self.codex_home).mkdir(parents=True, exist_ok=True)
            env["CODEX_HOME"] = self.codex_home
        return env

    def _build_cmd(self, prompt: str, *, resume_id: str = "", catalog: list[dict[str, Any]] | None = None) -> list[str]:
        base = find_codex_command(self.command_override)
        if not base:
            raise RuntimeError("Codex CLI is not installed on PATH.")
        perm_flags = resolve_cli_permission_flags("codex", self.permission_mode)
        cat = catalog if catalog is not None else fetch_codex_catalog(base, force_refresh=False)
        res_model, res_eff = resolve_codex_model_and_effort(self.model, self.effort, catalog=cat)
        args = [*base, "exec"]
        if resume_id:
            args.extend(["resume", resume_id])
        args.extend(["--json", *perm_flags])
        if res_model:
            args.extend(["-m", res_model])
        if res_eff:
            args.extend(["--effort", res_eff])
        self.last_flags = list(args[len(base) + 1 :])
        args.append(prompt)
        return args

    def warmup(self, resume_id: str = "") -> None:
        # Codex exec runs per-turn with native `resume <id>` session continuity.
        if resume_id:
            self.last_session_id = resume_id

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
        sid = (resume_id or self.last_session_id).strip()
        cmd = self._build_cmd(prompt, resume_id=sid)
        cwd_arg = self.workspace_dir if (self.workspace_dir and os.path.isdir(self.workspace_dir)) else None
        eff_turn_id = turn_id or self._active_turn_id
        eff_turn_cb = on_turn_event or self.on_turn_event

        def _emit_te(evt: dict[str, Any]) -> None:
            if eff_turn_cb is None:
                return
            try:
                eff_turn_cb(evt)
            except Exception:
                pass

        t0 = time.monotonic()
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            cwd=cwd_arg,
            env=self._build_env(),
            **no_window_kwargs(),
        )
        self._proc = proc
        spawn_ms = round((time.monotonic() - t0) * 1000.0, 1)
        stdout_lines: queue.Queue[str | None] = queue.Queue()
        stderr_parts: list[str] = []

        def _read_stdout() -> None:
            try:
                if proc.stdout is not None:
                    for line in proc.stdout:
                        stdout_lines.put(line)
            finally:
                stdout_lines.put(None)

        def _read_stderr() -> None:
            if proc.stderr is not None:
                stderr_parts.append(proc.stderr.read())

        stdout_thread = threading.Thread(target=_read_stdout, daemon=True, name="codex-stdout")
        stderr_thread = threading.Thread(target=_read_stderr, daemon=True, name="codex-stderr")
        stdout_thread.start()
        stderr_thread.start()
        replies: list[str] = []
        thinking_parts: list[str] = []
        plain_output: list[str] = []

        def _consume_line(line: str) -> None:
            s = line.strip()
            if not s:
                return
            try:
                ev = json.loads(s)
            except json.JSONDecodeError:
                # Preserve plain-text compatibility, but never pass structured
                # Codex tool or image events through as assistant prose.
                plain_output.append(s)
                return
            if not isinstance(ev, dict):
                return
            if ev.get("thread_id"):
                self.last_session_id = str(ev["thread_id"])
            item = ev.get("item")
            if isinstance(item, dict):
                itype = str(item.get("type") or "").lower()
                if itype == "reasoning" and item.get("text"):
                    tchunk = str(item["text"])
                    thinking_parts.append(tchunk)
                    _emit_te({"event": "thinking_delta", "turn_id": eff_turn_id, "text": tchunk})
                elif itype == "agent_message" and item.get("text"):
                    chunk = str(item["text"])
                    prefix = "\n" if replies else ""
                    replies.append(chunk)
                    _emit_te({"event": "text_delta", "turn_id": eff_turn_id, "text": prefix + chunk})
            elif isinstance(ev.get("message"), str) and ev.get("type") == "result":
                chunk = ev["message"]
                prefix = "\n" if replies else ""
                replies.append(chunk)
                _emit_te({"event": "text_delta", "turn_id": eff_turn_id, "text": prefix + chunk})

        try:
            deadline = time.monotonic() + float(timeout or self.timeout_sec)
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError
                try:
                    line = stdout_lines.get(timeout=remaining)
                except queue.Empty as exc:
                    raise TimeoutError from exc
                if line is None:
                    break
                _consume_line(line)
            proc.wait(timeout=max(0.1, deadline - time.monotonic()))
            stdout_thread.join(timeout=0.2)
            stderr_thread.join(timeout=0.2)
        except (TimeoutError, subprocess.TimeoutExpired) as exc:
            if proc.poll() is None:
                proc.kill()
            proc.wait()
            stdout_thread.join(timeout=1.0)
            stderr_thread.join(timeout=1.0)
            raise TimeoutError(f"Codex CLI timed out after {int(timeout or self.timeout_sec)}s") from exc
        finally:
            self._proc = None

        total_ms = round((time.monotonic() - t0) * 1000.0, 1)
        if proc.returncode != 0:
            err_detail = "".join(stderr_parts) or "\n".join(plain_output)
            raise RuntimeError(
                f"Codex CLI exited with {proc.returncode}: {err_detail.strip()[:300]}"
            )

        thinking_text = "\n".join(thinking_parts).strip()
        if thinking_text:
            _emit_te(
                {
                    "event": "thinking_done",
                    "turn_id": eff_turn_id,
                    "duration_ms": 0.0,
                    "tokens": len(thinking_text.split()),
                }
            )

        final_reply = "\n".join(replies).strip() or "\n".join(plain_output).strip()
        if final_reply and not replies:
            _emit_te({"event": "text_delta", "turn_id": eff_turn_id, "text": final_reply})

        self._primed = True
        self.last_timing = {
            "spawn_ms": spawn_ms,
            "first_token_ms": total_ms,
            "tool_call_ms": 0.0,
            "total_ms": total_ms,
            "conversation_id": self.last_session_id,
            "thinking_text": thinking_text,
            "thinking_ms": 0.0,
            "steps": [],
            "file_changes": [],
        }
        return final_reply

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
