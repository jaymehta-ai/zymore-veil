"""Part 2 verification tests: Auto/Turbo/Review permission modes, voice/dictate sync, direct greeting, and Win11 Snap hit-testing."""

from __future__ import annotations

import io
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
from PIL import Image

from veil.config import VeilConfig, save_profile_md
from veil.connectors.base import build_session_context_header, build_startup_greeting_prompt
from veil.connectors.router import AgentRouter
from veil.win32.screen import DisplayInfo, ScreenShot


def _make_mock_router(permission_mode: str):
    fake_input = MagicMock()
    fake_uia = MagicMock()
    fake_uia.foreground_info.return_value = (1, "Notepad")
    fake_uia.focused_element_info.return_value = {"name": "Editor", "role": "input"}
    fake_screen = MagicMock()
    fake_screen.grab_array.return_value = (
        np.zeros((100, 100, 3), dtype=np.uint8),
        DisplayInfo(1, "D1", 0, 0, 100, 100, True, 100),
        "dxcam:dxgi",
    )
    buf = io.BytesIO()
    Image.new("RGB", (100, 100), (0, 0, 0)).save(buf, format="JPEG")
    fake_shot = ScreenShot(100, 100, 0, 0, b"", buf.getvalue(), 100, 100, 1, 100, "dxcam:dxgi")
    fake_screen.capture.return_value = fake_shot
    fake_screen.wait_for_settle.return_value = {
        "settled": True,
        "settle_ms": 120.0,
        "changed_bbox": [5, 5, 20, 20],
        "shot": fake_shot,
    }
    cfg = VeilConfig(execution_mode="hybrid", permission_mode=permission_mode, hardware_override_pause=False)
    return AgentRouter(cfg, win_input=fake_input, uia=fake_uia, screen=fake_screen), fake_input


def test_desktop_act_auto_turbo_and_review_modes():
    steps = [{"action": "click", "x": 50, "y": 50, "coord_space": "pixel", "risky": True, "reason": "Click toolbar"}]

    # 1. Auto mode executes normal click immediately WITHOUT blocking on a confirm dialog
    r_auto, inp_auto = _make_mock_router("auto")
    called_auto = []
    res_auto = r_auto.execute_batch_actions(steps, confirm_fn=lambda d: (called_auto.append(d), False)[1], return_frame=False)
    assert res_auto["ok"] is True
    assert called_auto == []
    inp_auto.click.assert_called_once()

    # 2. Turbo (bypass) executes everything immediately with zero prompts
    r_turbo, inp_turbo = _make_mock_router("turbo")
    called_turbo = []
    res_turbo = r_turbo.execute_batch_actions(
        [{"action": "press", "shortcut": "enter", "risky": True, "reason": "Delete item"}],
        confirm_fn=lambda d: (called_turbo.append(d), False)[1],
        return_frame=False,
    )
    assert res_turbo["ok"] is True
    assert called_turbo == []
    inp_turbo.press_shortcut.assert_called_once()

    # 3. Review mode ALWAYS triggers approval prompt and respects Deny / Approve
    r_rev, inp_rev = _make_mock_router("review")
    seen_rev = []
    res_deny = r_rev.execute_batch_actions(steps, confirm_fn=lambda d: (seen_rev.append(d), False)[1], return_frame=False)
    assert res_deny["ok"] is False
    assert len(seen_rev) == 1
    assert inp_rev.click.call_count == 0

    res_allow = r_rev.execute_batch_actions(steps, confirm_fn=lambda d: True, return_frame=False)
    assert res_allow["ok"] is True
    inp_rev.click.assert_called_once()


def test_startup_greeting_uses_profile_md_and_forbids_meta_narration(tmp_path):
    save_profile_md("Preferred Name: Mr. Mehta\nRole: Founder", config_dir=tmp_path)
    cfg = VeilConfig()
    assert cfg.auto_start_voice is True
    assert cfg.resolve_preferred_address(config_dir=tmp_path) == "Mr. Mehta"

    greet = build_startup_greeting_prompt(cfg.resolve_preferred_address(config_dir=tmp_path))
    assert "Hi Mr. Mehta, how are you?" in greet
    assert "Do NOT narrate" in greet

    hdr = build_session_context_header(
        profile_text=cfg.format_personal_context(config_dir=tmp_path),
        display_mode="hybrid",
        agent_name="Veil",
        user_name="Mr. Mehta",
    )
    assert "zero meta-narration" in hdr.lower()
    assert "Address the user as: Mr. Mehta." in hdr


def test_companion_click_and_dictate_share_unified_voice_pipeline():
    from veil.ui.app import VeilApplication

    vapp = VeilApplication(warmup=False)
    vapp.local_server.start()
    try:
        # Verify BOTH companion single-click and Workspace Mic signal invoke the exact same live voice pipeline
        # and transition voice_state accurately (connecting -> idle on failure, never lying as "listening").
        started_calls: list[str] = []
        vapp.config.sound_enabled = True
        vapp.config.local_voice_enabled = False
        vapp.config.voice_backend = "cli_native"

        with patch.object(vapp.router, "select_provider", return_value=MagicMock(id="antigravity")), patch.object(
            vapp.router, "build_voice_cli_argv", return_value=("antigravity", ["fake-agy"])
        ), patch.object(
            vapp.pty_voice,
            "start_live_voice",
            side_effect=lambda pid, argv, **kw: (started_calls.append(pid), {"ok": False, "error": "mock fail"})[1],
        ):
            vapp.bar.toggle_voice.emit()
            import time

            deadline = time.monotonic() + 2.0
            while time.monotonic() < deadline and (not started_calls or vapp._voice_state != "idle"):
                vapp.qt_app.processEvents()
                time.sleep(0.02)
            assert started_calls == ["antigravity"]
            assert vapp._voice_state == "idle"

            vapp.dashboard.chat_dictation_toggled.emit()
            deadline = time.monotonic() + 2.0
            while time.monotonic() < deadline and len(started_calls) < 2:
                vapp.qt_app.processEvents()
                time.sleep(0.02)
            assert started_calls == ["antigravity", "antigravity"]

        # Verify toggle_dictate enters dictating state and inserts Whisper transcript into composer
        fake_mic = MagicMock(is_running=False)
        fake_stt = MagicMock()
        fake_stt.transcribe.return_value = "Open my downloads folder"
        vapp.mic = fake_mic
        vapp.stt = fake_stt
        dictated_ws: list[str] = []
        vapp.local_server.broadcast_dictation_text = lambda text, final=True: dictated_ws.append(text)  # type: ignore[method-assign]

        with patch.object(vapp, "_ensure_one_way_mic", return_value=(True, "")), patch.object(
            vapp.dashboard, "append_chat_dictation"
        ) as mock_append, patch.object(vapp, "_run_text_command") as mock_run:
            vapp.toggle_dictate()
            assert vapp._voice_state == "dictating"
            assert vapp._dictating is True
            fake_mic.start.assert_called_once()

            fake_mic.is_running = True
            vapp._on_utterance_ready(b"fake-wav")
            # Process background transcription thread + Qt queued signal
            import time

            deadline = time.monotonic() + 2.0
            while time.monotonic() < deadline and not dictated_ws:
                vapp.qt_app.processEvents()
                time.sleep(0.02)

            assert dictated_ws == ["Open my downloads folder"]
            mock_append.assert_called_once_with("Open my downloads folder")
            mock_run.assert_not_called()
            assert vapp._voice_state == "idle"
    finally:
        vapp.cleanup()


def test_dashboard_win11_snap_hit_testing():
    from veil.ui.app import VeilApplication

    vapp = VeilApplication(warmup=False)
    vapp.local_server.start()
    try:
        dash = vapp.dashboard
        dash.resize(1000, 720)
        dash.show()
        vapp.qt_app.processEvents()

        # Corners & edges
        assert dash._hit_test_point(2, 2) == 13  # HTTOPLEFT
        assert dash._hit_test_point(998, 2) == 14  # HTTOPRIGHT
        assert dash._hit_test_point(2, 718) == 16  # HTBOTTOMLEFT
        assert dash._hit_test_point(998, 718) == 17  # HTBOTTOMRIGHT
        assert dash._hit_test_point(2, 200) == 10  # HTLEFT
        assert dash._hit_test_point(998, 200) == 11  # HTRIGHT
        assert dash._hit_test_point(400, 2) == 12  # HTTOP
        assert dash._hit_test_point(400, 718) == 15  # HTBOTTOM

        # Titlebar drag zone -> HTCAPTION (2)
        assert dash._hit_test_point(200, 18) == 2

        # Maximize button -> HTMAXBUTTON (9) for Windows 11 Snap Layouts!
        mg = dash._btn_max.geometry()
        assert dash._hit_test_point(mg.center().x(), mg.center().y()) == 9

        # Min & Close buttons -> HTCLIENT (1)
        assert dash._hit_test_point(dash._btn_min.geometry().center().x(), dash._btn_min.geometry().center().y()) == 1
        assert dash._hit_test_point(dash._btn_close.geometry().center().x(), dash._btn_close.geometry().center().y()) == 1
    finally:
        vapp.cleanup()


def test_frontend_dist_built():
    dist_index = Path(__file__).resolve().parent.parent / "frontend" / "dist" / "index.html"
    assert dist_index.is_file(), "Expected frontend/dist/index.html to be built"


def test_zero_backdrop_blur_in_frontend_src():
    src_dir = Path(__file__).resolve().parent.parent / "frontend" / "src"
    for p in src_dir.rglob("*"):
        if p.suffix not in {".ts", ".tsx", ".css"}:
            continue
        txt = p.read_text(encoding="utf-8")
        assert "backdrop-blur" not in txt, f"Found backdrop-blur in {p}"
        assert "backdrop-filter" not in txt, f"Found backdrop-filter in {p}"


def test_failed_pty_startup_never_claims_listening_and_stale_click_starts_fresh():
    import time
    from veil.connectors.pty_voice import HiddenConPTYVoice
    from veil.ui.app import VeilApplication

    # (a) Failed/timed-out PTY startup resets voice_state to "idle" and never emits "listening"
    states: list[str] = []
    voice = HiddenConPTYVoice(on_voice_state=states.append)
    with patch.object(voice, "prewarm", return_value=True), patch.object(
        voice, "_write", return_value=True
    ), patch.object(voice, "close") as mock_close:
        voice._ready_evt.set()
        res = voice.start_live_voice("antigravity", ["fake"], ready_timeout=0.1, handshake_timeout=0.2)
    assert res["ok"] is False
    assert res["connected_signal"] is False
    assert "listening" not in states
    assert states[-1] == "idle"
    assert voice.is_live is False
    mock_close.assert_called_once()

    # (b) Companion single-click starts live voice cleanly on FIRST click even if voice_state was stale ("listening")
    vapp = VeilApplication(warmup=False)
    try:
        vapp.config.sound_enabled = True
        vapp.config.local_voice_enabled = False
        vapp.config.voice_backend = "cli_native"
        vapp._voice_state = "listening"  # stale UI state while PTY is actually dead
        assert vapp.pty_voice.is_live is False
        started: list[str] = []
        with patch.object(vapp.router, "select_provider", return_value=MagicMock(id="antigravity")), patch.object(
            vapp.router, "build_voice_cli_argv", return_value=("antigravity", ["fake-agy"])
        ), patch.object(
            vapp.pty_voice,
            "start_live_voice",
            side_effect=lambda pid, argv, **kw: (started.append(pid), {"ok": False, "error": "done"})[1],
        ):
            vapp.bar.toggle_voice.emit()
            deadline = time.monotonic() + 2.0
            while time.monotonic() < deadline and not started:
                vapp.qt_app.processEvents()
                time.sleep(0.02)
        assert started == ["antigravity"]
    finally:
        vapp.cleanup()
