"""Stealth-protected always-on-top safety approval dialog for risky desktop actions."""

from __future__ import annotations

import ctypes
import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from ..win32.stealth import set_capture_excluded

HWND_TOPMOST = ctypes.c_void_p(-1)
SWP_NOMOVE = 0x0002
SWP_NOSIZE = 0x0001
SWP_SHOWWINDOW = 0x0040


class ApprovalDialog(QDialog):
    """Foreground-visible always-on-top stealth card asking the user to approve/deny an action."""

    def __init__(self, description: str, stealth_enabled: bool = True, parent=None) -> None:
        super().__init__(parent)
        self._stealth = stealth_enabled
        self.setWindowTitle("Veil — Confirm Action")
        self.setWindowFlags(
            Qt.WindowType.Dialog
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, False)
        self.setStyleSheet(
            """
            QDialog {
                background-color: #111113;
                border: 1px solid rgba(255, 255, 255, 0.16);
                border-radius: 14px;
                color: #FFFFFF;
            }
            QLabel { color: #D4D4D8; font-family: 'Segoe UI'; font-size: 13px; }
            QLabel#title { color: #FFFFFF; font-size: 15px; font-weight: 600; }
            QPushButton {
                padding: 8px 18px;
                border-radius: 9px;
                font-family: 'Segoe UI';
                font-size: 13px;
                font-weight: 600;
            }
            QPushButton#cancel { background: #1F1F24; color: #E4E4E7; border: 1px solid rgba(255,255,255,0.12); }
            QPushButton#cancel:hover { background: #2A2A32; }
            QPushButton#allow { background: #FFFFFF; color: #09090B; border: none; }
            QPushButton#allow:hover { background: #E4E4E7; }
            """
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        title = QLabel("Allow this action?")
        title.setObjectName("title")
        body = QLabel(description)
        body.setWordWrap(True)
        body.setMaximumWidth(380)

        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel_btn = QPushButton("Deny")
        cancel_btn.setObjectName("cancel")
        cancel_btn.setDefault(True)
        cancel_btn.clicked.connect(self.reject)

        allow_btn = QPushButton("Approve")
        allow_btn.setObjectName("allow")
        allow_btn.clicked.connect(self.accept)

        buttons.addWidget(cancel_btn)
        buttons.addWidget(allow_btn)

        layout.addWidget(title)
        layout.addWidget(body)
        layout.addLayout(buttons)

        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            area = screen.availableGeometry()
            self.adjustSize()
            self.move(
                area.x() + max(16, (area.width() - self.width()) // 2),
                area.y() + max(24, area.height() // 5),
            )

    def set_stealth(self, enabled: bool) -> bool:
        self._stealth = bool(enabled)
        if self.isVisible():
            return set_capture_excluded(int(self.winId()), self._stealth)
        return True

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        hwnd = int(self.winId())
        set_capture_excluded(hwnd, self._stealth)
        if sys.platform == "win32" and hwnd:
            try:
                u32 = ctypes.windll.user32
                u32.SetWindowPos(
                    ctypes.c_void_p(hwnd),
                    HWND_TOPMOST,
                    0,
                    0,
                    0,
                    0,
                    SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW,
                )
                u32.SetForegroundWindow(ctypes.c_void_p(hwnd))
            except Exception:
                pass
        self.raise_()
        self.activateWindow()
