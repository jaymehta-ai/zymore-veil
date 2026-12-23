"""Slim AgentRouter: direct CLI pass-through, folder-based conversations, verified Win32 actions, and isolated REST fallback."""

from __future__ import annotations

import json
import secrets
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from ..config import VeilConfig, default_config_dir, normalize_display_mode, normalize_permission_mode
from ..conversations import ConversationStore
from ..history import ActivityStore
from ..plugins import PluginStore
from ..win32.cdp import CDPClient
from ..win32.input import Win32Input
from ..win32.screen import ScreenCapture, ScreenShot, format_display_spec
from ..win32.uia import UIAControl, WindowsUIA
from .antigravity import AntigravityConnector, list_agy_models
from .base import (
    AgentAction,
    ProviderStatus,
    build_meet_context_event,
    build_session_context_header,
    format_controls_context,
)
from .claude_cli import ClaudeCLIConnector
from .codex import CodexConnector
from .local_commands import BROWSER_NAMES, DESKTOP_FIRST_APPS, match_local_command, resolve_web_url
from .openai_compat import OpenAICompatConnector
from .opencode_cli import OpenCodeCLIConnector, list_opencode_models

NATIVE_CLI_IDS = frozenset({"antigravity", "codex", "claude_cli", "opencode_cli"})
GUI_ACTIONS = frozenset(
    {
        "open",
        "open_in_browser",
        "new_tab",
        "browser_shortcut",
        "click",
        "double_click",
        "right_click",
        "move",
        "type",
        "press",
        "scroll",
        "click_control",
        "click_number",
    }
)


@dataclass
class ExecutionResult:
    reply: str
    ui_command: str = ""
    overlay_controls: list[UIAControl] | None = None
    verified: bool = True
    perf: dict[str, Any] = field(default_factory=dict)
    notice: str = ""


class AgentRouter:
    """Routes user prompts directly to native CLIs (or minimal REST fallback) with verified Win32 action execution."""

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
        step_callback: Callable[[dict[str, Any]], None] | None = None,
        cdp_client: CDPClient | None = None,
        conversation_store: ConversationStore | None = None,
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
        self.step_callback = step_callback
        self.cdp = cdp_client or CDPClient(port=getattr(config, "cdp_port", 9222))
        self.conversations = conversation_store or ConversationStore(workspace_dir=getattr(config, "workspace_dir", ""))
        self.callveil: Any = None

        self.active_conversation_id: str = ""
        self.history: list[dict[str, str]] = []
        self._last_numbered_controls: list[UIAControl] = []
        self._last_numbered_ts: float = 0.0
        self._last_browser: str = ""
        self._preferred_hwnd: int = 0
        self._cancel_requested = False
        self._in_model_turn = False
        self._active_provider_id = ""
        self._mcp_internal_token = secrets.token_urlsafe(24)
        self._action_lock = threading.RLock()
        self._task_seq = 0
        self._session_header_sent_for: set[tuple[str, str]] = set()

        self._antigravity: AntigravityConnector | None = None
        self._codex: CodexConnector | None = None
        self._claude: ClaudeCLIConnector | None = None
        self._opencode: OpenCodeCLIConnector | None = None

    def update_config(self, config: VeilConfig) -> None:
        self.config = config
        self.cdp.port = int(getattr(config, "cdp_port", 9222) or 9222)
        ws_dir = (getattr(config, "workspace_dir", "") or "").strip()
        self.conversations.set_workspace(ws_dir)
        perm = normalize_permission_mode(config.permission_mode)
        for conn in (self._antigravity, self._codex, self._claude, self._opencode):
            if conn is not None:
                conn.model = config.model
                conn.permission_mode = perm
                conn.workspace_dir = ws_dir
                if hasattr(conn, "effort"):
                    conn.effort = getattr(config, "thinking_effort", "medium")

    def reset_session(self) -> None:
        self.history.clear()
        self.active_conversation_id = ""
        self._session_header_sent_for.clear()
        self._last_browser = ""
        self._last_numbered_controls.clear()
        for conn in (self._antigravity, self._codex, self._claude, self._opencode):
            if conn is not None:
                conn.reset_session()

    def switch_conversation(self, conv_id: str) -> list[dict[str, str]]:
        self.reset_session()
        self.active_conversation_id = (conv_id or "").strip()
        if self.active_conversation_id:
            rows = self.conversations.read_transcript(self.active_conversation_id, limit=max(12, int(self.config.history_window)))
            self.history = [{"role": str(r.get("role") or "user"), "content": str(r.get("text") or "")} for r in rows]
        return list(self.history)

    def cancel_active(self) -> None:
        self._cancel_requested = True
        for conn in (self._antigravity, self._codex, self._claude, self._opencode):
            if conn is not None:
                conn.interrupt()

    def note_foreground_window(self) -> None:
        if not hasattr(self.uia, "resolve_target_window"):
            return
        try:
            hwnd, _ = self.uia.resolve_target_window(preferred_hwnd=self._preferred_hwnd)
            if hwnd:
                self._preferred_hwnd = hwnd
        except Exception:
            pass

    def warmup(self) -> None:
        """Warm-spawn the active (or first available) native CLI in the background."""
        try:
            prov = self.select_provider()
            if getattr(prov, "is_native_cli", False) and hasattr(prov, "warmup"):
                prov.warmup()
        except Exception:
            pass

    def _get_antigravity(self) -> AntigravityConnector:
        if self._antigravity is None:
            self._antigravity = AntigravityConnector(
                model=self.config.model,
                permission_mode=self.config.permission_mode,
                effort=self.config.thinking_effort,
                workspace_dir=self.config.workspace_dir,
            )
        return self._antigravity

    def _get_codex(self) -> CodexConnector:
        _, codex_home, cmd_override = self.config.resolve_codex_target()
        if self._codex is None:
            self._codex = CodexConnector(
                model=self.config.model,
                permission_mode=self.config.permission_mode,
                effort=self.config.thinking_effort,
                workspace_dir=self.config.workspace_dir,
                codex_home=codex_home,
                command_override=cmd_override,
            )
        return self._codex

    def _get_claude(self) -> ClaudeCLIConnector:
        if self._claude is None:
            self._claude = ClaudeCLIConnector(
                model=self.config.model,
                permission_mode=self.config.permission_mode,
                workspace_dir=self.config.workspace_dir,
            )
        return self._claude

    def _get_opencode(self) -> OpenCodeCLIConnector:
        if self._opencode is None:
            self._opencode = OpenCodeCLIConnector(
                model=self.config.model,
                permission_mode=self.config.permission_mode,
                workspace_dir=self.config.workspace_dir,
            )
        return self._opencode

    def _build_provider(self, name: str):
        pid = (name or "").strip().lower()
        if pid == "antigravity":
            return self._get_antigravity()
        if pid == "codex":
            return self._get_codex()
        if pid == "claude_cli":
            return self._get_claude()
        if pid == "opencode_cli":
            return self._get_opencode()
        if pid in {"gemini", "openai", "openrouter", "ollama"}:
            model = self.config.ollama_model if pid == "ollama" else self.config.model
            return OpenAICompatConnector(
                provider=pid,
                api_key=self.config.resolve_api_key(pid),
                model=model,
                ollama_url=self.config.ollama_url,
                low_token=self.config.low_token_mode,
                agent_name=self.config.agent_name,
                effort=self.config.thinking_effort,
            )
        raise ValueError(f"Unknown provider: {name}")

    def all_provider_statuses(self) -> list[ProviderStatus]:
        order = ("antigravity", "codex", "claude_cli", "opencode_cli", "gemini", "openai", "openrouter", "ollama")
        out: list[ProviderStatus] = []
        for pid in order:
            try:
                out.append(self._build_provider(pid).status())
            except Exception as exc:
                out.append(ProviderStatus(id=pid, name=pid.title(), available=False, detail=str(exc)))
        return out

    def discover_available_models(self, force_refresh: bool = False) -> list[dict[str, Any]]:
        models: list[dict[str, Any]] = []
        models.extend(list_agy_models(force_refresh=force_refresh))
        models.extend(list_opencode_models(force_refresh=force_refresh))
        for st in self.all_provider_statuses():
            if not st.available:
                continue
            if st.id == "codex":
                models.append({"provider": "codex", "model": "", "title": "Codex CLI (default)", "sub": st.detail, "available": True})
            elif st.id == "claude_cli":
                models.append({"provider": "claude_cli", "model": "", "title": "Claude Code CLI (default)", "sub": st.detail, "available": True})
            elif st.id in {"gemini", "openai", "openrouter", "ollama"}:
                models.append({"provider": st.id, "model": self.config.ollama_model if st.id == "ollama" else "", "title": st.name, "sub": st.detail, "available": True})
        return models

    def select_provider(self):
        pref = (self.config.provider or "auto").strip().lower()
        if pref != "auto":
            prov = self._build_provider(pref)
            if prov.status().available:
                return prov
        for pid in ("antigravity", "codex", "claude_cli", "opencode_cli", "gemini", "openai", "openrouter", "ollama"):
            prov = self._build_provider(pid)
            if prov.status().available:
                return prov
        raise RuntimeError(
            "No AI CLI or API provider is available. Install Antigravity (`agy`), Codex, Claude Code, OpenCode, or configure an API key."
        )

    def _active_title(self) -> str:
        try:
            _, title = self.uia.foreground_info()
            return title
        except Exception:
            return ""

    def _capture_shot(self) -> ScreenShot:
        return self.screen.capture(monitor_index=int(self.config.target_monitor or 1))

    def _inspect_controls(self, max_ctrl: int = 40, timeout_sec: float = 0.45) -> tuple[str, list[UIAControl]]:
        return self.uia.list_controls(max_controls=max_ctrl, timeout_sec=timeout_sec, preferred_hwnd=self._preferred_hwnd)

    def _needs_confirmation(self, act: AgentAction) -> bool:
        if self.confirm_callback is None:
            return False
        perm = normalize_permission_mode(self.config.permission_mode)
        if perm == "bypass":
            return False
        if perm == "review":
            return True
        return bool(act.risky and self.config.confirm_risky_actions)

    def _log_perf(self, perf: dict[str, Any]) -> None:
        try:
            perf_path = default_config_dir() / "perf.jsonl"
            perf_path.parent.mkdir(parents=True, exist_ok=True)
            with open(perf_path, "a", encoding="utf-8") as f:
                f.write(json.dumps({"ts": time.strftime("%Y-%m-%d %H:%M:%S"), **perf}) + "\n")
        except Exception:
            pass

    def _emit_step(self, task_id: str, title: str, status: str, detail: str, started: float) -> None:
        if self.step_callback is None:
            return
        try:
            self.step_callback(
                {
                    "task_id": task_id,
                    "title": title,
                    "status": status,
                    "detail": detail,
                    "elapsed_sec": round(time.time() - started, 1),
                }
            )
        except Exception:
            pass

    def send_meet_context(self, active: bool) -> None:
        """Send one short [Veil Context] event to the active native CLI when Meet Mode toggles ON/OFF."""
        ev = build_meet_context_event(active, display_mode=normalize_display_mode(self.config.execution_mode))
        try:
            prov = self.select_provider()
            if getattr(prov, "is_native_cli", False) and prov.is_primed():
                prov.send_message(ev, timeout=25.0)
        except Exception:
            pass

    def run_command(self, text: str, source: str = "Text", *, startup_greeting: bool = False) -> ExecutionResult:
        """Execute a user prompt via narrow local UI trigger, direct native CLI pass-through, or REST fallback."""
        self._cancel_requested = False
        cmd_text = (text or "").strip()
        if not cmd_text:
            return ExecutionResult(reply="")

        # 1. Explicit /slash commands and unmistakable short UI triggers only
        if not startup_greeting:
            local = match_local_command(cmd_text, active_window=self._active_title(), last_browser=self._last_browser)
            if local.handled:
                if local.ui_command == "show_numbers":
                    if not self.config.display_access_enabled:
                        return ExecutionResult(reply="Display access is turned off.")
                    _, ctrls = self._inspect_controls(max_ctrl=30)
                    self._last_numbered_controls = ctrls
                    self._last_numbered_ts = time.monotonic()
                    return ExecutionResult(reply=local.reply, ui_command=local.ui_command, overlay_controls=ctrls)
                if local.actions:
                    for act in local.actions:
                        res = self.execute_verified_action(act)
                        if res.get("blocked"):
                            return ExecutionResult(reply=str(res.get("reason") or "Display access is turned off."))
                return ExecutionResult(reply=local.reply, ui_command=local.ui_command)

        # 2. Route to selected provider
        prov = self.select_provider()
        if getattr(prov, "is_native_cli", False):
            return self._run_native_cli(prov, cmd_text, source=source, startup_greeting=startup_greeting)
        return self._run_rest_provider(prov, cmd_text, source=source)

    def _run_native_cli(self, provider, cmd_text: str, *, source: str, startup_greeting: bool = False) -> ExecutionResult:
        """Transparent pass-through to the active CLI's warm session (zero forced screenshots or retry loops)."""
        self._task_seq += 1
        task_id = f"task-{self._task_seq}"
        started = time.time()
        title = cmd_text.splitlines()[0][:52]
        self._emit_step(task_id, title, "running", f"Sending to {provider.name}…", started)

        if not self.active_conversation_id:
            self.active_conversation_id = self.conversations.create_conversation(provider=provider.id, title=title)

        conv_id = self.active_conversation_id
        handoff = self.conversations.build_handoff_context(conv_id, provider.id)
        resume_id = self.conversations.get_native_session(conv_id, provider.id)

        # Send minimal ~5-line session header ONCE per (conversation, provider) session
        session_key = (conv_id, provider.id)
        prefix_parts: list[str] = []
        if session_key not in self._session_header_sent_for or not provider.is_primed():
            hdr = build_session_context_header(
                profile_text=self.config.format_personal_context(),
                display_mode=normalize_display_mode(self.config.execution_mode),
                agent_name=self.config.agent_name,
                user_name=self.config.display_user_name,
                startup_greeting=startup_greeting,
            )
            prefix_parts.append(hdr)
            self._session_header_sent_for.add(session_key)
        if handoff:
            prefix_parts.append(handoff)

        payload = ("\n\n".join(prefix_parts) + "\n\n" + cmd_text) if prefix_parts else cmd_text

        prev_progress = getattr(provider, "on_progress", None)
        if self.status_callback is not None and hasattr(provider, "on_progress"):
            provider.on_progress = self.status_callback

        self._in_model_turn = True
        self._active_provider_id = provider.id
        try:
            reply = provider.send_message(payload, resume_id=resume_id)
        finally:
            self._in_model_turn = False
            self._active_provider_id = ""
            if hasattr(provider, "on_progress"):
                provider.on_progress = prev_progress

        if getattr(provider, "last_session_id", ""):
            self.conversations.set_native_session(conv_id, provider.id, provider.last_session_id)

        timing = dict(getattr(provider, "last_timing", {}) or {})
        perf = {
            "provider": provider.id,
            "spawn_ms": timing.get("spawn_ms", 0.0),
            "first_token_ms": timing.get("first_token_ms", 0.0),
            "tool_call_ms": timing.get("tool_call_ms", 0.0),
            "total_ms": timing.get("total_ms", round((time.time() - started) * 1000.0, 1)),
            "flags": list(getattr(provider, "last_flags", []) or []),
        }
        self._log_perf(perf)

        if not startup_greeting:
            self.conversations.append_turn(
                conv_id, "user", cmd_text, provider=provider.id, redact=self.config.redact_pii_in_history
            )
            self.conversations.append_turn(
                conv_id, "assistant", reply, provider=provider.id, redact=self.config.redact_pii_in_history
            )
            self.history.append({"role": "user", "content": cmd_text})
            self.history.append({"role": "assistant", "content": reply})
            if self.activity_store is not None:
                self.activity_store.add(
                    source,
                    provider.name,
                    cmd_text,
                    reply,
                    redact=self.config.redact_pii_in_history,
                    save_screenshot=False,
                )

        notice = str(getattr(provider, "last_notice", "") or "")
        self._emit_step(task_id, title, "done", reply[:120] or "Done.", started)
        return ExecutionResult(reply=reply or "Done.", verified=True, perf=perf, notice=notice)

    def _run_rest_provider(self, provider: OpenAICompatConnector, cmd_text: str, *, source: str) -> ExecutionResult:
        """Minimal JSON action loop strictly for stateless REST providers (gemini, openai, openrouter, ollama)."""
        started = time.time()
        if not self.active_conversation_id:
            self.active_conversation_id = self.conversations.create_conversation(provider=provider.id, title=cmd_text[:52])
        conv_id = self.active_conversation_id

        max_steps = max(1, min(8, int(self.config.max_agent_steps or 6)))
        last_reply = ""
        feedback = ""
        tool_call_ms = 0.0

        for step_idx in range(max_steps):
            if self._cancel_requested:
                return ExecutionResult(reply="Stopped.")
            if self.config.display_access_enabled:
                shot = self._capture_shot()
                win_title, controls = self._inspect_controls(max_ctrl=30)
                ctx = format_controls_context(win_title, controls, max_items=30, display_spec=format_display_spec(shot))
            else:
                shot = ScreenShot(0, 0, 0, 0, b"", b"")
                win_title, controls = "", []
                ctx = "Display Access is OFF. Answer with text only and actions=[]."

            if feedback:
                ctx = f"Last step result: {feedback}\n\n{ctx}"
                feedback = ""

            turn = provider.plan_step(cmd_text, shot, ctx, self.history[-10:])
            if turn.reply:
                last_reply = turn.reply

            if not turn.actions or turn.done:
                if not turn.actions:
                    break

            step_summaries: list[str] = []
            for act in turn.actions:
                if self._cancel_requested:
                    return ExecutionResult(reply="Stopped.")
                if self._needs_confirmation(act):
                    desc = act.reason or f"{act.action} {act.target or act.text}".strip()
                    if not self.confirm_callback(desc):
                        return ExecutionResult(reply="Action cancelled.")
                t_act = time.monotonic()
                res = self.execute_verified_action(act, shot=shot, controls=controls, active_window=win_title)
                tool_call_ms += (time.monotonic() - t_act) * 1000.0
                step_summaries.append(json.dumps(res, ensure_ascii=False))
                if res.get("blocked") or not res.get("ok", True):
                    break

            feedback = "; ".join(step_summaries)
            if turn.done:
                break

        total_ms = round((time.time() - started) * 1000.0, 1)
        perf = {
            "provider": provider.id,
            "spawn_ms": 0.0,
            "first_token_ms": total_ms,
            "tool_call_ms": round(tool_call_ms, 1),
            "total_ms": total_ms,
        }
        self._log_perf(perf)

        final_reply = last_reply or "Done."
        self.conversations.append_turn(conv_id, "user", cmd_text, provider=provider.id, redact=self.config.redact_pii_in_history)
        self.conversations.append_turn(conv_id, "assistant", final_reply, provider=provider.id, redact=self.config.redact_pii_in_history)
        self.history.append({"role": "user", "content": cmd_text})
        self.history.append({"role": "assistant", "content": final_reply})
        if self.activity_store is not None:
            self.activity_store.add(source, provider.name, cmd_text, final_reply, redact=self.config.redact_pii_in_history, save_screenshot=False)
        return ExecutionResult(reply=final_reply, perf=perf)

    def execute_verified_action(
        self,
        act: AgentAction,
        *,
        shot: ScreenShot | None = None,
        controls: list[UIAControl] | None = None,
        active_window: str = "",
    ) -> dict[str, Any]:
        """Execute one desktop/browser/phone action and return verified post-action state (never a blind 'ok')."""
        kind = (act.action or "").strip().lower()
        if kind in GUI_ACTIONS and not self.config.display_access_enabled:
            return {"ok": False, "blocked": True, "action": kind, "reason": "Display access is turned off"}

        with self._action_lock:
            win32_error = 0
            try:
                msg = self._execute_action_locked(act, shot=shot, controls=controls, active_window=active_window)
                ok = True
            except PermissionError as exc:
                ok = False
                msg = str(exc)
                win32_error = 5
            except Exception as exc:
                ok = False
                msg = str(exc)

            _, fg_title = self.uia.foreground_info()
            focused = self.uia.focused_element_info() if kind in GUI_ACTIONS else {}
            return {
                "ok": ok,
                "action": kind,
                "message": msg or f"Executed {kind}.",
                "foreground_window": fg_title,
                "focused_element": focused,
                "win32_error": win32_error,
            }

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

    def _execute_action_locked(
        self,
        act: AgentAction,
        shot: ScreenShot | None = None,
        controls: list[UIAControl] | None = None,
        active_window: str = "",
    ) -> str:
        kind = (act.action or "").strip().lower()
        if kind == "call_user":
            from ..call_agent import CallVeilClient

            mode_arg = (act.target or "").strip().lower()
            cv = self.callveil if self.callveil is not None else CallVeilClient(self.config)
            if mode_arg in {"end", "hangup", "cut", "disconnect"}:
                return str(cv.end_call(act.text or act.reason or "Call ended.").get("message") or "Ended call.")
            eff_mode = mode_arg if mode_arg in {"ring", "notify"} else None
            return str(cv.ring_phone(act.text or act.reason or "Veil needs your attention.", mode=eff_mode).get("message") or "Notified phone.")

        if kind == "wait":
            time.sleep(0.45)
            return "Waited 450ms."

        if kind == "open_in_browser" and act.target:
            url = resolve_web_url(act.target) or act.target
            if self.config.allow_internal_browser and self.internal_browser is not None and self.internal_browser.isVisible():
                return self.internal_browser.navigate(url)
            if self.config.enable_cdp and self.cdp.is_available():
                return self.cdp.navigate(url)
            return self.input.open_url_in_browser(self._last_browser or "chrome", url)

        if kind == "open" and act.target:
            low_target = act.target.strip().lower()
            if any(b in low_target for b in BROWSER_NAMES):
                self._last_browser = low_target
            existing_hwnd = self._find_window_hwnd(low_target)
            if existing_hwnd and self.input.focus_window(existing_hwnd):
                self._preferred_hwnd = existing_hwnd
                return f"Focused existing window '{act.target.strip()}'."
            web_url = resolve_web_url(act.target)
            if web_url and low_target not in DESKTOP_FIRST_APPS:
                return self.input.open_url_in_browser(self._last_browser or "chrome", web_url)
            msg = self.input.launch(act.target)
            time.sleep(0.35)
            hwnd, _ = self.uia.resolve_target_window()
            if hwnd:
                self._preferred_hwnd = hwnd
            return msg

        if kind == "scroll":
            self.input.scroll(act.delta or 3)
            return f"Scrolled delta={act.delta or 3}."

        if kind == "type" and act.text:
            if self._preferred_hwnd:
                self.input.focus_window(self._preferred_hwnd)
                time.sleep(0.03)
            self.input.type_text(act.text)
            return f"Typed {len(act.text)} chars."

        if kind == "press" and (act.shortcut or act.text):
            chord = act.shortcut or act.text
            if self._preferred_hwnd:
                self.input.focus_window(self._preferred_hwnd)
                time.sleep(0.03)
            self.input.press_shortcut(chord)
            return f"Pressed {chord}."

        if kind == "click_number" and act.target:
            digits = "".join(ch for ch in act.target if ch.isdigit())
            if not digits:
                raise ValueError("Invalid control number.")
            idx = int(digits)
            match = next((c for c in self._last_numbered_controls if c.index == idx), None)
            if not match:
                raise RuntimeError(f"Control {idx} not found.")
            cx, cy = match.center
            self.input.click(cx, cy)
            return f"Clicked [{idx}] {match.name} at ({cx},{cy})."

        if kind == "click_control" and act.target:
            ok, inv_msg = self.uia.invoke_control(act.target, preferred_hwnd=self._preferred_hwnd)
            if ok:
                return inv_msg
            found = self.uia.find_control(act.target, controls=controls, preferred_hwnd=self._preferred_hwnd)
            if not found:
                raise RuntimeError(f"Could not find control '{act.target}' in active window.")
            cx, cy = found.center
            self.input.click(cx, cy)
            return f"Clicked {found.name} at ({cx},{cy})."

        if kind in {"click", "double_click", "right_click", "move"} and act.x is not None and act.y is not None:
            if shot is None or shot.width <= 0:
                shot = self._capture_shot()
            px, py = shot.resolve_coords(act.x, act.y, coord_space=act.coord_space)
            if kind == "move":
                self.input.move(px, py)
            elif kind == "double_click":
                self.input.click(px, py, button="left", clicks=2)
            elif kind == "right_click":
                self.input.click(px, py, button="right", clicks=1)
            else:
                self.input.click(px, py, button="left", clicks=1)
            return f"{kind} at physical px({px},{py}) [space={act.coord_space}]."

        raise ValueError(f"Unsupported or incomplete action: {kind!r}")

    def close(self) -> None:
        self.reset_session()
        for conn in (self._antigravity, self._codex, self._claude, self._opencode):
            if conn is not None:
                conn.close()
