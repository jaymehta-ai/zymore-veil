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
    assert settings.isVisible() is True
    assert is_capture_excluded(int(settings.winId())) is True
    settings.close()

    store = ActivityStore(path=tmp_path / "activity.json")
    e1 = store.add("Text", "ChatGPT", "open VS Code", "Opened Visual Studio Code.", ["open(VS Code)"])
    e2 = store.add("Text", "ChatGPT", "second prompt", "Second reply.")
    assert len(store.list_entries()) == 2
    dash = DashboardDialog(store, stealth_enabled=True, agent_name="Friday")
    dash.show()
    deadline = time.monotonic() + 4.0
    while not dash._page_ready and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.02)
    assert dash._page_ready is True
    assert is_capture_excluded(int(dash.winId())) is True
    dash._delete_entry(e1.id)
    assert len(store.list_entries()) == 1 and store.list_entries()[0].id == e2.id
    dash._clear()
    assert len(store.list_entries()) == 0
    dash.close()

    meet = MeetWindow(stealth_enabled=True, agent_name="Friday")
    meet.show_answer("What is REST vs GraphQL?", "**Answer:**\nREST uses resource endpoints; GraphQL queries exact fields.\n\n**Explanation:**\n- Avoids over-fetching.")
    deadline = time.monotonic() + 4.0
    while not meet._page_ready and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.02)
    assert meet._page_ready is True
    assert is_capture_excluded(int(meet.winId())) is True
    meet.close()


def test_veil_application_dynamic_island_modes(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    veil_app = VeilApplication([], warmup=False)
    try:
        assert veil_app.bar.isVisible() is True
        deadline = time.monotonic() + 4.0
        while not veil_app.bar._page_ready and time.monotonic() < deadline:
            veil_app.qt_app.processEvents()
            time.sleep(0.02)
        assert veil_app.bar._page_ready is True
        assert veil_app.bar.current_mode == "island"
        assert veil_app.bar.width() <= 210
        assert veil_app.bar.height() <= 90
        assert is_capture_excluded(int(veil_app.bar.winId())) is True

        # Interactive listening mode now lives inside the compact pill bar (no separate tall orb circle)
        veil_app.bar.set_agent_name("Jarvis")
        veil_app.bar.set_listening(True)
        veil_app.qt_app.processEvents()
        assert veil_app.bar.current_mode == "listening"
        assert veil_app.bar.width() <= 260
        assert veil_app.bar.height() <= 90

        # Pressing toggle shortcut while in listening orb opens the controls popover
        veil_app.toggle_bar_visibility()
        veil_app.qt_app.processEvents()
        assert veil_app.bar.current_mode == "popover"
        veil_app.bar.collapse_to_island()
        veil_app.qt_app.processEvents()
        assert veil_app.bar.current_mode == "listening"

        veil_app.bar.set_listening(False)
        veil_app.bar.set_thinking(True, "Looking into it…")
        veil_app.qt_app.processEvents()
        assert veil_app.bar.current_mode == "thinking"

        veil_app.bar.show_reply("Opened Chrome.")
        veil_app.qt_app.processEvents()
        assert veil_app.bar.current_mode == "island"

        veil_app.bar.show_reply("Opened Chrome.", open_card=True)
        veil_app.qt_app.processEvents()
        assert veil_app.bar.current_mode == "reply"

        veil_app.bar.collapse_to_island()
        veil_app.qt_app.processEvents()
        assert veil_app.bar.current_mode == "island"

        veil_app.bar.open_popover()
        veil_app.qt_app.processEvents()
        assert veil_app.bar.current_mode == "popover"

        # Explicitly opened card MUST stay open when mic/VAD/thinking events fire
        veil_app.bar.set_listening(True)
        veil_app.qt_app.processEvents()
        assert veil_app.bar.current_mode in ("popover", "reply")

        veil_app.bar.set_listening(False)
        veil_app.qt_app.processEvents()
        assert veil_app.bar.current_mode in ("popover", "reply")

        veil_app.bar.set_thinking(True, "Looking into it…")
        veil_app.qt_app.processEvents()
        assert veil_app.bar.current_mode in ("popover", "reply")

        veil_app.bar.show_reply("Opened YouTube inside Chrome.")
        veil_app.qt_app.processEvents()
        assert veil_app.bar.current_mode == "reply"

        veil_app.bar.set_speaking(True, "Opened YouTube inside Chrome.")
        veil_app.qt_app.processEvents()
        assert veil_app.bar._speaking is True

        veil_app.bar.set_speaking(False, "")
        veil_app.qt_app.processEvents()
        assert veil_app.bar._speaking is False

        veil_app.open_settings()
        deadline2 = time.monotonic() + 4.0
        while not veil_app.settings_win._page_ready and time.monotonic() < deadline2:
            veil_app.qt_app.processEvents()
            time.sleep(0.02)
        assert veil_app.settings_win.isVisible() is True
        assert veil_app.settings_win._page_ready is True
        veil_app.settings_win.hide()

        veil_app.hide_bar()
        assert veil_app.bar.isVisible() is False

        veil_app.bar.set_listening(True)
        veil_app.bar.set_thinking(True, "Running…")
        veil_app.bar.show_reply("Done in background.")
        veil_app.bar.set_speaking(True, "Done in background.")
        veil_app.bar.set_speaking(False, "")
        veil_app.qt_app.processEvents()
        assert veil_app.bar.isVisible() is False

        veil_app.toggle_bar_visibility()
        assert veil_app.bar.isVisible() is True
        assert veil_app.bar.current_mode == "popover"
    finally:
        veil_app.cleanup()
        veil_app.bar.close()
        veil_app.overlay.close()
        veil_app.tray.hide()


def test_conversation_mode_five_minute_countdown_warning_and_standby(tmp_path, monkeypatch):
    from veil.connectors.local_commands import match_local_command

    assert match_local_command("conversation mode on").ui_command == "conversation_on"
    assert match_local_command("stop conversation").ui_command == "standby"
    assert match_local_command("conversation mode off").ui_command == "conversation_off"

    monkeypatch.setenv("APPDATA", str(tmp_path))
    veil_app = VeilApplication([], warmup=False)
    spoken: list[str] = []
    try:
        veil_app.config.agent_name = "Friday"
        veil_app.config.conversation_mode = True
        assert veil_app.config.active_listen_timeout_sec() == 300
        monkeypatch.setattr(veil_app.tts, "speak", lambda txt: spoken.append(txt))
        monkeypatch.setattr(veil_app.tts, "stop", lambda: None)

        # Simulate mic running + waking via "Hey Friday"
        veil_app.mic._running = True
        veil_app.bar.set_mic_active(True)
        veil_app._on_wake_activated(speak_cue=True)
        assert veil_app._is_awake() is True
        assert veil_app.bar._listening is True
        assert veil_app.bar._idle_remaining_sec == 300
        assert spoken == ["Yes?"]

        # Tick into pre-shutdown warning window (<= 30s left): speaks warning once with agent name
        veil_app._wake_active_until = time.monotonic() + 25.0
        veil_app._check_wake_timeout()
        assert veil_app._idle_warning_sent is True
        assert veil_app.bar._idle_warning is True
        assert 20 <= (veil_app.bar._idle_remaining_sec or 0) <= 26
        assert len(spoken) == 2 and "Friday" in spoken[1] and "idle" in spoken[1].lower()

        # Next tick inside warning window must NOT repeat warning
        veil_app._check_wake_timeout()
        assert len(spoken) == 2

        # User speaks during warning -> resets full 5-minute (300s) countdown cleanly
        veil_app._on_speech_started()
        assert veil_app._idle_warning_sent is False
        assert veil_app.bar._idle_warning is False
        assert veil_app.bar._idle_remaining_sec == 300

        # Expire full 5-minute idle countdown -> returns to standby requiring "Hey Friday"
        veil_app._wake_active_until = time.monotonic() - 1.0
        veil_app._check_wake_timeout()
        assert veil_app.bar._listening is False
        assert veil_app.bar._idle_remaining_sec is None
        assert veil_app._is_awake() is False
        assert "Friday" in spoken[-1]
    finally:
        veil_app.mic._running = False
        veil_app.cleanup()
        veil_app.bar.close()
        veil_app.overlay.close()
        veil_app.tray.hide()


def test_workspace_plugins_browser_toggle_and_continuous_chat_dictation(tmp_path, monkeypatch):
    from veil.ui.island_html import ISLAND_HTML

    monkeypatch.setenv("APPDATA", str(tmp_path))
    # Floating pill CSS must not cast outer dark rectangular drop-shadows
    assert "0 18px 45px rgba(2, 6, 23" not in ISLAND_HTML

    veil_app = VeilApplication([], warmup=False)
    appended: list[str] = []
    try:
        # Plugin persistence and browser permission sync on Workspace panel
        veil_app.plugin_store.upsert_plugin(
            name="Workspace Ping",
            description="Test tool",
            instructions="Confirm ok",
            plugin_id="ws-ping",
        )
        assert veil_app.plugin_store.get("ws-ping") is not None
        assert veil_app.dashboard.browser_pane.is_control_allowed is False
        veil_app.dashboard.set_browser_control_allowed(True)
        veil_app._on_browser_control_changed(True)
        assert veil_app.config.allow_internal_browser is True
        assert veil_app.dashboard.browser_pane.is_control_allowed is True

        # Continuous Dictate-to-Chat stays active even past idle timer and accepts speech without wake phrase
        monkeypatch.setattr(veil_app.dashboard, "append_chat_dictation", lambda txt: appended.append(txt))
        veil_app.mic._running = True
        veil_app.bar.set_mic_active(True)
        veil_app.toggle_chat_dictation(True)
        assert veil_app._chat_dictating is True

        veil_app._wake_active_until = time.monotonic() - 10.0
        veil_app._check_wake_timeout()
        assert veil_app._chat_dictating is True
        assert veil_app.bar._listening is True

        monkeypatch.setattr(veil_app.stt, "transcribe", lambda wav: "Hello Veil workspace")
        veil_app._worker_voice(b"RIFFfakewav")
        veil_app.qt_app.processEvents()
        assert appended == ["Hello Veil workspace"]
        assert veil_app._chat_dictating is True

        # Voice stop phrase cleanly ends chat dictation
        monkeypatch.setattr(veil_app.stt, "transcribe", lambda wav: "stop dictation")
        veil_app._worker_voice(b"RIFFfakewav")
        veil_app.qt_app.processEvents()
        assert veil_app._chat_dictating is False

        # Inline Composer Model Switcher, Permission Switcher & Catalog Plugin Install
        veil_app._on_workspace_model_changed("gemini", "gemini-2.5-pro")
        assert veil_app.config.provider == "gemini"
        assert veil_app.config.model == "gemini-2.5-pro"

        veil_app._on_workspace_effort_changed("extra_high")
        assert veil_app.config.thinking_effort == "extra_high"

        assert veil_app.config.agent_mode is False
        veil_app._on_workspace_agent_mode_toggled()
        assert veil_app.config.agent_mode is True

        # Dictation auto-submits immediately when Agent Mode is ON
        ran_cmds: list[str] = []
        monkeypatch.setattr(veil_app, "_run_text_command", lambda txt: ran_cmds.append(txt))
        from veil.connectors.router import ExecutionResult

        veil_app._on_task_finished(ExecutionResult(reply="open Notion and check inbox", ui_command="chat_dictation_append"), "")
        assert ran_cmds == ["open Notion and check inbox"]

        veil_app._on_workspace_permission_changed("turbo")
        assert veil_app.config.permission_mode == "turbo"
        assert veil_app.config.confirm_risky_actions is False

        veil_app.dashboard._on_install_catalog_plugin("chrome-cdp")
        assert veil_app.plugin_store.get("chrome-cdp") is not None

        # Maximize / restore toggle works cleanly without error
        veil_app.dashboard.toggle_maximize()
        veil_app.qt_app.processEvents()
        veil_app.dashboard.toggle_maximize()
    finally:
        veil_app.mic._running = False
        veil_app.cleanup()
        veil_app.bar.close()
        veil_app.overlay.close()
        veil_app.tray.hide()


def test_settings_hydrate_preserves_update_available_state():
    app = QApplication.instance() or QApplication(sys.argv)
    settings = SettingsDialog(VeilConfig(stealth_capture=True), [])
    try:
        settings._page_ready = True
        js_calls: list[str] = []
        settings.view.page().runJavaScript = lambda script, *a, **kw: js_calls.append(script)

        settings.set_update_status("Update available: v0.2.2", True, None)
        assert settings._last_update_state == ("Update available: v0.2.2", True, None)

        js_calls.clear()
        settings._hydrate_ui()
        assert len(js_calls) >= 2
        assert js_calls[0].startswith("hydrate(")
        assert 'setUpdateStatus("Update available: v0.2.2", true, null)' in js_calls[-1]
    finally:
        settings.close()
