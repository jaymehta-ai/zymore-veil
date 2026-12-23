"""Google Antigravity (`agy`) direct pass-through connector with warm persistent stream-json session."""

from __future__ import annotations

import collections
import json
import os
import queue
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Callable

from ..config import normalize_permission_mode, resolve_cli_permission_flags
from ..win32.subprocess_util import no_window_kwargs
from .base import ProviderStatus

_AGY_MODELS_CACHE: tuple[float, list[dict[str, Any]]] = (0.0, [])
_EFFORT_SUFFIX_RE = re.compile(r"-(?:none|low|medium|high|xhigh|max)$", flags=re.IGNORECASE)


def find_agy_cli() -> str | None:
    for name in ("agy", "agy.exe", "agy.cmd"):
        found = shutil.which(name)
        if found:
            return found
    local_app = Path(os.environ.get("LOCALAPPDATA", ""))
    for cand in (
        local_app / "agy" / "bin" / "agy.exe",
        local_app / "agy" / "bin" / "agy.cmd",
        local_app / "Programs" / "antigravity" / "agy.exe",
        Path.home() / ".local" / "bin" / "agy.exe",
    ):
        if cand.is_file():
            return str(cand)
    return None


def list_agy_models(force_refresh: bool = False, timeout: float = 8.0) -> list[dict[str, Any]]:
    """Query `agy models` directly so Veil never invents unsupported Antigravity model IDs."""
    global _AGY_MODELS_CACHE
    now = time.monotonic()
    if not force_refresh and _AGY_MODELS_CACHE[1] and (now - _AGY_MODELS_CACHE[0]) < 60.0:
        return list(_AGY_MODELS_CACHE[1])

    cli = find_agy_cli()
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
        raw = (proc.stdout or "") + "\n" + (proc.stderr or "")
    except Exception:
        return list(_AGY_MODELS_CACHE[1])

    found: list[dict[str, Any]] = []
    seen: set[str] = set()
    for line in raw.splitlines():
        s = line.strip()
        if not s or "\t" not in s:
            continue
        model_id, label = s.split("\t", 1)
        model_id, label = model_id.strip(), label.strip()
        if not model_id or model_id in seen or "fetching" in model_id.lower():
            continue
        seen.add(model_id)
        has_baked_effort = bool(_EFFORT_SUFFIX_RE.search(model_id))
        found.append(
            {
                "provider": "antigravity",
                "model": model_id,
                "title": label or model_id,
                "sub": "agy CLI (effort built into model)" if has_baked_effort else "agy CLI",
                "available": True,
                "supports_effort": not has_baked_effort,
            }
        )
    if found:
        _AGY_MODELS_CACHE = (now, found)
    return found


class _PersistentAgySession:
    """Long-lived `agy --input-format stream-json --output-format stream-json` worker.

    Verified against `agy 1.6.2`:
    - Never mixes `-p` with `--input-format stream-json`.
    - Sends `{"event": "user", "message": {"role": "user", "content": "..."}}`.
    - Parses `{"event": "init" | "step_update" | "result"}`.
    - Captures live stderr so startup/MCP/permission errors fail loudly instead of hanging.
    """

    def __init__(
        self,
        cli_path: str,
        extra_flags: list[str],
        *,
        extra_env: dict[str, str] | None = None,
        workspace_dir: str = "",
        resume_id: str = "",
        print_timeout_sec: int = 90,
    ) -> None:
        self.cli_path = cli_path
        self.extra_flags = list(extra_flags)
        self.extra_env = dict(extra_env or {})
        self.workspace_dir = (workspace_dir or "").strip()
        self.resume_id = (resume_id or "").strip()
        self.print_timeout_sec = max(15, int(print_timeout_sec))
        self.signature = (
            cli_path,
            tuple(extra_flags),
            tuple(sorted(self.extra_env.items())),
            self.workspace_dir,
            self.resume_id,
        )
        self.primed = False
        self.conversation_id: str = self.resume_id
        self._proc: subprocess.Popen[str] | None = None
        self._lines: queue.Queue[str | None] = queue.Queue()
        self._stderr_tail: collections.deque[str] = collections.deque(maxlen=40)
        self._lock = threading.Lock()
        self.last_spawn_ms: float = 0.0

    def _ensure_started(self) -> tuple[subprocess.Popen[str], float]:
        if (
            self._proc is not None
            and self._proc.poll() is None
            and self._proc.stdin is not None
            and getattr(self._proc.stdin, "closed", False) is not True
        ):
            return self._proc, 0.0
        self.close()
        self._lines = queue.Queue()
        self._stderr_tail.clear()
        self.primed = False
        cmd = [
            self.cli_path,
            "--input-format",
            "stream-json",
            "--output-format",
            "stream-json",
            "--print-timeout",
            f"{self.print_timeout_sec}s",
            *self.extra_flags,
        ]
        if self.resume_id:
            cmd.extend(["--resume", self.resume_id])
        cwd_arg = self.workspace_dir if (self.workspace_dir and os.path.isdir(self.workspace_dir)) else None
        t0 = time.monotonic()
        self._proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            cwd=cwd_arg,
            env=({**os.environ, **self.extra_env} if self.extra_env else None),
            **no_window_kwargs(),
        )
        spawn_ms = round((time.monotonic() - t0) * 1000.0, 1)
        self.last_spawn_ms = spawn_ms
        self._spawn_t0 = t0
        self._got_init = False
        proc = self._proc

        def _read_stdout() -> None:
            try:
                assert proc.stdout is not None
                for line in proc.stdout:
                    self._lines.put(line)
            finally:
                self._lines.put(None)

        def _read_stderr() -> None:
            try:
                if proc.stderr is not None:
                    for line in proc.stderr:
                        s = line.strip()
                        if s:
                            self._stderr_tail.append(s)
            except Exception:
                pass

        threading.Thread(target=_read_stdout, daemon=True, name="agy-stdout").start()
        threading.Thread(target=_read_stderr, daemon=True, name="agy-stderr").start()
        return self._proc, spawn_ms

    def stderr_summary(self) -> str:
        return " | ".join(list(self._stderr_tail)[-6:])

    def send_turn(
        self,
        prompt_text: str,
        *,
        timeout: float = 95.0,
        on_event: Callable[[str], None] | None = None,
    ) -> tuple[str, dict[str, Any]]:
        """Send one user turn over stdin and wait cleanly for its `result` event."""
        with self._lock:
            proc, spawn_ms = self._ensure_started()
            assert proc.stdin is not None
            t0 = time.monotonic()
            first_token_ms: float | None = None
            tool_call_ms = 0.0
            active_tool_started: float | None = None

            payload = json.dumps(
                {"event": "user", "message": {"role": "user", "content": prompt_text}},
                ensure_ascii=False,
            )
            try:
                proc.stdin.write(payload + "\n")
                proc.stdin.flush()
            except OSError as exc:
                err_tail = self.stderr_summary()
                self.close()
                raise RuntimeError(f"agy stdin write failed: {exc}" + (f" ({err_tail})" if err_tail else "")) from exc

            deadline = time.monotonic() + max(0.05, float(timeout))
            text_chunks: list[str] = []

            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    err_tail = self.stderr_summary()
                    self.close()
                    raise TimeoutError(
                        f"agy turn timed out after {int(timeout)}s" + (f" | stderr: {err_tail}" if err_tail else "")
                    )
                try:
                    raw_line = self._lines.get(timeout=min(remaining, 0.5))
                except queue.Empty:
                    if proc.poll() is not None:
                        err_tail = self.stderr_summary()
                        self.close()
                        raise RuntimeError(
                            f"agy exited unexpectedly (code={proc.returncode})"
                            + (f" | stderr: {err_tail}" if err_tail else "")
                        )
                    continue

                if raw_line is None:
                    err_tail = self.stderr_summary()
                    rc = proc.poll()
                    self.close()
                    if text_chunks:
                        break
                    raise RuntimeError(
                        f"agy stream closed before result (code={rc})" + (f" | stderr: {err_tail}" if err_tail else "")
                    )

                s = raw_line.strip()
                if not s:
                    continue
                try:
                    ev = json.loads(s)
                except json.JSONDecodeError:
                    continue
                if not isinstance(ev, dict):
                    continue

                ev_name = str(ev.get("event") or "").lower()
                if ev_name == "init":
                    cid = str(ev.get("conversation_id") or "").strip()
                    if cid:
                        self.conversation_id = cid
                    if not getattr(self, "_got_init", False) and hasattr(self, "_spawn_t0"):
                        spawn_ms = round((time.monotonic() - self._spawn_t0) * 1000.0, 1)
                        self.last_spawn_ms = spawn_ms
                        self._got_init = True
                    continue

                if ev_name == "step_update":
                    upd = ev.get("step_update") or {}
                    stype = str(upd.get("step_type") or "").lower()
                    state = str(upd.get("state") or "").upper()
                    delta = str(upd.get("text_delta") or "")
                    if "tool" in stype or "mcp" in stype:
                        if state == "ACTIVE" and active_tool_started is None:
                            active_tool_started = time.monotonic()
                            if on_event:
                                on_event(f"Antigravity: running {stype}…")
                        elif state == "DONE" and active_tool_started is not None:
                            tool_call_ms += (time.monotonic() - active_tool_started) * 1000.0
                            active_tool_started = None
                    if delta:
                        if first_token_ms is None:
                            first_token_ms = round((time.monotonic() - t0) * 1000.0, 1)
                        text_chunks.append(delta)
                        if on_event:
                            first_ln = delta.strip().splitlines()[0][:80] if delta.strip() else ""
                            if first_ln:
                                on_event(f"Antigravity: {first_ln}")
                    continue

                if ev_name == "result":
                    if active_tool_started is not None:
                        tool_call_ms += (time.monotonic() - active_tool_started) * 1000.0
                        active_tool_started = None
                    res = ev.get("result") or {}
                    cid = str(res.get("conversation_id") or ev.get("conversation_id") or "").strip()
                    if cid:
                        self.conversation_id = cid
                    status = str(res.get("status") or "").upper()
                    if status == "ERROR" or res.get("error"):
                        err_msg = str(res.get("error") or "agy returned ERROR")
                        err_tail = self.stderr_summary()
                        raise RuntimeError(err_msg + (f" | stderr: {err_tail}" if err_tail else ""))
                    reply = str(res.get("response") or "").strip() or "".join(text_chunks).strip()
                    total_ms = round((time.monotonic() - t0) * 1000.0, 1)
                    if first_token_ms is None:
                        first_token_ms = total_ms
                    self.primed = True
                    return reply, {
                        "spawn_ms": spawn_ms,
                        "first_token_ms": first_token_ms,
                        "tool_call_ms": round(tool_call_ms, 1),
                        "total_ms": total_ms,
                        "conversation_id": self.conversation_id,
                    }

            total_ms = round((time.monotonic() - t0) * 1000.0, 1)
            return "".join(text_chunks).strip(), {
                "spawn_ms": spawn_ms,
                "first_token_ms": first_token_ms or total_ms,
                "tool_call_ms": round(tool_call_ms, 1),
                "total_ms": total_ms,
                "conversation_id": self.conversation_id,
            }

    def close(self) -> None:
        proc = self._proc
        self._proc = None
        if proc is not None and proc.poll() is None:
            try:
                if proc.stdin:
                    proc.stdin.close()
            except OSError:
                pass
            try:
                proc.terminate()
                proc.wait(timeout=2.0)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass


class AntigravityConnector:
    """Direct pass-through connector for Google Antigravity (`agy`) CLI."""

    id = "antigravity"
    name = "Google Antigravity"
    is_native_cli = True

    def __init__(
        self,
        model: str = "",
        permission_mode: str = "auto",
        effort: str = "medium",
        workspace_dir: str = "",
        extra_env: dict[str, str] | None = None,
        timeout_sec: float = 95.0,
    ) -> None:
        self.model = model
        self.permission_mode = normalize_permission_mode(permission_mode)
        self.effort = (effort or "medium").lower().strip()
        self.workspace_dir = (workspace_dir or "").strip()
        self.extra_env = dict(extra_env or {})
        self.timeout_sec = max(15.0, float(timeout_sec))
        self._stream_session: _PersistentAgySession | None = None
        self._auto_mode_rejected = False
        self.on_progress: Callable[[str], None] | None = None
        self.last_notice: str = ""
        self.last_flags: list[str] = []
        self.last_timing: dict[str, Any] = {}
        self.last_session_id: str = ""

    def status(self) -> ProviderStatus:
        cli = find_agy_cli()
        if cli:
            return ProviderStatus(id=self.id, name=self.name, available=True, detail=f"agy CLI ({cli})")
        return ProviderStatus(id=self.id, name=self.name, available=False, detail="agy CLI not found on PATH.")

    def _build_flags(self, *, force_accept_edits: bool = False) -> list[str]:
        flags: list[str] = []
        model_arg = (self.model or "").strip()
        effort_map = {"low": "low", "medium": "medium", "high": "high", "extra_high": "xhigh", "xhigh": "xhigh"}
        cli_effort = effort_map.get(self.effort, "medium")

        if model_arg:
            flags.extend(["--model", model_arg])
            if not _EFFORT_SUFFIX_RE.search(model_arg):
                flags.extend(["--effort", cli_effort])
        else:
            flags.extend(["--effort", cli_effort])

        if force_accept_edits or (self.permission_mode == "auto" and self._auto_mode_rejected):
            flags.extend(["--mode", "accept-edits"])
        else:
            flags.extend(resolve_cli_permission_flags("antigravity", self.permission_mode))
        return flags

    def warmup(self, resume_id: str = "") -> None:
        cli = find_agy_cli()
        if not cli:
            return
        try:
            flags = self._build_flags()
            sig = (cli, tuple(flags), tuple(sorted(self.extra_env.items())), self.workspace_dir, resume_id)
            if self._stream_session is None or self._stream_session.signature != sig:
                if self._stream_session is not None:
                    self._stream_session.close()
                self._stream_session = _PersistentAgySession(
                    cli,
                    flags,
                    extra_env=self.extra_env,
                    workspace_dir=self.workspace_dir,
                    resume_id=resume_id,
                    print_timeout_sec=int(self.timeout_sec),
                )
            self._stream_session._ensure_started()
        except Exception:
            pass

    def send_message(self, prompt: str, *, resume_id: str = "", timeout: float | None = None) -> str:
        """Transparent pass-through to the warm persistent `agy` stream-json session."""
        cli = find_agy_cli()
        if not cli:
            raise RuntimeError("agy CLI is not installed on PATH.")

        eff_timeout = float(timeout or self.timeout_sec)
        for attempt in range(2):
            flags = self._build_flags(force_accept_edits=(attempt == 1))
            self.last_flags = list(flags)
            base_sig = (cli, tuple(flags), tuple(sorted(self.extra_env.items())), self.workspace_dir)
            reuse_existing = (
                self._stream_session is not None
                and self._stream_session._proc is not None
                and self._stream_session._proc.poll() is None
                and self._stream_session.signature[:4] == base_sig
                and (not resume_id or self._stream_session.conversation_id == resume_id)
            )
            if not reuse_existing:
                if self._stream_session is not None:
                    self._stream_session.close()
                self._stream_session = _PersistentAgySession(
                    cli,
                    flags,
                    extra_env=self.extra_env,
                    workspace_dir=self.workspace_dir,
                    resume_id=resume_id,
                    print_timeout_sec=int(eff_timeout),
                )
            try:
                reply, timing = self._stream_session.send_turn(
                    prompt,
                    timeout=eff_timeout,
                    on_event=self.on_progress,
                )
                self.last_timing = timing
                self.last_session_id = str(timing.get("conversation_id") or self._stream_session.conversation_id)
                return reply
            except RuntimeError as exc:
                msg = str(exc).lower()
                # Graceful fallback if Workspace/Enterprise account rejects `--mode auto`
                if (
                    attempt == 0
                    and self.permission_mode == "auto"
                    and ("auto" in msg and ("workspace" in msg or "enterprise" in msg or "mode" in msg or "not supported" in msg))
                ):
                    self._auto_mode_rejected = True
                    self.last_notice = "Account rejected --mode auto; fell back to --mode accept-edits."
                    if self._stream_session is not None:
                        self._stream_session.close()
                        self._stream_session = None
                    continue
                raise
        raise RuntimeError("agy CLI failed to complete turn.")

    def is_primed(self) -> bool:
        return bool(self._stream_session is not None and self._stream_session.primed)

    def interrupt(self) -> None:
        if self._stream_session is not None:
            self._stream_session.close()
            self._stream_session = None

    def reset_session(self) -> None:
        self.interrupt()
        self.last_session_id = ""

    def close(self) -> None:
        self.reset_session()
