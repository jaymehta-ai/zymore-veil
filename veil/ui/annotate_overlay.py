"""Stealth click-through PySide6 annotation overlay (`WDA_EXCLUDEFROMCAPTURE` + Win32 click-through styles)."""

from __future__ import annotations

import ctypes
import math
import sys
from typing import Any

from PySide6.QtCore import QPointF, QRectF, QTimer, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QGuiApplication, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from ..win32.dpi import match_qt_screen, physical_point_to_logical
from ..win32.screen import ScreenCapture
from ..win32.stealth import is_capture_excluded, set_capture_excluded

GWL_EXSTYLE = -20
WS_EX_TOPMOST = 0x00000008
WS_EX_TRANSPARENT = 0x00000020
WS_EX_LAYERED = 0x00080000
WS_EX_NOACTIVATE = 0x08000000

SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
HWND_TOPMOST = ctypes.c_void_p(-1)

VALID_SHAPE_TYPES = frozenset({"circle", "rect", "arrow", "dot", "pointer", "label"})
DEFAULT_TTL_MS = 6000


def apply_click_through_exstyle(hwnd: int) -> int:
    """Apply WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOPMOST and return verified style."""
    if sys.platform != "win32" or not hwnd:
        return 0
    windll = getattr(ctypes, "windll", None)
    if windll is None:
        return 0
    u32 = windll.user32
    is_64 = sys.maxsize > 2**32
    get_fn = u32.GetWindowLongPtrW if is_64 else u32.GetWindowLongW
    set_fn = u32.SetWindowLongPtrW if is_64 else u32.SetWindowLongW
    get_fn.argtypes = [ctypes.c_void_p, ctypes.c_int]
    get_fn.restype = ctypes.c_ssize_t
    set_fn.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
    set_fn.restype = ctypes.c_ssize_t

    needed = WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOPMOST
    cur = int(get_fn(ctypes.c_void_p(hwnd), GWL_EXSTYLE))
    if (cur & needed) != needed:
        set_fn(ctypes.c_void_p(hwnd), GWL_EXSTYLE, cur | needed)
        u32.SetWindowPos(
            ctypes.c_void_p(hwnd),
            HWND_TOPMOST,
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_FRAMECHANGED,
        )
    return int(get_fn(ctypes.c_void_p(hwnd), GWL_EXSTYLE))


def validate_annotations(shapes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Validate and normalize annotation shape payloads (physical pixel coordinates)."""
    if not isinstance(shapes, list):
        raise ValueError("shapes must be a list of annotation objects.")
    cleaned: list[dict[str, Any]] = []
    for raw in shapes[:24]:
        if not isinstance(raw, dict):
            continue
        kind = str(raw.get("type") or raw.get("shape") or "").strip().lower()
        if kind not in VALID_SHAPE_TYPES:
            raise ValueError(f"Unsupported annotation type: {kind!r}. Use circle, rect, arrow, dot, or label.")
        item: dict[str, Any] = {
            "type": "dot" if kind == "pointer" else kind,
            "color": str(raw.get("color") or "#38BDF8").strip() or "#38BDF8",
            "width": max(1, min(10, int(raw.get("width") or 3))),
            "label": str(raw.get("label") or raw.get("text") or "").strip()[:80],
        }
        if raw.get("coord_space"):
            item["coord_space"] = "pixel" if str(raw.get("coord_space")).strip().lower() == "pixel" else "norm"
        if kind == "arrow":
            item["x1"] = float(raw["x1"])
            item["y1"] = float(raw["y1"])
            item["x2"] = float(raw["x2"])
            item["y2"] = float(raw["y2"])
        elif kind == "rect":
            item["x"] = float(raw["x"])
            item["y"] = float(raw["y"])
            item["w"] = max(4.0, float(raw.get("w") or raw.get("width_px") or 80.0))
            item["h"] = max(4.0, float(raw.get("h") or raw.get("height_px") or 40.0))
        else:
            item["x"] = float(raw["x"])
            item["y"] = float(raw["y"])
            item["r"] = max(4.0, float(raw.get("r") or raw.get("radius") or (10.0 if kind in {"dot", "pointer"} else 28.0)))
        cleaned.append(item)
    return cleaned


class AnnotateOverlay(QWidget):
    """Frameless, click-through, capture-excluded visual guidance overlay for Skydive-style annotations."""

    def __init__(self, stealth_enabled: bool = True, monitor_index: int = 1) -> None:
        super().__init__()
        self._stealth = stealth_enabled
        self._target_monitor = max(1, int(monitor_index or 1))
        self._origin_phys_x = 0
        self._origin_phys_y = 0
        self._phys_width = 1920
        self._phys_height = 1080
        self._coord_space = "norm"
        self._dpr = 1.0
        self._shapes: list[dict[str, Any]] = []
        self._opacity = 1.0

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        self._ttl_timer = QTimer(self)
        self._ttl_timer.setSingleShot(True)
        self._ttl_timer.timeout.connect(self.clear)

    def _sync_geometry(self, monitor_index: int | None = None) -> None:
        idx = max(1, int(monitor_index or self._target_monitor or 1))
        self._target_monitor = idx
        displays = ScreenCapture.list_displays()
        screens = QGuiApplication.screens()
        screen, disp = match_qt_screen(idx, displays, screens)
        if screen is not None:
            self.setGeometry(screen.geometry())
            self._dpr = float(screen.devicePixelRatio() or 1.0)
        if disp is not None:
            self._origin_phys_x = disp.left
            self._origin_phys_y = disp.top
            self._phys_width = max(1, int(disp.width))
            self._phys_height = max(1, int(disp.height))

    def _to_local(self, px: float, py: float, space_override: str = "") -> tuple[float, float]:
        eff_space = space_override or self._coord_space
        if eff_space == "norm":
            px = self._origin_phys_x + (float(px) / 1000.0) * float(self._phys_width)
            py = self._origin_phys_y + (float(py) / 1000.0) * float(self._phys_height)
        lx, ly = physical_point_to_logical(
            int(round(px)), int(round(py)), self._origin_phys_x, self._origin_phys_y, self._dpr
        )
        return float(lx), float(ly)

    def set_stealth(self, enabled: bool) -> bool:
        self._stealth = bool(enabled)
        if self.isVisible():
            return set_capture_excluded(int(self.winId()), self._stealth)
        return True

    def draw_annotations(
        self,
        shapes: list[dict[str, Any]],
        *,
        ttl_ms: int = DEFAULT_TTL_MS,
        monitor_index: int | None = None,
        coord_space: str = "norm",
    ) -> dict[str, Any]:
        validated = validate_annotations(shapes)
        self._shapes = validated
        self._coord_space = "pixel" if str(coord_space or "norm").strip().lower() == "pixel" else "norm"
        self._ttl_timer.stop()
        if not validated:
            self.hide()
            return {"ok": True, "count": 0, "stealth_verified": True}

        self._sync_geometry(monitor_index)
        self.show()
        hwnd = int(self.winId())
        exstyle = apply_click_through_exstyle(hwnd)
        stealth_ok = set_capture_excluded(hwnd, self._stealth) if self._stealth else True
        self.update()

        eff_ttl = max(0, int(ttl_ms))
        if eff_ttl > 0:
            self._ttl_timer.start(eff_ttl)

        return {
            "ok": True,
            "count": len(validated),
            "ttl_ms": eff_ttl,
            "stealth_verified": bool(stealth_ok and (is_capture_excluded(hwnd) if self._stealth else True)),
            "click_through_verified": bool((exstyle & (WS_EX_TRANSPARENT | WS_EX_LAYERED)) == (WS_EX_TRANSPARENT | WS_EX_LAYERED)),
        }

    def clear(self) -> None:
        self._ttl_timer.stop()
        self._shapes = []
        self.hide()
        self.update()

    def _draw_label_pill(self, p: QPainter, lx: float, ly: float, text: str, color: QColor) -> None:
        if not text:
            return
        font = QFont("Segoe UI", 10, QFont.Weight.DemiBold)
        p.setFont(font)
        fm = p.fontMetrics()
        tw = fm.horizontalAdvance(text) + 16
        th = fm.height() + 8
        rx = max(6.0, min(float(self.width() - tw - 6), lx))
        ry = max(6.0, min(float(self.height() - th - 6), ly))
        rect = QRectF(rx, ry, tw, th)
        p.setBrush(QBrush(QColor(10, 14, 24, 228)))
        p.setPen(QPen(color, 1.5))
        p.drawRoundedRect(rect, 8, 8)
        p.setPen(QColor(248, 250, 252))
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)

    def paintEvent(self, event) -> None:  # noqa: N802
        if not self._shapes:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        scale = max(0.5, self._dpr)

        for s in self._shapes:
            kind = s["type"]
            col = QColor(s.get("color") or "#38BDF8")
            if not col.isValid():
                col = QColor("#38BDF8")
            pen = QPen(col, float(s.get("width", 3)))
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            label = s.get("label", "")

            sp = str(s.get("coord_space") or self._coord_space)
            if kind == "circle":
                lx, ly = self._to_local(s["x"], s["y"], sp)
                r_phys = (float(s["r"]) / 1000.0 * float(min(self._phys_width, self._phys_height))) if (sp == "norm" and float(s["r"]) > 60) else float(s["r"])
                r = r_phys / scale
                p.setBrush(QBrush(QColor(col.red(), col.green(), col.blue(), 28)))
                p.setPen(pen)
                p.drawEllipse(QPointF(lx, ly), r, r)
                if label:
                    self._draw_label_pill(p, lx - 20, ly - r - 30, label, col)

            elif kind == "dot":
                lx, ly = self._to_local(s["x"], s["y"], sp)
                r = float(s["r"]) / scale
                p.setBrush(QBrush(col))
                p.setPen(QPen(QColor(255, 255, 255, 220), 2))
                p.drawEllipse(QPointF(lx, ly), r, r)
                if label:
                    self._draw_label_pill(p, lx + r + 8, ly - 14, label, col)

            elif kind == "rect":
                lx, ly = self._to_local(s["x"], s["y"], sp)
                w_phys = (float(s["w"]) / 1000.0 * float(self._phys_width)) if sp == "norm" else float(s["w"])
                h_phys = (float(s["h"]) / 1000.0 * float(self._phys_height)) if sp == "norm" else float(s["h"])
                lw = w_phys / scale
                lh = h_phys / scale
                p.setBrush(QBrush(QColor(col.red(), col.green(), col.blue(), 22)))
                p.setPen(pen)
                p.drawRoundedRect(QRectF(lx, ly, lw, lh), 8, 8)
                if label:
                    self._draw_label_pill(p, lx, ly - 30, label, col)

            elif kind == "arrow":
                x1, y1 = self._to_local(s["x1"], s["y1"], sp)
                x2, y2 = self._to_local(s["x2"], s["y2"], sp)
                p.setPen(pen)
                p.drawLine(QPointF(x1, y1), QPointF(x2, y2))
                ang = math.atan2(y2 - y1, x2 - x1)
                head = 14.0
                p1 = QPointF(x2 - head * math.cos(ang - 0.45), y2 - head * math.sin(ang - 0.45))
                p2 = QPointF(x2 - head * math.cos(ang + 0.45), y2 - head * math.sin(ang + 0.45))
                p.setBrush(QBrush(col))
                p.drawPolygon(QPolygonF([QPointF(x2, y2), p1, p2]))
                if label:
                    self._draw_label_pill(p, x1, y1 - 28, label, col)

            elif kind == "label":
                lx, ly = self._to_local(s["x"], s["y"], sp)
                self._draw_label_pill(p, lx, ly, label, col)

        p.end()
