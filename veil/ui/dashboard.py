"""Stealth-protected Antigravity-style Workspace Panel (Chat, Plugins, Dictate-to-Chat & Built-in Browser)."""

from __future__ import annotations

import json
from dataclasses import asdict

from PySide6.QtCore import QObject, Qt, Signal, Slot
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QSplitter, QVBoxLayout, QWidget

from ..history import ActivityStore
from ..plugins import PluginStore
from ..win32.stealth import set_capture_excluded
from .browser_pane import VeilBrowserPane
from .dashboard_html import DASHBOARD_HTML
from .web import inject_webchannel


class _DashboardBridge(QObject):
    ready = Signal()
    refresh_req = Signal()
    clear_req = Signal()
    delete_entry_req = Signal(str)
    send_msg_req = Signal(str)
    new_chat_req = Signal()
    close_req = Signal()
    toggle_browser_pane_req = Signal()
    toggle_chat_dictation_req = Signal()
    add_plugin_req = Signal(str)
    toggle_plugin_req = Signal(str)
    delete_plugin_req = Signal(str)
    dragged = Signal(int, int)

    @Slot()
    def on_ready(self) -> None:
        self.ready.emit()

    @Slot()
    def on_refresh(self) -> None:
        self.refresh_req.emit()

    @Slot()
    def on_clear(self) -> None:
        self.clear_req.emit()

    @Slot(str)
    def on_delete_entry(self, entry_id: str) -> None:
        self.delete_entry_req.emit(entry_id)

    @Slot(str)
    def on_send_message(self, text: str) -> None:
        self.send_msg_req.emit(text)

    @Slot()
    def on_new_chat(self) -> None:
        self.new_chat_req.emit()

    @Slot()
    def on_close(self) -> None:
        self.close_req.emit()

    @Slot()
    def on_toggle_browser_pane(self) -> None:
        self.toggle_browser_pane_req.emit()

    @Slot()
    def on_toggle_chat_dictation(self) -> None:
        self.toggle_chat_dictation_req.emit()

    @Slot(str)
    def on_add_plugin(self, payload: str) -> None:
        self.add_plugin_req.emit(payload)

    @Slot(str)
    def on_toggle_plugin(self, plugin_id: str) -> None:
        self.toggle_plugin_req.emit(plugin_id)

    @Slot(str)
    def on_delete_plugin(self, plugin_id: str) -> None:
        self.delete_plugin_req.emit(plugin_id)

    @Slot(int, int)
    def on_drag(self, dx: int, dy: int) -> None:
        self.dragged.emit(dx, dy)


class DashboardDialog(QWidget):
    """Antigravity-style Veil Workspace combining Chat, Universal Plugins, Dictation, and Built-in Browser."""

    send_message = Signal(str)
    new_chat_requested = Signal()
    browser_control_changed = Signal(bool)
    browser_pane_changed = Signal(bool)
    chat_dictation_toggled = Signal()
    plugins_changed = Signal()

    def __init__(
        self,
        store: ActivityStore,
        plugin_store: PluginStore | None = None,
        stealth_enabled: bool = True,
        agent_name: str = "Veil",
        allow_browser_control: bool = False,
        show_browser_pane: bool = False,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._store = store
        self.plugin_store = plugin_store or PluginStore()
        self._stealth = stealth_enabled
        self._agent_name = (agent_name or "").strip() or "Veil"
        self._page_ready = False
        self._busy = False
        self._chat_dictating = False

        self.setWindowTitle("Veil Workspace")
        self.setWindowFlags(
            Qt.WindowType.Window
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setStyleSheet("background: #0A0D16;")
        self.resize(1180 if show_browser_pane else 940, 690)
        screen = QGuiApplication.primaryScreen()
        if screen:
            area = screen.availableGeometry()
            self.move(
                area.x() + max(16, (area.width() - self.width()) // 2),
                area.y() + max(20, (area.height() - self.height()) // 2),
            )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.splitter.setHandleWidth(1)
        self.splitter.setStyleSheet("QSplitter::handle { background: rgba(255,255,255,0.10); }")

        self.view = QWebEngineView(self.splitter)
        self.view.page().setBackgroundColor(QColor("#0A0D16"))
        self.view.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)

        self.browser_pane = VeilBrowserPane(allow_control=allow_browser_control, parent=self.splitter)
        self.browser_pane.setVisible(bool(show_browser_pane))
        self.browser_pane.control_toggled.connect(self._on_browser_control_toggled)
        self.browser_pane.close_requested.connect(lambda: self.set_browser_pane_visible(False))

        self.splitter.addWidget(self.view)
        self.splitter.addWidget(self.browser_pane)
        self.splitter.setSizes([680, 500])

        self._bridge = _DashboardBridge(self)
        self._channel = QWebChannel(self.view.page())
        self._channel.registerObject("dashBridge", self._bridge)
        self.view.page().setWebChannel(self._channel)

        self._bridge.ready.connect(self._on_ready)
        self._bridge.refresh_req.connect(self.refresh)
        self._bridge.clear_req.connect(self._clear)
        self._bridge.delete_entry_req.connect(self._delete_entry)
        self._bridge.send_msg_req.connect(self.send_message.emit)
        self._bridge.new_chat_req.connect(self._on_new_chat)
        self._bridge.close_req.connect(self.hide)
        self._bridge.toggle_browser_pane_req.connect(self.toggle_browser_pane)
        self._bridge.toggle_chat_dictation_req.connect(self.chat_dictation_toggled.emit)
        self._bridge.add_plugin_req.connect(self._on_add_plugin)
        self._bridge.toggle_plugin_req.connect(self._on_toggle_plugin)
        self._bridge.delete_plugin_req.connect(self._on_delete_plugin)
        self._bridge.dragged.connect(lambda dx, dy: self.move(self.x() + dx, self.y() + dy))

        self.view.setHtml(inject_webchannel(DASHBOARD_HTML))
        layout.addWidget(self.splitter)

    def _on_ready(self) -> None:
        self._page_ready = True
        self.set_agent_name(self._agent_name)
        self.set_busy(self._busy)
        self.set_chat_dictation_state(self._chat_dictating)
        self._sync_browser_ui()
        self.refresh_plugins()
        self.refresh()

    def _on_browser_control_toggled(self, allowed: bool) -> None:
        self._sync_browser_ui()
        self.browser_control_changed.emit(allowed)

    def _sync_browser_ui(self) -> None:
        if self._page_ready:
            self.view.page().runJavaScript(
                f"setBrowserState({json.dumps(self.browser_pane.isVisible())}, {json.dumps(self.browser_pane.is_control_allowed)})"
            )

    def toggle_browser_pane(self) -> None:
        self.set_browser_pane_visible(not self.browser_pane.isVisible())

    def set_browser_pane_visible(self, visible: bool) -> None:
        vis = bool(visible)
        self.browser_pane.setVisible(vis)
        if vis and self.width() < 1100:
            self.resize(1180, self.height())
            self.splitter.setSizes([680, 500])
        elif not vis and self.width() > 1060:
            self.resize(940, self.height())
        self._sync_browser_ui()
        self.browser_pane_changed.emit(vis)

    def set_browser_control_allowed(self, allowed: bool) -> None:
        self.browser_pane.set_allow_control(allowed)
        self._sync_browser_ui()

    def set_chat_dictation_state(self, active: bool) -> None:
        self._chat_dictating = bool(active)
        if self._page_ready:
            self.view.page().runJavaScript(f"setChatDictationState({json.dumps(self._chat_dictating)})")

    def set_chat_dictation_preview(self, text: str) -> None:
        if self._page_ready and self._chat_dictating:
            self.view.page().runJavaScript(f"setChatDictationPreview({json.dumps(text)})")

    def append_chat_dictation(self, text: str) -> None:
        if self._page_ready:
            self.view.page().runJavaScript(f"appendChatDictation({json.dumps(text)})")

    def set_agent_name(self, name: str) -> None:
        self._agent_name = (name or "").strip() or "Veil"
        if self._page_ready:
            self.view.page().runJavaScript(f"setAgentName({json.dumps(self._agent_name)})")

    def set_busy(self, busy: bool, status_text: str = "Thinking…") -> None:
        self._busy = busy
        if self._page_ready:
            self.view.page().runJavaScript(f"setBusy({json.dumps(busy)}, {json.dumps(status_text)})")

    def set_stealth(self, enabled: bool) -> None:
        self._stealth = enabled
        if self.isVisible():
            set_capture_excluded(int(self.winId()), enabled)

    def refresh_plugins(self) -> None:
        if not self._page_ready:
            return
        payload = [asdict(p) for p in self.plugin_store.list_plugins()]
        self.view.page().runJavaScript(f"renderPlugins({json.dumps(payload)})")

    def _on_add_plugin(self, raw_json: str) -> None:
        try:
            data = json.loads(raw_json)
        except json.JSONDecodeError:
            return
        if not isinstance(data, dict) or not str(data.get("name") or "").strip():
            return
        self.plugin_store.upsert_plugin(
            name=str(data.get("name") or ""),
            description=str(data.get("description") or ""),
            instructions=str(data.get("instructions") or ""),
            command=str(data.get("command") or ""),
            enabled=True,
        )
        self.refresh_plugins()
        self.plugins_changed.emit()

    def _on_toggle_plugin(self, plugin_id: str) -> None:
        self.plugin_store.toggle_plugin(plugin_id)
        self.refresh_plugins()
        self.plugins_changed.emit()

    def _on_delete_plugin(self, plugin_id: str) -> None:
        self.plugin_store.delete_plugin(plugin_id)
        self.refresh_plugins()
        self.plugins_changed.emit()

    def refresh(self) -> None:
        if not self._page_ready:
            return
        # Chronological oldest -> newest for natural chat window flow
        entries = [asdict(e) for e in reversed(self._store.list_entries())]
        self.view.page().runJavaScript(f"render({json.dumps(entries)})")

    def _delete_entry(self, entry_id: str) -> None:
        if self._store.delete_entry(entry_id):
            self.refresh()

    def _clear(self) -> None:
        self._store.clear()
        self.new_chat_requested.emit()
        self.refresh()

    def _on_new_chat(self) -> None:
        self.new_chat_requested.emit()
        if self._page_ready:
            self.view.page().runJavaScript("focusComposer()")

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        set_capture_excluded(int(self.winId()), self._stealth)
        self._sync_browser_ui()
        self.refresh_plugins()
        self.refresh()
