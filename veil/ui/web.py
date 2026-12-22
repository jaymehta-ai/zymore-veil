"""QWebChannel inline bootstrapper so local Qt WebEngine pages load with zero race conditions."""

from __future__ import annotations

from PySide6.QtCore import QFile, QIODevice


def inject_webchannel(html: str) -> str:
    """Inline qwebchannel.js from Qt resources into an HTML string."""
    qf = QFile(":/qtwebchannel/qwebchannel.js")
    if qf.open(QIODevice.OpenModeFlag.ReadOnly):
        js = bytes(qf.readAll()).decode("utf-8", errors="ignore")
        qf.close()
        return html.replace('<script src="qrc:///qtwebchannel/qwebchannel.js"></script>', f"<script>{js}</script>")
    return html
