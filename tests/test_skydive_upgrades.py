"""Tests for dxcam fallback, settle/changed_bbox detection, batched veil_desktop_act safety, and veil_annotate."""

from __future__ import annotations

import io
from unittest.mock import MagicMock, patch

import numpy as np
import pytest
from PIL import Image

from veil.config import VeilConfig
from veil.connectors.router import AgentRouter
from veil.ui.annotate_overlay import validate_annotations
from veil.win32.screen import DisplayInfo, ScreenCapture, ScreenShot, compute_changed_bbox


def test_compute_changed_bbox_and_crop_pixel_rect():
    before = np.zeros((200, 300, 3), dtype=np.uint8)
    after = before.copy()
    assert compute_changed_bbox(before, after) is None

    after[40:80, 100:160, :] = 200
    bbox = compute_changed_bbox(before, after, diff_threshold=14.0, stride=4)
    assert bbox is not None
    x, y, w, h = bbox
    assert 96 <= x <= 104 and 36 <= y <= 44 and w >= 56 and h >= 36

    buf = io.BytesIO()
    Image.fromarray(after, mode="RGB").save(buf, format="JPEG")
    shot = ScreenShot(300, 200, 10, 20, b"", buf.getvalue(), 300, 200, 1, 125, "dxcam:dxgi")
    cropped = shot.crop_pixel_rect(bbox, pad=10)
    assert cropped.left == 10 + max(0, x - 10)
    assert cropped.top == 20 + max(0, y - 10)
    assert cropped.width < 300 and cropped.height < 200


def test_dxcam_falls_back_to_mss_on_error():
    cap = ScreenCapture(prefer_dxcam=True)
    fake_disp = DisplayInfo(1, "Display 1", 0, 0, 100, 80, True, 100)
    bad_cam = MagicMock()
    bad_cam.grab.side_effect = RuntimeError("DXGI access lost")

    class _FakeRaw:
        size = (100, 80)
        bgra = bytes(100 * 80 * 4)

    fake_sct = MagicMock()
    fake_sct.monitors = [None, {"left": 0, "top": 0, "width": 100, "height": 80}]
    fake_sct.grab.return_value = _FakeRaw()

    with patch.object(cap, "get_display", return_value=fake_disp), patch.object(
        cap, "_get_dxcam_camera", return_value=(bad_cam, "dxcam:dxgi")
    ), patch.object(cap, "_get_sct", return_value=fake_sct):
        arr, disp, backend = cap.grab_array(1)
        assert backend == "mss"
        assert arr.shape == (80, 100, 3)


def test_batched_desktop_act_safety_cap_risky_and_kill_switch():
    fake_input = MagicMock()
    fake_uia = MagicMock()
    fake_uia.foreground_info.return_value = (1, "Notepad")
    fake_uia.focused_element_info.return_value = {"name": "Editor", "role": "input"}
    fake_screen = MagicMock()
    fake_screen.grab_array.return_value = (np.zeros((100, 100, 3), dtype=np.uint8), DisplayInfo(1, "D1", 0, 0, 100, 100, True, 100), "dxcam:dxgi")
    buf = io.BytesIO()
    Image.new("RGB", (100, 100), (0, 0, 0)).save(buf, format="JPEG")
    fake_shot = ScreenShot(100, 100, 0, 0, b"", buf.getvalue(), 100, 100, 1, 100, "dxcam:dxgi")
    fake_screen.wait_for_settle.return_value = {"settled": True, "settle_ms": 150.0, "changed_bbox": [10, 10, 20, 20], "shot": fake_shot}

    # 1. Risky action inside batch must NOT bypass confirmation
    router = AgentRouter(
        VeilConfig(execution_mode="hybrid", permission_mode="auto", hardware_override_pause=True),
        win_input=fake_input,
        uia=fake_uia,
        screen=fake_screen,
    )
    res_risky = router.execute_batch_actions(
        [
            {"action": "wait_ms", "ms": 10},
            {"action": "press", "shortcut": "enter", "risky": True, "reason": "Send message"},
        ],
        confirm_fn=lambda _desc: False,
        return_frame=False,
    )
    assert res_risky["ok"] is False
    assert len(res_risky["executed"]) == 1
    assert "cancelled" in res_risky["aborted_reason"].lower()

    # 2. Physical mouse kill switch aborts remaining steps mid-batch
    cursors = iter([(50, 50), (50, 50), (400, 400)])
    with patch("veil.connectors.router._get_cursor_pos", side_effect=lambda: next(cursors, (400, 400))):
        res_ks = router.execute_batch_actions(
            [{"action": "wait_ms", "ms": 10}, {"action": "wait_ms", "ms": 10}, {"action": "wait_ms", "ms": 10}],
            return_frame=True,
            frame_mode="changed_crop",
        )
    assert res_ks["ok"] is False
    assert len(res_ks["executed"]) == 1
    assert "physical mouse" in res_ks["aborted_reason"].lower()
    assert res_ks["changed_bbox"] == [10, 10, 20, 20]
    assert bool(res_ks.get("image_b64")) is True

    # 3. Mid-turn cancel_active() is NOT overwritten by a follow-up execute_batch_actions() call
    router.cancel_active()
    res_cancel = router.execute_batch_actions([{"action": "wait_ms", "ms": 10}], return_frame=False)
    assert res_cancel["ok"] is False
    assert "cancelled" in res_cancel["aborted_reason"].lower()
    assert len(res_cancel["executed"]) == 0
    # Resetting via new user turn clears the cancel flag cleanly
    router._cancel_requested = False

    # 4. Display Access OFF hard-blocks batch immediately
    router.config.execution_mode = "off"
    res_off = router.execute_batch_actions([{"action": "wait_ms", "ms": 10}])
    assert res_off["blocked"] is True
    assert "Display access is turned off" in res_off["reason"]


def test_validate_annotations_accepts_valid_and_rejects_invalid():
    valid = validate_annotations(
        [
            {"type": "circle", "x": 100, "y": 200, "r": 30, "label": "Click here"},
            {"type": "arrow", "x1": 10, "y1": 20, "x2": 100, "y2": 200},
            {"type": "rect", "x": 50, "y": 60, "w": 120, "h": 40},
            {"type": "pointer", "x": 300, "y": 400},
            {"type": "label", "x": 10, "y": 10, "text": "Step 1"},
        ]
    )
    assert len(valid) == 5
    assert valid[3]["type"] == "dot"
    with pytest.raises(ValueError, match="Unsupported annotation type"):
        validate_annotations([{"type": "polygon", "x": 0, "y": 0}])
