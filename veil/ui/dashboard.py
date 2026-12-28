"""Stealth-protected Antigravity-exact Workspace Panel (Chat, Inline Model Switcher, Full-Page Plugins, Macros & Browser)."""

from __future__ import annotations

import ctypes
import ctypes.wintypes
import json
import sys
import threading
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QTimer, QUrl, Qt, Signal, Slot
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEnginePage
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QLabel, QPushButton, QSizeGrip, QSplitter, QVBoxLayout, QWidget


class _LoggingWebEnginePage(QWebEnginePage):
    """QWebEnginePage subclass that logs JS errors/warnings cleanly to stderr so crashes are never silent."""

    def javaScriptConsoleMessage(self, level, message, lineNumber, sourceID):  # noqa: N802
        lvl_name = getattr(level, "name", str(level))
        if "Error" in lvl_name or "Warning" in lvl_name:
            print(f"[veil-js:{lvl_name}] {message} ({sourceID}:{lineNumber})", file=sys.stderr, flush=True)
        super().javaScriptConsoleMessage(level, message, lineNumber, sourceID)

from ..history import ActivityStore
from ..plugins import PluginStore, inspect_install_spec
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
    minimize_req = Signal()
    toggle_max_req = Signal()
    toggle_browser_pane_req = Signal()
    toggle_chat_dictation_req = Signal()
    toggle_sound_req = Signal()
    open_settings_req = Signal()
    select_model_req = Signal(str, str)
    select_effort_req = Signal(str)
    select_perm_req = Signal(str)
    toggle_agent_mode_req = Signal()
    toggle_screen_share_req = Signal()
    cycle_exec_mode_req = Signal()
    cycle_style_req = Signal()
    install_github_plugin_req = Signal(str)
    install_cli_req = Signal(str)
    refresh_models_req = Signal()
    kill_task_req = Signal(str)
    save_context_req = Signal(str)
    accept_onboarding_req = Signal(str)
    speech_mode_req = Signal(str)
    select_thread_req = Signal(str)
    rename_thread_req = Signal(str, str)
    pin_thread_req = Signal(str)
    delete_thread_req = Signal(str)
    search_memory_req = Signal(str)
    delete_memory_req = Signal(str, str)
    add_plugin_req = Signal(str)
    install_catalog_req = Signal(str)
    toggle_plugin_req = Signal(str)
    delete_plugin_req = Signal(str)
    run_macro_req = Signal(str)
    delete_macro_req = Signal(str)
    save_macro_req = Signal(str)
    dragged = Signal(int, int)
    pick_workspace_req = Signal()
    select_workspace_req = Signal(str)
    clear_workspace_req = Signal()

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
    def on_minimize(self) -> None:
        self.minimize_req.emit()

    @Slot()
    def on_toggle_maximize(self) -> None:
        self.toggle_max_req.emit()

    @Slot()
    def on_toggle_browser_pane(self) -> None:
        self.toggle_browser_pane_req.emit()

    @Slot()
    def on_toggle_chat_dictation(self) -> None:
        self.toggle_chat_dictation_req.emit()

    @Slot()
    def on_toggle_sound(self) -> None:
        self.toggle_sound_req.emit()

    @Slot()
    def on_open_settings(self) -> None:
        self.open_settings_req.emit()

    @Slot(str)
    def on_copy_text(self, text: str) -> None:
        try:
            from PySide6.QtWidgets import QApplication

            cb = QApplication.clipboard()
            if cb is not None:
                cb.setText(str(text or ""))
        except Exception:
            pass

    @Slot(str, str)
    def on_select_model(self, provider: str, model: str) -> None:
        self.select_model_req.emit(provider, model)

    @Slot(str)
    def on_select_effort(self, effort: str) -> None:
        self.select_effort_req.emit(effort)

    @Slot(str)
    def on_select_permission(self, mode: str) -> None:
        self.select_perm_req.emit(mode)

    @Slot()
    def on_toggle_agent_mode(self) -> None:
        self.toggle_agent_mode_req.emit()

    @Slot()
    def on_toggle_screen_share(self) -> None:
        self.toggle_screen_share_req.emit()

    @Slot()
    def on_cycle_exec_mode(self) -> None:
        self.cycle_exec_mode_req.emit()

    @Slot()
    def on_cycle_style(self) -> None:
        self.cycle_style_req.emit()

    @Slot(str)
    def on_install_github_plugin(self, spec: str) -> None:
        self.install_github_plugin_req.emit(spec)

    @Slot(str)
    def on_install_cli(self, cli_id: str) -> None:
        self.install_cli_req.emit(cli_id)

    @Slot()
    def on_refresh_models(self) -> None:
        self.refresh_models_req.emit()

    @Slot(str)
    def on_kill_task(self, task_id: str) -> None:
        self.kill_task_req.emit(task_id)

    @Slot(str)
    def on_save_context(self, payload: str) -> None:
        self.save_context_req.emit(payload)

    @Slot(str)
    def on_accept_onboarding(self, payload: str) -> None:
        self.accept_onboarding_req.emit(payload)

    @Slot(str)
    def on_select_speech_mode(self, mode: str) -> None:
        self.speech_mode_req.emit(mode)

    @Slot(str)
    def on_select_thread(self, thread_id: str) -> None:
        self.select_thread_req.emit(thread_id)

    @Slot(str, str)
    def on_rename_thread(self, thread_id: str, new_title: str) -> None:
        self.rename_thread_req.emit(thread_id, new_title)

    @Slot(str)
    def on_pin_thread(self, thread_id: str) -> None:
        self.pin_thread_req.emit(thread_id)

    @Slot(str)
    def on_delete_thread(self, thread_id: str) -> None:
        self.delete_thread_req.emit(thread_id)

    @Slot(str)
    def on_search_memory(self, query: str) -> None:
        self.search_memory_req.emit(query)

    @Slot(str, str)
    def on_delete_memory(self, kind: str, key: str) -> None:
        self.delete_memory_req.emit(kind, key)

    @Slot(str)
    def on_add_plugin(self, payload: str) -> None:
        self.add_plugin_req.emit(payload)

    @Slot(str)
    def on_install_catalog_plugin(self, pack_id: str) -> None:
        self.install_catalog_req.emit(pack_id)

    @Slot(str)
    def on_toggle_plugin(self, plugin_id: str) -> None:
        self.toggle_plugin_req.emit(plugin_id)

    @Slot(str)
    def on_delete_plugin(self, plugin_id: str) -> None:
        self.delete_plugin_req.emit(plugin_id)

    @Slot(str)
    def on_run_macro(self, macro_id: str) -> None:
        self.run_macro_req.emit(macro_id)

    @Slot(str)
    def on_delete_macro(self, macro_id: str) -> None:
        self.delete_macro_req.emit(macro_id)

    @Slot(str)
    def on_save_macro(self, name: str) -> None:
        self.save_macro_req.emit(name)

    @Slot(int, int)
    def on_drag(self, dx: int, dy: int) -> None:
        self.dragged.emit(dx, dy)

    @Slot()
    def on_pick_workspace(self) -> None:
        self.pick_workspace_req.emit()

    @Slot(str)
    def on_select_workspace(self, path: str) -> None:
        self.select_workspace_req.emit(path)

    @Slot()
    def on_clear_workspace(self) -> None:
        self.clear_workspace_req.emit()


class DashboardDialog(QWidget):
    """Antigravity-style Veil Workspace combining Chat, Model Switcher, Full Plugins Hub, Macros & Browser."""

    send_message = Signal(str)
    new_chat_requested = Signal()
    clear_threads_requested = Signal()
    browser_control_changed = Signal(bool)
    browser_pane_changed = Signal(bool)
    chat_dictation_toggled = Signal()
    sound_toggled = Signal()
    plugins_changed = Signal()
    open_settings_requested = Signal()
    model_changed = Signal(str, str)
    effort_changed = Signal(str)
    permission_changed = Signal(str)
    agent_mode_toggled = Signal()
    screen_share_toggled = Signal()
    exec_mode_cycled = Signal()
    style_cycled = Signal()
    cli_install_requested = Signal(str)
    github_plugin_status = Signal(str)
    _plugin_plan_ready = Signal(object, str)
    _plugin_install_finished = Signal(str)
    refresh_models_requested = Signal()
    kill_task_requested = Signal(str)
    context_saved = Signal(str)
    onboarding_accepted = Signal(str)
    speech_mode_changed = Signal(str)
    thread_selected = Signal(str)
    thread_renamed = Signal(str, str)
    thread_pinned = Signal(str)
    thread_deleted = Signal(str)
    memory_search_requested = Signal(str)
    memory_delete_requested = Signal(str, str)
    run_macro_requested = Signal(str)
    save_macro_requested = Signal(str)
    workspace_changed = Signal(str)
    window_resized = Signal(int, int)
    first_paint_done = Signal()

    MIN_WIDTH = 980
    MIN_HEIGHT = 700
    MAX_WIDTH = 1680
    MAX_HEIGHT = 1080

    def __init__(
        self,
        store: ActivityStore,
        plugin_store: PluginStore | None = None,
        stealth_enabled: bool = True,
        agent_name: str = "Veil",
        allow_browser_control: bool = False,
        show_browser_pane: bool = False,
        initial_width: int = 980,
        initial_height: int = 700,
        defer_html: bool = False,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._store = store
        self.plugin_store = plugin_store or PluginStore()
        self._stealth = stealth_enabled
        self._agent_name = (agent_name or "").strip() or "Veil"
        self._page_ready = False
        self._using_react_ui = False
        self._frontend_url: str = ""
        self._load_started_at: float = 0.0
        self._first_paint_emitted: bool = False
        self._win11_styles_applied = False
        self._busy = False
        self._chat_dictating = False
        self._model_args: tuple[str, str, str, str, list[dict[str, Any]], str, bool] = (
            "auto", "", "", "auto", [], "medium", False
        )
        self._context_payload: dict[str, Any] = {}
        self._threads_payload: list[dict[str, Any]] = []
        self._active_tid: str = ""
        self._discovered_models: list[dict[str, Any]] = []
        self._plugin_install_busy = False

        self._workspace_dir: str = ""
        self._recent_workspaces: list[str] = []
        self._resize_save_timer = QTimer(self)
        self._resize_save_timer.setSingleShot(True)
        self._resize_save_timer.setInterval(350)
        self._resize_save_timer.timeout.connect(self._emit_window_resized)

        self.setWindowTitle(f"{self._agent_name} Workspace")
        win_type = Qt.WindowType.Tool if self._stealth else Qt.WindowType.Window
        self.setWindowFlags(win_type | Qt.WindowType.FramelessWindowHint)
        self.setStyleSheet("background: #111113;")
        self.setMinimumSize(self.MIN_WIDTH, self.MIN_HEIGHT)
        start_w = max(self.MIN_WIDTH, min(self.MAX_WIDTH, int(initial_width or 980)))
        start_h = max(self.MIN_HEIGHT, min(self.MAX_HEIGHT, int(initial_height or 700)))
        if show_browser_pane and start_w < 1200:
            start_w = 1200
        self.resize(start_w, start_h)
        screen = QGuiApplication.primaryScreen()
        if screen:
            area = screen.availableGeometry()
            self.move(
                area.x() + max(16, (area.width() - self.width()) // 2),
                area.y() + max(20, (area.height() - self.height()) // 2),
            )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Slim native 36px Qt titlebar above QWebEngineView for native Win11 Snap Layouts (HTMAXBUTTON + HTCAPTION)
        self._titlebar = QWidget(self)
        self._titlebar.setFixedHeight(36)
        self._titlebar.setStyleSheet("background: #111113;")
        tb_layout = QHBoxLayout(self._titlebar)
        tb_layout.setContentsMargins(14, 0, 0, 0)
        tb_layout.setSpacing(4)
        self._tb_title = QLabel(f"{self._agent_name}", self._titlebar)
        self._tb_title.setStyleSheet(
            "color: rgba(255,255,255,0.72); font-family: 'Segoe UI'; font-size: 12px; font-weight: 500; background: transparent;"
        )
        tb_layout.addWidget(self._tb_title)
        tb_layout.addStretch(1)

        btn_base = (
            "QPushButton { background: transparent; color: rgba(255,255,255,0.78); border: none; "
            "font-family: 'Segoe MDL2 Assets', 'Segoe UI'; font-size: 11px; width: 46px; height: 36px; }"
            "QPushButton:hover { background: rgba(255,255,255,0.10); color: #FFFFFF; }"
        )
        self._btn_min = QPushButton("—", self._titlebar)
        self._btn_min.setFixedSize(46, 36)
        self._btn_min.setStyleSheet(btn_base)
        self._btn_min.clicked.connect(self.showMinimized)

        self._btn_max = QPushButton("□", self._titlebar)
        self._btn_max.setFixedSize(46, 36)
        self._btn_max.setStyleSheet(btn_base)
        self._btn_max.clicked.connect(self.toggle_maximize)

        self._btn_close = QPushButton("✕", self._titlebar)
        self._btn_close.setFixedSize(46, 36)
        self._btn_close.setStyleSheet(
            "QPushButton { background: transparent; color: rgba(255,255,255,0.78); border: none; font-size: 12px; }"
            "QPushButton:hover { background: #E81123; color: #FFFFFF; }"
        )
        self._btn_close.clicked.connect(self.hide)

        tb_layout.addWidget(self._btn_min)
        tb_layout.addWidget(self._btn_max)
        tb_layout.addWidget(self._btn_close)
        layout.addWidget(self._titlebar, 0)

        self.splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.splitter.setHandleWidth(1)
        self.splitter.setStyleSheet("QSplitter::handle { background: rgba(255,255,255,0.08); }")

        self.view = QWebEngineView(self.splitter)
        self._web_page = _LoggingWebEnginePage(self.view)
        self.view.setPage(self._web_page)
        self._web_page.setBackgroundColor(QColor("#111113"))
        self._web_page.renderProcessTerminated.connect(self._on_render_process_terminated)
        self.view.loadStarted.connect(self._on_load_started)
        self.view.loadFinished.connect(self._on_load_finished)
        self.view.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)

        self.browser_pane = VeilBrowserPane(allow_control=allow_browser_control, parent=self.splitter)
        self.browser_pane.setVisible(bool(show_browser_pane))
        self.browser_pane.control_toggled.connect(self._on_browser_control_toggled)
        self.browser_pane.close_requested.connect(lambda: self.set_browser_pane_visible(False))

        self.splitter.addWidget(self.view)
        self.splitter.addWidget(self.browser_pane)
        self.splitter.setSizes([700, 500])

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
        self._bridge.minimize_req.connect(self.showMinimized)
        self._bridge.toggle_max_req.connect(self.toggle_maximize)
        self._bridge.toggle_browser_pane_req.connect(self.toggle_browser_pane)
        self._bridge.toggle_chat_dictation_req.connect(self.chat_dictation_toggled.emit)
        self._bridge.toggle_sound_req.connect(self.sound_toggled.emit)
        self._bridge.open_settings_req.connect(self.open_settings_requested.emit)
        self._bridge.select_model_req.connect(self.model_changed.emit)
        self._bridge.select_effort_req.connect(self.effort_changed.emit)
        self._bridge.select_perm_req.connect(self.permission_changed.emit)
        self._bridge.toggle_agent_mode_req.connect(self.agent_mode_toggled.emit)
        self._bridge.toggle_screen_share_req.connect(self.screen_share_toggled.emit)
        self._bridge.cycle_exec_mode_req.connect(self.exec_mode_cycled.emit)
        self._bridge.cycle_style_req.connect(self.style_cycled.emit)
        self._bridge.install_github_plugin_req.connect(self._on_install_github_plugin)
        self._plugin_plan_ready.connect(self._on_plugin_plan_ready)
        self._plugin_install_finished.connect(self._on_plugin_install_finished)
        self._bridge.install_cli_req.connect(self.cli_install_requested.emit)
        self._bridge.refresh_models_req.connect(self.refresh_models_requested.emit)
        self._bridge.kill_task_req.connect(self.kill_task_requested.emit)
        self._bridge.save_context_req.connect(self.context_saved.emit)
        self._bridge.accept_onboarding_req.connect(self.onboarding_accepted.emit)
        self._bridge.speech_mode_req.connect(self.speech_mode_changed.emit)
        self._bridge.select_thread_req.connect(self.thread_selected.emit)
        self._bridge.rename_thread_req.connect(self.thread_renamed.emit)
        self._bridge.pin_thread_req.connect(self.thread_pinned.emit)
        self._bridge.delete_thread_req.connect(self.thread_deleted.emit)
        self._bridge.search_memory_req.connect(self.memory_search_requested.emit)
        self._bridge.delete_memory_req.connect(self.memory_delete_requested.emit)
        self._bridge.add_plugin_req.connect(self._on_add_plugin)
        self._bridge.install_catalog_req.connect(self._on_install_catalog_plugin)
        self._bridge.toggle_plugin_req.connect(self._on_toggle_plugin)
        self._bridge.delete_plugin_req.connect(self._on_delete_plugin)
        self._bridge.dragged.connect(self._on_dragged)
        self._bridge.pick_workspace_req.connect(self._on_pick_workspace)
        self._bridge.select_workspace_req.connect(self._on_select_workspace)
        self._bridge.clear_workspace_req.connect(self._on_clear_workspace)

        # Skip parsing legacy DASHBOARD_HTML when the caller will immediately load frontend/dist
        # (avoids a wasted double UI load on Veil startup).
        if not defer_html:
            self.view.setHtml(inject_webchannel(DASHBOARD_HTML))
        layout.addWidget(self.splitter, 1)

        grip_row = QHBoxLayout()
        grip_row.setContentsMargins(0, 0, 0, 0)
        grip_row.addStretch(1)
        self._grip = QSizeGrip(self)
        self._grip.setFixedSize(14, 14)
        grip_row.addWidget(self._grip, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom)
        layout.addLayout(grip_row)

    def _on_dragged(self, dx: int, dy: int) -> None:
        if not self.isMaximized():
            self.move(self.x() + dx, self.y() + dy)

    def _legacy_js(self, code: str) -> None:
        if self._page_ready and not self._using_react_ui:
            self.view.page().runJavaScript(code)

    def _on_load_started(self) -> None:
        self._load_started_at = time.monotonic()

    def _on_load_finished(self, ok: bool) -> None:
        dur_ms = (time.monotonic() - self._load_started_at) * 1000.0 if self._load_started_at else 0.0
        target = self._frontend_url or "embedded-html"
        print(f"[veil-perf] webview_load ok={ok} url={target} load_ms={dur_ms:.1f}", file=sys.stderr, flush=True)
        if not self._first_paint_emitted:
            self._first_paint_emitted = True
            self.first_paint_done.emit()

    def load_frontend_url(self, url: str) -> None:
        """Load the compiled shared React UI served by LocalUnifiedServer (forced 127.0.0.1, loaded once)."""
        clean = (url or "").strip().replace("://localhost", "://127.0.0.1")
        if not clean:
            return
        if self._using_react_ui and self._frontend_url == clean and self.view.url().toString().rstrip("/") == clean.rstrip("/"):
            return
        from ..resources import find_resource

        assets_dir = find_resource("frontend/dist/assets")
        if assets_dir is not None and assets_dir.is_dir():
            js_sizes = ", ".join(
                f"{p.name}={p.stat().st_size / 1024.0:.1f}KB"
                for p in sorted(assets_dir.glob("*.js"))
            )
            if js_sizes:
                print(f"[veil-perf] bundle_js {js_sizes}", file=sys.stderr, flush=True)
        self._frontend_url = clean
        self._using_react_ui = True
        self._page_ready = True
        self.view.load(QUrl(clean))

    def closeEvent(self, event) -> None:  # noqa: N802
        """Hide instead of destroying QWebEngineView so reopen stays < 50ms with WS warm."""
        event.ignore()
        self.hide()

    def _on_render_process_terminated(self, status, exit_code: int) -> None:
        """Log WebEngine renderer termination and auto-reload after 300ms (no permanent blank black screen)."""
        status_name = getattr(status, "name", str(status))
        print(
            f"[veil-webengine] renderProcessTerminated status={status_name} exit_code={exit_code}; reloading in 300ms",
            file=sys.stderr,
            flush=True,
        )
        if self._frontend_url:
            url = self._frontend_url
            QTimer.singleShot(300, lambda u=url: self.view.load(QUrl(u)))
        elif not self._using_react_ui:
            QTimer.singleShot(300, lambda: self.view.setHtml(inject_webchannel(DASHBOARD_HTML)))

    def _apply_win11_snap_styles(self, hwnd: int) -> None:
        """Enable native Win32 frame flags + DWM rounded corners/shadow for Win11 Snap Layouts & Aero Snap."""
        if sys.platform != "win32" or not hwnd or self._win11_styles_applied:
            return
        try:
            u32 = ctypes.windll.user32
            GWL_STYLE = -16
            WS_CAPTION = 0x00C00000
            WS_THICKFRAME = 0x00040000
            WS_MINIMIZEBOX = 0x00020000
            WS_MAXIMIZEBOX = 0x00010000
            SWP_FRAMECHANGED = 0x0020
            SWP_NOMOVE = 0x0002
            SWP_NOSIZE = 0x0001
            SWP_NOZORDER = 0x0004
            SWP_NOACTIVATE = 0x0010
            is_64 = sys.maxsize > 2**32
            get_fn = u32.GetWindowLongPtrW if is_64 else u32.GetWindowLongW
            set_fn = u32.SetWindowLongPtrW if is_64 else u32.SetWindowLongW
            get_fn.argtypes = [ctypes.c_void_p, ctypes.c_int]
            get_fn.restype = ctypes.c_ssize_t
            set_fn.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
            set_fn.restype = ctypes.c_ssize_t

            cur = int(get_fn(ctypes.c_void_p(hwnd), GWL_STYLE))
            needed = WS_THICKFRAME | WS_MAXIMIZEBOX | WS_MINIMIZEBOX | WS_CAPTION
            set_fn(ctypes.c_void_p(hwnd), GWL_STYLE, cur | needed)
            u32.SetWindowPos(
                ctypes.c_void_p(hwnd),
                None,
                0,
                0,
                0,
                0,
                SWP_FRAMECHANGED | SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE,
            )

            class _Margins(ctypes.Structure):
                _fields_ = [
                    ("cxLeftWidth", ctypes.c_int),
                    ("cxRightWidth", ctypes.c_int),
                    ("cyTopHeight", ctypes.c_int),
                    ("cyBottomHeight", ctypes.c_int),
                ]

            dwm = ctypes.windll.dwmapi
            m = _Margins(0, 0, 1, 0)
            dwm.DwmExtendFrameIntoClientArea(ctypes.c_void_p(hwnd), ctypes.byref(m))
            # Enable Windows 11 rounded corners (DWMWCP_ROUND = 2)
            corner_pref = ctypes.c_int(2)
            dwm.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), 33, ctypes.byref(corner_pref), ctypes.sizeof(corner_pref))
            self._win11_styles_applied = True
        except Exception:
            pass

    def toggle_maximize(self) -> None:
        if self.isMaximized():
            self.showNormal()
            self._btn_max.setText("□")
        else:
            self.showMaximized()
            self._btn_max.setText("❐")
        self._legacy_js(
            f"if (typeof window.setWindowMaximized === 'function') window.setWindowMaximized({json.dumps(self.isMaximized())});"
        )

    def _on_ready(self) -> None:
        self._page_ready = True
        self.set_agent_name(self._agent_name)
        self.set_busy(self._busy)
        self.set_chat_dictation_state(self._chat_dictating)
        self._sync_browser_ui()
        self.set_model_state(*self._model_args)
        if self._context_payload:
            self.view.page().runJavaScript(f"setContextState({json.dumps(self._context_payload)})")
        if getattr(self, "_threads_payload", None):
            self.view.page().runJavaScript(
                f"setMemoryThreads({json.dumps(self._threads_payload)}, {json.dumps(getattr(self, '_active_tid', ''))})"
            )
        if hasattr(self, "_thread_messages_payload"):
            self.view.page().runJavaScript(
                f"setThreadMessages({json.dumps(self._thread_messages_payload)}, {json.dumps(getattr(self, '_active_tid', ''))})"
            )
        if getattr(self, "_ui_style", None):
            self.set_ui_style(self._ui_style)
        self.view.page().runJavaScript(f"setStealthState({json.dumps(self._stealth)})")
        self.view.page().runJavaScript(
            f"setWorkspaceState({json.dumps(self._workspace_dir)}, {json.dumps(self._recent_workspaces)})"
        )
        if getattr(self, "_discovered_models", None):
            self.view.page().runJavaScript(f"setDiscoveredModels({json.dumps(self._discovered_models)})")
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
        if not self.isMaximized():
            if vis and self.width() < 1100:
                self.resize(1200, self.height())
                self.splitter.setSizes([700, 500])
            elif not vis and self.width() > 1080:
                self.resize(980, self.height())
        self._sync_browser_ui()
        self.browser_pane_changed.emit(vis)

    def set_browser_control_allowed(self, allowed: bool) -> None:
        self.browser_pane.set_allow_control(allowed)
        self._sync_browser_ui()

    def set_chat_dictation_state(self, active: bool) -> None:
        self._chat_dictating = bool(active)
        self._legacy_js(f"setChatDictationState({json.dumps(self._chat_dictating)})")

    def set_chat_dictation_preview(self, text: str) -> None:
        if self._chat_dictating:
            self._legacy_js(f"setChatDictationPreview({json.dumps(text)})")

    def append_chat_dictation(self, text: str) -> None:
        self._legacy_js(f"appendChatDictation({json.dumps(text)})")

    def set_discovered_models(self, models: list[dict[str, Any]]) -> None:
        self._discovered_models = list(models or [])
        self._legacy_js(f"setDiscoveredModels({json.dumps(self._discovered_models)})")

    def set_model_state(
        self,
        provider: str,
        model: str,
        fast_model: str = "",
        permission_mode: str = "auto",
        statuses: list[Any] | None = None,
        effort: str = "medium",
        agent_mode: bool = False,
        share_screen: bool | None = None,
        exec_mode: str | None = None,
    ) -> None:
        st_dicts = [
            s if isinstance(s, dict) else {"id": s.id, "name": s.name, "available": s.available}
            for s in (statuses or self._model_args[4] or [])
        ]
        if share_screen is None:
            share_screen = bool(self._model_args[7]) if len(self._model_args) > 7 else True
        if exec_mode is None:
            exec_mode = str(self._model_args[8]) if len(self._model_args) > 8 else ("hybrid" if share_screen else "offline")
        self._model_args = (provider, model, fast_model, permission_mode, st_dicts, effort, bool(agent_mode), bool(share_screen), str(exec_mode))
        self._legacy_js(
            f"setModelState({json.dumps(provider)}, {json.dumps(model)}, {json.dumps(fast_model)}, "
            f"{json.dumps(permission_mode)}, {json.dumps(st_dicts)}, {json.dumps(effort)}, {json.dumps(bool(agent_mode))}, {json.dumps(bool(share_screen))}, {json.dumps(str(exec_mode))})"
        )

    def on_step_event(self, evt: dict[str, Any]) -> None:
        self._legacy_js(f"onStepEvent({json.dumps(evt)})")

    def on_turn_event(self, evt: dict[str, Any]) -> None:
        self._legacy_js(f"onTurnEvent({json.dumps(evt)})")

    def clear_running_tasks(self) -> None:
        self._legacy_js("clearRunningTasks()")

    def set_context_state(self, config: VeilConfig) -> None:
        payload = {
            "first_name": getattr(config, "profile_first_name", ""),
            "last_name": getattr(config, "profile_last_name", ""),
            "email": getattr(config, "profile_email", ""),
            "phone": getattr(config, "profile_phone", ""),
            "personal_context": getattr(config, "personal_context", ""),
            "speech_mode": getattr(config, "speech_mode", "all"),
            "user_nickname": getattr(config, "user_nickname", ""),
            "conversation_steps_mode": getattr(config, "conversation_steps_mode", "default"),
            "stealth_capture": bool(getattr(config, "stealth_capture", True)),
            "telemetry_enabled": bool(getattr(config, "telemetry_enabled", True)),
            "terms_accepted": bool(getattr(config, "terms_accepted", False)),
        }
        self._context_payload = payload
        self._legacy_js(f"setContextState({json.dumps(payload)})")

    def set_threads(self, threads: list[dict[str, Any]], active_tid: str = "") -> None:
        self._threads_payload = list(threads or [])
        self._active_tid = active_tid or ""
        self._legacy_js(
            f"setMemoryThreads({json.dumps(self._threads_payload)}, {json.dumps(self._active_tid)})"
        )

    def set_thread_messages(self, messages: list[dict[str, str]], active_tid: str = "") -> None:
        self._thread_messages_payload = list(messages or [])
        self._active_tid = active_tid or ""
        self._legacy_js(
            f"setThreadMessages({json.dumps(self._thread_messages_payload)}, {json.dumps(self._active_tid)})"
        )

    def set_memory_results(self, hits: list[dict[str, Any]]) -> None:
        self._legacy_js(f"setMemoryResults({json.dumps(hits or [])})")

    def set_ui_style(self, style: str) -> None:
        self._ui_style = (style or "obsidian").strip().lower()
        is_light = self._ui_style == "paper"
        shell_hex = "#F8F9FA" if is_light else "#111113"
        fg_css = "#0A0A0C" if is_light else "rgba(255,255,255,0.78)"
        hover_css = "rgba(10,10,12,0.08)" if is_light else "rgba(255,255,255,0.10)"
        handle_css = "rgba(15,23,42,0.10)" if is_light else "rgba(255,255,255,0.08)"
        self.setStyleSheet(f"background: {shell_hex};")
        self._titlebar.setStyleSheet(f"background: {shell_hex};")
        self._tb_title.setStyleSheet(
            f"color: {fg_css}; font-family: 'Segoe UI'; font-size: 12px; font-weight: 500; background: transparent;"
        )
        btn_css = (
            f"QPushButton {{ background: transparent; color: {fg_css}; border: none; font-size: 12px; }}"
            f"QPushButton:hover {{ background: {hover_css}; }}"
        )
        self._btn_min.setStyleSheet(btn_css)
        self._btn_max.setStyleSheet(btn_css)
        self._btn_close.setStyleSheet(
            f"QPushButton {{ background: transparent; color: {fg_css}; border: none; font-size: 12px; }}"
            "QPushButton:hover { background: #E81123; color: #FFFFFF; }"
        )
        self.splitter.setStyleSheet(f"QSplitter::handle {{ background: {handle_css}; }}")
        self.view.page().setBackgroundColor(QColor(shell_hex))
        self._legacy_js(f"applyUiStyle({json.dumps(self._ui_style)})")

    def set_agent_name(self, name: str) -> None:
        self._agent_name = (name or "").strip() or "Veil"
        self.setWindowTitle(f"{self._agent_name} Workspace")
        self._tb_title.setText(self._agent_name)
        self._legacy_js(f"setAgentName({json.dumps(self._agent_name)})")

    def set_busy(self, busy: bool, status_text: str = "") -> None:
        self._busy = bool(busy)
        self._legacy_js(f"setBusy({json.dumps(self._busy)}, {json.dumps(status_text)})")

    def _on_new_chat(self) -> None:
        self.new_chat_requested.emit()
        self.set_thread_messages([], "")

    def _delete_entry(self, entry_id: str) -> None:
        self._store.delete_entry(entry_id)
        self.refresh()

    def _on_add_plugin(self, payload: str) -> None:
        try:
            data = json.loads(payload)
            spec = str(data.get("command") or data.get("name") or "").strip()
            if spec:
                self._on_install_github_plugin(spec)
        except Exception:
            pass

    def _on_install_github_plugin(self, spec: str) -> None:
        clean_spec = (spec or "").strip()
        if not clean_spec:
            return
        if self._plugin_install_busy:
            self.github_plugin_status.emit("A plugin install is already in progress.")
            return
        self._plugin_install_busy = True

        def _inspect() -> None:
            try:
                plan = inspect_install_spec(clean_spec)
                self._plugin_plan_ready.emit(plan, "")
            except Exception as exc:
                self._plugin_plan_ready.emit(None, str(exc))

        threading.Thread(target=_inspect, daemon=True, name="veil-plugin-inspect").start()

    def _on_plugin_plan_ready(self, plan: Any, error: str) -> None:
        if error or plan is None:
            self._plugin_install_busy = False
            self.github_plugin_status.emit(f"Install inspection failed: {error or 'No install plan.'}")
            return
        try:
            from .approval import ApprovalDialog

            dlg = ApprovalDialog(
                f"Install third-party plugin/MCP '{plan.name}'?\nCommand: {plan.preview_command()}",
                stealth_enabled=self._stealth,
            )
            if dlg.exec() != ApprovalDialog.DialogCode.Accepted:
                self._plugin_install_busy = False
                self.github_plugin_status.emit("Install cancelled.")
                return
        except Exception as exc:
            self._plugin_install_busy = False
            self.github_plugin_status.emit(f"Install failed: {exc}")
            return

        def _install() -> None:
            try:
                self.plugin_store.execute_install_plan(plan, confirmed=True)
                self._plugin_install_finished.emit(f"Installed '{plan.name}'.")
            except Exception as exc:
                self._plugin_install_finished.emit(f"Install failed: {exc}")

        threading.Thread(target=_install, daemon=True, name="veil-plugin-install").start()

    def _on_plugin_install_finished(self, status: str) -> None:
        self._plugin_install_busy = False
        self.refresh_plugins()
        if status.startswith("Installed "):
            self.plugins_changed.emit()
        self.github_plugin_status.emit(status)

    def _on_install_catalog_plugin(self, pack_id: str) -> None:
        return

    def _on_toggle_plugin(self, plugin_id: str) -> None:
        self.refresh_plugins()
        self.plugins_changed.emit()

    def _on_delete_plugin(self, plugin_id: str) -> None:
        self.plugin_store.delete_plugin(plugin_id)
        self.refresh_plugins()
        self.plugins_changed.emit()

    def refresh_plugins(self) -> None:
        data = [asdict(p) for p in self.plugin_store.list_plugins()]
        self._legacy_js(f"setPlugins({json.dumps(data)}, [])")

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        hwnd = int(self.winId())
        self._apply_win11_snap_styles(hwnd)
        set_capture_excluded(hwnd, self._stealth)
        if not self._page_ready:
            return
        self.refresh()
        if getattr(self, "_ui_style", None):
            self.set_ui_style(self._ui_style)
        self.set_agent_name(self._agent_name)
        self._legacy_js(
            f"setWorkspaceState({json.dumps(self._workspace_dir)}, {json.dumps(self._recent_workspaces)})"
        )
        self.refresh_plugins()

    def set_voice_state(self, mic_on: bool, sound_on: bool) -> None:
        self._legacy_js(f"setVoiceState({json.dumps(bool(mic_on))}, {json.dumps(bool(sound_on))})")

    def set_stealth(self, enabled: bool) -> bool:
        self._stealth = bool(enabled)
        self._legacy_js(f"setStealthState({json.dumps(self._stealth)})")
        want_type = Qt.WindowType.Tool if self._stealth else Qt.WindowType.Window
        if not (self.windowFlags() & want_type) or (self._stealth and bool(self.windowFlags() & Qt.WindowType.Window)):
            was_vis = self.isVisible()
            self.setWindowFlags(want_type | Qt.WindowType.FramelessWindowHint)
            if was_vis:
                self.show()
        if self.isVisible():
            return set_capture_excluded(int(self.winId()), self._stealth)
        return True

    def refresh(self) -> None:
        data = [asdict(e) for e in self._store.list_entries()]
        self._legacy_js(f"render({json.dumps(data)})")

    def _clear(self) -> None:
        self._store.clear()
        self.set_threads([], "")
        self.set_thread_messages([], "")
        self.clear_threads_requested.emit()
        self.refresh()

    def _on_pick_workspace(self) -> None:
        QTimer.singleShot(0, self._open_workspace_dialog)

    def _open_workspace_dialog(self) -> None:
        start_dir = self._workspace_dir if (self._workspace_dir and Path(self._workspace_dir).is_dir()) else str(Path.home())
        self.activateWindow()
        chosen = QFileDialog.getExistingDirectory(
            self,
            "Select Workspace Folder for Veil",
            start_dir,
            QFileDialog.Option.ShowDirsOnly,
        )
        if chosen:
            self.workspace_changed.emit(chosen)

    def _on_select_workspace(self, path: str) -> None:
        clean = (path or "").strip()
        if clean:
            self.workspace_changed.emit(clean)

    def _on_clear_workspace(self) -> None:
        self.workspace_changed.emit("")

    def set_workspace_state(self, workspace_dir: str, recent_workspaces: list[str] | None = None) -> None:
        self._workspace_dir = (workspace_dir or "").strip()
        self._recent_workspaces = list(recent_workspaces or [])
        self._legacy_js(
            f"setWorkspaceState({json.dumps(self._workspace_dir)}, {json.dumps(self._recent_workspaces)})"
        )

    def _emit_window_resized(self) -> None:
        if not self.isMaximized():
            self.window_resized.emit(self.width(), self.height())

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if not self.isMaximized():
            cw = max(self.MIN_WIDTH, min(self.MAX_WIDTH, self.width()))
            ch = max(self.MIN_HEIGHT, min(self.MAX_HEIGHT, self.height()))
            if cw != self.width() or ch != self.height():
                self.resize(cw, ch)
                return
            self._resize_save_timer.start()

    def _hit_test_physical(
        self,
        gx: int,
        gy: int,
        *,
        rect: tuple[int, int, int, int],
        dpr: float,
    ) -> int:
        """Hit-test Win32 physical screen coords (gx, gy) against physical window rect (l, t, r, b) & DPR.

        Returns Win32 HT* code: 1=HTCLIENT, 2=HTCAPTION, 9=HTMAXBUTTON, 10..17=resize edges/corners.
        """
        left_px, top_px, right_px, bottom_px = rect
        eff_dpr = max(0.5, float(dpr or 1.0))

        if not self.isMaximized():
            b = max(4, int(round(6 * eff_dpr)))
            on_left = left_px <= gx < left_px + b
            on_right = right_px - b <= gx < right_px
            on_top = top_px <= gy < top_px + b
            on_bottom = bottom_px - b <= gy < bottom_px
            if on_top and on_left:
                return 13  # HTTOPLEFT
            if on_top and on_right:
                return 14  # HTTOPRIGHT
            if on_bottom and on_left:
                return 16  # HTBOTTOMLEFT
            if on_bottom and on_right:
                return 17  # HTBOTTOMRIGHT
            if on_left:
                return 10  # HTLEFT
            if on_right:
                return 11  # HTRIGHT
            if on_top:
                return 12  # HTTOP
            if on_bottom:
                return 15  # HTBOTTOM

        # Convert physical coords to local Qt logical DIPs strictly for the top 36px native titlebar
        lx = (gx - left_px) / eff_dpr
        ly = (gy - top_px) / eff_dpr
        if 0.0 <= ly < float(self._titlebar.height()):
            max_geo = self._btn_max.geometry()
            if max_geo.contains(int(lx), int(ly)):
                return 9  # HTMAXBUTTON -> triggers Windows 11 Snap Layouts popup on hover
            if self._btn_min.geometry().contains(int(lx), int(ly)) or self._btn_close.geometry().contains(int(lx), int(ly)):
                return 1  # HTCLIENT -> Close/Minimize always clickable by Qt
            return 2  # HTCAPTION -> empty draggable space on top 36px native titlebar
        return 1  # HTCLIENT -> entire QWebEngineView body & inner UI controls always clickable

    def _hit_test_point(self, x: int, y: int) -> int:
        """Logical-coordinate convenience wrapper around `_hit_test_physical` (dpr=1.0)."""
        return self._hit_test_physical(x, y, rect=(0, 0, self.width(), self.height()), dpr=1.0)

    def nativeEvent(self, event_type, message):  # noqa: N802
        if event_type in (b"windows_generic_MSG", "windows_generic_MSG"):
            try:
                msg = ctypes.wintypes.MSG.from_address(int(message))
                if msg.message == 0x0083 and msg.wParam:  # WM_NCCALCSIZE: remove OS titlebar strip, keep DWM corners
                    return True, 0
                if msg.message == 0x0084:  # WM_NCHITTEST
                    lp = int(msg.lParam)
                    # Signed 16-bit coords so multi-monitor negative origins work accurately
                    gx = ctypes.c_short(lp & 0xFFFF).value
                    gy = ctypes.c_short((lp >> 16) & 0xFFFF).value
                    hwnd = int(self.winId())
                    rc = ctypes.wintypes.RECT()
                    if ctypes.windll.user32.GetWindowRect(ctypes.c_void_p(hwnd), ctypes.byref(rc)):
                        dpr = float(self.devicePixelRatioF() or 1.0)
                        ht = self._hit_test_physical(
                            gx,
                            gy,
                            rect=(int(rc.left), int(rc.top), int(rc.right), int(rc.bottom)),
                            dpr=dpr,
                        )
                        return True, ht
                if msg.message == 0x00A1 and int(msg.wParam) == 9:  # WM_NCLBUTTONDOWN on HTMAXBUTTON
                    return True, 0
                if msg.message == 0x00A2 and int(msg.wParam) == 9:  # WM_NCLBUTTONUP on HTMAXBUTTON
                    self.toggle_maximize()
                    return True, 0
            except Exception:
                pass
        return super().nativeEvent(event_type, message)

    def focus_composer(self) -> None:
        self._legacy_js("focusComposer()")
