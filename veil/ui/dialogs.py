"""Stealth-protected risky action confirmation dialog for Veil MCP tool calls."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from ..win32.stealth import set_capture_excluded


class ApprovalDialog(QDialog):
    """Dark-glass confirmation prompt shown before risky MCP actions (sending, deleting, paying)."""

    def __init__(self, description: str, stealth: bool = True, parent=None) -> None:
        super().__init__(parent)
        self._stealth = stealth
        self.setWindowTitle("Veil Safety Check")
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.WindowStaysOnTopHint)
        self.setMinimumWidth(420)
        self.setStyleSheet(
            "QDialog { background:#0E0E12; color:#FAFAFA; font-family:'Segoe UI',sans-serif; }"
            "QLabel { color:#E4E4E7; font-size:13px; }"
            "QPushButton { padding:7px 16px; border-radius:8px; font-weight:600; }"
        )
        lay = QVBoxLayout(self)
        lay.setSpacing(14)
        lay.setContentsMargins(18, 18, 18, 18)

        hdr = QLabel("Approve risky action?")
        hdr.setStyleSheet("font-size:15px; font-weight:700; color:#FAFAFA;")
        lay.addWidget(hdr)

        body = QLabel(description)
        body.setWordWrap(True)
        lay.addWidget(body)

        row = QHBoxLayout()
        row.addStretch(1)
        btn_no = QPushButton("Cancel")
        btn_no.setStyleSheet("background:rgba(255,255,255,0.08); color:#FAFAFA; border:1px solid rgba(255,255,255,0.16);")
        btn_no.clicked.connect(self.reject)
        btn_yes = QPushButton("Allow")
        btn_yes.setStyleSheet("background:#38BDF8; color:#09090B; border:none;")
        btn_yes.clicked.connect(self.accept)
        row.addWidget(btn_no)
        row.addWidget(btn_yes)
        lay.addLayout(row)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        set_capture_excluded(int(self.winId()), self._stealth)
