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
from .acp_client import ACPConnector, resolve_acp_command
from .antigravity import AntigravityConnector, find_agy_cli, list_agy_models
from .base import (
    AgentAction,
    ProviderStatus,
    build_meet_context_event,
    build_session_context_header,
    format_controls_context,
)
from .claude_cli import ClaudeCLIConnector
from .codex import CodexConnector, find_codex_command
from .local_commands import BROWSER_NAMES, DESKTOP_FIRST_APPS, match_local_command, resolve_web_url
from .model_catalog import fetch_codex_catalog, resolve_codex_model_and_effort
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
        "hotkey",
        "scroll",
        "click_control",
        "click_number",
    }
)
MAX_BATCH_STEPS = 6


def _get_cursor_pos() -> tuple[int, int] | None:
    import ctypes
    from ctypes import wintypes

    windll = getattr(ctypes, "windll", None)
    if windll is None:
        return None
    try:
        pt = wintypes.POINT()
        if windll.user32.GetCursorPos(ctypes.byref(pt)):
            return int(pt.x), int(pt.y)
    except Exception:
        pass
    return None


def _is_escape_pressed() -> bool:
    import ctypes

    windll = getattr(ctypes, "windll", None)
    if windll is None:
        return False
    try:
        return bool(windll.user32.GetAsyncKeyState(0x1B) & 0x8000)
    except Exception:
        return False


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
        turn_event_callback: Callable[[dict[str, Any]], None] | None = None,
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
        self.turn_event_callback = turn_event_callback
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
        # One provider session and one active conversation are shared by desktop, Meet,
        # and CallVeil entry points. Serialize complete turns, not only desktop actions.
        self._turn_lock = threading.RLock()
        self._pending_config_lock = threading.Lock()
        self._pending_config: VeilConfig | None = None
        self._task_seq = 0
        self._session_header_sent_for: set[tuple[str, str]] = set()

        self._antigravity: AntigravityConnector | None = None
        self._codex: CodexConnector | None = None
        self._claude: ClaudeCLIConnector | None = None
        self._opencode: OpenCodeCLIConnector | None = None
        self._acp_connectors: dict[str, ACPConnector] = {}

    def update_config(self, config: VeilConfig) -> None:
        if not self._turn_lock.acquire(blocking=False):
            # Keep settings changes responsive during a long provider turn. Apply the
            # latest snapshot at the turn boundary, before another turn can acquire it.
            with self._pending_config_lock:
                self._pending_config = config
            return
        try:
            self._apply_config_locked(config)
        finally:
            self._turn_lock.release()

    def _apply_config_locked(self, config: VeilConfig) -> None:
        self.config = config
        self.cdp.port = int(getattr(config, "cdp_port", 9222) or 9222)
        ws_dir = (getattr(config, "workspace_dir", "") or "").strip()
        self.conversations.set_workspace(ws_dir)
        perm = normalize_permission_mode(config.permission_mode)
        for conn in (*self._acp_connectors.values(), self._antigravity, self._codex, self._claude, self._opencode):
            if conn is not None:
                conn.model = config.model
                conn.permission_mode = perm
                conn.workspace_dir = ws_dir
                if hasattr(conn, "effort"):
                    conn.effort = getattr(config, "thinking_effort", "medium")
                if hasattr(conn, "confirm_callback"):
                    conn.confirm_callback = self.confirm_callback

    def _apply_pending_config_locked(self) -> None:
        with self._pending_config_lock:
            pending = self._pending_config
            self._pending_config = None
        if pending is not None:
            self._apply_config_locked(pending)

    def reset_session(self) -> None:
        with self._turn_lock:
            self.history.clear()
            self.active_conversation_id = ""
            self._session_header_sent_for.clear()
            self._last_browser = ""
            self._last_numbered_controls.clear()
            for conn in (*self._acp_connectors.values(), self._antigravity, self._codex, self._claude, self._opencode):
                if conn is not None:
                    conn.reset_session()

    def switch_conversation(self, conv_id: str) -> list[dict[str, Any]]:
        with self._turn_lock:
            self.reset_session()
            self.active_conversation_id = (conv_id or "").strip()
            if self.active_conversation_id:
                # Load 100% of transcript.jsonl with zero truncation
                rows = self.conversations.read_transcript(self.active_conversation_id, limit=0)
                self.history = [
                    {
                        "id": str(r.get("id") or ""),
                        "ts": str(r.get("ts") or ""),
                        "role": str(r.get("role") or "user"),
                        "content": str(r.get("text") or ""),
                        "text": str(r.get("text") or ""),
                        "provider": str(r.get("provider") or ""),
                        "model": str(r.get("model") or ""),
                        "thinking_text": str(r.get("thinking_text") or ""),
                        "thinking_ms": float(r.get("thinking_ms") or 0.0),
                        "steps": list(r.get("steps") or []),
                        "file_changes": list(r.get("file_changes") or []),
                        "duration_ms": r.get("duration_ms"),
                        "error": str(r.get("error") or ""),
                    }
                    for r in rows
                ]
            return list(self.history)

    def delete_conversation(self, conv_id: str) -> bool:
        """Delete one transcript without racing a turn that is appending to it."""
        with self._turn_lock:
            if self.active_conversation_id == (conv_id or "").strip():
                self.reset_session()
            return self.conversations.delete_conversation(conv_id)

    def clear_conversations(self) -> None:
        """Clear retained transcripts and reset the active session atomically with respect to turns."""
        with self._turn_lock:
            self.reset_session()
            self.conversations.clear_all()

    def cancel_active(self) -> None:
        self._cancel_requested = True
        for conn in (*self._acp_connectors.values(), self._antigravity, self._codex, self._claude, self._opencode):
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
                effort=self.config.thinking_effort,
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

    def _get_acp_if_available(self, provider_id: str) -> ACPConnector | None:
        """Prefer native ACP binary when installed; otherwise return None to fall back to CLI connector."""
        argv, kind = resolve_acp_command(provider_id, allow_npx_fallback=False)
        if not argv or kind != "native":
            return None
        conn = self._acp_connectors.get(provider_id)
        if conn is None:
            conn = ACPConnector(
                provider_id,
                model=self.config.model,
                effort=self.config.thinking_effort,
                permission_mode=self.config.permission_mode,
                workspace_dir=self.config.workspace_dir,
                confirm_callback=self.confirm_callback,
                allow_npx_fallback=False,
            )
            self._acp_connectors[provider_id] = conn
        return conn

    def _build_provider(self, name: str):
        pid = (name or "").strip().lower()
        explicit_map = {
            "antigravity": self._antigravity,
            "codex": self._codex,
            "claude_cli": self._claude,
            "opencode_cli": self._opencode,
        }
        if pid in explicit_map:
            if explicit_map[pid] is not None:
                return explicit_map[pid]
            acp_conn = self._get_acp_if_available(pid)
            if acp_conn is not None:
                return acp_conn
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
        _, _, cmd_override = self.config.resolve_codex_target()
        models.extend(fetch_codex_catalog(find_codex_command(cmd_override), force_refresh=force_refresh))
        models.extend(list_opencode_models(force_refresh=force_refresh))
        for st in self.all_provider_statuses():
            if not st.available:
                continue
            if st.id == "claude_cli":
                models.append(
                    {
                        "provider": "claude_cli",
                        "model": self.config.model if self.config.provider == "claude_cli" else "",
                        "title": "Claude Code CLI",
                        "sub": st.detail,
                        "available": True,
                        "supported_efforts": ["low", "medium", "high", "xhigh", "max"],
                        "supports_effort": True,
                    }
                )
            elif st.id in {"gemini", "openai", "openrouter", "ollama"}:
                models.append(
                    {
                        "provider": st.id,
                        "model": self.config.ollama_model if st.id == "ollama" else "",
                        "title": st.name,
                        "sub": st.detail,
                        "available": True,
                        "supported_efforts": [],
                        "supports_effort": False,
                    }
                )
        return models

    def build_voice_cli_argv(self) -> tuple[str, list[str]]:
        """Build exact interactive CLI argv for hidden ConPTY voice using the same model/effort/permission flags."""
        try:
            prov = self.select_provider()
            pid = prov.id
        except Exception:
            pid = (self.config.provider or "antigravity").strip().lower()

        if pid == "antigravity":
            cli = find_agy_cli()
            if not cli:
                return pid, []
            agy = self._get_antigravity()
            # Antigravity CLI 1.6.3 disables `/voice live` ("Live mode isn't available in this session")
            # when `--dangerously-skip-permissions` is passed; strip it for the interactive ConPTY voice session.
            flags = [f for f in agy._build_flags() if f != "--dangerously-skip-permissions"]
            return pid, [cli, *flags]

        if pid == "codex":
            _, _, cmd_override = self.config.resolve_codex_target()
            base = find_codex_command(cmd_override)
            if not base:
                return pid, []
            from ..config import resolve_cli_permission_flags

            cat = fetch_codex_catalog(base, force_refresh=False)
            res_model, res_eff = resolve_codex_model_and_effort(self.config.model, self.config.thinking_effort, catalog=cat)
            args = [*base, *resolve_cli_permission_flags("codex", self.config.permission_mode)]
            if res_model:
                args.extend(["-m", res_model])
            if res_eff:
                args.extend(["-c", f"model_reasoning_effort={res_eff}"])
            return pid, args

        return pid, []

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

    @staticmethod
    def _is_destructive_action(act: AgentAction) -> bool:
        """True only for explicitly destructive system operations that warrant gating even in Auto mode."""
        blob = f"{act.action} {act.target} {act.text} {act.reason}".lower()
        return any(
            kw in blob
            for kw in (
                "delete",
                "remove-item",
                "rm -rf",
                "rmdir",
                "format ",
                "shutdown",
                "restart-computer",
                "uninstall",
                "reg delete",
                "taskkill",
                "send message",
                "send email",
                "pay ",
                "purchase",
            )
        )

    def _needs_confirmation(self, act: AgentAction, *, has_confirm: bool | None = None) -> bool:
        cb_avail = (self.confirm_callback is not None) if has_confirm is None else bool(has_confirm)
        if not cb_avail:
            return False
        perm = normalize_permission_mode(self.config.permission_mode)
        if perm == "bypass":
            return False
        if perm == "review":
            return True
        # Auto mode: execute standard desktop clicks/typing/navigation immediately without blocking behind windows;
        # gate only explicitly risky destructive system operations when confirm_risky_actions is enabled.
        return bool(act.risky and self.config.confirm_risky_actions and self._is_destructive_action(act))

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

    def _emit_turn_event(self, payload: dict[str, Any]) -> None:
        if self.turn_event_callback is None:
            return
        try:
            self.turn_event_callback(payload)
        except Exception:
            pass

    def send_meet_context(self, active: bool) -> None:
        """Send one short [Veil Context] event to the active native CLI when Meet Mode toggles ON/OFF."""
        ev = build_meet_context_event(active, display_mode=normalize_display_mode(self.config.execution_mode))
        with self._turn_lock:
            try:
                prov = self.select_provider()
                if getattr(prov, "is_native_cli", False) and prov.is_primed():
                    prov.send_message(ev, timeout=25.0)
            except Exception:
                pass
            finally:
                self._apply_pending_config_locked()

    def run_command(self, text: str, source: str = "Text") -> ExecutionResult:
        """Execute a user prompt via narrow local UI trigger, direct native CLI pass-through, or REST fallback."""
        with self._turn_lock:
            try:
                self._apply_pending_config_locked()
                return self._run_command_locked(text, source)
            finally:
                self._apply_pending_config_locked()

    def _run_command_locked(self, text: str, source: str = "Text") -> ExecutionResult:
        """Run one turn while holding the shared provider/conversation session lock."""
        self._cancel_requested = False
        cmd_text = (text or "").strip()
        if not cmd_text:
            return ExecutionResult(reply="")

        # 1. Explicit /slash commands and unmistakable short UI triggers only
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
            return self._run_native_cli(prov, cmd_text, source=source)
        return self._run_rest_provider(prov, cmd_text, source=source)

    def _run_native_cli(self, provider, cmd_text: str, *, source: str) -> ExecutionResult:
        """Transparent pass-through to the active CLI's warm session (zero forced screenshots or retry loops)."""
        self._task_seq += 1
        task_id = f"task-{self._task_seq}"
        turn_id = f"turn-{self._task_seq}"
        started = time.time()
        turn_ts = time.strftime("%Y-%m-%dT%H:%M:%S")
        title = cmd_text.splitlines()[0][:52]
        self._emit_step(task_id, title, "running", f"Sending to {provider.name}…", started)
        self._emit_turn_event(
            {
                "event": "turn_start",
                "turn_id": turn_id,
                "user_text": cmd_text,
                "provider": provider.id,
                "model": self.config.model,
                "source": source,
                "ts": turn_ts,
            }
        )

        if not self.active_conversation_id:
            self.active_conversation_id = self.conversations.create_conversation(
                provider=provider.id,
                title="",
                model=self.config.model,
                effort=self.config.thinking_effort,
                permission_mode=self.config.permission_mode,
                workspace_path=self.config.workspace_dir,
            )

        conv_id = self.active_conversation_id
        handoff = self.conversations.build_handoff_context(conv_id, provider.id)
        resume_id = self.conversations.get_native_session(conv_id, provider.id)

        # Persist user message IMMEDIATELY before calling CLI (bulletproof retention on crash/cancel)
        self.conversations.append_turn(
            conv_id,
            "user",
            cmd_text,
            provider=provider.id,
            model=self.config.model,
            effort=self.config.thinking_effort,
            permission_mode=self.config.permission_mode,
            redact=self.config.redact_pii_in_history,
        )
        self.history.append({"role": "user", "content": cmd_text, "text": cmd_text, "ts": time.strftime("%Y-%m-%dT%H:%M:%S")})

        # Send minimal ~5-line session header ONCE per (conversation, provider) session
        session_key = (conv_id, provider.id)
        prefix_parts: list[str] = []
        if session_key not in self._session_header_sent_for or not provider.is_primed():
            hdr = build_session_context_header(
                profile_text=self.config.format_personal_context(),
                display_mode=normalize_display_mode(self.config.execution_mode),
                agent_name=self.config.agent_name,
                user_name=self.config.display_user_name,
            )
            prefix_parts.append(hdr)
            self._session_header_sent_for.add(session_key)
        if handoff:
            prefix_parts.append(handoff)

        payload = ("\n\n".join(prefix_parts) + "\n\n" + cmd_text) if prefix_parts else cmd_text

        prev_progress = getattr(provider, "on_progress", None)
        prev_turn_event = getattr(provider, "on_turn_event", None)
        prev_turn_id = getattr(provider, "_active_turn_id", "")
        saw_text_delta = False

        def _forward_turn_event(evt: dict[str, Any]) -> None:
            nonlocal saw_text_delta
            if not isinstance(evt, dict):
                return
            if not evt.get("turn_id"):
                evt = {**evt, "turn_id": turn_id}
            if evt.get("event") == "text_delta" and evt.get("text"):
                saw_text_delta = True
            self._emit_turn_event(evt)

        if self.status_callback is not None and hasattr(provider, "on_progress"):
            provider.on_progress = self.status_callback
        if hasattr(provider, "on_turn_event"):
            provider.on_turn_event = _forward_turn_event
        if hasattr(provider, "_active_turn_id"):
            provider._active_turn_id = turn_id

        self._in_model_turn = True
        self._active_provider_id = provider.id
        try:
            try:
                reply = provider.send_message(payload, resume_id=resume_id)
            except Exception as acp_exc:
                # Graceful fallback from ACP to direct CLI connector if ACP binary fails on startup/init
                if isinstance(provider, ACPConnector) and not self._cancel_requested and not saw_text_delta:
                    fallback = self._build_direct_cli(provider.id)
                    if fallback is not None:
                        if self.status_callback is not None and hasattr(fallback, "on_progress"):
                            fallback.on_progress = self.status_callback
                        if hasattr(fallback, "on_turn_event"):
                            fallback.on_turn_event = _forward_turn_event
                        if hasattr(fallback, "_active_turn_id"):
                            fallback._active_turn_id = turn_id
                        provider = fallback
                        reply = fallback.send_message(payload, resume_id=resume_id)
                    else:
                        raise acp_exc
                else:
                    raise
        except Exception as exc:
            err_text = "Stopped." if self._cancel_requested else f"Error: {exc}"
            err_dur = round((time.time() - started) * 1000.0, 1)
            self._emit_turn_event(
                {
                    "event": "turn_done",
                    "turn_id": turn_id,
                    "full_text": err_text,
                    "thinking_text": "",
                    "thinking_ms": 0.0,
                    "steps": [],
                    "file_changes": [],
                    "duration_ms": err_dur,
                    "aborted": bool(self._cancel_requested),
                    "error": str(exc),
                }
            )
            self.conversations.append_turn(
                conv_id,
                "assistant",
                err_text,
                provider=provider.id,
                model=self.config.model,
                duration_ms=err_dur,
                error=str(exc),
                redact=self.config.redact_pii_in_history,
            )
            self.history.append({"role": "assistant", "content": err_text, "text": err_text, "error": str(exc)})
            raise
        finally:
            self._in_model_turn = False
            self._active_provider_id = ""
            if hasattr(provider, "on_progress"):
                provider.on_progress = prev_progress
            if hasattr(provider, "on_turn_event"):
                provider.on_turn_event = prev_turn_event
            if hasattr(provider, "_active_turn_id"):
                provider._active_turn_id = prev_turn_id

        if getattr(provider, "last_session_id", ""):
            self.conversations.set_native_session(conv_id, provider.id, provider.last_session_id)

        timing = dict(getattr(provider, "last_timing", {}) or {})
        total_ms = float(timing.get("total_ms") or round((time.time() - started) * 1000.0, 1))
        steps = list(timing.get("steps") or [])
        thinking_text = str(timing.get("thinking_text") or "")
        thinking_ms = float(timing.get("thinking_ms") or 0.0)
        file_changes = list(timing.get("file_changes") or [])

        if reply and not saw_text_delta:
            self._emit_turn_event({"event": "text_delta", "turn_id": turn_id, "text": reply})

        self._emit_turn_event(
            {
                "event": "turn_done",
                "turn_id": turn_id,
                "full_text": reply,
                "thinking_text": thinking_text,
                "thinking_ms": thinking_ms,
                "steps": steps,
                "file_changes": file_changes,
                "duration_ms": total_ms,
                "aborted": False,
                "error": "",
            }
        )

        perf = {
            "provider": provider.id,
            "spawn_ms": timing.get("spawn_ms", 0.0),
            "first_token_ms": timing.get("first_token_ms", 0.0),
            "tool_call_ms": timing.get("tool_call_ms", 0.0),
            "total_ms": total_ms,
            "flags": list(getattr(provider, "last_flags", []) or []),
        }
        self._log_perf(perf)

        self.conversations.append_turn(
            conv_id,
            "assistant",
            reply,
            provider=provider.id,
            model=self.config.model,
            effort=self.config.thinking_effort,
            permission_mode=self.config.permission_mode,
            thinking_text=thinking_text,
            thinking_ms=thinking_ms,
            steps=steps,
            file_changes=file_changes,
            duration_ms=total_ms,
            redact=self.config.redact_pii_in_history,
        )
        self.history.append(
            {
                "role": "assistant",
                "content": reply,
                "text": reply,
                "provider": provider.id,
                "model": self.config.model,
                "thinking_text": thinking_text,
                "thinking_ms": thinking_ms,
                "steps": steps,
                "file_changes": file_changes,
                "duration_ms": total_ms,
                "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
            }
        )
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
        self._task_seq += 1
        turn_id = f"turn-{self._task_seq}"
        started = time.time()
        self._emit_turn_event(
            {
                "event": "turn_start",
                "turn_id": turn_id,
                "user_text": cmd_text,
                "provider": provider.id,
                "model": self.config.model,
                "source": source,
                "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
            }
        )
        if not self.active_conversation_id:
            self.active_conversation_id = self.conversations.create_conversation(provider=provider.id, title=cmd_text[:52])
        conv_id = self.active_conversation_id

        # Match native CLI retention: persist the prompt before capture or model work can fail.
        self.conversations.append_turn(conv_id, "user", cmd_text, provider=provider.id, redact=self.config.redact_pii_in_history)
        self.history.append({"role": "user", "content": cmd_text})

        def _finish_early(reply: str, *, aborted: bool) -> ExecutionResult:
            duration_ms = round((time.time() - started) * 1000.0, 1)
            self.conversations.append_turn(
                conv_id,
                "assistant",
                reply,
                provider=provider.id,
                duration_ms=duration_ms,
                error=reply if not aborted else "",
                redact=self.config.redact_pii_in_history,
            )
            self.history.append({"role": "assistant", "content": reply})
            self._emit_turn_event(
                {
                    "event": "turn_done",
                    "turn_id": turn_id,
                    "full_text": reply,
                    "duration_ms": duration_ms,
                    "aborted": aborted,
                    "error": reply if not aborted else "",
                }
            )
            return ExecutionResult(reply=reply)

        max_steps = max(1, min(8, int(self.config.max_agent_steps or 6)))
        last_reply = ""
        feedback = ""
        tool_call_ms = 0.0

        for step_idx in range(max_steps):
            if self._cancel_requested:
                return _finish_early("Stopped.", aborted=True)
            if self.config.display_access_enabled:
                win_title, controls = self._inspect_controls(max_ctrl=30)
                labeled_ctrls = [c for c in controls if (getattr(c, "name", "") or "").strip()]
                # Text-first UIA on step 0 when the window exposes >=8 labeled controls (avoids JPEG capture/upload).
                if step_idx == 0 and len(labeled_ctrls) >= 8 and not feedback:
                    shot = ScreenShot(0, 0, 0, 0, b"", b"")
                    ctx = format_controls_context(win_title, controls, max_items=30)
                else:
                    shot = self._capture_shot()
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
                    return _finish_early("Stopped.", aborted=True)
                if self._needs_confirmation(act):
                    desc = act.reason or f"{act.action} {act.target or act.text}".strip()
                    if not self.confirm_callback(desc):
                        return _finish_early("Action cancelled.", aborted=False)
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
        self._emit_turn_event({"event": "text_delta", "turn_id": turn_id, "text": final_reply})
        self._emit_turn_event(
            {
                "event": "turn_done",
                "turn_id": turn_id,
                "full_text": final_reply,
                "thinking_text": "",
                "thinking_ms": 0.0,
                "steps": [],
                "file_changes": [],
                "duration_ms": total_ms,
                "aborted": False,
                "error": "",
            }
        )
        self.conversations.append_turn(conv_id, "assistant", final_reply, provider=provider.id, redact=self.config.redact_pii_in_history)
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

        if kind == "wait_ms":
            ms = max(10, min(5000, int(act.delta or 250)))
            time.sleep(ms / 1000.0)
            return f"Waited {ms}ms."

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
            before_win = active_window
            msg = self.input.launch(act.target)
            deadline = time.monotonic() + 0.40
            while time.monotonic() < deadline:
                time.sleep(0.025)
                hwnd, now_win = self.uia.resolve_target_window()
                if hwnd and (low_target in (now_win or "").lower() or (now_win and now_win != before_win)):
                    self._preferred_hwnd = hwnd
                    break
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

        if kind in {"press", "hotkey"} and (act.shortcut or act.text):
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

    def execute_batch_actions(
        self,
        raw_steps: list[dict[str, Any]],
        *,
        coord_space: str = "pixel",
        return_frame: bool = True,
        frame_mode: str = "full",
        deadline_ts: float = 0.0,
        confirm_fn: Callable[[str], bool] | None = None,
        mouse_abort_px: int = 90,
        settle_min_ms: int = 50,
        settle_stable_ms: int = 90,
        settle_max_ms: int = 700,
    ) -> dict[str, Any]:
        """Execute 1..6 desktop actions with kill-switch safety, local settle detection, and optional inline fresh frame."""
        if not self.config.display_access_enabled:
            return {"ok": False, "blocked": True, "reason": "Display access is turned off", "executed": []}

        steps = list(raw_steps or [])[:MAX_BATCH_STEPS]
        if not steps:
            return {"ok": False, "error": "No actions provided.", "executed": []}

        mon_idx = int(self.config.target_monitor or 1)
        before_frame = None
        try:
            before_frame, _, _ = self.screen.grab_array(monitor_index=mon_idx)
        except Exception:
            before_frame = None

        executed: list[dict[str, Any]] = []
        aborted_reason = ""
        last_veil_cursor = _get_cursor_pos()
        esc_taps = 0
        esc_was_down = False
        eff_confirm = confirm_fn or self.confirm_callback

        for idx, raw in enumerate(steps):
            if not self.config.display_access_enabled:
                aborted_reason = "Display access is turned off"
                return {"ok": False, "blocked": True, "reason": aborted_reason, "executed": executed}
            if self._cancel_requested:
                aborted_reason = "Cancelled by user"
                break
            if deadline_ts and time.time() > deadline_ts:
                aborted_reason = "Batch deadline expired"
                break

            # Instant kill switch: double-Esc or physical mouse move between steps
            if idx > 0 and self.config.hardware_override_pause:
                esc_down = _is_escape_pressed()
                if esc_down and not esc_was_down:
                    esc_taps += 1
                esc_was_down = esc_down
                if esc_taps >= 2:
                    aborted_reason = "Aborted by double-Esc kill switch"
                    break
                now_cur = _get_cursor_pos()
                if now_cur is not None and last_veil_cursor is not None:
                    if abs(now_cur[0] - last_veil_cursor[0]) > mouse_abort_px or abs(now_cur[1] - last_veil_cursor[1]) > mouse_abort_px:
                        aborted_reason = "Aborted by physical mouse movement"
                        break

            act_name = str(raw.get("action") or "").strip().lower()
            act = AgentAction(
                action=act_name,
                x=raw.get("x"),
                y=raw.get("y"),
                coord_space=str(raw.get("coord_space") or coord_space),
                text=str(raw.get("text") or ""),
                shortcut=str(raw.get("shortcut") or raw.get("keys") or ""),
                target=str(raw.get("target") or ""),
                delta=int(raw.get("ms") or raw.get("wait_ms") or raw.get("delta") or 0),
                risky=bool(raw.get("risky", False)),
                reason=str(raw.get("reason") or ""),
            )
            if self._needs_confirmation(act, has_confirm=(eff_confirm is not None)) and eff_confirm is not None:
                desc = act.reason or f"{act.action} {act.target or act.text or act.shortcut}".strip()
                if not eff_confirm(desc):
                    aborted_reason = "Action cancelled by user"
                    break

            step_res = self.execute_verified_action(act)
            executed.append(step_res)
            last_veil_cursor = _get_cursor_pos()

            if step_res.get("blocked"):
                return {"ok": False, "blocked": True, "reason": str(step_res.get("reason") or "Display access is turned off"), "executed": executed}
            if not step_res.get("ok", True) or int(step_res.get("win32_error") or 0) != 0:
                aborted_reason = str(step_res.get("message") or "Step failed")
                break

        # Local settle + changed_bbox detection (zero LLM tokens)
        settle_info = self.screen.wait_for_settle(
            before_frame=before_frame,
            monitor_index=mon_idx,
            min_wait_ms=settle_min_ms,
            stable_ms=settle_stable_ms,
            max_wait_ms=settle_max_ms,
        )
        shot = settle_info["shot"]
        changed_bbox = settle_info["changed_bbox"]
        _, fg_title = self.uia.foreground_info()
        focused = self.uia.focused_element_info()

        result: dict[str, Any] = {
            "ok": (not aborted_reason) and all(r.get("ok", True) for r in executed),
            "executed": executed,
            "foreground_window": fg_title,
            "focused_element": focused,
            "settled": bool(settle_info["settled"]),
            "settle_ms": float(settle_info["settle_ms"]),
            "changed_bbox": changed_bbox,
        }
        if aborted_reason:
            result["aborted_reason"] = aborted_reason

        fmode = (frame_mode or "full").strip().lower()
        if return_frame and fmode != "none" and shot is not None:
            out_shot = shot
            if fmode == "changed_crop" and changed_bbox is not None:
                out_shot = shot.crop_pixel_rect(changed_bbox, pad=48)
            result["image_b64"] = out_shot.jpeg_base64
            result["monitor"] = out_shot.monitor_index
            result["width"] = out_shot.width
            result["height"] = out_shot.height
            result["origin"] = [out_shot.left, out_shot.top]
            result["dpi_scale_pct"] = out_shot.dpi_scale_pct
            result["coord_space"] = "pixel"
            result["backend"] = out_shot.backend
            result["frame_mode"] = fmode
        return result

    def _build_direct_cli(self, pid: str):
        if pid == "antigravity":
            return self._get_antigravity()
        if pid == "codex":
            return self._get_codex()
        if pid == "claude_cli":
            return self._get_claude()
        if pid == "opencode_cli":
            return self._get_opencode()
        return None

    def close(self) -> None:
        self.reset_session()
        try:
            self.screen.close()
        except Exception:
            pass
        for conn in (*self._acp_connectors.values(), self._antigravity, self._codex, self._claude, self._opencode):
            if conn is not None:
                conn.close()
