"""Main Veil application coordinator: global hotkey, tray icon, mic + meeting audio, TTS, and agent worker."""

from __future__ import annotations

import ctypes
import json
import math
import secrets
import sys
import threading
import time
from ctypes import wintypes
from pathlib import Path
from typing import Any

from PySide6.QtCore import QAbstractNativeEventFilter, QObject, QTimer, Qt, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from .. import __version__
from ..call_agent import CallVeilClient, decode_audio_to_wav16k, ensure_callveil_credentials
from ..config import VeilConfig
from ..connectors.router import AgentRouter, ExecutionResult
from ..history import ActivityStore
from ..macros import MacroStore
from ..plugins import PluginStore
from ..resources import find_brand_icon
from ..telemetry import ensure_install_id, send_heartbeat
from ..updater import (
    DEFAULT_UPDATE_MANIFEST_URL,
    can_use_patch,
    check_for_update,
    download_installer,
    download_patch,
    launch_installer_detached,
    launch_patch_updater_detached,
)
from ..voice.audio import LoopbackRecorder, MicRecorder
from ..voice.stt import SpeechToText, StreamingDictationStabilizer, cleanup_dictation
from ..voice.tts import TextToSpeech
from ..voice.wake import WakeEnrollmentStore, match_wake_word
from ..win32.dpi import ensure_dpi_aware
from .approval import ApprovalDialog
from .bar import FloatingBar
from .dashboard import DashboardDialog
from .meet_window import MeetWindow
from .overlay import StealthOverlay
from .settings import SettingsDialog

WM_HOTKEY = 0x0312
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_NOREPEAT = 0x4000
VK_SPACE = 0x20
HOTKEY_ID = 0x5645  # "VE"


class _WinHotkeyFilter(QAbstractNativeEventFilter):
    """Catches global Win32 WM_HOTKEY events even when Veil is hidden in the background tray."""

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
    """Thread-safe signals from audio/worker threads back to the Qt main thread."""

    audio_level = Signal(float)
    speech_started = Signal()
    partial_transcript = Signal(int, str)
    utterance_ready = Signal(bytes)
    meeting_utterance_ready = Signal(bytes)
    meeting_caption = Signal(str)
    mic_error = Signal(str)
    thinking_changed = Signal(bool, str)
    status_text = Signal(str)
    task_finished = Signal(object, str)  # ExecutionResult | None, error_str
    speaking_changed = Signal(bool, str)
    statuses_loaded = Signal(object, object, object)  # statuses, displays, windows
    request_approval = Signal(str, object, object)  # description, event, result_box
    wake_activated = Signal(bool)  # True = speak short ready cue
    meet_heard = Signal(str)
    meet_status = Signal(str, bool)
    meet_answer_ready = Signal(str, str)
    update_checked = Signal(object, str, bool)  # UpdateInfo | None, message, silent_auto
    update_progress = Signal(int, str)  # pct (0-100), status text
    update_downloaded = Signal(object, str)  # Path | None, error
    step_event = Signal(object)  # Running task step payload dict
    stream_delta = Signal(str)  # Live CLI text chunk streamed directly into chat window
    models_loaded = Signal(object)  # Live CLI model list
    wake_train_status = Signal(str, bool)  # status text, active training flag
    voice_profile_status = Signal(str, str)  # status text, applied profile id
    callveil_control_action = Signal(str)  # 'cancel_task' | 'reset_session' | 'sync_ui' (always runs on Qt main thread)


def _create_tray_icon() -> QIcon:
    from ..resources import find_resource

    # Prefer the multi-frame Windows .ico first for sharp 16/24/32/48/256px tray & taskbar rendering.
    for rel in ("veil/assets/veil.ico", "assets/veil.ico", "veil.ico"):
        ico_path = find_resource(rel)
        if ico_path is not None:
            ic = QIcon(str(ico_path))
            if not ic.isNull() and ic.availableSizes():
                return ic

    for rel in ("veil/assets/logo.png", "veil/assets/logo_mark.png", "assets/logo.png", "assets/logo_mark.png"):
        png_path = find_resource(rel)
        if png_path is not None:
            base = QPixmap(str(png_path))
            if not base.isNull():
                ic = QIcon()
                for sz in (16, 24, 32, 48, 64, 128, 256):
                    ic.addPixmap(
                        base.scaled(
                            sz,
                            sz,
                            Qt.AspectRatioMode.KeepAspectRatio,
                            Qt.TransformationMode.SmoothTransformation,
                        )
                    )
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
    p.setBrush(QColor("#38BDF8"))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawEllipse(23, 23, 18, 18)
    p.end()
    return QIcon(pix)


class VeilApplication:
    """Runs Veil with System Tray, global hotkey, stealth windows, two-way voice, meeting ear, and AI router."""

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
        self.macro_store = MacroStore()
        self._shutting_down = False

        self.overlay = StealthOverlay(
            stealth_enabled=self.config.stealth_capture,
            monitor_index=self.config.target_monitor,
        )
        self.dashboard = DashboardDialog(
            self.activity_store,
            plugin_store=self.plugin_store,
            macro_store=self.macro_store,
            stealth_enabled=self.config.stealth_capture,
            agent_name=self.config.agent_name,
            allow_browser_control=self.config.allow_internal_browser,
            show_browser_pane=self.config.show_browser_pane,
            initial_width=getattr(self.config, "dashboard_width", 980),
            initial_height=getattr(self.config, "dashboard_height", 700),
        )
        self.dashboard.set_ui_style(getattr(self.config, "ui_style", "obsidian"))
        self.meet_win = MeetWindow(
            stealth_enabled=self.config.stealth_capture,
            monitor_index=self.config.target_monitor,
            agent_name=self.config.agent_name,
        )
        self.settings_win = SettingsDialog(self.config, [])
        self.settings_win.saved.connect(self._apply_saved_settings)
        self.settings_win.preview_voice.connect(self._preview_voice)
        self.settings_win.train_wake.connect(self._start_wake_training)
        self.settings_win.clear_wake.connect(self._clear_wake_training)
        self.settings_win.apply_voice_profile.connect(self._apply_voice_profile)
        self.settings_win.test_callveil.connect(self._test_callveil)
        self.settings_win.login_codex.connect(self._login_codex_profile)
        self.settings_win.check_updates.connect(lambda url: self.check_updates(manifest_url=url, silent_auto=False))
        self.settings_win.install_update.connect(self.install_pending_update)
        self._pending_update = None
        self.wake_store = WakeEnrollmentStore()
        self._wake_training_target = ""
        self._wake_training_samples: list[bytes] = []
        self._wake_training_transcripts: list[str] = []
        self.bar = FloatingBar(
            stealth_enabled=self.config.stealth_capture,
            tts_enabled=self.config.tts_enabled and self.config.tts_engine != "off",
            meeting_audio_enabled=self.config.listen_meeting_audio,
            dictation_enabled=self.config.dictation_mode,
            conversation_enabled=self.config.conversation_mode,
            agent_name=self.config.agent_name,
        )
        self.bar.set_bar_style(getattr(self.config, "bar_style", "pet"))
        self.bar.place_at(self.config.bar_x, self.config.bar_y, monitor_index=self.config.target_monitor)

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
            natural_breathing=getattr(self.config, "tts_natural_breathing", True),
            stream_live=getattr(self.config, "tts_stream_live", True),
            elevenlabs_api_key=getattr(self.config, "elevenlabs_api_key", ""),
            elevenlabs_voice_id=getattr(self.config, "elevenlabs_voice_id", "JBFqnCBsd6RMkjVDRZzb"),
            openai_api_key=self.config.resolve_api_key("openai"),
            on_speaking_change=lambda speaking, text: self._safe_emit(self.bridge.speaking_changed, speaking, text),
        )
        self.mic = MicRecorder(
            on_utterance=lambda data: self._safe_emit(self.bridge.utterance_ready, data),
            on_speech_start=lambda: self._safe_emit(self.bridge.speech_started),
            on_level=lambda lvl: self._safe_emit(self.bridge.audio_level, lvl),
            on_error=lambda err: self._safe_emit(self.bridge.mic_error, err),
            on_partial_pcm=self._on_partial_pcm,
            rms_threshold=self.config.vad_rms_threshold,
            silence_ms=self.config.vad_silence_ms,
            use_silero=(self.config.vad_engine == "silero"),
        )
        self.loopback = LoopbackRecorder(
            on_utterance=lambda data: self._safe_emit(self.bridge.meeting_utterance_ready, data),
            on_error=lambda err: self._safe_emit(self.bridge.mic_error, err),
        )
        self.router = AgentRouter(
            config=self.config,
            confirm_callback=self._confirm_from_worker,
            status_callback=lambda msg: self._safe_emit(self.bridge.thinking_changed, True, msg),
            activity_store=self.activity_store,
            plugin_store=self.plugin_store,
            internal_browser=self.dashboard.browser_pane,
            macro_store=self.macro_store,
            step_callback=lambda evt: self._safe_emit(self.bridge.step_event, evt),
            stream_callback=lambda chunk: self._safe_emit(self.bridge.stream_delta, chunk),
        )

        self._busy = False
        self._busy_lock = threading.Lock()
        self._cleaned_up = False
        self._pending_approval_events: set[threading.Event] = set()
        self._streaming_stt_busy = False
        self._chat_dictating = False
        self._last_dictated_len = 0
        self._esc_was_down = False
        self._esc_last_tap = 0.0
        self._dictation_seq = 0
        self._dictation_stabilizer = StreamingDictationStabilizer()
        self._meeting_transcribing = False
        self._meet_answering = False
        self._last_meet_question = ""
        self._wake_active_until = 0.0
        self._idle_warning_sent = False
        self._speaking_warning = False
        self._last_applied_monitor = self.config.target_monitor
        self._hotkey_registered = False
        self._hotkey_filter = _WinHotkeyFilter(self.toggle_bar_visibility)
        self.qt_app.installNativeEventFilter(self._hotkey_filter)

        self._wake_timer = QTimer(self.qt_app)
        self._wake_timer.setInterval(1000)
        self._wake_timer.timeout.connect(self._check_wake_timeout)
        self._wake_timer.start()

        self._esc_timer = QTimer(self.qt_app)
        self._esc_timer.setInterval(75)
        self._esc_timer.timeout.connect(self._poll_double_escape)

        self._connect_signals()
        self.dashboard.set_model_state(
            self.config.provider,
            self.config.model,
            self.config.fast_model,
            self.config.permission_mode,
            effort=self.config.thinking_effort,
            agent_mode=self.config.agent_mode,
        )
        self.dashboard.set_context_state(self.config)
        self.dashboard.set_workspace_state(
            getattr(self.config, "workspace_dir", ""),
            getattr(self.config, "recent_workspaces", []),
        )
        if getattr(self.router, "memory", None) is not None:
            try:
                self.dashboard.set_threads(self.router.memory.list_threads(), self.router.active_thread_id)
                self.dashboard.set_thread_messages([], self.router.active_thread_id)
            except Exception:
                pass
        self._setup_tray()
        self.bar.setWindowIcon(self._app_icon)
        self.dashboard.setWindowIcon(self._app_icon)
        self.settings_win.setWindowIcon(self._app_icon)
        self.meet_win.setWindowIcon(self._app_icon)
        self._register_global_hotkey()

        self.qt_app.aboutToQuit.connect(self.cleanup)
        self._mcp_bridge = None

        if self.config.listen_meeting_audio:
            self.loopback.start()
            if self.loopback.is_running:
                self.meet_win.show()
        if not self.config.start_hidden:
            self.bar.show()
            if getattr(self.config, "open_dashboard_on_start", True):
                self.open_dashboard()
        ensure_callveil_credentials(self.config)
        ensure_install_id(self.config)
        self._callveil_lock = threading.Lock()
        self.callveil = CallVeilClient(
            self.config,
            on_voice_audio=self._on_callveil_audio,
            on_voice_text=self._on_callveil_text,
            on_call_state=lambda active, info: self._safe_emit(self.bridge.status_text, info),
            on_control=self._on_callveil_control,
            get_pc_state=self._callveil_pc_state,
        )
        # Share the live CallVeil client with AgentRouter so phone DND/mute state is respected.
        self.router.callveil = self.callveil
        # Pre-warm Whisper, Codex, MCP bridge & CLI registration concurrently in background.
        if warmup:
            self._start_mcp_bridge()
            self._warmup_background()
            self.callveil.start()
            if self.config.wake_word_enabled:
                self._start_standby_mic()
            if not self.config.start_hidden and getattr(self.config, "greet_on_start", True):
                QTimer.singleShot(500, self._speak_startup_greeting)
            if self.config.auto_check_updates:
                self.check_updates(
                    self.config.update_manifest_url or DEFAULT_UPDATE_MANIFEST_URL,
                    silent_auto=True,
                )
            send_heartbeat(self.config, event="startup", async_send=True)
            self._telemetry_timer = QTimer(self.qt_app)
            self._telemetry_timer.setInterval(20 * 60 * 1000)
            self._telemetry_timer.timeout.connect(
                lambda: send_heartbeat(self.config, event="heartbeat", async_send=True)
            )
            self._telemetry_timer.start()

    def _start_standby_mic(self) -> None:
        if not self.mic.is_running:
            self.mic.start()
        if self.mic.is_running:
            self.bar.set_mic_active(True)
            self._wake_active_until = 0.0
            self.bar.set_listening(False)

    def _speak_startup_greeting(self) -> None:
        if getattr(self, "_shutting_down", False):
            return
        if not self.config.tts_enabled or getattr(self.config, "speech_mode", "all") == "silent":
            return
        nick = (getattr(self.config, "user_nickname", "") or "").strip() or (
            getattr(self.config, "profile_first_name", "") or ""
        ).strip()
        greeting = f"Hi {nick}, how are you?" if nick else "Hi, how are you?"
        self.bar.show_reply(greeting)
        self.tts.speak(greeting)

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
                self._mcp_bridge = MCPBridgeServer(self._handle_mcp_rpc)
                self._mcp_bridge.start()
            # Register MCP synchronously before _warmup_background() starts Codex app-server.
            self.router._mcp_clients = register_veil_mcp()
        except Exception:
            pass

    def _assert_mcp_caller_allowed(self, params: dict[str, Any]) -> None:
        """Allow an MCP action during an active model turn; reject conflicting external callers."""
        if not self._busy:
            return
        in_turn = bool(getattr(self.router, "_in_model_turn", False))
        expected_tok = str(getattr(self.router, "_mcp_internal_token", "") or "")
        active_pid = str(getattr(self.router, "_active_provider_id", "") or "")
        caller_tok = str(params.get("_internal_token") or "")
        caller_pid = str(params.get("_caller_id") or "")
        if not in_turn:
            raise RuntimeError("Veil is busy with another task; retry once it finishes.")
        # Antigravity CLI may route MCP calls through a shared host process that does not inherit
        # Veil's per-turn env vars; allow empty caller_tok only when Antigravity owns the turn.
        if active_pid == "antigravity" and not caller_tok:
            return
        is_active_caller = (
            bool(expected_tok)
            and secrets.compare_digest(caller_tok, expected_tok)
            and (not active_pid or caller_pid == active_pid)
        )
        if not is_active_caller:
            raise RuntimeError("Veil is busy with another task; retry once it finishes.")

    def _handle_mcp_rpc(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        exec_mode = str(getattr(getattr(self, "config", None), "execution_mode", "hybrid") or "hybrid").strip().lower()
        if exec_mode == "offline" and method in {"screenshot", "ui_controls", "desktop_act", "cdp_eval"}:
            raise RuntimeError("Display/screen-share MCP tools are disabled in Offline mode.")
        if method == "get_profile":
            return {"profile": self.config.format_personal_context(), "agent_name": self.config.agent_name}
        if method == "screenshot":
            if params.get("save_reference"):
                entry = self.router.pin_reference(label=str(params.get("label") or ""))
                return {"pinned": entry}
            shot = self.router._capture_shot()
            from ..win32.screen import format_display_spec

            return {
                "image_b64": shot.jpeg_base64,
                "display_spec": format_display_spec(shot, quality=self.config.screenshot_quality),
            }
        if method == "ui_controls":
            title, ctrls = self.router._inspect_controls(max_ctrl=28, timeout_sec=0.35)
            cdp = self.router.cdp.dom_summary(max_items=28) if self.router.cdp.is_available() else None
            return {
                "active_window": title,
                "controls": [f"[{c.index}] {c.role}: {c.name}" for c in ctrls[:28]],
                "cdp": cdp,
            }
        if method == "desktop_act":
            from ..connectors.base import AgentAction

            self._assert_mcp_caller_allowed(params)
            if not self.router._action_lock.acquire(timeout=5.0):
                raise RuntimeError("Veil is busy executing another desktop task; retry shortly.")
            try:
                steps = params.get("steps") or []
                deadline_ts = float(params.get("_deadline_ts") or 0.0)
                active_win = self.router._active_title()
                results: list[str] = []
                for raw in steps:
                    if deadline_ts and time.time() > deadline_ts:
                        raise RuntimeError("MCP desktop_act deadline expired; aborted remaining steps.")
                    act = AgentAction(
                        action=str(raw.get("action") or ""),
                        x=raw.get("x"),
                        y=raw.get("y"),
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
                        if deadline_ts and time.time() > deadline_ts:
                            raise RuntimeError("MCP approval deadline expired; action aborted.")
                    msg = self.router._execute_action(act, shot=None, active_window=active_win)
                    results.append(msg or act.action)
                    if hasattr(self.router, "_mcp_actions_this_turn"):
                        lbl = f"mcp:{act.action}({act.target or act.shortcut or act.text or act.delta})"
                        self.router._mcp_actions_this_turn.append(lbl)
                return {"executed": results}
            finally:
                self.router._action_lock.release()
        if method == "cdp_eval":
            self._assert_mcp_caller_allowed(params)
            if not self.router._action_lock.acquire(timeout=5.0):
                raise RuntimeError("Veil is busy executing another browser/desktop task; retry shortly.")
            try:
                act = str(params.get("action") or "dom").lower()
                if hasattr(self.router, "_mcp_actions_this_turn"):
                    self.router._mcp_actions_this_turn.append(f"mcp:cdp_{act}({params.get('target') or params.get('url') or ''})")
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
            finally:
                self.router._action_lock.release()
        if method == "notify":
            msg = str(params.get("message") or "").strip()
            if msg:
                self._safe_emit(self.bridge.task_finished, ExecutionResult(reply=msg), "")
            return {"notified": bool(msg)}
        if method == "ask_user":
            q = str(params.get("question") or "").strip()
            approved = self._confirm_from_worker(q) if q else False
            return {"approved": approved, "question": q}
        if method == "call_user":
            mode = str(params.get("mode") or "").strip().lower() or None
            if hasattr(self.router, "_mcp_actions_this_turn"):
                self.router._mcp_actions_this_turn.append(f"mcp:call_user({mode or 'ring'})")
            return self.callveil.ring_phone(str(params.get("reason") or "Veil needs your attention."), mode=mode)
        if method == "memory_search":
            hits = self.router.memory.search_memory(
                str(params.get("query") or ""),
                thread_id=self.router.active_thread_id,
                limit=int(params.get("limit") or 5),
            )
            return {"hits": hits}
        if method == "memory_remember":
            fact = str(params.get("fact") or "").strip()
            key = str(params.get("key") or f"cli_{fact[:32]}")
            self.router.memory.upsert_fact(
                key,
                fact,
                category=str(params.get("category") or "cli_fact"),
                source_thread=self.router.active_thread_id,
            )
            return {"stored": True, "key": key}
        if method == "memory_forget":
            removed = self.router.memory.forget_fact(str(params.get("query") or ""))
            return {"removed": removed}
        raise ValueError(f"Unknown MCP RPC method: {method}")

    def _safe_emit(self, signal, *args) -> None:
        if getattr(self, "_shutting_down", False):
            return
        try:
            signal.emit(*args)
        except RuntimeError:
            pass

    def _warmup_background(self) -> None:
        threading.Thread(target=self.stt.warmup, daemon=True).start()
        threading.Thread(target=self.router.warmup, daemon=True).start()

    def _connect_signals(self) -> None:
        self.bar.submit_command.connect(self._run_text_command)
        self.bar.toggle_voice.connect(self.toggle_voice)
        self.bar.toggle_conversation.connect(lambda: self.toggle_conversation())
        self.bar.toggle_dictation.connect(lambda: self.toggle_dictation())
        self.bar.toggle_meeting_audio.connect(self.toggle_meeting_audio)
        self.bar.toggle_stealth.connect(self.toggle_stealth)
        self.bar.toggle_tts.connect(self.toggle_tts)
        self.bar.pin_reference_requested.connect(self.pin_reference_screenshot)
        self.bar.toggle_agent_requested.connect(self._on_workspace_agent_mode_toggled)
        self.bar.open_dashboard.connect(self.open_dashboard)
        self.bar.open_settings.connect(self.open_settings)
        self.bar.hide_to_background.connect(self.hide_bar)
        self.bar.cancel_task.connect(self.cancel_active_task)
        self.bar.new_task_requested.connect(self._on_new_task)
        self.bar.quit_requested.connect(self.quit_completely)
        self.bar.position_changed.connect(self._save_bar_position)
        self.dashboard.send_message.connect(self._run_text_command)
        self.dashboard.new_chat_requested.connect(self._start_fresh_chat_session)
        self.dashboard.clear_threads_requested.connect(self._on_clear_threads)
        self.dashboard.browser_control_changed.connect(self._on_browser_control_changed)
        self.dashboard.browser_pane_changed.connect(self._on_browser_pane_changed)
        self.dashboard.chat_dictation_toggled.connect(lambda: self.toggle_chat_dictation())
        self.dashboard.plugins_changed.connect(lambda: None)
        self.dashboard.open_settings_requested.connect(self.open_settings)
        self.dashboard.model_changed.connect(self._on_workspace_model_changed)
        self.dashboard.effort_changed.connect(self._on_workspace_effort_changed)
        self.dashboard.permission_changed.connect(self._on_workspace_permission_changed)
        self.dashboard.agent_mode_toggled.connect(self._on_workspace_agent_mode_toggled)
        self.dashboard.screen_share_toggled.connect(self._on_workspace_screen_share_toggled)
        self.dashboard.exec_mode_cycled.connect(self._on_workspace_exec_mode_cycled)
        self.dashboard.style_cycled.connect(self._on_workspace_style_cycled)
        self.dashboard.cli_install_requested.connect(self._on_install_cli)
        self.dashboard.github_plugin_status.connect(lambda msg: self._safe_emit(self.bridge.status_text, msg))
        self.dashboard.refresh_models_requested.connect(self._refresh_workspace_models)
        self.dashboard.kill_task_requested.connect(self.kill_task_by_id)
        self.dashboard.context_saved.connect(self._on_workspace_context_saved)
        self.dashboard.onboarding_accepted.connect(self._on_workspace_onboarding_accepted)
        self.dashboard.speech_mode_changed.connect(self._on_workspace_speech_mode_changed)
        self.dashboard.thread_selected.connect(self._on_workspace_thread_selected)
        self.dashboard.memory_search_requested.connect(self._on_workspace_memory_search)
        self.dashboard.memory_delete_requested.connect(self._on_workspace_memory_delete)
        self.dashboard.run_macro_requested.connect(self._on_run_macro)
        self.dashboard.save_macro_requested.connect(self._on_save_macro)
        self.dashboard.workspace_changed.connect(self._on_workspace_dir_changed)
        self.dashboard.window_resized.connect(self._on_dashboard_resized)
        self.meet_win.ask_question.connect(self._run_meet_question)
        self.meet_win.quit_requested.connect(self.quit_completely)

        self.bridge.audio_level.connect(self.bar.set_audio_level)
        self.bridge.speech_started.connect(self._on_speech_started)
        self.bridge.partial_transcript.connect(self._on_partial_transcript)
        self.bridge.utterance_ready.connect(self._on_utterance_ready)
        self.bridge.meeting_utterance_ready.connect(self._on_meeting_utterance_ready)
        self.bridge.meeting_caption.connect(self.bar.show_meeting_caption)
        self.bridge.mic_error.connect(self._on_mic_error)
        self.bridge.thinking_changed.connect(self.bar.set_thinking)
        self.bridge.status_text.connect(self.bar.show_reply)
        self.bridge.task_finished.connect(self._on_task_finished)
        self.bridge.speaking_changed.connect(self._on_speaking_changed)
        self.bridge.statuses_loaded.connect(self._on_statuses_loaded)
        self.bridge.request_approval.connect(self._show_approval_dialog)
        self.bridge.wake_activated.connect(self._on_wake_activated)
        self.bridge.meet_heard.connect(self.meet_win.set_heard)
        self.bridge.meet_status.connect(self.meet_win.set_status)
        self.bridge.meet_answer_ready.connect(self.meet_win.show_answer)
        self.bridge.update_checked.connect(self._on_update_checked)
        self.bridge.update_progress.connect(self._on_update_progress)
        self.bridge.update_downloaded.connect(self._on_update_downloaded)
        self.bridge.step_event.connect(self.dashboard.on_step_event)
        self.bridge.stream_delta.connect(self.dashboard.append_stream_text)
        self.bridge.models_loaded.connect(self.dashboard.set_discovered_models)
        self.bridge.callveil_control_action.connect(self._handle_callveil_control_on_main_thread)
        self.bridge.wake_train_status.connect(self.settings_win.set_wake_train_status)
        self.bridge.voice_profile_status.connect(self.settings_win.set_voice_profile_status)

    def _setup_tray(self) -> None:
        self.tray = QSystemTrayIcon(self._app_icon, self.qt_app)
        self.tray.setToolTip("Veil — Voice & Vision Desktop Agent")
        menu = QMenu()

        show_act = QAction("Show / Hide Bar (Ctrl+Space)", menu)
        show_act.triggered.connect(self.toggle_bar_visibility)

        voice_act = QAction("Toggle Microphone", menu)
        voice_act.triggered.connect(self.toggle_voice)

        self.conversation_action = QAction("Conversation Mode (5m Auto-Standby)", menu)
        self.conversation_action.setCheckable(True)
        self.conversation_action.setChecked(self.config.conversation_mode)
        self.conversation_action.triggered.connect(lambda: self.toggle_conversation())

        self.dictation_action = QAction("Live Dictation (Type as you speak)", menu)
        self.dictation_action.setCheckable(True)
        self.dictation_action.setChecked(self.config.dictation_mode)
        self.dictation_action.triggered.connect(lambda: self.toggle_dictation())

        self.meeting_action = QAction("Hear Meeting / Output Audio", menu)
        self.meeting_action.setCheckable(True)
        self.meeting_action.setChecked(self.config.listen_meeting_audio)
        self.meeting_action.triggered.connect(self.toggle_meeting_audio)

        self.stealth_action = QAction("Meeting Stealth (Hide in Discord/Meet)", menu)
        self.stealth_action.setCheckable(True)
        self.stealth_action.setChecked(self.config.stealth_capture)
        self.stealth_action.triggered.connect(self.toggle_stealth)

        self.tts_action = QAction("Spoken Replies (TTS)", menu)
        self.tts_action.setCheckable(True)
        self.tts_action.setChecked(self.config.tts_enabled and self.config.tts_engine != "off")
        self.tts_action.triggered.connect(self.toggle_tts)

        dash_act = QAction("Activity Dashboard…", menu)
        dash_act.triggered.connect(self.open_dashboard)

        settings_act = QAction("Settings…", menu)
        settings_act.triggered.connect(self.open_settings)

        updates_act = QAction("Check for Updates…", menu)
        updates_act.triggered.connect(self._tray_check_updates)

        quit_act = QAction("Quit Veil", menu)
        quit_act.triggered.connect(self.quit_completely)

        menu.addAction(show_act)
        menu.addAction(voice_act)
        menu.addAction(self.conversation_action)
        menu.addAction(self.dictation_action)
        menu.addAction(self.meeting_action)
        menu.addSeparator()
        menu.addAction(self.stealth_action)
        menu.addAction(self.tts_action)
        menu.addSeparator()
        menu.addAction(dash_act)
        menu.addAction(settings_act)
        menu.addAction(updates_act)
        menu.addAction(quit_act)

        self.tray.setContextMenu(menu)
        self.tray.activated.connect(
            lambda reason: self.toggle_bar_visibility()
            if reason == QSystemTrayIcon.ActivationReason.DoubleClick
            else None
        )
        self.tray.show()

    def _register_global_hotkey(self) -> None:
        user32 = getattr(ctypes, "windll", None)
        if user32 is None:
            return
        for mods in (MOD_CONTROL | MOD_NOREPEAT, MOD_ALT | MOD_NOREPEAT):
            if user32.user32.RegisterHotKey(None, HOTKEY_ID, mods, VK_SPACE):
                self._hotkey_registered = True
                return

    def toggle_bar_visibility(self) -> None:
        if self.bar.isVisible() and self.bar.current_mode in ("popover", "reply"):
            self.hide_bar()
        else:
            self.router.note_foreground_window()
            self.bar.show()
            self.bar.raise_()
            self.bar.focus_input()

    def hide_bar(self) -> None:
        self.overlay.clear_all()
        self.router.clear_numbered_controls()
        self.bar.collapse_to_island()
        self.bar.hide()

    def _save_bar_position(self, x: int, y: int) -> None:
        self.config.bar_x = x
        self.config.bar_y = y
        self.config.save()

    def toggle_stealth(self) -> None:
        new_val = not self.config.stealth_capture
        self.config.stealth_capture = new_val
        self.config.save()
        self.bar.set_stealth_state(new_val)
        self.overlay.set_stealth(new_val)
        self.dashboard.set_stealth(new_val)
        self.meet_win.set_stealth(new_val)
        self.stealth_action.setChecked(new_val)
        self.bar.show_reply("Meeting stealth ON (hidden from screen share)." if new_val else "Meeting stealth OFF.")

    def open_dashboard(self) -> None:
        self.dashboard.set_stealth(self.config.stealth_capture)
        self.dashboard.show()
        self.dashboard.raise_()
        self.dashboard.activateWindow()
        self.dashboard.refresh()

    def toggle_meeting_audio(self) -> None:
        new_val = not self.loopback.is_running
        self.config.listen_meeting_audio = new_val
        self.config.save()
        if new_val:
            self.loopback.start()
            self.bar.set_meeting_audio_state(True)
            self.meeting_action.setChecked(True)
            self.meet_win.set_stealth(self.config.stealth_capture)
            self.meet_win.show()
            self.bar.show_reply("Meet Copilot active.")
        else:
            self.loopback.stop()
            self.bar.set_meeting_audio_state(False)
            self.meeting_action.setChecked(False)
            self.bar.show_meeting_caption("")
            self.meet_win.hide()
            self.bar.show_reply("Stopped Meet Copilot & output audio.")

    def _configure_tts(self) -> None:
        """Apply all current TTS settings from config to the live TTS engine (single source of truth)."""
        self.tts.configure(
            enabled=self.config.tts_enabled,
            engine=self.config.tts_engine,
            preset=self.config.tts_preset,
            voice=self.config.tts_voice,
            kokoro_voice=self.config.kokoro_voice,
            rate=self.config.tts_rate,
            natural_breathing=getattr(self.config, "tts_natural_breathing", True),
            stream_live=getattr(self.config, "tts_stream_live", True),
            openai_api_key=self.config.resolve_api_key("openai"),
            elevenlabs_api_key=getattr(self.config, "elevenlabs_api_key", ""),
            elevenlabs_voice_id=getattr(self.config, "elevenlabs_voice_id", "JBFqnCBsd6RMkjVDRZzb"),
        )

    def _sync_workspace_ui(
        self,
        *,
        save: bool = True,
        update_router: bool = True,
        include_context: bool = False,
        include_callveil: bool = False,
    ) -> None:
        """Persist config and refresh the Workspace controls without wiping the active chat thread."""
        if save:
            self.config.save()
        if update_router:
            self.router.update_config(self.config)
        self.dashboard.set_model_state(
            self.config.provider,
            self.config.model,
            self.config.fast_model,
            self.config.permission_mode,
            effort=self.config.thinking_effort,
            agent_mode=self.config.agent_mode,
            share_screen=getattr(self.config, "share_screen_in_conversation", True),
            exec_mode=getattr(self.config, "execution_mode", "hybrid"),
        )
        if include_context:
            self.dashboard.set_context_state(self.config)
            self.dashboard.set_workspace_state(
                getattr(self.config, "workspace_dir", ""),
                getattr(self.config, "recent_workspaces", []),
            )
        if include_callveil and getattr(self, "callveil", None) is not None:
            self.callveil.send_pc_state(self._callveil_pc_state())

    def toggle_tts(self) -> None:
        currently_on = self.config.tts_enabled and self.config.tts_engine != "off"
        new_val = not currently_on
        self.config.tts_enabled = new_val
        if new_val and self.config.tts_engine == "off":
            self.config.tts_engine = "edge"
        self.config.save()
        self._configure_tts()
        self.bar.set_tts_state(new_val)
        self.tts_action.setChecked(new_val)
        if not new_val:
            self.tts.stop()

    def toggle_chat_dictation(self, enable: bool | None = None) -> None:
        new_val = (not self._chat_dictating) if enable is None else bool(enable)
        self._chat_dictating = new_val
        self._dictation_stabilizer.reset()
        self.dashboard.set_chat_dictation_state(new_val)
        self.dashboard.set_chat_dictation_preview("")
        if new_val and not self.mic.is_running:
            self.toggle_voice()
        if new_val and self.mic.is_running:
            self.bar.set_listening(True)
        self.bar.show_reply(
            "Chat dictation ON — speaking writes directly into the Veil Workspace composer."
            if new_val
            else "Chat dictation OFF."
        )

    def _on_browser_control_changed(self, allowed: bool) -> None:
        self.config.allow_internal_browser = bool(allowed)
        self.config.save()
        self.router.update_config(self.config)
        self.bar.show_reply(
            "Veil Browser automation ENABLED — Veil can now act inside its built-in browser."
            if allowed
            else "Veil Browser automation OFF — built-in browser is manual only."
        )

    def _on_browser_pane_changed(self, visible: bool) -> None:
        self.config.show_browser_pane = bool(visible)
        self.config.save()
        self.router.update_config(self.config)

    def _on_workspace_model_changed(self, provider: str, model: str) -> None:
        """Switch the active AI provider/model from the Workspace model picker."""
        self.config.provider = (provider or "auto").strip().lower()
        self.config.model = (model or "").strip()
        self._sync_workspace_ui(include_context=True, include_callveil=True)
        lbl = f"{self.config.provider} ({self.config.model})" if self.config.model else self.config.provider
        self.bar.show_reply(f"Switched model to {lbl}.")

    def _on_workspace_effort_changed(self, effort: str) -> None:
        """Update reasoning effort (low / medium / high / extra_high) from the Workspace bar."""
        clean = (effort or "medium").strip().lower()
        self.config.thinking_effort = clean if clean in {"low", "medium", "high", "extra_high"} else "medium"
        self._sync_workspace_ui()
        self.bar.show_reply(f"Thinking effort set to {self.config.thinking_effort.replace('_', ' ').title()}.")

    def _on_workspace_agent_mode_toggled(self) -> None:
        """Toggle continuous autonomous Agent Mode on or off."""
        self.config.agent_mode = not bool(self.config.agent_mode)
        self._sync_workspace_ui(include_callveil=True)
        self.bar.set_agent_mode(self.config.agent_mode)
        self.bar.show_reply(
            "Autonomous Agent Mode ON — continuous screen capture loop active."
            if self.config.agent_mode
            else "Autonomous Agent Mode OFF."
        )

    def _on_workspace_screen_share_toggled(self) -> None:
        """Toggle screen sharing; turning it off switches execution_mode to offline."""
        share = not bool(getattr(self.config, "share_screen_in_conversation", True))
        self.config.share_screen_in_conversation = share
        if not share:
            self.config.execution_mode = "offline"
            self.config.continuous_screen_stream = False
        elif str(getattr(self.config, "execution_mode", "hybrid") or "hybrid").lower() == "offline":
            self.config.execution_mode = "hybrid"
        self._sync_workspace_ui(include_callveil=True)
        self.bar.show_reply(
            "Screen Share ON — Veil can view and act on your display."
            if share
            else "Screen Share OFF — CLI-only mode (no screenshots or display actions)."
        )

    def _on_workspace_style_cycled(self) -> None:
        """Cycle through the 4 monochrome UI themes (Obsidian, Paper, Midnight, Contrast)."""
        order = ["obsidian", "paper", "midnight", "contrast"]
        cur = str(getattr(self.config, "ui_style", "obsidian") or "obsidian").strip().lower()
        nxt = order[(order.index(cur) + 1) % len(order)] if cur in order else "obsidian"
        self.config.ui_style = nxt
        self.config.save()
        self.dashboard.set_ui_style(nxt)
        labels = {
            "obsidian": "Obsidian Black (Dark)",
            "paper": "Paper White (Light)",
            "midnight": "Midnight Slate (Dark)",
            "contrast": "High-Contrast OLED (Black)",
        }
        self.bar.show_reply(f"Theme: {labels[nxt]}.")

    def _on_workspace_exec_mode_cycled(self) -> None:
        """Cycle execution mode between Hybrid, Streaming, and Offline."""
        order = ["hybrid", "streaming", "offline"]
        cur = str(getattr(self.config, "execution_mode", "hybrid") or "hybrid").strip().lower()
        nxt = order[(order.index(cur) + 1) % len(order)] if cur in order else "hybrid"
        self.config.execution_mode = nxt
        self.config.share_screen_in_conversation = nxt != "offline"
        self.config.continuous_screen_stream = nxt == "streaming"
        self._sync_workspace_ui(include_callveil=True)
        labels = {
            "hybrid": "Hybrid Mode — Veil decides automatically when your display is needed.",
            "streaming": "Streaming Mode — continuous screen share & display control active.",
            "offline": "Offline Mode — CLI/MCP only, never touches your display.",
        }
        self.bar.show_reply(labels[nxt])

    def _on_install_cli(self, cli_id: str) -> None:
        from ..connectors.cli_setup import launch_cli_install_and_login

        try:
            msg = launch_cli_install_and_login(cli_id)
            self.bar.show_reply(msg)
        except Exception as exc:
            self.bar.show_reply(f"CLI setup failed: {exc}")

    def _callveil_pc_state(self) -> dict[str, object]:
        return {
            "share_screen": bool(getattr(self.config, "share_screen_in_conversation", True)),
            "exec_mode": str(getattr(self.config, "execution_mode", "hybrid") or "hybrid"),
            "agent_mode": bool(getattr(self.config, "agent_mode", False)),
            "provider": str(getattr(self.config, "provider", "auto") or "auto"),
            "permission_mode": str(getattr(self.config, "permission_mode", "auto") or "auto"),
            "busy": bool(getattr(self, "_busy", False) or getattr(self, "_callveil_command_active", False)),
        }

    def _start_fresh_chat_session(self) -> None:
        self.router.reset_session()
        self.activity_store.clear()
        if getattr(self.router, "memory", None) is not None:
            try:
                self.dashboard.set_threads(self.router.memory.list_threads(), self.router.active_thread_id)
                self.dashboard.set_thread_messages([], self.router.active_thread_id)
            except Exception:
                pass
        self.dashboard.refresh()

    def _handle_callveil_control_on_main_thread(self, action: str) -> None:
        """Execute CallVeil UI/session actions safely on the Qt main thread."""
        if action == "cancel_task":
            self.cancel_active_task()
        elif action == "reset_session":
            self._start_fresh_chat_session()
            self.bar.show_reply("Started fresh context from CallVeil phone.")
        elif action == "sync_ui":
            self._sync_workspace_ui(save=False, update_router=False, include_context=True)

    def _on_callveil_control(self, msg: dict) -> dict[str, object]:
        """Handle remote CallVeil control messages from the WebSocket worker thread."""
        if msg.get("action") == "cancel_task":
            self._safe_emit(self.bridge.status_text, "Stopping active task from CallVeil phone…")
            self._safe_emit(self.bridge.callveil_control_action, "cancel_task")
            return self._callveil_pc_state()
        if msg.get("action") == "reset_session":
            self._safe_emit(self.bridge.callveil_control_action, "reset_session")
            return self._callveil_pc_state()
        changed = False
        if "exec_mode" in msg and str(msg["exec_mode"]).lower() in {"hybrid", "streaming", "offline"}:
            em = str(msg["exec_mode"]).lower()
            self.config.execution_mode = em
            self.config.share_screen_in_conversation = em != "offline"
            self.config.continuous_screen_stream = em == "streaming"
            changed = True
        if "share_screen" in msg:
            self.config.share_screen_in_conversation = bool(msg["share_screen"])
            if not self.config.share_screen_in_conversation:
                self.config.execution_mode = "offline"
            changed = True
        if "agent_mode" in msg:
            self.config.agent_mode = bool(msg["agent_mode"])
            changed = True
        if "provider" in msg and str(msg["provider"]).strip():
            self.config.provider = str(msg["provider"]).strip()
            self.config.model = ""
            changed = True
        if "permission_mode" in msg and str(msg["permission_mode"]).strip().lower() in {"turbo", "auto", "request_review"}:
            self.config.permission_mode = str(msg["permission_mode"]).strip().lower()
            self.config.confirm_risky_actions = self.config.permission_mode != "turbo"
            changed = True
        if changed:
            self.config.save()
            self.router.update_config(self.config)
            self._safe_emit(self.bridge.status_text, "Updated Veil mode from CallVeil phone.")
            self._safe_emit(self.bridge.callveil_control_action, "sync_ui")
        return self._callveil_pc_state()

    def pin_reference_screenshot(self, label: str = "") -> None:
        try:
            entry = self.router.pin_reference(label=label)
            count = len(self.router.pinned_references)
            self.bar.set_ref_count(count)
            self.bar.show_reply(f"Pinned {entry['label']} ({count} active reference{'s' if count != 1 else ''}).")
        except Exception as exc:
            self.bar.show_reply(f"Could not pin reference: {exc}")

    def clear_references(self) -> None:
        self.router.clear_references()
        self.bar.set_ref_count(0)
        self.bar.show_reply("Cleared all pinned design references.")

    def _refresh_workspace_models(self) -> None:
        def _bg():
            if getattr(self, "_shutting_down", False):
                return
            statuses = self.router.all_provider_statuses()
            d2, w2 = self._gather_screen_info()
            self._safe_emit(self.bridge.statuses_loaded, statuses, d2, w2)
            models = self.router.discover_available_models(force_refresh=True)
            self._safe_emit(self.bridge.models_loaded, models)

        threading.Thread(target=_bg, daemon=True).start()

    def _on_workspace_permission_changed(self, mode: str) -> None:
        """Update the safety permission mode (turbo / auto / request_review)."""
        clean = mode if mode in {"turbo", "auto", "request_review"} else "auto"
        self.config.permission_mode = clean
        self.config.confirm_risky_actions = clean != "turbo"
        self._sync_workspace_ui(include_callveil=True)
        self.bar.show_reply(f"Safety mode set to {clean.replace('_', ' ').title()}.")

    def _on_run_macro(self, macro_id: str) -> None:
        if not self._busy:
            self._run_text_command(f"/macro {macro_id}")

    def _on_save_macro(self, name: str) -> None:
        """Save the most recently recorded desktop workflow as a reusable zero-LLM macro."""
        steps = list(getattr(self.router, "_last_recorded_actions", []) or [])
        if not steps:
            self.bar.show_reply("Run an automation workflow first, then save it as a macro.")
            return
        saved = self.macro_store.save_macro(
            name=name,
            steps=steps,
            description=f"Saved from workspace ({len(steps)} steps)",
        )
        self.dashboard.refresh_macros()
        self.bar.show_reply(f"Saved zero-LLM macro '{saved.name}'.")

    def _on_dashboard_resized(self, width: int, height: int) -> None:
        w = max(980, min(1680, int(width)))
        h = max(700, min(1080, int(height)))
        if self.config.dashboard_width != w or self.config.dashboard_height != h:
            self.config.dashboard_width = w
            self.config.dashboard_height = h
            self.config.save()

    def _on_workspace_dir_changed(self, folder: str) -> None:
        """Set or clear the active project workspace directory for Veil and its attached CLIs."""
        clean = (folder or "").strip()
        self.config.workspace_dir = clean
        if clean:
            recents = [p for p in list(getattr(self.config, "recent_workspaces", []) or []) if p and p != clean]
            self.config.recent_workspaces = [clean, *recents][:6]
        self.config.save()
        self.dashboard.set_workspace_state(
            self.config.workspace_dir,
            getattr(self.config, "recent_workspaces", []),
        )
        if getattr(self.router, "_codex", None) is not None:
            self.router._codex.workspace_dir = clean
        label = Path(clean).name if clean else "Global (Any Folder)"
        self._safe_emit(self.bridge.status_text, f"Workspace set to {label}.")
        self.bar.show_reply(f"Workspace set to {label}.")

    def _on_workspace_onboarding_accepted(self, raw_json: str) -> None:
        try:
            d = json.loads(raw_json or "{}")
        except json.JSONDecodeError:
            d = {}
        nick = str(d.get("user_nickname") or "").strip()
        if nick:
            self.config.user_nickname = nick
        self.config.telemetry_enabled = bool(d.get("telemetry_enabled", True))
        self.config.terms_accepted = bool(d.get("terms_accepted", True))
        self.config.save()
        self.dashboard.set_context_state(self.config)
        self.dashboard.set_workspace_state(
            getattr(self.config, "workspace_dir", ""),
            getattr(self.config, "recent_workspaces", []),
        )
        if self.config.telemetry_enabled:
            send_heartbeat(self.config, event="startup", async_send=True)

    def _on_workspace_context_saved(self, raw_json: str) -> None:
        """Save personal autofill profile & context notes without resetting the active chat."""
        try:
            d = json.loads(raw_json or "{}")
        except json.JSONDecodeError:
            return
        self.config.profile_first_name = str(d.get("first_name") or "").strip()
        self.config.profile_last_name = str(d.get("last_name") or "").strip()
        self.config.profile_email = str(d.get("email") or "").strip()
        self.config.profile_phone = str(d.get("phone") or "").strip()
        self.config.personal_context = str(d.get("personal_context") or "").strip()
        sm = str(d.get("speech_mode") or self.config.speech_mode or "all").strip().lower()
        if sm in {"all", "questions_only", "silent"}:
            self.config.speech_mode = sm
        if getattr(self.router, "memory", None) is not None:
            ctx_txt = self.config.format_personal_context()
            if ctx_txt:
                self.router.memory.upsert_fact("user_profile", ctx_txt, category="profile")
        self._sync_workspace_ui(include_context=True)
        self.bar.show_reply("Personal context & autofill profile saved.")

    def _on_workspace_speech_mode_changed(self, mode: str) -> None:
        """Switch speech mode (all / questions_only / silent) without resetting the active chat."""
        clean = (mode or "all").strip().lower()
        self.config.speech_mode = clean if clean in {"all", "questions_only", "silent"} else "all"
        if self.config.speech_mode == "silent":
            self.tts.stop()
        self._sync_workspace_ui(include_context=True)
        labels = {"all": "Full Conversation", "questions_only": "Ask Questions Only", "silent": "Complete Mute"}
        self.bar.show_reply(f"Speech mode: {labels.get(self.config.speech_mode, self.config.speech_mode)}.")

    def _on_clear_threads(self) -> None:
        if getattr(self.router, "memory", None) is not None:
            self.router.memory.clear_threads()
        self.router.reset_session()
        self.dashboard.set_threads([], "")
        self.dashboard.set_thread_messages([], "")
        self.bar.show_reply("Cleared conversation history.")

    def _on_workspace_thread_selected(self, thread_id: str) -> None:
        restored = self.router.switch_thread(thread_id)
        if getattr(self.router, "memory", None) is not None:
            self.dashboard.set_threads(self.router.memory.list_threads(), self.router.active_thread_id)
            self.dashboard.set_thread_messages(restored, self.router.active_thread_id)
        self.bar.show_reply(f"Switched conversation ({len(restored)} messages in context).")

    def _on_workspace_memory_search(self, query: str) -> None:
        if getattr(self.router, "memory", None) is None:
            return
        hits = self.router.memory.search_memory(query, thread_id=self.router.active_thread_id, limit=8)
        self.dashboard.set_memory_results(hits)

    def _on_workspace_memory_delete(self, kind: str, key: str) -> None:
        if getattr(self.router, "memory", None) is None:
            return
        ok = self.router.memory.delete_memory_item(kind, key)
        self.bar.show_reply("Removed memory item." if ok else "Memory item not found.")

    def kill_task_by_id(self, task_id: str = "") -> None:
        """Stop/kill any active or stuck task from the workspace sidebar or live card."""
        self.cancel_active_task()
        if task_id:
            self.dashboard.on_step_event({"task_id": task_id, "status": "cancelled", "step": 1, "total": 1, "detail": "Stopped by user"})
        self.dashboard.clear_running_tasks()
        self.bar.show_reply("Task stopped.")

    def _poll_double_escape(self) -> None:
        if not self._busy or not getattr(self.config, "hardware_override_pause", True):
            self._esc_timer.stop()
            self._esc_was_down = False
            return
        user32 = getattr(ctypes, "windll", None)
        if user32 is None:
            return
        try:
            down = bool(user32.user32.GetAsyncKeyState(0x1B) & 0x8000)
        except Exception:
            return
        if down and not self._esc_was_down:
            now = time.monotonic()
            if (now - self._esc_last_tap) <= 0.48:
                self._esc_last_tap = 0.0
                self.cancel_active_task()
                self.bar.show_reply("Stopped (Double-Esc emergency kill switch).")
            else:
                self._esc_last_tap = now
        self._esc_was_down = down

    def toggle_dictation(self, enable: bool | None = None) -> None:
        new_val = (not self.config.dictation_mode) if enable is None else bool(enable)
        self.config.dictation_mode = new_val
        self.config.save()
        self._dictation_stabilizer.reset()
        self.bar.set_dictation_state(new_val)
        self.dictation_action.setChecked(new_val)
        if new_val and not self.mic.is_running:
            self.toggle_voice()
        self.bar.show_live_transcript("")
        self.bar.show_reply(
            "Live dictation ON — words type directly at your cursor as you speak."
            if new_val
            else "Live dictation OFF."
        )

    def toggle_conversation(self, enable: bool | None = None, speak_cue: bool = True) -> None:
        new_val = (not self.config.conversation_mode) if enable is None else bool(enable)
        self.config.conversation_mode = new_val
        self.config.save()
        self.bar.set_conversation_state(new_val)
        self.conversation_action.setChecked(new_val)
        if new_val:
            if not self.mic.is_running:
                self.toggle_voice()
            if self.mic.is_running:
                self._reset_idle_countdown()
                self.bar.set_listening(True)
            msg = "Continuous conversation mode on — 5-minute idle countdown active."
            self.bar.show_reply(msg)
            if speak_cue:
                self.tts.speak(msg)
        else:
            self._enter_standby(speak=False)
            wake_name = self.config.effective_wake_word
            self.bar.show_reply(f"Conversation mode off — say 'Hey {wake_name}' anytime.")

    def toggle_voice(self) -> None:
        if self.mic.is_running:
            self.mic.stop()
            self._wake_active_until = 0.0
            self._idle_warning_sent = False
            self._chat_dictating = False
            self.dashboard.set_chat_dictation_state(False)
            self.dashboard.set_chat_dictation_preview("")
            self.bar.set_idle_countdown(None, warning=False)
            self.bar.set_mic_active(False)
            self.bar.set_listening(False)
        else:
            self.tts.stop()
            self.mic.start()
            if self.mic.is_running:
                self.bar.set_mic_active(True)
                self._reset_idle_countdown()
                self.bar.set_listening(True)

    def _reset_idle_countdown(self) -> None:
        timeout = self.config.active_listen_timeout_sec()
        self._wake_active_until = time.monotonic() + float(timeout)
        self._idle_warning_sent = False
        show_timer = self.config.conversation_mode and self.config.wake_word_enabled
        self.bar.set_idle_countdown(timeout if show_timer else None, warning=False)

    def _enter_standby(self, speak: bool = False) -> None:
        self._wake_active_until = 0.0
        self._idle_warning_sent = False
        self.bar.set_idle_countdown(None, warning=False)
        self.bar.set_listening(False)
        wake_name = self.config.effective_wake_word
        self.bar.show_reply(f"Standby — say 'Hey {wake_name}' anytime.")
        if speak:
            self._speaking_warning = True
            self.tts.speak(f"Conversation closed due to inactivity. You can call me {wake_name} anytime.")

    def _is_awake(self) -> bool:
        return (not self.config.wake_word_enabled) or (time.monotonic() <= self._wake_active_until)

    def _check_wake_timeout(self) -> None:
        if not (
            self.mic.is_running
            and self.config.wake_word_enabled
            and self.bar._listening
            and not self.config.dictation_mode
            and not self._chat_dictating
        ):
            return

        if self._busy or (self.bar._speaking and not self._speaking_warning):
            self._reset_idle_countdown()
            return

        remaining = max(0, int(math.ceil(self._wake_active_until - time.monotonic())))
        if self.config.conversation_mode:
            timeout = self.config.active_listen_timeout_sec()
            warn_sec = min(max(10, int(self.config.conversation_warning_sec or 30)), max(10, timeout - 5))
            if remaining <= 0:
                self._enter_standby(speak=True)
                return
            is_warn = remaining <= warn_sec
            self.bar.set_idle_countdown(remaining, warning=is_warn)
            if is_warn and not self._idle_warning_sent:
                self._idle_warning_sent = True
                wake_name = self.config.effective_wake_word
                warn_msg = (
                    f"If the conversation stays idle, I'll shut down listening soon, "
                    f"but you can anyway call me by my name, {wake_name}."
                )
                self._speaking_warning = True
                self.bar.show_reply(warn_msg)
                self.tts.speak(warn_msg)
        else:
            self.bar.set_idle_countdown(None, warning=False)
            if remaining <= 0:
                self._wake_active_until = 0.0
                self.bar.set_listening(False)

    def _on_wake_activated(self, speak_cue: bool) -> None:
        self._speaking_warning = False
        self._reset_idle_countdown()
        self.bar.set_listening(True)
        if speak_cue:
            self.tts.speak("Yes?")

    def _on_statuses_loaded(self, statuses, displays, windows) -> None:
        self.settings_win.update_statuses(statuses, displays, windows)
        self.dashboard.set_model_state(
            self.config.provider,
            self.config.model,
            self.config.fast_model,
            self.config.permission_mode,
            statuses,
            effort=self.config.thinking_effort,
            agent_mode=self.config.agent_mode,
        )

    def cancel_active_task(self) -> None:
        self.tts.stop()
        self.router.cancel_active()
        self._busy = False
        self._esc_timer.stop()
        self.bar.set_thinking(False)
        self.dashboard.set_busy(False)

    def _gather_screen_info(self) -> tuple[list[dict], list[dict]]:
        displays = self.router.screen.list_displays()
        raw_windows = self.router.uia.list_open_windows()
        disp_dicts = [
            {
                "index": d.index,
                "name": d.name,
                "left": d.left,
                "top": d.top,
                "width": d.width,
                "height": d.height,
            }
            for d in displays
        ]
        win_dicts = []
        for w in raw_windows:
            cx = w.left + w.width // 2
            cy = w.top + w.height // 2
            mon_idx = 1
            for d in displays:
                if d.left <= cx < d.left + d.width and d.top <= cy < d.top + d.height:
                    mon_idx = d.index
                    break
            win_dicts.append({"title": w.title, "monitor": mon_idx})
        return disp_dicts, win_dicts

    def open_settings(self) -> None:
        displays, windows = self._gather_screen_info()
        self.settings_win.set_config_and_statuses(
            self.config,
            self.settings_win._statuses,
            displays=displays,
            windows=windows,
        )
        self.settings_win.show()
        self.settings_win.raise_()
        self.settings_win.activateWindow()

        def _bg():
            if getattr(self, "_shutting_down", False):
                return
            statuses = self.router.all_provider_statuses()
            d2, w2 = self._gather_screen_info()
            self._safe_emit(self.bridge.statuses_loaded, statuses, d2, w2)

        threading.Thread(target=_bg, daemon=True).start()

    def _apply_saved_settings(self, updated: VeilConfig) -> None:
        prev_monitor = getattr(self, "_last_applied_monitor", self.config.target_monitor)
        prev_stt = (self.config.stt_engine, self.config.whisper_model, self.config.whisper_device)
        prev_cv = (
            bool(getattr(self.config, "callveil_enabled", True)),
            str(getattr(self.config, "callveil_url", "") or ""),
            str(getattr(self.config, "callveil_device_id", "") or ""),
            str(getattr(self.config, "callveil_secret", "") or ""),
        )
        self.config = updated
        if self.config.target_monitor != prev_monitor:
            self.bar.place_on_monitor(self.config.target_monitor)
            self.overlay.set_target_monitor(self.config.target_monitor)
            self.meet_win.set_target_monitor(self.config.target_monitor)
            self.config.bar_x = self.bar.x()
            self.config.bar_y = self.bar.y()
        self._last_applied_monitor = self.config.target_monitor
        self.config.save()
        self.router.update_config(self.config)
        new_cv = (
            bool(getattr(self.config, "callveil_enabled", True)),
            str(getattr(self.config, "callveil_url", "") or ""),
            str(getattr(self.config, "callveil_device_id", "") or ""),
            str(getattr(self.config, "callveil_secret", "") or ""),
        )
        if getattr(self, "callveil", None) is not None and new_cv != prev_cv:
            self.callveil.config = self.config
            self.callveil.reconnect()
        self.bar.set_agent_name(self.config.agent_name)
        self.bar.set_bar_style(getattr(self.config, "bar_style", "pet"))
        self.meet_win.set_agent_name(self.config.agent_name)
        self.dashboard.set_agent_name(self.config.agent_name)
        self.dashboard.set_ui_style(getattr(self.config, "ui_style", "obsidian"))
        self.mic.set_vad_options(
            silence_ms=self.config.vad_silence_ms,
            use_silero=(self.config.vad_engine == "silero"),
        )
        self.stt.configure(
            self.config.stt_engine,
            self.config.whisper_model,
            self.config.whisper_device,
            self.config.resolve_api_key(self.config.stt_engine),
            agent_name=self.config.effective_wake_word,
            custom_vocabulary=self.config.custom_vocabulary,
        )
        if prev_stt != (self.config.stt_engine, self.config.whisper_model, self.config.whisper_device):
            self._safe_emit(self.bridge.status_text, f"Loading STT model ({self.config.whisper_model})…")
            threading.Thread(target=self.stt.warmup, daemon=True).start()
        self._sync_workspace_ui(save=False, update_router=False, include_context=True, include_callveil=True)
        self._configure_tts()
        if self.config.listen_meeting_audio and not self.loopback.is_running:
            self.loopback.start()
            if self.loopback.is_running:
                self.meet_win.show()
        elif not self.config.listen_meeting_audio and self.loopback.is_running:
            self.loopback.stop()
            self.bar.show_meeting_caption("")
            self.meet_win.hide()
        self.bar.set_meeting_audio_state(self.loopback.is_running)
        self.meeting_action.setChecked(self.loopback.is_running)
        self.bar.set_stealth_state(self.config.stealth_capture)
        self.overlay.set_stealth(self.config.stealth_capture)
        self.dashboard.set_stealth(self.config.stealth_capture)
        self.meet_win.set_stealth(self.config.stealth_capture)
        self.stealth_action.setChecked(self.config.stealth_capture)
        tts_on = self.config.tts_enabled and self.config.tts_engine != "off"
        self.bar.set_tts_state(tts_on)
        self.tts_action.setChecked(tts_on)
        if not tts_on:
            self._speaking_warning = False
        self.bar.set_conversation_state(self.config.conversation_mode)
        self.conversation_action.setChecked(self.config.conversation_mode)
        if self.mic.is_running and self.bar._listening:
            self._reset_idle_countdown()

    def _preview_voice(self, data: dict) -> None:
        preset = str(data.get("tts_preset") or "jarvis")
        engine = str(data.get("tts_engine") or "edge")
        voice = str(data.get("tts_voice") or "en-GB-OliverNeural")
        kokoro = str(data.get("kokoro_voice") or "bm_george")
        if engine == "off":
            engine = "edge"
        self.tts.configure(
            True,
            engine,
            preset,
            voice,
            kokoro,
            self.config.tts_rate,
            stream_live=bool(data.get("tts_stream_live", getattr(self.config, "tts_stream_live", True))),
            openai_api_key=self.config.resolve_api_key("openai"),
        )
        sample = {
            "jarvis": "Good evening. All systems are online and ready for your command.",
            "female": "Hey! I'm Ava. Let me know what you'd like me to do on your screen.",
            "male": "Hey there, I'm Andrew. Ready whenever you are.",
        }.get(preset, "Hello, this is Veil speaking with your selected voice.")
        self.tts.speak(sample)

    def _on_speech_started(self) -> None:
        # True <200ms voice barge-in: stop TTS playback immediately when the user speaks
        self.tts.stop()
        self._speaking_warning = False
        if self._is_awake():
            self._reset_idle_countdown()
            self.bar.set_listening(True)

    def _on_speaking_changed(self, speaking: bool, text: str) -> None:
        self.bar.set_speaking(speaking, text)
        if self.mic.is_running:
            self.mic.set_speaking_guard(speaking, allow_barge_in=self.config.barge_in_enabled)
        if self.loopback.is_running:
            self.loopback.set_paused(speaking)
        if not speaking:
            if self._speaking_warning:
                self._speaking_warning = False
            elif self.mic.is_running and self.bar._listening and self.config.conversation_mode and not self.config.dictation_mode:
                self._reset_idle_countdown()

    def _on_mic_error(self, msg: str) -> None:
        if msg.startswith("Meeting audio"):
            self.bar.set_meeting_audio_state(False)
            self.meeting_action.setChecked(False)
        else:
            self.bar.set_mic_active(False)
            self.bar.set_listening(False)
        self.bar.show_reply(msg)

    def _on_partial_pcm(self, pcm_bytes: bytes, seq: int) -> None:
        if (
            getattr(self, "_shutting_down", False)
            or self._streaming_stt_busy
            or self._busy
            or not getattr(self.config, "streaming_stt", True)
        ):
            return
        self._streaming_stt_busy = True

        def _stream_stt() -> None:
            try:
                text = self.stt.transcribe_pcm(pcm_bytes, urgent=False)
                if text:
                    self._safe_emit(self.bridge.partial_transcript, seq, text)
            except Exception:
                pass
            finally:
                self._streaming_stt_busy = False

        threading.Thread(target=_stream_stt, daemon=True).start()

    def _on_partial_transcript(self, seq: int, text: str) -> None:
        if not text:
            return
        if seq != self._dictation_seq:
            self._dictation_seq = seq
            self._dictation_stabilizer.reset()
            # Read-only prewarm on first partial of an utterance (never executes actions on partial speech).
            if not self.config.dictation_mode and hasattr(self.router, "prewarm_visual_context"):
                threading.Thread(target=self.router.prewarm_visual_context, daemon=True).start()
        standby_silent = (
            self.config.wake_word_enabled
            and time.monotonic() > self._wake_active_until
            and not self.config.dictation_mode
            and not self._chat_dictating
        )
        if not standby_silent:
            self.bar.show_live_transcript(text)
        chat_target = self._chat_dictating or (
            self.config.dictation_mode and self.dashboard.isVisible() and self.dashboard.isActiveWindow()
        )
        if chat_target:
            low = text.strip().lower().rstrip(".!?,")
            if low in {"stop dictation", "dictation off", "disable dictation", "stop dictating"}:
                return
            self.dashboard.set_chat_dictation_preview(text)
            return
        if self.config.dictation_mode:
            low = text.strip().lower().rstrip(".!?,")
            if low in {"stop dictation", "dictation off", "disable dictation", "stop dictating"}:
                return
            delta = self._dictation_stabilizer.push_partial(text)
            if delta:
                try:
                    self.router.input.type_text(delta)
                except Exception:
                    pass

    def _login_codex_profile(self, data: dict) -> None:
        from ..connectors.codex import login_codex_profile

        prof_name = str(data.get("name") or "").strip()
        cmd = str(data.get("command") or self.config.codex_command_override or "").strip()
        home_dir = ""
        if prof_name:
            prev_active = self.config.codex_active_profile
            self.config.codex_active_profile = prof_name
            _, home_dir, prof_cmd = self.config.resolve_codex_target()
            if not home_dir:
                from ..config import default_config_dir

                slug = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in prof_name.lower()).strip("-") or "acct"
                home_dir = str(default_config_dir() / "codex_profiles" / slug)
            cmd = prof_cmd or cmd
            self.config.codex_active_profile = prev_active
        try:
            login_codex_profile(codex_home=home_dir, command_override=cmd)
            self._safe_emit(self.bridge.status_text, f"Launched Codex login for {prof_name or 'Default'}.")
        except Exception as exc:
            self._safe_emit(self.bridge.status_text, f"Codex login error: {exc}")

    def _test_callveil(self, reason: str = "") -> None:
        def _bg() -> None:
            res = self.callveil.ring_phone(reason or "Test ring from Veil PC.")
            self._safe_emit(self.bridge.status_text, str(res.get("message") or "CallVeil ring sent."))

        threading.Thread(target=_bg, daemon=True).start()

    def _synthesize_call_mp3(self, text: str) -> bytes:
        import asyncio
        import edge_tts
        from ..voice.tts import clean_speech_text

        spoken = clean_speech_text(text)
        if not spoken:
            return b""
        try:
            voice, rate, pitch = self.tts._resolved_edge_params()

            async def _fetch() -> bytes:
                comm = edge_tts.Communicate(spoken, voice, rate=rate, pitch=pitch)
                chunks: list[bytes] = []
                async for msg in comm.stream():
                    if msg.get("type") == "audio":
                        chunks.append(msg["data"])
                return b"".join(chunks)

            return asyncio.run(_fetch())
        except Exception:
            return b""

    def _on_callveil_text(self, text: str) -> tuple[str, bytes]:
        with self._callveil_lock:
            with self._busy_lock:
                if self._busy:
                    return "Veil is busy with another task on your PC. Say stop or retry in a moment.", b""
                self._busy = True
            self._callveil_command_active = True
            try:
                res = self.router.run_command(text, source="CallVeil")
                reply = (res.reply or "Done.").strip()
                return reply, self._synthesize_call_mp3(reply)
            finally:
                self._callveil_command_active = False
                with self._busy_lock:
                    self._busy = False

    def _on_callveil_audio(self, raw_audio: bytes, mime: str) -> tuple[str, str, bytes]:
        with self._callveil_lock:
            with self._busy_lock:
                if self._busy:
                    return "", "Veil is busy with another task on your PC. Say stop or retry in a moment.", b""
                self._busy = True
            self._callveil_command_active = True
            try:
                wav = decode_audio_to_wav16k(raw_audio, mime=mime)
                if not wav:
                    return "", "", b""
                transcript = self.stt.transcribe(wav).strip()
                if not transcript:
                    return "", "", b""
                res = self.router.run_command(transcript, source="CallVeil")
                reply = (res.reply or "Done.").strip()
                return transcript, reply, self._synthesize_call_mp3(reply)
            finally:
                self._callveil_command_active = False
                with self._busy_lock:
                    self._busy = False

    def _apply_voice_profile(self, profile_id: str) -> None:
        def _worker() -> None:
            from ..voice.model_pack import install_voice_profile

            try:
                spec = install_voice_profile(
                    profile_id,
                    progress_cb=lambda msg: self._safe_emit(self.bridge.voice_profile_status, msg, ""),
                )
                self.config.voice_profile = str(spec["id"])
                self.config.stt_engine = str(spec["stt_engine"])
                self.config.whisper_model = str(spec["whisper_model"])
                self.config.whisper_device = str(spec["whisper_device"])
                self.config.tts_engine = str(spec["tts_engine"])
                self.config.tts_stream_live = bool(spec.get("tts_stream_live", True))
                self.config.save()
                self.stt.configure(
                    self.config.stt_engine,
                    self.config.whisper_model,
                    self.config.whisper_device,
                    self.config.resolve_api_key(self.config.stt_engine),
                    agent_name=self.config.effective_wake_word,
                    custom_vocabulary=self.config.custom_vocabulary,
                )
                self._configure_tts()
                self._safe_emit(self.bridge.voice_profile_status, str(spec["label"]), str(spec["id"]))
            except Exception as exc:
                self._safe_emit(self.bridge.voice_profile_status, f"Voice edition download failed: {exc}", "")

        threading.Thread(target=_worker, daemon=True).start()

    def _start_wake_training(self, wake_word: str) -> None:
        target = (wake_word or "").strip() or self.config.effective_wake_word
        self._wake_training_target = target
        self._wake_training_samples = []
        self._wake_training_transcripts = []
        if not self.mic.is_running:
            self.mic.start()
            if self.mic.is_running:
                self.bar.set_mic_active(True)
        self.settings_win.set_wake_train_status(f'Speak "{target}" clearly 5 times (0/5)…', True)

    def _clear_wake_training(self, wake_word: str) -> None:
        self._wake_training_target = ""
        self._wake_training_samples.clear()
        self._wake_training_transcripts.clear()
        self.wake_store.clear(wake_word)
        self.config.wake_word_aliases = []
        self.config.save()
        self.settings_win.set_wake_train_status("Voice training cleared.", False)

    def _capture_wake_training_sample(self, wav_bytes: bytes) -> None:
        target = self._wake_training_target
        if not target:
            return
        try:
            text = self.stt.transcribe(wav_bytes)
        except Exception:
            text = ""
        self._wake_training_samples.append(wav_bytes)
        if text:
            self._wake_training_transcripts.append(text)
        n = len(self._wake_training_samples)
        if n < 5:
            self._safe_emit(self.bridge.wake_train_status, f'Recorded {n}/5 for "{target}". Keep going…', True)
            return
        res = self.wake_store.enroll_samples(target, self._wake_training_samples, self._wake_training_transcripts)
        aliases = list(res.get("aliases") or [])
        merged = list(dict.fromkeys([*(self.config.wake_word_aliases or []), *aliases]))
        self.config.wake_word_aliases = merged
        self.config.save()
        self._wake_training_target = ""
        self._wake_training_samples.clear()
        self._wake_training_transcripts.clear()
        self._safe_emit(
            self.bridge.wake_train_status,
            f'Trained "{target}" on {res.get("samples", n)} voice samples ({len(aliases)} phonetic aliases).',
            False,
        )

    def _on_utterance_ready(self, wav_bytes: bytes) -> None:
        if self._wake_training_target:
            threading.Thread(target=self._capture_wake_training_sample, args=(wav_bytes,), daemon=True).start()
            return
        with self._busy_lock:
            if self._busy:
                return
            self._busy = True
        # Read Qt widget focus state here on the main thread before spawning _worker_voice.
        chat_dictating = bool(
            self._chat_dictating
            or (self.config.dictation_mode and self.dashboard.isVisible() and self.dashboard.isActiveWindow())
        )
        self._esc_timer.start()
        self.dashboard.set_busy(True, "Listening…")
        if self._is_awake():
            self.bar.set_thinking(True, "Looking into it…")
        threading.Thread(target=self._worker_voice, args=(wav_bytes, chat_dictating), daemon=True).start()

    def _on_meeting_utterance_ready(self, wav_bytes: bytes) -> None:
        if self._meeting_transcribing:
            return
        self._meeting_transcribing = True
        threading.Thread(target=self._worker_meeting_audio, args=(wav_bytes,), daemon=True).start()

    @staticmethod
    def _should_auto_answer_meet(transcript: str) -> bool:
        words = transcript.split()
        if "?" in transcript and len(words) >= 3:
            return True
        if len(words) >= 5:
            return True
        return False

    def _run_meet_question(self, text: str) -> None:
        q = text.strip()
        if not q or self._meet_answering:
            return
        self._meet_answering = True
        self.bridge.meet_heard.emit(q)
        self.bridge.meet_status.emit("Answering…", True)
        threading.Thread(target=self._worker_meet_qa, args=(q,), daemon=True).start()

    def _worker_meet_qa(self, question: str) -> None:
        try:
            ans = self.router.answer_meet_question(question)
            if ans:
                self._safe_emit(self.bridge.meet_answer_ready, question, ans)
            else:
                self._safe_emit(self.bridge.meet_status, "Listening Audio", False)
        except Exception as exc:
            self._safe_emit(self.bridge.meet_answer_ready, question, f"**Answer:** Could not generate quick answer ({exc}).")
        finally:
            self._meet_answering = False

    def _worker_meeting_audio(self, wav_bytes: bytes) -> None:
        try:
            transcript = self.stt.transcribe(
                wav_bytes,
                initial_prompt="Meeting or technical interview speaker question on system audio.",
            )
            if transcript:
                self.router.add_meeting_transcript(transcript)
                self.activity_store.add(
                    "Meeting",
                    "WASAPI Loopback",
                    transcript,
                    "(Captured in Meet Mode)",
                    redact=self.config.redact_pii_in_history,
                    save_screenshot=False,
                )
                self._safe_emit(self.bridge.meeting_caption, transcript)
                self._safe_emit(self.bridge.meet_heard, transcript)
                if (
                    self.config.listen_meeting_audio
                    and not self._meet_answering
                    and transcript != self._last_meet_question
                ):
                    from ..connectors.router import _looks_like_action_request

                    wm = match_wake_word(
                        transcript,
                        self.config.effective_wake_word,
                        enabled=True,
                        extra_aliases=getattr(self.config, "wake_word_aliases", []),
                    )
                    act_allowed = bool(getattr(self.config, "meet_act_on_commands", True))
                    looks_demo_task = bool(
                        re.search(
                            r"\b(?:show\s+me|demonstrate|implement|code|write\s+a|solve|build|create|open|run)\b",
                            transcript,
                            flags=re.IGNORECASE,
                        )
                    )
                    if act_allowed and not self._busy and (wm.matched or _looks_like_action_request(transcript) or looks_demo_task):
                        cmd_to_run = wm.command if (wm.matched and wm.command) else transcript
                        self._last_meet_question = transcript
                        self._meet_answering = True
                        self._safe_emit(self.bridge.meet_status, "Running task natively…", True)

                        def _run_host_cmd(q: str, c: str) -> None:
                            try:
                                meet_prompt = (
                                    f"[Meet Mode Live Task] Perform this natively if helpful (e.g. show code/demo), "
                                    f"then return a concise gist for the translucent Meet overlay:\n{c}"
                                )
                                res = self.router.run_command(meet_prompt, source="Meeting")
                                self._safe_emit(self.bridge.meet_answer_ready, q, f"**Gist:**\n{res.reply}")
                            except Exception as exc:
                                self._safe_emit(self.bridge.meet_answer_ready, q, f"**Error:** {exc}")
                            finally:
                                self._meet_answering = False

                        threading.Thread(target=_run_host_cmd, args=(transcript, cmd_to_run), daemon=True).start()
                    elif self._should_auto_answer_meet(transcript):
                        self._last_meet_question = transcript
                        self._meet_answering = True
                        self._safe_emit(self.bridge.meet_status, "Answering…", True)
                        threading.Thread(target=self._worker_meet_qa, args=(transcript,), daemon=True).start()
        except Exception:
            pass
        finally:
            self._meeting_transcribing = False

    def _on_new_task(self) -> None:
        self.router.reset_session()
        self.bar.show_reply("Started a new task session. Memory cleared.")

    def _tray_check_updates(self) -> None:
        self.open_settings()
        self.check_updates(self.config.update_manifest_url, silent_auto=False)

    def check_updates(self, manifest_url: str = "", silent_auto: bool = False) -> None:
        url = (manifest_url or self.config.update_manifest_url or DEFAULT_UPDATE_MANIFEST_URL).strip()
        if not url:
            if not silent_auto:
                self.settings_win.set_update_status(
                    f"v{__version__} · Set an Update Manifest URL first to enable remote updates.", False
                )
            return

        def _worker() -> None:
            try:
                info = check_for_update(url, current_version=__version__)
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
        msg = f"Update available: v{info.version} (current v{__version__})"
        self.settings_win.set_update_status(msg, True)
        if silent_auto and can_use_patch(info):
            self.bar.show_reply(f"Installing Veil v{info.version} patch…")
            self.install_pending_update()
            return
        if not self.settings_win.isVisible() and self.bar.isVisible():
            self.bar.show_reply(f"{msg}. Open Settings → App Updates to install.")

    def install_pending_update(self) -> None:
        info = self._pending_update
        if info is None:
            return
        self.settings_win.set_update_status(f"Connecting to download v{info.version}…", False, pct=0)
        last_report = [0.0, -1]

        def _on_progress(downloaded: int, total: int) -> None:
            pct = min(99, int(downloaded * 100 / total)) if total > 0 else 0
            now = time.monotonic()
            if pct != last_report[1] or (now - last_report[0]) >= 0.3:
                last_report[0] = now
                last_report[1] = pct
                mb_done = downloaded / 1_048_576
                if total > 0:
                    mb_total = total / 1_048_576
                    label = f"Downloading v{info.version}… {mb_done:.1f} / {mb_total:.1f} MB ({pct}%)"
                else:
                    label = f"Downloading v{info.version}… {mb_done:.1f} MB"
                self._safe_emit(self.bridge.update_progress, pct, label)

        def _dl() -> None:
            try:
                if can_use_patch(info):
                    try:
                        path = download_patch(info, progress_cb=_on_progress)
                        self._safe_emit(self.bridge.update_downloaded, path, "")
                        return
                    except Exception:
                        pass
                path = download_installer(info, progress_cb=_on_progress)
                self._safe_emit(self.bridge.update_downloaded, path, "")
            except Exception as exc:
                self._safe_emit(self.bridge.update_downloaded, None, str(exc))

        threading.Thread(target=_dl, daemon=True).start()

    def _on_update_progress(self, pct: int, text: str) -> None:
        self.settings_win.set_update_status(text, False, pct=pct)

    def _on_update_downloaded(self, path, error: str) -> None:
        if error or path is None:
            self.settings_win.set_update_status(
                f"Download failed: {error}",
                self._pending_update is not None,
                pct=None,
            )
            return
        if str(path).lower().endswith(".zip"):
            self.settings_win.set_update_status("Applying lightweight app patch and restarting Veil…", False, pct=100)
            launch_patch_updater_detached(path)
        else:
            self.settings_win.set_update_status("Launching installer and restarting Veil…", False, pct=100)
            launch_installer_detached(path, silent=True)
        self.quit_completely()

    def quit_completely(self) -> None:
        self.cleanup()
        self.bar.close()
        self.overlay.close()
        self.meet_win.close()
        self.tray.hide()
        self.qt_app.quit()

    def _run_text_command(self, text: str) -> None:
        if self._busy:
            return
        self.tts.stop()
        self.router.note_foreground_window()
        self._busy = True
        self._esc_was_down = False
        self._esc_last_tap = 0.0
        self._esc_timer.start()
        self.bar.set_thinking(True, "Looking into it…")
        self.dashboard.start_stream_turn(text)
        self.dashboard.set_busy(True, f"Running: {text[:36]}")
        threading.Thread(target=self._worker_text, args=(text,), daemon=True).start()

    def _worker_voice(self, wav_bytes: bytes, chat_dictating: bool = False) -> None:
        chat_dictating = bool(chat_dictating or self._chat_dictating)
        try:
            transcript = self.stt.transcribe(wav_bytes)
            if not transcript:
                if chat_dictating:
                    self._dictation_stabilizer.reset()
                    self._safe_emit(self.bridge.task_finished, ExecutionResult(reply=""), "")
                elif self.config.dictation_mode:
                    self._dictation_stabilizer.reset()
                    self._safe_emit(self.bridge.task_finished, ExecutionResult(reply=""), "")
                elif self._is_awake():
                    self._safe_emit(self.bridge.task_finished, ExecutionResult(reply="Didn't catch that. Try again."), "")
                else:
                    self._safe_emit(self.bridge.task_finished, ExecutionResult(reply=""), "")
                return

            if chat_dictating:
                low = transcript.strip().lower().rstrip(".!?,")
                if low in {"stop dictation", "dictation off", "disable dictation", "stop dictating", "exit dictation"}:
                    self._dictation_stabilizer.reset()
                    cmd = "chat_dictation_off" if self._chat_dictating else "dictation_off"
                    self._safe_emit(
                        self.bridge.task_finished,
                        ExecutionResult(reply="Dictation off.", ui_command=cmd),
                        "",
                    )
                    return
                self._safe_emit(
                    self.bridge.task_finished,
                    ExecutionResult(reply=transcript, ui_command="chat_dictation_append"),
                    "",
                )
                return

            if self.config.dictation_mode:
                low = transcript.strip().lower().rstrip(".!?,")
                if low in {"stop dictation", "dictation off", "disable dictation", "stop dictating", "exit dictation"}:
                    self._dictation_stabilizer.reset()
                    self._safe_emit(
                        self.bridge.task_finished,
                        ExecutionResult(reply="Live dictation off.", ui_command="dictation_off"),
                        "",
                    )
                    return
                self._safe_emit(
                    self.bridge.task_finished,
                    ExecutionResult(reply=transcript, ui_command="dictation_flush"),
                    "",
                )
                return

            wake_needed = self.config.wake_word_enabled and time.monotonic() > self._wake_active_until
            if wake_needed:
                wake_target = self.config.effective_wake_word
                enrolled_aliases = list(self.wake_store.status(wake_target).get("aliases") or [])
                aliases = list(dict.fromkeys(list(getattr(self.config, "wake_word_aliases", []) or []) + enrolled_aliases))
                wm = match_wake_word(transcript, wake_target, enabled=True, extra_aliases=aliases)
                if not wm.matched and wake_target.lower() != "veil":
                    wm = match_wake_word(transcript, "Veil", enabled=True, extra_aliases=aliases)
                if not wm.matched and self.config.agent_name.lower() not in {wake_target.lower(), "veil"}:
                    wm = match_wake_word(transcript, self.config.agent_name, enabled=True, extra_aliases=aliases)
                if not wm.matched and not (self.config.wake_word or "").strip():
                    for builtin_wake in ("Jarvis", "Friday"):
                        wm = match_wake_word(transcript, builtin_wake, enabled=True, extra_aliases=aliases)
                        if wm.matched:
                            break
                if not wm.matched and self.wake_store.matches_audio(wake_target, wav_bytes):
                    wm = match_wake_word(wake_target, wake_target, enabled=True)
                if not wm.matched:
                    # Background talk without wake word: ignore silently in standby
                    self._safe_emit(self.bridge.task_finished, ExecutionResult(reply=""), "")
                    return
                if wm.wake_only:
                    self._safe_emit(self.bridge.wake_activated, True)
                    self._safe_emit(self.bridge.task_finished, ExecutionResult(reply=""), "")
                    return
                transcript = wm.command
                self._safe_emit(self.bridge.wake_activated, False)
            else:
                self._idle_warning_sent = False
                self._wake_active_until = time.monotonic() + float(self.config.active_listen_timeout_sec())

            self._maybe_update_away_mode(transcript)
            self._safe_emit(self.bridge.thinking_changed, True, f'"{transcript[:30]}…"')
            res = self.router.run_command(transcript, source="Voice")
            self._safe_emit(self.bridge.task_finished, res, "")
        except Exception as exc:
            self._safe_emit(self.bridge.task_finished, None, str(exc))

    def _worker_text(self, text: str) -> None:
        try:
            self._maybe_update_away_mode(text)
            res = self.router.run_command(text, source="Text")
            self._safe_emit(self.bridge.task_finished, res, "")
        except Exception as exc:
            self._safe_emit(self.bridge.task_finished, None, str(exc))

    def _maybe_update_away_mode(self, text: str) -> None:
        low = (text or "").lower()
        if any(p in low for p in ("i'm going out", "i am going out", "going out", "away mode", "notify my phone", "call my phone")):
            if not getattr(self.config, "away_phone_alerts", False):
                self.config.away_phone_alerts = True
                try:
                    self.config.save()
                except Exception:
                    pass
        elif any(p in low for p in ("i'm back", "i am back", "disable away mode", "turn off away mode")):
            if getattr(self.config, "away_phone_alerts", False):
                self.config.away_phone_alerts = False
                try:
                    self.config.save()
                except Exception:
                    pass

    def _confirm_from_worker(self, description: str, timeout: float = 120.0) -> bool:
        """Ask the user for risky-action approval on desktop (and CallVeil phone if enabled), safely unblocking on timeout/shutdown."""
        if getattr(self, "_shutting_down", False):
            return False
        evt = threading.Event()
        box = [False]
        req_id = ""
        self._pending_approval_events.add(evt)
        try:
            phone_needed = bool(getattr(self, "_callveil_command_active", False) or getattr(self.config, "away_phone_alerts", False))
            if phone_needed and getattr(self, "callveil", None) is not None:
                req_id = self.callveil.send_approval_request(description, evt, box)
                threading.Thread(
                    target=self.callveil.ring_phone,
                    args=(f"Permission needed: {description[:140]}",),
                    daemon=True,
                ).start()
            self._safe_emit(self.bridge.request_approval, description, evt, box)
            evt.wait(timeout=max(1.0, float(timeout)))
            # Always signal evt on timeout so any open ApprovalDialog closes instead of hanging modal.
            evt.set()
            if req_id and getattr(self, "callveil", None) is not None:
                self.callveil.clear_approval_request(req_id)
            if getattr(self, "_shutting_down", False):
                return False
            return box[0]
        finally:
            self._pending_approval_events.discard(evt)

    def _show_approval_dialog(self, description: str, evt: threading.Event, box: list[bool]) -> None:
        if evt.is_set():
            return
        dlg = ApprovalDialog(description, stealth_enabled=self.config.stealth_capture)
        poll = QTimer(dlg)
        poll.setInterval(100)
        poll.timeout.connect(lambda: dlg.done(ApprovalDialog.DialogCode.Accepted if box[0] else ApprovalDialog.DialogCode.Rejected) if evt.is_set() else None)
        poll.start()
        res = dlg.exec()
        poll.stop()
        if not evt.is_set():
            box[0] = res == ApprovalDialog.DialogCode.Accepted
            evt.set()

    def _on_task_finished(self, result: ExecutionResult | None, error: str) -> None:
        self._busy = False
        self._esc_timer.stop()
        self.bar.set_thinking(False)
        self.dashboard.set_busy(False)
        self.dashboard.clear_stream_turn()
        self.dashboard.clear_running_tasks()
        if self.dashboard.isVisible():
            self.dashboard.refresh()
            self.dashboard.refresh_macros()
            if getattr(self.router, "memory", None) is not None:
                self.dashboard.set_threads(self.router.memory.list_threads(), self.router.active_thread_id)
                if self.router.active_thread_id:
                    msgs = self.router.memory.get_thread_history(self.router.active_thread_id, limit=100)
                    self.dashboard.set_thread_messages(msgs, self.router.active_thread_id)
        self.bar.set_ref_count(len(self.router.pinned_references))
        if error:
            self.bar.show_reply(f"Error: {error}")
            self.tts.speak(error)
            return
        if result is None:
            return

        if result.ui_command == "hide":
            self.hide_bar()
        elif result.ui_command == "end_call":
            if getattr(self, "callveil", None) is not None:
                self.callveil.end_call("Call ended by user.")
            self.bar.show_reply("CallVeil call ended.")
            return
        elif result.ui_command == "maximize_veil":
            self.open_dashboard()
            self.dashboard.showMaximized()
            self.dashboard.raise_()
            self.dashboard.activateWindow()
        elif result.ui_command == "minimize_veil":
            self.dashboard.showMinimized()
        elif result.ui_command == "dictation_on":
            self.toggle_dictation(True)
            return
        elif result.ui_command == "dictation_off":
            self.toggle_dictation(False)
            return
        elif result.ui_command == "chat_dictation_off":
            self.toggle_chat_dictation(False)
            return
        elif result.ui_command == "chat_dictation_append":
            self._dictation_stabilizer.reset()
            self.dashboard.set_chat_dictation_preview("")
            if result.reply:
                self.dashboard.append_chat_dictation(result.reply)
                if getattr(self.config, "agent_mode", False):
                    self.bar.show_live_transcript("")
                    self._run_text_command(result.reply)
                    return
            self.bar.show_live_transcript("")
            return
        elif result.ui_command == "conversation_on":
            self.toggle_conversation(True, speak_cue=True)
            return
        elif result.ui_command == "conversation_off":
            self.toggle_conversation(False, speak_cue=False)
            return
        elif result.ui_command == "standby":
            self._enter_standby(speak=True)
            return
        elif result.ui_command == "dictation_flush":
            tail = self._dictation_stabilizer.finalize(result.reply)
            if tail:
                low_tail = tail.strip().lower().rstrip(".!?,")
                if low_tail in {"scratch that", "undo that", "delete that"}:
                    n = max(1, self._last_dictated_len)
                    try:
                        for _ in range(n):
                            self.router.input.press_shortcut("backspace")
                        self._last_dictated_len = 0
                    except Exception:
                        pass
                else:
                    win_title = self.router._active_title() if hasattr(self.router, "_active_title") else ""
                    if getattr(self.config, "context_cleanup_dictation", True):
                        tail = cleanup_dictation(tail, win_title) or tail
                    if tail:
                        try:
                            use_clip = bool(getattr(self.config, "clipboard_paste_dictation", True))
                            if hasattr(self.router.input, "paste_or_type"):
                                self.router.input.paste_or_type(tail, use_clipboard=use_clip)
                            else:
                                self.router.input.type_text(tail)
                            self._last_dictated_len = len(tail)
                        except Exception:
                            pass
            self.bar.show_live_transcript("")
            return
        elif result.ui_command == "stealth_on" and not self.config.stealth_capture:
            self.toggle_stealth()
        elif result.ui_command == "stealth_off" and self.config.stealth_capture:
            self.toggle_stealth()
        elif result.ui_command == "meeting_on" and not self.loopback.is_running:
            self.toggle_meeting_audio()
        elif result.ui_command == "meeting_off" and self.loopback.is_running:
            self.toggle_meeting_audio()
        elif result.ui_command == "mute":
            self.tts.stop()
        elif result.ui_command == "cancel":
            self.tts.stop()
            self.router.cancel_active()
        elif result.ui_command == "settings":
            self.open_settings()
        elif result.ui_command == "new_task":
            self.bar.set_ref_count(0)
        elif result.ui_command == "pin_reference":
            self.pin_reference_screenshot()
            return
        elif result.ui_command == "clear_references":
            self.clear_references()
            return
        elif result.ui_command == "show_numbers" and result.overlay_controls is not None:
            self.overlay.show_numbers(result.overlay_controls)

        if result.highlight_box:
            hx, hy, hw, hh, label = result.highlight_box
            self.overlay.show_highlight(hx, hy, hw, hh, label)

        if result.reply:
            # Never pop open the expanded card on voice turns unless the user opened the card!
            self.bar.show_live_transcript("")
            self.bar.show_reply(result.reply)
            sm = (getattr(self.config, "speech_mode", "all") or "all").strip().lower()
            should_speak = result.ui_command != "hide" and sm != "silent"
            if should_speak and sm == "questions_only":
                r_low = result.reply.lower()
                should_speak = (
                    "?" in result.reply
                    or any(w in r_low for w in ("please ", "confirm", "which ", "couldn't", "could not", "failed", "error"))
                )
            if should_speak:
                self.tts.speak(result.reply)

    def run(self) -> int:
        return self.qt_app.exec()

    def cleanup(self) -> None:
        """Idempotent teardown of background services, timers, approval dialogs, and global hotkeys."""
        if getattr(self, "_cleaned_up", False):
            return
        self._cleaned_up = True
        self._shutting_down = True
        # Unblock any waiting ApprovalDialog so shutdown never hangs.
        for evt in list(getattr(self, "_pending_approval_events", ())):
            evt.set()
        if getattr(self, "_mcp_bridge", None) is not None:
            self._mcp_bridge.stop()
            self._mcp_bridge = None
        self.mic.stop()
        self.loopback.stop()
        if getattr(self, "callveil", None) is not None:
            self.callveil.stop()
        self.stt.close()
        self.tts.shutdown()
        self.router.close()
        self._wake_timer.stop()
        self._esc_timer.stop()
        if getattr(self, "_telemetry_timer", None) is not None:
            self._telemetry_timer.stop()
        self.dashboard.close()
        self.meet_win.close()
        self.settings_win.close()
        if getattr(self, "_hotkey_filter", None) is not None:
            try:
                self.qt_app.removeNativeEventFilter(self._hotkey_filter)
            except Exception:
                pass
        user32 = getattr(ctypes, "windll", None)
        if user32 is not None and self._hotkey_registered:
            user32.user32.UnregisterHotKey(None, HOTKEY_ID)
            self._hotkey_registered = False
