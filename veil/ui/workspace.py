"""Stealth-protected Veil CLI Harness Workspace Window (PySide6 + QWebEngineView + QWebChannel)."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Qt, Signal, Slot
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QSizeGrip, QVBoxLayout, QWidget

from ..config import VeilConfig
from ..win32.stealth import set_capture_excluded
from .web import inject_webchannel
from .workspace_html import WORKSPACE_HTML


class _WorkspaceBridge(QObject):
    ready = Signal()
    send_req = Signal(str)
    cancel_req = Signal()
    new_session_req = Signal()
    select_thread_req = Signal(str)
    set_provider_req = Signal(str)
    set_model_req = Signal(str)
    set_exec_mode_req = Signal(str)
    set_theme_req = Signal(str)
    launch_voice_req = Signal(str)
    toggle_meet_req = Signal()
    toggle_stealth_req = Signal()
    pick_ws_req = Signal()
    clear_ws_req = Signal()
    sync_veil_mcp_req = Signal()
    install_catalog_mcp_req = Signal(str)
    install_custom_mcp_req = Signal(str, str, str)
    remove_mcp_req = Signal(str)
    save_context_req = Signal(str)
    save_settings_req = Signal(str)
    test_call_req = Signal()
    minimize_req = Signal()
    maximize_req = Signal()
    close_req = Signal()
    dragged = Signal(int, int)

    @Slot()
    def on_ready(self) -> None: self.ready.emit()
    @Slot(str)
    def on_send(self, text: str) -> None: self.send_req.emit(text)
    @Slot()
    def on_cancel(self) -> None: self.cancel_req.emit()
    @Slot()
    def on_new_session(self) -> None: self.new_session_req.emit()
    @Slot(str)
    def on_select_thread(self, tid: str) -> None: self.select_thread_req.emit(tid)
    @Slot(str)
    def on_set_provider(self, prov: str) -> None: self.set_provider_req.emit(prov)
    @Slot(str)
    def on_set_model(self, model: str) -> None: self.set_model_req.emit(model)
    @Slot(str)
    def on_set_exec_mode(self, mode: str) -> None: self.set_exec_mode_req.emit(mode)
    @Slot(str)
    def on_set_theme(self, style: str) -> None: self.set_theme_req.emit(style)
    @Slot(str)
    def on_launch_voice(self, preset: str) -> None: self.launch_voice_req.emit(preset)
    @Slot()
    def on_toggle_meet(self) -> None: self.toggle_meet_req.emit()
    @Slot()
    def on_toggle_stealth(self) -> None: self.toggle_stealth_req.emit()
    @Slot()
    def on_pick_workspace(self) -> None: self.pick_ws_req.emit()
    @Slot()
    def on_clear_workspace(self) -> None: self.clear_ws_req.emit()
    @Slot()
    def on_sync_veil_mcp(self) -> None: self.sync_veil_mcp_req.emit()
    @Slot(str)
    def on_install_catalog_mcp(self, cid: str) -> None: self.install_catalog_mcp_req.emit(cid)
    @Slot(str, str, str)
    def on_install_custom_mcp(self, name: str, cmd: str, args: str) -> None: self.install_custom_mcp_req.emit(name, cmd, args)
    @Slot(str)
    def on_remove_mcp(self, name: str) -> None: self.remove_mcp_req.emit(name)
    @Slot(str)
    def on_save_context(self, payload: str) -> None: self.save_context_req.emit(payload)
    @Slot(str)
    def on_save_settings(self, payload: str) -> None: self.save_settings_req.emit(payload)
    @Slot()
    def on_test_call(self) -> None: self.test_call_req.emit()
    @Slot()
    def on_minimize(self) -> None: self.minimize_req.emit()
    @Slot()
    def on_maximize(self) -> None: self.maximize_req.emit()
    @Slot()
    def on_close(self) -> None: self.close_req.emit()
    @Slot(int, int)
    def on_drag(self, dx: int, dy: int) -> None: self.dragged.emit(dx, dy)


class WorkspaceWindow(QWidget):
    """Main stealth-capable Veil CLI Harness window."""

    ready_loaded = Signal()
    send_prompt = Signal(str)
    cancel_requested = Signal()
    new_session_requested = Signal()
    thread_selected = Signal(str)
    provider_changed = Signal(str)
    model_changed = Signal(str)
    exec_mode_changed = Signal(str)
    theme_changed = Signal(str)
    voice_launch_requested = Signal(str)
    meet_toggled = Signal()
    stealth_toggled = Signal()
    workspace_changed = Signal(str)
    sync_mcp_requested = Signal()
    install_catalog_mcp = Signal(str)
    install_custom_mcp = Signal(str, str, str)
    remove_mcp = Signal(str)
    context_saved = Signal(dict)
    settings_saved = Signal(dict)
    test_call_requested = Signal()

    def __init__(self, config: VeilConfig, parent=None) -> None:
        super().__init__(parent)
        self._stealth = bool(config.stealth_capture)
        self._ws_dir = config.workspace_dir or ""
        self._page_ready = False

        self.setWindowTitle("Veil · CLI Harness")
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
        self.setStyleSheet("background:#09090B;")
        self.setMinimumSize(940, 660)
        self.resize(max(980, int(config.dashboard_width or 1060)), max(680, int(config.dashboard_height or 720)))
        scr = QGuiApplication.primaryScreen()
        if scr:
            g = scr.availableGeometry()
            self.move(g.x() + max(20, (g.width() - self.width()) // 2), g.y() + max(20, (g.height() - self.height()) // 2))

        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(0)

        self.view = QWebEngineView(self)
        self.view.page().setBackgroundColor(QColor("#09090B"))
        self.view.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)

        self._bridge = _WorkspaceBridge(self)
        self._channel = QWebChannel(self.view.page())
        self._channel.registerObject("veilBridge", self._bridge)
        self.view.page().setWebChannel(self._channel)

        self._bridge.ready.connect(self._on_ready)
        self._bridge.send_req.connect(self.send_prompt.emit)
        self._bridge.cancel_req.connect(self.cancel_requested.emit)
        self._bridge.new_session_req.connect(self.new_session_requested.emit)
        self._bridge.select_thread_req.connect(self.thread_selected.emit)
        self._bridge.set_provider_req.connect(self.provider_changed.emit)
        self._bridge.set_model_req.connect(self.model_changed.emit)
        self._bridge.set_exec_mode_req.connect(self.exec_mode_changed.emit)
        self._bridge.set_theme_req.connect(self.theme_changed.emit)
        self._bridge.launch_voice_req.connect(self.voice_launch_requested.emit)
        self._bridge.toggle_meet_req.connect(self.meet_toggled.emit)
        self._bridge.toggle_stealth_req.connect(self.stealth_toggled.emit)
        self._bridge.pick_ws_req.connect(self._pick_workspace)
        self._bridge.clear_ws_req.connect(lambda: self.workspace_changed.emit(""))
        self._bridge.sync_veil_mcp_req.connect(self.sync_mcp_requested.emit)
        self._bridge.install_catalog_mcp_req.connect(self.install_catalog_mcp.emit)
        self._bridge.install_custom_mcp_req.connect(self.install_custom_mcp.emit)
        self._bridge.remove_mcp_req.connect(self.remove_mcp.emit)
        self._bridge.save_context_req.connect(lambda raw: self.context_saved.emit(json.loads(raw)))
        self._bridge.save_settings_req.connect(lambda raw: self.settings_saved.emit(json.loads(raw)))
        self._bridge.test_call_req.connect(self.test_call_requested.emit)
        self._bridge.minimize_req.connect(self.showMinimized)
        self._bridge.maximize_req.connect(lambda: self.showNormal() if self.isMaximized() else self.showMaximized())
        self._bridge.close_req.connect(self.hide)
        self._bridge.dragged.connect(lambda dx, dy: None if self.isMaximized() else self.move(self.x() + dx, self.y() + dy))

        self.view.setHtml(inject_webchannel(WORKSPACE_HTML))
        lay.addWidget(self.view, 1)

        grip_row = QHBoxLayout()
        grip_row.setContentsMargins(0, 0, 0, 0)
        grip_row.addStretch(1)
        grip_row.addWidget(QSizeGrip(self), 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom)
        lay.addLayout(grip_row)

    def _on_ready(self) -> None:
        self._page_ready = True
        self.ready_loaded.emit()

    def _pick_workspace(self) -> None:
        start = self._ws_dir if (self._ws_dir and Path(self._ws_dir).is_dir()) else str(Path.home())
        chosen = QFileDialog.getExistingDirectory(self, "Select Workspace Folder", start, QFileDialog.Option.ShowDirsOnly)
        if chosen:
            self._ws_dir = chosen
            self.workspace_changed.emit(chosen)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        set_capture_excluded(int(self.winId()), self._stealth)

    def set_stealth(self, enabled: bool) -> None:
        self._stealth = bool(enabled)
        if self.isVisible():
            set_capture_excluded(int(self.winId()), self._stealth)

    def _js(self, code: str) -> None:
        if self._page_ready:
            self.view.page().runJavaScript(code)

    def push_state(self, config: VeilConfig) -> None:
        self._ws_dir = config.workspace_dir or ""
        self._js(f"setState({json.dumps(asdict(config))})")

    def set_busy(self, busy: bool, label: str = "") -> None:
        self._js(f"setBusy({json.dumps(bool(busy))}, {json.dumps(label)})")

    def append_stream(self, chunk: str) -> None:
        if chunk:
            self._js(f"appendStream({json.dumps(chunk)})")

    def finish_turn(self, prompt: str, reply: str, provider: str, actions: list[str], elapsed_ms: float) -> None:
        payload = {"prompt": prompt, "reply": reply, "provider": provider, "actions": actions, "elapsed_ms": elapsed_ms}
        self._js(f"finishTurn({json.dumps(payload)})")

    def set_threads(self, threads: list[dict[str, Any]], active_id: str) -> None:
        self._js(f"setThreads({json.dumps(threads)}, {json.dumps(active_id)})")

    def set_thread_messages(self, msgs: list[dict[str, str]]) -> None:
        self._js(f"setThreadMessages({json.dumps(msgs)})")

    def set_models(self, models: list[dict[str, Any]], current: str = "") -> None:
        self._js(f"setModels({json.dumps(models)}, {json.dumps(current)})")

    def set_statuses_and_displays(self, statuses: list[dict[str, Any]], displays: list[dict[str, Any]], target_mon: int) -> None:
        self._js(f"setStatusesAndDisplays({json.dumps(statuses)}, {json.dumps(displays)}, {int(target_mon or 1)})")

    def set_mcps(self, connected: list[dict[str, Any]], catalog: list[dict[str, Any]]) -> None:
        self._js(f"setMcps({json.dumps(connected)}, {json.dumps(catalog)})")
