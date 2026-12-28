"""Dynamic-Island WebEngine floating bar with stealth protection, in-pill Siri wave, and QWebChannel bridge."""

from __future__ import annotations

import json

from PySide6.QtCore import QObject, QThread, QTimer, Qt, Signal, Slot
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QVBoxLayout, QWidget

from ..win32.dpi import match_qt_screen
from ..win32.screen import ScreenCapture
from ..win32.stealth import set_capture_excluded
from .island_html import ISLAND_HTML
from .web import inject_webchannel


class _JsBridge(QObject):
    ready = Signal()
    submit = Signal(str)
    toggle_voice = Signal()
    toggle_conversation = Signal()
    toggle_dictation = Signal()
    toggle_meeting = Signal()
    toggle_stealth = Signal()
    toggle_display = Signal()
    select_model = Signal(str, str)
    select_effort = Signal(str)
    toggle_tts = Signal()
    pin_reference_requested = Signal()
    toggle_agent_requested = Signal()
    open_dashboard = Signal()
    open_new_chat = Signal()
    open_settings = Signal()
    hide_requested = Signal()
    collapse_requested = Signal()
    cancel_requested = Signal()
    new_task_requested = Signal()
    quit_requested = Signal()
    mode_changed = Signal(str)
    content_height = Signal(int)
    dragged = Signal(int, int)
    drag_ended = Signal()

    @Slot()
    def on_ready(self) -> None:
        self.ready.emit()

    @Slot(str)
    def on_submit(self, text: str) -> None:
        self.submit.emit(text)

    @Slot()
    def on_toggle_voice(self) -> None:
        self.toggle_voice.emit()

    @Slot()
    def on_toggle_conversation(self) -> None:
        self.toggle_conversation.emit()

    @Slot()
    def on_toggle_dictation(self) -> None:
        self.toggle_dictation.emit()

    @Slot()
    def on_toggle_meeting(self) -> None:
        self.toggle_meeting.emit()

    @Slot()
    def on_toggle_stealth(self) -> None:
        self.toggle_stealth.emit()

    @Slot()
    def on_toggle_display(self) -> None:
        self.toggle_display.emit()

    @Slot(str, str)
    def on_select_model(self, provider: str, model: str) -> None:
        self.select_model.emit(provider, model)

    @Slot(str)
    def on_select_effort(self, effort: str) -> None:
        self.select_effort.emit(effort)

    @Slot()
    def on_toggle_tts(self) -> None:
        self.toggle_tts.emit()

    @Slot()
    def on_pin_reference(self) -> None:
        self.pin_reference_requested.emit()

    @Slot()
    def on_toggle_agent(self) -> None:
        self.toggle_agent_requested.emit()

    @Slot()
    def on_settings(self) -> None:
        self.open_settings.emit()

    @Slot()
    def on_dashboard(self) -> None:
        self.open_dashboard.emit()

    @Slot()
    def on_open_new_chat(self) -> None:
        self.open_new_chat.emit()

    @Slot()
    def on_hide(self) -> None:
        self.hide_requested.emit()

    @Slot()
    def on_collapse(self) -> None:
        self.collapse_requested.emit()

    @Slot()
    def on_cancel(self) -> None:
        self.cancel_requested.emit()

    @Slot()
    def on_new_task(self) -> None:
        self.new_task_requested.emit()

    @Slot()
    def on_quit(self) -> None:
        self.quit_requested.emit()

    @Slot(str)
    def on_mode_changed(self, mode: str) -> None:
        self.mode_changed.emit(mode)

    @Slot(int)
    def on_content_height(self, height: int) -> None:
        self.content_height.emit(height)

    @Slot(int, int)
    def on_drag(self, dx: int, dy: int) -> None:
        self.dragged.emit(dx, dy)

    @Slot()
    def on_drag_end(self) -> None:
        self.drag_ended.emit()


class FloatingBar(QWidget):
    """Unified Dynamic-Island capsule bar with in-pill Siri mode, subtitles above, and WDA_EXCLUDEFROMCAPTURE."""

    submit_command = Signal(str)
    toggle_voice = Signal()
    toggle_conversation = Signal()
    toggle_dictation = Signal()
    toggle_meeting_audio = Signal()
    toggle_stealth = Signal()
    toggle_display_access = Signal()
    model_changed = Signal(str, str)
    effort_changed = Signal(str)
    toggle_tts = Signal()
    pin_reference_requested = Signal()
    toggle_agent_requested = Signal()
    open_dashboard = Signal()
    open_new_chat = Signal()
    open_settings = Signal()
    hide_to_background = Signal()
    cancel_task = Signal()
    new_task_requested = Signal()
    quit_requested = Signal()
    position_changed = Signal(int, int)
    _js_dispatch = Signal(str)

    def __init__(
        self,
        stealth_enabled: bool = True,
        tts_enabled: bool = True,
        meeting_audio_enabled: bool = False,
        dictation_enabled: bool = False,
        conversation_enabled: bool = True,
        agent_name: str = "Veil",
    ) -> None:
        super().__init__()
        self._agent_name = (agent_name or "").strip() or "Veil"
        self._stealth = stealth_enabled
        self._tts_enabled = tts_enabled
        self._meeting_audio = meeting_audio_enabled
        self._dictation = dictation_enabled
        self._conversation = conversation_enabled
        self._agent_mode = False
        self._ref_count = 0
        self._idle_remaining_sec: int | None = None
        self._idle_warning = False
        self._mic_on = False
        self._listening = False  # True = active interactive Siri mode inside the pill
        self._thinking = False
        self._speaking = False
        self._has_subtitle = False
        self._subtitles_enabled = False
        self._subtitle_timer = QTimer(self)
        self._subtitle_timer.setSingleShot(True)
        self._subtitle_timer.timeout.connect(self.clear_subtitle)
        self._mode = "island"
        self._bar_style = "pet"
        self._card_opened_by_user = False
        self._page_ready = False
        self._pending_js: list[str] = []
        self._last_reply = ""
        self._last_meeting = ""
        self._target_monitor = 1
        self._model_state: tuple[str, str, str] = ("auto", "", "low")
        self._discovered_models: list[dict] = []

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.view = QWebEngineView(self)
        self.view.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.view.setStyleSheet("background: transparent;")
        self.view.page().setBackgroundColor(QColor(0, 0, 0, 0))
        self.view.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)

        self._bridge = _JsBridge(self)
        self._channel = QWebChannel(self.view.page())
        self._channel.registerObject("veilBridge", self._bridge)
        self.view.page().setWebChannel(self._channel)

        self._connect_bridge()
        self._js_dispatch.connect(self._exec_js)
        self.view.setHtml(inject_webchannel(ISLAND_HTML))
        layout.addWidget(self.view)

        self._resize_for_mode("island", recenter=False)
        self._place_default()

    def _connect_bridge(self) -> None:
        self._bridge.ready.connect(self._on_page_ready)
        self._bridge.submit.connect(self.submit_command.emit)
        self._bridge.toggle_voice.connect(self.toggle_voice.emit)
        self._bridge.toggle_conversation.connect(self.toggle_conversation.emit)
        self._bridge.toggle_dictation.connect(self.toggle_dictation.emit)
        self._bridge.toggle_meeting.connect(self.toggle_meeting_audio.emit)
        self._bridge.toggle_stealth.connect(self.toggle_stealth.emit)
        self._bridge.toggle_display.connect(self.toggle_display_access.emit)
        self._bridge.select_model.connect(self.model_changed.emit)
        self._bridge.select_effort.connect(self.effort_changed.emit)
        self._bridge.toggle_tts.connect(self.toggle_tts.emit)
        self._bridge.pin_reference_requested.connect(self.pin_reference_requested.emit)
        self._bridge.toggle_agent_requested.connect(self.toggle_agent_requested.emit)
        self._bridge.open_dashboard.connect(self.open_dashboard.emit)
        self._bridge.open_new_chat.connect(self.open_new_chat.emit)
        self._bridge.open_settings.connect(self.open_settings.emit)
        self._bridge.hide_requested.connect(self.hide_to_background.emit)
        self._bridge.collapse_requested.connect(self.collapse_to_island)
        self._bridge.cancel_requested.connect(self.cancel_task.emit)
        self._bridge.new_task_requested.connect(self.new_task_requested.emit)
        self._bridge.quit_requested.connect(self.quit_requested.emit)
        self._bridge.mode_changed.connect(self._on_js_mode_changed)
        self._bridge.content_height.connect(self._on_content_height)
        self._bridge.dragged.connect(self._on_dragged)
        self._bridge.drag_ended.connect(self._on_drag_ended)

    @Slot(str)
    def _exec_js(self, code: str) -> None:
        if self._page_ready:
            self.view.page().runJavaScript(code)
        else:
            self._pending_js.append(code)

    def _run_js(self, code: str) -> None:
        if QThread.currentThread() != self.thread():
            self._js_dispatch.emit(code)
            return
        self._exec_js(code)

    def _on_page_ready(self) -> None:
        self._page_ready = True
        self.set_bar_style(self._bar_style)
        self._sync_flags()
        if self._discovered_models:
            self._run_js(f"setPillModels({json.dumps(self._discovered_models)})")
        prov, mdl, eff = self._model_state
        self._run_js(f"setPillModelState({json.dumps(prov)}, {json.dumps(mdl)}, {json.dumps(eff)})")
        if self._mode != "island":
            self._run_js(f"setMode({json.dumps(self._mode)})")
        for stmt in self._pending_js:
            self.view.page().runJavaScript(stmt)
        self._pending_js.clear()

    def set_bar_style(self, style: str) -> None:
        clean = (style or "pet").strip().lower()
        if clean not in {"island", "pet"}:
            clean = "pet"
        self._bar_style = clean
        self._run_js(f"setBarStyle({json.dumps(clean)})")
        self._resize_for_mode(self._mode, recenter=False)

    def set_display_access(self, enabled: bool) -> None:
        self._run_js(f"setDisplayAccess({json.dumps(bool(enabled))})")

    def set_model_state(self, provider: str, model: str, effort: str) -> None:
        self._model_state = (str(provider or "auto"), str(model or ""), str(effort or "low"))
        self._run_js(f"setPillModelState({json.dumps(self._model_state[0])}, {json.dumps(self._model_state[1])}, {json.dumps(self._model_state[2])})")

    def set_discovered_models(self, models: list[dict]) -> None:
        self._discovered_models = list(models or [])
        self._run_js(f"setPillModels({json.dumps(self._discovered_models)})")

    def _sync_flags(self) -> None:
        payload = json.dumps(
            {
                "agent_name": self._agent_name,
                "stealth": self._stealth,
                "tts": self._tts_enabled,
                "meeting": self._meeting_audio,
                "dictation": self._dictation,
                "conversation": self._conversation,
                "agent_mode": self._agent_mode,
                "ref_count": self._ref_count,
                "idle_remaining_sec": self._idle_remaining_sec,
                "idle_warning": self._idle_warning,
                "mic_on": self._mic_on,
                "listening": self._listening,
                "thinking": self._thinking,
                "speaking": self._speaking,
            }
        )
        self._run_js(f"updateFlags({payload})")

    def _resize_for_mode(self, mode: str, height_hint: int | None = None, recenter: bool = True) -> None:
        show_sub = bool(self._subtitles_enabled and getattr(self, "_has_subtitle", False))
        slot_h = 68 if show_sub else 41
        if mode in {"island", "listening", "thinking"} and getattr(self, "_bar_style", "pet") == "pet":
            w, h = (356, 56 + slot_h) if show_sub else (114, 88)
        elif mode == "island":
            w, h = (356 if show_sub else 196), 38 + slot_h
        elif mode == "listening":
            # Same capsule pill shape, slightly wider for Siri wave + agent countdown text (no tall circle!)
            w, h = (356 if show_sub else 256), 42 + slot_h
        elif mode == "thinking":
            w, h = (356 if show_sub else 306), 44 + slot_h
        else:
            w = 456
            h = max(192, min(560, height_hint or 212))

        if self.width() == w and self.height() == h:
            return

        # Keep a stable center anchor when expanding/collapsing near screen edges so clamping never drifts X.
        if not hasattr(self, "_saved_anchor_x"):
            self._saved_anchor_x: int | None = None
        anchor: int | None = None
        if self.isVisible():
            if show_sub and self._saved_anchor_x is None:
                self._saved_anchor_x = self.x() + self.width() // 2
            elif not show_sub and self._saved_anchor_x is not None:
                anchor = self._saved_anchor_x
                self._saved_anchor_x = None
            else:
                anchor = self.x() + self.width() // 2

        self.setFixedSize(w, h)
        if recenter and anchor is not None:
            screen = self._target_screen()
            if screen:
                area = screen.availableGeometry()
                nx = max(area.x(), min(area.right() - w, anchor - w // 2))
                if nx != self.x():
                    self.move(nx, self.y())

    def _target_screen(self):
        displays = ScreenCapture.list_displays()
        screens = QGuiApplication.screens()
        # Default target_monitor=1 should prefer primary monitor if Display 1 is a secondary monitor
        target_idx = int(self._target_monitor or 1)
        if target_idx == 1 and displays:
            prim = next((d for d in displays if d.is_primary), None)
            if prim is not None:
                target_idx = prim.index
        screen, _ = match_qt_screen(target_idx, displays, screens)
        return screen or QGuiApplication.primaryScreen()

    def ensure_on_screen(self) -> None:
        """Clamp companion coordinates strictly inside target_monitor (or cursor's monitor / primary)."""
        screen = self._target_screen()
        if screen is None:
            from PySide6.QtGui import QCursor
            screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        if screen is None:
            return
        area = screen.availableGeometry()
        cx = self.x() + self.width() // 2
        cy = self.y() + self.height() // 2
        if area.contains(cx, cy):
            nx = max(area.x(), min(area.right() - self.width() + 1, self.x()))
            ny = max(area.y(), min(area.bottom() - self.height() + 1, self.y()))
            if nx != self.x() or ny != self.y():
                self.move(nx, ny)
        else:
            nx = area.x() + (area.width() - self.width()) // 2
            ny = area.y() + 8
            self.move(nx, ny)

    def _place_default(self) -> None:
        screen = self._target_screen()
        if not screen:
            return
        area = screen.availableGeometry()
        x = area.x() + (area.width() - self.width()) // 2
        y = area.y() + 4
        self.move(x, y)

    def place_on_monitor(self, monitor_index: int) -> None:
        self._target_monitor = max(1, int(monitor_index or 1))
        self._place_default()

    def place_at(self, x: int | None, y: int | None, monitor_index: int = 1) -> None:
        self._target_monitor = max(1, int(monitor_index or 1))
        if x is not None and y is not None:
            for scr in QGuiApplication.screens():
                if scr.availableGeometry().contains(x + self.width() // 2, y + 16):
                    self.move(x, y)
                    return
        self._place_default()

    def recover_visible(self) -> None:
        """Reliably bring the companion back on-screen, on-top, and capture-excluded (Ctrl+Space / tray)."""
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        self.ensure_on_screen()
        self.showNormal()
        self.raise_()
        self.activateWindow()
        set_capture_excluded(int(self.winId()), self._stealth)

    @property
    def current_mode(self) -> str:
        return self._mode

    def set_agent_name(self, name: str) -> None:
        self._agent_name = (name or "").strip() or "Veil"
        self._sync_flags()

    def set_agent_mode(self, active: bool) -> None:
        self._agent_mode = bool(active)
        self._sync_flags()

    def set_ref_count(self, count: int) -> None:
        self._ref_count = max(0, int(count or 0))
        self._sync_flags()

    def set_mic_active(self, active: bool) -> None:
        self._mic_on = active
        if not active:
            self._listening = False
        self._sync_flags()

    def set_voice_state(self, status: str) -> None:
        """Sync companion orb & pill strictly with real backend voice state: idle|connecting|listening|speaking|dictating."""
        st = (status or "idle").strip().lower()
        prev_st = getattr(self, "_voice_state", None)
        if st == prev_st:
            return
        self._voice_state = st
        if st == "listening":
            self._mic_on = True
            self._dictation = False
            self._speaking = False
            if prev_st != "speaking" or not self._listening:
                self.set_listening(True)
            else:
                self._sync_flags()
        elif st == "speaking":
            self._mic_on = True
            self._dictation = False
            self._speaking = True
            if prev_st != "listening" or not self._listening:
                self.set_listening(True)
            else:
                self._sync_flags()
        elif st == "connecting":
            self._mic_on = True
            self._dictation = False
            self._speaking = False
            self._listening = False
            self.set_thinking(True, "Connecting…")
        elif st == "dictating":
            self._mic_on = False
            self._dictation = True
            self._speaking = False
            self._listening = False
            self.set_thinking(False, "")
        else:
            self._mic_on = False
            self._dictation = False
            self._speaking = False
            self.set_listening(False)
        self._run_js(f"if (typeof setVoiceState === 'function') setVoiceState({json.dumps(st)})")

    def open_popover(self) -> None:
        self._card_opened_by_user = True
        self._mode = "popover"
        self._resize_for_mode("popover")
        self._run_js("setMode('popover')")
        self.activateWindow()

    def collapse_to_island(self) -> None:
        self._card_opened_by_user = False
        target = "listening" if self._listening else "island"
        self._mode = target
        self._resize_for_mode(target)
        self._run_js(f"setMode({json.dumps(target)})")

    def focus_input(self) -> None:
        self.open_popover()
        QTimer.singleShot(70, lambda: self._run_js("document.getElementById('cmdInput').focus()"))

    def _on_js_mode_changed(self, mode: str) -> None:
        self._mode = mode
        if mode in ("popover", "reply"):
            self._card_opened_by_user = True
        elif mode == "island":
            self._card_opened_by_user = False
        self._resize_for_mode(mode)

    def _on_content_height(self, height: int) -> None:
        if self._mode in ("popover", "reply"):
            self._resize_for_mode(self._mode, height_hint=height, recenter=False)

    def _on_dragged(self, dx: int, dy: int) -> None:
        self.move(self.x() + dx, self.y() + dy)

    def _on_drag_ended(self) -> None:
        self.position_changed.emit(self.x(), self.y())

    def set_stealth(self, enabled: bool) -> bool:
        self._stealth = bool(enabled)
        ok = True
        if self.isVisible():
            ok = set_capture_excluded(int(self.winId()), self._stealth)
        self._sync_flags()
        return ok

    def set_stealth_state(self, enabled: bool) -> bool:
        return self.set_stealth(enabled)

    def set_tts_state(self, enabled: bool) -> None:
        self._tts_enabled = enabled
        self._sync_flags()

    def set_meeting_audio_state(self, enabled: bool) -> None:
        self._meeting_audio = enabled
        self._sync_flags()

    def set_dictation_state(self, enabled: bool) -> None:
        self._dictation = enabled
        self._sync_flags()

    def set_conversation_state(self, enabled: bool) -> None:
        self._conversation = enabled
        if not enabled:
            self._idle_remaining_sec = None
            self._idle_warning = False
        self._sync_flags()

    def set_idle_countdown(self, remaining_sec: int | None, warning: bool = False) -> None:
        val = max(0, int(remaining_sec)) if remaining_sec is not None else None
        if val == self._idle_remaining_sec and bool(warning) == self._idle_warning:
            return
        self._idle_remaining_sec = val
        self._idle_warning = bool(warning)
        self._sync_flags()

    def set_subtitles_enabled(self, enabled: bool) -> None:
        self._subtitles_enabled = bool(enabled)
        self._run_js(f"setSubtitlesEnabled({json.dumps(self._subtitles_enabled)})")
        if not self._subtitles_enabled:
            self.clear_subtitle()

    def clear_subtitle(self) -> None:
        self._subtitle_timer.stop()
        self._has_subtitle = False
        self._run_js("setSpeakingSubtitle(false, '')")
        self._resize_for_mode(self._mode)

    def show_subtitle(self, text: str, *, speaking: bool = False, auto_hide_ms: int = 8000) -> None:
        clean = (text or "").strip()
        if not self._subtitles_enabled or not clean:
            self.clear_subtitle()
            return
        self._subtitle_timer.stop()
        self._has_subtitle = True
        self._run_js(f"setSpeakingSubtitle({json.dumps(bool(speaking))}, {json.dumps(clean)})")
        self._resize_for_mode(self._mode)
        if not speaking and auto_hide_ms > 0:
            self._subtitle_timer.start(int(auto_hide_ms))

    def show_live_transcript(self, text: str) -> None:
        clean = (text or "").strip()
        if self._speaking or not self._subtitles_enabled:
            return
        self._has_subtitle = bool(clean)
        prefix = "Dictating: " if self._dictation else "Heard: "
        self._run_js(
            f"setSpeakingSubtitle({json.dumps(bool(clean))}, {json.dumps(prefix + clean if clean else '')})"
        )
        self._resize_for_mode(self._mode)

    def set_speaking(self, speaking: bool, text: str = "") -> None:
        self._speaking = speaking
        clean = (text or "").strip()
        show = bool(speaking and clean and self._subtitles_enabled)
        self._has_subtitle = show
        self._run_js(f"setSpeakingSubtitle({json.dumps(show)}, {json.dumps(clean if show else '')})")
        self._resize_for_mode(self._mode)
        self._sync_flags()

    def set_listening(self, listening: bool) -> None:
        self._listening = listening
        if listening:
            self._thinking = False
        if self._card_opened_by_user:
            if self._mode not in ("popover", "reply"):
                self._mode = "reply" if self._last_reply else "popover"
                self._resize_for_mode(self._mode)
                self._run_js(f"setMode({json.dumps(self._mode)})")
            self._sync_flags()
            return

        if listening:
            self._mode = "listening"
            self._resize_for_mode("listening")
            self._run_js("setMode('listening')")
        elif not self._thinking:
            self._mode = "island"
            self._resize_for_mode("island")
            self._run_js("setMode('island')")
        self._sync_flags()

    def set_thinking(self, thinking: bool, status_text: str = "Looking into it…") -> None:
        self._thinking = thinking
        if self._card_opened_by_user:
            if self._mode not in ("popover", "reply"):
                self._mode = "reply" if self._last_reply else "popover"
                self._resize_for_mode(self._mode)
                self._run_js(f"setMode({json.dumps(self._mode)})")
            self._sync_flags()
            self._run_js(
                f"setCardStatus({json.dumps(thinking)}, {json.dumps(self._listening)}, {json.dumps(status_text)})"
            )
            return

        if thinking:
            self._mode = "thinking"
            self._resize_for_mode("thinking")
            self._run_js(f"setMode('thinking', {json.dumps(status_text)})")
        elif self._listening:
            self._mode = "listening"
            self._resize_for_mode("listening")
            self._run_js("setMode('listening')")
        else:
            self._mode = "island"
            self._resize_for_mode("island")
            self._run_js("setMode('island')")
        self._sync_flags()

    def set_audio_level(self, level: float) -> None:
        if self._listening:
            self._run_js(f"setAudioLevel({float(level):.3f})")

    def show_meeting_caption(self, text: str) -> None:
        self._last_meeting = text.strip()
        self._run_js(f"setMeetingCaption({json.dumps(self._last_meeting)})")

    def show_reply(self, text: str, open_card: bool | None = None) -> None:
        self._last_reply = text.strip()
        self._thinking = False
        should_open = self._card_opened_by_user if open_card is None else open_card
        if self._last_reply and should_open:
            self._mode = "reply"
            self._resize_for_mode("reply")
            self._run_js(f"setReply({json.dumps(self._last_reply)}, true)")
        else:
            target_mode = "listening" if self._listening else "island"
            mode_changed = self._mode != target_mode
            self._mode = target_mode
            if mode_changed:
                self._resize_for_mode(target_mode)
            self._run_js(f"setReply({json.dumps(self._last_reply)}, false)")
            if mode_changed:
                self._run_js(f"setMode({json.dumps(target_mode)})")
        self._sync_flags()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        set_capture_excluded(int(self.winId()), self._stealth)

    def closeEvent(self, event) -> None:  # noqa: N802
        self._run_js("stopSiriBarLoop()")
        super().closeEvent(event)
