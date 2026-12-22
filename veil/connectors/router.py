"""Orchestrates local fast-path commands, session memory (5+ turns), SoM + UIA verification, Meet Q&A, and provider fallback."""

from __future__ import annotations

import collections
import ctypes
import json
import re
import secrets
import threading
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Callable

import numpy as np
from PIL import Image

from ..config import VeilConfig
from ..history import ActivityStore
from ..macros import MacroStore
from ..memory import AgentMemoryStore
from ..plugins import PluginStore
from ..win32.cdp import CDPClient
from ..win32.input import Win32Input
from ..win32.screen import ScreenCapture, ScreenShot, format_display_spec
from ..win32.uia import UIAControl, WindowsUIA
from .antigravity import AntigravityConnector, list_agy_models
from .base import AgentAction, ProviderStatus, build_pin_ref_prompt, format_controls_context
from .claude_cli import ClaudeCLIConnector
from .codex import CodexConnector
from .local_commands import BROWSER_NAMES, DESKTOP_FIRST_APPS, match_local_command, resolve_web_url
from .openai_compat import OpenAICompatConnector
from .opencode_cli import OpenCodeCLIConnector, list_opencode_models

_NEW_TASK_PREFIX = re.compile(
    r"^(?:start\s+(?:a\s+)?)?new\s+task\b[\s,.:;-]*(.+)$",
    flags=re.IGNORECASE,
)
_AUTO_REF_RE = re.compile(
    r"\b(?:take\s+(?:a\s+)?(?:this\s+)?(?:as\s+(?:a\s+)?)?reference|take\s+a\s+screenshot\s+of\s+this|"
    r"use\s+this\s+as\s+(?:a\s+)?reference|save\s+this\s+as\s+(?:a\s+)?reference|"
    r"look\s+at\s+this\s+and\s+take\s+(?:it|this)\s+as\s+(?:a\s+)?reference|pin\s+(?:this\s+)?reference)\b",
    flags=re.IGNORECASE,
)
_ACTION_VERB_RE = re.compile(
    r"\b(?:open|launch|start|close|search|find|click|tap|double[\s-]click|right[\s-]click|"
    r"type|write|press|hit|scroll|go\s+to|navigate|play|pause|switch|minimize|maximize|"
    r"select|copy|paste|download|move|send|message|reply|dm|create|make|delete|remove|rename|save|build|run|edit)\b",
    flags=re.IGNORECASE,
)
_MULTI_STEP_SPLIT_RE = re.compile(
    r"\b(?:and\s+then|then|after\s+that|and\s+(?:open|search|find|click|type|write|send|message|go|navigate|play|scroll|press)|in\s+[a-z]+\s+open)\b",
    flags=re.IGNORECASE,
)


def _is_multi_step_task(text: str) -> bool:
    clean = (text or "").strip()
    if not clean:
        return False
    verbs = _ACTION_VERB_RE.findall(clean)
    return len(verbs) >= 2 or bool(_MULTI_STEP_SPLIT_RE.search(clean))
_QUESTION_PREFIX_RE = re.compile(
    r"^(?:what|who|why|how|when|where|explain|summarize|describe|tell\s+me|is\s+there|are\s+there)\b",
    flags=re.IGNORECASE,
)
_VISUAL_CUE_RE = re.compile(
    r"\b(?:screen|screenshot|capture|see|look(?:ing)?|watch|view|visible|on\s+screen|on\s+my\s+screen|"
    r"click|tap|double[\s-]click|right[\s-]click|hover|drag|drop|scroll|zoom|highlight|"
    r"button|icon|link|field|input|box|menu|toolbar|sidebar|dialog|popup|modal|window|tab|page|"
    r"image|photo|picture|layout|design|ui|ux|color|font|error|warning|red|blue|green|"
    r"video|card|thumbnail|item|playlist|profile|inbox|first|second|third|fourth|fifth|"
    r"reference|this|here|there|that|badge|number)\b",
    flags=re.IGNORECASE,
)


def _needs_visual_context(
    text: str,
    *,
    agent_mode: bool = False,
    pin_ref_mode: bool = False,
    mcp_active: bool = False,
    continuous_stream: bool = False,
) -> bool:
    """Skip expensive screenshot + UIA + SoM capture for casual chat and non-visual questions."""
    if pin_ref_mode or continuous_stream:
        return True
    if agent_mode and not mcp_active:
        return True
    clean = (text or "").strip()
    if not clean:
        return False
    return bool(_VISUAL_CUE_RE.search(clean) or _looks_like_action_request(clean))


def _looks_like_action_request(text: str) -> bool:
    clean = (text or "").strip()
    if not clean:
        return False
    if _QUESTION_PREFIX_RE.match(clean) and not re.search(
        r"\b(?:open|click|search|type|press|scroll|launch)\b", clean, flags=re.IGNORECASE
    ):
        return False
    return bool(_ACTION_VERB_RE.search(clean))


def _shot_signature(shot: ScreenShot | None) -> np.ndarray | None:
    if shot is None:
        return None
    try:
        img = shot._pil_image
        if img is None and shot.jpeg_bytes:
            import io

            img = Image.open(io.BytesIO(shot.jpeg_bytes)).convert("RGB")
        if img is None:
            return None
        thumb = img.convert("L").resize((32, 18), Image.Resampling.BILINEAR)
        return np.asarray(thumb, dtype=np.float32)
    except Exception:
        return None


def _visual_changed(sig_a: np.ndarray | None, sig_b: np.ndarray | None, threshold: float = 1.2) -> bool:
    if sig_a is None or sig_b is None or sig_a.shape != sig_b.shape:
        return True
    diff = float(np.mean(np.abs(sig_a - sig_b)))
    return diff >= threshold


def _get_cursor_pos() -> tuple[int, int] | None:
    windll = getattr(ctypes, "windll", None)
    if windll is None:
        return None
    try:
        from ctypes import wintypes

        pt = wintypes.POINT()
        if windll.user32.GetCursorPos(ctypes.byref(pt)):
            return int(pt.x), int(pt.y)
    except Exception:
        pass
    return None


@dataclass
class ExecutionResult:
    reply: str
    ui_command: str = ""
    overlay_controls: list[UIAControl] | None = None
    highlight_box: tuple[int, int, int, int, str] | None = None
    verified: bool = True
    perf: dict[str, Any] = field(default_factory=dict)


class AgentRouter:
    """Routes voice/text commands through local shortcuts or the active AI brain with session memory & self-verification."""

    def __init__(
        self,
        config: VeilConfig,
        win_input: Win32Input | None = None,
        uia: WindowsUIA | None = None,
        screen: ScreenCapture | None = None,
        confirm_callback: Callable[[str], bool] | None = None,
        status_callback: Callable[[str], None] | None = None,
        activity_store: ActivityStore | None = None,
        plugin_store: PluginStore | None = None,
        internal_browser: Any | None = None,
        macro_store: MacroStore | None = None,
        step_callback: Callable[[dict[str, Any]], None] | None = None,
        stream_callback: Callable[[str], None] | None = None,
        cdp_client: CDPClient | None = None,
        memory_store: AgentMemoryStore | None = None,
    ) -> None:
        self.config = config
        self.input = win_input or Win32Input()
        self.uia = uia or WindowsUIA()
        self.screen = screen or ScreenCapture()
        self.confirm_callback = confirm_callback
        self.status_callback = status_callback
        self.activity_store = activity_store
        self.plugin_store = plugin_store
        self.internal_browser = internal_browser
        self.macro_store = macro_store
        self.callveil: Any = None
        self.step_callback = step_callback
        self.stream_callback = stream_callback
        self.cdp = cdp_client or CDPClient(port=getattr(config, "cdp_port", 9222))
        self.memory = memory_store or AgentMemoryStore()
        self.active_thread_id: str = ""

        # Session-only memory (always starts empty on app launch, erased on "new task" or quit)
        self.history: list[dict[str, str]] = []
        self._session_tasks: collections.deque[str] = collections.deque(maxlen=8)
        self._carried_steps: collections.deque[str] = collections.deque(maxlen=12)
        self.pinned_references: list[dict[str, str]] = []
        self.pin_ref_mode: bool = False
        self._last_recorded_actions: list[dict[str, Any]] = []
        self._active_task_seq = 0
        self.meeting_notes: collections.deque[str] = collections.deque(maxlen=30)
        self._last_numbered_controls: list[UIAControl] = []
        self._last_numbered_ts: float = 0.0
        self._last_browser: str = ""
        self._last_target: str = ""
        self._preferred_hwnd: int = 0
        self._cancel_requested = False
        self._in_model_turn = False
        self._active_provider_id = ""
        self._mcp_actions_this_turn: list[str] = []
        self._mcp_internal_token = secrets.token_urlsafe(24)
        self._mcp_clients: dict[str, bool] = {}
        self._action_lock = threading.RLock()
        self._mcp_probe_cache: tuple[float, bool] = (0.0, False)
        self._codex: CodexConnector | None = None
        self._antigravity: AntigravityConnector | None = None

    def update_config(self, config: VeilConfig) -> None:
        """Apply updated VeilConfig to the router, active CLI connectors, and live frame stream."""
        self.config = config
        self.cdp.port = int(getattr(config, "cdp_port", 9222) or 9222)
        ws_dir = (getattr(config, "workspace_dir", "") or "").strip()
        if self._codex is not None:
            self._codex.low_token = config.low_token_mode
            self._codex.agent_name = config.agent_name
            self._codex.model = config.model
            self._codex.speech_mode = getattr(config, "speech_mode", "all")
            self._codex.permission_mode = self._effective_permission_mode()
            self._codex.workspace_dir = ws_dir
        if self._antigravity is not None:
            self._antigravity.low_token = config.low_token_mode
            self._antigravity.agent_name = config.agent_name
            self._antigravity.model = config.model
            self._antigravity.speech_mode = getattr(config, "speech_mode", "all")
            self._antigravity.permission_mode = self._effective_permission_mode()
            self._antigravity.effort = getattr(config, "thinking_effort", "medium")
            self._antigravity.workspace_dir = ws_dir
        buf = getattr(self, "_frame_stream", None)
        stream_on = bool(getattr(config, "continuous_screen_stream", False) or getattr(config, "agent_mode", False))
        if stream_on and bool(getattr(config, "share_screen_in_conversation", True)):
            try:
                from ..win32.screen import FrameStreamBuffer

                stream_fps = float(getattr(config, "screen_stream_fps", 2.5) or 2.5)
                if buf is None:
                    buf = FrameStreamBuffer(self.screen, fps=stream_fps, max_frames=6)
                    self._frame_stream = buf
                if not buf.running:
                    buf.start()
            except Exception:
                pass
        elif buf is not None and buf.running:
            buf.stop()

    def reset_session(self) -> None:
        """Start a fresh conversation thread and reset transient session/CLI state (keeps long-term SurrealDB memory)."""
        self.history.clear()
        self.active_thread_id = ""
        self._session_tasks.clear()
        self._carried_steps.clear()
        self.pinned_references.clear()
        self.pin_ref_mode = False
        self._last_recorded_actions.clear()
        self._last_browser = ""
        self._last_target = ""
        self.clear_numbered_controls()
        if self._codex is not None:
            self._codex.reset_session()
        if self._antigravity is not None:
            self._antigravity.reset_session()

    def switch_thread(self, thread_id: str) -> list[dict[str, str]]:
        """Switch to a persisted SurrealDB conversation thread and restore its history."""
        self.reset_session()
        self.active_thread_id = (thread_id or "").strip()
        if self.active_thread_id:
            restored = self.memory.get_thread_history(self.active_thread_id, limit=max(12, int(self.config.history_window)))
            self.history.extend(restored)
        return list(self.history)

    def pin_reference(self, label: str = "") -> dict[str, str]:
        """Silently capture the active display (Veil hidden via WDA stealth) and pin it for ongoing project turns."""
        from ..config import default_config_dir

        shot = self._capture_shot()
        win_title = self._active_title() or "Screen"
        ref_dir = default_config_dir() / "references"
        ref_dir.mkdir(parents=True, exist_ok=True)
        idx = len(self.pinned_references) + 1
        ts_slug = time.strftime("%Y%m%d_%H%M%S")
        ref_path = ref_dir / f"ref_{ts_slug}_{idx}.jpg"
        if shot.jpeg_bytes:
            ref_path.write_bytes(shot.jpeg_bytes)
        entry = {
            "id": f"ref-{ts_slug}-{idx}",
            "label": (label or "").strip() or f"Ref {idx}: {win_title[:36]}",
            "window_title": win_title[:80],
            "path": str(ref_path),
            "timestamp": time.strftime("%H:%M:%S"),
        }
        self.pinned_references.append(entry)
        self.pin_ref_mode = True
        if len(self.pinned_references) > 8:
            self.pinned_references = self.pinned_references[-8:]
        return entry

    def clear_references(self) -> None:
        self.pinned_references.clear()
        self.pin_ref_mode = False

    def _is_mcp_bridge_live(self) -> bool:
        now = time.monotonic()
        if (now - self._mcp_probe_cache[0]) < 2.0:
            return self._mcp_probe_cache[1]
        live = False
        bf = None
        try:
            import httpx
            from ..config import default_config_dir

            bf = default_config_dir() / "mcp_bridge.json"
            if bf.is_file():
                info = json.loads(bf.read_text(encoding="utf-8"))
                health_url = str(info.get("health_url") or "")
                if not health_url and info.get("url"):
                    health_url = str(info["url"]).rsplit("/", 1)[0] + "/health"
                if health_url:
                    resp = httpx.get(health_url, timeout=0.12)
                    live = resp.status_code == 200
        except Exception:
            live = False
        if bf is not None and not live and bf.is_file():
            try:
                bf.unlink()
            except OSError:
                pass
        self._mcp_probe_cache = (now, live)
        return live

    def _is_mcp_active_for(self, provider_id: str = "") -> bool:
        if not self._is_mcp_bridge_live():
            return False
        if not provider_id or not self._mcp_clients:
            return False
        key_map = {
            "antigravity": "antigravity",
            "codex": "codex",
            "claude_cli": "claude",
            "opencode_cli": "opencode",
        }
        client_key = key_map.get(provider_id, "")
        return bool(client_key and self._mcp_clients.get(client_key, False))

    def _find_browser_hwnd(self) -> int:
        if self._preferred_hwnd and hasattr(self.uia, "list_open_windows"):
            try:
                for w in self.uia.list_open_windows():
                    if int(getattr(w, "hwnd", 0) or 0) == self._preferred_hwnd:
                        title_low = (getattr(w, "title", "") or "").lower()
                        if any(b in title_low for b in ("chrome", "edge", "firefox", "brave", "opera")):
                            return self._preferred_hwnd
            except Exception:
                pass
        order: list[str] = []
        if self._last_browser:
            order.append(self._last_browser.lower())
        for b in ("chrome", "edge", "firefox", "brave", "opera"):
            if b not in order:
                order.append(b)
        for b in order:
            hwnd = self._find_window_hwnd(b)
            if hwnd:
                return hwnd
        return 0

    def _find_window_hwnd(self, keyword: str) -> int:
        if not keyword or not hasattr(self.uia, "list_open_windows"):
            return 0
        key = keyword.strip().lower()
        try:
            for w in self.uia.list_open_windows():
                if key in (getattr(w, "title", "") or "").lower():
                    return int(getattr(w, "hwnd", 0) or 0)
        except Exception:
            pass
        return 0
    def note_foreground_window(self) -> None:
        if not hasattr(self.uia, "resolve_target_window"):
            return
        try:
            hwnd, _ = self.uia.resolve_target_window(preferred_hwnd=self._preferred_hwnd)
            if hwnd:
                self._preferred_hwnd = hwnd
        except Exception:
            pass

    def cancel_active(self) -> None:
        """Request immediate cancellation across both Codex and Antigravity active turns."""
        self._cancel_requested = True
        if self._codex is not None:
            self._codex.interrupt()
        if self._antigravity is not None:
            self._antigravity.interrupt()

    def clear_numbered_controls(self) -> None:
        self._last_numbered_controls = []
        self._last_numbered_ts = 0.0

    def warmup(self) -> None:
        """Pre-warm the active CLI connector in the background so the first command is snappy."""
        pref = self.config.provider.lower().strip()
        if pref in {"auto", "codex"}:
            self._get_codex().warmup()
        if pref == "antigravity":
            self._get_antigravity().warmup()

    def _effective_permission_mode(self) -> str:
        mode = (getattr(self.config, "permission_mode", "") or "").lower().strip()
        if mode in {"turbo", "auto", "request_review"}:
            return mode
        return "auto" if self.config.confirm_risky_actions else "turbo"

    def _needs_confirmation(self, act: AgentAction) -> bool:
        if self.confirm_callback is None:
            return False
        mode = self._effective_permission_mode()
        if mode == "turbo":
            return False
        if mode == "request_review":
            return act.action not in {"wait", "highlight", "zoom"}
        return bool(act.risky)

    def add_meeting_transcript(self, text: str) -> None:
        cleaned = text.strip()
        if cleaned:
            self.meeting_notes.append(cleaned)

    def _record_history(self, user_text: str, assistant_text: str) -> None:
        self._session_tasks.append(user_text)
        self.history.append({"role": "user", "content": user_text})
        if assistant_text:
            self.history.append({"role": "assistant", "content": assistant_text})
        # Always preserve at least the past 5 full conversations (10 messages) per session
        limit = max(10, int(self.config.history_window) * 2)
        if len(self.history) > limit:
            self.history = self.history[-limit:]

    def _save_activity(
        self,
        source: str,
        provider: str,
        prompt: str,
        reply: str,
        actions: list[str] | None = None,
        screenshot_b64: str = "",
    ) -> None:
        if self.activity_store is None:
            return
        self.activity_store.add(
            source,
            provider,
            prompt,
            reply,
            actions,
            screenshot_b64=screenshot_b64,
            redact=getattr(self.config, "redact_pii_in_history", True),
            save_screenshot=getattr(self.config, "save_screenshots_in_history", True),
        )

    def _session_state_summary(self) -> str:
        bits: list[str] = []
        if self._last_browser:
            bits.append(f"last_browser={self._last_browser}")
        if self._last_target:
            bits.append(f"last_opened={self._last_target}")
        if self._session_tasks:
            recent = list(self._session_tasks)[-5:]
            chain = " -> ".join(f'"{t}"' for t in recent)
            bits.append(f"session_turns=[{chain}]")
        return " | ".join(bits)

    def _is_browser_control_allowed(self) -> bool:
        if not getattr(self.config, "allow_internal_browser", False):
            return False
        if self.internal_browser is None:
            return False
        attr = getattr(self.internal_browser, "is_control_allowed", False)
        return bool(attr() if callable(attr) else attr)

    def _browser_pane_visible(self) -> bool:
        if self.internal_browser is None:
            return False
        vis_attr = getattr(self.internal_browser, "isVisible", None)
        visible_now = bool(vis_attr()) if callable(vis_attr) else False
        return visible_now or bool(getattr(self.config, "show_browser_pane", False))

    def _context_history(self) -> list[dict[str, str]]:
        # Minimum 5 user+assistant conversations (10 messages) even in Low-Token Mode
        hist_cap = max(10, 10 if self.config.low_token_mode else 20)
        note_cap = 5 if self.config.low_token_mode else 12
        ctx = list(self.history[-hist_cap:])
        summary = self._session_state_summary()
        if summary:
            ctx.append({"role": "system", "content": f"[Session Memory] {summary}"})
        if getattr(self.config, "agent_mode", False):
            ctx.append(
                {
                    "role": "system",
                    "content": (
                        "[Autonomous Agent Mode: ON] Continuously inspect fresh screenshots and execute steps "
                        "until the user's entire goal is truly achieved on screen. Keep done=false after "
                        "intermediate actions (app launches, navigation, dialogs, typing); set done=true ONLY "
                        "when the final target state is visible and complete."
                    ),
                }
            )
        if self._carried_steps:
            recent_steps = " -> ".join(list(self._carried_steps)[-6:])
            ctx.append(
                {
                    "role": "system",
                    "content": (
                        f"[Task Brain State — Carried Steps]: {recent_steps}. "
                        "Use completed steps cleanly when the user continues or refines a task."
                    ),
                }
            )
        if self.pin_ref_mode or self.pinned_references:
            ctx.append(
                {
                    "role": "system",
                    "content": build_pin_ref_prompt(self.config.agent_name),
                }
            )
        if self.pinned_references:
            lines = [
                f"- {r['label']} (captured {r['timestamp']}, window={r['window_title']!r}, file={r['path']})"
                for r in self.pinned_references[-8:]
            ]
            ctx.append(
                {
                    "role": "system",
                    "content": (
                        "[Pinned Design References — keep all of these in context while building/editing]\n"
                        + "\n".join(lines)
                    ),
                }
            )
        if self.plugin_store is not None:
            plugin_ctx = self.plugin_store.build_prompt_context()
            if plugin_ctx:
                ctx.append({"role": "system", "content": plugin_ctx})
        exec_mode = str(getattr(self.config, "execution_mode", "hybrid") or "hybrid").strip().lower()
        share_on = bool(getattr(self.config, "share_screen_in_conversation", True)) and exec_mode != "offline"
        if share_on and getattr(self.config, "enable_cdp", True) and not self._is_browser_control_allowed():
            cdp_dom = self.cdp.dom_summary(max_items=32)
            if cdp_dom:
                dom_items = ", ".join((cdp_dom.get("items") or [])[:24])
                ctx.append(
                    {
                        "role": "system",
                        "content": (
                            f"[Chrome CDP Live DOM] url={cdp_dom.get('url', '')} | "
                            f"title={cdp_dom.get('title', '')}"
                            + (f" | elements: {dom_items}" if dom_items else "")
                        ),
                    }
                )
        if self._is_browser_control_allowed():
            st: dict[str, Any] = {}
            if hasattr(self.internal_browser, "get_state"):
                try:
                    st = self.internal_browser.get_state() or {}
                except Exception:
                    st = {}
            items_txt = ", ".join((st.get("items") or [])[:12])
            ctx.append(
                {
                    "role": "system",
                    "content": (
                        f"[Veil Built-In Browser] control_allowed=True | "
                        f"url={st.get('url', '')} | title={st.get('title', '')}"
                        + (f" | elements: {items_txt}" if items_txt else "")
                        + ". Use this built-in browser for web/browser actions."
                    ),
                }
            )
        elif self._browser_pane_visible():
            ctx.append(
                {
                    "role": "system",
                    "content": (
                        "[Veil Built-In Browser] control_allowed=False. User has NOT allowed Veil control "
                        "over the built-in browser; do NOT automate Veil's built-in browser."
                    ),
                }
            )
        if self.meeting_notes:
            notes = "\n".join(f"- {line}" for line in list(self.meeting_notes)[-note_cap:])
            ctx.append(
                {
                    "role": "system",
                    "content": f"[Meeting audio heard from output device]\n{notes}",
                }
            )
        return ctx

    def _capture_shot(self) -> ScreenShot:
        mon_idx = max(1, int(getattr(self.config, "target_monitor", 1) or 1))
        max_edge, jpeg_q = (
            self.config.screenshot_profile()
            if hasattr(self.config, "screenshot_profile")
            else (1280, 78)
        )
        stream_on = bool(
            getattr(self.config, "continuous_screen_stream", False)
            or getattr(self.config, "agent_mode", False)
        )
        buf = getattr(self, "_frame_stream", None)
        if stream_on:
            from ..win32.screen import FrameStreamBuffer

            stream_fps = float(getattr(self.config, "screen_stream_fps", 2.5) or 2.5)
            if buf is None:
                buf = FrameStreamBuffer(self.screen, fps=stream_fps, max_frames=6)
                self._frame_stream = buf
            buf.configure(monitor_index=mon_idx, max_dim=max_edge, jpeg_quality=jpeg_q)
            if not buf.running:
                buf.start()
            cached = buf.latest(max_age_sec=1.5)
            if cached is not None:
                return cached
        elif buf is not None and buf.running:
            buf.stop()
        try:
            return self.screen.capture(monitor_index=mon_idx, max_edge=max_edge, jpeg_quality=jpeg_q)
        except TypeError:
            return self.screen.capture()

    def _inspect_controls(
        self,
        max_ctrl: int,
        shot: ScreenShot | None = None,
        timeout_sec: float = 0.28,
    ) -> tuple[str, list[UIAControl]]:
        mon_rect = (shot.left, shot.top, shot.width, shot.height) if shot is not None else None
        try:
            return self.uia.list_controls(
                max_controls=max_ctrl,
                timeout_sec=timeout_sec,
                preferred_hwnd=self._preferred_hwnd,
                monitor_rect=mon_rect,
            )
        except TypeError:
            return self.uia.list_controls(max_controls=max_ctrl, timeout_sec=timeout_sec)

    def _prepare_model_shot(self, shot: ScreenShot, controls: list[UIAControl]) -> ScreenShot:
        self._last_numbered_controls = list(controls)
        self._last_numbered_ts = time.monotonic()
        if getattr(self.config, "use_som_overlay", True) and controls and hasattr(shot, "with_som_badges"):
            try:
                _, jpeg_q = self.config.screenshot_profile()
                return shot.with_som_badges(controls, max_items=min(30, len(controls)), jpeg_quality=jpeg_q)
            except Exception:
                return shot
        return shot

    def _active_title(self) -> str:
        if hasattr(self.uia, "resolve_target_window"):
            try:
                _, title = self.uia.resolve_target_window(preferred_hwnd=self._preferred_hwnd)
                return title
            except Exception:
                pass
        if hasattr(self.uia, "foreground_info"):
            return self.uia.foreground_info()[1]
        return ""

    def all_provider_statuses(self) -> list[ProviderStatus]:
        eff = getattr(self.config, "thinking_effort", "medium")
        return [
            self._get_codex().status(),
            ClaudeCLIConnector(
                model=self.config.model,
                effort=eff,
                permission_mode=self._effective_permission_mode(),
                agent_name=self.config.agent_name,
            ).status(),
            OpenCodeCLIConnector(
                model=self.config.model,
                permission_mode=self._effective_permission_mode(),
                agent_name=self.config.agent_name,
            ).status(),
            AntigravityConnector(
                mode=self.config.antigravity_mode,
                model=self.config.model,
                api_key=self.config.resolve_api_key("gemini"),
                agent_name=self.config.agent_name,
                effort=eff,
            ).status(),
            OpenAICompatConnector(
                "gemini",
                api_key=self.config.resolve_api_key("gemini"),
                model=self.config.model,
                agent_name=self.config.agent_name,
                effort=eff,
            ).status(),
            OpenAICompatConnector(
                "openai",
                api_key=self.config.resolve_api_key("openai"),
                model=self.config.model,
                agent_name=self.config.agent_name,
                effort=eff,
            ).status(),
            OpenAICompatConnector(
                "openrouter",
                api_key=self.config.resolve_api_key("openrouter"),
                model=self.config.model,
                agent_name=self.config.agent_name,
                effort=eff,
            ).status(),
            OpenAICompatConnector(
                "ollama",
                model=self.config.ollama_model,
                ollama_url=self.config.ollama_url,
                agent_name=self.config.agent_name,
                effort=eff,
            ).status(),
        ]

    def discover_available_models(self, force_refresh: bool = False) -> list[dict[str, Any]]:
        """Query installed CLIs (agy, Codex, Claude) and local Ollama for real, non-invented model IDs."""
        statuses = self.all_provider_statuses()
        st_map = {s.id: s for s in statuses}
        models: list[dict[str, Any]] = [
            {
                "provider": "auto",
                "model": "",
                "title": "Auto (Best Available CLI)",
                "sub": "Uses active Codex / Claude / Antigravity / API",
                "available": any(s.available for s in statuses),
                "supports_effort": True,
            }
        ]

        # Real live Antigravity CLI models (exact IDs & labels returned by `agy models`)
        agy_ok = st_map.get("antigravity") and st_map["antigravity"].available
        if agy_ok:
            agy_models = list_agy_models(force_refresh=force_refresh)
            if agy_models:
                models.extend(agy_models)
            else:
                models.append(
                    {
                        "provider": "antigravity",
                        "model": "",
                        "title": "Google Antigravity (Default)",
                        "sub": st_map["antigravity"].detail,
                        "available": True,
                        "supports_effort": True,
                    }
                )
        else:
            models.append(
                {
                    "provider": "antigravity",
                    "model": "",
                    "title": "Google Antigravity CLI",
                    "sub": "Not detected",
                    "available": False,
                    "supports_effort": False,
                }
            )

        # Codex CLI (uses logged-in ChatGPT/Codex account default model; supports reasoning effort)
        codex_st = st_map.get("codex")
        models.append(
            {
                "provider": "codex",
                "model": "",
                "title": "Codex CLI (Account Default)",
                "sub": codex_st.detail if codex_st else "OpenAI Codex CLI",
                "available": bool(codex_st and codex_st.available),
                "supports_effort": True,
            }
        )

        # Claude CLI (only real CLI if installed)
        claude_st = st_map.get("claude_cli")
        models.append(
            {
                "provider": "claude_cli",
                "model": "",
                "title": "Claude CLI (Account Default)",
                "sub": claude_st.detail if claude_st else "Anthropic Claude CLI",
                "available": bool(claude_st and claude_st.available),
                "supports_effort": True,
            }
        )

        # OpenCode CLI (real `opencode models` discovery when installed)
        opencode_st = st_map.get("opencode_cli")
        if opencode_st and opencode_st.available:
            oc_models = list_opencode_models(force_refresh=force_refresh)
            if oc_models:
                models.extend(oc_models)
            else:
                models.append(
                    {
                        "provider": "opencode_cli",
                        "model": "",
                        "title": "OpenCode CLI (Default)",
                        "sub": opencode_st.detail,
                        "available": True,
                        "supports_effort": False,
                    }
                )
        else:
            models.append(
                {
                    "provider": "opencode_cli",
                    "model": "",
                    "title": "OpenCode CLI",
                    "sub": "Not detected",
                    "available": False,
                    "supports_effort": False,
                }
            )

        # Live Ollama models via /api/tags
        ollama_st = st_map.get("ollama")
        if ollama_st and ollama_st.available:
            try:
                import httpx

                with httpx.Client(timeout=1.5) as client:
                    r = client.get(f"{self.config.ollama_url.rstrip('/')}/api/tags")
                for m in (r.json().get("models") or []):
                    mname = str(m.get("name") or "").strip()
                    if mname:
                        models.append(
                            {
                                "provider": "ollama",
                                "model": mname,
                                "title": f"Ollama · {mname}",
                                "sub": "Local offline model",
                                "available": True,
                                "supports_effort": False,
                            }
                        )
            except Exception:
                pass
        else:
            models.append(
                {
                    "provider": "ollama",
                    "model": self.config.ollama_model,
                    "title": f"Ollama · {self.config.ollama_model}",
                    "sub": "Local Ollama not running",
                    "available": False,
                    "supports_effort": False,
                }
            )

        # Direct APIs (marked Ready only when API key is configured)
        for pid, default_m, label in (
            ("gemini", "gemini-2.5-flash", "Gemini API · 2.5 Flash"),
            ("gemini", "gemini-2.5-pro", "Gemini API · 2.5 Pro"),
            ("openai", "gpt-4.1-mini", "OpenAI API · GPT-4.1 Mini"),
            ("openrouter", "anthropic/claude-sonnet-4", "OpenRouter · Claude Sonnet"),
        ):
            st = st_map.get(pid)
            models.append(
                {
                    "provider": pid,
                    "model": default_m,
                    "title": label,
                    "sub": "API key ready" if (st and st.available) else "Add API key in Settings",
                    "available": bool(st and st.available),
                    "supports_effort": pid in {"gemini", "openai"},
                }
            )
        return models

    def _mcp_caller_env(self, provider_id: str) -> dict[str, str]:
        return {
            "VEIL_MCP_INTERNAL_TOKEN": self._mcp_internal_token,
            "VEIL_MCP_CALLER_ID": provider_id,
        }

    def _get_codex(self) -> CodexConnector:
        sm = getattr(self.config, "speech_mode", "all")
        pm = self._effective_permission_mode()
        _, codex_home, cmd_override = (
            self.config.resolve_codex_target() if hasattr(self.config, "resolve_codex_target") else ("", "", "")
        )
        if self._codex is None:
            self._codex = CodexConnector(
                model=self.config.model,
                low_token=self.config.low_token_mode,
                agent_name=self.config.agent_name,
                speech_mode=sm,
                permission_mode=pm,
                extra_env=self._mcp_caller_env("codex"),
                codex_home=codex_home,
                command_override=cmd_override,
            )
        else:
            self._codex.low_token = self.config.low_token_mode
            self._codex.agent_name = self.config.agent_name
            self._codex.model = self.config.model
            self._codex.speech_mode = sm
            self._codex.permission_mode = pm
            self._codex.codex_home = codex_home
            self._codex.command_override = cmd_override
        self._codex.workspace_dir = getattr(self.config, "workspace_dir", "")
        return self._codex

    @staticmethod
    def _is_codex_quota_error(exc: Exception) -> bool:
        low = str(exc).lower()
        return any(
            k in low
            for k in ("usage limit", "rate limit", "quota", "429", "too many requests", "limit reached", "exceeded")
        )

    def _rotate_codex_profile(self) -> str | None:
        profiles = [
            str(p.get("name") or "").strip()
            for p in (getattr(self.config, "codex_profiles", None) or [])
            if isinstance(p, dict) and str(p.get("name") or "").strip()
        ]
        if not profiles:
            return None
        cur = (getattr(self.config, "codex_active_profile", "") or "").strip()
        cur_low = cur.lower()
        idx = next((i for i, n in enumerate(profiles) if n.lower() == cur_low), -1)
        next_name = profiles[(idx + 1) % len(profiles)]
        if next_name.lower() == cur_low and len(profiles) == 1:
            return None
        self.config.codex_active_profile = next_name
        try:
            self.config.save()
        except Exception:
            pass
        if self._codex is not None:
            try:
                self._codex.close()
            except Exception:
                pass
            self._codex = None
        return next_name

    def select_provider(self):
        pref = self.config.provider.lower().strip()
        if pref != "auto":
            return self._build_provider(pref)
        for candidate in ("codex", "claude_cli", "opencode_cli", "antigravity", "gemini", "openai", "openrouter", "ollama"):
            prov = self._build_provider(candidate)
            if prov.status().available:
                return prov
        raise RuntimeError(
            "No AI backend is active yet. Sign into Codex CLI, Claude CLI, OpenCode CLI, Antigravity, start Ollama, or add an API key."
        )

    def _candidate_providers(self) -> list:
        first = self.select_provider()
        cands: list = []
        fast_m = (getattr(self.config, "fast_model", "") or "").strip()
        pref_id = getattr(first, "id", "")
        # 3-Tier routing: if fast_model is configured and distinct, try Tier-1 fast model first,
        # then escalate automatically to Tier-2 primary model on ambiguity/error.
        if fast_m and fast_m != getattr(first, "model", "") and pref_id in {"gemini", "openai", "openrouter", "codex", "claude_cli", "opencode_cli", "antigravity"}:
            try:
                tier1 = self._build_provider(pref_id, model_override=fast_m)
                cands.append(tier1)
            except Exception:
                pass
        cands.append(first)
        if self.config.provider.lower().strip() == "auto":
            for candidate in ("codex", "claude_cli", "opencode_cli", "antigravity", "gemini", "openai", "openrouter", "ollama"):
                if candidate == pref_id:
                    continue
                prov = self._build_provider(candidate)
                if prov.status().available:
                    cands.append(prov)
        return cands

    def prewarm_visual_context(self) -> None:
        """Read-only preparation during partial speech: track window and keep local frame cache warm."""
        self.note_foreground_window()
        if not getattr(self.config, "share_screen_in_conversation", True):
            return
        if getattr(self.config, "continuous_screen_stream", False) or getattr(self.config, "agent_mode", False):
            try:
                self._capture_shot()
            except Exception:
                pass

    def _get_antigravity(self) -> AntigravityConnector:
        sm = getattr(self.config, "speech_mode", "all")
        if self._antigravity is None:
            self._antigravity = AntigravityConnector(
                mode=self.config.antigravity_mode,
                model=self.config.model,
                api_key=self.config.resolve_api_key("gemini"),
                low_token=self.config.low_token_mode,
                permission_mode=self._effective_permission_mode(),
                agent_name=self.config.agent_name,
                effort=getattr(self.config, "thinking_effort", "medium"),
                speech_mode=sm,
                extra_env=self._mcp_caller_env("antigravity"),
            )
        else:
            self._antigravity.mode = self.config.antigravity_mode
            self._antigravity.model = self.config.model
            self._antigravity.api_key = self.config.resolve_api_key("gemini")
            self._antigravity.low_token = self.config.low_token_mode
            self._antigravity.permission_mode = self._effective_permission_mode()
            self._antigravity.agent_name = self.config.agent_name
            self._antigravity.effort = getattr(self.config, "thinking_effort", "medium")
            self._antigravity.speech_mode = sm
        self._antigravity.workspace_dir = getattr(self.config, "workspace_dir", "")
        return self._antigravity

    def _build_provider(self, name: str, model_override: str | None = None):
        chosen_model = self.config.model if model_override is None else model_override
        eff = getattr(self.config, "thinking_effort", "medium")
        ws_dir = getattr(self.config, "workspace_dir", "")
        if name == "codex":
            if model_override is not None:
                _, codex_home, cmd_override = (
                    self.config.resolve_codex_target() if hasattr(self.config, "resolve_codex_target") else ("", "", "")
                )
                prov = CodexConnector(
                    model=chosen_model,
                    low_token=self.config.low_token_mode,
                    agent_name=self.config.agent_name,
                    speech_mode=getattr(self.config, "speech_mode", "all"),
                    permission_mode=self._effective_permission_mode(),
                    extra_env=self._mcp_caller_env("codex"),
                    codex_home=codex_home,
                    command_override=cmd_override,
                )
                prov.workspace_dir = ws_dir
                return prov
            return self._get_codex()
        if name == "claude_cli":
            prov = ClaudeCLIConnector(
                model=chosen_model,
                effort=eff,
                low_token=self.config.low_token_mode,
                permission_mode=self._effective_permission_mode(),
                agent_name=self.config.agent_name,
                extra_env=self._mcp_caller_env("claude_cli"),
            )
            prov.workspace_dir = ws_dir
            return prov
        if name == "opencode_cli":
            prov = OpenCodeCLIConnector(
                model=chosen_model,
                low_token=self.config.low_token_mode,
                permission_mode=self._effective_permission_mode(),
                agent_name=self.config.agent_name,
                extra_env=self._mcp_caller_env("opencode_cli"),
            )
            prov.workspace_dir = ws_dir
            return prov
        if name == "antigravity":
            if model_override is not None:
                return AntigravityConnector(
                    mode=self.config.antigravity_mode,
                    model=chosen_model,
                    api_key=self.config.resolve_api_key("gemini"),
                    low_token=self.config.low_token_mode,
                    permission_mode=self._effective_permission_mode(),
                    agent_name=self.config.agent_name,
                    effort=eff,
                    extra_env=self._mcp_caller_env("antigravity"),
                )
            return self._get_antigravity()
        if name in ("gemini", "openai", "openrouter"):
            return OpenAICompatConnector(
                name,
                api_key=self.config.resolve_api_key(name),
                model=chosen_model,
                low_token=self.config.low_token_mode,
                agent_name=self.config.agent_name,
                effort=eff,
            )
        if name == "ollama":
            return OpenAICompatConnector(
                "ollama",
                model=model_override or self.config.ollama_model,
                ollama_url=self.config.ollama_url,
                low_token=self.config.low_token_mode,
                agent_name=self.config.agent_name,
                effort=eff,
            )
        raise ValueError(f"Unknown provider: {name}")

    def answer_meet_question(self, transcript: str) -> str:
        """Fast text-only Meet / Mock-Interview response using MEET_AGENT.md."""
        q = (transcript or "").strip()
        if not q:
            return ""
        self.add_meeting_transcript(q)
        candidates = self._candidate_providers()
        last_err: Exception | None = None
        for provider in candidates:
            if not hasattr(provider, "answer_meet"):
                continue
            try:
                ans = provider.answer_meet(q, recent_notes=list(self.meeting_notes))
                if ans:
                    self._save_activity("Meeting Q&A", provider.name, q, ans, ["meet_qa"], screenshot_b64="")
                    return ans
            except Exception as exc:
                last_err = exc
                continue
        if last_err is not None:
            raise last_err
        return ""

    def _emit_step(
        self,
        task_id: str,
        title: str,
        status: str,
        step_num: int,
        total_steps: int,
        detail: str = "",
        started_at: float = 0.0,
    ) -> None:
        if self.step_callback is None:
            return
        try:
            self.step_callback(
                {
                    "task_id": task_id,
                    "title": title,
                    "status": status,
                    "step": step_num,
                    "total": total_steps,
                    "detail": detail,
                    "started_at": started_at or time.time(),
                    "elapsed_sec": max(0, int(time.time() - started_at)) if started_at else 0,
                }
            )
        except Exception:
            pass

    def run_macro_by_id(
        self,
        macro_id: str,
        source: str = "Macro",
        params: dict[str, str] | None = None,
    ) -> ExecutionResult:
        if self.macro_store is None:
            return ExecutionResult(reply="No macro store configured.")
        macro = self.macro_store.get(macro_id)
        if macro is None:
            return ExecutionResult(reply=f"Macro '{macro_id}' not found.")
        rendered_steps = macro.render_steps(params) if hasattr(macro, "render_steps") else macro.steps
        labels: list[str] = []
        active_win = self._active_title()
        for raw_step in rendered_steps:
            if self._cancel_requested:
                return ExecutionResult(reply=f"Macro '{macro.name}' stopped.")
            act = AgentAction(
                action=str(raw_step.get("action") or ""),
                x=raw_step.get("x"),
                y=raw_step.get("y"),
                w=raw_step.get("w"),
                h=raw_step.get("h"),
                text=str(raw_step.get("text") or ""),
                shortcut=str(raw_step.get("shortcut") or ""),
                target=str(raw_step.get("target") or ""),
                delta=int(raw_step.get("delta") or 0),
                risky=bool(raw_step.get("risky", False)),
                reason=str(raw_step.get("reason") or ""),
            )
            if self._needs_confirmation(act):
                desc = act.reason or f"{act.action} {act.target or act.text or ''}".strip()
                if not self.confirm_callback(desc):
                    return ExecutionResult(reply=f"Macro '{macro.name}' cancelled.")
            labels.append(f"{act.action}({act.target or act.shortcut or act.text or act.delta})")
            self._execute_action(act, shot=None, active_window=active_win)
            if act.action in {"open", "open_in_browser"}:
                time.sleep(0.65)
            elif act.action == "press" and act.shortcut.lower() in {"enter", "ctrl+f", "ctrl+l", "ctrl+v"}:
                time.sleep(0.25)
            else:
                time.sleep(0.08)
        self.macro_store.bump_run_count(macro.id)
        reply = f"Ran macro '{macro.name}' ({len(rendered_steps)} steps)."
        self._record_history(f"run macro {macro.name}", reply)
        self._save_activity(source, "Macro (0ms)", f"run macro {macro.name}", reply, labels)
        return ExecutionResult(reply=reply)

    def _run_direct_terminal_command(self, shell_cmd: str, raw_prompt: str, source: str) -> ExecutionResult:
        """Execute a direct `!cmd` / `$ cmd` terminal command in the active workspace with zero LLM delay."""
        import os
        import subprocess
        from ..win32.subprocess_util import no_window_kwargs

        ws_dir = (getattr(self.config, "workspace_dir", "") or "").strip()
        cwd = ws_dir if (ws_dir and os.path.isdir(ws_dir)) else None
        try:
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-Command", shell_cmd],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=60,
                cwd=cwd,
                **no_window_kwargs(),
            )
            out = (proc.stdout or "").rstrip()
            err = (proc.stderr or "").rstrip()
            combined = "\n".join(part for part in (out, err) if part).strip()
            if not combined:
                combined = f"(exit code {proc.returncode})"
            elif len(combined) > 12000:
                combined = combined[:12000] + "\n... (output truncated)"
            if self.stream_callback is not None:
                try:
                    self.stream_callback(combined)
                except Exception:
                    pass
            self._record_history(raw_prompt, combined)
            self._save_activity(source, "Terminal (0ms)", raw_prompt, combined, [f"shell({shell_cmd[:48]})"])
            return ExecutionResult(reply=combined)
        except subprocess.TimeoutExpired:
            msg = f"Command timed out after 60s: {shell_cmd}"
            self._record_history(raw_prompt, msg)
            self._save_activity(source, "Terminal", raw_prompt, msg, [f"shell({shell_cmd[:48]})"])
            return ExecutionResult(reply=msg, verified=False)
        except Exception as exc:
            msg = f"Terminal error: {exc}"
            self._record_history(raw_prompt, msg)
            self._save_activity(source, "Terminal", raw_prompt, msg, [f"shell({shell_cmd[:48]})"])
            return ExecutionResult(reply=msg, verified=False)

    def _build_harness_header(self, *, exec_mode: str, mcp_active: bool, source: str) -> str:
        """Build a concise, self-describing master prompt with user/agent identity and all connected MCPs & RAGs."""
        agent_who = (getattr(self.config, "agent_name", "Veil") or "Veil").strip()
        speech_mode = (getattr(self.config, "speech_mode", "all") or "all").strip()
        ws_dir = (getattr(self.config, "workspace_dir", "") or "").strip()

        first = (getattr(self.config, "profile_first_name", "") or "").strip()
        last = (getattr(self.config, "profile_last_name", "") or "").strip()
        nick = (getattr(self.config, "user_nickname", "") or "").strip()
        full_name = " ".join(x for x in (first, last) if x).strip()
        if full_name:
            addr = f"{nick} / sir" if (nick and nick.lower() != "sir") else "sir"
            who_line = f"Hi, this is {full_name} (you may address him as {addr}). Your name is {agent_who}."
        elif nick:
            who_line = f"Hi, this is {nick} (you may address him as {nick} / sir). Your name is {agent_who}."
        else:
            who_line = f"Your name is {agent_who}."

        ext_plugins: list[str] = []
        if self.plugin_store is not None:
            try:
                ext_plugins = [p.name for p in self.plugin_store.enabled_plugins() if getattr(p, "name", "")]
            except Exception:
                ext_plugins = []

        mcp_details: list[dict[str, str]] = []
        installed_skills: list[str] = []
        try:
            from ..mcp_installer import list_attached_mcp_details, list_installed_skills

            mcp_details = list_attached_mcp_details()
            installed_skills = list_installed_skills()
        except Exception:
            mcp_details = []
            installed_skills = []

        builtin_tools: list[str] = [
            "- Calling / Phone (veil_call_user / call_user): ring the user's phone, send urgent notifications, or end calls via CallVeil.",
            "- Messaging & Prompts (veil_notify, veil_ask_user): send desktop/phone alerts or ask a quick question.",
            (
                "- Desktop & Browser Control: DISABLED in Offline mode."
                if exec_mode == "offline"
                else "- Desktop & Browser Control (veil_screenshot, veil_ui_controls, veil_desktop_act, veil_cdp_eval): inspect screen/UI, click/type/open apps, and control Chrome/Edge."
            ),
            "- RAG Memory & Profile (veil_memory_search, veil_memory_remember, veil_memory_forget, veil_get_profile): search/store long-term SurrealDB RAG facts and read the user's profile.",
        ]
        external_lines = [f"- {d['name']}: {d['description']}" for d in mcp_details if d.get("name")]
        total_tools = len(builtin_tools) + len(external_lines)

        channel_note = (
            f"3. Persona & Voice Channel: You are talking live with the user via Veil ({source}) — "
            f"act naturally, sharply, and concisely like Jarvis / Friday from Iron Man (1-2 crisp spoken sentences, no markdown or URLs)."
            if source in {"Voice", "CallVeil"}
            else f"3. Persona & CLI Chat Channel: You are in Veil's direct CLI chat terminal as {agent_who} — "
            "respond immediately and naturally like a native CLI."
        )
        meta_bits = [f"Mode: {exec_mode.upper()}", f"Speech: {speech_mode}"]
        if ws_dir:
            meta_bits.append(f"Workspace: {ws_dir}")
        if installed_skills:
            meta_bits.append(f"Skills: {', '.join(installed_skills)}")
        if ext_plugins:
            meta_bits.append(f"Plugins: {', '.join(ext_plugins)}")

        lines = [
            f"[Veil Harness | {' | '.join(meta_bits)}]",
            f"1. Personal Context & SurrealDB RAG: {who_line} Access personal context & SurrealDB memory (`veil_get_profile`, `veil_memory_*`) whenever needed.",
            f"2. Connected MCPs & Tools ({total_tools} active):",
            *builtin_tools,
            *external_lines,
            channel_note,
        ]
        return "\n".join(lines)

    def run_command(self, text: str, source: str = "Text") -> ExecutionResult:
        cmd_text = text.strip()
        if not cmd_text:
            return ExecutionResult(reply="")

        self._cancel_requested = False

        # Direct terminal command execution in the non-conversation chat window (`!cmd` or `$ cmd`).
        if source == "Text" and (cmd_text.startswith("!") or cmd_text.startswith("$ ")):
            shell_cmd = cmd_text[1:].strip()
            if shell_cmd:
                return self._run_direct_terminal_command(shell_cmd, raw_prompt=cmd_text, source=source)

        # Inline "new task <rest>" wipes session memory before running the fresh command!
        m_new = _NEW_TASK_PREFIX.match(cmd_text)
        if m_new:
            self.reset_session()
            cmd_text = (m_new.group(1) or "").strip()
            if not cmd_text:
                return ExecutionResult(reply="Started a new task session. Memory cleared.", ui_command="new_task")

        # Voice/text auto-capture: if the user mentions taking this as a reference mid-prompt,
        # silently capture & pin it right now so zero button click is ever needed.
        if _AUTO_REF_RE.search(cmd_text) and len(cmd_text.split()) > 6:
            try:
                self.pin_reference(label=cmd_text[:48])
            except Exception:
                pass

        # Built-in Veil Browser explicit refusal guard when user has NOT toggled Veil Control ON
        low_cmd = cmd_text.lower()
        if (
            any(tok in low_cmd for tok in ("in veil browser", "inside veil browser", "veil's browser", "built-in browser"))
            and not self._is_browser_control_allowed()
        ):
            msg = (
                "Veil Control for the built-in browser is currently OFF. "
                "Toggle 'Veil Control: Off' to Allowed in the browser toolbar first."
            )
            self._record_history(cmd_text, msg)
            self._save_activity(source, "Permission Gate", cmd_text, msg, [])
            return ExecutionResult(reply=msg)

        # Macro saving / replaying (/macro <name>, "run macro <name>", "save macro as <name>", "convert this into a macro")
        if self.macro_store is not None:
            m_save = re.match(
                r"^(?:(?:save|record)\s+(?:last\s+)?macro\s+(?:as|named)|convert\s+(?:this|last(?:\s+task)?)\s+(?:to|into)\s+(?:a\s+)?macro(?:\s+(?:as|named))?)\s*(.*)$",
                cmd_text,
                flags=re.IGNORECASE,
            )
            if m_save:
                m_name = (m_save.group(1) or "").strip().strip("'\"") or "Routine Macro"
                if not self._last_recorded_actions:
                    return ExecutionResult(reply="Run a multi-step task first, then say 'save macro as <name>'.")
                saved = self.macro_store.save_macro(
                    name=m_name,
                    steps=self._last_recorded_actions,
                    description=f"Recorded workflow ({len(self._last_recorded_actions)} steps)",
                )
                return ExecutionResult(reply=f"Saved zero-LLM macro '{saved.name}' with {len(saved.steps)} steps.")
            m_run_macro = re.match(r"^(?:/macro\s+|run\s+macro\s+)(.+)$", cmd_text, flags=re.IGNORECASE)
            if m_run_macro:
                return self.run_macro_by_id(m_run_macro.group(1).strip().strip("'\""), source=source)

        # Universal slash plugin invocation (/plugin-id [args]) across all CLIs/providers
        if cmd_text.startswith("/") and self.plugin_store is not None:
            parts = cmd_text[1:].strip().split(None, 1)
            if parts:
                pid = parts[0]
                p_args = parts[1].strip() if len(parts) > 1 else ""
                plugin = self.plugin_store.get(pid)
                if plugin is not None:
                    if not plugin.enabled:
                        return ExecutionResult(reply=f"Plugin '{plugin.name}' is currently disabled.")
                    if plugin.command:
                        out = self.plugin_store.run_plugin(plugin.id, p_args)
                        self._record_history(cmd_text, out)
                        self._save_activity(source, f"Plugin ({plugin.id})", cmd_text, out, [f"run_plugin({plugin.id})"])
                        return ExecutionResult(reply=out)
                    if plugin.instructions:
                        cmd_text = (
                            f"[Using plugin '{plugin.name}']\n"
                            f"Instructions: {plugin.instructions}\n"
                            + (f"Task input: {p_args}" if p_args else "Execute this plugin task cleanly.")
                        )

        self._call_after_done: str | None = None
        is_pure_call = len(cmd_text.split()) <= 10 and not _ACTION_VERB_RE.search(
            re.sub(r"\b(?:call|ring|notify|ping|send\s+(?:me\s+)?(?:a\s+)?notification)\b", "", cmd_text, flags=re.IGNORECASE)
        )
        if re.search(r"\b(?:call|ring)\s+(?:me|on\s+my\s+phone|my\s+phone)\b|\bgive\s+me\s+a\s+call\b", cmd_text, flags=re.IGNORECASE):
            if is_pure_call:
                from ..call_agent import CallVeilClient

                cv = self.callveil if self.callveil is not None else CallVeilClient(self.config)
                res = cv.ring_phone("Veil is calling you", mode="ring")
                delivered = bool(res.get("ok")) and int(res.get("notified", 1) or 0) > 0
                reply = "Calling your phone now." if delivered else str(res.get("message") or "Couldn't reach your phone right now.")
                self._record_history(cmd_text, reply)
                self._save_activity(source, "CallVeil", cmd_text, reply, ["veil_call_user(ring)"])
                return ExecutionResult(reply=reply)
            self._call_after_done = "ring"
        elif re.search(r"\b(?:send\s+(?:me\s+)?(?:a\s+)?notification|notify\s+(?:me|my\s+phone)|ping\s+(?:me|my\s+phone)|test\s+notification)\b", cmd_text, flags=re.IGNORECASE):
            if is_pure_call:
                from ..call_agent import CallVeilClient

                cv = self.callveil if self.callveil is not None else CallVeilClient(self.config)
                res = cv.ring_phone("Notification from Veil", mode="notify")
                delivered = bool(res.get("ok")) and int(res.get("notified", 1) or 0) > 0
                reply = "Sent a notification to your phone." if delivered else str(res.get("message") or "Couldn't send the phone notification.")
                self._record_history(cmd_text, reply)
                self._save_activity(source, "CallVeil", cmd_text, reply, ["veil_call_user(notify)"])
                return ExecutionResult(reply=reply)
            self._call_after_done = "notify"

        active_win = self._active_title()
        local = match_local_command(
            cmd_text,
            active_window=active_win,
            last_browser=self._last_browser,
        )
        if local.handled:
            if local.ui_command == "new_task":
                self.reset_session()
                return ExecutionResult(reply=local.reply, ui_command="new_task")
            if local.ui_command == "show_numbers":
                shot = self._capture_shot()
                _, controls = self._inspect_controls(max_ctrl=50, shot=shot, timeout_sec=0.4)
                self._last_numbered_controls = controls
                self._last_numbered_ts = time.monotonic()
                reply = f"Showing {len(controls)} controls." if controls else "No interactive controls found."
                self._record_history(cmd_text, reply)
                self._save_activity(source, "Local", cmd_text, reply, ["show_numbers"])
                return ExecutionResult(reply=reply, ui_command="show_numbers", overlay_controls=controls)
            if local.ui_command:
                return ExecutionResult(reply=local.reply, ui_command=local.ui_command)
            if local.actions:
                action_labels: list[str] = []
                local_failed = False
                for act in local.actions:
                    if self._needs_confirmation(act):
                        desc = act.reason or f"{act.action} {act.target or act.shortcut or act.text or ''}".strip()
                        if not self.confirm_callback(desc):
                            self._record_history(cmd_text, "Action cancelled.")
                            return ExecutionResult(reply="Action cancelled.")
                    action_labels.append(f"{act.action}({act.target or act.shortcut or act.text or act.delta})")
                    try:
                        msg = self._execute_action(act, shot=None, active_window=active_win)
                        if msg and act.action in {"click_control", "click_number", "open", "open_in_browser"}:
                            local.reply = msg
                    except (FileNotFoundError, OSError, RuntimeError):
                        # Fall straight through to the AI brain with screen capture instead of giving up!
                        local_failed = True
                        break
                if not local_failed:
                    self._record_history(cmd_text, local.reply)
                    self._save_activity(source, "Local Fast-Path", cmd_text, local.reply, action_labels)
                    return ExecutionResult(reply=local.reply)

        candidates = self._candidate_providers()
        ctx_history = self._context_history()
        mcp_active = self._is_mcp_active_for(getattr(candidates[0], "id", "") if candidates else "")

        max_ctrl = 25 if self.config.low_token_mode else 45
        if self.pin_ref_mode or (getattr(self.config, "agent_mode", False) and not mcp_active):
            steps = max(300, int(self.config.max_agent_steps))
        elif getattr(self.config, "agent_mode", False):
            steps = max(25, int(self.config.max_agent_steps))
        elif _is_multi_step_task(cmd_text):
            steps = max(12, int(self.config.max_agent_steps))
        else:
            steps = (
                min(6, int(self.config.max_agent_steps))
                if self.config.low_token_mode
                else max(1, int(self.config.max_agent_steps))
            )

        last_err: Exception | None = None
        fast_m = (getattr(self.config, "fast_model", "") or "").strip()
        has_tier1_fast = bool(fast_m and len(candidates) > 1 and getattr(candidates[0], "model", "") == fast_m)
        for idx, provider in enumerate(candidates):
            try:
                try:
                    res = self._run_with_provider(provider, cmd_text, source, ctx_history, max_ctrl, steps)
                except Exception as first_exc:
                    if (
                        getattr(provider, "id", "") == "codex"
                        and getattr(self.config, "codex_auto_failover", True)
                        and self._is_codex_quota_error(first_exc)
                    ):
                        next_prof = self._rotate_codex_profile()
                        if next_prof:
                            if self.status_callback:
                                self.status_callback(f"Codex limit reached — switching to {next_prof}…")
                            res = self._run_with_provider(self._get_codex(), cmd_text, source, ctx_history, max_ctrl, steps)
                        else:
                            raise
                    else:
                        raise
                # Tier 1 -> Tier 2 escalation ONLY when fast_model was explicitly tried first;
                # never re-run a normal completed reply across multiple backup CLIs in `auto` mode.
                if (
                    idx == 0
                    and (has_tier1_fast or getattr(candidates[0], "id", "") == "tier1")
                    and idx + 1 < len(candidates)
                    and not res.verified
                    and not self._cancel_requested
                ):
                    if self.status_callback:
                        self.status_callback(f"Escalating to {candidates[idx + 1].name}…")
                    continue
                return res
            except Exception as exc:
                last_err = exc
                if self._cancel_requested or idx + 1 >= len(candidates):
                    raise
                if self.status_callback:
                    self.status_callback(f"Switching fallback ({candidates[idx + 1].name})…")
        if last_err is not None:
            raise last_err
        return ExecutionResult(reply="Done.")

    def _run_with_provider(
        self,
        provider,
        cmd_text: str,
        source: str,
        ctx_history: list[dict[str, str]],
        max_ctrl: int,
        steps: int,
    ) -> ExecutionResult:
        needs_action = _looks_like_action_request(cmd_text)
        multi_step = _is_multi_step_task(cmd_text)
        use_delta = bool(getattr(self.config, "delta_uia_trees", True))
        self._active_task_seq += 1
        task_id = f"task-{self._active_task_seq}"
        task_title = cmd_text.strip().splitlines()[0][:52]
        task_started = time.time()
        max_secs = max(60, int(getattr(self.config, "max_agent_minutes", 60) or 60) * 60)
        override_px = 220 if (getattr(self.config, "agent_mode", False) or self.pin_ref_mode) else 75
        last_veil_cursor = _get_cursor_pos()

        # Zero-PII task & turn latency instrumentation
        perf: dict[str, Any] = {
            "provider": getattr(provider, "id", ""),
            "provider_name": getattr(provider, "name", ""),
            "backend": "",
            "model": getattr(provider, "model", "") or "",
            "flags": [],
            "capture_ms": 0.0,
            "uia_ms": 0.0,
            "first_event_ms": None,
            "model_ms": 0.0,
            "turns": 0,
            "actions": 0,
            "total_ms": 0.0,
            "stream_error": "",
        }
        had_on_progress = hasattr(provider, "on_progress")
        prev_on_progress = getattr(provider, "on_progress", None)
        if had_on_progress and self.status_callback is not None:
            provider.on_progress = self.status_callback
        had_on_stream = hasattr(provider, "on_stream")
        prev_on_stream = getattr(provider, "on_stream", None)
        if had_on_stream and self.stream_callback is not None:
            provider.on_stream = self.stream_callback

        def _finalize_perf(action_count: int = 0) -> dict[str, Any]:
            perf["total_ms"] = round((time.time() - task_started) * 1000.0, 1)
            perf["actions"] = int(action_count)
            if not perf["backend"]:
                perf["backend"] = getattr(provider, "last_backend", "") or getattr(provider, "id", "")
            if getattr(provider, "last_model", ""):
                perf["model"] = getattr(provider, "last_model", "")
            if getattr(provider, "last_flags", None):
                perf["flags"] = list(getattr(provider, "last_flags", []))
            if getattr(provider, "last_stream_error", ""):
                perf["stream_error"] = str(getattr(provider, "last_stream_error", ""))
            try:
                from ..config import default_config_dir

                perf_path = default_config_dir() / "perf.jsonl"
                perf_path.parent.mkdir(parents=True, exist_ok=True)
                with open(perf_path, "a", encoding="utf-8") as f:
                    f.write(json.dumps({"ts": time.strftime("%Y-%m-%d %H:%M:%S"), **perf}) + "\n")
            except Exception:
                pass
            return perf

        self._emit_step(task_id, task_title, "running", 1, steps, f"Starting with {provider.name}", task_started)

        try:
            return self._run_with_provider_loop(
                provider,
                cmd_text,
                source,
                ctx_history,
                max_ctrl,
                steps,
                task_id,
                task_title,
                task_started,
                max_secs,
                override_px,
                last_veil_cursor,
                needs_action,
                multi_step,
                use_delta,
                perf,
                _finalize_perf,
            )
        finally:
            if had_on_progress:
                provider.on_progress = prev_on_progress
            if had_on_stream:
                provider.on_stream = prev_on_stream

    def _run_with_provider_loop(
        self,
        provider,
        cmd_text: str,
        source: str,
        ctx_history: list[dict[str, str]],
        max_ctrl: int,
        steps: int,
        task_id: str,
        task_title: str,
        task_started: float,
        max_secs: int,
        override_px: int,
        last_veil_cursor: tuple[int, int] | None,
        needs_action: bool,
        multi_step: bool,
        use_delta: bool,
        perf: dict[str, Any],
        _finalize_perf: Callable[[], dict[str, Any]],
    ) -> ExecutionResult:
        last_reply = ""
        last_shot_b64 = ""
        executed_labels: list[str] = []
        recorded_dicts: list[dict[str, Any]] = []
        highlight: tuple[int, int, int, int, str] | None = None
        pending_zoom_shot: ScreenShot | None = None
        step_feedback: str = ""
        multi_step_retries = 0
        empty_action_retries = 0
        prev_uia_win = ""
        prev_uia_ctrls: list[UIAControl] | None = None
        prev_turn_sig: tuple[str, ...] | None = None
        stagnant_turns = 0

        for step_idx in range(steps):
            actions_before_turn = len(executed_labels)
            if self._cancel_requested:
                self._emit_step(task_id, task_title, "cancelled", step_idx + 1, steps, "Stopped by user", task_started)
                return ExecutionResult(reply="Stopped.", perf=_finalize_perf(len(executed_labels)))
            if (time.time() - task_started) > max_secs:
                self._emit_step(
                    task_id,
                    task_title,
                    "done",
                    step_idx + 1,
                    steps,
                    "Reached autonomous time budget",
                    task_started,
                )
                return ExecutionResult(
                    reply=last_reply or "Paused after reaching autonomous time budget.",
                    highlight_box=highlight,
                    verified=bool(executed_labels),
                    perf=_finalize_perf(len(executed_labels)),
                )
            if (
                step_idx > 0
                and getattr(self.config, "hardware_override_pause", True)
                and str(getattr(self.config, "execution_mode", "hybrid") or "hybrid").strip().lower() == "streaming"
                and last_veil_cursor is not None
            ):
                now_cursor = _get_cursor_pos()
                if now_cursor is not None:
                    dx = abs(now_cursor[0] - last_veil_cursor[0])
                    dy = abs(now_cursor[1] - last_veil_cursor[1])
                    if dx > override_px or dy > override_px:
                        self._emit_step(
                            task_id,
                            task_title,
                            "cancelled",
                            step_idx + 1,
                            steps,
                            "Paused — physical mouse override detected",
                            task_started,
                        )
                        return ExecutionResult(reply="Paused — detected manual mouse movement.")

            if self.status_callback:
                self.status_callback(f"Thinking ({provider.name})…" if step_idx == 0 else f"Step {step_idx + 1}/{steps}…")
            self._emit_step(
                task_id,
                task_title,
                "running",
                step_idx + 1,
                steps,
                f"Step {step_idx + 1}: Inspecting screen & planning ({provider.name})",
                task_started,
            )

            if re.match(r"^(?:1[\s-]*on[\s-]*1(?:\s+mode)?|one[\s-]*on[\s-]*one(?:\s+mode)?|stop\s+sharing\s+screen|no\s+screenshots?)$", cmd_text, flags=re.IGNORECASE):
                self.config.share_screen_in_conversation = False
                self.config.save()
                return ExecutionResult(reply="1-on-1 conversation mode on — no screenshots will be shared.")
            if re.match(r"^(?:share\s+screen(?:\s+again)?|resume\s+screen\s+sharing)$", cmd_text, flags=re.IGNORECASE):
                self.config.share_screen_in_conversation = True
                self.config.save()
                return ExecutionResult(reply="Screen sharing in conversation resumed.")

            mcp_active = self._is_mcp_active_for(getattr(provider, "id", ""))
            exec_mode = str(getattr(self.config, "execution_mode", "hybrid") or "hybrid").strip().lower()
            share_screen = bool(getattr(self.config, "share_screen_in_conversation", True)) and exec_mode != "offline"
            call_chat_only = source == "CallVeil" and not needs_action
            # In Hybrid mode with Veil MCP active, skip pre-turn screenshot/UIA capture on step 0
            # so Antigravity/Codex starts in <5ms like native CLI and calls veil_screenshot only if needed.
            skip_precapture_for_mcp = (
                mcp_active
                and exec_mode == "hybrid"
                and step_idx == 0
                and not step_feedback
                and pending_zoom_shot is None
                and not self.pin_ref_mode
                and not bool(getattr(self.config, "continuous_screen_stream", False))
            )
            use_visual = share_screen and not call_chat_only and not skip_precapture_for_mcp and (
                exec_mode == "streaming"
                or step_idx > 0
                or bool(step_feedback)
                or pending_zoom_shot is not None
                or _needs_visual_context(
                    cmd_text,
                    agent_mode=bool(getattr(self.config, "agent_mode", False)),
                    pin_ref_mode=bool(self.pin_ref_mode),
                    mcp_active=mcp_active,
                    continuous_stream=bool(getattr(self.config, "continuous_screen_stream", False)),
                )
            )
            if use_visual:
                t_cap = time.monotonic()
                shot = pending_zoom_shot if pending_zoom_shot is not None else self._capture_shot()
                perf["capture_ms"] = round(perf["capture_ms"] + (time.monotonic() - t_cap) * 1000.0, 1)
                pending_zoom_shot = None
                t_uia = time.monotonic()
                win_title, controls = self._inspect_controls(max_ctrl=max_ctrl, shot=shot, timeout_sec=0.28)
                perf["uia_ms"] = round(perf["uia_ms"] + (time.monotonic() - t_uia) * 1000.0, 1)
                model_shot = self._prepare_model_shot(shot, controls)
                last_shot_b64 = model_shot.jpeg_base64
                disp_spec = format_display_spec(shot, quality=getattr(self.config, "screenshot_quality", "balanced"))
                ctx = format_controls_context(
                    win_title,
                    controls,
                    max_items=max_ctrl,
                    display_spec=disp_spec,
                    shot=shot,
                    prev_window=prev_uia_win if use_delta else "",
                    prev_controls=prev_uia_ctrls if use_delta else None,
                )
                prev_uia_win = win_title
                prev_uia_ctrls = list(controls)
            else:
                shot = ScreenShot(0, 0, 0, 0, b"", b"")
                model_shot = shot
                win_title = self._active_title()
                controls = []
                if not share_screen:
                    needs_action = False
                    ctx = (
                        "CLI-Only / Offline Display Mode (Screen Share is OFF, no screenshot attached): Do NOT open browsers/apps, click, or perform any desktop GUI actions on the user's display. "
                        "Your CLI, internet web search/research tools, and CallVeil phone tools ARE still available—use them directly and return actions=[]."
                    )
                else:
                    ctx = "Text-only fast turn (no screenshot attached; answer directly in JSON reply with actions=[] unless an OS action is strictly required)."
            if step_feedback:
                ctx = f"SELF-VERIFICATION: {step_feedback}\n\n{ctx}"
                step_feedback = ""
            if hasattr(self.config, "format_personal_context"):
                personal_ctx = self.config.format_personal_context()
                if personal_ctx:
                    ctx = f"{personal_ctx}\n\n{ctx}"
            if step_idx == 0:
                ctx = self._build_harness_header(
                    exec_mode=exec_mode,
                    mcp_active=mcp_active,
                    source=source,
                ) + (f"\n\n{ctx}" if ctx else "")
            if step_idx == 0 and getattr(self, "memory", None) is not None:
                try:
                    rag_ctx = self.memory.retrieve_context(cmd_text, thread_id=self.active_thread_id, limit=5)
                    if rag_ctx:
                        ctx = f"{rag_ctx}\n\n{ctx}"
                except Exception:
                    pass
            if multi_step and not mcp_active:
                done_txt = ", ".join(executed_labels[-8:]) if executed_labels else "none yet"
                ctx = (
                    f"[ACTIVE MULTI-STEP GOAL — DO NOT STOP EARLY]\n"
                    f"Full user request: {cmd_text}\n"
                    f"Actions executed so far ({len(executed_labels)}): {done_txt}\n"
                    f"Complete EVERY remaining step (navigate, search, type, send) before returning done=true. "
                    f"NEVER say a message was sent or task finished if you only opened the app.\n\n{ctx}"
                )

            _NON_GUI_ACTIONS = {"call_user", "run_plugin"}

            if isinstance(provider, CodexConnector):
                codex_did_act = False
                codex_all_ok = True
                # Persist live screen/UIA/window state across consecutive `desktop` calls in this turn!
                live_shot = shot
                live_controls = controls
                live_title = win_title
                live_sig = _shot_signature(shot)

                def _codex_exec(actions: list[AgentAction]) -> tuple[bool, str, ScreenShot | None, str]:
                    nonlocal highlight, last_shot_b64, codex_did_act, codex_all_ok, last_veil_cursor
                    nonlocal live_shot, live_controls, live_title, live_sig
                    if not share_screen:
                        actions = [a for a in actions if a.action in _NON_GUI_ACTIONS]
                        if not actions:
                            return False, "Screen Share is OFF (CLI-only mode). Only call_user/run_plugin are allowed.", None, ""
                    summaries: list[str] = []
                    cur_shot = live_shot
                    cur_controls = live_controls
                    cur_title = live_title
                    need_fresh_visual = False
                    paused_reason = ""
                    batch_cap = 4 if getattr(self.config, "agent_mode", False) else 8
                    try:
                        zoom_result_shot: ScreenShot | None = None
                        for a_idx, act in enumerate(actions):
                            if self._cancel_requested:
                                return False, "Cancelled by user.", None, ""
                            codex_did_act = True
                            label = f"{act.action}({act.target or act.shortcut or act.text or act.delta})"
                            executed_labels.append(label)
                            recorded_dicts.append(asdict(act))
                            self._carried_steps.append(label)
                            if self._needs_confirmation(act):
                                desc = act.reason or f"{act.action} {act.target or act.text or ''}".strip()
                                if not self.confirm_callback(desc):
                                    return False, "Action cancelled by user.", None, ""
                            if act.action == "zoom" and act.x is not None and act.y is not None and hasattr(cur_shot, "crop_normalized"):
                                zoom_result_shot = cur_shot.crop_normalized(act.x, act.y, act.w or 260, act.h or 220)
                                summaries.append("Zoomed into target region.")
                            elif act.action == "highlight" and act.x is not None and act.y is not None:
                                px, py = cur_shot.norm_to_screen(act.x, act.y)
                                pw = int((act.w or 80) / 1000.0 * cur_shot.width)
                                ph = int((act.h or 40) / 1000.0 * cur_shot.height)
                                highlight = (px, py, pw, ph, act.text)
                                summaries.append(f"Highlighted {act.text or 'target'}.")
                            else:
                                msg = self._execute_action(
                                    act, shot=cur_shot, controls=cur_controls, active_window=cur_title
                                )
                                last_veil_cursor = _get_cursor_pos()
                                summaries.append(msg or f"Executed {act.action}.")
                                # Stop blind batching right after launching/opening an app or tab so Codex
                                # gets a fresh post-launch screenshot + UIA tree before clicking/typing.
                                has_more = a_idx + 1 < len(actions)
                                if act.action in {"open", "open_in_browser", "new_tab"} and (has_more or multi_step or getattr(self.config, "agent_mode", False)):
                                    need_fresh_visual = True
                                    paused_reason = (
                                        f"Stopped batch right after {label} so you see the newly opened window. "
                                        f"Inspect this fresh screenshot & UIA controls, then execute the next step."
                                    )
                                    time.sleep(0.28)
                                    break
                                if has_more and len(summaries) >= batch_cap:
                                    need_fresh_visual = True
                                    paused_reason = (
                                        f"Executed {len(summaries)} steps; inspect this fresh screenshot before continuing."
                                    )
                                    time.sleep(0.12)
                                    break
                                if has_more and act.action in {"click", "click_control", "click_number"}:
                                    time.sleep(0.06)
                                    cur_title, cur_controls = self._inspect_controls(max_ctrl=max_ctrl, shot=cur_shot, timeout_sec=0.18)
                                    live_title, live_controls = cur_title, cur_controls
                                elif not has_more and share_screen and act.action in {"click", "double_click", "right_click", "click_control", "click_number", "press", "type", "scroll", "browser_shortcut"}:
                                    need_fresh_visual = True
                                    time.sleep(0.08)

                        if zoom_result_shot is not None:
                            last_shot_b64 = zoom_result_shot.jpeg_base64
                            return (
                                True,
                                " ".join(summaries),
                                zoom_result_shot,
                                format_controls_context(
                                    cur_title,
                                    cur_controls,
                                    max_items=max_ctrl,
                                    display_spec=format_display_spec(zoom_result_shot),
                                    shot=zoom_result_shot,
                                ),
                            )

                        if need_fresh_visual:
                            fresh_shot = self._capture_shot()
                            fresh_title, fresh_controls = self._inspect_controls(max_ctrl=max_ctrl, shot=fresh_shot, timeout_sec=0.28)
                            fresh_model_shot = self._prepare_model_shot(fresh_shot, fresh_controls)
                            fresh_sig = _shot_signature(fresh_shot)
                            last_shot_b64 = fresh_model_shot.jpeg_base64
                            unchanged_note = (
                                "\n[Screen unchanged — verify target coordinates or use UIA/CDP controls.]"
                                if not _visual_changed(live_sig, fresh_sig)
                                else ""
                            )
                            # Advance live state so subsequent `desktop` calls in this turn never see stale frames.
                            live_shot = fresh_shot
                            live_controls = fresh_controls
                            live_title = fresh_title
                            live_sig = fresh_sig
                            fresh_ctx = format_controls_context(
                                fresh_title,
                                fresh_controls,
                                max_items=max_ctrl,
                                display_spec=format_display_spec(fresh_shot, quality=getattr(self.config, "screenshot_quality", "balanced")),
                                shot=fresh_shot,
                            ) + unchanged_note
                            if multi_step:
                                done_txt = ", ".join(executed_labels[-8:]) if executed_labels else "none yet"
                                fresh_ctx = (
                                    f"[ACTIVE MULTI-STEP GOAL — DO NOT STOP EARLY]\n"
                                    f"Full user request: {cmd_text}\n"
                                    f"Actions executed so far ({len(executed_labels)}): {done_txt}\n\n{fresh_ctx}"
                                )
                            return True, f"{' '.join(summaries)} [{paused_reason}]", fresh_model_shot, fresh_ctx

                        return True, " ".join(summaries), None, ""
                    except Exception as exc:
                        codex_all_ok = False
                        return False, f"Action error: {exc}", None, ""

                t_mod = time.monotonic()
                self._in_model_turn = True
                self._active_provider_id = getattr(provider, "id", "")
                self._mcp_actions_this_turn = []
                try:
                    # Only pass fresh_thread when the provider supports it (keeps FakeCodex test doubles compatible).
                    import inspect

                    plan_kwargs: dict[str, Any] = {
                        "tool_executor": _codex_exec,
                        "effort": getattr(self.config, "thinking_effort", "medium"),
                    }
                    if "fresh_thread" in inspect.signature(provider.plan_step).parameters:
                        plan_kwargs["fresh_thread"] = (step_idx == 0)
                    turn = provider.plan_step(
                        cmd_text,
                        model_shot,
                        ctx,
                        ctx_history,
                        **plan_kwargs,
                    )
                finally:
                    self._in_model_turn = False
                    self._active_provider_id = ""
                if self._mcp_actions_this_turn:
                    codex_did_act = True
                    executed_labels.extend(self._mcp_actions_this_turn)
                    self._carried_steps.extend(self._mcp_actions_this_turn)
                    self._mcp_actions_this_turn = []
                perf["model_ms"] = round(perf["model_ms"] + (time.monotonic() - t_mod) * 1000.0, 1)
                perf["turns"] += 1
                if perf["first_event_ms"] is None and getattr(provider, "last_first_event_ms", None) is not None:
                    perf["first_event_ms"] = provider.last_first_event_ms
                if turn.reply:
                    last_reply = turn.reply
                # Safety net: if Codex returned JSON `actions` without calling `desktop`, execute them cleanly!
                if not codex_did_act and turn.actions:
                    ok_fb, fb_msg, _, _ = _codex_exec(turn.actions)
                    if not ok_fb:
                        codex_all_ok = False
                    elif fb_msg and not last_reply:
                        last_reply = fb_msg
                if needs_action and (not codex_did_act or not codex_all_ok):
                    if empty_action_retries < 1:
                        empty_action_retries += 1
                        reason = (
                            "the `desktop` tool returned an error"
                            if codex_did_act
                            else f"you replied '{last_reply}' WITHOUT calling `desktop`"
                        )
                        step_feedback = (
                            f"SELF-VERIFICATION: {reason}. You have NOT performed '{cmd_text}' yet. "
                            f"Call `desktop` with valid actions now."
                        )
                        continue
                    if not codex_did_act:
                        # NEVER return a hallucinated "Sent/Done" reply when zero actions were executed!
                        last_reply = "I didn't execute any actions for that request yet. Please try again."
                    elif not last_reply:
                        last_reply = "I hit a snag trying to do that. Want me to try another way?"

                # Apply the same premature-done multi-step guard to Codex as other providers.
                only_opened = bool(executed_labels) and all(
                    lbl.startswith(("open(", "open_in_browser(", "new_tab(")) for lbl in executed_labels
                )
                admitted_fail = bool(
                    re.search(
                        r"\b(?:couldn't|could not|unable|failed|hasn't been|haven't sent|not attached|didn't attach)\b",
                        turn.reply or "",
                        flags=re.IGNORECASE,
                    )
                )
                if (
                    multi_step
                    and (only_opened or admitted_fail)
                    and len(_ACTION_VERB_RE.findall(cmd_text)) >= 3
                    and turn.done
                    and multi_step_retries < 2
                    and step_idx + 1 < steps
                ):
                    multi_step_retries += 1
                    step_feedback = (
                        f"You returned done=true after only {executed_labels or ['no actions']}, "
                        f"which does NOT complete the full multi-step goal: '{cmd_text}'. "
                        f"Inspect this fresh screenshot and execute the NEXT step now."
                    )
                    self._emit_step(task_id, task_title, "running", step_idx + 1, steps, "Retrying multi-step path…", task_started)
                    time.sleep(0.35)
                    continue

                turn_sig = tuple(executed_labels[actions_before_turn:])
                if not turn_sig or turn_sig == prev_turn_sig:
                    stagnant_turns += 1
                else:
                    stagnant_turns = 0
                    prev_turn_sig = turn_sig

                should_continue = (
                    (multi_step or getattr(self.config, "agent_mode", False) or self.pin_ref_mode)
                    and not getattr(turn, "done", True)
                    and not self._cancel_requested
                    and step_idx + 1 < steps
                )
                if should_continue:
                    if stagnant_turns >= 2:
                        last_reply = last_reply or "Stopped because consecutive turns made no new progress."
                        break
                    recent_progress = ", ".join(executed_labels[-4:]) if executed_labels else "none yet"
                    step_feedback = (
                        f"Progress so far ({len(executed_labels)} actions: {recent_progress}). "
                        f"Continue working from this fresh screenshot and UIA state until '{cmd_text}' is verified complete."
                    )
                    continue
                break

            t_mod = time.monotonic()
            self._in_model_turn = True
            self._active_provider_id = getattr(provider, "id", "")
            self._mcp_actions_this_turn = []
            had_mcp_native = hasattr(provider, "mcp_native")
            prev_mcp_native = getattr(provider, "mcp_native", False)
            if had_mcp_native:
                provider.mcp_native = bool(mcp_active)
            try:
                turn = provider.plan_step(cmd_text, model_shot, ctx, ctx_history)
            finally:
                self._in_model_turn = False
                self._active_provider_id = ""
                if had_mcp_native:
                    provider.mcp_native = prev_mcp_native
            if self._mcp_actions_this_turn:
                executed_labels.extend(self._mcp_actions_this_turn)
                self._carried_steps.extend(self._mcp_actions_this_turn)
                self._mcp_actions_this_turn = []
            perf["model_ms"] = round(perf["model_ms"] + (time.monotonic() - t_mod) * 1000.0, 1)
            perf["turns"] += 1
            if perf["first_event_ms"] is None and getattr(provider, "last_first_event_ms", None) is not None:
                perf["first_event_ms"] = provider.last_first_event_ms
            if turn.reply:
                last_reply = turn.reply

            if not turn.actions and needs_action and not executed_labels and empty_action_retries < 1:
                empty_action_retries += 1
                step_feedback = (
                    f"You returned actions=[] and replied '{last_reply}' without executing any OS action. "
                    f"Actually perform '{cmd_text}' with concrete actions now."
                )
                continue

            actions_to_run = (
                list(turn.actions)
                if share_screen
                else [a for a in turn.actions if a.action in _NON_GUI_ACTIONS]
            )
            if not share_screen and turn.actions and not actions_to_run:
                break
            step_errors: list[str] = []
            tool_outputs: list[str] = []
            cur_shot = shot
            cur_controls = controls
            cur_title = win_title
            for a_idx, act in enumerate(actions_to_run):
                if self._cancel_requested:
                    self._emit_step(task_id, task_title, "cancelled", step_idx + 1, steps, "Stopped by user", task_started)
                    return ExecutionResult(reply="Stopped.", perf=_finalize_perf(len(executed_labels)))
                label = f"{act.action}({act.target or act.shortcut or act.text or act.delta})"
                executed_labels.append(label)
                recorded_dicts.append(asdict(act))
                self._carried_steps.append(label)
                if self._needs_confirmation(act):
                    desc = act.reason or f"{act.action} {act.target or act.text or ''}".strip()
                    if not self.confirm_callback(desc):
                        self._record_history(cmd_text, "Cancelled risky action.")
                        self._save_activity(source, provider.name, cmd_text, "Action cancelled.", executed_labels, last_shot_b64)
                        self._emit_step(task_id, task_title, "cancelled", step_idx + 1, steps, "Action cancelled", task_started)
                        return ExecutionResult(reply="Action cancelled.", perf=_finalize_perf(len(executed_labels)))
                if act.action == "zoom" and act.x is not None and act.y is not None and hasattr(cur_shot, "crop_normalized"):
                    pending_zoom_shot = cur_shot.crop_normalized(act.x, act.y, act.w or 260, act.h or 220)
                elif act.action == "highlight" and act.x is not None and act.y is not None:
                    px, py = cur_shot.norm_to_screen(act.x, act.y)
                    pw = int((act.w or 80) / 1000.0 * cur_shot.width)
                    ph = int((act.h or 40) / 1000.0 * cur_shot.height)
                    highlight = (px, py, pw, ph, act.text)
                else:
                    try:
                        out_msg = self._execute_action(act, shot=cur_shot, controls=cur_controls, active_window=cur_title)
                        if act.action == "run_plugin" and out_msg:
                            tool_outputs.append(f"[{act.action}:{act.target}] {out_msg}")
                        last_veil_cursor = _get_cursor_pos()
                        if a_idx + 1 < len(actions_to_run) and act.action in {"click", "click_control", "click_number", "open"}:
                            time.sleep(0.08)
                            cur_title, cur_controls = self._inspect_controls(max_ctrl=max_ctrl, shot=cur_shot, timeout_sec=0.18)
                    except Exception as exc:
                        step_errors.append(str(exc))

            if tool_outputs:
                joined_out = "\n".join(tool_outputs)
                if not turn.done:
                    step_feedback = f"Tool output:\n{joined_out}"
                elif not last_reply or last_reply == "Done.":
                    last_reply = joined_out

            if step_errors:
                step_feedback = "; ".join(step_errors) + " (try click(x,y) or shortcut fallback)"
                self._emit_step(task_id, task_title, "running", step_idx + 1, steps, f"Retrying after: {step_errors[0]}", task_started)
                continue

            # Guard against premature done=True on compound 3+ step workflows (e.g. "open X, go to inbox, search Y, send hi")
            only_opened = bool(executed_labels) and all(
                lbl.startswith(("open(", "open_in_browser(", "new_tab(")) for lbl in executed_labels
            )
            admitted_fail = bool(
                re.search(
                    r"\b(?:couldn't|could not|unable|failed|hasn't been|haven't sent|not attached|didn't attach)\b",
                    turn.reply or "",
                    flags=re.IGNORECASE,
                )
            )
            if (
                multi_step
                and (only_opened or admitted_fail)
                and len(_ACTION_VERB_RE.findall(cmd_text)) >= 3
                and turn.done
                and multi_step_retries < 2
                and step_idx + 1 < steps
            ):
                multi_step_retries += 1
                if only_opened:
                    step_feedback = (
                        f"You returned done=true after only {executed_labels or ['no actions']}, "
                        f"which does NOT complete the full multi-step goal: '{cmd_text}'. "
                        f"Inspect this fresh screenshot and execute the NEXT step now."
                    )
                else:
                    step_feedback = (
                        f"Do NOT give up early after {executed_labels or ['no actions']}; "
                        f"this does NOT complete the full multi-step goal: '{cmd_text}'. "
                        f"Try an alternative method (for file copy/paste: single click + ctrl+c or shell `Set-Clipboard -LiteralPath`, then click inside the destination input box before ctrl+v)."
                    )
                self._emit_step(task_id, task_title, "running", step_idx + 1, steps, "Retrying multi-step path…", task_started)
                time.sleep(0.35)
                continue

            if (turn.done and pending_zoom_shot is None) or (not turn.actions and pending_zoom_shot is None):
                break
            time.sleep(0.08)

        final_reply = last_reply or "Done."
        verified_ok = True
        if needs_action and not executed_labels:
            verified_ok = False
            if not last_reply or last_reply == "Done.":
                final_reply = "I couldn't find that on screen right now. Could you bring the window up or point me to it?"
        if recorded_dicts:
            self._last_recorded_actions = recorded_dicts[:16]
        self._emit_step(
            task_id,
            task_title,
            "done" if verified_ok else "error",
            max(1, len(executed_labels)),
            max(1, len(executed_labels)),
            final_reply,
            task_started,
        )
        self._record_history(cmd_text, final_reply)
        self._save_activity(source, provider.name, cmd_text, final_reply, executed_labels, last_shot_b64)
        pending_call = getattr(self, "_call_after_done", None)
        self._call_after_done = None
        already_called = any(lbl.startswith("call_user(") for lbl in executed_labels)
        if pending_call and not already_called:
            try:
                from ..call_agent import CallVeilClient

                cv = self.callveil if self.callveil is not None else CallVeilClient(self.config)
                call_res = cv.ring_phone(final_reply[:160], mode=pending_call)
                if not call_res.get("ok") or int(call_res.get("notified") or 0) <= 0:
                    note = str(call_res.get("message") or "Phone is not connected to CallVeil.")
                    final_reply = f"{final_reply} ({note})"
            except Exception as exc:
                final_reply = f"{final_reply} (Could not reach CallVeil: {exc})"
        if getattr(self, "memory", None) is not None:
            try:
                self.active_thread_id = self.memory.remember_turn(
                    self.active_thread_id,
                    cmd_text,
                    final_reply,
                    actions=executed_labels,
                    active_window=self._active_title(),
                    redact=getattr(self.config, "redact_pii_in_history", True),
                )
            except Exception:
                pass
        return ExecutionResult(reply=final_reply, highlight_box=highlight, verified=verified_ok, perf=_finalize_perf(len(executed_labels)))

    def _execute_action(
        self,
        act: AgentAction,
        shot: ScreenShot | None,
        controls: list[UIAControl] | None = None,
        active_window: str = "",
    ) -> str:
        with self._action_lock:
            return self._execute_action_locked(act, shot=shot, controls=controls, active_window=active_window)

    def _execute_action_locked(
        self,
        act: AgentAction,
        shot: ScreenShot | None,
        controls: list[UIAControl] | None = None,
        active_window: str = "",
    ) -> str:
        kind = act.action
        if (act.x is not None or act.y is not None) and (shot is None or getattr(shot, "width", 0) <= 0):
            shot = self._capture_shot()
        browser_allowed = self._is_browser_control_allowed()
        browser_visible = self._browser_pane_visible()
        in_veil_workspace = "veil" in (active_window or "").lower()
        use_cdp = (
            getattr(self.config, "enable_cdp", True)
            and not (browser_allowed and browser_visible)
            and any(b in (active_window or "").lower() for b in ("chrome", "edge", "brave"))
            and self.cdp.is_available()
        )

        if kind == "call_user":
            from ..call_agent import CallVeilClient

            mode_arg = act.target.strip().lower() if act.target else ""
            cv = self.callveil if self.callveil is not None else CallVeilClient(self.config)
            if mode_arg in {"end", "hangup", "cut", "disconnect"}:
                res = cv.end_call(act.text or act.reason or "Call ended.")
                return str(res.get("message") or "Ended the CallVeil call.")
            eff_mode = mode_arg if mode_arg in {"ring", "notify"} else None
            res = cv.ring_phone(act.text or act.reason or "Veil needs your attention.", mode=eff_mode)
            return str(res.get("message") or "Called your phone via CallVeil.")

        if kind == "run_plugin" and act.target:
            if self.plugin_store is None:
                raise RuntimeError("No plugin store is attached.")
            return self.plugin_store.run_plugin(act.target, act.text)

        if kind == "new_tab":
            if browser_allowed and browser_visible:
                return self.internal_browser.navigate("https://www.google.com")
            browser_hwnd = self._find_browser_hwnd()
            if browser_hwnd and hasattr(self.input, "focus_window"):
                self.input.focus_window(browser_hwnd)
                self._preferred_hwnd = browser_hwnd
                time.sleep(0.05)
                self.input.press_shortcut("ctrl+t")
                return "Opened a new tab."
            browser_label = self._last_browser or "chrome"
            if hasattr(self.input, "open_url_in_browser"):
                msg = self.input.open_url_in_browser(browser_label, "chrome://newtab" if "chrome" in browser_label else "about:blank")
                self._last_browser = browser_label
                return "Opened a new browser tab."
            return self.input.launch(browser_label)

        if kind == "browser_shortcut" and act.shortcut:
            browser_hwnd = self._find_browser_hwnd()
            if browser_hwnd and hasattr(self.input, "focus_window"):
                self.input.focus_window(browser_hwnd)
                self._preferred_hwnd = browser_hwnd
                time.sleep(0.05)
                self.input.press_shortcut(act.shortcut)
                return ""
            raise RuntimeError("No browser window is open right now.")

        if kind == "open_in_browser" and act.target:
            url = resolve_web_url(act.target) or act.target
            self._last_target = url
            if browser_allowed and browser_visible:
                return self.internal_browser.navigate(url)
            if use_cdp:
                try:
                    return self.cdp.navigate(url)
                except Exception:
                    pass
            browser_label = self._last_browser or "chrome"
            in_browser = any(b in active_window.lower() for b in BROWSER_NAMES)
            if in_browser:
                focused = True
                if self._preferred_hwnd and hasattr(self.input, "focus_window"):
                    focused = self.input.focus_window(self._preferred_hwnd)
                    time.sleep(0.05)
                confirmed_title = self._active_title().lower()
                if focused and any(b in confirmed_title for b in BROWSER_NAMES):
                    self.input.press_shortcut("ctrl+l")
                    time.sleep(0.05)
                    self.input.type_text(url)
                    self.input.press_shortcut("enter")
                    return f"Opened {act.target} in your browser."
            if hasattr(self.input, "open_url_in_browser"):
                msg = self.input.open_url_in_browser(browser_label, url)
                deadline = time.monotonic() + 1.5
                while time.monotonic() < deadline:
                    time.sleep(0.08)
                    if hasattr(self.uia, "resolve_target_window"):
                        hwnd, now_win = self.uia.resolve_target_window()
                        if now_win and any(b in now_win.lower() for b in BROWSER_NAMES):
                            self._preferred_hwnd = hwnd
                            break
                return msg
            if self._last_browser:
                self.input.launch(self._last_browser)
                time.sleep(0.55)
                self.input.press_shortcut("ctrl+l")
                time.sleep(0.05)
                self.input.type_text(url)
                self.input.press_shortcut("enter")
                return f"Opened {act.target} in {self._last_browser.title()}."
            return self.input.launch(url)

        if kind == "open" and act.target:
            low_target = act.target.strip().lower()
            self._last_target = act.target.strip()
            if any(b in low_target for b in BROWSER_NAMES):
                self._last_browser = low_target
            existing_hwnd = self._find_window_hwnd(low_target)
            if existing_hwnd and hasattr(self.input, "focus_window"):
                if self.input.focus_window(existing_hwnd):
                    self._preferred_hwnd = existing_hwnd
                    return f"Switched to {act.target.strip()}."
            web_url = resolve_web_url(act.target)
            if web_url and low_target not in DESKTOP_FIRST_APPS:
                if browser_allowed and browser_visible:
                    return self.internal_browser.navigate(web_url)
                if self._last_browser:
                    return self._execute_action(
                        AgentAction(action="open_in_browser", target=web_url),
                        shot=shot,
                        controls=controls,
                        active_window=active_window,
                    )
            before = active_window
            msg = self.input.launch(act.target)
            deadline = time.monotonic() + 1.8
            while time.monotonic() < deadline:
                time.sleep(0.08)
                if hasattr(self.uia, "resolve_target_window"):
                    hwnd, now_win = self.uia.resolve_target_window()
                    if now_win and (low_target in now_win.lower() or now_win != before):
                        self._preferred_hwnd = hwnd
                        break
            return msg

        if kind == "scroll":
            if browser_allowed and browser_visible and in_veil_workspace:
                return self.internal_browser.scroll(act.delta or 3)
            if use_cdp:
                try:
                    return self.cdp.scroll(act.delta or 3)
                except Exception:
                    pass
            self.input.scroll(act.delta or 3)
            return ""
        if kind == "type" and act.text:
            if browser_allowed and browser_visible and in_veil_workspace:
                return self.internal_browser.type_text(act.text, submit=False)
            if use_cdp:
                try:
                    self.cdp.type_text(act.text, submit=False)
                    return ""
                except Exception:
                    pass
            if self._preferred_hwnd and hasattr(self.input, "focus_window"):
                self.input.focus_window(self._preferred_hwnd)
                time.sleep(0.04)
            self.input.type_text(act.text)
            return ""
        if kind == "press" and (act.shortcut or act.text):
            if browser_allowed and browser_visible and in_veil_workspace:
                return self.internal_browser.press_key(act.shortcut or act.text)
            if use_cdp:
                try:
                    return self.cdp.press_key(act.shortcut or act.text)
                except Exception:
                    pass
            if self._preferred_hwnd and hasattr(self.input, "focus_window"):
                self.input.focus_window(self._preferred_hwnd)
                time.sleep(0.03)
            self.input.press_shortcut(act.shortcut or act.text)
            return ""
        if kind == "wait":
            time.sleep(0.45)
            return ""
        if kind == "click_number" and act.target:
            digits = "".join(ch for ch in act.target if ch.isdigit())
            if not digits:
                return "Invalid control number."
            idx = int(digits)
            if self._last_numbered_ts and (time.monotonic() - self._last_numbered_ts) > 20.0:
                self._last_numbered_controls = []
            match = next((c for c in self._last_numbered_controls if c.index == idx), None)
            if not match:
                return f"Control {idx} not found."
            cx, cy = match.center
            self.input.click(cx, cy)
            return f"Clicked {match.name}."
        if kind == "click_control" and act.target:
            if browser_allowed and browser_visible and in_veil_workspace:
                return self.internal_browser.click_target(target=act.target)
            if use_cdp:
                try:
                    return self.cdp.click_label(act.target)
                except Exception:
                    pass
            if hasattr(self.uia, "invoke_control"):
                ok, inv_msg = self.uia.invoke_control(act.target, preferred_hwnd=self._preferred_hwnd)
                if ok:
                    return inv_msg
            found = self.uia.find_control(act.target, controls=controls)
            if not found and controls is not None:
                found = self.uia.find_control(act.target, controls=None)
            if not found:
                raise RuntimeError(f"Could not find control '{act.target}' in the active window.")
            cx, cy = found.center
            self.input.click(cx, cy)
            return f"Clicked {found.name}."
        if kind in {"click", "double_click", "right_click", "move"} and act.x is not None and act.y is not None:
            if shot is None:
                shot = self._capture_shot()
            px, py = shot.norm_to_screen(act.x, act.y)
            if kind == "move":
                self.input.move(px, py)
            elif kind == "double_click":
                self.input.click(px, py, button="left", clicks=2)
            elif kind == "right_click":
                self.input.click(px, py, button="right", clicks=1)
            else:
                self.input.click(px, py, button="left", clicks=1)
            return ""
        return ""

    def close(self) -> None:
        self.reset_session()
        if self._codex is not None:
            self._codex.close()
        if self._antigravity is not None:
            self._antigravity.close()
        if getattr(self, "memory", None) is not None:
            self.memory.close()
        buf = getattr(self, "_frame_stream", None)
        if buf is not None:
            try:
                buf.stop()
            except Exception:
                pass
            self._frame_stream = None
