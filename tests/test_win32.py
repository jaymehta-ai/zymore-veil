"""Tests for DPI-accurate pixel mapping, native screenshots, bounded UIA, and verified post-action state."""

from __future__ import annotations

from unittest.mock import MagicMock

from veil.config import VeilConfig
from veil.connectors.base import AgentAction
from veil.connectors.router import AgentRouter
from veil.win32.screen import ScreenShot, format_display_spec
from veil.win32.uia import UIAControl, WindowsUIA


def test_pixel_vs_norm_coordinate_mapping_with_monitor_origin():
    # Secondary monitor at physical origin (-1920, 0), 1920x1080 @ 150% DPI
    shot = ScreenShot(
        width=1920,
        height=1080,
        left=-1920,
        top=0,
        png_bytes=b"",
        jpeg_bytes=b"",
        image_width=1920,
        image_height=1080,
        monitor_index=2,
        dpi_scale_pct=150,
    )
    # Default 'pixel': 1:1 native image pixels + monitor origin
    assert shot.resolve_coords(960, 540) == (-960, 540)
    assert shot.resolve_coords(1200, 800, coord_space="pixel") == (-720, 800)
    # Explicit 'absolute': virtual desktop pixels unchanged
    assert shot.resolve_coords(-720, 800, coord_space="absolute") == (-720, 800)
    # Explicit 'norm': 0..1000 scaling
    assert shot.resolve_coords(500, 500, coord_space="norm") == (-960, 540)

    spec = format_display_spec(shot)
    assert "physical=1920x1080" in spec
    assert "origin=(-1920,0)" in spec
    assert "dpi_scale=150%" in spec
    assert "coord_space=pixel" in spec


def test_uia_control_to_dict_includes_pixel_rect_and_center():
    ctrl = UIAControl(index=1, name="Send", role="button", x=100, y=200, width=80, height=40)
    d = ctrl.to_dict()
    assert d["rect"] == [100, 200, 80, 40]
    assert d["center"] == [140, 220]


def test_verified_post_action_state_and_display_off_block():
    fake_input = MagicMock()
    fake_uia = MagicMock(spec=WindowsUIA)
    fake_uia.foreground_info.return_value = (1234, "WhatsApp")
    fake_uia.focused_element_info.return_value = {"name": "Type a message", "role": "input", "rect": [500, 900, 600, 40]}
    fake_screen = MagicMock()
    fake_screen.capture.return_value = ScreenShot(1920, 1080, 0, 0, b"", b"", 1920, 1080, 1, 100)

    # Hybrid mode -> returns verified foreground window + focused element + win32_error
    router = AgentRouter(VeilConfig(execution_mode="hybrid"), win_input=fake_input, uia=fake_uia, screen=fake_screen)
    res = router.execute_verified_action(AgentAction(action="click", x=600, y=920, coord_space="pixel"))
    assert res["ok"] is True
    assert res["foreground_window"] == "WhatsApp"
    assert res["focused_element"]["name"] == "Type a message"
    assert res["win32_error"] == 0
    fake_input.click.assert_called_once_with(600, 920, button="left", clicks=1)

    # Display Access OFF -> hard-blocked before touching Win32Input
    router.config.execution_mode = "off"
    blocked = router.execute_verified_action(AgentAction(action="click", x=600, y=920))
    assert blocked["ok"] is False
    assert blocked["blocked"] is True
    assert "Display access is turned off" in blocked["reason"]


def test_win32_input_struct_size_64bit_and_shortcut_validation():
    import ctypes
    import sys
    import pytest
    from unittest.mock import patch
    from veil.win32.cdp import CDPClient
    from veil.win32.input import INPUT, Win32Input

    if sys.maxsize > 2**32:
        assert ctypes.sizeof(INPUT) == 40
    inp = Win32Input()
    with pytest.raises(ValueError):
        inp.press_shortcut("ctrl+nonexistentkey123")
    # Issue 2: "page down" / "pgdn" / "page_up" must work in both Win32Input and CDPClient
    with patch.object(inp, "_send") as mock_send:
        inp.press_shortcut("page down")
        inp.press_shortcut("pgdn")
        inp.press_shortcut("page_up")
        assert mock_send.call_count == 3
    cdp = CDPClient()
    with patch.object(cdp, "send_cdp") as mock_cdp:
        assert "PageDown" in cdp.press_key("page down")
        assert "PageUp" in cdp.press_key("pgup")
        assert mock_cdp.call_count == 4


def test_no_window_kwargs_suppresses_console_flashes():
    import os
    from veil.win32.subprocess_util import no_window_kwargs

    kw = no_window_kwargs()
    if os.name == "nt":
        assert kw.get("creationflags", 0) != 0


def test_with_som_badges_preserves_monitor_and_dpi():
    import io
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (640, 360), (20, 20, 20)).save(buf, format="JPEG")
    shot = ScreenShot(640, 360, -1920, 0, b"", buf.getvalue(), 640, 360, monitor_index=2, dpi_scale_pct=150)
    ctrls = [UIAControl(index=1, name="Send", role="button", x=-1820, y=50, width=80, height=30)]
    badged = shot.with_som_badges(ctrls)
    assert badged.monitor_index == 2
    assert badged.dpi_scale_pct == 150
    assert badged.left == -1920
    assert badged.width == 640
