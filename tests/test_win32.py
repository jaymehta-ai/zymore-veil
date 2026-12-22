import ctypes
import sys

from PySide6.QtWidgets import QApplication

from veil.ui.bar import FloatingBar
from veil.ui.overlay import StealthOverlay
from veil.win32.input import INPUT, Win32Input, _get_os_app_index
from veil.win32.screen import ScreenCapture
from veil.win32.stealth import is_capture_excluded, set_capture_excluded
from veil.win32.uia import WindowsUIA


def test_win32_input_struct_size_64bit():
    if ctypes.sizeof(ctypes.c_void_p) == 8:
        assert ctypes.sizeof(INPUT) == 40


def test_shortcut_validation():
    inp = Win32Input()
    try:
        inp.press_shortcut("")
        assert False, "Expected ValueError on empty shortcut"
    except ValueError:
        pass
    try:
        inp.press_shortcut("ctrl+nonexistentkey123")
        assert False, "Expected ValueError on invalid key"
    except ValueError:
        pass


def test_screen_capture_and_norm_mapping():
    fast_shot = ScreenCapture().capture(max_edge=960, jpeg_quality=65)
    assert fast_shot.width > 0
    assert fast_shot.height > 0
    assert len(fast_shot.jpeg_bytes) > 100
    assert fast_shot.png_bytes == b""

    shot = ScreenCapture().capture(max_edge=800, include_png=True)
    assert len(shot.png_bytes) > 100
    px, py = shot.norm_to_screen(500, 500)
    assert shot.left <= px <= shot.left + shot.width
    assert shot.top <= py <= shot.top + shot.height

    zoomed = shot.crop_normalized(500, 500, 500, 500)
    zx, zy = zoomed.norm_to_screen(500, 500)
    assert shot.left + shot.width // 2 <= zx <= shot.left + shot.width
    assert shot.top + shot.height // 2 <= zy <= shot.top + shot.height


def test_uia_foreground_runs_safely():
    title, controls = WindowsUIA().list_controls(max_controls=10, timeout_sec=0.3)
    assert isinstance(title, str)
    assert isinstance(controls, list)


def test_list_displays_and_open_windows():
    displays = ScreenCapture.list_displays()
    assert len(displays) >= 1
    assert displays[0].width > 0
    windows = WindowsUIA().list_open_windows()
    assert isinstance(windows, list)


def test_stealth_wda_excludefromcapture_on_qt_windows():
    app = QApplication.instance() or QApplication(sys.argv)
    bar = FloatingBar(stealth_enabled=True, tts_enabled=True)
    bar.show()
    app.processEvents()

    hwnd = int(bar.winId())
    assert hwnd != 0
    assert set_capture_excluded(hwnd, True) is True
    assert is_capture_excluded(hwnd) is True

    assert set_capture_excluded(hwnd, False) is True
    assert is_capture_excluded(hwnd) is False
    bar.close()

    overlay = StealthOverlay(stealth_enabled=True)
    overlay.show_highlight(100, 100, 80, 40, "Test", duration_ms=200)
    app.processEvents()
    ohwnd = int(overlay.winId())
    assert is_capture_excluded(ohwnd) is True
    overlay.clear_all()
    overlay.close()


def test_chrome_resolution_never_requires_terminal():
    inp = Win32Input()
    idx = _get_os_app_index()
    assert len(idx) > 0
    chrome_path = inp._resolve_windows_app("chrome.exe")
    edge_path = inp._resolve_windows_app("msedge.exe")
    # On Windows at least Edge or Chrome is installed via App Paths / OS Registry
    assert chrome_path is not None or edge_path is not None


def test_display_spec_delta_uia_trees_and_cdp_fallback():
    from veil.connectors.base import format_controls_context
    from veil.win32.cdp import CDPClient
    from veil.win32.dpi import get_monitor_dpi_scale
    from veil.win32.screen import ScreenShot, format_display_spec
    from veil.win32.uia import UIAControl

    scale = get_monitor_dpi_scale(0, 0, 1920, 1080)
    assert isinstance(scale, int) and scale >= 100

    shot = ScreenShot(
        width=1920,
        height=1080,
        left=0,
        top=0,
        png_bytes=b"",
        jpeg_bytes=b"",
        image_width=1280,
        image_height=720,
        monitor_index=1,
        dpi_scale_pct=125,
    )
    spec = format_display_spec(shot, quality="balanced")
    assert "physical=1920x1080" in spec
    assert "sent_image=1280x720" in spec
    assert "dpi_scale=125%" in spec
    assert "normalized 0..1000" in spec

    c1 = UIAControl(index=1, name="Search", role="Edit", x=100, y=50, width=200, height=40)
    c2 = UIAControl(index=2, name="Send", role="Button", x=320, y=50, width=80, height=40)
    c3 = UIAControl(index=2, name="Attach", role="Button", x=420, y=50, width=60, height=40)

    full = format_controls_context("Chrome", [c1, c2], display_spec=spec, shot=shot)
    assert "Visible UIA controls:" in full and "norm(" in full and spec in full

    delta = format_controls_context(
        "Chrome",
        [c1, c3],
        display_spec=spec,
        shot=shot,
        prev_window="Chrome",
        prev_controls=[c1, c2],
    )
    assert "Delta UIA controls (1 unchanged):" in delta
    assert "Attach" in delta
    assert "- removed Button: 'Send'" in delta

    # Unreachable debug port fails closed cleanly without blocking
    assert CDPClient(port=59991).is_available() is False


def test_no_window_kwargs_suppresses_console_flashes():
    import subprocess
    import sys

    from veil.win32.subprocess_util import no_window_kwargs

    kw = no_window_kwargs()
    if sys.platform == "win32":
        assert kw["creationflags"] == subprocess.CREATE_NO_WINDOW
        assert kw["startupinfo"].dwFlags & subprocess.STARTF_USESHOWWINDOW
        assert kw["startupinfo"].wShowWindow == 0


def test_installed_apps_dictionary_detects_real_windows_apps():
    from veil.win32.input import find_installed_app, list_installed_apps

    apps = list_installed_apps()
    assert isinstance(apps, dict)
    assert len(apps) > 10
    match = find_installed_app("whatsapp")
    if match is not None:
        label, target = match
        assert "whatsapp" in label.lower()
        assert target.startswith("shell:AppsFolder\\") or target.lower().endswith((".exe", ".lnk"))
    assert find_installed_app("chrome") is not None


def test_cdp_active_page_prefers_live_browser_window_title_and_last_url(monkeypatch):
    from veil.win32.cdp import CDPClient

    pages = [
        {"type": "page", "url": "https://mail.google.com/mail/u/0/", "title": "Inbox - Gmail", "webSocketDebuggerUrl": "ws://127.0.0.1:9222/page/1"},
        {"type": "page", "url": "https://www.instagram.com/direct/inbox/", "title": "Instagram • Chats", "webSocketDebuggerUrl": "ws://127.0.0.1:9222/page/2"},
    ]

    class FakeResp:
        status_code = 200

        def json(self):
            return pages

    class FakeClient:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass

        def get(self, *a, **kw):
            return FakeResp()

    monkeypatch.setattr("veil.win32.cdp.httpx.Client", FakeClient)
    cdp = CDPClient()
    # Active browser window title matches second tab -> selects page/2 instead of first http tab
    monkeypatch.setattr(cdp, "_detect_active_tab_title", lambda: "instagram • chats")
    hit = cdp.active_page_ws()
    assert hit is not None and hit[0].endswith("/page/2")

    # Without a live browser title match, _last_url is used as fallback
    monkeypatch.setattr(cdp, "_detect_active_tab_title", lambda: "")
    cdp._last_url = "https://www.instagram.com/direct/inbox/"
    hit2 = cdp.active_page_ws()
    assert hit2 is not None and hit2[0].endswith("/page/2")


def test_frame_stream_buffer_uses_max_edge_and_clears_on_stop():
    import time
    from veil.win32.screen import FrameStreamBuffer, ScreenShot

    calls: list[dict] = []

    class FakeCapturer:
        def capture(self, max_edge=1280, jpeg_quality=72, monitor_index=1):
            calls.append({"max_edge": max_edge, "jpeg_quality": jpeg_quality, "monitor_index": monitor_index})
            return ScreenShot(1920, 1080, 0, 0, b"", b"jpg", 1280, 720, monitor_index=monitor_index, dpi_scale_pct=125)

    buf = FrameStreamBuffer(capturer=FakeCapturer(), fps=5.0, max_frames=3)
    buf.configure(monitor_index=2, max_dim=960, jpeg_quality=65)
    buf.start()
    try:
        deadline = time.monotonic() + 1.5
        while not calls and time.monotonic() < deadline:
            time.sleep(0.02)
        shot = buf.latest(max_age_sec=2.0)
        assert shot is not None
        assert calls[0] == {"max_edge": 960, "jpeg_quality": 65, "monitor_index": 2}
    finally:
        buf.stop()
    assert buf.latest(max_age_sec=10.0) is None


def test_with_som_badges_preserves_monitor_and_dpi():
    import io
    from PIL import Image
    from veil.win32.screen import ScreenShot
    from veil.win32.uia import UIAControl

    im = Image.new("RGB", (320, 180), (20, 20, 20))
    bio = io.BytesIO()
    im.save(bio, format="JPEG")
    shot = ScreenShot(1920, 1080, 1920, 0, b"", bio.getvalue(), 320, 180, monitor_index=2, dpi_scale_pct=150, _pil_image=im)
    ctrl = UIAControl(index=1, name="OK", role="button", x=2000, y=100, width=80, height=30)
    badged = shot.with_som_badges([ctrl])
    assert badged.monitor_index == 2
    assert badged.dpi_scale_pct == 150


def test_resolve_local_file_handles_fuzzy_folder_and_filename(tmp_path):
    from veil.win32.input import resolve_local_file

    folder = tmp_path / "visa2"
    folder.mkdir()
    target = folder / "Passport Scan.pdf"
    target.write_bytes(b"%PDF-1.4")
    (folder / "other.txt").write_text("hi", encoding="utf-8")

    # Simulates Whisper spacing typo 'visa 2' + spoken filename 'passport scan'
    found = resolve_local_file(str(tmp_path / "visa 2"), "passport scan")
    assert found == target


