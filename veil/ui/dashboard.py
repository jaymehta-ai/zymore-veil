"""Stealth-protected Antigravity-exact Workspace Panel (Chat, Inline Model Switcher, Full-Page Plugins, Macros & Browser)."""

from __future__ import annotations

import ctypes
import ctypes.wintypes
import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QTimer, Qt, Signal, Slot
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QSizeGrip, QSplitter, QVBoxLayout, QWidget

from ..history import ActivityStore
from ..macros import MacroStore
from ..plugins import MARKETPLACE_CATALOG, PluginStore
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
    refresh_models_requested = Signal()
    kill_task_requested = Signal(str)
    context_saved = Signal(str)
    onboarding_accepted = Signal(str)
    speech_mode_changed = Signal(str)
    thread_selected = Signal(str)
    memory_search_requested = Signal(str)
    memory_delete_requested = Signal(str, str)
    run_macro_requested = Signal(str)
    save_macro_requested = Signal(str)
    workspace_changed = Signal(str)
    window_resized = Signal(int, int)

    MIN_WIDTH = 980
    MIN_HEIGHT = 700
    MAX_WIDTH = 1680
    MAX_HEIGHT = 1080

    def __init__(
        self,
        store: ActivityStore,
        plugin_store: PluginStore | None = None,
        macro_store: MacroStore | None = None,
        stealth_enabled: bool = True,
        agent_name: str = "Veil",
        allow_browser_control: bool = False,
        show_browser_pane: bool = False,
        initial_width: int = 980,
        initial_height: int = 700,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._store = store
        self.plugin_store = plugin_store or PluginStore()
        self.macro_store = macro_store or MacroStore()
        self._stealth = stealth_enabled
        self._agent_name = (agent_name or "").strip() or "Veil"
        self._page_ready = False
        self._busy = False
        self._chat_dictating = False
        self._model_args: tuple[str, str, str, str, list[dict[str, Any]], str, bool] = (
            "auto", "", "", "auto", [], "medium", False
        )
        self._context_payload: dict[str, Any] = {}
        self._threads_payload: list[dict[str, Any]] = []
        self._active_tid: str = ""
        self._discovered_models: list[dict[str, Any]] = []

        self._workspace_dir: str = ""
        self._recent_workspaces: list[str] = []
        self._resize_save_timer = QTimer(self)
        self._resize_save_timer.setSingleShot(True)
        self._resize_save_timer.setInterval(350)
        self._resize_save_timer.timeout.connect(self._emit_window_resized)

        self.setWindowTitle("Veil Workspace")
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
        self.setStyleSheet("background: #090C14;")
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
        layout.setContentsMargins(5, 5, 5, 5)
        layout.setSpacing(0)

        self.splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.splitter.setHandleWidth(1)
        self.splitter.setStyleSheet("QSplitter::handle { background: rgba(255,255,255,0.10); }")

        self.view = QWebEngineView(self.splitter)
        self.view.page().setBackgroundColor(QColor("#090C14"))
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
        self._bridge.open_settings_req.connect(self.open_settings_requested.emit)
        self._bridge.select_model_req.connect(self.model_changed.emit)
        self._bridge.select_effort_req.connect(self.effort_changed.emit)
        self._bridge.select_perm_req.connect(self.permission_changed.emit)
        self._bridge.toggle_agent_mode_req.connect(self.agent_mode_toggled.emit)
        self._bridge.toggle_screen_share_req.connect(self.screen_share_toggled.emit)
        self._bridge.cycle_exec_mode_req.connect(self.exec_mode_cycled.emit)
        self._bridge.cycle_style_req.connect(self.style_cycled.emit)
        self._bridge.install_github_plugin_req.connect(self._on_install_github_plugin)
        self._bridge.install_cli_req.connect(self.cli_install_requested.emit)
        self._bridge.refresh_models_req.connect(self.refresh_models_requested.emit)
        self._bridge.kill_task_req.connect(self.kill_task_requested.emit)
        self._bridge.save_context_req.connect(self.context_saved.emit)
        self._bridge.accept_onboarding_req.connect(self.onboarding_accepted.emit)
        self._bridge.speech_mode_req.connect(self.speech_mode_changed.emit)
        self._bridge.select_thread_req.connect(self.thread_selected.emit)
        self._bridge.search_memory_req.connect(self.memory_search_requested.emit)
        self._bridge.delete_memory_req.connect(self.memory_delete_requested.emit)
        self._bridge.add_plugin_req.connect(self._on_add_plugin)
        self._bridge.install_catalog_req.connect(self._on_install_catalog_plugin)
        self._bridge.toggle_plugin_req.connect(self._on_toggle_plugin)
        self._bridge.delete_plugin_req.connect(self._on_delete_plugin)
        self._bridge.run_macro_req.connect(self.run_macro_requested.emit)
        self._bridge.delete_macro_req.connect(self._on_delete_macro)
        self._bridge.save_macro_req.connect(self.save_macro_requested.emit)
        self._bridge.dragged.connect(self._on_dragged)
        self._bridge.pick_workspace_req.connect(self._on_pick_workspace)
        self._bridge.select_workspace_req.connect(self._on_select_workspace)
        self._bridge.clear_workspace_req.connect(self._on_clear_workspace)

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

    def toggle_maximize(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()
        if self._page_ready:
            self.view.page().runJavaScript(f"setWindowMaximized({json.dumps(self.isMaximized())})")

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
            self.view.page().runJavaScript(f"applyUiStyle({json.dumps(self._ui_style)})")
        self.view.page().runJavaScript(
            f"setWorkspaceState({json.dumps(self._workspace_dir)}, {json.dumps(self._recent_workspaces)})"
        )
        self.refresh_plugins()
        self.refresh_macros()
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
        if self._page_ready:
            self.view.page().runJavaScript(f"setChatDictationState({json.dumps(self._chat_dictating)})")

    def set_chat_dictation_preview(self, text: str) -> None:
        if self._page_ready and self._chat_dictating:
            self.view.page().runJavaScript(f"setChatDictationPreview({json.dumps(text)})")

    def append_chat_dictation(self, text: str) -> None:
        if self._page_ready:
            self.view.page().runJavaScript(f"appendChatDictation({json.dumps(text)})")

    def set_discovered_models(self, models: list[dict[str, Any]]) -> None:
        self._discovered_models = list(models or [])
        if self._page_ready:
            self.view.page().runJavaScript(f"setDiscoveredModels({json.dumps(self._discovered_models)})")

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
        if self._page_ready:
            self.view.page().runJavaScript(
                f"setModelState({json.dumps(provider)}, {json.dumps(model)}, {json.dumps(fast_model)}, "
                f"{json.dumps(permission_mode)}, {json.dumps(st_dicts)}, {json.dumps(effort)}, {json.dumps(bool(agent_mode))}, {json.dumps(bool(share_screen))}, {json.dumps(str(exec_mode))})"
            )

    def on_step_event(self, evt: dict[str, Any]) -> None:
        if self._page_ready:
            self.view.page().runJavaScript(f"onStepEvent({json.dumps(evt)})")

    def clear_running_tasks(self) -> None:
        if self._page_ready:
            self.view.page().runJavaScript("clearRunningTasks()")

    def set_context_state(self, config: VeilConfig) -> None:
        payload = {
            "first_name": getattr(config, "profile_first_name", ""),
            "last_name": getattr(config, "profile_last_name", ""),
            "email": getattr(config, "profile_email", ""),
            "phone": getattr(config, "profile_phone", ""),
            "personal_context": getattr(config, "personal_context", ""),
            "speech_mode": getattr(config, "speech_mode", "all"),
            "user_nickname": getattr(config, "user_nickname", ""),
            "telemetry_enabled": bool(getattr(config, "telemetry_enabled", True)),
            "terms_accepted": bool(getattr(config, "terms_accepted", False)),
        }
        self._context_payload = payload
        if self._page_ready:
            self.view.page().runJavaScript(f"setContextState({json.dumps(payload)})")

    def set_threads(self, threads: list[dict[str, Any]], active_tid: str = "") -> None:
        self._threads_payload = list(threads or [])
        self._active_tid = active_tid or ""
        if self._page_ready:
            self.view.page().runJavaScript(
                f"setMemoryThreads({json.dumps(self._threads_payload)}, {json.dumps(self._active_tid)})"
            )

    def set_thread_messages(self, messages: list[dict[str, str]], active_tid: str = "") -> None:
        self._thread_messages_payload = list(messages or [])
        self._active_tid = active_tid or ""
        if self._page_ready:
            self.view.page().runJavaScript(
                f"setThreadMessages({json.dumps(self._thread_messages_payload)}, {json.dumps(self._active_tid)})"
            )

    def set_memory_results(self, hits: list[dict[str, Any]]) -> None:
        if self._page_ready:
            self.view.page().runJavaScript(f"setMemoryResults({json.dumps(hits or [])})")

    def set_ui_style(self, style: str) -> None:
        self._ui_style = (style or "obsidian").strip().lower()
        if self._page_ready:
            self.view.page().runJavaScript(f"applyUiStyle({json.dumps(self._ui_style)})")

    def set_agent_name(self, name: str) -> None:
        self._agent_name = (name or "").strip() or "Veil"
        if self._page_ready:
            logo_url = ""
            try:
                import base64
                from ..resources import find_resource

                p = find_resource("veil/assets/logo.png")
                if p and p.is_file():
                    logo_url = "data:image/png;base64," + base64.b64encode(p.read_bytes()).decode("ascii")
            except Exception:
                logo_url = ""
            self.view.page().runJavaScript(f"setAgentName({json.dumps(self._agent_name)}, {json.dumps(logo_url)})")

    def set_busy(self, busy: bool, status_text: str = "") -> None:
        self._busy = bool(busy)
        if self._page_ready:
            self.view.page().runJavaScript(f"setBusy({json.dumps(self._busy)}, {json.dumps(status_text)})")

    def _on_new_chat(self) -> None:
        self.new_chat_requested.emit()
        self.set_thread_messages([], "")

    def _delete_entry(self, entry_id: str) -> None:
        self._store.delete_entry(entry_id)
        self.refresh()

    def _on_add_plugin(self, payload: str) -> None:
        try:
            data = json.loads(payload)
            self.plugin_store.upsert_plugin(
                name=str(data.get("name") or ""),
                description=str(data.get("description") or ""),
                instructions=str(data.get("instructions") or ""),
                command=str(data.get("command") or ""),
                enabled=True,
            )
            if getattr(self, "_ui_style", None):
                pass
            self.refresh_plugins()
            self.plugins_changed.emit()
        except Exception:
            pass

    def _on_install_github_plugin(self, spec: str) -> None:
        try:
            plug = self.plugin_store.install_from_github_or_mcp(spec)
            if getattr(self, "_ui_style", None):
                pass
            self.refresh_plugins()
            self.plugins_changed.emit()
            self.github_plugin_status.emit(f"Installed '{plug.name}' across all Veil CLIs.")
        except Exception as exc:
            self.github_plugin_status.emit(f"Install failed: {exc}")

    def _on_install_catalog_plugin(self, pack_id: str) -> None:
        pack = next((c for c in MARKETPLACE_CATALOG if c["id"] == pack_id), None)
        if pack is None:
            return
        if pack.get("mcp_command"):
            from ..mcp_installer import register_external_mcp

            mcp_args = [a for a in (pack.get("mcp_args") or "").split(",") if a]
            register_external_mcp(pack["id"], pack["mcp_command"], mcp_args)
        self.plugin_store.upsert_plugin(
            name=pack["name"],
            description=pack["description"],
            instructions=pack.get("instructions", ""),
            command=pack.get("command", ""),
            enabled=True,
            plugin_id=pack["id"],
        )
        if getattr(self, "_ui_style", None):
            self.view.page().runJavaScript(f"applyUiStyle({json.dumps(self._ui_style)})")
        self.view.page().runJavaScript(
            f"setWorkspaceState({json.dumps(self._workspace_dir)}, {json.dumps(self._recent_workspaces)})"
        )
        self.refresh_plugins()
        self.plugins_changed.emit()

    def _on_toggle_plugin(self, plugin_id: str) -> None:
        self.plugin_store.toggle_plugin(plugin_id)
        if getattr(self, "_ui_style", None):
            self.view.page().runJavaScript(f"applyUiStyle({json.dumps(self._ui_style)})")
        self.view.page().runJavaScript(
            f"setWorkspaceState({json.dumps(self._workspace_dir)}, {json.dumps(self._recent_workspaces)})"
        )
        self.refresh_plugins()
        self.plugins_changed.emit()

    def _on_delete_plugin(self, plugin_id: str) -> None:
        self.plugin_store.delete_plugin(plugin_id)
        if getattr(self, "_ui_style", None):
            self.view.page().runJavaScript(f"applyUiStyle({json.dumps(self._ui_style)})")
        self.view.page().runJavaScript(
            f"setWorkspaceState({json.dumps(self._workspace_dir)}, {json.dumps(self._recent_workspaces)})"
        )
        self.refresh_plugins()
        self.plugins_changed.emit()

    def refresh_plugins(self) -> None:
        if not self._page_ready:
            return
        data = [asdict(p) for p in self.plugin_store.list_plugins()]
        self.view.page().runJavaScript(f"setPlugins({json.dumps(data)}, {json.dumps(MARKETPLACE_CATALOG)})")

    def _on_delete_macro(self, macro_id: str) -> None:
        self.macro_store.delete_macro(macro_id)
        self.refresh_macros()

    def refresh_macros(self) -> None:
        if not self._page_ready:
            return
        data = [asdict(m) for m in self.macro_store.list_macros()]
        self.view.page().runJavaScript(f"setMacros({json.dumps(data)})")

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        set_capture_excluded(int(self.winId()), self._stealth)
        self.refresh()
        if getattr(self, "_ui_style", None):
            self.view.page().runJavaScript(f"applyUiStyle({json.dumps(self._ui_style)})")
        self.view.page().runJavaScript(
            f"setWorkspaceState({json.dumps(self._workspace_dir)}, {json.dumps(self._recent_workspaces)})"
        )
        self.refresh_plugins()
        self.refresh_macros()

    def set_stealth(self, enabled: bool) -> None:
        self._stealth = enabled
        if self.isVisible():
            set_capture_excluded(int(self.winId()), enabled)

    def refresh(self) -> None:
        if not self._page_ready:
            return
        data = [asdict(e) for e in self._store.list_entries()]
        self.view.page().runJavaScript(f"render({json.dumps(data)})")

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
        if self._page_ready:
            self.view.page().runJavaScript(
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

    def nativeEvent(self, event_type, message):  # noqa: N802
        if event_type in (b"windows_generic_MSG", "windows_generic_MSG") and not self.isMaximized():
            try:
                msg = ctypes.wintypes.MSG.from_address(int(message))
                if msg.message == 0x0084:  # WM_NCHITTEST
                    lp = int(msg.lParam)
                    gx = ctypes.c_short(lp & 0xFFFF).value
                    gy = ctypes.c_short((lp >> 16) & 0xFFFF).value
                    pos = self.mapFromGlobal(self.screen().virtualGeometry().topLeft())  # fallback unused
                    pt = self.mapFromGlobal(self.cursor().pos())
                    x, y = pt.x(), pt.y()
                    w, h = self.width(), self.height()
                    b = 7
                    left = x < b
                    right = x >= w - b
                    top = y < b
                    bottom = y >= h - b
                    if top and left:
                        return True, 13
                    if top and right:
                        return True, 14
                    if bottom and left:
                        return True, 16
                    if bottom and right:
                        return True, 17
                    if left:
                        return True, 10
                    if right:
                        return True, 11
                    if top:
                        return True, 12
                    if bottom:
                        return True, 15
            except Exception:
                pass
        return super().nativeEvent(event_type, message)

    def focus_composer(self) -> None:
        if self._page_ready:
            self.view.page().runJavaScript("focusComposer()")
