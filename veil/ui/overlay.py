"""Stealth-protected click-through overlay with HiDPI-accurate physical-to-logical mapping."""

from __future__ import annotations

from PySide6.QtCore import QRect, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ..win32.dpi import match_qt_screen, physical_point_to_logical
from ..win32.screen import ScreenCapture
from ..win32.stealth import set_capture_excluded
from ..win32.uia import UIAControl


class StealthOverlay(QWidget):
    """Transparent click-through overlay excluded from meeting screen-shares."""

    def __init__(self, stealth_enabled: bool = True, monitor_index: int = 1) -> None:
        super().__init__()
        self._stealth = stealth_enabled
        self._target_monitor = max(1, int(monitor_index or 1))
        self._controls: list[UIAControl] = []
        self._highlight: tuple[int, int, int, int, str] | None = None
        self._phys_origin = (0, 0)
        self._dpr = 1.0
        self._clear_timer = QTimer(self)
        self._clear_timer.setSingleShot(True)
        self._clear_timer.timeout.connect(self.clear_all)

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        self._apply_screen_geometry()

    def _apply_screen_geometry(self) -> None:
        displays = ScreenCapture.list_displays()
        screens = QGuiApplication.screens()
        screen, disp = match_qt_screen(self._target_monitor, displays, screens)
        if disp is not None:
            self._phys_origin = (disp.left, disp.top)
        elif screen is not None:
            g = screen.geometry()
            self._phys_origin = (g.x(), g.y())
        if screen is not None:
            self._dpr = float(screen.devicePixelRatio() or 1.0)
            self.setGeometry(screen.geometry())

    def set_target_monitor(self, monitor_index: int) -> None:
        self._target_monitor = max(1, int(monitor_index or 1))
        self._apply_screen_geometry()

    def set_stealth(self, enabled: bool) -> bool:
        self._stealth = bool(enabled)
        if self.isVisible():
            return set_capture_excluded(int(self.winId()), self._stealth)
        return True

    def show_numbers(self, controls: list[UIAControl], duration_ms: int = 8000) -> None:
        self._controls = controls
        self._highlight = None
        self._reveal(duration_ms)

    def show_highlight(self, x: int, y: int, w: int, h: int, label: str = "", duration_ms: int = 4500) -> None:
        self._controls = []
        self._highlight = (x, y, max(24, w), max(24, h), label)
        self._reveal(duration_ms)

    def _reveal(self, duration_ms: int) -> None:
        self._apply_screen_geometry()
        self.show()
        set_capture_excluded(int(self.winId()), self._stealth)
        self.update()
        self._clear_timer.start(duration_ms)

    def clear_all(self) -> None:
        self._controls = []
        self._highlight = None
        self.hide()

    def paintEvent(self, event) -> None:  # noqa: N802
        if not self._controls and not self._highlight:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        ox, oy = self._phys_origin
        dpr = max(0.5, float(self._dpr or 1.0))

        if self._highlight:
            hx, hy, hw, hh, label = self._highlight
            rx, ry = physical_point_to_logical(hx, hy, ox, oy, dpr)
            rw = max(16, int(round(hw / dpr)))
            rh = max(16, int(round(hh / dpr)))
            painter.setPen(QPen(QColor("#38BDF8"), 2.5))
            painter.setBrush(QColor(56, 189, 248, 32))
            painter.drawRoundedRect(QRect(rx, ry, rw, rh), 8, 8)
            if label:
                painter.setFont(QFont("Segoe UI", 10, QFont.Weight.DemiBold))
                painter.setPen(QColor("#F8FAFC"))
                painter.drawText(rx + 6, max(18, ry - 6), label)

        if self._controls:
            painter.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
            for ctrl in self._controls:
                cx, cy = ctrl.center
                lx, ly = physical_point_to_logical(cx, cy, ox, oy, dpr)
                badge = QRect(lx - 12, ly - 11, 24, 22)
                painter.setPen(QPen(QColor("#38BDF8"), 1.5))
                painter.setBrush(QColor(15, 23, 42, 230))
                painter.drawRoundedRect(badge, 6, 6)
                painter.setPen(QColor("#F8FAFC"))
                painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, str(ctrl.index))
