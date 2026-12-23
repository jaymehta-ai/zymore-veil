"""Stealth-protected safety approval dialog for risky desktop actions."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from ..win32.stealth import set_capture_excluded


class ApprovalDialog(QDialog):
    """Asks the user before Veil performs a sensitive action."""

    def __init__(self, description: str, stealth_enabled: bool = True, parent=None) -> None:
        super().__init__(parent)
        self._stealth = stealth_enabled
        self.setWindowTitle("Veil — Confirm Action")
        self.setWindowFlags(
            Qt.WindowType.Dialog | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.FramelessWindowHint
        )
        self.setStyleSheet(
            """
            QDialog {
                background-color: #0F172A;
                border: 1px solid #334155;
                border-radius: 12px;
                color: #F8FAFC;
            }
            QLabel { color: #E2E8F0; font-family: 'Segoe UI'; font-size: 13px; }
            QLabel#title { color: #F8FAFC; font-size: 15px; font-weight: 600; }
            QPushButton {
                padding: 7px 16px;
                border-radius: 8px;
                font-family: 'Segoe UI';
                font-size: 13px;
                font-weight: 600;
            }
            QPushButton#cancel { background: #1E293B; color: #CBD5E1; border: 1px solid #334155; }
            QPushButton#cancel:hover { background: #334155; }
            QPushButton#allow { background: #38BDF8; color: #0F172A; border: none; }
            QPushButton#allow:hover { background: #7DD3FC; }
            """
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)

        title = QLabel("Allow this action?")
        title.setObjectName("title")
        body = QLabel(description)
        body.setWordWrap(True)
        body.setMaximumWidth(360)

        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel_btn = QPushButton("Don't Allow")
        cancel_btn.setObjectName("cancel")
        # Default to Don't Allow so an accidental Enter press never approves a risky action.
        cancel_btn.setDefault(True)
        cancel_btn.clicked.connect(self.reject)

        allow_btn = QPushButton("Allow")
        allow_btn.setObjectName("allow")
        allow_btn.clicked.connect(self.accept)

        buttons.addWidget(cancel_btn)
        buttons.addWidget(allow_btn)

        layout.addWidget(title)
        layout.addWidget(body)
        layout.addLayout(buttons)

    def set_stealth(self, enabled: bool) -> bool:
        self._stealth = bool(enabled)
        if self.isVisible():
            return set_capture_excluded(int(self.winId()), self._stealth)
        return True

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        set_capture_excluded(int(self.winId()), self._stealth)
