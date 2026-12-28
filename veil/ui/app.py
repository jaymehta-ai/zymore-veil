"""Main Veil application coordinator: tray, global hotkey, stealth windows, Display Access kill switch, native-first voice, Meet Mode, and MCP bridge.

CRITICAL STARTUP RULE: When `config.local_voice_enabled` is False (default), zero local voice modules
(`faster-whisper`, Silero VAD, CUDA audio, or local TTS) are imported or initialized at startup.
"""

from __future__ import annotations

import ctypes
import json
import math
import os
import queue
import secrets
import subprocess
import sys
import threading
import time
from dataclasses import replace
from ctypes import wintypes
from typing import Any

from PySide6.QtCore import QAbstractNativeEventFilter, QObject, QTimer, Qt, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from .. import __version__
from ..call_agent import (
    CallVeilClient,
    decode_audio_to_wav16k,
    ensure_callveil_credentials,
    get_pairing_info,
    synthesize_mp3_bytes,
)
from ..config import (
    VeilConfig,
    default_config_dir,
    get_cli_voice_presets,
    normalize_display_mode,
    normalize_permission_mode,
    save_profile_md,
)
from ..connectors.antigravity import find_agy_cli
from ..connectors.base import build_startup_greeting_prompt
from ..connectors.claude_cli import find_claude_cli
from ..connectors.cli_setup import launch_cli_install_and_login
from ..connectors.codex import find_codex_command, login_codex_profile
from ..connectors.pty_voice import HiddenConPTYVoice
from ..connectors.router import AgentRouter, ExecutionResult
from ..history import ActivityStore
from ..plugins import PluginStore
from ..resources import find_brand_icon
from ..server import LocalUnifiedServer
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
from .annotate_overlay import AnnotateOverlay, DEFAULT_TTL_MS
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
    request_annotate = Signal(str, object, int, int, str, object, object)
    meet_heard = Signal(str)
    meet_status = Signal(str, bool)
    meet_answer_ready = Signal(str, str)
    meet_audio_level = Signal(float, str)
    meet_stt_notice = Signal(str)
    update_checked = Signal(object, str, bool)
    update_progress = Signal(int, str)
    update_downloaded = Signal(object, str)
    step_event = Signal(object)
    turn_event = Signal(object)
    models_loaded = Signal(object)
    pty_transcript = Signal(str, str)
    callveil_control_action = Signal(str)
    local_ws_ui_action = Signal(str, object)
    voice_state_changed = Signal(str)
    tts_speaking_changed = Signal(bool, str)
    dictation_text_ready = Signal(str)


def resolve_annotate_target_shapes(
    params: dict[str, Any],
    *,
    monitor_index: int,
    locate_fn,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], str | None]:
    """Resolve top-level or per-shape `target_text` into exact physical pixel shapes (`<=3px` OCR+UIA)."""
    top_text = str(params.get("target_text") or "").strip()
    raw_shapes = [dict(s) for s in (params.get("shapes") or []) if isinstance(s, dict)]
    if top_text and not raw_shapes:
        raw_shapes = [
            {
                "type": str(params.get("type") or params.get("shape") or "circle").strip().lower() or "circle",
                "target_text": top_text,
                "label": str(params.get("label") or "").strip(),
                "color": str(params.get("color") or "#38BDF8"),
                "width": int(params.get("width") or 3),
            }
        ]
    elif top_text:
        for s in raw_shapes:
            if not s.get("target_text") and "x" not in s and "x1" not in s:
                s["target_text"] = top_text

    resolved: list[dict[str, Any]] = []
    matched: list[dict[str, Any]] = []
    cache: dict[str, dict[str, Any] | None] = {}

    for s in raw_shapes:
        stxt = str(s.get("target_text") or "").strip()
        if not stxt:
            resolved.append(s)
            continue
        if stxt not in cache:
            cache[stxt] = locate_fn(stxt, monitor_index=monitor_index)
        hit = cache[stxt]
        if hit is None:
            return [], matched, f"Could not locate text {stxt!r} on Display {monitor_index}."
        matched.append(hit)
        x = float(hit["x"])
        y = float(hit["y"])
        w = float(hit["w"])
        h = float(hit["h"])
        cx = float(hit["cx"])
        cy = float(hit["cy"])
        kind = str(s.get("type") or s.get("shape") or "circle").strip().lower()
        item = dict(s)
        item["type"] = kind
        item["coord_space"] = "pixel"
        if kind == "rect":
            item["x"] = x - 4.0
            item["y"] = y - 4.0
            item["w"] = max(8.0, w + 8.0)
            item["h"] = max(8.0, h + 8.0)
        elif kind == "arrow":
            item["x2"] = cx
            item["y2"] = cy
            item["x1"] = float(s["x1"]) if "x1" in s else cx - 72.0
            item["y1"] = float(s["y1"]) if "y1" in s else max(12.0, y - 56.0)
        else:
            item["x"] = cx
            item["y"] = cy
            if "r" not in s and "radius" not in s and kind not in {"dot", "pointer"}:
                item["r"] = round(max(18.0, math.hypot(w, h) * 0.55), 1)
        resolved.append(item)

    return resolved, matched, None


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
    When `local_voice_enabled` is True (default), ALL providers (Codex, Claude, AGY, etc.)
    route uniformly through Veil's local voice pipeline (Whisper/Parakeet STT + Neural TTS).
    """
    pid = (provider_id or "").strip().lower()
    pref = (voice_backend or "veil_local").strip().lower()

    if local_voice_enabled or pref == "veil_local":
        return "veil_local", f"Using Veil local voice for {pid or 'all models'}."

    # Native CLI live voice mode (only when Local Voice is turned OFF)
    if pid in {"antigravity", "codex"}:
        return "cli_native", f"Launching native {pid} live voice session."

    if pid == "claude_cli":
        return (
            "unavailable",
            "Claude Code's built-in /voice is dictation-only. Turn ON 'Local Voice for All Models' in Settings for live voice.",
        )

    return (
        "unavailable",
        f"{pid or 'Active provider'} has no native live voice. Turn ON 'Local Voice for All Models' in Settings to use live voice.",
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
        try:
            from PySide6.QtNetwork import QNetworkProxyFactory

            QNetworkProxyFactory.setUseSystemConfiguration(False)
        except Exception:
            pass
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
        self._voice_state: str = "idle"
        self._local_live_active: bool = False
        self._tts_speaking: bool = False
        self._tts_stream_queue: queue.Queue[str | None] | None = None
        self._tts_stream_started: bool = False
        self._browser_pane_visible: bool = bool(self.config.show_browser_pane)
        self._last_pty_msg: tuple[str, str] = ("", "")
        self._dictating: bool = False
        self._wake_standby: bool = False
        self._wake_checking: bool = False
        self._wake_retry_pending: bool = False
        self._wake_stt_warmed: bool = False
        self._wake_store: Any = None
        self._wake_training: bool = False
        self._wake_training_samples: list[bytes] = []
        self._wake_training_transcripts: list[str] = []
        self._wake_training_status: str = ""
        self._wake_target_samples: int = 5
        self._discovered_models: list[dict[str, Any]] = []
        self._meet_audio_devices: list[str] = []
        self._output_devices: list[str] = []
        self._update_status_text: str = ""
        self._update_available: bool = False
        self._voice_install_busy: bool = False
        self._voice_install_status: str = ""
        self._pending_approval_events: set[threading.Event] = set()
        self._pending_update = None

        # Local voice components remain None unless user explicitly opts in (`local_voice_enabled=True`)
        self.stt: Any = None
        self.tts: Any = None
        self.mic: Any = None
        self.loopback: Any = None
        import inspect

        pty_kwargs: dict[str, Any] = {
            "on_status": lambda msg: self._safe_emit(self.bridge.status_text, msg),
            "on_approval": self._confirm_from_worker,
            "on_transcript": lambda role, text: self._safe_emit(self.bridge.pty_transcript, role, text),
        }
        pty_params = inspect.signature(HiddenConPTYVoice.__init__).parameters
        if "on_turn_event" in pty_params:
            pty_kwargs["on_turn_event"] = lambda evt: self._safe_emit(self.bridge.turn_event, evt)
        if "on_voice_state" in pty_params:
            pty_kwargs["on_voice_state"] = lambda st: self._safe_emit(self.bridge.voice_state_changed, st)
        self.pty_voice = HiddenConPTYVoice(**pty_kwargs)
        self._meeting_transcribing = False
        self._meet_answering = False
        self._last_meet_prompt: str = ""
        self._meet_mic_muted: bool = False
        self._meet_speaker_paused: bool = False
        self._meet_tts_enabled: bool = False
        self._interval_recording: bool = False

        # Core stealth UI surfaces
        self.overlay = StealthOverlay(
            stealth_enabled=self.config.stealth_capture,
            monitor_index=self.config.target_monitor,
        )
        self.annotate_overlay = AnnotateOverlay(
            stealth_enabled=self.config.stealth_capture,
            monitor_index=self.config.target_monitor,
        )
        from ..resources import find_resource

        _has_react_dist = find_resource("frontend/dist/index.html") is not None
        self.dashboard = DashboardDialog(
            self.activity_store,
            plugin_store=self.plugin_store,
            stealth_enabled=self.config.stealth_capture,
            agent_name=self.config.agent_name,
            allow_browser_control=self.config.allow_internal_browser,
            show_browser_pane=self.config.show_browser_pane,
            initial_width=self.config.dashboard_width,
            initial_height=self.config.dashboard_height,
            defer_html=_has_react_dist,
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
            tts_enabled=bool(self.config.sound_enabled),
            meeting_audio_enabled=self.config.listen_meeting_audio,
            dictation_enabled=False,
            conversation_enabled=self.config.conversation_mode,
            agent_name=self.config.agent_name,
        )
        self.bar.set_bar_style(self.config.bar_style)
        self.bar.set_subtitles_enabled(bool(self.config.show_subtitles or not self.config.sound_enabled))
        self.bar.place_at(self.config.bar_x, self.config.bar_y, monitor_index=self.config.target_monitor)

        router_kwargs: dict[str, Any] = {
            "config": self.config,
            "confirm_callback": self._confirm_from_worker,
            "status_callback": lambda msg: self._safe_emit(self.bridge.thinking_changed, True, msg),
            "activity_store": self.activity_store,
            "plugin_store": self.plugin_store,
            "internal_browser": self.dashboard.browser_pane,
            "step_callback": lambda evt: self._safe_emit(self.bridge.step_event, evt),
        }
        if "turn_event_callback" in inspect.signature(AgentRouter.__init__).parameters:
            router_kwargs["turn_event_callback"] = lambda evt: self._safe_emit(self.bridge.turn_event, evt)
        self.router = AgentRouter(**router_kwargs)

        self._hotkey_registered = False
        self._hotkey_filter = _WinHotkeyFilter(self.toggle_bar_visibility)
        self.qt_app.installNativeEventFilter(self._hotkey_filter)

        self._connect_signals()
        self._sync_display_access_ui()
        # Fresh New Conversation on every launch: keep retained conversations loaded in the sidebar
        # without auto-selecting an old thread or creating an empty folder on disk until first message.
        self.router.active_conversation_id = ""
        self.router.history = []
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
            on_voice_audio=self._on_callveil_audio,
            on_voice_text=self._on_callveil_text,
            on_call_state=lambda active, info: self._safe_emit(self.bridge.status_text, info),
            on_control=self._on_callveil_control,
            get_pc_state=self._callveil_pc_state,
        )
        self.router.callveil = self.callveil
        self.local_server = LocalUnifiedServer(
            get_state=self._build_local_server_state,
            handle_action=self._handle_local_server_action,
        )

        self._deferred_warmup_started = False
        self.dashboard.first_paint_done.connect(self._on_first_paint_ready)
        if warmup:
            self._start_mcp_bridge()
            self._start_local_server()
            if self.config.local_voice_enabled:
                self._ensure_local_voice()
            if self.config.listen_meeting_audio:
                self._start_meet_mode()
            # Defer ACP warmup, auto-start voice, CallVeil WS, and model discovery until AFTER initial paint
            QTimer.singleShot(2500, self._on_first_paint_ready)

    def _on_first_paint_ready(self) -> None:
        if getattr(self, "_deferred_warmup_started", False) or self._shutting_down:
            return
        self._deferred_warmup_started = True
        self.callveil.start()
        threading.Thread(target=self._startup_warmup, daemon=True, name="veil-warmup").start()
        self._refresh_workspace_models()
        if self.config.auto_check_updates:
            self.check_updates(self.config.update_manifest_url or DEFAULT_UPDATE_MANIFEST_URL, silent_auto=True)

    def _sync_tts_config(self) -> None:
        if self.tts is None:
            return
        from ..voice.tts import VOICE_PRESETS

        preset_id = (self.config.tts_preset or "male").strip().lower()
        preset_obj = VOICE_PRESETS.get(preset_id)
        if preset_obj is not None:
            self.config.tts_voice = preset_obj.edge_voice
            self.config.kokoro_voice = preset_obj.kokoro_voice
        tts_on = bool(self.config.sound_enabled and (self.config.tts_enabled or self._local_live_active))
        self.tts.configure(
            enabled=tts_on,
            engine=self.config.tts_engine or "edge",
            preset=preset_id,
            voice=self.config.tts_voice,
            kokoro_voice=self.config.kokoro_voice,
            rate=self.config.tts_rate,
            natural_breathing=bool(self.config.tts_natural_breathing),
            stream_live=bool(self.config.tts_stream_live),
            elevenlabs_api_key=self.config.elevenlabs_api_key,
            elevenlabs_voice_id=self.config.elevenlabs_voice_id,
            openai_api_key=self.config.resolve_api_key("openai"),
            output_device=self.config.tts_output_device,
        )

    def _on_tts_speaking_changed(self, speaking: bool, _text: str = "") -> None:
        self._tts_speaking = bool(speaking)
        if self._local_live_active:
            if speaking:
                self._set_voice_state("speaking")
            elif self.mic is not None and self.mic.is_running:
                self._set_voice_state("listening")
            else:
                self._set_voice_state("idle")

    def _preview_voice(self, data: dict[str, Any] | None = None) -> None:
        d = data if isinstance(data, dict) else {}
        if "tts_preset" in d and str(d["tts_preset"]).strip():
            self.config.tts_preset = str(d["tts_preset"]).strip().lower()
        if "tts_engine" in d and str(d["tts_engine"]).strip():
            self.config.tts_engine = str(d["tts_engine"]).strip().lower()
        if "tts_natural_breathing" in d:
            self.config.tts_natural_breathing = bool(d["tts_natural_breathing"])
        if not self._ensure_tts_only():
            return
        self._sync_tts_config()
        if self.tts is not None:
            self.tts.enabled = True
            label = "Ava" if self.config.tts_preset == "female" else ("Jarvis" if self.config.tts_preset == "jarvis" else "Andrew")
            sample = (
                f"Hey there, I'm {label}. I'm ready for live voice across Codex, Claude, and Antigravity. "
                "Just tell me what you're working on and I'll jump right in."
            )
            self.tts.speak(sample)

    def _ensure_tts_only(self) -> bool:
        if self.tts is not None:
            return True
        from ..voice.tts import VOICE_PRESETS, TextToSpeech

        preset_id = (self.config.tts_preset or "male").strip().lower()
        preset_obj = VOICE_PRESETS.get(preset_id)
        if preset_obj is not None:
            self.config.tts_voice = preset_obj.edge_voice
            self.config.kokoro_voice = preset_obj.kokoro_voice
        self.tts = TextToSpeech(
            enabled=bool(self.config.sound_enabled and (self.config.tts_enabled or self._local_live_active)),
            engine=self.config.tts_engine or "edge",
            preset=preset_id,
            voice=self.config.tts_voice,
            kokoro_voice=self.config.kokoro_voice,
            rate=self.config.tts_rate,
            natural_breathing=bool(self.config.tts_natural_breathing),
            stream_live=bool(self.config.tts_stream_live),
            elevenlabs_api_key=self.config.elevenlabs_api_key,
            elevenlabs_voice_id=self.config.elevenlabs_voice_id,
            openai_api_key=self.config.resolve_api_key("openai"),
            output_device=self.config.tts_output_device,
            on_speaking_change=lambda spk, txt: self._safe_emit(self.bridge.tts_speaking_changed, bool(spk), str(txt or "")),
        )
        return True

    def _ensure_local_voice(self) -> bool:
        """Lazy-import and initialize Veil's local voice stack (STT + TTS with breathing + VAD)."""
        if self.stt is not None and self.mic is not None and self.tts is not None:
            self._sync_tts_config()
            return True
        from ..voice.audio import LoopbackRecorder, MicRecorder
        from ..voice.stt import SpeechToText

        if self.stt is None:
            self.stt = SpeechToText(
                engine=self.config.stt_engine,
                model_size=self.config.whisper_model,
                device=self.config.whisper_device,
                api_key=self.config.resolve_api_key(self.config.stt_engine),
                agent_name=self.config.effective_wake_word,
                custom_vocabulary=self.config.custom_vocabulary,
            )
            threading.Thread(target=self.stt.warmup, daemon=True, name="veil-stt-warmup").start()
        self._ensure_tts_only()
        if self.mic is None:
            self.mic = MicRecorder(
                on_utterance=lambda data: self._safe_emit(self.bridge.utterance_ready, data),
                on_level=lambda lvl: self._safe_emit(self.bridge.audio_level, lvl),
                on_error=lambda err: self._safe_emit(self.bridge.mic_error, err),
                rms_threshold=self.config.vad_rms_threshold,
                silence_ms=int(self.config.vad_silence_ms or 1000),
                use_silero=(self.config.vad_engine == "silero"),
            )
        if self.loopback is None:
            self.loopback = LoopbackRecorder(
                on_utterance=lambda data: self._safe_emit(self.bridge.meeting_utterance_ready, data),
                on_error=lambda err: self._safe_emit(self.bridge.mic_error, err),
            )
        self._sync_tts_config()
        return True

    def _startup_warmup(self) -> None:
        self.router.warmup()
        self._refresh_workspace_models(force_refresh=False)
        try:
            prov_id = self.router.select_provider().id
        except Exception:
            prov_id = self.config.provider
        mode, _ = route_voice_backend(prov_id, self.config.voice_backend, self.config.local_voice_enabled)
        if self.config.auto_start_voice and self.config.sound_enabled and mode == "cli_native":
            try:
                pid, argv = self.router.build_voice_cli_argv()
                if pid in {"antigravity", "codex"} and argv:
                    addr = self.config.resolve_preferred_address()
                    self._safe_emit(self.bridge.voice_state_changed, "connecting")
                    res = self.pty_voice.start_live_voice(
                        pid,
                        argv,
                        cwd=self.config.workspace_dir,
                        user_name=addr,
                        voice=self.config.cli_voice,
                        greet_prompt="",
                        wake_message="",
                    )
                    if not res.get("ok"):
                        self._safe_emit(self.bridge.voice_state_changed, "idle")
                        self._safe_emit(self.bridge.local_ws_ui_action, "sync_wake", {})
                    return
            except Exception:
                self._safe_emit(self.bridge.voice_state_changed, "idle")
        if mode == "cli_native":
            self._prewarm_pty_voice()
        if self.config.wake_word_enabled:
            self._safe_emit(self.bridge.local_ws_ui_action, "sync_wake", {})

    def _prewarm_pty_voice(self) -> None:
        """Silently pre-warm the hidden ConPTY native voice session at the CLI prompt (zero visible window, no hot mic)."""
        try:
            pid, argv = self.router.build_voice_cli_argv()
            if pid in {"antigravity", "codex"} and argv:
                self.pty_voice.prewarm(pid, argv, cwd=self.config.workspace_dir)
        except Exception:
            pass

    def _sync_pty_voice_config(self) -> None:
        """Propagate Model/Effort/Permission/Workspace updates to the hidden ConPTY voice runner in background."""
        if self.config.local_voice_enabled and not self.pty_voice.is_live:
            return
        def _bg():
            try:
                pid, argv = self.router.build_voice_cli_argv()
                if pid in {"antigravity", "codex"} and argv:
                    self.pty_voice.reconfigure(pid, argv, cwd=self.config.workspace_dir)
            except Exception:
                pass

        threading.Thread(target=_bg, daemon=True, name="veil-conpty-reconf").start()

    def open_debug_terminal(self) -> None:
        """Optional explicit debug terminal launch (available ONLY inside Settings)."""
        pid, argv = self.router.build_voice_cli_argv()
        if argv:
            subprocess.Popen(
                argv,
                shell=False,
                creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0),
                cwd=self.config.workspace_dir or None,
            )
            self.bar.show_reply(f"Opened debug terminal for {pid}.")
        else:
            self.bar.show_reply("No supported CLI installed for debug terminal.")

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
        if not self.config.display_access_enabled and method in {"screenshot", "ui_controls", "desktop_act", "cdp_eval", "annotate"}:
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
            from ..mcp_server import _normalize_desktop_steps

            steps = _normalize_desktop_steps(params)
            return self.router.execute_batch_actions(
                steps,
                coord_space=str(params.get("coord_space") or "pixel"),
                return_frame=bool(params.get("return_frame", True)),
                frame_mode=str(params.get("frame_mode") or "full"),
                deadline_ts=float(params.get("_deadline_ts") or 0.0),
                confirm_fn=lambda desc: self._confirm_from_worker(desc, timeout=120.0),
            )

        if method == "annotate":
            op = str(params.get("operation") or "draw").strip().lower()
            ttl_ms = int(params.get("ttl_ms") if params.get("ttl_ms") is not None else DEFAULT_TTL_MS)
            mon = int(params.get("monitor") or self.config.target_monitor or 1)
            cspace = str(params.get("coord_space") or "norm").strip().lower()
            shapes = params.get("shapes") or []
            matched_bboxes: list[dict[str, Any]] = []
            if op != "clear" and (params.get("target_text") or any(isinstance(s, dict) and s.get("target_text") for s in shapes)):
                shapes, matched_bboxes, err = resolve_annotate_target_shapes(
                    params,
                    monitor_index=mon,
                    locate_fn=lambda q, monitor_index=mon: self.router.screen.locate_text_on_monitor(
                        q, monitor_index=monitor_index, uia=self.router.uia
                    ),
                )
                if err:
                    return {"ok": False, "error": err}
            evt = threading.Event()
            box: list[dict[str, Any]] = [{}]
            self._safe_emit(self.bridge.request_annotate, op, shapes, ttl_ms, mon, cspace, evt, box)
            evt.wait(timeout=5.0)
            res = dict(box[0] or {"ok": False, "error": "Annotation overlay timed out."})
            if matched_bboxes:
                res["matched_bbox"] = matched_bboxes[0]
                res["matched_bboxes"] = matched_bboxes
            return res

        if method == "cdp_eval":
            act = str(params.get("action") or "dom").lower()
            if self.config.enable_cdp and self.router.cdp.is_available():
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
            # Graceful fallback when Chrome was launched normally without --remote-debugging-port=9222
            from ..connectors.base import AgentAction

            if act == "navigate":
                return self.router.execute_verified_action(
                    AgentAction(action="open_in_browser", target=str(params.get("url") or ""))
                )
            if act == "click":
                return self.router.execute_verified_action(
                    AgentAction(action="click_control", target=str(params.get("target") or ""))
                )
            if act == "type":
                return self.router.execute_verified_action(
                    AgentAction(action="type", text=str(params.get("text") or ""))
                )
            if act == "press":
                return self.router.execute_verified_action(
                    AgentAction(action="press", shortcut=str(params.get("target") or params.get("text") or "enter"))
                )
            title, ctrls = self.router._inspect_controls(max_ctrl=30, timeout_sec=0.35)
            return {
                "cdp_attached": False,
                "active_window": title,
                "controls": [c.to_dict() for c in ctrls[:30]],
                "note": "Chrome CDP :9222 not attached; use veil_desktop_act (click/click_control/type/press) with veil_screenshot pixel coords.",
            }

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
        self.bar.toggle_tts.connect(self.toggle_sound)
        self.bar.toggle_meeting_audio.connect(self.toggle_meeting_audio)
        self.bar.toggle_stealth.connect(self.toggle_stealth)
        self.bar.toggle_display_access.connect(self.toggle_display_access)
        self.bar.model_changed.connect(self._on_workspace_model_changed)
        self.bar.effort_changed.connect(self._on_workspace_effort_changed)
        self.bar.open_dashboard.connect(self.open_dashboard)
        self.bar.open_new_chat.connect(self._open_new_chat_workspace)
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
        self.dashboard.sound_toggled.connect(self.toggle_sound)
        self.dashboard.open_settings_requested.connect(self.open_settings)
        self.dashboard.model_changed.connect(self._on_workspace_model_changed)
        self.dashboard.effort_changed.connect(self._on_workspace_effort_changed)
        self.dashboard.permission_changed.connect(self._on_workspace_permission_changed)
        self.dashboard.screen_share_toggled.connect(self.toggle_display_access)
        self.dashboard.exec_mode_cycled.connect(self.toggle_display_access)
        self.dashboard.style_cycled.connect(self._on_workspace_style_cycled)
        self.dashboard.cli_install_requested.connect(self._on_install_cli)
        self.dashboard.github_plugin_status.connect(lambda msg: self._safe_emit(self.bridge.status_text, msg))
        self.dashboard.plugins_changed.connect(self._on_plugins_changed)
        self.dashboard.refresh_models_requested.connect(self._refresh_workspace_models)
        self.dashboard.kill_task_requested.connect(lambda _tid: self.cancel_active_task())
        self.dashboard.context_saved.connect(self._on_workspace_context_saved)
        self.dashboard.thread_selected.connect(self._on_conversation_selected)
        self.dashboard.thread_renamed.connect(self._on_conversation_renamed)
        self.dashboard.thread_pinned.connect(self._on_conversation_pinned)
        self.dashboard.thread_deleted.connect(self._on_conversation_deleted)
        self.dashboard.workspace_changed.connect(self._on_workspace_dir_changed)
        self.dashboard.window_resized.connect(self._on_dashboard_resized)

        self.meet_win.ask_question.connect(self._run_meet_question)
        self.meet_win.toggle_display_access.connect(self.toggle_display_access)
        self.meet_win.toggle_meet_mic.connect(self._toggle_meet_mic)
        self.meet_win.toggle_meet_speaker.connect(self._toggle_meet_speaker)
        self.meet_win.toggle_meet_tts.connect(self._toggle_meet_tts)
        self.meet_win.toggle_interval_record.connect(self._toggle_interval_record)
        self.meet_win.snap_solve.connect(self._snap_and_solve)
        self.meet_win.audio_device_changed.connect(self._on_meet_audio_device_changed)
        self.meet_win.quit_requested.connect(self.quit_completely)

        self.settings_win.saved.connect(self._apply_saved_settings)
        self.settings_win.preview_voice.connect(self._preview_voice)
        self.settings_win.open_debug_terminal.connect(self.open_debug_terminal)
        self.settings_win.refresh_models.connect(lambda: self._refresh_workspace_models(force_refresh=True))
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
        self.bridge.request_annotate.connect(self._handle_annotate_on_main_thread)
        self.bridge.meet_heard.connect(self.meet_win.set_heard)
        self.bridge.meet_status.connect(self.meet_win.set_status)
        self.bridge.meet_answer_ready.connect(self.meet_win.show_answer)
        self.bridge.meet_audio_level.connect(self.meet_win.set_audio_level)
        self.bridge.meet_stt_notice.connect(self.meet_win.set_stt_notice)
        self.bridge.update_checked.connect(self._on_update_checked)
        self.bridge.update_progress.connect(self._on_update_progress)
        self.bridge.update_downloaded.connect(self._on_update_downloaded)
        self.bridge.step_event.connect(self.dashboard.on_step_event)
        self.bridge.turn_event.connect(self._on_turn_event)
        self.bridge.models_loaded.connect(self._on_models_loaded)
        self.bridge.pty_transcript.connect(self._on_pty_transcript)
        self.bridge.callveil_control_action.connect(self._handle_callveil_control_on_main_thread)
        self.bridge.local_ws_ui_action.connect(self._handle_local_ws_ui_action)
        self.bridge.voice_state_changed.connect(self._set_voice_state)
        self.bridge.tts_speaking_changed.connect(self._on_tts_speaking_changed)
        self.bridge.dictation_text_ready.connect(self._on_dictation_text_ready)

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
        if self.bar.isVisible() and not self.bar.isMinimized():
            self.bar.hide()
        else:
            self.bar.recover_visible()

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
        # Session-only toggle: Veil ALWAYS reopens with stealth ON on next launch.
        self.config.stealth_capture = not self.config.stealth_capture
        verified_bar = self.bar.set_stealth(self.config.stealth_capture)
        for win in (self.dashboard, self.settings_win, self.overlay, self.annotate_overlay, self.meet_win):
            win.set_stealth(self.config.stealth_capture)
        if self.bar.isVisible() and not verified_bar:
            self.bar.show_reply("Meeting stealth toggle could not be verified by Windows.")
        else:
            self.bar.show_reply(
                "Meeting stealth ON." if self.config.stealth_capture else "Meeting stealth OFF (this session only)."
            )
        self._broadcast_local_state()

    def toggle_display_access(self) -> None:
        """Hard kill switch between Hybrid (on-demand display tools) and Off (hard-blocked in MCP bridge)."""
        new_mode = "off" if self.config.display_access_enabled else "hybrid"
        self.config.execution_mode = new_mode
        self.config.save()
        if new_mode == "off":
            self.router.cancel_active()
            self.overlay.hide()
            self.annotate_overlay.clear()
        self._sync_display_access_ui()
        self._sync_workspace_ui()
        self._push_callveil_state()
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
        self.dashboard.set_thread_messages(list(self.router.history), self.router.active_conversation_id)
        self.bar.set_model_state(self.config.provider, self.config.model, self.config.thinking_effort)
        self._sync_voice_ui()
        self._broadcast_local_state()

    def _set_voice_state(self, status: str) -> None:
        """Single source of truth for voice state (deduplicated so live timer ticks never flood UI/WS)."""
        st = (status or "idle").strip().lower()
        if st not in {"idle", "connecting", "listening", "speaking", "dictating"}:
            st = "idle"
        if st == self._voice_state:
            return
        self._voice_state = st
        self._dictating = st == "dictating"
        self.bar.set_voice_state(st)
        mic_live = st in {"connecting", "listening", "speaking"}
        self.dashboard.set_voice_state(mic_live, bool(self.config.sound_enabled))
        self.dashboard.set_chat_dictation_state(self._dictating)
        srv = getattr(self, "local_server", None)
        if srv is not None and srv.is_running:
            # Lightweight 30-byte voice_state frame only (never re-broadcast full state snapshot on timer ticks)
            srv.broadcast_voice_state(st)
        self._sync_wake_standby()

    def _get_wake_store(self):
        if self._wake_store is None:
            from ..voice.wake import WakeEnrollmentStore

            self._wake_store = WakeEnrollmentStore()
        return self._wake_store

    def _wake_training_state(self) -> dict[str, Any]:
        target = self.config.effective_wake_word
        trained = False
        samples = 0
        if self._wake_store is not None:
            st = self._wake_store.status(target)
            trained = bool(st.get("trained"))
            samples = int(st.get("samples") or 0)
        else:
            # Avoid importing numpy/wake at startup when no enrollment file exists
            p = default_config_dir() / "wake_enrollment.json"
            if p.is_file():
                try:
                    raw = json.loads(p.read_text(encoding="utf-8"))
                    key = target.strip().lower()
                    entry = raw.get(key) if isinstance(raw, dict) else None
                    if isinstance(entry, dict) and entry.get("centroid"):
                        trained = True
                        samples = int(entry.get("samples") or 0)
                except Exception:
                    pass
        return {
            "active": bool(self._wake_training),
            "count": len(self._wake_training_samples),
            "target": self._wake_target_samples,
            "status": self._wake_training_status,
            "trained": trained,
            "samples": samples,
            "effective_word": target,
        }

    def start_wake_training(self) -> None:
        """Record 5 short samples of the user saying the active wake word and save an acoustic voiceprint."""
        self._stop_wake_standby()
        if self.pty_voice.is_live:
            threading.Thread(target=self.pty_voice.stop_live_voice, daemon=True, name="veil-voice-stop").start()
        ok, msg = self._ensure_one_way_mic()
        if not ok or self.mic is None:
            self._wake_training = False
            self._wake_training_status = msg or "Microphone unavailable for training."
            self.bar.show_reply(self._wake_training_status)
            self._broadcast_local_state()
            return
        target = self.config.effective_wake_word
        self._wake_training = True
        self._wake_training_samples = []
        self._wake_training_transcripts = []
        self._wake_training_status = f"Sample 1/{self._wake_target_samples} — say 'Hey {target}' now…"
        self.bar.show_reply(self._wake_training_status)
        self.mic.start()
        self._broadcast_local_state()

    def clear_wake_training(self) -> None:
        target = self.config.effective_wake_word
        self._get_wake_store().clear(target)
        self._wake_training = False
        self._wake_training_samples = []
        self._wake_training_transcripts = []
        self._wake_training_status = f"Cleared voice training for '{target}'."
        self.bar.show_reply(self._wake_training_status)
        self._broadcast_local_state()

    def _stop_live_voice_and_rearm(self) -> None:
        """Stop live ConPTY voice cleanly and close its PTY so nothing lingers in background, then re-sync wake."""
        try:
            try:
                self.pty_voice.stop_live_voice(close_process=True)
            except TypeError:
                self.pty_voice.stop_live_voice()
        finally:
            self._safe_emit(self.bridge.local_ws_ui_action, "sync_wake", {})

    def _stop_wake_standby(self) -> None:
        self._wake_retry_pending = False
        if not self._wake_standby:
            return
        self._wake_standby = False
        if self.mic is not None and self.mic.is_running:
            try:
                self.mic.stop()
            except Exception:
                pass

    def _sync_wake_standby(self) -> None:
        """Lazily run silent wake-word standby when idle & enabled; always pause during live voice, dictate, or Meet."""
        should_run = bool(
            self.config.wake_word_enabled
            and not self._shutting_down
            and not self._dictating
            and not self._wake_training
            and not self.config.listen_meeting_audio
            and self._voice_state == "idle"
            and not self.pty_voice.is_live
        )
        if not should_run:
            self._stop_wake_standby()
            return
        if self._wake_standby and self.mic is not None and self.mic.is_running:
            return
        ok, msg = self._ensure_one_way_mic()
        if not ok or self.mic is None:
            self._wake_standby = False
            if msg:
                self.bar.show_reply(msg)
            return
        self._wake_standby = True
        self.mic.start()
        if not self.mic.is_running:
            self._wake_standby = False
            if not self._wake_retry_pending:
                self._wake_retry_pending = True

                def _retry() -> None:
                    self._wake_retry_pending = False
                    self._sync_wake_standby()

                QTimer.singleShot(800, _retry)
            return
        self._wake_retry_pending = False
        if self.stt is not None and not self._wake_stt_warmed:
            self._wake_stt_warmed = True
            threading.Thread(target=self.stt.warmup, daemon=True, name="veil-wake-stt-warmup").start()

    def _on_dictation_text_ready(self, text: str) -> None:
        clean = (text or "").strip()
        if not clean:
            return
        self.dashboard.append_chat_dictation(clean)
        srv = getattr(self, "local_server", None)
        if srv is not None and srv.is_running:
            srv.broadcast_dictation_text(clean, final=True)

    def _sync_voice_ui(self) -> None:
        if self._dictating:
            st = "dictating"
        elif self.pty_voice.is_live or (self.mic is not None and self.mic.is_running and not self._wake_standby):
            st = self._voice_state if self._voice_state in {"listening", "speaking", "connecting"} else "listening"
        elif self._voice_state == "connecting":
            st = "connecting"
        else:
            st = "idle"
        self._voice_state = st
        sound_on = bool(self.config.sound_enabled)
        self.bar.set_tts_state(sound_on)
        self.bar.set_subtitles_enabled(bool(self.config.show_subtitles or not sound_on))
        self.bar.set_voice_state(st)
        self.dashboard.set_voice_state(st in {"connecting", "listening", "speaking"}, sound_on)
        self.dashboard.set_chat_dictation_state(st == "dictating")
        self._broadcast_local_state()

    def toggle_dictate(self) -> None:
        """Dedicated Dictate mode: lazy Whisper STT inserts text straight into the composer (no voice call)."""
        if self._dictating:
            self._dictating = False
            if self.mic is not None and self.mic.is_running:
                self.mic.stop()
            self._set_voice_state("idle")
            self.bar.show_reply("Dictation stopped.")
            return

        if self.pty_voice.is_live:
            threading.Thread(target=self._stop_live_voice_and_rearm, daemon=True, name="veil-voice-stop").start()
        self._stop_wake_standby()

        ok, msg = self._ensure_one_way_mic()
        if not ok or self.mic is None:
            self.bar.show_reply(msg or "Could not start dictation microphone.")
            self._set_voice_state("idle")
            return
        self._dictating = True
        self.mic.start()
        self._set_voice_state("dictating")
        self.bar.show_reply("Dictating into composer…")

    def toggle_sound(self) -> None:
        """Toggle Sound ON (two-way live voice) vs OFF (one-way 1s-silence auto-submit subtitles only)."""
        self.config.sound_enabled = not bool(self.config.sound_enabled)
        self.config.one_way_subtitles = not self.config.sound_enabled
        self.config.save()
        if not self.config.sound_enabled and self.pty_voice.is_live:
            self.bar.set_mic_active(False)
            self.bar.set_listening(False)
            threading.Thread(target=self._stop_live_voice_and_rearm, daemon=True, name="veil-voice-stop").start()
        elif self.config.sound_enabled and self.mic is not None and self.mic.is_running:
            self.mic.stop()
            self.bar.set_mic_active(False)
            self.bar.set_listening(False)
            self.bar.clear_subtitle()
        self._sync_voice_ui()
        self.bar.show_reply(
            "Sound ON (Two-Way Live Voice)." if self.config.sound_enabled else "Sound OFF (One-Way Subtitles Only)."
        )

    def _ensure_one_way_mic(self) -> tuple[bool, str]:
        """Lazy-load local Silero VAD + faster-whisper for Mic ON + Sound OFF (zero startup imports, zero TTS)."""
        stt_ok, stt_msg = self._check_stt_available()
        if not stt_ok:
            return False, stt_msg
        if self.stt is None:
            import importlib.util
            from ..voice.stt import SpeechToText

            eff_engine = (self.config.stt_engine or "faster-whisper").strip().lower()
            if eff_engine == "faster-whisper" and importlib.util.find_spec("faster_whisper") is None:
                eff_engine = "openai" if self.config.resolve_api_key("openai") else "gemini"
            self.stt = SpeechToText(
                engine=eff_engine,
                model_size=self.config.whisper_model,
                device=self.config.whisper_device,
                api_key=self.config.resolve_api_key(eff_engine),
                agent_name=self.config.effective_wake_word,
                custom_vocabulary=self.config.custom_vocabulary,
            )
        else:
            self.stt.agent_name = self.config.effective_wake_word
            self.stt.custom_vocabulary = self.config.custom_vocabulary
        if self.mic is None:
            from ..voice.audio import MicRecorder

            self.mic = MicRecorder(
                on_utterance=lambda data: self._safe_emit(self.bridge.utterance_ready, data),
                on_level=lambda lvl: self._safe_emit(self.bridge.audio_level, lvl),
                on_error=lambda err: self._safe_emit(self.bridge.mic_error, err),
                rms_threshold=self.config.vad_rms_threshold,
                silence_ms=int(self.config.vad_silence_ms or 1000),
                use_silero=(self.config.vad_engine == "silero"),
            )
        else:
            self.mic.set_vad_options(silence_ms=int(self.config.vad_silence_ms or 1000))
        return True, ""

    def _on_pty_transcript(self, role: str, text: str) -> None:
        from ..connectors.pty_voice import _is_greeting_fragment, _is_partial_or_internal_prompt

        clean = (text or "").strip()
        if not clean:
            return
        if role == "user" and (_is_partial_or_internal_prompt(clean) or _is_greeting_fragment(clean)):
            return
        if role == "assistant" and _is_greeting_fragment(clean):
            return
        if (role, clean) == self._last_pty_msg:
            return
        self._last_pty_msg = (role, clean)
        if not self.router.active_conversation_id:
            self.router.active_conversation_id = self.router.conversations.create_conversation(
                provider=self.config.provider,
                title="",
                workspace_path=self.config.workspace_dir,
                model=self.config.model,
                effort=self.config.thinking_effort,
                permission_mode=self.config.permission_mode,
            )
        if role == "assistant":
            self.router.conversations.upsert_assistant_turn(
                self.router.active_conversation_id,
                clean,
                provider=self.config.provider,
                model=self.config.model,
                redact=self.config.redact_pii_in_history,
            )
            if self.router.history and self.router.history[-1].get("role") == "assistant":
                prev_norm = " ".join(str(self.router.history[-1].get("content") or "").split())
                new_norm = " ".join(clean.split())
                if new_norm.startswith(prev_norm) or prev_norm.startswith(new_norm):
                    self.router.history[-1]["content"] = clean if len(new_norm) >= len(prev_norm) else self.router.history[-1]["content"]
                else:
                    self.router.history.append({"role": role, "content": clean})
            else:
                self.router.history.append({"role": role, "content": clean})
        else:
            self.router.conversations.append_turn(
                self.router.active_conversation_id,
                role,
                clean,
                provider=self.config.provider,
                model=self.config.model,
                redact=self.config.redact_pii_in_history,
            )
            self.router.history.append({"role": role, "content": clean})
        if role == "assistant" and (self.config.show_subtitles or self.config.one_way_subtitles):
            self.bar.show_subtitle(clean, speaking=not self.config.one_way_subtitles)
        if self.config.listen_meeting_audio or self.meet_win.isVisible():
            if role == "user":
                self._last_meet_prompt = f"[USER] {clean}"
                self.meet_win.set_heard(self._last_meet_prompt)
                self.meet_win.set_status("Answering…", True)
            elif role == "assistant":
                self.meet_win.show_answer(self._last_meet_prompt or "[VOICE]", clean)
        self._sync_workspace_ui()

    def _on_models_loaded(self, models) -> None:
        self._discovered_models = list(models or [])
        self.dashboard.set_discovered_models(self._discovered_models)
        self.bar.set_discovered_models(self._discovered_models)
        if hasattr(self, "settings_win"):
            self.settings_win.set_discovered_models(self._discovered_models)
        self._broadcast_local_state()

    def open_dashboard(self) -> None:
        self.dashboard.show()
        self.dashboard.raise_()
        self.dashboard.activateWindow()
        if not self._discovered_models:
            self._refresh_workspace_models()

    show_dashboard = open_dashboard

    def _open_new_chat_workspace(self) -> None:
        """Double-clicking the companion orb opens/focuses Workspace on a fresh New Chat."""
        self._on_new_task()
        self.open_dashboard()
        self.dashboard.focus_composer()

    def _on_turn_event(self, evt: Any) -> None:
        if not isinstance(evt, dict):
            return
        event_name = str(evt.get("event") or "")
        if event_name == "turn_start" and evt.get("provider"):
            self._finish_tts_stream()
            self._tts_stream_started = False
        elif event_name == "text_delta" and self._should_stream_tts():
            text = str(evt.get("text") or "")
            if text:
                if self._tts_stream_queue is None:
                    stream_queue: queue.Queue[str | None] = queue.Queue()
                    self._tts_stream_queue = stream_queue

                    def _chunks():
                        while True:
                            chunk = stream_queue.get()
                            if chunk is None:
                                return
                            yield chunk

                    self.tts.speak_stream(_chunks())
                    self._tts_stream_started = True
                self._tts_stream_queue.put(text)
        elif event_name == "turn_done":
            self._finish_tts_stream()
        self.dashboard.on_turn_event(evt)
        if getattr(self, "local_server", None) is not None and self.local_server.is_running:
            self.local_server.broadcast_turn_event(evt)
        if evt.get("event") == "turn_start" and (self.config.listen_meeting_audio or self.meet_win.isVisible()):
            ut = str(evt.get("user_text") or "").strip()
            if ut:
                self._last_meet_prompt = ut if ut.startswith("[") else f"[USER] {ut}"
                self.meet_win.set_heard(self._last_meet_prompt)
                self.meet_win.set_status("Answering…", True)
        if evt.get("event") == "turn_done":
            if self.config.listen_meeting_audio or self.meet_win.isVisible():
                ft = str(evt.get("full_text") or "").strip()
                if ft:
                    self.meet_win.show_answer(self._last_meet_prompt or "[VOICE]", ft)
            self.dashboard.set_threads(
                self.router.conversations.list_conversations(),
                self.router.active_conversation_id,
            )
            self._broadcast_local_state()

    def _should_stream_tts(self) -> bool:
        return bool(
            self.tts is not None
            and self.config.sound_enabled
            and not self.config.one_way_subtitles
            and not self.config.listen_meeting_audio
            and (self._local_live_active or (self.config.local_voice_enabled and self.config.tts_enabled))
        )

    def _finish_tts_stream(self) -> None:
        stream_queue = self._tts_stream_queue
        self._tts_stream_queue = None
        if stream_queue is not None:
            stream_queue.put(None)

    def _get_voice_install_payload(self) -> dict[str, Any]:
        try:
            from ..voice.model_pack import local_voice_install_status

            profiles = local_voice_install_status()
        except Exception:
            profiles = {}
        return {
            "installing": bool(self._voice_install_busy),
            "status": str(self._voice_install_status or ""),
            "profiles": profiles,
        }

    def _start_voice_profile_install(self, profile_id: str) -> None:
        if self._voice_install_busy:
            return
        self._voice_install_busy = True
        self._voice_install_status = f"Preparing {profile_id}…"
        self._broadcast_local_state()

        def _bg():
            try:
                from ..voice.model_pack import install_voice_profile

                def _prog(msg: str) -> None:
                    self._voice_install_status = str(msg or "")
                    self._broadcast_local_state()

                spec = install_voice_profile(profile_id, progress_cb=_prog)
                self.config.stt_engine = str(spec.get("stt_engine") or self.config.stt_engine)
                self.config.whisper_model = str(spec.get("whisper_model") or self.config.whisper_model)
                self.config.whisper_device = str(spec.get("whisper_device") or self.config.whisper_device)
                self.config.tts_engine = str(spec.get("tts_engine") or self.config.tts_engine)
                self.config.local_voice_enabled = True
                self.config.save()
                self.stt = None
                self.tts = None
                self.mic = None
                self._ensure_local_voice()
                self._voice_install_status = f"Installed {spec.get('label', profile_id)}."
            except Exception as exc:
                self._voice_install_status = f"Install failed: {exc}"
            finally:
                self._voice_install_busy = False
                self._broadcast_local_state()

        threading.Thread(target=_bg, daemon=True, name="veil-voice-install").start()

    def _refresh_workspace_models(self, force_refresh: bool = False) -> None:
        def _bg():
            try:
                if force_refresh:
                    from ..connectors.model_catalog import invalidate_catalog_cache

                    invalidate_catalog_cache()
                models = self.router.discover_available_models(force_refresh=force_refresh)
                self._safe_emit(self.bridge.models_loaded, models)
            except Exception:
                pass

        threading.Thread(target=_bg, daemon=True).start()

    def toggle_voice(self, *, wake_message: str = "", from_wake: bool = False) -> None:
        """Unified live voice controller shared by companion single-click & Workspace Mic toggle."""
        if self._dictating:
            self._dictating = False
            if self.mic is not None and self.mic.is_running:
                self.mic.stop()
        if self.pty_voice.is_live or self.pty_voice._connecting or self._voice_state == "connecting":
            self._set_voice_state("idle")
            self.bar.clear_subtitle()
            if self.tts is not None:
                try:
                    self.tts.stop(notify=False)
                except Exception:
                    pass
            if self.mic is not None and self.mic.is_running:
                try:
                    self.mic.stop()
                except Exception:
                    pass
            threading.Thread(target=self._stop_live_voice_and_rearm, daemon=True, name="veil-voice-stop").start()
            return
        # If voice_state was stale ("listening"/"speaking") while PTY is dead, fall through and start fresh!
        if self._wake_standby:
            self._stop_wake_standby()
        elif not from_wake and (self._local_live_active or (self.mic is not None and self.mic.is_running)):
            self._local_live_active = False
            if self.mic is not None and self.mic.is_running:
                self.mic.stop()
            if self.tts is not None:
                try:
                    self.tts.stop(notify=False)
                except Exception:
                    pass
            self._tts_speaking = False
            self.bar.clear_subtitle()
            self._set_voice_state("idle")
            if self.config.wake_word_enabled:
                self._sync_wake_standby()
            return

        # Mic ON + Sound OFF -> One-Way Voice (local VAD + STT, 1.0s silence auto-submit, subtitles only, zero TTS)
        if not self.config.sound_enabled:
            self._local_live_active = False
            ok, msg = self._ensure_one_way_mic()
            if not ok or self.mic is None:
                self.bar.show_reply(msg or "Could not start local microphone.")
                self._set_voice_state("idle")
                return
            self.mic.start()
            self.bar.set_subtitles_enabled(True)
            self._set_voice_state("listening")
            self.bar.show_subtitle("Listening… (auto-submits after 1s silence)", speaking=False, auto_hide_ms=3000)
            return

        # Mic ON + Sound ON -> Two-Way Live Voice
        # Default (`local_voice_enabled=True`): runs Veil's local voice pipeline uniformly for ALL models!
        try:
            prov_id = self.router.select_provider().id
        except Exception:
            prov_id = self.config.provider
        mode, notice = route_voice_backend(prov_id, self.config.voice_backend, self.config.local_voice_enabled)
        out_dev = (self.config.tts_output_device or "auto").strip()
        if (
            mode == "cli_native"
            and out_dev.lower() not in {"", "auto"}
            and (self.config.voice_backend or "auto").strip().lower() == "auto"
            and self.config.local_voice_enabled
        ):
            # Route spoken CLI replies through Veil TTS when a non-default headphone/earphone output device is pinned
            mode = "veil_local"
            notice = f"Routing CLI voice output to {out_dev}."

        if mode == "cli_native":
            pid, argv = self.router.build_voice_cli_argv()
            if argv:
                self._local_live_active = False
                self._set_voice_state("connecting")
                self.bar.show_reply("Connecting native live voice…")

                def _start_conpty():
                    res = self.pty_voice.start_live_voice(
                        pid,
                        argv,
                        cwd=self.config.workspace_dir,
                        user_name=self.config.resolve_preferred_address(),
                        voice=self.config.cli_voice,
                        wake_message=wake_message,
                    )
                    if not res.get("ok"):
                        err_txt = str(res.get("error") or "Live voice failed")
                        self._safe_emit(self.bridge.voice_state_changed, "idle")
                        self._safe_emit(
                            self.bridge.status_text,
                            f"{err_txt}. Enable 'Local Voice for All Models' in Settings for live voice on {pid}.",
                        )

                threading.Thread(target=_start_conpty, daemon=True, name="veil-voice-start").start()
                return
            self._set_voice_state("idle")
            self.bar.show_reply("Native CLI voice unavailable. Turn ON 'Local Voice for All Models' in Settings.")
            return

        if mode == "veil_local":
            self._local_live_active = True
            self.config.tts_enabled = True
            if self._ensure_local_voice() and self.mic is not None:
                self._sync_tts_config()
                self.mic.start()
                self._set_voice_state("listening")
                v_label = "Ava (Female)" if self.config.tts_preset == "female" else ("Jarvis (Male)" if self.config.tts_preset == "jarvis" else "Andrew (Male)")
                self.bar.show_reply(f"Live Voice ON · {v_label} · {prov_id}. Click Mic or /voice to stop.")
            else:
                self._local_live_active = False
                self._set_voice_state("idle")
            return

        self._set_voice_state("idle")
        self.bar.show_reply(notice)

    toggle_live_voice = toggle_voice

    def _check_stt_available(self) -> tuple[bool, str]:
        """Check whether either local faster-whisper (with cached/downloadable models) or cloud STT key is available."""
        import importlib.util

        eng = (self.config.stt_engine or "faster-whisper").strip().lower()
        if eng in {"openai", "gemini"} and self.config.resolve_api_key(eng):
            return True, ""
        if importlib.util.find_spec("faster_whisper") is not None:
            return True, ""
        for cloud in ("openai", "gemini"):
            if self.config.resolve_api_key(cloud):
                return True, ""
        return (
            False,
            "No STT engine available. Install faster-whisper (pip install faster-whisper) or add an OpenAI/Gemini API key in Settings.",
        )

    def _ensure_meet_audio(self) -> str:
        """Lazily initialize WASAPI LoopbackRecorder + on-demand STT for Meet Mode (decoupled from local_voice_enabled)."""
        from ..voice.audio import LoopbackRecorder

        if self.loopback is None:
            self.loopback = LoopbackRecorder(
                on_utterance=lambda data: self._safe_emit(self.bridge.meeting_utterance_ready, data),
                on_error=lambda err: self._safe_emit(self.bridge.meet_stt_notice, err),
                on_level=lambda lvl: self._safe_emit(
                    self.bridge.meet_audio_level,
                    lvl,
                    self.loopback.device_name if self.loopback is not None else "",
                ),
                on_device_changed=lambda dev: self._safe_emit(self.bridge.meet_audio_level, 0.0, dev),
                device_name=self.config.meet_audio_device,
            )
        else:
            if self.loopback.preferred_device != (self.config.meet_audio_device or "auto"):
                self.loopback.set_device(self.config.meet_audio_device)

        stt_ok, stt_msg = self._check_stt_available()
        if stt_ok and self.stt is None:
            import importlib.util
            from ..voice.stt import SpeechToText

            eff_engine = (self.config.stt_engine or "faster-whisper").strip().lower()
            if eff_engine == "faster-whisper" and importlib.util.find_spec("faster_whisper") is None:
                eff_engine = "openai" if self.config.resolve_api_key("openai") else "gemini"
            self.stt = SpeechToText(
                engine=eff_engine,
                model_size=self.config.whisper_model,
                device=self.config.whisper_device,
                api_key=self.config.resolve_api_key(eff_engine),
                agent_name=self.config.effective_wake_word,
                custom_vocabulary=self.config.custom_vocabulary,
            )
            if eff_engine == "faster-whisper":
                threading.Thread(target=self.stt.warmup, daemon=True, name="veil-meet-stt-warmup").start()
        return "" if stt_ok else stt_msg

    def _on_meet_audio_device_changed(self, device_name: str) -> None:
        clean = (device_name or "auto").strip() or "auto"
        self.config.meet_audio_device = clean
        self.config.save()
        if self.loopback is not None:
            self.loopback.set_device(clean)

    def _start_meet_mode(self) -> None:
        from ..voice.audio import list_loopback_devices

        devs = list_loopback_devices()
        self._meet_audio_devices = [str(d.get("name") or "") for d in devs if isinstance(d, dict) and d.get("name")]
        self.meet_win.set_display_access(self.config.display_access_enabled)
        self.meet_win.set_audio_devices(devs, self.config.meet_audio_device)
        self.meet_win.set_audio_toggles(not self._meet_mic_muted, not self._meet_speaker_paused, self._interval_recording)
        stt_notice = self._ensure_meet_audio()
        self.meet_win.set_stt_notice(stt_notice)
        self.meet_win.show()
        self.meet_win.raise_()
        if self.loopback is not None:
            self.loopback.start()
            self.loopback.set_paused(self._meet_speaker_paused)
        threading.Thread(target=self.router.send_meet_context, args=(True,), daemon=True).start()

    def _sync_meet_toggles_ui(self) -> None:
        self.meet_win.set_audio_toggles(
            not self._meet_mic_muted,
            not self._meet_speaker_paused,
            self._interval_recording,
            self._meet_tts_enabled,
        )

    def _toggle_meet_tts(self) -> None:
        self._meet_tts_enabled = not self._meet_tts_enabled
        if not self._meet_tts_enabled and self.tts is not None:
            try:
                self.tts.stop(notify=False)
            except Exception:
                pass
        self._sync_meet_toggles_ui()

    def _speak_meet_reply(self, text: str) -> None:
        if not self._meet_tts_enabled or not (text or "").strip():
            return
        if self._ensure_local_voice() and self.tts is not None:
            self._sync_tts_config()
            self.tts.speak(text)

    def _toggle_meet_mic(self) -> None:
        """Toggle Microphone input independently (works even while Live Mode is active)."""
        self._meet_mic_muted = not self._meet_mic_muted
        if self.mic is not None:
            self.mic.set_paused(self._meet_mic_muted)
        if self.pty_voice.is_live:
            # F6 mutes/unmutes microphone in agy live voice
            self.pty_voice._write("\x1b[17~")
        self._sync_meet_toggles_ui()
        self.bar.show_reply("Meet Mic Muted." if self._meet_mic_muted else "Meet Mic ON.")

    def _toggle_meet_speaker(self) -> None:
        """Toggle Meeting Speaker loopback capture independently."""
        self._meet_speaker_paused = not self._meet_speaker_paused
        if self.loopback is not None:
            self.loopback.set_paused(self._meet_speaker_paused)
        self._sync_meet_toggles_ui()
        self.bar.show_reply("Meet Speaker Audio OFF." if self._meet_speaker_paused else "Meet Speaker Audio ON.")

    def _toggle_interval_record(self) -> None:
        """Record an interval of Mic + Meet Speaker audio and dispatch to Gemini/active session."""
        if not self._interval_recording:
            self._ensure_meet_audio()
            if not self._meet_mic_muted:
                ok_mic, _ = self._ensure_one_way_mic()
                if ok_mic and self.mic is not None:
                    if not self.mic.is_running:
                        self.mic.start()
                    self.mic.set_paused(False)
                    self.mic.start_interval_capture()
            if not self._meet_speaker_paused and self.loopback is not None:
                if not self.loopback.is_running:
                    self.loopback.start()
                self.loopback.set_paused(False)
                self.loopback.start_interval_capture()
            self._interval_recording = True
            self._sync_meet_toggles_ui()
            self.bridge.meet_status.emit("Recording Interval…", True)
            return

        self._interval_recording = False
        mic_wav = self.mic.stop_interval_capture() if self.mic is not None else b""
        spk_wav = self.loopback.stop_interval_capture() if self.loopback is not None else b""
        self._sync_meet_toggles_ui()
        if not mic_wav and not spk_wav:
            self.bridge.meet_status.emit("Listening Audio", False)
            return
        self.bridge.meet_status.emit("Sending to Gemini…", True)

        def _bg():
            try:
                parts: list[str] = []
                if spk_wav:
                    txt = self._audio_to_prompt_part(spk_wav, "INTERVIEWER / MEETING")
                    if txt:
                        parts.append(txt)
                if mic_wav:
                    txt = self._audio_to_prompt_part(mic_wav, "USER")
                    if txt:
                        parts.append(txt)
                combined = "\n".join(parts).strip()
                if not combined:
                    self._safe_emit(self.bridge.meet_status, "Listening Audio", False)
                    return
                self._safe_emit(self.bridge.meet_heard, combined)
                res = self.router.run_command(combined, source="Meet")
                self._safe_emit(self.bridge.meet_answer_ready, combined, res.reply)
                self._speak_meet_reply(res.reply)
            except Exception as exc:
                self._safe_emit(self.bridge.meet_stt_notice, f"Interval error: {exc}")
                self._safe_emit(self.bridge.meet_status, "Listening Audio", False)

        threading.Thread(target=_bg, daemon=True, name="veil-interval-send").start()

    def _snap_and_solve(self) -> None:
        """Silent 1-click stealth screenshot -> LLM analyze/solve (works even when all other modes are OFF)."""
        if self._busy or self._meet_answering:
            return
        use_meet = bool(self.config.listen_meeting_audio or self.meet_win.isVisible())
        if use_meet:
            self.bridge.meet_status.emit("Analyzing screen…", True)

        def _bg():
            import tempfile
            from pathlib import Path

            snap_path = Path(tempfile.gettempdir()) / f"veil_snap_{int(time.time() * 1000)}.jpg"
            try:
                shot = self.router.screen.capture(
                    monitor_index=int(self.config.target_monitor or 1),
                    jpeg_quality=88,
                )
                snap_path.write_bytes(shot.jpeg_bytes)

                # If Gemini REST API key is configured, send image inline directly with zero tool round-trip
                gem_key = self.config.resolve_api_key("gemini")
                prov_low = (self.config.provider or "antigravity").strip().lower()
                if gem_key and prov_low == "gemini":
                    import base64
                    import httpx

                    b64 = base64.b64encode(shot.jpeg_bytes).decode("ascii")
                    payload = {
                        "contents": [
                            {
                                "parts": [
                                    {
                                        "text": (
                                            "Analyze this screenshot silently. If there is a question, coding problem, "
                                            "MCQ, or error, solve it directly and concisely with the final answer and "
                                            "clean formatted code if applicable."
                                        )
                                    },
                                    {"inline_data": {"mime_type": "image/jpeg", "data": b64}},
                                ]
                            }
                        ]
                    }
                    with httpx.Client(timeout=30.0) as client:
                        resp = client.post(
                            "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent",
                            headers={"x-goog-api-key": gem_key},
                            json=payload,
                        )
                        resp.raise_for_status()
                        data = resp.json()
                        cands = data.get("candidates") or []
                        reply = (
                            "".join(p.get("text", "") for p in cands[0].get("content", {}).get("parts", [])).strip()
                            if cands
                            else ""
                        )
                        if use_meet and reply:
                            self._safe_emit(self.bridge.meet_answer_ready, "[Screen Snap]", reply)
                            self._speak_meet_reply(reply)
                        return

                prompt = (
                    f"[Screen Snap] Silently inspect the screenshot at {snap_path} using read_file. "
                    "Analyze what is on screen. If there is a question, coding problem, MCQ, or error, "
                    "solve it clearly and concisely with the final answer and properly formatted code."
                )
                if use_meet:
                    self._meet_answering = True
                    try:
                        res = self.router.run_command(prompt, source="Meet")
                        self._safe_emit(self.bridge.meet_answer_ready, "[Screen Snap]", res.reply)
                        self._speak_meet_reply(res.reply)
                    finally:
                        self._meet_answering = False
                else:
                    self.router.run_command(prompt, source="Workspace")
            except Exception as exc:
                if use_meet:
                    self._safe_emit(self.bridge.meet_stt_notice, f"Snap error: {exc}")
                    self._safe_emit(self.bridge.meet_status, "Listening Audio", False)
            finally:
                try:
                    snap_path.unlink(missing_ok=True)
                except OSError:
                    pass

        threading.Thread(target=_bg, daemon=True, name="veil-snap-solve").start()

    def _audio_to_prompt_part(self, wav_bytes: bytes, speaker_tag: str) -> str:
        """Route audio directly to Gemini (inline API or agy read_file on WAV), with zero middle Whisper for Gemini."""
        gem_key = self.config.resolve_api_key("gemini")
        if gem_key:
            try:
                import base64
                import httpx

                b64 = base64.b64encode(wav_bytes).decode("ascii")
                payload = {
                    "contents": [
                        {
                            "parts": [
                                {"text": "Transcribe verbatim (may be English, Hindi, or Hinglish). Return only the transcript."},
                                {"inline_data": {"mime_type": "audio/wav", "data": b64}},
                            ]
                        }
                    ]
                }
                with httpx.Client(timeout=20.0) as client:
                    resp = client.post(
                        "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent",
                        headers={"x-goog-api-key": gem_key},
                        json=payload,
                    )
                    resp.raise_for_status()
                    data = resp.json()
                    cands = data.get("candidates") or []
                    if cands:
                        txt = "".join(p.get("text", "") for p in cands[0].get("content", {}).get("parts", [])).strip()
                        if txt:
                            return f"[{speaker_tag}] {txt}"
            except Exception:
                pass

        # Save raw WAV so Antigravity CLI (Gemini) listens to it directly via read_file (zero middle Whisper)
        import tempfile
        from pathlib import Path

        clip_path = Path(tempfile.gettempdir()) / f"veil_meet_{speaker_tag.split()[0].lower()}_{int(time.time() * 1000)}.wav"
        try:
            clip_path.write_bytes(wav_bytes)
        except OSError:
            clip_path = None

        prov_low = (self.config.provider or "antigravity").strip().lower()
        if clip_path is not None and prov_low in {"antigravity", "auto", "gemini"}:
            return (
                f"[{speaker_tag}] Listen directly to the audio clip at {clip_path} using read_file "
                "(may be English, Hindi, or Hinglish) and answer the question concisely."
            )

        transcript = ""
        if self.stt is not None:
            try:
                transcript = self.stt.transcribe(
                    wav_bytes,
                    language=None,
                    initial_prompt="Mock interview in English, Hindi, or Hinglish.",
                )
            except Exception:
                transcript = ""
        if transcript:
            return f"[{speaker_tag}] {transcript}"
        if clip_path is not None:
            return f"[{speaker_tag}] Listen to the audio clip at {clip_path} using read_file and answer concisely."
        return ""

    def toggle_meeting_audio(self) -> None:
        """Toggle Meet Mode (mock interviews only): routes exclusively to stealth Meet HUD, never speakers."""
        self.config.listen_meeting_audio = not self.config.listen_meeting_audio
        self.config.save()
        if self.config.listen_meeting_audio:
            self._stop_wake_standby()
            self._start_meet_mode()
            self.bar.show_reply("Meet Mode ON (stealth HUD active).")
        else:
            if self.loopback is not None and self.loopback.is_running:
                self.loopback.stop()
            self.meet_win.hide()
            threading.Thread(target=self.router.send_meet_context, args=(False,), daemon=True).start()
            self.bar.show_reply("Meet Mode OFF.")
            self._sync_wake_standby()
        self._broadcast_local_state()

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
                self._speak_meet_reply(res.reply)
            except Exception as exc:
                self._safe_emit(self.bridge.meet_answer_ready, f"[USER] {q}", f"Error: {exc}")
            finally:
                self._meet_answering = False

        threading.Thread(target=_bg, daemon=True).start()

    def _on_meeting_utterance_ready(self, wav_bytes: bytes) -> None:
        if self._meeting_transcribing:
            return
        self._meeting_transcribing = True

        def _bg():
            try:
                tagged = self._audio_to_prompt_part(wav_bytes, "INTERVIEWER / MEETING")
                if tagged:
                    self._safe_emit(self.bridge.meet_heard, tagged)
                    if self.config.listen_meeting_audio and not self._meet_answering:
                        self._meet_answering = True
                        self._safe_emit(self.bridge.meet_status, "Answering…", True)
                        try:
                            res = self.router.run_command(tagged, source="Meet")
                            self._safe_emit(self.bridge.meet_answer_ready, tagged, res.reply)
                            self._speak_meet_reply(res.reply)
                        finally:
                            self._meet_answering = False
            except Exception as exc:
                self._safe_emit(self.bridge.meet_stt_notice, f"Transcription error: {exc}")
            finally:
                self._meeting_transcribing = False

        threading.Thread(target=_bg, daemon=True).start()

    def _on_utterance_ready(self, wav_bytes: bytes) -> None:
        if self._wake_training:
            target = self.config.effective_wake_word
            self._wake_training_samples.append(wav_bytes)
            idx = len(self._wake_training_samples)
            if idx < self._wake_target_samples:
                self._wake_training_status = (
                    f"Sample {idx + 1}/{self._wake_target_samples} — say 'Hey {target}' again…"
                )
                self._safe_emit(self.bridge.status_text, self._wake_training_status)
                self._broadcast_local_state()
                return
            if self.mic is not None and self.mic.is_running:
                self.mic.stop()
            samples = list(self._wake_training_samples)
            self._wake_training = False
            self._wake_training_samples = []
            self._wake_training_transcripts = []
            self._wake_training_status = f"Processing {len(samples)} samples for '{target}'…"
            self._safe_emit(self.bridge.status_text, self._wake_training_status)
            self._broadcast_local_state()

            def _enroll_bg() -> None:
                transcripts: list[str] = []
                if self.stt is not None:
                    for sample in samples:
                        try:
                            heard = (self.stt.transcribe(sample) or "").strip()
                            if heard:
                                transcripts.append(heard)
                        except Exception:
                            pass
                res = self._get_wake_store().enroll_samples(target, samples, transcripts)
                n = int(res.get("samples") or 0)
                self._wake_training_status = (
                    f"Trained {n} audio sample{'s' if n != 1 else ''} for '{target}'."
                    if n > 0
                    else f"Could not extract voiceprint for '{target}' — try speaking closer to the mic."
                )
                self._safe_emit(self.bridge.status_text, self._wake_training_status)
                self._safe_emit(self.bridge.local_ws_ui_action, "sync_wake", {})
                self._broadcast_local_state()

            threading.Thread(target=_enroll_bg, daemon=True, name="veil-wake-enroll").start()
            return
        if self.stt is None:
            return
        was_dictating = self._dictating
        was_wake_standby = self._wake_standby and not was_dictating
        if was_dictating:
            self._dictating = False
            if self.mic is not None and self.mic.is_running:
                self.mic.stop()
            self._set_voice_state("idle")
        elif was_wake_standby:
            if self._wake_checking or self._busy or self._voice_state != "idle":
                return
            self._wake_checking = True
        elif self._busy or self._tts_speaking:
            return
        elif not self.config.sound_enabled and not self._local_live_active and self.mic is not None and self.mic.is_running:
            self.mic.stop()
            self._set_voice_state("idle")

        def _bg():
            try:
                if was_wake_standby:
                    from ..voice.wake import match_wake_word

                    target = self.config.effective_wake_word
                    store = self._get_wake_store()
                    st = store.status(target)
                    audio_hit = bool(st.get("trained")) and store.matches_audio(target, wav_bytes)
                    transcript = (self.stt.transcribe(wav_bytes) or "").strip() if not audio_hit else ""
                    if audio_hit:
                        self._safe_emit(
                            self.bridge.local_ws_ui_action,
                            "wake_triggered",
                            {"command": ""},
                        )
                        return
                    if not transcript:
                        return
                    extra_aliases = list(self.config.wake_word_aliases) + list(st.get("aliases") or [])
                    match = match_wake_word(
                        transcript,
                        wake_word=target,
                        enabled=True,
                        extra_aliases=extra_aliases,
                    )
                    if match.matched:
                        self._safe_emit(
                            self.bridge.local_ws_ui_action,
                            "wake_triggered",
                            {"command": match.command},
                        )
                    return
                transcript = (self.stt.transcribe(wav_bytes) or "").strip()
                if not transcript:
                    return
                if was_dictating:
                    self._safe_emit(self.bridge.dictation_text_ready, transcript)
                    return
                if self.config.listen_meeting_audio:
                    self._safe_emit(self.bridge.local_ws_ui_action, "meet_question", {"text": transcript})
                else:
                    self._safe_emit(self.bridge.local_ws_ui_action, "send_message", {"text": transcript})
            except Exception as exc:
                self._safe_emit(self.bridge.status_text, f"STT error: {exc}")
            finally:
                if was_wake_standby:
                    self._wake_checking = False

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
            if not self.config.sound_enabled or self.config.one_way_subtitles:
                self.bar.set_subtitles_enabled(True)
                self.bar.show_subtitle(result.reply, speaking=False, auto_hide_ms=9000)
            else:
                should_speak = bool(
                    (self._local_live_active or (self.config.local_voice_enabled and self.config.tts_enabled))
                    and self.tts is not None
                    and not self.config.listen_meeting_audio
                )
                if self.config.show_subtitles or self._local_live_active:
                    self.bar.show_subtitle(
                        result.reply,
                        speaking=should_speak,
                        auto_hide_ms=9000,
                    )
                streamed_tts = self._tts_stream_started
                self._tts_stream_started = False
                if should_speak and self.tts is not None and not streamed_tts:
                    self.tts.enabled = True
                    self.tts.speak(result.reply)
        elif self._local_live_active and self.mic is not None and self.mic.is_running:
            self._set_voice_state("listening")
        self._sync_workspace_ui()

    def cancel_active_task(self) -> None:
        self.router.cancel_active()
        self.annotate_overlay.clear()
        self.bar.show_reply("Stopping turn…")

    def _on_new_task(self) -> None:
        self.router.cancel_active()
        self.router.reset_session()
        self._sync_workspace_ui()
        self.dashboard.set_thread_messages([], "")
        self.bar.show_reply("Started a new conversation.")

    def _on_clear_conversations(self) -> None:
        self.router.cancel_active()
        self.router.clear_conversations()
        self._sync_workspace_ui()
        self.dashboard.set_thread_messages([], "")
        self.bar.show_reply("Conversation history cleared.")

    def _on_conversation_selected(self, conv_id: str) -> None:
        cid = (conv_id or "").strip()
        if not cid:
            return
        self.router.cancel_active()
        updated = replace(self.config)
        meta = self.router.conversations.get_meta(cid)
        if meta:
            ws = str(meta.get("workspace_path") or meta.get("workspace_dir") or "").strip()
            if ws and ws != updated.workspace_dir:
                updated.workspace_dir = ws
            prov = str(meta.get("provider") or meta.get("active_provider") or "").strip()
            if prov:
                updated.provider = prov
            mod = str(meta.get("model") or "").strip()
            if mod:
                updated.model = mod
            eff = str(meta.get("effort") or "").strip()
            if eff:
                updated.thinking_effort = eff
            pm = str(meta.get("permission_mode") or "").strip()
            if pm:
                updated.permission_mode = normalize_permission_mode(pm)
            self.router.update_config(updated)
            self.config = updated
        self.router.switch_conversation(cid)
        self._sync_workspace_ui()

    def _on_conversation_renamed(self, conv_id: str, new_title: str) -> None:
        if self.router.conversations.rename_conversation(conv_id, new_title):
            self._sync_workspace_ui()

    def _on_conversation_pinned(self, conv_id: str) -> None:
        if self.router.conversations.pin_conversation(conv_id):
            self._sync_workspace_ui()

    def _on_conversation_deleted(self, conv_id: str) -> None:
        was_active = self.router.active_conversation_id == conv_id
        if was_active:
            self.router.cancel_active()
        self.router.delete_conversation(conv_id)
        if was_active:
            remaining = self.router.conversations.list_conversations(limit=1)
            if remaining:
                self._on_conversation_selected(str(remaining[0].get("id") or ""))
            else:
                self._on_new_task()
                return
        self._sync_workspace_ui()

    def _on_browser_control_changed(self, allowed: bool) -> None:
        self.config.allow_internal_browser = bool(allowed)
        self.config.save()

    def _on_browser_pane_changed(self, visible: bool) -> None:
        self._browser_pane_visible = bool(visible)
        self.config.show_browser_pane = bool(visible)
        self.config.save()

    def _on_workspace_model_changed(self, provider: str, model: str) -> None:
        updated = replace(self.config)
        updated.provider = (provider or "auto").strip()
        updated.model = (model or "").strip()
        # Keep effort level strictly synced to the shared model catalog across Companion Bar & Workspace
        match = next(
            (
                m
                for m in (self._discovered_models or [])
                if m.get("provider") == updated.provider
                and (m.get("model") == updated.model or m.get("family") == updated.model)
            ),
            None,
        )
        if match:
            effs = match.get("supported_efforts") or []
            if effs and updated.thinking_effort not in effs:
                updated.thinking_effort = str(effs[0])
        updated.save()
        self.router.update_config(updated)
        self.config = updated
        self._sync_workspace_ui()
        self._sync_pty_voice_config()
        self._push_callveil_state()

    def _on_workspace_effort_changed(self, effort: str) -> None:
        updated = replace(self.config)
        updated.thinking_effort = (effort or "low").strip().lower()
        updated.save()
        self.router.update_config(updated)
        self.config = updated
        self._sync_workspace_ui()
        self._sync_pty_voice_config()

    def _on_workspace_permission_changed(self, mode: str) -> None:
        updated = replace(self.config)
        updated.permission_mode = normalize_permission_mode(mode)
        updated.confirm_risky_actions = updated.permission_mode != "bypass"
        updated.save()
        self.router.update_config(updated)
        self.config = updated
        self._sync_workspace_ui()
        self._sync_pty_voice_config()
        self._push_callveil_state()

    def _on_workspace_style_cycled(self) -> None:
        order = ("obsidian", "paper", "midnight", "contrast")
        cur = self.config.ui_style if self.config.ui_style in order else "obsidian"
        self.config.ui_style = order[(order.index(cur) + 1) % len(order)]
        self.config.save()
        self.dashboard.set_ui_style(self.config.ui_style)

    def _on_install_cli(self, cli_id: str) -> None:
        msg = launch_cli_install_and_login(cli_id)
        self.bar.show_reply(msg)

    def _on_plugins_changed(self) -> None:
        self._broadcast_local_state()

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
        updated = replace(self.config)
        updated.workspace_dir = (ws_dir or "").strip()
        if updated.workspace_dir and updated.workspace_dir not in updated.recent_workspaces:
            updated.recent_workspaces = [updated.workspace_dir, *updated.recent_workspaces][:8]
        updated.save()
        self.router.update_config(updated)
        self.config = updated
        self._sync_workspace_ui()
        self._sync_pty_voice_config()

    def _on_dashboard_resized(self, w: int, h: int) -> None:
        self.config.dashboard_width = max(640, int(w))
        self.config.dashboard_height = max(480, int(h))
        try:
            self.config.save()
        except OSError:
            pass

    def open_settings(self) -> None:
        self.settings_win.set_config_and_statuses(self.config, [])
        if self._discovered_models:
            self.settings_win.set_discovered_models(self._discovered_models)
        else:
            self._refresh_workspace_models(force_refresh=False)
        self.settings_win.show()
        self.settings_win.raise_()

        def _bg():
            from ..win32.screen import ScreenCapture

            statuses = self.router.all_provider_statuses()
            displays = [{"index": d.index, "name": d.name} for d in ScreenCapture.list_displays()]
            self._safe_emit(self.bridge.statuses_loaded, statuses, displays, [])

        threading.Thread(target=_bg, daemon=True).start()

    def _on_statuses_loaded(self, statuses, displays, windows) -> None:
        self.settings_win.update_statuses(statuses, displays, windows)

    def _apply_saved_settings(self, updated: VeilConfig) -> None:
        prev_cv = (
            self.config.callveil_enabled,
            self.config.callveil_url,
            self.config.callveil_device_id,
            self.config.callveil_secret,
        )
        self.config = updated
        self.config.save()
        self.router.update_config(self.config)
        self.bar.set_agent_name(self.config.agent_name)
        self.dashboard.set_agent_name(self.config.agent_name)
        self.dashboard.set_ui_style(self.config.ui_style)
        self.meet_win.set_agent_name(self.config.agent_name)
        self.bar.set_bar_style(self.config.bar_style)
        self.bar.set_subtitles_enabled(bool(self.config.show_subtitles or not self.config.sound_enabled))
        if self.loopback is not None and self.loopback.preferred_device != (self.config.meet_audio_device or "auto"):
            self.loopback.set_device(self.config.meet_audio_device)
        self._sync_display_access_ui()
        self._sync_workspace_ui()
        self._sync_pty_voice_config()
        new_cv = (
            self.config.callveil_enabled,
            self.config.callveil_url,
            self.config.callveil_device_id,
            self.config.callveil_secret,
        )
        if new_cv != prev_cv:
            self.callveil.config = self.config
            self.callveil.reconnect()
        else:
            self._push_callveil_state()
        if self.config.local_voice_enabled:
            self._ensure_local_voice()
        elif self.tts is not None:
            self._sync_tts_config()
        if self.stt is not None:
            self.stt.configure(
                engine=self.config.stt_engine,
                model_size=self.config.whisper_model,
                device=self.config.whisper_device,
                api_key=self.config.resolve_api_key(self.config.stt_engine),
                agent_name=self.config.effective_wake_word,
                custom_vocabulary=self.config.custom_vocabulary,
            )

    def _login_codex_profile(self, data: dict) -> None:
        login_codex_profile(
            codex_home=str(data.get("codex_home") or ""),
            command_override=str(data.get("command") or ""),
        )

    def _test_callveil(self, reason: str = "") -> None:
        threading.Thread(target=self.callveil.ring_phone, args=(reason or "Test alert from Veil.",), daemon=True).start()

    def _ensure_callveil_stt(self) -> bool:
        """Lazily initialize STT for incoming CallVeil phone audio (zero startup overhead)."""
        if self.stt is not None:
            return True
        stt_ok, _ = self._check_stt_available()
        if not stt_ok:
            return False
        import importlib.util
        from ..voice.stt import SpeechToText

        eff_engine = (self.config.stt_engine or "faster-whisper").strip().lower()
        if eff_engine == "faster-whisper" and importlib.util.find_spec("faster_whisper") is None:
            eff_engine = "openai" if self.config.resolve_api_key("openai") else "gemini"
        self.stt = SpeechToText(
            engine=eff_engine,
            model_size=self.config.whisper_model,
            device=self.config.whisper_device,
            api_key=self.config.resolve_api_key(eff_engine),
            agent_name=self.config.effective_wake_word,
            custom_vocabulary=self.config.custom_vocabulary,
        )
        return True

    def _on_callveil_audio(self, raw_audio: bytes, mime: str) -> tuple[str, str, bytes]:
        """Decode phone WebM/Opus audio -> Whisper STT -> warm CLI -> MP3 audio streamed back to phone."""
        wav_bytes = decode_audio_to_wav16k(raw_audio, mime)
        if not wav_bytes or not self._ensure_callveil_stt() or self.stt is None:
            return "", "", b""
        user_text = (self.stt.transcribe(wav_bytes) or "").strip()
        if not user_text:
            return "", "", b""
        res = self.router.run_command(user_text, source="CallVeil")
        reply = (res.reply or "").strip()
        mp3 = synthesize_mp3_bytes(reply, voice=self.config.tts_voice or "en-US-AndrewNeural") if reply else b""
        self._safe_emit(self.bridge.status_text, f"CallVeil: {reply[:80]}" if reply else "CallVeil turn complete.")
        self._safe_emit(self.bridge.callveil_control_action, "sync_ui")
        return user_text, reply, mp3

    def _on_callveil_text(self, text: str) -> tuple[str, bytes]:
        res = self.router.run_command(text, source="CallVeil")
        reply = (res.reply or "").strip()
        mp3 = synthesize_mp3_bytes(reply, voice=self.config.tts_voice or "en-US-AndrewNeural") if reply else b""
        self._safe_emit(self.bridge.status_text, f"CallVeil: {reply[:80]}" if reply else "CallVeil turn complete.")
        self._safe_emit(self.bridge.callveil_control_action, "sync_ui")
        return reply, mp3

    def _push_callveil_state(self) -> None:
        try:
            if getattr(self, "callveil", None) is not None:
                self.callveil.send_pc_state(self._callveil_pc_state())
        except Exception:
            pass

    def _on_callveil_control(self, msg: dict[str, Any]) -> dict[str, Any]:
        action = str(msg.get("action") or "").strip()
        if action in {"cancel_task", "reset_session"}:
            self._safe_emit(self.bridge.callveil_control_action, action)
        ui_dirty = False
        if "exec_mode" in msg or "share_screen" in msg:
            em = str(msg.get("exec_mode") or "").strip().lower()
            if em in {"off", "offline"} or msg.get("share_screen") is False:
                self.config.execution_mode = "off"
                self.router.cancel_active()
            else:
                self.config.execution_mode = normalize_display_mode(em or "hybrid")
            self.config.save()
            ui_dirty = True
        if "permission_mode" in msg:
            self.config.permission_mode = normalize_permission_mode(str(msg.get("permission_mode") or "auto"))
            self.config.confirm_risky_actions = self.config.permission_mode != "bypass"
            self.config.save()
            self.router.update_config(self.config)
            ui_dirty = True
        if "provider" in msg and str(msg.get("provider") or "").strip():
            self.config.provider = str(msg.get("provider") or "auto").strip()
            self.config.save()
            self.router.update_config(self.config)
            ui_dirty = True
        if "model" in msg and isinstance(msg.get("model"), str):
            self.config.model = str(msg.get("model") or "").strip()
            self.config.save()
            self.router.update_config(self.config)
            ui_dirty = True
        if ui_dirty:
            self._safe_emit(self.bridge.callveil_control_action, "sync_ui")
        return self._callveil_pc_state()

    def _handle_callveil_control_on_main_thread(self, action: str) -> None:
        if action == "cancel_task":
            self.cancel_active_task()
        elif action == "reset_session":
            self._on_new_task()
        elif action == "sync_ui":
            self._sync_display_access_ui()
            self._sync_workspace_ui()
            self._sync_pty_voice_config()

    def _callveil_pc_state(self) -> dict[str, Any]:
        return {
            "share_screen": self.config.display_access_enabled,
            "exec_mode": "hybrid" if self.config.display_access_enabled else "off",
            "provider": self.config.provider,
            "model": self.config.model,
            "permission_mode": self.config.permission_mode,
            "busy": self._busy,
        }

    def _start_local_server(self) -> None:
        try:
            port = self.local_server.start()
            if port > 0:
                info_path = default_config_dir() / "local_server.json"
                info_path.parent.mkdir(parents=True, exist_ok=True)
                tmp = info_path.with_suffix(f".{os.getpid()}.tmp")
                tmp.write_text(
                    json.dumps(
                        {
                            "host": self.local_server.host,
                            "port": port,
                            "url": self.local_server.http_url,
                            "ws_url": self.local_server.ws_url,
                        },
                        indent=2,
                    ),
                    encoding="utf-8",
                )
                os.replace(tmp, info_path)
                if self.local_server.has_frontend_dist():
                    self.dashboard.load_frontend_url(self.local_server.http_url)
        except Exception:
            pass

    def _broadcast_local_state(self) -> None:
        srv = getattr(self, "local_server", None)
        if srv is not None and srv.is_running:
            srv.broadcast_state()

    def _get_git_branch(self) -> str:
        ws = (self.config.workspace_dir or "").strip()
        if not ws:
            return ""
        try:
            head = os.path.join(ws, ".git", "HEAD")
            if os.path.isfile(head):
                raw = open(head, encoding="utf-8").read().strip()
                if raw.startswith("ref: refs/heads/"):
                    return raw.removeprefix("ref: refs/heads/").strip()
                return raw[:8]
        except Exception:
            pass
        return ""

    def _build_local_server_state(self) -> dict[str, Any]:
        from dataclasses import asdict
        from ..config import format_cli_command_preview
        from ..win32.screen import ScreenCapture

        active_id = self.router.active_conversation_id
        active_conv = None
        if active_id:
            active_conv = {
                "id": active_id,
                "meta": self.router.conversations.get_meta(active_id),
                "messages": self.router.conversations.read_transcript(active_id),
            }
        try:
            displays = [{"index": d.index, "name": d.name, "is_primary": d.is_primary} for d in ScreenCapture.list_displays()]
        except Exception:
            displays = []

        try:
            from ..voice.stt import list_cached_whisper_models

            cached_whisper = list_cached_whisper_models()
        except Exception:
            cached_whisper = []
        try:
            from ..voice.audio import list_output_devices

            self._output_devices = [str(d.get("name") or "") for d in list_output_devices() if isinstance(d, dict) and d.get("name")]
        except Exception:
            pass

        return {
            "conversations": self.router.conversations.list_conversations(),
            "active_conversation_id": active_id,
            "active_conversation": active_conv,
            "provider": self.config.provider,
            "model": self.config.model,
            "effort": self.config.thinking_effort,
            "permission_mode": self.config.permission_mode,
            "display_mode": "hybrid" if self.config.display_access_enabled else "off",
            "display_access_enabled": self.config.display_access_enabled,
            "stealth": bool(self.config.stealth_capture),
            "agent_name": self.config.agent_name,
            "user_name": self.config.resolve_preferred_address(),
            "workspace_dir": self.config.workspace_dir,
            "recent_workspaces": list(self.config.recent_workspaces or []),
            "git_branch": self._get_git_branch(),
            "busy": bool(self._busy),
            "models": list(self._discovered_models or []),
            "plugins": [asdict(p) for p in self.plugin_store.list_plugins()],
            "browser_pane_visible": bool(self._browser_pane_visible),
            "cli_preview": format_cli_command_preview(
                self.config.provider,
                self.config.model,
                self.config.thinking_effort,
                self.config.permission_mode,
            ),
            "cli_voice_presets": get_cli_voice_presets(self.config.provider),
            "voice_install": self._get_voice_install_payload(),
            "displays": displays,
            "meet_audio_devices": list(self._meet_audio_devices),
            "output_devices": list(self._output_devices),
            "cached_whisper_models": cached_whisper,
            "update_status": self._update_status_text,
            "update_available": self._update_available,
            "version": __version__,
            "settings": {
                "ui_style": self.config.ui_style,
                "bar_style": self.config.bar_style,
                "conversation_steps_mode": self.config.conversation_steps_mode,
                "auto_start_voice": bool(self.config.auto_start_voice),
                "wake_word_enabled": bool(self.config.wake_word_enabled),
                "wake_word": self.config.wake_word,
                "local_voice_enabled": bool(self.config.local_voice_enabled),
                "voice_backend": self.config.voice_backend,
                "tts_enabled": bool(self.config.tts_enabled),
                "tts_engine": self.config.tts_engine,
                "tts_preset": self.config.tts_preset,
                "tts_voice": self.config.tts_voice,
                "kokoro_voice": self.config.kokoro_voice,
                "tts_natural_breathing": bool(self.config.tts_natural_breathing),
                "tts_stream_live": bool(self.config.tts_stream_live),
                "tts_output_device": self.config.tts_output_device,
                "speech_mode": self.config.speech_mode,
                "barge_in_enabled": bool(self.config.barge_in_enabled),
                "vad_engine": self.config.vad_engine,
                "stt_engine": self.config.stt_engine,
                "cli_voice": self.config.cli_voice,
                "show_subtitles": bool(self.config.show_subtitles),
                "sound_enabled": bool(self.config.sound_enabled),
                "vad_silence_ms": int(self.config.vad_silence_ms or 1000),
                "whisper_model": self.config.whisper_model,
                "whisper_device": self.config.whisper_device,
                "meet_audio_device": self.config.meet_audio_device,
                "target_monitor": int(self.config.target_monitor or 1),
                "hotkey": self.config.hotkey,
                "stealth_capture": bool(self.config.stealth_capture),
                "callveil_enabled": bool(self.config.callveil_enabled),
                "callveil_url": self.config.callveil_url,
                "away_phone_alerts": bool(self.config.away_phone_alerts),
                "callveil_notify_mode": self.config.callveil_notify_mode,
                "profile_first_name": self.config.profile_first_name,
                "profile_last_name": self.config.profile_last_name,
                "profile_email": self.config.profile_email,
                "profile_phone": self.config.profile_phone,
                "personal_context": self.config.personal_context,
                "user_nickname": self.config.user_nickname,
            },
            "voice_state": {
                "status": self._voice_state,
                "mic_active": bool(self._voice_state in {"connecting", "listening", "speaking"}),
                "dictating": bool(self._dictating),
                "pty_live": bool(self.pty_voice.is_live),
                "sound_enabled": bool(self.config.sound_enabled),
                "cli_voice": self.config.cli_voice,
                "meet_active": bool(self.config.listen_meeting_audio),
            },
            "wake_training": self._wake_training_state(),
            "pairing_info": get_pairing_info(self.config),
        }

    def _handle_local_server_action(self, action: str, msg: dict[str, Any]) -> dict[str, Any]:
        act = (action or "").strip()
        if act == "send_message":
            text = str(msg.get("text") or msg.get("message") or "").strip()
            if not text:
                raise ValueError("Message text cannot be empty.")
            if self._busy:
                raise RuntimeError("Veil is currently busy running a turn.")
            self._safe_emit(self.bridge.local_ws_ui_action, "send_message", {"text": text})
            return {"accepted": True}

        if act == "new_chat":
            self.router.cancel_active()
            self.router.reset_session()
            self._safe_emit(self.bridge.local_ws_ui_action, "new_chat_ui", {})
            self._broadcast_local_state()
            return {"active_conversation_id": ""}

        if act == "select_chat":
            cid = str(msg.get("conversation_id") or msg.get("id") or "").strip()
            if not cid:
                raise ValueError("Missing conversation_id.")
            self.router.cancel_active()
            updated = replace(self.config)
            meta = self.router.conversations.get_meta(cid)
            if meta:
                ws = str(meta.get("workspace_path") or meta.get("workspace_dir") or "").strip()
                if ws:
                    updated.workspace_dir = ws
                if meta.get("provider"):
                    updated.provider = str(meta["provider"])
                if meta.get("model"):
                    updated.model = str(meta["model"])
                if meta.get("effort"):
                    updated.thinking_effort = str(meta["effort"])
                if meta.get("permission_mode"):
                    updated.permission_mode = normalize_permission_mode(str(meta["permission_mode"]))
                self.router.update_config(updated)
                self.config = updated
            msgs = self.router.switch_conversation(cid)
            self._safe_emit(self.bridge.local_ws_ui_action, "sync_selected_ui", {"cid": cid, "msgs": msgs})
            self._broadcast_local_state()
            return {"active_conversation_id": cid, "messages": msgs}

        if act == "rename_chat":
            cid = str(msg.get("conversation_id") or msg.get("id") or "").strip()
            title = str(msg.get("title") or "").strip()
            ok = self.router.conversations.rename_conversation(cid, title)
            self._safe_emit(self.bridge.local_ws_ui_action, "sync_ui", {})
            self._broadcast_local_state()
            return {"renamed": ok}

        if act == "delete_chat":
            cid = str(msg.get("conversation_id") or msg.get("id") or "").strip()
            was_active = self.router.active_conversation_id == cid
            if was_active:
                self.router.cancel_active()
            ok = self.router.delete_conversation(cid)
            if was_active:
                remaining = self.router.conversations.list_conversations(limit=1)
                if remaining:
                    self.router.switch_conversation(str(remaining[0].get("id") or ""))
            self._safe_emit(self.bridge.local_ws_ui_action, "sync_ui", {})
            self._broadcast_local_state()
            return {"deleted": ok}

        if act == "stop_turn":
            self.router.cancel_active()
            self._safe_emit(self.bridge.local_ws_ui_action, "stop_turn_ui", {})
            self._broadcast_local_state()
            return {"stopped": True}

        if act == "set_provider":
            updated = replace(self.config)
            prev_provider = updated.provider
            if "provider" in msg and str(msg.get("provider") or "").strip():
                updated.provider = str(msg["provider"]).strip()
            if "model" in msg and isinstance(msg.get("model"), str):
                updated.model = msg["model"].strip()
            if "effort" in msg and str(msg.get("effort") or "").strip():
                updated.thinking_effort = str(msg["effort"]).strip().lower()

            prov_models = [m for m in (self._discovered_models or []) if m.get("provider") == updated.provider]
            if updated.provider != prev_provider and prov_models:
                if not any(m.get("model") == updated.model or m.get("family") == updated.model for m in prov_models):
                    first_m = prov_models[0]
                    updated.model = str(first_m.get("model") or "")
                    effs = first_m.get("supported_efforts") or []
                    if effs and updated.thinking_effort not in effs:
                        updated.thinking_effort = str(effs[0])

            updated.save()
            self.router.update_config(updated)
            self.config = updated
            if updated.provider != "auto" and not prov_models:
                self._refresh_workspace_models(force_refresh=True)
            self._sync_pty_voice_config()
            self._push_callveil_state()
            self._safe_emit(self.bridge.local_ws_ui_action, "sync_ui", {})
            self._broadcast_local_state()
            return {
                "provider": updated.provider,
                "model": updated.model,
                "effort": updated.thinking_effort,
            }

        if act == "set_permission":
            pm = normalize_permission_mode(str(msg.get("permission_mode") or msg.get("mode") or "auto"))
            updated = replace(self.config)
            updated.permission_mode = pm
            updated.confirm_risky_actions = pm != "bypass"
            updated.save()
            self.router.update_config(updated)
            self.config = updated
            self._sync_pty_voice_config()
            self._push_callveil_state()
            self._safe_emit(self.bridge.local_ws_ui_action, "sync_ui", {})
            self._broadcast_local_state()
            return {"permission_mode": pm}

        if act == "set_display_mode":
            raw_dm = str(msg.get("display_mode") or msg.get("mode") or "").strip().lower()
            if not raw_dm and "enabled" in msg:
                raw_dm = "hybrid" if bool(msg.get("enabled")) else "off"
            dm = normalize_display_mode(raw_dm or "hybrid")
            self.config.execution_mode = dm
            self.config.save()
            if dm == "off":
                self.router.cancel_active()
            self._push_callveil_state()
            self._safe_emit(self.bridge.local_ws_ui_action, "display_ui", {"mode": dm})
            self._broadcast_local_state()
            return {"display_mode": dm}

        if act == "toggle_mic":
            self._safe_emit(self.bridge.local_ws_ui_action, "toggle_mic", {})
            return {"toggled": True}

        if act == "toggle_dictate":
            self._safe_emit(self.bridge.local_ws_ui_action, "toggle_dictate", {})
            return {"toggled": True}

        if act == "toggle_meeting":
            self._safe_emit(self.bridge.local_ws_ui_action, "toggle_meeting", {})
            return {"toggled": True}

        if act == "snap_solve":
            self._snap_and_solve()
            return {"started": True}

        if act == "toggle_sound":
            self._safe_emit(self.bridge.local_ws_ui_action, "toggle_sound", {})
            return {"toggled": True}

        if act == "toggle_stealth":
            self._safe_emit(self.bridge.local_ws_ui_action, "toggle_stealth", {})
            return {"toggled": True}

        if act == "pin_chat":
            cid = str(msg.get("conversation_id") or msg.get("id") or "").strip()
            ok = self.router.conversations.pin_conversation(cid)
            self._safe_emit(self.bridge.local_ws_ui_action, "sync_ui", {})
            self._broadcast_local_state()
            return {"pinned": ok}

        if act == "clear_threads":
            self.router.cancel_active()
            self.router.clear_conversations()
            self._safe_emit(self.bridge.local_ws_ui_action, "new_chat_ui", {})
            self._broadcast_local_state()
            return {"cleared": True}

        if act == "refresh_models":
            self._refresh_workspace_models(force_refresh=True)
            return {"refreshing": True}

        if act == "toggle_browser_pane":
            self._safe_emit(self.bridge.local_ws_ui_action, "toggle_browser_pane", {})
            return {"toggled": True}

        if act == "pick_workspace":
            self._safe_emit(self.bridge.local_ws_ui_action, "pick_workspace", {})
            return {"opened": True}

        if act == "select_workspace":
            ws = str(msg.get("workspace_dir") or msg.get("path") or "").strip()
            self._safe_emit(self.bridge.local_ws_ui_action, "select_workspace", {"path": ws})
            return {"workspace_dir": ws}

        if act == "list_workspace_files":
            root = Path(self.config.workspace_dir or os.getcwd()).resolve()
            if not root.is_dir():
                return {"root": str(root), "files": []}
            skip = {".git", "node_modules", ".venv", "__pycache__", "dist", ".pytest_cache"}
            files: list[str] = []
            for p in sorted(root.rglob("*")):
                if any(part in skip for part in p.parts):
                    continue
                if p.is_file():
                    try:
                        files.append(str(p.relative_to(root)).replace("\\", "/"))
                    except ValueError:
                        continue
                    if len(files) >= 180:
                        break
            return {"root": str(root), "files": files}

        if act == "read_workspace_file":
            root = Path(self.config.workspace_dir or os.getcwd()).resolve()
            rel = str(msg.get("path") or "").strip()
            target = (root / rel).resolve()
            if not rel or not target.is_relative_to(root) or not target.is_file():
                raise ValueError("File not found inside workspace.")
            text = target.read_text(encoding="utf-8", errors="replace")
            return {"path": rel.replace("\\", "/"), "content": text[:120000]}

        if act == "write_workspace_file":
            root = Path(self.config.workspace_dir or os.getcwd()).resolve()
            rel = str(msg.get("path") or "").strip()
            content = str(msg.get("content") or "")
            target = (root / rel).resolve()
            if not rel or not target.is_relative_to(root):
                raise ValueError("Invalid file path outside workspace.")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
            return {"path": rel.replace("\\", "/"), "saved": True}

        if act == "run_workspace_code":
            root = Path(self.config.workspace_dir or os.getcwd()).resolve()
            lang = str(msg.get("lang") or "python").strip().lower()
            code = str(msg.get("code") or "")
            rel = str(msg.get("path") or "").strip()
            if rel:
                target = (root / rel).resolve()
                if not target.is_relative_to(root):
                    raise ValueError("Invalid path outside workspace.")
            if lang in {"py", "python"}:
                cmd = [sys.executable, "-c", code] if not rel else [sys.executable, str((root / rel).resolve())]
            elif lang in {"js", "javascript", "node"}:
                cmd = ["node", "-e", code] if not rel else ["node", str((root / rel).resolve())]
            elif lang in {"ps1", "powershell"}:
                cmd = ["powershell", "-NoProfile", "-Command", code]
            else:
                raise ValueError(f"Unsupported runner language: {lang}")
            proc = subprocess.run(
                cmd,
                cwd=str(root) if root.is_dir() else None,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=20,
                **no_window_kwargs(),
            )
            return {
                "returncode": proc.returncode,
                "stdout": (proc.stdout or "")[:20000],
                "stderr": (proc.stderr or "")[:20000],
            }

        if act == "open_debug_terminal":
            self._safe_emit(self.bridge.local_ws_ui_action, "open_debug_terminal", {})
            return {"opened": True}

        if act == "train_wake_word":
            self._safe_emit(self.bridge.local_ws_ui_action, "train_wake_word", {})
            return {"training": True}

        if act == "clear_wake_training":
            self._safe_emit(self.bridge.local_ws_ui_action, "clear_wake_training", {})
            return {"cleared": True}

        if act == "test_callveil":
            self._test_callveil(str(msg.get("reason") or "Test alert from Veil."))
            return {"sent": True}

        if act == "check_updates":
            self.check_updates(str(msg.get("url") or ""), silent_auto=False)
            return {"checking": True}

        if act == "install_update":
            self.install_pending_update()
            return {"installing": True}

        if act == "preview_voice":
            self._safe_emit(self.bridge.local_ws_ui_action, "preview_voice", dict(msg))
            return {"ok": True}

        if act == "install_voice_profile":
            profile_id = str(msg.get("profile_id") or "parakeet").strip().lower()
            self._start_voice_profile_install(profile_id)
            return {"installing": True, "profile_id": profile_id}

        if act == "install_plugin":
            spec = str(msg.get("spec") or "").strip()
            if spec:
                self._safe_emit(self.bridge.local_ws_ui_action, "install_plugin", {"spec": spec})
            return {"requested": bool(spec)}

        if act == "delete_plugin":
            pid = str(msg.get("plugin_id") or msg.get("id") or "").strip()
            if pid:
                self.plugin_store.delete_plugin(pid)
                self._broadcast_local_state()
            return {"deleted": bool(pid)}

        if act == "approve_action":
            req_id = str(msg.get("approval_id") or msg.get("id") or "")
            approved = bool(msg.get("approved", False))
            resolved = self.local_server.resolve_approval(req_id, approved)
            return {"resolved": resolved}

        if act == "update_settings":
            patch = msg.get("settings") if isinstance(msg.get("settings"), dict) else msg
            updated = replace(self.config)
            prev_callveil = (
                updated.callveil_enabled,
                updated.callveil_url,
                updated.callveil_device_id,
                updated.callveil_secret,
            )
            editable = {
                "agent_name",
                "workspace_dir",
                "provider",
                "model",
                "thinking_effort",
                "permission_mode",
                "execution_mode",
                "ui_style",
                "bar_style",
                "cli_voice",
                "sound_enabled",
                "show_subtitles",
                "auto_start_voice",
                "wake_word_enabled",
                "wake_word",
                "local_voice_enabled",
                "voice_backend",
                "tts_enabled",
                "tts_engine",
                "tts_preset",
                "tts_voice",
                "kokoro_voice",
                "tts_natural_breathing",
                "tts_stream_live",
                "tts_output_device",
                "speech_mode",
                "barge_in_enabled",
                "vad_engine",
                "stt_engine",
                "voice_profile",
                "vad_silence_ms",
                "whisper_model",
                "whisper_device",
                "meet_audio_device",
                "target_monitor",
                "hotkey",
                "stealth_capture",
                "callveil_enabled",
                "callveil_url",
                "away_phone_alerts",
                "callveil_notify_mode",
                "conversation_steps_mode",
                "user_nickname",
                "personal_context",
                "profile_first_name",
                "profile_last_name",
                "profile_email",
                "profile_phone",
            }
            for k, v in patch.items():
                if k not in editable or not hasattr(updated, k):
                    continue
                if k == "permission_mode":
                    updated.permission_mode = normalize_permission_mode(str(v))
                    updated.confirm_risky_actions = updated.permission_mode != "bypass"
                elif k == "execution_mode":
                    updated.execution_mode = normalize_display_mode(str(v))
                elif k == "tts_preset":
                    from ..voice.tts import VOICE_PRESETS

                    pid_v = str(v or "male").strip().lower()
                    updated.tts_preset = pid_v
                    if pid_v != "custom" and pid_v in VOICE_PRESETS:
                        updated.tts_voice = VOICE_PRESETS[pid_v].edge_voice
                        updated.kokoro_voice = VOICE_PRESETS[pid_v].kokoro_voice
                elif k == "local_voice_enabled":
                    lv = bool(v)
                    updated.local_voice_enabled = lv
                    updated.voice_backend = "veil_local" if lv else "cli_native"
                    if lv:
                        updated.tts_enabled = True
                else:
                    setattr(updated, k, v)
            if "agent_name" in patch and "wake_word" not in patch:
                # Wake word automatically follows the entered agent name unless a custom override is provided
                updated.wake_word = ""
            if "personal_context" in patch:
                save_profile_md(updated.personal_context)
            updated.save()
            self.router.update_config(updated)
            self.config = updated
            self._sync_pty_voice_config()
            next_callveil = (
                updated.callveil_enabled,
                updated.callveil_url,
                updated.callveil_device_id,
                updated.callveil_secret,
            )
            if next_callveil != prev_callveil:
                self.callveil.config = updated
                self.callveil.reconnect()
            else:
                self._push_callveil_state()
            self._safe_emit(self.bridge.local_ws_ui_action, "apply_settings_ui", {})
            self._broadcast_local_state()
            return {"updated": True}

        raise ValueError(f"Unsupported local WebSocket action: {act!r}")

    def _handle_local_ws_ui_action(self, kind: str, payload: Any) -> None:
        data = payload if isinstance(payload, dict) else {}
        if kind == "send_message":
            self._run_text_command(str(data.get("text") or ""))
        elif kind == "meet_question":
            self._run_meet_question(str(data.get("text") or ""))
        elif kind == "new_chat_ui":
            self._sync_workspace_ui()
            self.dashboard.set_thread_messages([], "")
        elif kind == "sync_selected_ui":
            self._sync_workspace_ui()
        elif kind == "stop_turn_ui":
            self.annotate_overlay.clear()
            self.bar.show_reply("Stopping turn…")
        elif kind == "display_ui":
            if data.get("mode") == "off":
                self.overlay.hide()
                self.annotate_overlay.clear()
            self._sync_display_access_ui()
            self._sync_workspace_ui()
        elif kind == "toggle_mic":
            self.toggle_voice()
        elif kind == "toggle_dictate":
            self.toggle_dictate()
        elif kind == "toggle_meeting":
            self.toggle_meeting_audio()
        elif kind == "toggle_sound":
            self.toggle_sound()
        elif kind == "toggle_stealth":
            self.toggle_stealth()
        elif kind == "toggle_browser_pane":
            self.dashboard.toggle_browser_pane()
            self._browser_pane_visible = bool(self.dashboard.browser_pane.isVisible())
            self._broadcast_local_state()
        elif kind == "preview_voice":
            self._preview_voice(data)
        elif kind == "pick_workspace":
            self.dashboard._open_workspace_dialog()
        elif kind == "select_workspace":
            self._on_workspace_dir_changed(str(data.get("path") or ""))
        elif kind == "open_debug_terminal":
            self.open_debug_terminal()
        elif kind == "install_plugin":
            self.dashboard._on_install_github_plugin(str(data.get("spec") or ""))
            self._broadcast_local_state()
        elif kind == "sync_wake":
            self._sync_wake_standby()
        elif kind == "train_wake_word":
            self.start_wake_training()
        elif kind == "clear_wake_training":
            self.clear_wake_training()
        elif kind == "wake_triggered":
            cmd = str(data.get("command") or "").strip()
            self._stop_wake_standby()
            if not self.config.sound_enabled and cmd:
                self._run_text_command(cmd)
            elif self._voice_state == "idle":
                self.bar.show_reply(f"Heard {self.config.effective_wake_word}…")
                self.toggle_live_voice(wake_message=cmd, from_wake=True)
        elif kind == "apply_settings_ui":
            self.bar.set_agent_name(self.config.agent_name)
            self.dashboard.set_agent_name(self.config.agent_name)
            self.dashboard.set_ui_style(self.config.ui_style)
            self.meet_win.set_agent_name(self.config.agent_name)
            self.bar.set_bar_style(self.config.bar_style)
            self.bar.set_subtitles_enabled(bool(self.config.show_subtitles or not self.config.sound_enabled))
            if self.stt is not None:
                self.stt.configure(
                    engine=self.config.stt_engine,
                    model_size=self.config.whisper_model,
                    device=self.config.whisper_device,
                    api_key=self.config.resolve_api_key(self.config.stt_engine),
                    agent_name=self.config.effective_wake_word,
                    custom_vocabulary=self.config.custom_vocabulary,
                )
            if self.tts is not None:
                self._sync_tts_config()
            if not self.config.local_voice_enabled and self._local_live_active:
                self._local_live_active = False
                if self.mic is not None and self.mic.is_running:
                    self.mic.stop()
                self._set_voice_state("idle")
            self._sync_display_access_ui()
            self._sync_workspace_ui()
            self._sync_wake_standby()
        elif kind == "sync_ui":
            self._sync_display_access_ui()
            self._sync_workspace_ui()

    def _confirm_from_worker(self, description: str, timeout: float = 120.0) -> bool:
        if getattr(self, "_shutting_down", False):
            return False
        evt = threading.Event()
        box = [False]
        self._pending_approval_events.add(evt)
        cv_req_id = ""
        ws_req_id = ""
        try:
            if self.config.away_phone_alerts and self.config.callveil_enabled:
                cv_req_id = self.callveil.send_approval_request(description, evt, box)
            if getattr(self, "local_server", None) is not None and self.local_server.is_running:
                ws_req_id = secrets.token_hex(6)
                self.local_server.register_approval(ws_req_id, evt, box, description)
            self._safe_emit(self.bridge.request_approval, description, evt, box)
            evt.wait(timeout=max(1.0, float(timeout)))
            evt.set()
            return False if self._shutting_down else box[0]
        finally:
            if cv_req_id:
                self.callveil.clear_approval_request(cv_req_id)
            if ws_req_id and getattr(self, "local_server", None) is not None:
                self.local_server.clear_approval(ws_req_id)
            self._pending_approval_events.discard(evt)

    def _handle_annotate_on_main_thread(
        self, op: str, shapes: Any, ttl_ms: int, mon: int, cspace: str, evt: threading.Event, box: list[dict[str, Any]]
    ) -> None:
        try:
            if op == "clear":
                self.annotate_overlay.clear()
                box[0] = {"ok": True, "cleared": True}
            else:
                box[0] = self.annotate_overlay.draw_annotations(
                    shapes, ttl_ms=ttl_ms, monitor_index=mon, coord_space=cspace
                )
        except Exception as exc:
            box[0] = {"ok": False, "error": str(exc)}
        finally:
            evt.set()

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
                info = check_for_update(url, __version__)
                self._safe_emit(self.bridge.update_checked, info, "", silent_auto)
            except Exception as exc:
                self._safe_emit(self.bridge.update_checked, None, str(exc), silent_auto)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_update_checked(self, info, error: str, silent_auto: bool) -> None:
        if error:
            self._update_status_text = f"Update check failed: {error}"
            self._update_available = False
            if not silent_auto:
                self.settings_win.set_update_status(self._update_status_text, False)
            self._broadcast_local_state()
            return
        if info is None:
            self._update_status_text = f"Up to date (v{__version__})."
            self._update_available = False
            if not silent_auto:
                self.settings_win.set_update_status(self._update_status_text, False)
            self._broadcast_local_state()
            return
        self._pending_update = info
        self._update_status_text = f"Update available: v{info.version}"
        self._update_available = True
        self.settings_win.set_update_status(self._update_status_text, True)
        self._broadcast_local_state()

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
        if getattr(self, "local_server", None) is not None:
            try:
                self.local_server.stop()
            except Exception:
                pass
        try:
            self.annotate_overlay.clear()
        except Exception:
            pass
        try:
            self.pty_voice.close()
        except Exception:
            pass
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
