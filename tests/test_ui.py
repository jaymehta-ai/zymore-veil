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
        assert veil_app.config.confirm_risky_actions is False
        veil_app._on_workspace_permission_changed("review")
        assert veil_app.config.permission_mode == "review"
        assert veil_app.config.confirm_risky_actions is True
        veil_app._on_workspace_permission_changed("auto")
        assert veil_app.config.permission_mode == "auto"

        # Issue 1: toggle_stealth works cleanly on FloatingBar + all top-level windows
        for win in (veil_app.bar, veil_app.dashboard, veil_app.settings_win, veil_app.overlay, veil_app.annotate_overlay, veil_app.meet_win):
            assert hasattr(win, "set_stealth")
        veil_app.bar.show()
        veil_app.qt_app.processEvents()
        assert is_capture_excluded(int(veil_app.bar.winId())) is True
        veil_app.toggle_stealth()
        veil_app.qt_app.processEvents()
        assert veil_app.config.stealth_capture is False
        assert is_capture_excluded(int(veil_app.bar.winId())) is False
        veil_app.toggle_stealth()
        veil_app.qt_app.processEvents()
        assert veil_app.config.stealth_capture is True
        assert is_capture_excluded(int(veil_app.bar.winId())) is True

        # Issue 3: missing STT notice when neither faster-whisper nor cloud STT key is configured
        stt_ok, stt_msg = veil_app._check_stt_available()
        if not stt_ok:
            assert "faster-whisper" in stt_msg
    finally:
        veil_app.cleanup()


def test_dashboard_html_has_no_stale_surreal_or_macros():
    from veil.ui.dashboard_html import DASHBOARD_HTML
    from veil.ui.island_html import ISLAND_HTML
    from veil.ui.settings_html import SETTINGS_HTML

    assert "SurrealDB" not in DASHBOARD_HTML
    assert "Automations &amp; Recorded Macros" not in DASHBOARD_HTML
    assert "Display ON" in DASHBOARD_HTML
    assert "Display OFF" in DASHBOARD_HTML
    assert "on_install_github_plugin" in DASHBOARD_HTML
    # Issue 1: must NOT collide with Chromium HTMLElement.prototype.togglePopover()
    assert "onclick=\"togglePopover(" not in DASHBOARD_HTML
    assert "toggleDashPopover(" in DASHBOARD_HTML
    # Issue 4: subtitle pill hidden by default, gated by subtitlesEnabled
    assert ".subtitle-pill {" in ISLAND_HTML
    assert "display: none;" in ISLAND_HTML
    assert "function setSubtitlesEnabled(" in ISLAND_HTML
    # Issue 2, 3 & 5: zero leftover settingsBridge. calls, .btn styling, plus subtitle & meet device controls
    assert "settingsBridge." not in SETTINGS_HTML
    assert 'class="btn" id="btnOpenDebugTerminal"' in SETTINGS_HTML
    assert "bridge.on_open_debug_terminal()" in SETTINGS_HTML
    assert 'id="show_subtitles"' in SETTINGS_HTML
    assert 'id="one_way_subtitles"' in SETTINGS_HTML
    assert 'id="meet_audio_device"' in SETTINGS_HTML
