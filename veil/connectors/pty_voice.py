"""Hidden Windows ConPTY voice runner (`pywinpty` + `pyte` VT100 emulator) for zero-window native CLI live voice.

- Spawns zero visible console windows (no taskbar icon, no screen-share leak).
- Pre-warms silently at the CLI prompt on startup (no hot mic until the user clicks Live).
- Feeds raw ConPTY output through `pyte.Screen(120, 40)` + `pyte.Stream(screen)` so cursor
  positioning, `\\r` overwrites, and split ANSI escape sequences resolve cleanly into real screen lines.
- Strips all TUI chrome (braille spinners, live footer, key hints, rules, banners, stop notices).
- Routes thoughts strictly to `thinking_delta`/`thinking_done` and clean assistant prose to
  `text_delta`, deduplicating repaints and emitting ONE finalized assistant turn per reply.
"""

from __future__ import annotations

import collections
import os
import re
import subprocess
import threading
import time
from typing import Any, Callable

import pyte

from ..win32.subprocess_util import no_window_kwargs

_ANSI_RE = re.compile(
    r"\x1b(?:\][^\x07\x1b]*(?:\x07|\x1b\\)|\[[0-?]*[ -/]*[@-~]|[@-Z\\-_])"
)
# Catches orphaned CSI fragments when an escape byte is clipped across ConPTY packets (e.g. "[38;2;122;162;247m")
_ORPHAN_CSI_RE = re.compile(r"\[(?:\??\d+(?:;\d+)*)[mKHJhlsu]")

_BRAILLE_SPINNER_RE = re.compile(r"[⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏⡿⣟⣯⣷⣾⣽⣻⢿]")
_RULE_LINE_RE = re.compile(r"^[\s─━═\-┌┐└┘├┤┬┴┼│┃╭╮╰╯•·]+$")
_PROMPT_ONLY_RE = re.compile(r"^(?:>|›|»|codex>|agy>)\s*$", flags=re.IGNORECASE)

_PROMPT_READY_RE = re.compile(
    r"(?:\?\s*for\s*shortcuts|accept-edits|auto\s*mode|plan\s*mode|codex>|>\s*$)",
    flags=re.IGNORECASE,
)
_VOICE_CONNECTED_RE = re.compile(
    r"(?:voice\s+(?:live|mode|session|connected|active|started|ready)|listening|duplex\s+on|connected\s+to\s+voice|●\s*live\b)",
    flags=re.IGNORECASE,
)
_VOICE_STOPPED_RE = re.compile(
    r"(?:⎿\s*🎤\s*stopped\s+voice\s+chat|stopped\s+voice\s+chat|voice\s+session\s+ended|disconnected\s+from\s+voice)",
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

# TUI chrome patterns that must NEVER leak into thinking or assistant messages
_TUI_CHROME_RE = re.compile(
    r"(?:"
    r"generating(?:\.\.\.|…)"
    r"|●\s*live\b"
    r"|\bf6\s+mute\b"
    r"|\bf7\s+hang\s+up\b"
    r"|\besc\s+hang\s+up\b"
    r"|\besc\s+to\s+(?:cancel|dismiss)\b"
    r"|\bctx\s+\d+%"
    r"|↑/↓\s*navigate"
    r"|\benter\s+select\b"
    r"|\btab\s+complete\b"
    r"|[↓↑]\s*\d+\s+more\b"
    r"|⎿\s*🎤\s*stopped\s+voice\s+chat"
    r"|stopped\s+voice\s+chat"
    r"|\?\s*for\s*shortcuts"
    r"|accept-edits\s+mode"
    r"|auto\s+mode"
    r"|plan\s+mode"
    r"|introducing\s+antigravity"
    r"|welcome\s+to\s+(?:antigravity|codex)"
    r"|type\s+/help"
    r"|/voice\s+(?:live|stop)"
    r")",
    flags=re.IGNORECASE,
)

# Thinking header / indicator lines
_THOUGHT_FOR_RE = re.compile(
    r"^[▸▾▶▼•]?\s*thought\s+for\s+([\d.]+)\s*(ms|s|m)?(?:\s*[:·—-]\s*(.*))?$",
    flags=re.IGNORECASE,
)
_THINKING_HDR_RE = re.compile(
    r"^[▸▾▶▼•]?\s*thinking(?:\.\.\.|…|\s*·\s*[\d.]+\s*(?:ms|s)?)?(?:\s*[:·—-]\s*(.*))?$",
    flags=re.IGNORECASE,
)
_THOUGHT_PREFIX_RE = re.compile(r"^(?:thought|thinking|reasoning)\s*:\s*(.+)$", flags=re.IGNORECASE)
_USER_PREFIX_RE = re.compile(r"^(?:You|User)\s*:\s*(.+)$")


def strip_ansi(text: str) -> str:
    """Remove ANSI/VT100 terminal escape codes, orphaned CSI fragments, and control noise."""
    cleaned = _ANSI_RE.sub("", text or "")
    cleaned = _ORPHAN_CSI_RE.sub("", cleaned)
    cleaned = cleaned.replace("\r\n", "\n").replace("\r", "\n")
    return "".join(ch for ch in cleaned if ch == "\n" or ord(ch) >= 32)


def is_tui_chrome(line: str) -> bool:
    """Return True if a resolved screen line is TUI chrome (spinner, footer, banner, rule, key hint)."""
    s = (line or "").strip()
    if not s:
        return True
    if _RULE_LINE_RE.match(s) or _PROMPT_ONLY_RE.match(s):
        return True
    if _BRAILLE_SPINNER_RE.search(s):
        return True
    if _TUI_CHROME_RE.search(s):
        return True
    if s.startswith(("/", "┌", "└", "├", "┤", "┬", "┴", "╭", "╰", "⎿")):
        return True
    return False


def _parse_duration_ms(val_str: str, unit: str | None) -> float:
    try:
        num = float(val_str)
    except (TypeError, ValueError):
        return 0.0
    u = (unit or "s").lower()
    if u == "ms":
        return round(num, 1)
    if u == "m":
        return round(num * 60_000.0, 1)
    return round(num * 1000.0, 1)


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
    """Manages a single hidden ConPTY native CLI voice session (`agy` or `codex`) via `pyte` VT100 emulation."""

    def __init__(
        self,
        on_status: Callable[[str], None] | None = None,
        on_approval: Callable[[str], bool] | None = None,
        on_transcript: Callable[[str, str], None] | None = None,
        on_turn_event: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self.on_status = on_status
        self.on_approval = on_approval
        self.on_transcript = on_transcript
        self.on_turn_event = on_turn_event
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

        # pyte VT100 screen emulator (120 cols x 40 rows)
        self._screen = pyte.Screen(120, 40)
        self._stream = pyte.Stream(self._screen)

        # Turn-tracking & deduplication state
        self._turn_seq: int = 0
        self._active_turn_id: str = ""
        self._turn_started_at: float = 0.0
        self._turn_user_text: str = ""
        self._turn_thinking_lines: list[str] = []
        self._turn_response_lines: list[str] = []
        self._thinking_started_at: float | None = None
        self._thinking_ms: float = 0.0
        self._thinking_done_emitted: bool = False
        self._seen_screen_lines: set[str] = set()
        self._seen_user_lines: set[str] = set()

    def _reset_emulator(self) -> None:
        self._screen = pyte.Screen(120, 40)
        self._stream = pyte.Stream(self._screen)
        self._reset_turn_buffers()
        self._seen_screen_lines.clear()
        self._seen_user_lines.clear()

    def _reset_turn_buffers(self) -> None:
        self._active_turn_id = ""
        self._turn_started_at = 0.0
        self._turn_user_text = ""
        self._turn_thinking_lines = []
        self._turn_response_lines = []
        self._thinking_started_at = None
        self._thinking_ms = 0.0
        self._thinking_done_emitted = False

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

    def _emit_turn_event(self, payload: dict[str, Any]) -> None:
        if self.on_turn_event is None:
            return
        try:
            self.on_turn_event(payload)
        except Exception:
            pass

    def _ensure_turn_started(self, user_text: str = "") -> str:
        if self._active_turn_id:
            return self._active_turn_id
        self._turn_seq += 1
        self._active_turn_id = f"voice-{self._turn_seq}"
        self._turn_started_at = time.monotonic()
        self._turn_user_text = user_text
        self._emit_turn_event(
            {
                "event": "turn_start",
                "turn_id": self._active_turn_id,
                "user_text": user_text,
                "provider": self._provider or "antigravity",
                "model": "",
                "source": "Voice",
                "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
            }
        )
        return self._active_turn_id

    def _close_thinking_if_open(self) -> None:
        if self._thinking_done_emitted:
            return
        if self._thinking_started_at is None and not self._turn_thinking_lines and self._thinking_ms <= 0.0:
            return
        if self._thinking_ms <= 0.0 and self._thinking_started_at is not None:
            self._thinking_ms = round((time.monotonic() - self._thinking_started_at) * 1000.0, 1)
        self._thinking_done_emitted = True
        thinking_text = "\n".join(self._turn_thinking_lines).strip()
        self._emit_turn_event(
            {
                "event": "thinking_done",
                "turn_id": self._active_turn_id,
                "duration_ms": round(self._thinking_ms, 1),
                "tokens": len(thinking_text.split()) if thinking_text else 0,
            }
        )

    def _append_dedup_line(self, bucket: list[str], line: str, event_name: str) -> None:
        """Append or extend a line in `bucket` without duplicating repainted screen lines."""
        clean = line.strip()
        if not clean:
            return
        # Exact match or already contained as a prefix of a previously emitted line -> repaint noise
        for existing in bucket:
            if clean == existing or existing.startswith(clean):
                return
        # Streaming growth on the current line (e.g. "Hello" -> "Hello, how can I help?")
        if bucket and clean.startswith(bucket[-1]):
            delta = clean[len(bucket[-1]) :]
            bucket[-1] = clean
            if delta:
                self._emit_turn_event({"event": event_name, "turn_id": self._active_turn_id, "text": delta})
            return
        # New distinct line
        prefix = "\n" if bucket else ""
        bucket.append(clean)
        self._emit_turn_event({"event": event_name, "turn_id": self._active_turn_id, "text": prefix + clean})

    def finalize_turn(self, *, aborted: bool = False) -> dict[str, Any] | None:
        """Finalize the active voice turn once, emitting `turn_done` and ONE clean `on_transcript` call."""
        if not self._active_turn_id:
            return None
        full_text = "\n".join(self._turn_response_lines).strip()
        thinking_text = "\n".join(self._turn_thinking_lines).strip()
        if not full_text and not thinking_text:
            self._reset_turn_buffers()
            return None

        self._close_thinking_if_open()
        dur_ms = round((time.monotonic() - self._turn_started_at) * 1000.0, 1) if self._turn_started_at else 0.0
        turn_id = self._active_turn_id
        thinking_ms = round(self._thinking_ms, 1)

        # Remember finalized lines so subsequent screen repaints after hangup never re-emit them
        for ln in self._turn_response_lines:
            self._seen_screen_lines.add(ln)
        for ln in self._turn_thinking_lines:
            self._seen_screen_lines.add(ln)

        payload = {
            "event": "turn_done",
            "turn_id": turn_id,
            "full_text": full_text,
            "thinking_text": thinking_text,
            "thinking_ms": thinking_ms,
            "steps": [],
            "file_changes": [],
            "duration_ms": dur_ms,
            "aborted": bool(aborted),
            "error": "",
        }
        self._emit_turn_event(payload)

        if full_text and self.on_transcript:
            try:
                self.on_transcript("assistant", full_text)
            except Exception:
                pass

        self._reset_turn_buffers()
        return payload

    def feed_raw(self, chunk: str) -> None:
        """Feed raw ConPTY output into `pyte.Stream(pyte.Screen(120, 40))` and process clean screen lines."""
        if not chunk:
            return
        try:
            self._stream.feed(chunk)
        except Exception:
            # Fallback if a malformed control sequence confuses pyte
            self._stream.feed(strip_ansi(chunk))

        raw_rows = [row.rstrip() for row in self._screen.display]
        stopped_seen = False

        # Pass 1: control signals (ready prompt, live voice status, errors, approvals, stop notice)
        for raw_row in raw_rows:
            cleaned_row = _ORPHAN_CSI_RE.sub("", raw_row).strip()
            if not cleaned_row:
                continue
            if not self._ready_evt.is_set() and _PROMPT_READY_RE.search(cleaned_row):
                self._ready_evt.set()
            if self._live_active:
                if _VOICE_STOPPED_RE.search(cleaned_row):
                    stopped_seen = True
                elif _VOICE_ERROR_RE.search(cleaned_row):
                    self._voice_error = cleaned_row[:160]
                    self._emit_status(f"Voice error: {cleaned_row[:120]}")
                elif _VOICE_CONNECTED_RE.search(cleaned_row):
                    if not self._voice_connected_evt.is_set():
                        self._voice_connected_evt.set()
                    low = cleaned_row.lower()
                    if "speaking" in low:
                        self._emit_status("Speaking…")
                    elif "listening" in low:
                        self._emit_status("Listening…")
                    else:
                        self._emit_status("Live voice connected.")
                if self.on_approval and not self._approval_pending and _APPROVAL_RE.search(cleaned_row):
                    self._approval_pending = True
                    threading.Thread(target=self._resolve_approval, args=(cleaned_row,), daemon=True).start()

        # Keep a rolling tail of recent non-empty cleaned lines for diagnostics
        for raw_row in raw_rows:
            c = _ORPHAN_CSI_RE.sub("", raw_row).strip()
            if c and (not self._lines or self._lines[-1] != c):
                self._lines.append(c)

        if not self._live_active:
            return

        # Pass 2: separate thinking vs clean assistant response with full TUI chrome stripping & deduplication
        in_thinking = False
        for raw_row in raw_rows:
            no_csi = _ORPHAN_CSI_RE.sub("", raw_row)
            stripped = no_csi.strip()
            if not stripped:
                # A blank line ends an indented thinking block
                in_thinking = False
                continue

            if stripped in self._seen_screen_lines:
                continue

            if is_tui_chrome(stripped):
                continue

            # Explicit user transcript line (e.g. "You: What's the weather?")
            um = _USER_PREFIX_RE.match(stripped)
            if um:
                in_thinking = False
                body = um.group(1).strip()
                if body and not body.startswith("/") and body not in self._seen_user_lines:
                    self.finalize_turn()
                    self._seen_user_lines.add(body)
                    self._seen_screen_lines.add(stripped)
                    self._ensure_turn_started(user_text=body)
                    if self.on_transcript:
                        try:
                            self.on_transcript("user", body)
                        except Exception:
                            pass
                continue

            # Thinking header: "▸ Thought for 3s" or "▸ Thought for 2.4s · ..."
            tm = _THOUGHT_FOR_RE.match(stripped)
            if tm:
                in_thinking = True
                self._ensure_turn_started()
                dur_ms = _parse_duration_ms(tm.group(1), tm.group(2))
                if dur_ms > 0:
                    self._thinking_ms = max(self._thinking_ms, dur_ms)
                if self._thinking_started_at is None:
                    self._thinking_started_at = time.monotonic()
                trailing = (tm.group(3) or "").strip()
                if trailing:
                    self._append_dedup_line(self._turn_thinking_lines, trailing, "thinking_delta")
                continue

            # Active thinking header: "▾ Thinking..."
            thm = _THINKING_HDR_RE.match(stripped)
            if thm:
                in_thinking = True
                self._ensure_turn_started()
                if self._thinking_started_at is None:
                    self._thinking_started_at = time.monotonic()
                trailing = (thm.group(1) or "").strip()
                if trailing:
                    self._append_dedup_line(self._turn_thinking_lines, trailing, "thinking_delta")
                continue

            # Explicit "Thought: ..." / "Reasoning: ..." line
            pm = _THOUGHT_PREFIX_RE.match(stripped)
            if pm:
                in_thinking = True
                self._ensure_turn_started()
                if self._thinking_started_at is None:
                    self._thinking_started_at = time.monotonic()
                self._append_dedup_line(self._turn_thinking_lines, pm.group(1).strip(), "thinking_delta")
                continue

            # Indented continuation of a thinking block
            is_indented = no_csi.startswith(("  ", "\t", "│ ", "▎ "))
            if in_thinking and is_indented:
                self._ensure_turn_started()
                clean_thought = stripped.lstrip("│▎ ").strip()
                if clean_thought:
                    self._append_dedup_line(self._turn_thinking_lines, clean_thought, "thinking_delta")
                continue

            # Otherwise, this is clean assistant response prose (never re-emit a known thought line as prose)
            if stripped in self._turn_thinking_lines:
                continue
            in_thinking = False
            self._ensure_turn_started()
            self._close_thinking_if_open()
            self._append_dedup_line(self._turn_response_lines, stripped, "text_delta")

        if stopped_seen:
            self.finalize_turn()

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
            self._reset_emulator()

            try:
                self._pty = PtyProcess.spawn(argv, cwd=work_dir, dimensions=(40, 120))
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
        while not self._stop_reader.is_set():
            pty = self._pty
            if pty is None:
                break
            try:
                chunk = pty.read(4096)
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

            self.feed_raw(chunk)

        if self._live_active:
            self.finalize_turn()
        self._live_active = False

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
        """Switch the warm hidden ConPTY into live voice mode."""
        t0 = time.monotonic()
        if not self.prewarm(provider, argv, cwd=cwd):
            return {"ok": False, "error": self._voice_error or "Could not start hidden ConPTY."}

        self._emit_status("Connecting live voice…")
        if not self._ready_evt.is_set():
            self._ready_evt.wait(timeout=max(1.0, float(ready_timeout)))

        # Snapshot pre-live banner lines so they never get treated as live assistant responses
        for row in self._screen.display:
            s = _ORPHAN_CSI_RE.sub("", row).strip()
            if s:
                self._seen_screen_lines.add(s)

        self._voice_connected_evt.clear()
        self._voice_error = ""
        self._reset_turn_buffers()
        self._live_active = True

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
        self.finalize_turn()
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
            if self._live_active:
                self.finalize_turn()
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
