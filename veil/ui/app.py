"""Main Veil application coordinator: tray, global hotkey, stealth windows, Display Access kill switch, native-first voice, Meet Mode, and MCP bridge.

CRITICAL STARTUP RULE: When `config.local_voice_enabled` is False (default), zero local voice modules
(`faster-whisper`, Silero VAD, CUDA audio, or local TTS) are imported or initialized at startup.
"""

from __future__ import annotations

import ctypes
import json
import subprocess
import sys
import threading
import time
from ctypes import wintypes
from typing import Any

from PySide6.QtCore import QAbstractNativeEventFilter, QObject, QTimer, Qt, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from .. import __version__
from ..call_agent import CallVeilClient, ensure_callveil_credentials
from ..config import VeilConfig, normalize_display_mode, normalize_permission_mode, save_profile_md
from ..connectors.antigravity import find_agy_cli
from ..connectors.claude_cli import find_claude_cli
from ..connectors.cli_setup import launch_cli_install_and_login
from ..connectors.codex import find_codex_command, login_codex_profile
from ..connectors.router import AgentRouter, ExecutionResult
from ..history import ActivityStore
from ..plugins import PluginStore
from ..resources import find_brand_icon
from ..updater import (
    DEFAULT_UPDATE_MANIFEST_URL,
    can_use_patch,
    check_for_update,
    download_installer,
    download_patch,
    launch_installer_detached,
    launch_patch_updater_detached,
)
from ..win32.dpi import ensure_dpi_aware
from .approval import ApprovalDialog
from .bar import FloatingBar
from .dashboard import DashboardDialog
from .meet_window import MeetWindow
from .overlay import StealthOverlay
from .settings import SettingsDialog

WM_HOTKEY = 0x0312
MOD_CONTROL = 0x0002
MOD_NOREPEAT = 0x4000
VK_SPACE = 0x20
HOTKEY_ID = 0x5645  # "VE"


class _WinHotkeyFilter(QAbstractNativeEventFilter):
    def __init__(self, on_trigger) -> None:
        super().__init__()
        self._on_trigger = on_trigger

    def nativeEventFilter(self, event_type, message):  # noqa: N802
        if event_type in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == WM_HOTKEY and msg.wParam == HOTKEY_ID:
                self._on_trigger()
                return True, 0
        return False, 0


class _Bridge(QObject):
    audio_level = Signal(float)
    utterance_ready = Signal(bytes)
    meeting_utterance_ready = Signal(bytes)
    mic_error = Signal(str)
    thinking_changed = Signal(bool, str)
    status_text = Signal(str)
    task_finished = Signal(object, str)
    statuses_loaded = Signal(object, object, object)
    request_approval = Signal(str, object, object)
    meet_heard = Signal(str)
    meet_status = Signal(str, bool)
    meet_answer_ready = Signal(str, str)
    update_checked = Signal(object, str, bool)
    update_progress = Signal(int, str)
    update_downloaded = Signal(object, str)
    step_event = Signal(object)
    models_loaded = Signal(object)
    callveil_control_action = Signal(str)


def _create_tray_icon() -> QIcon:
    from ..resources import find_resource

    for rel in ("veil/assets/veil.ico", "assets/veil.ico", "veil.ico"):
        ico_path = find_resource(rel)
        if ico_path is not None:
            ic = QIcon(str(ico_path))
            if not ic.isNull() and ic.availableSizes():
                return ic
    brand = find_brand_icon()
    if brand is not None:
        ic = QIcon(str(brand))
        if not ic.isNull():
            return ic
    pix = QPixmap(64, 64)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor("#0F172A"))
    p.setPen(QPen(QColor("#38BDF8"), 5))
    p.drawEllipse(6, 6, 52, 52)
    p.end()
    return QIcon(pix)


def route_voice_backend(provider_id: str, voice_backend: str, local_voice_enabled: bool) -> tuple[str, str]:
    """Decide voice mode for the active provider: returns (mode, notice).

    mode is one of: 'cli_native' | 'veil_local' | 'unavailable'.
    """
    pid = (provider_id or "").strip().lower()
    pref = (voice_backend or "auto").strip().lower()

    if pref == "veil_local":
        if local_voice_enabled:
            return "veil_local", "Using Veil local voice stack."
        return "unavailable", "Local voice is off. Enable 'Local Voice Stack' in Settings to use it."

    # Native CLI live voice support (agy / codex)
    if pid in {"antigravity", "codex"}:
        return "cli_native", f"Launching native {pid} voice session."

    # Claude Code /voice is dictation-only, not two-way spoken conversation
    if pid == "claude_cli":
        if pref == "auto" and local_voice_enabled:
            return "veil_local", "Claude Code /voice is dictation-only; falling back to Veil local voice."
        return (
            "unavailable",
            "Claude Code's built-in /voice is dictation-only (no two-way voice). Enable 'Local Voice Stack' in Settings for local voice.",
        )

    # OpenCode and REST APIs have no built-in CLI live voice
    if pref == "auto" and local_voice_enabled:
        return "veil_local", f"{pid or 'Active provider'} has no built-in live voice; using Veil local voice."
    return (
        "unavailable",
        f"{pid or 'Active provider'} has no built-in live voice. Enable 'Local Voice Stack' in Settings to opt in.",
    )


class VeilApplication:
    """Slim Veil Qt coordinator with lazy opt-in local voice, hard Display Access kill switch, and warm CLI pass-through."""

    def __init__(self, argv: list[str] | None = None, warmup: bool = True) -> None:
        ensure_dpi_aware()
        shell32 = getattr(getattr(ctypes, "windll", None), "shell32", None)
        if shell32 is not None:
            try:
                shell32.SetCurrentProcessExplicitAppUserModelID("Zymore.Veil.Desktop")
            except Exception:
                pass

        self.qt_app = QApplication.instance() or QApplication(argv or sys.argv)
        self.qt_app.setQuitOnLastWindowClosed(False)
        self.qt_app.setApplicationName("Veil")
        self._app_icon = _create_tray_icon()
        self.qt_app.setWindowIcon(self._app_icon)

        self.config = VeilConfig.load()
        self.bridge = _Bridge()
        self.activity_store = ActivityStore()
        self.plugin_store = PluginStore()
        self._shutting_down = False
        self._cleaned_up = False
        self._busy = False
        self._pending_approval_events: set[threading.Event] = set()
        self._pending_update = None

        # Local voice components remain None unless user explicitly opts in (`local_voice_enabled=True`)
        self.stt: Any = None
        self.tts: Any = None
        self.mic: Any = None
        self.loopback: Any = None
        self._native_voice_proc: subprocess.Popen[Any] | None = None
        self._meeting_transcribing = False
        self._meet_answering = False

        # Core stealth UI surfaces
        self.overlay = StealthOverlay(
            stealth_enabled=self.config.stealth_capture,
            monitor_index=self.config.target_monitor,
        )
        self.dashboard = DashboardDialog(
            self.activity_store,
            plugin_store=self.plugin_store,
            stealth_enabled=self.config.stealth_capture,
            agent_name=self.config.agent_name,
            allow_browser_control=self.config.allow_internal_browser,
            show_browser_pane=self.config.show_browser_pane,
            initial_width=self.config.dashboard_width,
            initial_height=self.config.dashboard_height,
        )
        self.dashboard.set_ui_style(self.config.ui_style)
        self.meet_win = MeetWindow(
            stealth_enabled=self.config.stealth_capture,
            monitor_index=self.config.target_monitor,
            agent_name=self.config.agent_name,
        )
        self.settings_win = SettingsDialog(self.config, [])
        self.bar = FloatingBar(
            stealth_enabled=self.config.stealth_capture,
            tts_enabled=bool(self.config.local_voice_enabled and self.config.tts_enabled),
            meeting_audio_enabled=self.config.listen_meeting_audio,
            dictation_enabled=False,
            conversation_enabled=self.config.conversation_mode,
            agent_name=self.config.agent_name,
        )
        self.bar.set_bar_style(self.config.bar_style)
        self.bar.place_at(self.config.bar_x, self.config.bar_y, monitor_index=self.config.target_monitor)

        self.router = AgentRouter(
            config=self.config,
            confirm_callback=self._confirm_from_worker,
            status_callback=lambda msg: self._safe_emit(self.bridge.thinking_changed, True, msg),
            activity_store=self.activity_store,
            plugin_store=self.plugin_store,
            internal_browser=self.dashboard.browser_pane,
            step_callback=lambda evt: self._safe_emit(self.bridge.step_event, evt),
        )

        self._hotkey_registered = False
        self._hotkey_filter = _WinHotkeyFilter(self.toggle_bar_visibility)
        self.qt_app.installNativeEventFilter(self._hotkey_filter)

        self._connect_signals()
        self._sync_display_access_ui()
        self._sync_workspace_ui()
        self._setup_tray()
        for win in (self.bar, self.dashboard, self.settings_win, self.meet_win):
            win.setWindowIcon(self._app_icon)
        self._register_global_hotkey()
        self.qt_app.aboutToQuit.connect(self.cleanup)

        self._mcp_bridge = None
        if not self.config.start_hidden:
            self.bar.show()
            if self.config.open_dashboard_on_start:
                self.open_dashboard()

        ensure_callveil_credentials(self.config)
        self.callveil = CallVeilClient(
            self.config,
            on_voice_text=self._on_callveil_text,
            on_call_state=lambda active, info: self._safe_emit(self.bridge.status_text, info),
            on_control=self._on_callveil_control,
            get_pc_state=self._callveil_pc_state,
        )
        self.router.callveil = self.callveil

        if warmup:
            self._start_mcp_bridge()
            self.callveil.start()
            if self.config.local_voice_enabled:
                self._ensure_local_voice()
            if self.config.listen_meeting_audio:
                self._start_meet_mode()
            # Warm-spawn active CLI in background & optional CLI-only startup greeting (no Veil TTS)
            threading.Thread(target=self._startup_warmup_and_greet, daemon=True, name="veil-warmup").start()
            if self.config.auto_check_updates:
                self.check_updates(self.config.update_manifest_url or DEFAULT_UPDATE_MANIFEST_URL, silent_auto=True)

    def _ensure_local_voice(self) -> bool:
        """Lazy-import and initialize Veil's local voice stack ONLY when explicitly opted in."""
        if not self.config.local_voice_enabled:
            return False
        if self.stt is not None and self.mic is not None and self.tts is not None:
            return True
        from ..voice.audio import LoopbackRecorder, MicRecorder
        from ..voice.stt import SpeechToText
        from ..voice.tts import TextToSpeech

        self.stt = SpeechToText(
            engine=self.config.stt_engine,
            model_size=self.config.whisper_model,
            device=self.config.whisper_device,
            api_key=self.config.resolve_api_key(self.config.stt_engine),
            agent_name=self.config.effective_wake_word,
            custom_vocabulary=self.config.custom_vocabulary,
        )
        self.tts = TextToSpeech(
            enabled=self.config.tts_enabled,
            engine=self.config.tts_engine,
            preset=self.config.tts_preset,
            voice=self.config.tts_voice,
            kokoro_voice=self.config.kokoro_voice,
            rate=self.config.tts_rate,
            natural_breathing=self.config.tts_natural_breathing,
            stream_live=self.config.tts_stream_live,
            elevenlabs_api_key=self.config.elevenlabs_api_key,
            elevenlabs_voice_id=self.config.elevenlabs_voice_id,
            openai_api_key=self.config.resolve_api_key("openai"),
        )
        self.mic = MicRecorder(
            on_utterance=lambda data: self._safe_emit(self.bridge.utterance_ready, data),
            on_level=lambda lvl: self._safe_emit(self.bridge.audio_level, lvl),
            on_error=lambda err: self._safe_emit(self.bridge.mic_error, err),
            rms_threshold=self.config.vad_rms_threshold,
            silence_ms=self.config.vad_silence_ms,
            use_silero=(self.config.vad_engine == "silero"),
        )
        self.loopback = LoopbackRecorder(
            on_utterance=lambda data: self._safe_emit(self.bridge.meeting_utterance_ready, data),
            on_error=lambda err: self._safe_emit(self.bridge.mic_error, err),
        )
        threading.Thread(target=self.stt.warmup, daemon=True, name="veil-stt-warmup").start()
        return True

    def _startup_warmup_and_greet(self) -> None:
        self.router.warmup()
        if not self.config.greet_on_start or self.config.start_hidden:
            return
        # Verified: agy 1.6.2 headless stream-json emits text only (no programmatic live audio on boot).
        # Never use Veil local TTS on startup; display a brief calm JARVIS text greeting from the warm CLI.
        try:
            name = self.config.display_user_name
            prompt = f"Greet {name} briefly in one calm JARVIS-style sentence." if name else "Greet the user briefly in one calm JARVIS-style sentence."
            res = self.router.run_command(prompt, source="Startup", startup_greeting=True)
            if res.reply:
                self._safe_emit(self.bridge.status_text, res.reply)
        except Exception:
            fallback = f"Good to see you, {self.config.display_user_name}." if self.config.display_user_name else "Veil is ready."
            self._safe_emit(self.bridge.status_text, fallback)

    def _start_mcp_bridge(self) -> None:
        try:
            from ..config import default_config_dir
            from ..mcp_bridge import MCPBridgeServer
            from ..mcp_installer import register_veil_mcp

            stale = default_config_dir() / "mcp_bridge.json"
            if stale.is_file() and self._mcp_bridge is None:
                try:
                    stale.unlink()
                except OSError:
                    pass
            if self._mcp_bridge is None:
                self._mcp_bridge = MCPBridgeServer(
                    self._handle_mcp_rpc,
                    is_display_allowed=lambda: self.config.display_access_enabled,
                )
                self._mcp_bridge.start()
            register_veil_mcp()
        except Exception:
            pass

    def _handle_mcp_rpc(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        """Handle authenticated localhost MCP bridge calls without deadlocking or rejecting Veil's own CLI turn."""
        if not self.config.display_access_enabled and method in {"screenshot", "ui_controls", "desktop_act", "cdp_eval"}:
            return {"blocked": True, "reason": "Display access is turned off"}

        if method == "get_profile":
            return {"profile": self.config.format_personal_context(), "agent_name": self.config.agent_name}

        if method == "screenshot":
            from ..win32.screen import format_display_spec

            shot = self.router._capture_shot()
            return {
                "image_b64": shot.jpeg_base64,
                "monitor": shot.monitor_index,
                "width": shot.width,
                "height": shot.height,
                "origin": [shot.left, shot.top],
                "dpi_scale_pct": shot.dpi_scale_pct,
                "coord_space": "pixel",
                "display_spec": format_display_spec(shot),
            }

        if method == "ui_controls":
            max_ctrl = max(1, min(60, int(params.get("max_controls") or 40)))
            title, ctrls = self.router._inspect_controls(max_ctrl=max_ctrl, timeout_sec=0.45)
            focused = self.router.uia.focused_element_info()
            cdp = self.router.cdp.dom_summary(max_items=24) if self.config.enable_cdp and self.router.cdp.is_available() else None
            return {
                "active_window": title,
                "focused_element": focused,
                "controls": [c.to_dict() for c in ctrls[:max_ctrl]],
                "cdp": cdp,
            }

        if method == "desktop_act":
            from ..connectors.base import AgentAction

            steps = params.get("steps") or []
            default_space = str(params.get("coord_space") or "pixel")
            deadline_ts = float(params.get("_deadline_ts") or 0.0)
            results: list[dict[str, Any]] = []
            for raw in steps:
                if not self.config.display_access_enabled:
                    return {"blocked": True, "reason": "Display access is turned off", "executed": results}
                if deadline_ts and time.time() > deadline_ts:
                    raise RuntimeError("MCP desktop_act deadline expired; aborted remaining steps.")
                act = AgentAction(
                    action=str(raw.get("action") or ""),
                    x=raw.get("x"),
                    y=raw.get("y"),
                    coord_space=str(raw.get("coord_space") or default_space),
                    text=str(raw.get("text") or ""),
                    shortcut=str(raw.get("shortcut") or ""),
                    target=str(raw.get("target") or ""),
                    delta=int(raw.get("delta") or 0),
                    risky=bool(raw.get("risky", False)),
                    reason=str(raw.get("reason") or ""),
                )
                if self.router._needs_confirmation(act):
                    desc = act.reason or f"{act.action} {act.target or act.text}".strip()
                    wait_lim = min(120.0, max(1.0, deadline_ts - time.time())) if deadline_ts else 120.0
                    if not self._confirm_from_worker(desc, timeout=wait_lim):
                        return {"cancelled": True, "executed": results}
                step_res = self.router.execute_verified_action(act)
                results.append(step_res)
                if step_res.get("blocked") or not step_res.get("ok", True):
                    break
            _, fg_title = self.router.uia.foreground_info()
            return {
                "ok": all(r.get("ok", True) for r in results),
                "executed": results,
                "foreground_window": fg_title,
                "focused_element": self.router.uia.focused_element_info(),
            }

        if method == "cdp_eval":
            act = str(params.get("action") or "dom").lower()
            if act == "navigate":
                return {"message": self.router.cdp.navigate(str(params.get("url") or ""))}
            if act == "click":
                return {"message": self.router.cdp.click_label(str(params.get("target") or ""))}
            if act == "type":
                self.router.cdp.type_text(str(params.get("text") or ""), submit=False)
                return {"message": "Typed via Chrome CDP."}
            if act == "press":
                return {"message": self.router.cdp.press_key(str(params.get("target") or params.get("text") or "enter"))}
            return {"cdp": self.router.cdp.dom_summary(max_items=32)}

        if method == "call_user":
            mode = str(params.get("mode") or "").strip().lower() or None
            return self.callveil.ring_phone(str(params.get("reason") or "Veil needs your attention."), mode=mode)

        raise ValueError(f"Unknown MCP RPC method: {method}")

    def _safe_emit(self, signal, *args) -> None:
        if getattr(self, "_shutting_down", False):
            return
        try:
            signal.emit(*args)
        except RuntimeError:
            pass

    def _connect_signals(self) -> None:
        self.bar.submit_command.connect(self._run_text_command)
        self.bar.toggle_voice.connect(self.toggle_voice)
        self.bar.toggle_meeting_audio.connect(self.toggle_meeting_audio)
        self.bar.toggle_stealth.connect(self.toggle_stealth)
        self.bar.toggle_display_access.connect(self.toggle_display_access)
        self.bar.open_dashboard.connect(self.open_dashboard)
        self.bar.open_settings.connect(self.open_settings)
        self.bar.hide_to_background.connect(self.hide_bar)
        self.bar.cancel_task.connect(self.cancel_active_task)
        self.bar.new_task_requested.connect(self._on_new_task)
        self.bar.quit_requested.connect(self.quit_completely)
        self.bar.position_changed.connect(self._save_bar_position)

        self.dashboard.send_message.connect(self._run_text_command)
        self.dashboard.new_chat_requested.connect(self._on_new_task)
        self.dashboard.clear_threads_requested.connect(self._on_clear_conversations)
        self.dashboard.browser_control_changed.connect(self._on_browser_control_changed)
        self.dashboard.browser_pane_changed.connect(self._on_browser_pane_changed)
        self.dashboard.chat_dictation_toggled.connect(self.toggle_voice)
        self.dashboard.open_settings_requested.connect(self.open_settings)
        self.dashboard.model_changed.connect(self._on_workspace_model_changed)
        self.dashboard.effort_changed.connect(self._on_workspace_effort_changed)
        self.dashboard.permission_changed.connect(self._on_workspace_permission_changed)
        self.dashboard.screen_share_toggled.connect(self.toggle_display_access)
        self.dashboard.exec_mode_cycled.connect(self.toggle_display_access)
        self.dashboard.style_cycled.connect(self._on_workspace_style_cycled)
        self.dashboard.cli_install_requested.connect(self._on_install_cli)
        self.dashboard.github_plugin_status.connect(lambda msg: self._safe_emit(self.bridge.status_text, msg))
        self.dashboard.refresh_models_requested.connect(self._refresh_workspace_models)
        self.dashboard.kill_task_requested.connect(lambda _tid: self.cancel_active_task())
        self.dashboard.context_saved.connect(self._on_workspace_context_saved)
        self.dashboard.thread_selected.connect(self._on_conversation_selected)
        self.dashboard.workspace_changed.connect(self._on_workspace_dir_changed)
        self.dashboard.window_resized.connect(self._on_dashboard_resized)

        self.meet_win.ask_question.connect(self._run_meet_question)
        self.meet_win.toggle_display_access.connect(self.toggle_display_access)
        self.meet_win.quit_requested.connect(self.quit_completely)

        self.settings_win.saved.connect(self._apply_saved_settings)
        self.settings_win.test_callveil.connect(self._test_callveil)
        self.settings_win.login_codex.connect(self._login_codex_profile)
        self.settings_win.check_updates.connect(lambda url: self.check_updates(manifest_url=url, silent_auto=False))
        self.settings_win.install_update.connect(self.install_pending_update)

        self.bridge.audio_level.connect(self.bar.set_audio_level)
        self.bridge.utterance_ready.connect(self._on_utterance_ready)
        self.bridge.meeting_utterance_ready.connect(self._on_meeting_utterance_ready)
        self.bridge.mic_error.connect(lambda msg: self.bar.show_reply(msg))
        self.bridge.thinking_changed.connect(self.bar.set_thinking)
        self.bridge.status_text.connect(self.bar.show_reply)
        self.bridge.task_finished.connect(self._on_task_finished)
        self.bridge.statuses_loaded.connect(self._on_statuses_loaded)
        self.bridge.request_approval.connect(self._show_approval_dialog)
        self.bridge.meet_heard.connect(self.meet_win.set_heard)
        self.bridge.meet_status.connect(self.meet_win.set_status)
        self.bridge.meet_answer_ready.connect(self.meet_win.show_answer)
        self.bridge.update_checked.connect(self._on_update_checked)
        self.bridge.update_progress.connect(self._on_update_progress)
        self.bridge.update_downloaded.connect(self._on_update_downloaded)
        self.bridge.step_event.connect(self.dashboard.on_step_event)
        self.bridge.models_loaded.connect(self.dashboard.set_discovered_models)
        self.bridge.callveil_control_action.connect(self._handle_callveil_control_on_main_thread)

    def _setup_tray(self) -> None:
        self.tray = QSystemTrayIcon(self._app_icon, self.qt_app)
        menu = QMenu()
        act_show = QAction("Show / Hide Veil (Ctrl+Space)", menu)
        act_show.triggered.connect(self.toggle_bar_visibility)
        menu.addAction(act_show)
        act_ws = QAction("Open Workspace", menu)
        act_ws.triggered.connect(self.open_dashboard)
        menu.addAction(act_ws)
        act_disp = QAction("Toggle Display Access (Hybrid / Off)", menu)
        act_disp.triggered.connect(self.toggle_display_access)
        menu.addAction(act_disp)
        act_meet = QAction("Toggle Meet Mode (Mock Interviews)", menu)
        act_meet.triggered.connect(self.toggle_meeting_audio)
        menu.addAction(act_meet)
        act_set = QAction("Settings", menu)
        act_set.triggered.connect(self.open_settings)
        menu.addAction(act_set)
        menu.addSeparator()
        act_quit = QAction("Quit Veil", menu)
        act_quit.triggered.connect(self.quit_completely)
        menu.addAction(act_quit)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda r: self.toggle_bar_visibility() if r == QSystemTrayIcon.ActivationReason.Trigger else None)
        self.tray.show()

    def _register_global_hotkey(self) -> None:
        windll = getattr(ctypes, "windll", None)
        if windll is None:
            return
        try:
            ok = bool(windll.user32.RegisterHotKey(None, HOTKEY_ID, MOD_CONTROL | MOD_NOREPEAT, VK_SPACE))
            self._hotkey_registered = ok
        except Exception:
            self._hotkey_registered = False

    def toggle_bar_visibility(self) -> None:
        if self.bar.isVisible():
            self.bar.hide()
        else:
            self.bar.show()
            self.bar.raise_()

    def hide_bar(self) -> None:
        self.bar.hide()

    def _save_bar_position(self, x: int, y: int) -> None:
        self.config.bar_x = x
        self.config.bar_y = y
        try:
            self.config.save()
        except OSError:
            pass

    def toggle_stealth(self) -> None:
        self.config.stealth_capture = not self.config.stealth_capture
        self.config.save()
        for win in (self.bar, self.dashboard, self.overlay, self.meet_win):
            win.set_stealth(self.config.stealth_capture)
        self.bar.show_reply("Meeting stealth ON." if self.config.stealth_capture else "Meeting stealth OFF.")

    def toggle_display_access(self) -> None:
        """Hard kill switch between Hybrid (on-demand display tools) and Off (hard-blocked in MCP bridge)."""
        new_mode = "off" if self.config.display_access_enabled else "hybrid"
        self.config.execution_mode = new_mode
        self.config.save()
        if new_mode == "off":
            self.router.cancel_active()
            self.overlay.hide()
        self._sync_display_access_ui()
        self._sync_workspace_ui()
        self.bar.show_reply("Display Access ON (Hybrid)." if new_mode == "hybrid" else "Display Access OFF (Hard Blocked).")

    def _sync_display_access_ui(self) -> None:
        enabled = self.config.display_access_enabled
        self.bar.set_display_access(enabled)
        self.meet_win.set_display_access(enabled)

    def _sync_workspace_ui(self) -> None:
        self.dashboard.set_model_state(
            self.config.provider,
            self.config.model,
            self.config.fast_model,
            self.config.permission_mode,
            effort=self.config.thinking_effort,
            agent_mode=self.config.agent_mode,
            share_screen=self.config.display_access_enabled,
            exec_mode=self.config.execution_mode,
        )
        self.dashboard.set_context_state(self.config)
        self.dashboard.set_workspace_state(self.config.workspace_dir, self.config.recent_workspaces)
        self.dashboard.set_threads(self.router.conversations.list_conversations(), self.router.active_conversation_id)

    def open_dashboard(self) -> None:
        self.dashboard.show()
        self.dashboard.raise_()
        self._refresh_workspace_models()

    def _refresh_workspace_models(self) -> None:
        def _bg():
            try:
                models = self.router.discover_available_models(force_refresh=False)
                self._safe_emit(self.bridge.models_loaded, models)
            except Exception:
                pass

        threading.Thread(target=_bg, daemon=True).start()

    def toggle_voice(self) -> None:
        """Toggle live voice ON/OFF cleanly (native CLI voice first; Veil local voice only if opted in)."""
        # Click again while active -> stop cleanly
        if self._native_voice_proc is not None and self._native_voice_proc.poll() is None:
            try:
                self._native_voice_proc.terminate()
            except Exception:
                pass
            self._native_voice_proc = None
            self.bar.set_mic_active(False)
            self.bar.set_listening(False)
            self.bar.show_reply("Voice session stopped.")
            return
        if self.mic is not None and self.mic.is_running:
            self.mic.stop()
            self.bar.set_mic_active(False)
            self.bar.set_listening(False)
            self.bar.show_reply("Local mic stopped.")
            return

        try:
            prov_id = self.router.select_provider().id
        except Exception:
            prov_id = self.config.provider
        mode, notice = route_voice_backend(prov_id, self.config.voice_backend, self.config.local_voice_enabled)

        if mode == "cli_native":
            new_console = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
            if prov_id == "antigravity":
                agy = find_agy_cli()
                if agy:
                    self._native_voice_proc = subprocess.Popen(
                        [agy],
                        shell=False,
                        creationflags=new_console,
                        cwd=self.config.workspace_dir or None,
                    )
                    self.bar.set_mic_active(True)
                    self.bar.set_listening(True)
                    self.bar.show_reply("Antigravity opened — press F6 or run /voice live. Click pill again to stop.")
                    return
            elif prov_id == "codex":
                codex = find_codex_command(self.config.codex_command_override)
                if codex:
                    self._native_voice_proc = subprocess.Popen(
                        list(codex),
                        shell=False,
                        creationflags=new_console,
                        cwd=self.config.workspace_dir or None,
                    )
                    self.bar.set_mic_active(True)
                    self.bar.set_listening(True)
                    self.bar.show_reply("Codex opened — press F8 or run /voice. Click pill again to stop.")
                    return
            if self.config.local_voice_enabled:
                mode = "veil_local"
                notice = "Native CLI voice unavailable; switching to Veil local voice."
            else:
                self.bar.show_reply("Native CLI voice unavailable. Enable Local Voice in Settings to use fallback.")
                return

        if mode == "veil_local":
            if self._ensure_local_voice() and self.mic is not None:
                self.mic.start()
                self.bar.set_mic_active(True)
                self.bar.set_listening(True)
                self.bar.show_reply(notice or "Listening via Veil local voice. Click pill again to stop.")
            return

        self.bar.show_reply(notice)

    def _start_meet_mode(self) -> None:
        self.meet_win.set_display_access(self.config.display_access_enabled)
        self.meet_win.show()
        self.meet_win.raise_()
        if self.config.local_voice_enabled and self._ensure_local_voice() and self.loopback is not None:
            self.loopback.start()
        threading.Thread(target=self.router.send_meet_context, args=(True,), daemon=True).start()

    def toggle_meeting_audio(self) -> None:
        """Toggle Meet Mode (mock interviews only): routes exclusively to stealth Meet HUD, never speakers."""
        self.config.listen_meeting_audio = not self.config.listen_meeting_audio
        self.config.save()
        if self.config.listen_meeting_audio:
            self._start_meet_mode()
            self.bar.show_reply("Meet Mode ON (stealth HUD active).")
        else:
            if self.loopback is not None and self.loopback.is_running:
                self.loopback.stop()
            self.meet_win.hide()
            threading.Thread(target=self.router.send_meet_context, args=(False,), daemon=True).start()
            self.bar.show_reply("Meet Mode OFF.")

    def _run_meet_question(self, text: str) -> None:
        q = (text or "").strip()
        if not q or self._meet_answering:
            return
        self._meet_answering = True
        self.bridge.meet_heard.emit(f"[USER] {q}")
        self.bridge.meet_status.emit("Answering…", True)

        def _bg():
            try:
                res = self.router.run_command(f"[USER] {q}", source="Meet")
                self._safe_emit(self.bridge.meet_answer_ready, f"[USER] {q}", res.reply)
            except Exception as exc:
                self._safe_emit(self.bridge.meet_answer_ready, f"[USER] {q}", f"Error: {exc}")
            finally:
                self._meet_answering = False

        threading.Thread(target=_bg, daemon=True).start()

    def _on_meeting_utterance_ready(self, wav_bytes: bytes) -> None:
        if self._meeting_transcribing or self.stt is None:
            return
        self._meeting_transcribing = True

        def _bg():
            try:
                transcript = self.stt.transcribe(wav_bytes, initial_prompt="Mock interview speaker question.")
                if transcript:
                    tagged = f"[INTERVIEWER / MEETING] {transcript}"
                    self._safe_emit(self.bridge.meet_heard, tagged)
                    if self.config.listen_meeting_audio and not self._meet_answering:
                        self._meet_answering = True
                        self._safe_emit(self.bridge.meet_status, "Answering…", True)
                        try:
                            res = self.router.run_command(tagged, source="Meet")
                            self._safe_emit(self.bridge.meet_answer_ready, tagged, res.reply)
                        finally:
                            self._meet_answering = False
            except Exception:
                pass
            finally:
                self._meeting_transcribing = False

        threading.Thread(target=_bg, daemon=True).start()

    def _on_utterance_ready(self, wav_bytes: bytes) -> None:
        if self.stt is None or self._busy:
            return

        def _bg():
            try:
                transcript = self.stt.transcribe(wav_bytes)
                if not transcript:
                    return
                if self.config.listen_meeting_audio:
                    self._run_meet_question(transcript)
                else:
                    self._run_text_command(f"[USER] {transcript}" if self.config.listen_meeting_audio else transcript)
            except Exception:
                pass

        threading.Thread(target=_bg, daemon=True).start()

    def _run_text_command(self, text: str) -> None:
        if self._busy:
            return
        self.router.note_foreground_window()
        self._busy = True
        self.bar.set_thinking(True, "Thinking…")
        self.dashboard.set_busy(True, f"Running: {text[:36]}")

        def _worker():
            try:
                res = self.router.run_command(text, source="Text")
                self._safe_emit(self.bridge.task_finished, res, "")
            except Exception as exc:
                self._safe_emit(self.bridge.task_finished, None, str(exc))

        threading.Thread(target=_worker, daemon=True).start()

    def _on_task_finished(self, result: ExecutionResult | None, error: str) -> None:
        self._busy = False
        self.bar.set_thinking(False, "")
        self.dashboard.set_busy(False, "")
        if error:
            self.bar.show_reply(f"Error: {error}")
            return
        if result is None:
            return
        if result.ui_command == "hide":
            self.hide_bar()
        elif result.ui_command == "stealth_on":
            if not self.config.stealth_capture:
                self.toggle_stealth()
        elif result.ui_command == "stealth_off":
            if self.config.stealth_capture:
                self.toggle_stealth()
        elif result.ui_command == "display_on":
            if not self.config.display_access_enabled:
                self.toggle_display_access()
        elif result.ui_command == "display_off":
            if self.config.display_access_enabled:
                self.toggle_display_access()
        elif result.ui_command == "meeting_on":
            if not self.config.listen_meeting_audio:
                self.toggle_meeting_audio()
        elif result.ui_command == "meeting_off":
            if self.config.listen_meeting_audio:
                self.toggle_meeting_audio()
        elif result.ui_command == "show_numbers" and result.overlay_controls:
            self.overlay.show_controls(result.overlay_controls)
        elif result.ui_command == "new_task":
            self._on_new_task()
        elif result.ui_command == "settings":
            self.open_settings()
        elif result.ui_command == "start_voice":
            self.toggle_voice()

        if result.reply:
            self.bar.show_reply(result.reply)
            if self.config.local_voice_enabled and self.config.tts_enabled and self.tts is not None and not self.config.listen_meeting_audio:
                self.tts.speak(result.reply)
        self._sync_workspace_ui()

    def cancel_active_task(self) -> None:
        self.router.cancel_active()
        self._busy = False
        self.bar.set_thinking(False, "")
        self.dashboard.set_busy(False, "")
        self.bar.show_reply("Stopped.")

    def _on_new_task(self) -> None:
        self.router.reset_session()
        self._sync_workspace_ui()
        self.dashboard.set_thread_messages([], "")
        self.bar.show_reply("Started a new conversation.")

    def _on_clear_conversations(self) -> None:
        self.router.conversations.clear_all()
        self._on_new_task()

    def _on_conversation_selected(self, conv_id: str) -> None:
        msgs = self.router.switch_conversation(conv_id)
        self.dashboard.set_thread_messages(msgs, conv_id)

    def _on_browser_control_changed(self, allowed: bool) -> None:
        self.config.allow_internal_browser = bool(allowed)
        self.config.save()

    def _on_browser_pane_changed(self, visible: bool) -> None:
        self.config.show_browser_pane = bool(visible)
        self.config.save()

    def _on_workspace_model_changed(self, provider: str, model: str) -> None:
        self.config.provider = provider
        self.config.model = model
        self.config.save()
        self.router.update_config(self.config)
        self._sync_workspace_ui()

    def _on_workspace_effort_changed(self, effort: str) -> None:
        self.config.thinking_effort = effort
        self.config.save()
        self.router.update_config(self.config)

    def _on_workspace_permission_changed(self, mode: str) -> None:
        self.config.permission_mode = normalize_permission_mode(mode)
        self.config.save()
        self.router.update_config(self.config)
        self._sync_workspace_ui()

    def _on_workspace_style_cycled(self) -> None:
        order = ("obsidian", "paper", "midnight", "contrast")
        cur = self.config.ui_style if self.config.ui_style in order else "obsidian"
        self.config.ui_style = order[(order.index(cur) + 1) % len(order)]
        self.config.save()
        self.dashboard.set_ui_style(self.config.ui_style)

    def _on_install_cli(self, cli_id: str) -> None:
        msg = launch_cli_install_and_login(cli_id)
        self.bar.show_reply(msg)

    def _on_workspace_context_saved(self, payload: str) -> None:
        try:
            d = json.loads(payload)
            self.config.profile_first_name = str(d.get("profile_first_name") or "").strip()
            self.config.profile_last_name = str(d.get("profile_last_name") or "").strip()
            self.config.profile_email = str(d.get("profile_email") or "").strip()
            self.config.profile_phone = str(d.get("profile_phone") or "").strip()
            self.config.personal_context = str(d.get("personal_context") or "").strip()
            save_profile_md(self.config.personal_context)
            self.config.save()
        except Exception:
            pass

    def _on_workspace_dir_changed(self, ws_dir: str) -> None:
        self.config.workspace_dir = (ws_dir or "").strip()
        if self.config.workspace_dir and self.config.workspace_dir not in self.config.recent_workspaces:
            self.config.recent_workspaces = [self.config.workspace_dir, *self.config.recent_workspaces][:8]
        self.config.save()
        self.router.update_config(self.config)
        self._sync_workspace_ui()

    def _on_dashboard_resized(self, w: int, h: int) -> None:
        self.config.dashboard_width = max(640, int(w))
        self.config.dashboard_height = max(480, int(h))
        try:
            self.config.save()
        except OSError:
            pass

    def open_settings(self) -> None:
        self.settings_win.set_config_and_statuses(self.config, [])
        self.settings_win.show()
        self.settings_win.raise_()

        def _bg():
            statuses = self.router.all_provider_statuses()
            self._safe_emit(self.bridge.statuses_loaded, statuses, [], [])

        threading.Thread(target=_bg, daemon=True).start()

    def _on_statuses_loaded(self, statuses, displays, windows) -> None:
        self.settings_win.update_statuses(statuses, displays, windows)

    def _apply_saved_settings(self, updated: VeilConfig) -> None:
        self.config = updated
        self.config.save()
        self.router.update_config(self.config)
        self._sync_display_access_ui()
        self._sync_workspace_ui()
        if self.config.local_voice_enabled:
            self._ensure_local_voice()

    def _login_codex_profile(self, data: dict) -> None:
        login_codex_profile(
            codex_home=str(data.get("codex_home") or ""),
            command_override=str(data.get("command") or ""),
        )

    def _test_callveil(self, reason: str = "") -> None:
        threading.Thread(target=self.callveil.ring_phone, args=(reason or "Test alert from Veil.",), daemon=True).start()

    def _on_callveil_text(self, text: str) -> tuple[str, bytes]:
        res = self.router.run_command(text, source="CallVeil")
        return res.reply, b""

    def _on_callveil_control(self, action: str, payload: dict) -> None:
        self._safe_emit(self.bridge.callveil_control_action, action)

    def _handle_callveil_control_on_main_thread(self, action: str) -> None:
        if action == "cancel_task":
            self.cancel_active_task()
        elif action == "reset_session":
            self._on_new_task()

    def _callveil_pc_state(self) -> dict[str, Any]:
        return {
            "execution_mode": self.config.execution_mode,
            "permission_mode": self.config.permission_mode,
            "busy": self._busy,
        }

    def _confirm_from_worker(self, description: str, timeout: float = 120.0) -> bool:
        if getattr(self, "_shutting_down", False):
            return False
        evt = threading.Event()
        box = [False]
        self._pending_approval_events.add(evt)
        try:
            self._safe_emit(self.bridge.request_approval, description, evt, box)
            evt.wait(timeout=max(1.0, float(timeout)))
            evt.set()
            return False if self._shutting_down else box[0]
        finally:
            self._pending_approval_events.discard(evt)

    def _show_approval_dialog(self, description: str, evt: threading.Event, box: list[bool]) -> None:
        if evt.is_set():
            return
        dlg = ApprovalDialog(description, stealth_enabled=self.config.stealth_capture)
        res = dlg.exec()
        if not evt.is_set():
            box[0] = res == ApprovalDialog.DialogCode.Accepted
            evt.set()

    def check_updates(self, manifest_url: str = "", silent_auto: bool = False) -> None:
        url = (manifest_url or self.config.update_manifest_url or DEFAULT_UPDATE_MANIFEST_URL).strip()

        def _worker():
            try:
                info = check_for_update(__version__, url)
                self._safe_emit(self.bridge.update_checked, info, "", silent_auto)
            except Exception as exc:
                self._safe_emit(self.bridge.update_checked, None, str(exc), silent_auto)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_update_checked(self, info, error: str, silent_auto: bool) -> None:
        if error:
            if not silent_auto:
                self.settings_win.set_update_status(f"Update check failed: {error}", False)
            return
        if info is None:
            if not silent_auto:
                self.settings_win.set_update_status(f"Up to date (v{__version__}).", False)
            return
        self._pending_update = info
        self.settings_win.set_update_status(f"Update available: v{info.version}", True)

    def install_pending_update(self) -> None:
        info = self._pending_update
        if info is None:
            return

        def _dl():
            try:
                if can_use_patch(info):
                    p = download_patch(info, on_progress=lambda d, t: self._safe_emit(self.bridge.update_progress, int(d * 100 / max(1, t)), "Downloading patch…"))
                else:
                    p = download_installer(info, on_progress=lambda d, t: self._safe_emit(self.bridge.update_progress, int(d * 100 / max(1, t)), "Downloading installer…"))
                self._safe_emit(self.bridge.update_downloaded, p, "")
            except Exception as exc:
                self._safe_emit(self.bridge.update_downloaded, None, str(exc))

        threading.Thread(target=_dl, daemon=True).start()

    def _on_update_progress(self, pct: int, text: str) -> None:
        self.settings_win.set_update_status(f"{text} ({pct}%)", False, pct)

    def _on_update_downloaded(self, path, error: str) -> None:
        if error or path is None:
            self.settings_win.set_update_status(f"Download failed: {error}", True)
            return
        if str(path).lower().endswith(".zip"):
            launch_patch_updater_detached(path)
        else:
            launch_installer_detached(path)
        self.quit_completely()

    def quit_completely(self) -> None:
        self.cleanup()
        self.qt_app.quit()

    def run(self) -> int:
        return self.qt_app.exec()

    def cleanup(self) -> None:
        if self._cleaned_up:
            return
        self._cleaned_up = True
        self._shutting_down = True
        for evt in list(self._pending_approval_events):
            evt.set()
        if self._mcp_bridge is not None:
            self._mcp_bridge.stop()
        if self._native_voice_proc is not None and self._native_voice_proc.poll() is None:
            try:
                self._native_voice_proc.terminate()
            except Exception:
                pass
            self._native_voice_proc = None
        if self.mic is not None:
            try:
                self.mic.stop()
            except Exception:
                pass
        if self.loopback is not None:
            try:
                self.loopback.stop()
            except Exception:
                pass
        if self.tts is not None:
            try:
                self.tts.stop()
            except Exception:
                pass
        try:
            self.callveil.stop()
        except Exception:
            pass
        self.router.close()
        if self._hotkey_registered:
            windll = getattr(ctypes, "windll", None)
            if windll is not None:
                try:
                    windll.user32.UnregisterHotKey(None, HOTKEY_ID)
                except Exception:
                    pass
