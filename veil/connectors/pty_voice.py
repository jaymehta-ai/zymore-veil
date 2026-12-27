"""Hidden Windows ConPTY voice runner (`pywinpty` + `pyte` VT100 emulator) for zero-window native CLI live voice.

- Spawns zero visible console windows (no taskbar icon, no screen-share leak).
- Pre-warms silently at the CLI prompt on startup (no hot mic until the user clicks Live).
- Feeds raw ConPTY output through `pyte.Screen(120, 40)` + `pyte.Stream(screen)` so cursor
  positioning, `\\r` overwrites, and split ANSI escape sequences resolve cleanly into real screen lines.
- Strips Unicode block art, slash-command autocomplete rows, voice hint banners, braille spinners,
  status bars, and `[Veil Context]` bootstrap lines.
- Splits `> <prompt>` lines into distinct `role: "user"` turns, collapses `[●○•] Calling/Called ...`
  tool lines into deduplicated `step_start`/`step_done` events, routes thoughts to `thinking_*`,
  and emits ONE deduplicated assistant response per turn.
"""

from __future__ import annotations

import collections
from difflib import SequenceMatcher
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

# Any Unicode block element U+2580..U+259F (splash art `▀▀▀▀▀▀▀▀`, `▄▀▀ ▀▀▄`, quota bar `▃ 37%(5d)`)
_BLOCK_ELEMENT_RE = re.compile(r"[\u2580-\u259f]")
_BRAILLE_SPINNER_RE = re.compile(r"[⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏⡿⣟⣯⣷⣾⣽⣻⢿]")
_RULE_LINE_RE = re.compile(r"^[\s─━═\-┌┐└┘├┤┬┴┼│┃╭╮╰╯•·]+$")
_PROMPT_ONLY_RE = re.compile(r"^(?:>|›|»|codex>|agy>)\s*$", flags=re.IGNORECASE)

# Slash autocomplete rows (`> /voice   Dictate a prompt...`) and bare typed slash commands (`> /voice live`)
_SLASH_AUTOCOMPLETE_RE = re.compile(r"^>\s+/[a-zA-Z0-9_-]+(?:\s{2,}.*|\s*.*)$")

_PROMPT_READY_RE = re.compile(
    r"(?:\?\s*for\s*shortcuts|accept-edits|auto\s*mode|plan\s*mode|codex>|>\s*$)",
    flags=re.IGNORECASE,
)
_FULL_READY_RE = re.compile(r"(?:ctx\s+\d+%|\d+%\(\d+[hd]\))", flags=re.IGNORECASE)
_RECORDING_RE = re.compile(r"(?:recording\s+\d+:\d+|enter\s+or\s+f5\s+to\s+insert)", flags=re.IGNORECASE)
_VOICE_CONNECTED_RE = re.compile(
    r"(?:started\s+voice\s+chat|●\s*live\b|talk\s+to\s+the\s+agent|duplex\s+on|connected\s+to\s+voice|f6\s+mutes?\s+the\s+microphone)",
    flags=re.IGNORECASE,
)
_VOICE_STOPPED_RE = re.compile(
    r"(?:⎿\s*🎤\s*stopped\s+voice\s+chat|stopped\s+voice\s+chat|voice\s+session\s+ended|disconnected\s+from\s+voice)",
    flags=re.IGNORECASE,
)
_VOICE_ERROR_RE = re.compile(
    r"(?:/logout|not\s+authenticated|live\s+mode\s+isn'?t\s+available|not\s+available\s+in\s+this\s+session|auth(?:entication)?\s+(?:error|failed|required)|voice\s+(?:not\s+supported|unavailable|failed|error)|permission\s+denied)",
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
    r"|talk\s+to\s+the\s+agent;\s*typed\s+prompts\s+still\s+work"
    r"|\bf6\s+mutes?\b"
    r"|\bf6\s+mutes\s+the\s+microphone"
    r"|\bf7\s+hang\s+up\b"
    r"|\besc\s+on\s+an\s+empty\s+prompt\s+hangs\s+up"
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
    r"|antigravity\s+cli\s+\d"
    r"|introducing\s+(?:antigravity|gemini)"
    r"|welcome\s+to\s+(?:the\s+)?(?:antigravity|codex)"
    r"|you\s+are\s+currently\s+not\s+signed\s+in"
    r"|signing\s+in(?:\.\.\.|…)"
    r"|type\s+/help"
    r"|/voice\s+(?:live|stop)"
    r"|^voice\s+(?:live|stop)$"
    r"|\[veil\s+context\]"
    r"|do\s+not\s+narrate"
    r"|nothing\s+before\s+or\s+after\s+it"
    r"|never\s+say\s+'okay"
    r"|okay,\s*i'm\s+greeting\s+you\s+now"
    r"|say\s+only\s+this\s+greeting"
    r'|are\s+you\?"\s*do\s+no'
    r")",
    flags=re.IGNORECASE,
)


def _is_greeting_fragment(text: str) -> bool:
    """Detect wrapped fragments of Veil's internal startup greeting prompt."""
    low = (text or "").strip().lower()
    if not low:
        return False
    return any(
        tok in low
        for tok in (
            "[veil context]",
            "do not narrate",
            "say only this greeting",
            "nothing before or after it",
            'are you?" do no',
            "okay, i'm greeting you now",
            "never say 'okay",
        )
    )


def _is_partial_or_internal_prompt(text: str) -> bool:
    """Reject internal `[Veil Context]` prefixes, greeting instructions, and dropped slash commands."""
    s = (text or "").strip()
    if not s:
        return True
    low = s.lower()
    if low in {"voice", "voice live", "voice stop", "/voice", "/voice live", "/voice stop"}:
        return True
    if low.startswith("voice live") or low.startswith("voice stop"):
        return True
    if "[veil context]" in low or "do not narrate" in low or "say only this greeting" in low:
        return True
    # Partial keystroke redraw prefixes of "[Veil Context]" (e.g. "[V", "[Veil Conte")
    if s.startswith("[") and len(s) <= len("[veil context]") and "[veil context]".startswith(low):
        return True
    if re.match(r"^[↓↑]\s*\d+\s+more$", s):
        return True
    if s in {"[", "]", ">"}:
        return True
    return False

# Tool/action step bullet lines: `● Calling veil_screenshot (ctrl+o to expand)` / `○ Explored workspace`
_TOOL_STEP_RE = re.compile(
    r"^[●○•]\s+(Exploring|Explored|Calling|Called|Running|Ran|Editing|Edited|Reading|Read)\b(.*)$",
    flags=re.IGNORECASE,
)
_CTRL_O_EXPAND_RE = re.compile(r"\s*\(ctrl\+o\s+to\s+expand\)\s*$", flags=re.IGNORECASE)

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
_USER_PROMPT_GT_RE = re.compile(r"^>\s+([^/\s].*)$")

_BOOTSTRAP_ACK_RE = re.compile(
    r"^(?:understood|acknowledged|got\s+it|ready)[.!,\s]*(?:i(?:'ll|\s+will)\s+(?:keep|address|use|assist).*)?$",
    flags=re.IGNORECASE,
)

_VERB_META: dict[str, tuple[str, str, str]] = {
    "exploring": ("search", "running", "Explored"),
    "explored": ("search", "done", "Explored"),
    "calling": ("mcp", "running", "Called"),
    "called": ("mcp", "done", "Called"),
    "running": ("run", "running", "Ran"),
    "ran": ("run", "done", "Ran"),
    "editing": ("edit", "running", "Edited"),
    "edited": ("edit", "done", "Edited"),
    "reading": ("analyze", "running", "Read"),
    "read": ("analyze", "done", "Read"),
}


def strip_ansi(text: str) -> str:
    """Remove ANSI/VT100 terminal escape codes, orphaned CSI fragments, and control noise."""
    cleaned = _ANSI_RE.sub("", text or "")
    cleaned = _ORPHAN_CSI_RE.sub("", cleaned)
    cleaned = cleaned.replace("\r\n", "\n").replace("\r", "\n")
    return "".join(ch for ch in cleaned if ch == "\n" or ord(ch) >= 32)


def is_tui_chrome(line: str) -> bool:
    """Return True if a resolved screen line is TUI chrome (block art, slash menu, spinner, footer, banner)."""
    s = (line or "").strip()
    if not s:
        return True
    if _BLOCK_ELEMENT_RE.search(s):
        return True
    if _SLASH_AUTOCOMPLETE_RE.match(s):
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


def _is_near_duplicate(a: str, b: str) -> bool:
    na = " ".join(a.split())
    nb = " ".join(b.split())
    if na == nb:
        return True
    if min(len(na), len(nb)) >= 24:
        return SequenceMatcher(None, na.lower(), nb.lower()).ratio() >= 0.92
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
        on_voice_state: Callable[[str], None] | None = None,
    ) -> None:
        self.on_status = on_status
        self.on_approval = on_approval
        self.on_transcript = on_transcript
        self.on_turn_event = on_turn_event
        self.on_voice_state = on_voice_state
        self._pty: Any = None
        self._pid: int = 0
        self._lock = threading.RLock()
        self._op_lock = threading.RLock()
        self._stop_reader = threading.Event()
        self._reader_thread: threading.Thread | None = None
        self._ready_evt = threading.Event()
        self._voice_connected_evt = threading.Event()
        self._voice_error: str = ""
        self._lines: collections.deque[str] = collections.deque(maxlen=120)
        self._signature: tuple[Any, ...] = ()
        self._provider: str = ""
        self._live_active = False
        self._connecting = False
        self._last_voice_state: str = ""
        self._last_screen_sig: tuple[str, ...] = ()
        self._approval_pending = False
        self._greeting_sent = False
        self.last_handshake_ms: float = 0.0

        # pyte VT100 screen emulator (120 cols x 40 rows)
        self._screen = pyte.Screen(120, 40)
        self._stream = pyte.Stream(self._screen)

        # Turn-tracking & deduplication state
        self._turn_seq: int = 0
        self._active_turn_id: str = ""
        self._turn_started_at: float = 0.0
        self._turn_user_text: str = ""
        self._turn_is_bootstrap: bool = False
        self._turn_thinking_lines: list[str] = []
        self._turn_response_lines: list[str] = []
        self._turn_steps: dict[str, dict[str, Any]] = {}
        self._turn_steps_order: list[str] = []
        self._turn_step_started_at: dict[str, float] = {}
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
        self._turn_is_bootstrap = False
        self._turn_thinking_lines = []
        self._turn_response_lines = []
        self._turn_steps = {}
        self._turn_steps_order = []
        self._turn_step_started_at = {}
        self._thinking_started_at = None
        self._thinking_ms = 0.0
        self._thinking_done_emitted = False

    @property
    def is_running(self) -> bool:
        with self._lock:
            return self._pty is not None and bool(getattr(self._pty, "isalive", lambda: False)())

    @property
    def is_live(self) -> bool:
        return self._live_active and self.is_running and self._voice_connected_evt.is_set()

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

    def _emit_voice_state(self, state: str) -> None:
        clean = (state or "idle").strip().lower()
        if clean == self._last_voice_state:
            return
        self._last_voice_state = clean
        if self.on_voice_state and clean:
            try:
                self.on_voice_state(clean)
            except Exception:
                pass

    def _emit_turn_event(self, payload: dict[str, Any]) -> None:
        if self.on_turn_event is None or self._turn_is_bootstrap:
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
        self._turn_is_bootstrap = "[veil context]" in (user_text or "").lower()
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

    def _record_tool_step(self, verb_raw: str, rest_raw: str) -> None:
        """Collapse `[●○•] Calling X` -> `Called X` (and `Exploring` -> `Explored`) into ONE deduplicated step."""
        verb_low = (verb_raw or "").strip().lower()
        meta = _VERB_META.get(verb_low)
        if meta is None:
            return
        kind, status, past_verb = meta
        target = _CTRL_O_EXPAND_RE.sub("", rest_raw or "").strip(" :·—-")
        norm_key = f"{kind}:{re.sub(r'\\s+', ' ', target.lower())}"
        step_id = f"{self._active_turn_id}-step-{len(self._turn_steps_order) + 1}"

        display_verb = verb_raw.strip().capitalize() if status == "running" else past_verb
        label = f"{display_verb} {target}".strip() if target else display_verb

        if norm_key not in self._turn_steps:
            self._turn_steps_order.append(norm_key)
            self._turn_step_started_at[norm_key] = time.monotonic()
            step = {
                "step_id": step_id,
                "type": kind,
                "kind": kind,
                "label": label,
                "detail": "",
                "status": status,
                "duration_ms": 0.0,
            }
            self._turn_steps[norm_key] = step
            self._emit_turn_event({"event": "step_start", "turn_id": self._active_turn_id, **step})
            if status == "done":
                self._emit_turn_event({"event": "step_done", "turn_id": self._active_turn_id, **step})
            return

        step = self._turn_steps[norm_key]
        if status == "done" and step["status"] != "done":
            t0 = self._turn_step_started_at.get(norm_key)
            dur = round((time.monotonic() - t0) * 1000.0, 1) if t0 else 0.0
            step["status"] = "done"
            step["label"] = label
            step["duration_ms"] = dur
            self._emit_turn_event({"event": "step_done", "turn_id": self._active_turn_id, **step})

    def _append_dedup_line(self, bucket: list[str], line: str, event_name: str) -> None:
        """Append or extend a line in `bucket` without duplicating near-identical repainted screen lines."""
        clean = line.strip()
        if not clean:
            return
        # Streaming growth on the current tail line (e.g. "Hello" -> "Hello, how can I help?")
        if bucket and clean.startswith(bucket[-1]) and clean != bucket[-1]:
            delta = clean[len(bucket[-1]) :]
            bucket[-1] = clean
            if delta:
                self._emit_turn_event({"event": event_name, "turn_id": self._active_turn_id, "text": delta})
            return
        for existing in bucket:
            if clean == existing or existing.startswith(clean) or _is_near_duplicate(clean, existing):
                return
        prefix = "\n" if bucket else ""
        bucket.append(clean)
        self._emit_turn_event({"event": event_name, "turn_id": self._active_turn_id, "text": prefix + clean})

    def _start_user_turn(self, body: str, raw_line: str) -> None:
        clean_body = (body or "").strip()
        if not clean_body or clean_body.startswith("/"):
            return
        if _is_partial_or_internal_prompt(clean_body):
            self._seen_screen_lines.add(raw_line)
            if not self._active_turn_id and _is_greeting_fragment(clean_body):
                self._turn_is_bootstrap = True
            return
        if clean_body in self._seen_user_lines:
            return
        self.finalize_turn()
        self._seen_user_lines.add(clean_body)
        self._seen_screen_lines.add(raw_line)
        self._ensure_turn_started(user_text=clean_body)
        if self.on_transcript:
            try:
                self.on_transcript("user", clean_body)
            except Exception:
                pass

    def finalize_turn(self, *, aborted: bool = False) -> dict[str, Any] | None:
        """Finalize the active voice turn once, emitting `turn_done` and ONE clean `on_transcript` call."""
        if not self._active_turn_id:
            self._turn_is_bootstrap = False
            return None
        full_text = "\n".join(self._turn_response_lines).strip()
        thinking_text = "\n".join(self._turn_thinking_lines).strip()
        steps = [self._turn_steps[k] for k in self._turn_steps_order if k in self._turn_steps]

        for ln in self._turn_response_lines:
            self._seen_screen_lines.add(ln)
        for ln in self._turn_thinking_lines:
            self._seen_screen_lines.add(ln)

        # Suppress internal [Veil Context] bootstrap turns & one-line bootstrap acks when no user prompt ran
        if self._turn_is_bootstrap or (not self._turn_user_text and full_text and _BOOTSTRAP_ACK_RE.match(full_text)):
            self._reset_turn_buffers()
            return None

        if not full_text and not thinking_text and not steps:
            self._reset_turn_buffers()
            return None

        self._close_thinking_if_open()
        dur_ms = round((time.monotonic() - self._turn_started_at) * 1000.0, 1) if self._turn_started_at else 0.0
        turn_id = self._active_turn_id
        thinking_ms = round(self._thinking_ms, 1)

        payload = {
            "event": "turn_done",
            "turn_id": turn_id,
            "full_text": full_text,
            "thinking_text": thinking_text,
            "thinking_ms": thinking_ms,
            "steps": steps,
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
            self._stream.feed(strip_ansi(chunk))

        raw_rows = [row.rstrip() for row in self._screen.display]
        screen_sig = tuple(raw_rows)
        if screen_sig == self._last_screen_sig:
            return
        self._last_screen_sig = screen_sig
        stopped_seen = False

        # Pass 1: control signals (ready prompt, live voice status, errors, approvals, stop notice)
        latest_live_state = ""
        for raw_row in raw_rows:
            cleaned_row = _ORPHAN_CSI_RE.sub("", raw_row).strip()
            if not cleaned_row:
                continue
            if not self._ready_evt.is_set() and _PROMPT_READY_RE.search(cleaned_row):
                self._ready_evt.set()
            if self._live_active or self._connecting:
                if _VOICE_STOPPED_RE.search(cleaned_row):
                    if cleaned_row not in self._seen_screen_lines:
                        self._seen_screen_lines.add(cleaned_row)
                        stopped_seen = True
                elif _VOICE_ERROR_RE.search(cleaned_row):
                    self._voice_error = cleaned_row[:160]
                    self._emit_status(f"Voice error: {cleaned_row[:120]}")
                elif _VOICE_CONNECTED_RE.search(cleaned_row):
                    if not self._voice_connected_evt.is_set():
                        self._voice_connected_evt.set()
                    low = cleaned_row.lower()
                    latest_live_state = "speaking" if "speaking" in low else "listening"
                if self.on_approval and not self._approval_pending and _APPROVAL_RE.search(cleaned_row):
                    self._approval_pending = True
                    threading.Thread(target=self._resolve_approval, args=(cleaned_row,), daemon=True).start()
        if latest_live_state:
            self._emit_voice_state(latest_live_state)

        for raw_row in raw_rows:
            c = _ORPHAN_CSI_RE.sub("", raw_row).strip()
            if c and (not self._lines or self._lines[-1] != c):
                self._lines.append(c)

        if not self._live_active:
            return

        # Pass 2: user prompts (`> ...`), tool steps (`●`/`○`), thinking, and deduplicated assistant prose
        in_thinking = False
        for raw_row in raw_rows:
            no_csi = _ORPHAN_CSI_RE.sub("", raw_row)
            stripped = no_csi.strip()
            if not stripped:
                in_thinking = False
                continue

            if stripped in self._seen_screen_lines:
                continue

            if is_tui_chrome(stripped) or _is_greeting_fragment(stripped):
                self._seen_screen_lines.add(stripped)
                continue

            # 1. `> <user prompt>` lines (excluding `> /slash` which is already filtered by is_tui_chrome)
            gtm = _USER_PROMPT_GT_RE.match(stripped)
            if gtm:
                in_thinking = False
                self._start_user_turn(gtm.group(1), stripped)
                continue

            # 2. Explicit `You: ...` / `User: ...` lines
            um = _USER_PREFIX_RE.match(stripped)
            if um:
                in_thinking = False
                self._start_user_turn(um.group(1), stripped)
                continue

            # 3. Tool/action bullet lines (`● Calling ... (ctrl+o to expand)`, `○ Explored ...`)
            tsm = _TOOL_STEP_RE.match(stripped)
            if tsm:
                in_thinking = False
                self._ensure_turn_started()
                self._close_thinking_if_open()
                self._record_tool_step(tsm.group(1), tsm.group(2))
                self._seen_screen_lines.add(stripped)
                continue

            # 4. Thinking header: "▸ Thought for 3s"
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

            # 5. Active thinking header: "▾ Thinking..."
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

            # 6. Explicit "Thought: ..." / "Reasoning: ..." line
            pm = _THOUGHT_PREFIX_RE.match(stripped)
            if pm:
                in_thinking = True
                self._ensure_turn_started()
                if self._thinking_started_at is None:
                    self._thinking_started_at = time.monotonic()
                self._append_dedup_line(self._turn_thinking_lines, pm.group(1).strip(), "thinking_delta")
                continue

            # 7. Indented continuation of a thinking block
            is_indented = no_csi.startswith(("  ", "\t", "│ ", "▎ "))
            if in_thinking and is_indented:
                self._ensure_turn_started()
                clean_thought = stripped.lstrip("│▎ ").strip()
                if clean_thought:
                    self._append_dedup_line(self._turn_thinking_lines, clean_thought, "thinking_delta")
                continue

            # 8. Clean assistant response prose
            if stripped in self._turn_thinking_lines:
                continue
            if any(_is_near_duplicate(stripped, seen) for seen in self._seen_screen_lines):
                continue
            in_thinking = False
            self._ensure_turn_started()
            self._close_thinking_if_open()
            self._append_dedup_line(self._turn_response_lines, stripped, "text_delta")

        if stopped_seen:
            self.finalize_turn()
            if self._live_active:
                self._live_active = False
                self._voice_connected_evt.clear()
                self._emit_voice_state("idle")
                self._emit_status("Voice stopped.")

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
        greet_prompt: str = "",
        wake_message: str = "",
        ready_timeout: float = 15.0,
        handshake_timeout: float = 12.0,
    ) -> dict[str, Any]:
        """Switch the warm hidden ConPTY into live voice mode (optionally sending a direct zero-meta greeting)."""
        with self._op_lock:
            t0 = time.monotonic()
            self._emit_voice_state("connecting")
            if not self.prewarm(provider, argv, cwd=cwd):
                self._emit_voice_state("idle")
                return {"ok": False, "error": self._voice_error or "Could not start hidden ConPTY."}

            self._emit_status("Connecting live voice…")
            if not self._ready_evt.is_set():
                self._ready_evt.wait(timeout=max(1.0, float(ready_timeout)))

            for row in self._screen.display:
                s = _ORPHAN_CSI_RE.sub("", row).strip()
                if s:
                    self._seen_screen_lines.add(s)

            self._voice_connected_evt.clear()
            self._voice_error = ""
            self._reset_turn_buffers()
            self._live_active = False
            self._connecting = True

            clean_voice = (voice or "").strip()
            if provider == "antigravity":
                # Wait for the real agy status bar (`ctx 0%` / quota meter) so the voice backend is ready
                t_wait = time.monotonic()
                while time.monotonic() - t_wait < max(1.0, float(ready_timeout)):
                    if _FULL_READY_RE.search("\n".join(self._screen.display)):
                        break
                    if not self.is_running:
                        break
                    time.sleep(0.1)
                time.sleep(0.4)
                if clean_voice:
                    self._write(f"/voice {clean_voice}\r")
                    time.sleep(0.35)
                # In Antigravity CLI 1.6.3+, `/voice live` prints "Live mode isn't available in this session."
                # Sending `/voice` initializes dictation (`Recording ...`); discarding with `Esc` and sending
                # `/voice` a second time reliably enters two-way live voice (`Started voice chat` / `● Live`).
                self._voice_error = ""
                self._voice_connected_evt.clear()
                self._write("/voice\r")
                t_rec = time.monotonic()
                while time.monotonic() - t_rec < 3.0 and not self._voice_connected_evt.is_set():
                    if any(_RECORDING_RE.search(r) for r in self._screen.display):
                        self._write("\x1b")
                        time.sleep(0.4)
                        self._voice_error = ""
                        self._write("/voice\r")
                        break
                    if not self.is_running or self._voice_error:
                        break
                    time.sleep(0.1)
            elif provider == "codex":
                self._write("/voice\r")
            else:
                self._connecting = False
                self._emit_voice_state("idle")
                return {"ok": False, "error": f"Provider '{provider}' has no native ConPTY voice mode."}

            first_wait = min(5.5, max(1.0, float(handshake_timeout)))
            connected = self._voice_connected_evt.wait(timeout=first_wait)
            # Retry /voice once cleanly if still settling on cold boot
            if not connected and self.is_running and not self._voice_error and provider == "antigravity":
                self._write("\x1b")
                time.sleep(0.3)
                self._write("/voice\r")
                rem = max(1.0, float(handshake_timeout) - first_wait)
                connected = self._voice_connected_evt.wait(timeout=rem)

            self.last_handshake_ms = round((time.monotonic() - t0) * 1000.0, 1)

            if self._voice_error or not connected or not self.is_running:
                tail = "; ".join(self.recent_lines(3))
                err = self._voice_error or (
                    f"Live voice PTY exited before connecting.{f' ({tail})' if tail else ''}"
                    if not self.is_running
                    else "Timed out waiting for live voice connection."
                )
                self._connecting = False
                self._live_active = False
                self.close()
                self._emit_voice_state("idle")
                return {
                    "ok": False,
                    "connected_signal": False,
                    "error": err,
                    "handshake_ms": self.last_handshake_ms,
                    "recent": self.recent_lines(8),
                }

        self._connecting = False
        self._live_active = True
        # Suppress internal startup greeting instruction from visible transcript/Workspace UI
        # and ensure it is dispatched at most once per app session (never repeated).
        clean_greet = (greet_prompt or "").strip()
        if clean_greet and not self._greeting_sent:
            self._greeting_sent = True
            self._turn_is_bootstrap = True
            self._seen_screen_lines.add(clean_greet)
            for i in range(0, len(clean_greet), 120):
                chunk = clean_greet[i : i + 120].strip()
                if chunk:
                    self._seen_screen_lines.add(chunk)
            # Also ignore word-wrapped slices at typical terminal widths
            words = clean_greet.split()
            line_buf = ""
            for w in words:
                cand = f"{line_buf} {w}".strip()
                if len(cand) > 116 and line_buf:
                    self._seen_screen_lines.add(line_buf)
                    line_buf = w
                else:
                    line_buf = cand
            if line_buf:
                self._seen_screen_lines.add(line_buf)
            time.sleep(0.25)
            self._write(clean_greet + "\r")

        # Natural short wake check-in (e.g. "Hey") sent after voice connects on boot/wake-word
        # so the agent responds aloud naturally without any meta-instruction readback.
        clean_wake = (wake_message or "").strip()
        if clean_wake:
            time.sleep(0.25)
            self._write(clean_wake + "\r")

        self._emit_status("Listening…")
        self._emit_voice_state("listening")
        return {
            "ok": True,
            "connected_signal": True,
            "handshake_ms": self.last_handshake_ms,
            "recent": self.recent_lines(8),
        }

    def stop_live_voice(self, *, close_process: bool = False) -> None:
        """Stop live voice cleanly (`/voice stop`) and finalize any open voice turn with zero orphans."""
        if self.is_running and self._live_active:
            try:
                if self._provider == "antigravity":
                    # `Esc` on an empty prompt hangs up live voice chat in agy 1.6.3
                    self._write("\x1b")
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
        self._emit_voice_state("idle")
        self._emit_status("Voice stopped.")

    def reconfigure(self, provider: str, argv: list[str], cwd: str = "") -> None:
        """Silently re-warm the hidden ConPTY when model, effort, permission, or workspace changes."""
        with self._op_lock:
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
            self._connecting = False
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
