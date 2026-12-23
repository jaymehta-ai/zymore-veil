"""UI tests for WDA_EXCLUDEFROMCAPTURE stealth, Display Access kill switch, and lazy local voice."""

from __future__ import annotations

import sys
import time

from PySide6.QtWidgets import QApplication

from veil.config import VeilConfig
from veil.history import ActivityStore
from veil.ui.app import VeilApplication
from veil.ui.approval import ApprovalDialog
from veil.ui.dashboard import DashboardDialog
from veil.ui.meet_window import MeetWindow
from veil.ui.settings import SettingsDialog
from veil.win32.stealth import is_capture_excluded


def test_dialogs_apply_meeting_stealth(tmp_path):
    app = QApplication.instance() or QApplication(sys.argv)

    approval = ApprovalDialog("Send test message?", stealth_enabled=True)
    approval.show()
    app.processEvents()
    assert is_capture_excluded(int(approval.winId())) is True
    approval.close()

    settings = SettingsDialog(VeilConfig(stealth_capture=True), [])
    settings.show()
    deadline = time.monotonic() + 4.0
    while not settings._page_ready and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.02)
    assert settings._page_ready is True
    assert is_capture_excluded(int(settings.winId())) is True
    settings.close()

    store = ActivityStore(path=tmp_path / "activity.json")
    e1 = store.add("Text", "Antigravity", "open VS Code", "Opened Visual Studio Code.")
    dash = DashboardDialog(store, stealth_enabled=True, agent_name="Veil")
    dash.show()
    deadline = time.monotonic() + 4.0
    while not dash._page_ready and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.02)
    assert dash._page_ready is True
    assert is_capture_excluded(int(dash.winId())) is True
    dash._delete_entry(e1.id)
    assert len(store.list_entries()) == 0
    dash.close()

    meet = MeetWindow(stealth_enabled=True, agent_name="Veil")
    meet.show_answer("What is REST vs GraphQL?", "**Answer:** REST uses resource endpoints; GraphQL queries exact fields.")
    deadline = time.monotonic() + 4.0
    while not meet._page_ready and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.02)
    assert meet._page_ready is True
    assert is_capture_excluded(int(meet.winId())) is True
    meet.close()


def test_veil_app_display_access_toggle_and_zero_local_voice_on_start(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    veil_app = VeilApplication([], warmup=False)
    try:
        # Local voice must remain completely uninitialized by default
        assert veil_app.config.local_voice_enabled is False
        assert veil_app.stt is None
        assert veil_app.tts is None
        assert veil_app.mic is None
        assert veil_app.loopback is None

        # Display Access hard kill switch toggles cleanly between hybrid and off
        assert veil_app.config.execution_mode == "hybrid"
        assert veil_app.config.display_access_enabled is True
        veil_app.toggle_display_access()
        assert veil_app.config.execution_mode == "off"
        assert veil_app.config.display_access_enabled is False
        veil_app.toggle_display_access()
        assert veil_app.config.execution_mode == "hybrid"
        assert veil_app.config.display_access_enabled is True

        # Permission normalization on workspace switch
        veil_app._on_workspace_permission_changed("bypass")
        assert veil_app.config.permission_mode == "bypass"
        veil_app._on_workspace_permission_changed("review")
        assert veil_app.config.permission_mode == "review"
        veil_app._on_workspace_permission_changed("auto")
        assert veil_app.config.permission_mode == "auto"
    finally:
        veil_app.cleanup()


def test_dashboard_html_has_no_stale_surreal_or_macros():
    from veil.ui.dashboard_html import DASHBOARD_HTML

    assert "SurrealDB" not in DASHBOARD_HTML
    assert "Automations &amp; Recorded Macros" not in DASHBOARD_HTML
    assert "Display ON" in DASHBOARD_HTML
    assert "Display OFF" in DASHBOARD_HTML
    assert "on_install_github_plugin" in DASHBOARD_HTML
