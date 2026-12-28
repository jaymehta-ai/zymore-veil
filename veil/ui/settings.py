"""Sleek dark-glass WebEngine Settings window for Veil (non-blocking & capture-excluded)."""

from __future__ import annotations

import json
from dataclasses import asdict, replace

from PySide6.QtCore import QObject, Qt, Signal, Slot
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QVBoxLayout, QWidget

from .. import __version__
from ..config import (
    CLI_VOICE_PRESETS,
    VeilConfig,
    format_cli_command_preview,
    format_cli_permission_preview,
    load_profile_md,
    normalize_display_mode,
    normalize_permission_mode,
    save_profile_md,
)
from ..connectors.base import ProviderStatus
from ..win32.stealth import set_capture_excluded
from .settings_html import SETTINGS_HTML
from .web import inject_webchannel


class _SettingsBridge(QObject):
    ready = Signal()
    save_json = Signal(str)
    preview_voice_json = Signal(str)
    train_wake_req = Signal(str)
    clear_wake_req = Signal(str)
    apply_voice_profile_req = Signal(str)
    test_callveil_req = Signal(str)
    login_codex_req = Signal(str)
    open_debug_terminal_req = Signal()
    refresh_models_req = Signal()
    check_updates_req = Signal(str)
    install_update_req = Signal()
    cancel_req = Signal()
    dragged = Signal(int, int)

    @Slot()
    def on_ready(self) -> None:
        self.ready.emit()

    @Slot(str)
    def on_save(self, payload: str) -> None:
        self.save_json.emit(payload)

    @Slot(str)
    def on_preview_voice(self, payload: str) -> None:
        self.preview_voice_json.emit(payload)

    @Slot(str)
    def on_train_wake(self, wake_word: str) -> None:
        self.train_wake_req.emit(wake_word)

    @Slot(str)
    def on_clear_wake(self, wake_word: str) -> None:
        self.clear_wake_req.emit(wake_word)

    @Slot(str)
    def on_apply_voice_profile(self, profile_id: str) -> None:
        self.apply_voice_profile_req.emit(profile_id)

    @Slot(str)
    def on_test_callveil(self, reason: str) -> None:
        self.test_callveil_req.emit(reason)

    @Slot(str)
    def on_copy_text(self, text: str) -> None:
        try:
            from PySide6.QtWidgets import QApplication
            cb = QApplication.clipboard()
            if cb is not None:
                cb.setText(str(text or ""))
        except Exception:
            pass

    @Slot(str)
    def on_login_codex(self, payload: str) -> None:
        self.login_codex_req.emit(payload)

    @Slot()
    def on_open_debug_terminal(self) -> None:
        self.open_debug_terminal_req.emit()

    @Slot()
    def on_refresh_models(self) -> None:
        self.refresh_models_req.emit()

    @Slot(str)
    def on_check_updates(self, manifest_url: str) -> None:
        self.check_updates_req.emit(manifest_url)

    @Slot()
    def on_install_update(self) -> None:
        self.install_update_req.emit()

    @Slot()
    def on_cancel(self) -> None:
        self.cancel_req.emit()

    @Slot(int, int)
    def on_drag(self, dx: int, dy: int) -> None:
        self.dragged.emit(dx, dy)


class SettingsDialog(QWidget):
    """Non-blocking dark-glass Apple-inspired Settings window with live provider status & toggles."""

    saved = Signal(object)  # emits updated VeilConfig
    preview_voice = Signal(dict)  # emits current voice fields for live test
    train_wake = Signal(str)
    clear_wake = Signal(str)
    apply_voice_profile = Signal(str)
    test_callveil = Signal(str)
    login_codex = Signal(dict)
    open_debug_terminal = Signal()
    refresh_models = Signal()
    check_updates = Signal(str)  # emits manifest_url
    install_update = Signal()

    def __init__(
        self,
        config: VeilConfig,
        statuses: list[ProviderStatus] | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._config = config
        self._statuses = statuses or []
        self._displays: list[dict] = []
        self._windows: list[dict] = []
        self._discovered_models: list[dict] = []
        self._saved_data: dict | None = None
        self._page_ready = False
        self._last_update_state: tuple[str, bool, int | None] | None = None

        self.setWindowTitle("Veil Settings")
        win_type = Qt.WindowType.Tool if self._config.stealth_capture else Qt.WindowType.Window
        self.setWindowFlags(
            win_type
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.resize(760, 620)
        self._center_on_screen()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.view = QWebEngineView(self)
        self.view.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.view.setStyleSheet("background: transparent;")
        self.view.page().setBackgroundColor(QColor(0, 0, 0, 0))
        self.view.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)

        self._bridge = _SettingsBridge(self)
        self._channel = QWebChannel(self.view.page())
        self._channel.registerObject("settingsBridge", self._bridge)
        self.view.page().setWebChannel(self._channel)

        self._bridge.ready.connect(self._on_ready)
        self._bridge.save_json.connect(self._on_save_json)
        self._bridge.preview_voice_json.connect(self._on_preview_voice)
        self._bridge.train_wake_req.connect(self.train_wake.emit)
        self._bridge.clear_wake_req.connect(self.clear_wake.emit)
        self._bridge.apply_voice_profile_req.connect(self.apply_voice_profile.emit)
        self._bridge.test_callveil_req.connect(self.test_callveil.emit)
        self._bridge.login_codex_req.connect(self._on_login_codex)
        self._bridge.open_debug_terminal_req.connect(self.open_debug_terminal.emit)
        self._bridge.refresh_models_req.connect(self.refresh_models.emit)
        self._bridge.check_updates_req.connect(self.check_updates.emit)
        self._bridge.install_update_req.connect(self.install_update.emit)
        self._bridge.cancel_req.connect(self.hide)
        self._bridge.dragged.connect(lambda dx, dy: self.move(self.x() + dx, self.y() + dy))

        self.view.setHtml(inject_webchannel(SETTINGS_HTML))
        layout.addWidget(self.view)

    def _center_on_screen(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if not screen:
            return
        area = screen.availableGeometry()
        x = area.x() + (area.width() - self.width()) // 2
        y = area.y() + max(24, (area.height() - self.height()) // 2)
        self.move(x, y)

    def _on_ready(self) -> None:
        self._page_ready = True
        self._hydrate_ui()
        if self._discovered_models:
            self.view.page().runJavaScript(f"setDiscoveredModels({json.dumps(self._discovered_models)});")

    def set_discovered_models(self, models: list[dict]) -> None:
        self._discovered_models = list(models or [])
        if self._page_ready:
            self.view.page().runJavaScript(f"setDiscoveredModels({json.dumps(self._discovered_models)});")

    def set_config_and_statuses(
        self,
        config: VeilConfig,
        statuses: list[ProviderStatus],
        displays: list[dict] | None = None,
        windows: list[dict] | None = None,
    ) -> None:
        self._config = config
        self._statuses = statuses
        if displays is not None:
            self._displays = displays
        if windows is not None:
            self._windows = windows
        if self._page_ready:
            self._hydrate_ui()

    def update_statuses(
        self,
        statuses: list[ProviderStatus],
        displays: list[dict] | None = None,
        windows: list[dict] | None = None,
    ) -> None:
        """Refresh provider/screen/window statuses in the UI without overwriting unsaved form edits."""
        self._statuses = statuses
        if displays is not None:
            self._displays = displays
        if windows is not None:
            self._windows = windows
        if self._page_ready:
            payload = {
                "statuses": [
                    {"id": s.id, "name": s.name, "available": s.available, "detail": s.detail}
                    for s in self._statuses
                ],
                "displays": self._displays,
                "windows": self._windows,
                "target_monitor": self._config.target_monitor,
            }
            self.view.page().runJavaScript(f"updateStatuses({json.dumps(payload)})")

    def _hydrate_ui(self) -> None:
        cfg_dict = asdict(self._config)
        md_profile = load_profile_md()
        if md_profile:
            cfg_dict["personal_context"] = md_profile
        try:
            from ..voice.audio import list_loopback_devices
            loopback_devices = list_loopback_devices()
        except Exception:
            loopback_devices = []
        try:
            from ..voice.audio import list_output_devices
            output_devices = list_output_devices()
        except Exception:
            output_devices = []
        try:
            from ..voice.stt import list_cached_whisper_models
            cached_whisper = list_cached_whisper_models()
        except Exception:
            cached_whisper = []
        payload = {
            "app_version": __version__,
            "config": cfg_dict,
            "loopback_devices": loopback_devices,
            "output_devices": output_devices,
            "cached_whisper_models": cached_whisper,
            "cli_voice_presets": CLI_VOICE_PRESETS,
            "permission_preview": format_cli_command_preview(
                self._config.provider,
                self._config.model,
                self._config.thinking_effort,
                self._config.permission_mode,
            ),
            "statuses": [
                {"id": s.id, "name": s.name, "available": s.available, "detail": s.detail}
                for s in self._statuses
            ],
            "displays": self._displays,
            "windows": self._windows,
        }
        self.view.page().runJavaScript(f"hydrate({json.dumps(payload)})")
        if self._last_update_state is not None:
            text, can_install, pct = self._last_update_state
            self.view.page().runJavaScript(
                f"setUpdateStatus({json.dumps(text)}, {json.dumps(can_install)}, {json.dumps(pct)})"
            )

    def set_wake_train_status(self, text: str, training: bool = False) -> None:
        if self._page_ready:
            self.view.page().runJavaScript(f"setWakeTrainStatus({json.dumps(text)}, {json.dumps(training)})")

    def set_voice_profile_status(self, text: str, profile: str = "") -> None:
        if self._page_ready:
            self.view.page().runJavaScript(f"setVoiceProfileStatus({json.dumps(text)}, {json.dumps(profile)})")

    def set_update_status(self, text: str, can_install: bool = False, pct: int | None = None) -> None:
        self._last_update_state = (text, can_install, pct)
        if self._page_ready:
            self.view.page().runJavaScript(
                f"setUpdateStatus({json.dumps(text)}, {json.dumps(can_install)}, {json.dumps(pct)})"
            )

    def _on_save_json(self, raw: str) -> None:
        try:
            self._saved_data = json.loads(raw)
        except json.JSONDecodeError:
            self._saved_data = {}
        updated = self.apply_to_config()
        self.hide()
        self.saved.emit(updated)

    def _on_preview_voice(self, raw: str) -> None:
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            data = {}
        self.preview_voice.emit(data)

    def _on_login_codex(self, raw: str) -> None:
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            data = {}
        self.login_codex.emit(data)

    def set_stealth(self, enabled: bool) -> bool:
        self._config.stealth_capture = bool(enabled)
        want_type = Qt.WindowType.Tool if self._config.stealth_capture else Qt.WindowType.Window
        if not (self.windowFlags() & want_type) or (self._config.stealth_capture and bool(self.windowFlags() & Qt.WindowType.Window)):
            was_vis = self.isVisible()
            self.setWindowFlags(
                want_type
                | Qt.WindowType.FramelessWindowHint
                | Qt.WindowType.WindowStaysOnTopHint
            )
            if was_vis:
                self.show()
        if self.isVisible():
            return set_capture_excluded(int(self.winId()), bool(enabled))
        return True

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        set_capture_excluded(int(self.winId()), self._config.stealth_capture)
        if self._page_ready:
            self._hydrate_ui()

    def apply_to_config(self) -> VeilConfig:
        """Build and return an updated VeilConfig copy from the saved Settings form data.

        Returns a new VeilConfig instance (instead of mutating the caller's object in place)
        so VeilApplication._apply_saved_settings can diff old vs. new STT / CallVeil settings.
        """
        if not self._saved_data:
            return replace(self._config)
        d = self._saved_data
        prev_exec_mode = str(getattr(self._config, "execution_mode", "hybrid") or "hybrid").strip().lower()
        cfg = replace(self._config)

        # Identity, wake word & conversation mode
        cfg.agent_name = str(d.get("agent_name") or "").strip() or "Veil"
        cfg.user_nickname = str(d.get("user_nickname") or "").strip()
        cfg.greet_on_start = bool(d.get("greet_on_start", True))
        cfg.wake_word = str(d.get("wake_word") or "").strip()
        cfg.wake_word_enabled = bool(d.get("wake_word_enabled", True))
        cfg.conversation_mode = bool(d.get("conversation_mode", True))
        try:
            cfg.conversation_timeout_sec = max(30, min(3600, int(d.get("conversation_timeout_sec") or 300)))
        except (TypeError, ValueError):
            cfg.conversation_timeout_sec = 300

        # AI provider, model & Codex profiles
        cfg.provider = str(d.get("provider") or "auto")
        cfg.model = str(d.get("model") or "").strip()
        cfg.thinking_effort = str(d.get("thinking_effort") or "low").strip().lower()
        cfg.api_key = str(d.get("api_key") or "").strip()
        if isinstance(d.get("codex_profiles"), list):
            cfg.codex_profiles = [
                {
                    "name": str(p.get("name") or "").strip(),
                    "codex_home": str(p.get("codex_home") or "").strip(),
                    "command": str(p.get("command") or "").strip(),
                }
                for p in d.get("codex_profiles")
                if isinstance(p, dict) and str(p.get("name") or "").strip()
            ]
        cfg.codex_active_profile = str(d.get("codex_active_profile") or "").strip()
        cfg.codex_command_override = str(d.get("codex_command_override") or "").strip()
        cfg.codex_auto_failover = bool(d.get("codex_auto_failover", True))
        cfg.antigravity_mode = str(d.get("antigravity_mode") or "auto")
        cfg.ollama_url = str(d.get("ollama_url") or "").strip() or "http://127.0.0.1:11434"
        cfg.ollama_model = str(d.get("ollama_model") or "").strip() or "qwen2.5vl:7b"

        # Vision, execution mode (2 modes: hybrid | off)
        cfg.low_token_mode = bool(d.get("low_token_mode", True))
        cfg.use_som_overlay = bool(d.get("use_som_overlay", True))
        cfg.execution_mode = normalize_display_mode(str(d.get("execution_mode") or "hybrid"))

        # Voice, Meet Audio & Subtitles
        cfg.sound_enabled = bool(d.get("sound_enabled", True))
        cfg.one_way_subtitles = not cfg.sound_enabled
        if "local_voice_enabled" in d:
            cfg.local_voice_enabled = bool(d.get("local_voice_enabled", True))
            cfg.voice_backend = "veil_local" if cfg.local_voice_enabled else "cli_native"
        if "tts_preset" in d:
            from ..voice.tts import VOICE_PRESETS

            preset_id = str(d.get("tts_preset") or "male").strip().lower()
            cfg.tts_preset = preset_id if preset_id in VOICE_PRESETS else "male"
            cfg.tts_voice = VOICE_PRESETS[cfg.tts_preset].edge_voice
            cfg.kokoro_voice = VOICE_PRESETS[cfg.tts_preset].kokoro_voice
        if "tts_engine" in d:
            cfg.tts_engine = str(d.get("tts_engine") or "edge").strip().lower()
            cfg.tts_enabled = cfg.tts_engine != "off"
        if "tts_natural_breathing" in d:
            cfg.tts_natural_breathing = bool(d.get("tts_natural_breathing", True))
        cfg.cli_voice = str(d.get("cli_voice") or "").strip()
        cfg.show_subtitles = bool(d.get("show_subtitles", False))
        cfg.whisper_model = str(d.get("whisper_model") or "base")
        cfg.whisper_device = str(d.get("whisper_device") or "auto")
        try:
            cfg.vad_silence_ms = max(300, min(5000, int(d.get("vad_silence_ms") or 1000)))
        except (TypeError, ValueError):
            cfg.vad_silence_ms = 1000
        try:
            cfg.target_monitor = max(1, int(d.get("target_monitor") or 1))
        except (TypeError, ValueError):
            cfg.target_monitor = 1

        # CallVeil phone remote
        cfg.callveil_enabled = bool(d.get("callveil_enabled", True))
        cfg.callveil_url = str(d.get("callveil_url") or "https://callveil.zymore.tech").strip() or "https://callveil.zymore.tech"
        cfg.away_phone_alerts = bool(d.get("away_phone_alerts", False))
        cnm = str(d.get("callveil_notify_mode") or "call").strip().lower()
        cfg.callveil_notify_mode = cnm if cnm in {"call", "notify"} else "call"
        cv_dev = str(d.get("callveil_device_id") or "").strip()
        cv_sec = str(d.get("callveil_secret") or "").strip()
        if len(cv_dev) >= 8:
            cfg.callveil_device_id = cv_dev
        if len(cv_sec) >= 16:
            cfg.callveil_secret = cv_sec

        # Personal profile (persisted to local %APPDATA%\Veil\profile.md), Meeting audio, UI & Safety
        cfg.profile_first_name = str(d.get("profile_first_name") or "").strip()
        cfg.profile_last_name = str(d.get("profile_last_name") or "").strip()
        cfg.profile_email = str(d.get("profile_email") or "").strip()
        cfg.profile_phone = str(d.get("profile_phone") or "").strip()
        cfg.personal_context = str(d.get("personal_context") or "").strip()
        try:
            save_profile_md(cfg.personal_context)
        except OSError:
            pass
        cfg.listen_meeting_audio = bool(d.get("listen_meeting_audio", False))
        cfg.meet_audio_device = str(d.get("meet_audio_device") or "auto").strip() or "auto"
        cfg.tts_output_device = str(d.get("tts_output_device") or "auto").strip() or "auto"
        cfg.stealth_capture = bool(d.get("stealth_capture", True))
        cfg.open_dashboard_on_start = bool(d.get("open_dashboard_on_start", True))
        cfg.start_hidden = bool(d.get("start_hidden", False))
        us = str(d.get("ui_style") or "obsidian").strip().lower()
        cfg.ui_style = us if us in {"obsidian", "paper", "midnight", "contrast"} else "obsidian"
        bs = str(d.get("bar_style") or "pet").strip().lower()
        cfg.bar_style = bs if bs in {"island", "pet"} else "pet"
        csm = str(d.get("conversation_steps_mode") or "default").strip().lower()
        cfg.conversation_steps_mode = "verbose" if csm == "verbose" else "default"
        cfg.redact_pii_in_history = bool(d.get("redact_pii_in_history", True))
        cfg.save_screenshots_in_history = bool(d.get("save_screenshots_in_history", False))
        cfg.update_manifest_url = str(d.get("update_manifest_url") or "").strip()
        cfg.auto_check_updates = bool(d.get("auto_check_updates", True))
        cfg.permission_mode = normalize_permission_mode(str(d.get("permission_mode") or "auto"))
        cfg.confirm_risky_actions = cfg.permission_mode != "bypass"

        self._config = cfg
        return cfg
