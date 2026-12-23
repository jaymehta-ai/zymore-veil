"""Hidden Windows ConPTY voice runner (`pywinpty`) for zero-window native CLI live voice (`agy`, `codex`).

- Spawns zero visible console windows (no taskbar icon, no screen-share leak).
- Pre-warms silently at the CLI prompt on startup (no hot mic until the user clicks Live).
- Switches into `/voice live` (agy) or `/voice` (codex), strips ANSI, surfaces compact status &
  approval prompts, triggers an opening spoken greeting, and shuts down with zero orphaned processes.
"""

from __future__ import annotations

import collections
import os
import re
import subprocess
import threading
import time
from typing import Any, Callable

from ..win32.subprocess_util import no_window_kwargs

_ANSI_RE = re.compile(
    r"\x1b(?:\][^\x07\x1b]*(?:\x07|\x1b\\)|\[[0-?]*[ -/]*[@-~]|[@-Z\\-_])"
)
_PROMPT_READY_RE = re.compile(
    r"(?:\?\s*for\s*shortcuts|accept-edits|auto\s*mode|plan\s*mode|codex>|>\s*$)",
    flags=re.IGNORECASE,
)
_VOICE_CONNECTED_RE = re.compile(
    r"(?:voice\s+(?:live|mode|session|connected|active|started|ready)|listening|duplex\s+on|connected\s+to\s+voice)",
    flags=re.IGNORECASE,
)
_VOICE_ERROR_RE = re.compile(
    r"(?:/logout|not\s+authenticated|auth(?:entication)?\s+(?:error|failed|required)|voice\s+(?:not\s+supported|unavailable|failed|error)|permission\s+denied)",
    flags=re.IGNORECASE,
)
_APPROVAL_RE = re.compile(
    r"(?:approve\?|allow\s+this|confirm\s+action|\[y/n\]|\(y/n\)|press\s+y\s+to\s+allow)",
    flags=re.IGNORECASE,
)


def strip_ansi(text: str) -> str:
    """Remove ANSI/VT100 terminal escape codes and control noise."""
    cleaned = _ANSI_RE.sub("", text or "")
    cleaned = cleaned.replace("\r\n", "\n").replace("\r", "\n")
    return "".join(ch for ch in cleaned if ch == "\n" or ord(ch) >= 32)


def _kill_pid_tree(pid: int) -> None:
    if not pid or pid <= 0:
        return
    try:
        subprocess.run(
            ["taskkill", "/T", "/F", "/PID", str(pid)],
            capture_output=True,
            timeout=4.0,
            **no_window_kwargs(),
        )
    except Exception:
        pass


class HiddenConPTYVoice:
    """Manages a single hidden ConPTY native CLI voice session (`agy` or `codex`)."""

    def __init__(
        self,
        on_status: Callable[[str], None] | None = None,
        on_approval: Callable[[str], bool] | None = None,
        on_transcript: Callable[[str, str], None] | None = None,
    ) -> None:
        self.on_status = on_status
        self.on_approval = on_approval
        self.on_transcript = on_transcript
        self._pty: Any = None
        self._pid: int = 0
        self._lock = threading.RLock()
        self._stop_reader = threading.Event()
        self._reader_thread: threading.Thread | None = None
        self._ready_evt = threading.Event()
        self._voice_connected_evt = threading.Event()
        self._voice_error: str = ""
        self._lines: collections.deque[str] = collections.deque(maxlen=120)
        self._signature: tuple[Any, ...] = ()
        self._provider: str = ""
        self._live_active = False
        self._approval_pending = False
        self.last_handshake_ms: float = 0.0

    @property
    def is_running(self) -> bool:
        with self._lock:
            return self._pty is not None and bool(getattr(self._pty, "isalive", lambda: False)())

    @property
    def is_live(self) -> bool:
        return self._live_active and self.is_running

    @property
    def is_warm(self) -> bool:
        return self.is_running and self._ready_evt.is_set()

    def recent_lines(self, limit: int = 12) -> list[str]:
        return list(self._lines)[-limit:]

    def _emit_status(self, msg: str) -> None:
        if self.on_status and msg:
            try:
                self.on_status(msg)
            except Exception:
                pass

    def prewarm(self, provider: str, argv: list[str], cwd: str = "") -> bool:
        """Spawn the CLI silently in a hidden ConPTY and park at the prompt (zero hot mic)."""
        if not argv:
            return False
        work_dir = cwd if (cwd and os.path.isdir(cwd)) else os.getcwd()
        sig = (provider, tuple(argv), work_dir)
        with self._lock:
            if self.is_running and self._signature == sig:
                return True
            self.close()
            try:
                from winpty import PtyProcess
            except Exception as exc:
                self._voice_error = f"pywinpty unavailable: {exc}"
                return False

            self._lines.clear()
            self._ready_evt.clear()
            self._voice_connected_evt.clear()
            self._voice_error = ""
            self._live_active = False
            self._provider = provider
            self._signature = sig
            self._stop_reader.clear()

            try:
                self._pty = PtyProcess.spawn(argv, cwd=work_dir, dimensions=(30, 120))
                self._pid = int(getattr(self._pty, "pid", 0) or 0)
            except Exception as exc:
                self._pty = None
                self._pid = 0
                self._voice_error = f"Hidden ConPTY spawn failed: {exc}"
                return False

            self._reader_thread = threading.Thread(target=self._read_loop, daemon=True, name="veil-conpty-voice")
            self._reader_thread.start()
            return True

    def _read_loop(self) -> None:
        buf = ""
        while not self._stop_reader.is_set():
            pty = self._pty
            if pty is None:
                break
            try:
                chunk = pty.read(2048)
            except EOFError:
                break
            except Exception:
                if not getattr(pty, "isalive", lambda: False)():
                    break
                time.sleep(0.05)
                continue

            if not chunk:
                time.sleep(0.03)
                continue

            clean = strip_ansi(chunk)
            buf += clean
            while "\n" in buf:
                line, buf = buf.split("\n", 1)
                self._handle_line(line.strip())
            if buf.strip():
                self._handle_line(buf.strip(), partial=True)

        self._live_active = False

    def _handle_line(self, line: str, *, partial: bool = False) -> None:
        if not line:
            return
        if not partial:
            self._lines.append(line)

        if not self._ready_evt.is_set() and _PROMPT_READY_RE.search(line):
            self._ready_evt.set()

        if self._live_active:
            if _VOICE_ERROR_RE.search(line):
                self._voice_error = line[:160]
                self._emit_status(f"Voice error: {line[:120]}")
            elif _VOICE_CONNECTED_RE.search(line):
                if not self._voice_connected_evt.is_set():
                    self._voice_connected_evt.set()
                low = line.lower()
                if "speaking" in low:
                    self._emit_status("Speaking…")
                elif "listening" in low:
                    self._emit_status("Listening…")
                else:
                    self._emit_status("Live voice connected.")

        if self._live_active and self.on_approval and not self._approval_pending and _APPROVAL_RE.search(line):
            self._approval_pending = True
            threading.Thread(target=self._resolve_approval, args=(line,), daemon=True).start()

        # Mirror clean spoken/CLI conversation turns back to Veil Workspace chat
        if self._live_active and not partial and self.on_transcript:
            low = line.lower()
            if line.startswith(("You:", "User:", "> ")):
                body = line.split(":", 1)[1].strip() if ":" in line else line[2:].strip()
                if body and not body.startswith("/"):
                    try:
                        self.on_transcript("user", body)
                    except Exception:
                        pass
            elif (
                len(line) >= 3
                and not line.startswith(("/", "─", "━", "?", "┌", "└", "│"))
                and not _PROMPT_READY_RE.search(line)
                and not _VOICE_CONNECTED_RE.search(line)
                and not low.startswith(("introducing ", "esc to dismiss", "accept-edits mode"))
            ):
                try:
                    self.on_transcript("assistant", line)
                except Exception:
                    pass

    def _resolve_approval(self, prompt_line: str) -> None:
        try:
            approved = bool(self.on_approval(prompt_line)) if self.on_approval else False
            self._write("y\r" if approved else "n\r")
        finally:
            self._approval_pending = False

    def _write(self, data: str) -> bool:
        with self._lock:
            if not self.is_running or self._pty is None:
                return False
            try:
                self._pty.write(data)
                return True
            except Exception:
                return False

    def start_live_voice(
        self,
        provider: str,
        argv: list[str],
        cwd: str = "",
        *,
        user_name: str = "",
        voice: str = "",
        ready_timeout: float = 10.0,
        handshake_timeout: float = 8.0,
    ) -> dict[str, Any]:
        """Switch the warm hidden ConPTY into live voice mode and trigger the opening greeting."""
        t0 = time.monotonic()
        if not self.prewarm(provider, argv, cwd=cwd):
            return {"ok": False, "error": self._voice_error or "Could not start hidden ConPTY."}

        self._emit_status("Connecting live voice…")
        # Wait for CLI prompt if still booting
        if not self._ready_evt.is_set():
            self._ready_evt.wait(timeout=max(1.0, float(ready_timeout)))

        self._voice_connected_evt.clear()
        self._voice_error = ""
        self._live_active = True

        # Dismiss any startup banner (e.g. "esc to dismiss" in agy 1.6.2) before sending /voice
        clean_voice = (voice or "").strip()
        if provider == "antigravity":
            self._write("\x1b")
            time.sleep(0.15)
            if clean_voice:
                self._write(f"/voice {clean_voice}\r")
                time.sleep(0.2)
            self._write("/voice live\r")
        elif provider == "codex":
            self._write("/voice\r")
        else:
            self._live_active = False
            return {"ok": False, "error": f"Provider '{provider}' has no native ConPTY voice mode."}

        connected = self._voice_connected_evt.wait(timeout=max(1.0, float(handshake_timeout)))
        self.last_handshake_ms = round((time.monotonic() - t0) * 1000.0, 1)

        if self._voice_error:
            self._live_active = False
            return {
                "ok": False,
                "error": self._voice_error,
                "handshake_ms": self.last_handshake_ms,
                "recent": self.recent_lines(8),
            }

        # Keep live voice completely natural — no forced greeting prompt.
        # Optionally pass only user name / personal context if configured, without asking it to speak first.
        self._emit_status("Listening…")
        return {
            "ok": True,
            "connected_signal": connected,
            "handshake_ms": self.last_handshake_ms,
            "recent": self.recent_lines(8),
        }

    def stop_live_voice(self, *, close_process: bool = False) -> None:
        """Stop live voice cleanly (`/voice stop`) and re-park or terminate with zero orphans."""
        if self.is_running and self._live_active:
            try:
                if self._provider == "antigravity":
                    self._write("/voice stop\r")
                elif self._provider == "codex":
                    self._write("\x1b")
                time.sleep(0.2)
            except Exception:
                pass
        self._live_active = False
        self._voice_connected_evt.clear()
        if close_process:
            self.close()
        self._emit_status("Voice stopped.")

    def reconfigure(self, provider: str, argv: list[str], cwd: str = "") -> None:
        """Silently re-warm the hidden ConPTY when model, effort, permission, or workspace changes."""
        work_dir = cwd if (cwd and os.path.isdir(cwd)) else os.getcwd()
        sig = (provider, tuple(argv), work_dir)
        if self.is_running and self._signature == sig:
            return
        was_live = self._live_active
        self.stop_live_voice(close_process=True)
        self.prewarm(provider, argv, cwd=work_dir)
        if was_live:
            self._emit_status("Voice session refreshed with updated model/effort.")

    def close(self) -> None:
        """Terminate the hidden ConPTY and its child tree cleanly so zero orphans remain."""
        with self._lock:
            self._stop_reader.set()
            self._live_active = False
            self._ready_evt.clear()
            self._voice_connected_evt.clear()
            pty = self._pty
            pid = self._pid
            self._pty = None
            self._pid = 0
            if pty is not None:
                try:
                    pty.close(force=True)
                except Exception:
                    try:
                        pty.terminate()
                    except Exception:
                        pass
            if pid > 0:
                _kill_pid_tree(pid)
