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
    deadline = time.monotonic() + 10.0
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
    deadline = time.monotonic() + 10.0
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
    deadline = time.monotonic() + 10.0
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
        # Local voice defaults ON for all providers, while remaining lazily initialized (None until used)
        assert veil_app.config.local_voice_enabled is True
        assert veil_app.config.voice_backend == "veil_local"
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

        # Reopening Veil always resets stealth ON even if config.json had stealth_capture=False
        cfg_file = tmp_path / "reopen_cfg.json"
        veil_app.config.stealth_capture = False
        veil_app.config.save(cfg_file)
        reloaded = VeilConfig.load(cfg_file)
        assert reloaded.stealth_capture is True

        # Companion must NOT jump/resize horizontally when speaking <-> listening with subtitles OFF
        veil_app.bar.set_bar_style("pet")
        veil_app.bar.set_subtitles_enabled(False)
        veil_app.bar.move(111, 73)
        veil_app.bar.set_voice_state("listening")
        veil_app.qt_app.processEvents()
        pos_before = (veil_app.bar.x(), veil_app.bar.y(), veil_app.bar.width(), veil_app.bar.height())
        for st in ("speaking", "listening", "speaking", "listening"):
            veil_app.bar.set_voice_state(st)
            veil_app.qt_app.processEvents()
            assert (veil_app.bar.x(), veil_app.bar.y(), veil_app.bar.width(), veil_app.bar.height()) == pos_before

        # Issue 3: STT detection with installed faster-whisper (zero eager import on startup)
        stt_ok, stt_msg = veil_app._check_stt_available()
        assert stt_ok is True
        assert stt_msg == ""

        # Unified Mic + Sound toggle UX + 1s silence default
        assert veil_app.config.vad_silence_ms == 1000
        assert veil_app.config.sound_enabled is True
        veil_app.toggle_sound()
        assert veil_app.config.sound_enabled is False
        assert veil_app.config.one_way_subtitles is True
        veil_app.toggle_sound()
        assert veil_app.config.sound_enabled is True

        # Ctrl+Space companion recovery from off-screen coordinates
        veil_app.bar.move(-9999, -9999)
        veil_app.bar.hide()
        veil_app.toggle_bar_visibility()
        veil_app.qt_app.processEvents()
        assert veil_app.bar.isVisible() is True
        assert veil_app.bar.x() > -5000 and veil_app.bar.y() > -5000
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
    # Pruned Settings: zero leftover settingsBridge., zero legacy bloat, active controls present
    assert "settingsBridge." not in SETTINGS_HTML
    assert 'class="btn" id="btnOpenDebugTerminal"' in SETTINGS_HTML
    assert "bridge.on_open_debug_terminal()" in SETTINGS_HTML
    assert 'id="sound_enabled"' in SETTINGS_HTML
    assert 'id="show_subtitles"' in SETTINGS_HTML
    assert 'id="meet_audio_device"' in SETTINGS_HTML
    assert 'id="vad_silence_ms"' in SETTINGS_HTML
    assert "screenshot_quality" not in SETTINGS_HTML
    assert "continuous_screen_stream" not in SETTINGS_HTML
    assert "telemetry_enabled" not in SETTINGS_HTML
    assert "wake_word_enabled" not in SETTINGS_HTML


def test_startup_skips_greeting_and_wake_word_standby_hands_off(tmp_path, monkeypatch):
    import time
    from unittest.mock import MagicMock

    monkeypatch.setenv("APPDATA", str(tmp_path))
    veil_app = VeilApplication([], warmup=False)
    try:
        # 1. _startup_warmup must pass greet_prompt="" (no scripted greeting read back by agy) in native mode
        veil_app.config.auto_start_voice = True
        veil_app.config.sound_enabled = True
        veil_app.config.local_voice_enabled = False
        veil_app.config.voice_backend = "cli_native"
        veil_app.router.warmup = MagicMock()
        veil_app.router.build_voice_cli_argv = MagicMock(return_value=("antigravity", ["agy"]))
        veil_app.pty_voice.start_live_voice = MagicMock(return_value={"ok": True})
        veil_app._startup_warmup()
        veil_app.pty_voice.start_live_voice.assert_called_once()
        assert veil_app.pty_voice.start_live_voice.call_args.kwargs.get("greet_prompt") == ""
        assert veil_app.pty_voice.start_live_voice.call_args.kwargs.get("wake_message") == ""

        # 2. Wake-word standby ignores non-wake speech and triggers live voice on "Hey JARVIS"
        veil_app.config.agent_name = "JARVIS"
        veil_app.config.wake_word = ""
        veil_app.config.wake_word_enabled = True
        fake_mic = MagicMock()
        fake_mic.is_running = True
        fake_stt = MagicMock()
        veil_app.mic = fake_mic
        veil_app.stt = fake_stt
        veil_app._voice_state = "idle"
        veil_app._wake_standby = True

        events = []
        veil_app.bridge.local_ws_ui_action.connect(lambda k, p: events.append((k, p)))

        fake_stt.transcribe.return_value = "What time is the meeting?"
        veil_app._on_utterance_ready(b"wav")
        t0 = time.monotonic()
        while veil_app._wake_checking and time.monotonic() - t0 < 2.0:
            time.sleep(0.01)
        veil_app.qt_app.processEvents()
        assert events == []

        fake_stt.transcribe.return_value = "Hey JARVIS"
        veil_app._on_utterance_ready(b"wav")
        t0 = time.monotonic()
        while veil_app._wake_checking and time.monotonic() - t0 < 2.0:
            time.sleep(0.01)
        veil_app.qt_app.processEvents()
        assert any(k == "wake_triggered" for k, _ in events)
        assert veil_app._wake_standby is False
        fake_mic.stop.assert_called()

        # 3. Changing agent_name updates effective_wake_word & clears stale override
        veil_app.config.wake_word = "OldName"
        veil_app._handle_local_server_action("update_settings", {"settings": {"agent_name": "Nova"}})
        assert veil_app.config.agent_name == "Nova"
        assert veil_app.config.wake_word == ""
        assert veil_app.config.effective_wake_word == "Nova"

        # 4. Greeting prefixes ("hey", "hi", "okay", "hello") work with dynamic agent name & toggle off stops standby
        from veil.voice.wake import match_wake_word
        for phrase in ("hey jarvis", "hi jarvis", "Hey JARVIS, open Chrome"):
            assert match_wake_word(phrase, wake_word="JARVIS", enabled=True).matched is True
        for phrase in ("hey nova", "hi nova", "okay nova"):
            assert match_wake_word(phrase, wake_word="Nova", enabled=True).matched is True

        veil_app._wake_standby = True
        veil_app.config.wake_word_enabled = False
        veil_app._sync_wake_standby()
        assert veil_app._wake_standby is False

        # 5. 5-sample wake-word training saves centroid + matches same audio
        import io, math, struct, wave
        from veil.voice.wake import WakeEnrollmentStore

        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(16000)
            frames = [int(12000 * math.sin(2 * math.pi * 440 * i / 16000)) for i in range(16000)]
            wf.writeframes(struct.pack(f"<{len(frames)}h", *frames))
        sample_wav = buf.getvalue()

        store = WakeEnrollmentStore(path=tmp_path / "wake_enrollment.json")
        veil_app._wake_store = store
        veil_app._wake_training = True
        veil_app._wake_training_samples = []
        veil_app._wake_training_transcripts = []
        veil_app.stt = None
        for _ in range(5):
            veil_app._on_utterance_ready(sample_wav)
        t0 = time.monotonic()
        while not store.status("Nova")["trained"] and time.monotonic() - t0 < 2.0:
            veil_app.qt_app.processEvents()
            time.sleep(0.01)
        assert veil_app._wake_training is False
        assert store.status("Nova")["trained"] is True
        assert store.status("Nova")["samples"] == 5
        assert store.matches_audio("Nova", sample_wav) is True

        # 6. Closing live voice (pty_voice.is_live clearing asynchronously) MUST re-arm wake standby
        veil_app.config.wake_word_enabled = True
        veil_app._wake_standby = False
        veil_app._voice_state = "listening"
        fake_mic.is_running = False
        fake_mic.start.reset_mock()
        fake_mic.start.side_effect = lambda: setattr(fake_mic, "is_running", True)
        fake_mic.stop.side_effect = lambda: setattr(fake_mic, "is_running", False)
        live_flag = {"on": True}

        def _fake_stop():
            time.sleep(0.05)
            live_flag["on"] = False

        monkeypatch.setattr(type(veil_app.pty_voice), "is_live", property(lambda _s: live_flag["on"]))
        veil_app.pty_voice.stop_live_voice = _fake_stop
        veil_app.toggle_voice()
        # Wait for async stop + sync_wake signal
        t0 = time.monotonic()
        while live_flag["on"] and time.monotonic() - t0 < 2.0:
            veil_app.qt_app.processEvents()
            time.sleep(0.01)
        for _ in range(10):
            veil_app.qt_app.processEvents()
            time.sleep(0.01)
        assert veil_app._wake_standby is True
        fake_mic.start.assert_called()

        # 7. _build_local_server_state() MUST succeed with an active conversation (read_transcript, not load_messages)
        cid = veil_app.router.conversations.create_conversation(provider="antigravity", title="Test")
        veil_app.router.conversations.append_turn(cid, "user", "Hello", provider="antigravity")
        veil_app.router.active_conversation_id = cid
        state = veil_app._build_local_server_state()
        assert state["active_conversation"]["id"] == cid
        assert len(state["active_conversation"]["messages"]) == 1

        # 8. Second wake utterance fires again cleanly after re-arm!
        events.clear()
        fake_stt.transcribe.return_value = "Hey Nova"
        veil_app.stt = fake_stt
        veil_app._on_utterance_ready(b"wav")
        t0 = time.monotonic()
        while veil_app._wake_checking and time.monotonic() - t0 < 2.0:
            time.sleep(0.01)
        veil_app.qt_app.processEvents()
        assert any(k == "wake_triggered" for k, _ in events)
        assert veil_app._wake_standby is False
    finally:
        veil_app.cleanup()
