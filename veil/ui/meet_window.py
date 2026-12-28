"""Translucent stealth-protected Meet & Mock Interview answer overlay window."""

from __future__ import annotations

import json

from PySide6.QtCore import QObject, Qt, Signal, Slot
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QSizeGrip, QVBoxLayout, QWidget

from ..win32.dpi import match_qt_screen
from ..win32.screen import ScreenCapture
from ..win32.stealth import set_capture_excluded
from .meet_html import MEET_HTML
from .web import inject_webchannel


class _MeetBridge(QObject):
    ready = Signal()
    ask_req = Signal(str)
    toggle_display_req = Signal()
    toggle_mic_req = Signal()
    toggle_speaker_req = Signal()
    toggle_tts_req = Signal()
    toggle_interval_req = Signal()
    snap_solve_req = Signal()
    select_device_req = Signal(str)
    hide_req = Signal()
    quit_req = Signal()
    dragged = Signal(int, int)
    resized = Signal(str, int, int)

    @Slot()
    def on_ready(self) -> None:
        self.ready.emit()

    @Slot(str)
    def on_ask(self, text: str) -> None:
        self.ask_req.emit(text)

    @Slot()
    def on_toggle_display(self) -> None:
        self.toggle_display_req.emit()

    @Slot()
    def on_toggle_mic(self) -> None:
        self.toggle_mic_req.emit()

    @Slot()
    def on_toggle_speaker(self) -> None:
        self.toggle_speaker_req.emit()

    @Slot()
    def on_toggle_tts(self) -> None:
        self.toggle_tts_req.emit()

    @Slot()
    def on_toggle_interval(self) -> None:
        self.toggle_interval_req.emit()

    @Slot()
    def on_snap_solve(self) -> None:
        self.snap_solve_req.emit()

    @Slot(str)
    def on_select_device(self, device_name: str) -> None:
        self.select_device_req.emit(device_name)

    @Slot()
    def on_hide(self) -> None:
        self.hide_req.emit()

    @Slot()
    def on_quit(self) -> None:
        self.quit_req.emit()

    @Slot(int, int)
    def on_drag(self, dx: int, dy: int) -> None:
        self.dragged.emit(dx, dy)

    @Slot(str, int, int)
    def on_resize(self, edge: str, dx: int, dy: int) -> None:
        self.resized.emit(edge, dx, dy)


class MeetWindow(QWidget):
    """Translucent dark-glass floating card showing structured fast answers during Meet Mode."""

    ask_question = Signal(str)
    toggle_display_access = Signal()
    toggle_meet_mic = Signal()
    toggle_meet_speaker = Signal()
    toggle_meet_tts = Signal()
    toggle_interval_record = Signal()
    snap_solve = Signal()
    audio_device_changed = Signal(str)
    quit_requested = Signal()

    def __init__(
        self,
        stealth_enabled: bool = True,
        monitor_index: int = 1,
        agent_name: str = "Veil",
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._stealth = stealth_enabled
        self._target_monitor = max(1, int(monitor_index or 1))
        self._agent_name = (agent_name or "").strip() or "Veil"
        self._page_ready = False
        self._pending_js: list[str] = []

        self.setWindowTitle("Veil Meet Copilot")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMinimumSize(380, 360)
        self.resize(520, 560)
        self._place_corner()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.view = QWebEngineView(self)
        self.view.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.view.setStyleSheet("background: transparent;")
        self.view.page().setBackgroundColor(QColor(0, 0, 0, 0))
        self.view.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)

        self._bridge = _MeetBridge(self)
        self._channel = QWebChannel(self.view.page())
        self._channel.registerObject("meetBridge", self._bridge)
        self.view.page().setWebChannel(self._channel)

        self._bridge.ready.connect(self._on_ready)
        self._bridge.ask_req.connect(self.ask_question.emit)
        self._bridge.toggle_display_req.connect(self.toggle_display_access.emit)
        self._bridge.toggle_mic_req.connect(self.toggle_meet_mic.emit)
        self._bridge.toggle_speaker_req.connect(self.toggle_meet_speaker.emit)
        self._bridge.toggle_tts_req.connect(self.toggle_meet_tts.emit)
        self._bridge.toggle_interval_req.connect(self.toggle_interval_record.emit)
        self._bridge.snap_solve_req.connect(self.snap_solve.emit)
        self._bridge.select_device_req.connect(self.audio_device_changed.emit)
        self._bridge.hide_req.connect(self.hide)
        self._bridge.quit_req.connect(self.quit_requested.emit)
        self._bridge.dragged.connect(lambda dx, dy: self.move(self.x() + dx, self.y() + dy))
        self._bridge.resized.connect(self._apply_edge_resize)

        self.view.setHtml(inject_webchannel(MEET_HTML))
        layout.addWidget(self.view)
        self._grip = QSizeGrip(self)
        self._grip.setFixedSize(18, 18)
        self._grip.setCursor(Qt.CursorShape.ArrowCursor)
        self._grip.setStyleSheet("background: transparent;")

    def _apply_edge_resize(self, edge: str, dx: int, dy: int) -> None:
        g = self.geometry()
        min_w, min_h = self.minimumWidth(), self.minimumHeight()
        x, y, w, h = g.x(), g.y(), g.width(), g.height()
        if "r" in edge:
            w = max(min_w, w + dx)
        if "b" in edge:
            h = max(min_h, h + dy)
        if "l" in edge:
            new_w = max(min_w, w - dx)
            x += w - new_w
            w = new_w
        if "t" in edge:
            new_h = max(min_h, h - dy)
            y += h - new_h
            h = new_h
        self.setGeometry(x, y, w, h)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if hasattr(self, "_grip"):
            self._grip.move(self.width() - self._grip.width() - 4, self.height() - self._grip.height() - 4)
            self._grip.raise_()

    def _run_js(self, code: str) -> None:
        if self._page_ready:
            self.view.page().runJavaScript(code)
        else:
            self._pending_js.append(code)

    def _on_ready(self) -> None:
        self._page_ready = True
        self._run_js(f"setAgentName({json.dumps(self._agent_name)})")
        for stmt in self._pending_js:
            self.view.page().runJavaScript(stmt)
        self._pending_js.clear()

    def _place_corner(self) -> None:
        displays = ScreenCapture.list_displays()
        screens = QGuiApplication.screens()
        screen, _ = match_qt_screen(self._target_monitor, displays, screens)
        screen = screen or QGuiApplication.primaryScreen()
        if not screen:
            return
        area = screen.availableGeometry()
        x = area.right() - self.width() - 16
        y = area.y() + 62
        self.move(max(area.x(), x), max(area.y(), y))

    def set_target_monitor(self, monitor_index: int) -> None:
        self._target_monitor = max(1, int(monitor_index or 1))
        self._place_corner()

    def set_stealth(self, enabled: bool) -> bool:
        self._stealth = bool(enabled)
        if self.isVisible():
            return set_capture_excluded(int(self.winId()), self._stealth)
        return True

    def set_agent_name(self, name: str) -> None:
        self._agent_name = (name or "").strip() or "Veil"
        self._run_js(f"setAgentName({json.dumps(self._agent_name)})")

    def set_heard(self, text: str) -> None:
        self._run_js(f"setHeard({json.dumps(text)})")

    def set_audio_devices(self, devices: list[dict], selected: str = "auto") -> None:
        self._run_js(f"setAudioDevices({json.dumps(devices or [])}, {json.dumps(selected or 'auto')})")

    def set_audio_level(self, level: float, device_name: str = "") -> None:
        self._run_js(f"setAudioLevel({float(level):.3f}, {json.dumps(device_name or '')})")

    def set_stt_notice(self, text: str) -> None:
        self._run_js(f"setSttNotice({json.dumps(text or '')})")

    def set_display_access(self, enabled: bool) -> None:
        self._run_js(f"setDisplayAccess({json.dumps(bool(enabled))})")

    def set_audio_toggles(self, mic_on: bool, speaker_on: bool, recording: bool, tts_on: bool = False) -> None:
        self._run_js(
            f"setAudioToggles({json.dumps(bool(mic_on))}, {json.dumps(bool(speaker_on))}, {json.dumps(bool(recording))}, {json.dumps(bool(tts_on))})"
        )

    def set_status(self, text: str, busy: bool = False) -> None:
        self._run_js(f"setStatus({json.dumps(text)}, {json.dumps(busy)})")

    def show_answer(self, question: str, answer: str) -> None:
        self._run_js(f"setAnswer({json.dumps(question)}, {json.dumps(answer)})")
        self._run_js('setStatus("Listening Audio", false)')
        if not self.isVisible():
            self.show()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        set_capture_excluded(int(self.winId()), self._stealth)
