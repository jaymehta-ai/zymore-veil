"""Orchestrates local fast-path commands, session memory (5+ turns), SoM + UIA verification, Meet Q&A, and provider fallback."""

from __future__ import annotations

import collections
import re
import time
from dataclasses import dataclass
from typing import Any, Callable

import numpy as np
from PIL import Image

from ..config import VeilConfig
from ..history import ActivityStore
from ..plugins import PluginStore
from ..win32.input import Win32Input
from ..win32.screen import ScreenCapture, ScreenShot
from ..win32.uia import UIAControl, WindowsUIA
from .antigravity import AntigravityConnector
from .base import AgentAction, ProviderStatus, format_controls_context
from .codex import CodexConnector
from .local_commands import BROWSER_NAMES, match_local_command, resolve_web_url
from .openai_compat import OpenAICompatConnector

_NEW_TASK_PREFIX = re.compile(
    r"^(?:start\s+(?:a\s+)?)?new\s+task\b[\s,.:;-]*(.+)$",
    flags=re.IGNORECASE,
)
_ACTION_VERB_RE = re.compile(
    r"\b(?:open|launch|start|close|search|find|click|tap|double[\s-]click|right[\s-]click|"
    r"type|write|press|hit|scroll|go\s+to|navigate|play|pause|switch|minimize|maximize|"
    r"select|copy|paste|download|move)\b",
    flags=re.IGNORECASE,
)
_QUESTION_PREFIX_RE = re.compile(
    r"^(?:what|who|why|how|when|where|explain|summarize|describe|tell\s+me|is\s+there|are\s+there)\b",
    flags=re.IGNORECASE,
)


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


@dataclass
class ExecutionResult:
    reply: str
    ui_command: str = ""
    overlay_controls: list[UIAControl] | None = None
    highlight_box: tuple[int, int, int, int, str] | None = None
    verified: bool = True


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

        # Session-only memory (always starts empty on app launch, erased on "new task" or quit)
        self.history: list[dict[str, str]] = []
        self._session_tasks: collections.deque[str] = collections.deque(maxlen=8)
        self.meeting_notes: collections.deque[str] = collections.deque(maxlen=30)
        self._last_numbered_controls: list[UIAControl] = []
        self._last_numbered_ts: float = 0.0
        self._last_browser: str = ""
        self._last_target: str = ""
        self._preferred_hwnd: int = 0
        self._cancel_requested = False
        self._codex: CodexConnector | None = None

    def update_config(self, config: VeilConfig) -> None:
        self.config = config
        if self._codex is not None:
            self._codex.low_token = config.low_token_mode
            self._codex.agent_name = config.agent_name
            self._codex.model = config.model

    def reset_session(self) -> None:
        """Erase all in-session conversation memory, browser/app links, and Codex thread state."""
        self.history.clear()
        self._session_tasks.clear()
        self._last_browser = ""
        self._last_target = ""
        self.clear_numbered_controls()
        if self._codex is not None:
            self._codex.reset_session()

    def _find_browser_hwnd(self) -> int:
        for b in ("chrome", "edge", "firefox", "brave", "opera"):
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
        self._cancel_requested = True
        if self._codex is not None:
            self._codex.interrupt()

    def clear_numbered_controls(self) -> None:
        self._last_numbered_controls = []
        self._last_numbered_ts = 0.0

    def warmup(self) -> None:
        pref = self.config.provider.lower().strip()
        if pref in {"auto", "codex"}:
            self._get_codex().warmup()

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
        if self.plugin_store is not None:
            plugin_ctx = self.plugin_store.build_prompt_context()
            if plugin_ctx:
                ctx.append({"role": "system", "content": plugin_ctx})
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
        return [
            self._get_codex().status(),
            AntigravityConnector(
                mode=self.config.antigravity_mode,
                model=self.config.model,
                api_key=self.config.resolve_api_key("gemini"),
                agent_name=self.config.agent_name,
            ).status(),
            OpenAICompatConnector(
                "gemini",
                api_key=self.config.resolve_api_key("gemini"),
                model=self.config.model,
                agent_name=self.config.agent_name,
            ).status(),
            OpenAICompatConnector(
                "openai",
                api_key=self.config.resolve_api_key("openai"),
                model=self.config.model,
                agent_name=self.config.agent_name,
            ).status(),
            OpenAICompatConnector(
                "openrouter",
                api_key=self.config.resolve_api_key("openrouter"),
                model=self.config.model,
                agent_name=self.config.agent_name,
            ).status(),
            OpenAICompatConnector(
                "ollama",
                model=self.config.ollama_model,
                ollama_url=self.config.ollama_url,
                agent_name=self.config.agent_name,
            ).status(),
        ]

    def _get_codex(self) -> CodexConnector:
        if self._codex is None:
            self._codex = CodexConnector(
                model=self.config.model,
                low_token=self.config.low_token_mode,
                agent_name=self.config.agent_name,
            )
        else:
            self._codex.low_token = self.config.low_token_mode
            self._codex.agent_name = self.config.agent_name
            self._codex.model = self.config.model
        return self._codex

    def select_provider(self):
        pref = self.config.provider.lower().strip()
        if pref != "auto":
            return self._build_provider(pref)
        for candidate in ("codex", "antigravity", "gemini", "openai", "openrouter", "ollama"):
            prov = self._build_provider(candidate)
            if prov.status().available:
                return prov
        raise RuntimeError(
            "No AI backend is active yet. Sign into Codex CLI, install Antigravity, start Ollama, or add an API key in Settings."
        )

    def _candidate_providers(self) -> list:
        first = self.select_provider()
        if self.config.provider.lower().strip() != "auto":
            return [first]
        cands = [first]
        for candidate in ("codex", "antigravity", "gemini", "openai", "openrouter", "ollama"):
            if candidate == getattr(first, "id", ""):
                continue
            prov = self._build_provider(candidate)
            if prov.status().available:
                cands.append(prov)
        return cands

    def _build_provider(self, name: str):
        if name == "codex":
            return self._get_codex()
        if name == "antigravity":
            return AntigravityConnector(
                mode=self.config.antigravity_mode,
                model=self.config.model,
                api_key=self.config.resolve_api_key("gemini"),
                low_token=self.config.low_token_mode,
                permission_mode=self._effective_permission_mode(),
                agent_name=self.config.agent_name,
            )
        if name in ("gemini", "openai", "openrouter"):
            return OpenAICompatConnector(
                name,
                api_key=self.config.resolve_api_key(name),
                model=self.config.model,
                low_token=self.config.low_token_mode,
                agent_name=self.config.agent_name,
            )
        if name == "ollama":
            return OpenAICompatConnector(
                "ollama",
                model=self.config.ollama_model,
                ollama_url=self.config.ollama_url,
                low_token=self.config.low_token_mode,
                agent_name=self.config.agent_name,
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

    def run_command(self, text: str, source: str = "Text") -> ExecutionResult:
        cmd_text = text.strip()
        if not cmd_text:
            return ExecutionResult(reply="")

        self._cancel_requested = False

        # Inline "new task <rest>" wipes session memory before running the fresh command!
        m_new = _NEW_TASK_PREFIX.match(cmd_text)
        if m_new:
            self.reset_session()
            cmd_text = (m_new.group(1) or "").strip()
            if not cmd_text:
                return ExecutionResult(reply="Started a new task session. Memory cleared.", ui_command="new_task")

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
                for act in local.actions:
                    if self._needs_confirmation(act):
                        desc = act.reason or f"{act.action} {act.target or act.shortcut or act.text or ''}".strip()
                        if not self.confirm_callback(desc):
                            self._record_history(cmd_text, "Action cancelled.")
                            return ExecutionResult(reply="Action cancelled.")
                    action_labels.append(f"{act.action}({act.target or act.shortcut or act.text or act.delta})")
                    msg = self._execute_action(act, shot=None, active_window=active_win)
                    if msg and act.action in {"click_control", "click_number", "open", "open_in_browser"}:
                        local.reply = msg
                self._record_history(cmd_text, local.reply)
                self._save_activity(source, "Local Fast-Path", cmd_text, local.reply, action_labels)
                return ExecutionResult(reply=local.reply)

        candidates = self._candidate_providers()
        ctx_history = self._context_history()
        max_ctrl = 25 if self.config.low_token_mode else 45
        steps = (
            min(6, int(self.config.max_agent_steps))
            if self.config.low_token_mode
            else max(1, int(self.config.max_agent_steps))
        )

        last_err: Exception | None = None
        for idx, provider in enumerate(candidates):
            try:
                return self._run_with_provider(provider, cmd_text, source, ctx_history, max_ctrl, steps)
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
        last_reply = ""
        last_shot_b64 = ""
        executed_labels: list[str] = []
        highlight: tuple[int, int, int, int, str] | None = None
        pending_zoom_shot: ScreenShot | None = None
        step_feedback: str = ""
        needs_action = _looks_like_action_request(cmd_text)
        empty_action_retries = 0
        verify_retries = 0

        for step_idx in range(steps):
            if self._cancel_requested:
                return ExecutionResult(reply="Stopped.")
            if self.status_callback:
                self.status_callback(f"Thinking ({provider.name})…" if step_idx == 0 else f"Step {step_idx + 1}…")

            shot = pending_zoom_shot if pending_zoom_shot is not None else self._capture_shot()
            pending_zoom_shot = None
            before_sig = _shot_signature(shot)
            win_title, controls = self._inspect_controls(max_ctrl=max_ctrl, shot=shot, timeout_sec=0.28)
            model_shot = self._prepare_model_shot(shot, controls)
            last_shot_b64 = model_shot.jpeg_base64
            ctx = format_controls_context(win_title, controls, max_items=max_ctrl)
            if step_feedback:
                ctx = f"SELF-VERIFICATION: {step_feedback}\n\n{ctx}"
                step_feedback = ""

            if isinstance(provider, CodexConnector):
                codex_did_act = False
                codex_all_ok = True
                codex_any_changed = False

                def _codex_exec(actions: list[AgentAction]) -> tuple[bool, str, ScreenShot | None, str]:
                    nonlocal highlight, last_shot_b64, codex_did_act, codex_all_ok, codex_any_changed
                    summaries: list[str] = []
                    cur_shot = shot
                    cur_controls = controls
                    cur_title = win_title
                    try:
                        zoom_result_shot: ScreenShot | None = None
                        for a_idx, act in enumerate(actions):
                            if self._cancel_requested:
                                return False, "Cancelled by user.", None, ""
                            codex_did_act = True
                            executed_labels.append(
                                f"{act.action}({act.target or act.shortcut or act.text or act.delta})"
                            )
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
                                summaries.append(msg or f"Executed {act.action}.")
                                if a_idx + 1 < len(actions) and act.action in {"click", "click_control", "click_number", "open"}:
                                    time.sleep(0.08)
                                    cur_title, cur_controls = self._inspect_controls(max_ctrl=max_ctrl, shot=cur_shot, timeout_sec=0.18)

                        if zoom_result_shot is not None:
                            last_shot_b64 = zoom_result_shot.jpeg_base64
                            return True, " ".join(summaries), zoom_result_shot, format_controls_context(cur_title, cur_controls, max_items=max_ctrl)

                        return True, " ".join(summaries), None, ""
                    except Exception as exc:
                        codex_all_ok = False
                        return False, f"Action error: {exc}", None, ""

                turn = provider.plan_step(cmd_text, model_shot, ctx, ctx_history, tool_executor=_codex_exec)
                if turn.reply:
                    last_reply = turn.reply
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
                    last_reply = f"Couldn't complete '{cmd_text}' cleanly."
                break

            turn = provider.plan_step(cmd_text, model_shot, ctx, ctx_history)
            if turn.reply:
                last_reply = turn.reply

            if not turn.actions and needs_action and not executed_labels and empty_action_retries < 1:
                empty_action_retries += 1
                step_feedback = (
                    f"You returned actions=[] and replied '{last_reply}' without executing any OS action. "
                    f"Actually perform '{cmd_text}' with concrete actions now."
                )
                continue

            step_errors: list[str] = []
            cur_shot = shot
            cur_controls = controls
            cur_title = win_title
            step_acted = False
            for a_idx, act in enumerate(turn.actions):
                if self._cancel_requested:
                    return ExecutionResult(reply="Stopped.")
                step_acted = True
                executed_labels.append(f"{act.action}({act.target or act.shortcut or act.text or act.delta})")
                if self._needs_confirmation(act):
                    desc = act.reason or f"{act.action} {act.target or act.text or ''}".strip()
                    if not self.confirm_callback(desc):
                        self._record_history(cmd_text, "Cancelled risky action.")
                        self._save_activity(source, provider.name, cmd_text, "Action cancelled.", executed_labels, last_shot_b64)
                        return ExecutionResult(reply="Action cancelled.")
                if act.action == "zoom" and act.x is not None and act.y is not None and hasattr(cur_shot, "crop_normalized"):
                    pending_zoom_shot = cur_shot.crop_normalized(act.x, act.y, act.w or 260, act.h or 220)
                elif act.action == "highlight" and act.x is not None and act.y is not None:
                    px, py = cur_shot.norm_to_screen(act.x, act.y)
                    pw = int((act.w or 80) / 1000.0 * cur_shot.width)
                    ph = int((act.h or 40) / 1000.0 * cur_shot.height)
                    highlight = (px, py, pw, ph, act.text)
                else:
                    try:
                        self._execute_action(act, shot=cur_shot, controls=cur_controls, active_window=cur_title)
                        if a_idx + 1 < len(turn.actions) and act.action in {"click", "click_control", "click_number", "open"}:
                            time.sleep(0.08)
                            cur_title, cur_controls = self._inspect_controls(max_ctrl=max_ctrl, shot=cur_shot, timeout_sec=0.18)
                    except Exception as exc:
                        step_errors.append(str(exc))

            if step_errors:
                step_feedback = "; ".join(step_errors) + " (try click(x,y) or shortcut fallback)"
                continue

            if (turn.done and pending_zoom_shot is None) or (not turn.actions and pending_zoom_shot is None):
                break
            time.sleep(0.08)

        final_reply = last_reply or "Done."
        if needs_action and not executed_labels:
            final_reply = f"No desktop action executed for '{cmd_text}'. Check the active window or try a more specific target."
        self._record_history(cmd_text, final_reply)
        self._save_activity(source, provider.name, cmd_text, final_reply, executed_labels, last_shot_b64)
        return ExecutionResult(reply=final_reply, highlight_box=highlight, verified=True)

    def _execute_action(
        self,
        act: AgentAction,
        shot: ScreenShot | None,
        controls: list[UIAControl] | None = None,
        active_window: str = "",
    ) -> str:
        kind = act.action
        browser_allowed = self._is_browser_control_allowed()
        browser_visible = self._browser_pane_visible()
        in_veil_workspace = "veil" in (active_window or "").lower()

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
            web_url = resolve_web_url(act.target)
            if web_url and browser_allowed and browser_visible:
                return self.internal_browser.navigate(web_url)
            if web_url and self._last_browser:
                return self._execute_action(
                    AgentAction(action="open_in_browser", target=web_url),
                    shot=shot,
                    controls=controls,
                    active_window=active_window,
                )
            existing_hwnd = self._find_window_hwnd(low_target)
            if existing_hwnd and hasattr(self.input, "focus_window"):
                if self.input.focus_window(existing_hwnd):
                    self._preferred_hwnd = existing_hwnd
                    return f"Switched to {act.target.strip()}."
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
            self.input.scroll(act.delta or 3)
            return ""
        if kind == "type" and act.text:
            if browser_allowed and browser_visible and in_veil_workspace:
                return self.internal_browser.type_text(act.text, submit=False)
            if self._preferred_hwnd and hasattr(self.input, "focus_window"):
                self.input.focus_window(self._preferred_hwnd)
                time.sleep(0.04)
            self.input.type_text(act.text)
            return ""
        if kind == "press" and (act.shortcut or act.text):
            if browser_allowed and browser_visible and in_veil_workspace:
                return self.internal_browser.press_key(act.shortcut or act.text)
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
