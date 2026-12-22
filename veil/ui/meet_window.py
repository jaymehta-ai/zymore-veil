"""Separate translucent, stealth-protected Meet & Mock Interview Gist Overlay Window."""

from __future__ import annotations

import json

from PySide6.QtCore import QObject, Qt, Signal, Slot
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QVBoxLayout, QWidget

from ..win32.dpi import match_qt_screen
from ..win32.screen import ScreenCapture
from ..win32.stealth import set_capture_excluded
from .web import inject_webchannel

MEET_HTML = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8" />
<style>
  * { box-sizing: border-box; -webkit-font-smoothing: antialiased; }
  html, body { margin:0; padding:0; width:100%; height:100%; background:transparent; color:#F8FAFC; font-family:"Segoe UI Variable","Segoe UI",sans-serif; overflow:hidden; }
  .shell {
    width:100%; height:100%; border-radius:20px;
    background:linear-gradient(180deg, rgba(14,19,32,0.82) 0%, rgba(7,10,18,0.88) 100%);
    border:1px solid rgba(129,140,248,0.32); box-shadow:0 20px 48px rgba(0,0,0,0.52);
    display:flex; flex-direction:column; overflow:hidden;
  }
  .hdr { padding:11px 14px; display:flex; align-items:center; justify-content:space-between; border-bottom:1px solid rgba(255,255,255,0.09); cursor:grab; }
  .brand { display:flex; align-items:center; gap:8px; }
  .dot { width:10px; height:10px; border-radius:50%; background:conic-gradient(#38BDF8,#818CF8,#F472B6,#38BDF8); box-shadow:0 0 10px rgba(129,140,248,0.8); }
  .title { font-size:12.5px; font-weight:600; color:#E2E8F0; }
  .badge { font-size:10.5px; font-weight:600; padding:2px 8px; border-radius:999px; background:rgba(129,140,248,0.22); border:1px solid rgba(129,140,248,0.45); color:#C7D2FE; }
  .xbtn { background:transparent; border:none; color:#94A3B8; font-size:16px; cursor:pointer; padding:0 4px; }
  .xbtn:hover { color:#F8FAFC; }
  .heard { padding:8px 14px; font-size:12px; color:#94A3B8; border-bottom:1px solid rgba(255,255,255,0.07); }
  .body { flex:1; overflow-y:auto; padding:12px 14px; font-size:13px; line-height:1.5; white-space:pre-wrap; }
  .body pre { background:rgba(0,0,0,0.45); padding:10px; border-radius:10px; overflow-x:auto; font-family:Consolas,monospace; font-size:12px; }
  .foot { padding:10px 12px; border-top:1px solid rgba(255,255,255,0.08); display:flex; gap:8px; }
  .foot input { flex:1; background:rgba(255,255,255,0.07); border:1px solid rgba(255,255,255,0.14); border-radius:10px; padding:7px 10px; color:#F8FAFC; font-size:12.5px; outline:none; }
  .foot button { background:#38BDF8; color:#09090B; border:none; border-radius:10px; padding:0 12px; font-weight:700; cursor:pointer; }
</style></head>
<body>
<div class="shell">
  <div class="hdr" id="dragHdr">
    <div class="brand"><div class="dot"></div><span class="title" id="winTitle">Veil · Meet Copilot</span><span class="badge" id="statusBadge">Ready</span></div>
    <button class="xbtn" onclick="meetBridge && meetBridge.on_hide()">×</button>
  </div>
  <div class="heard" id="heardText">Ask or paste a meeting/interview question to execute natively &amp; view the gist here…</div>
  <div class="body" id="gistBody">Meet Mode is active in stealth (invisible to screen share).</div>
  <div class="foot">
    <input id="askInput" placeholder="Ask or run live interview demo…" onkeydown="if(event.key==='Enter')sendAsk()" />
    <button onclick="sendAsk()">↑</button>
  </div>
</div>
<script src="qrc:///qtwebchannel/qwebchannel.js"></script>
<script>
let meetBridge = null;
new QWebChannel(qt.webChannelTransport, (ch) => { meetBridge = ch.objects.meetBridge; meetBridge.on_ready(); });
function setAgentName(n){ document.getElementById('winTitle').textContent = (n || 'Veil') + ' · Meet Copilot'; }
function setStatus(t){ document.getElementById('statusBadge').textContent = t || 'Ready'; }
function setGist(q, g){ if(q) document.getElementById('heardText').textContent = q; document.getElementById('gistBody').textContent = g || ''; }
function appendGist(chunk){ const el = document.getElementById('gistBody'); el.textContent = (el.textContent === 'Thinking…' ? '' : el.textContent) + chunk; el.scrollTop = el.scrollHeight; }
function sendAsk(){ const inp = document.getElementById('askInput'); const v = inp.value.trim(); if(!v || !meetBridge) return; inp.value=''; document.getElementById('heardText').textContent=v; document.getElementById('gistBody').textContent='Thinking…'; meetBridge.on_ask(v); }
let drag=false, sx=0, sy=0;
document.getElementById('dragHdr').addEventListener('mousedown',(e)=>{drag=true;sx=e.screenX;sy=e.screenY;});
window.addEventListener('mousemove',(e)=>{if(!drag||!meetBridge)return;meetBridge.on_drag(e.screenX-sx,e.screenY-sy);sx=e.screenX;sy=e.screenY;});
window.addEventListener('mouseup',()=>{drag=false;});
</script></body></html>"""


class _MeetBridge(QObject):
    ready = Signal()
    ask_req = Signal(str)
    hide_req = Signal()
    dragged = Signal(int, int)

    @Slot()
    def on_ready(self) -> None:
        self.ready.emit()

    @Slot(str)
    def on_ask(self, text: str) -> None:
        self.ask_req.emit(text)

    @Slot()
    def on_hide(self) -> None:
        self.hide_req.emit()

    @Slot(int, int)
    def on_drag(self, dx: int, dy: int) -> None:
        self.dragged.emit(dx, dy)


class MeetWindow(QWidget):
    """Separate translucent stealth floating window showing the concise Gist during Meet Mode."""

    ask_question = Signal(str)

    def __init__(self, stealth_enabled: bool = True, monitor_index: int = 1, agent_name: str = "Veil", parent=None) -> None:
        super().__init__(parent)
        self._stealth = stealth_enabled
        self._monitor = max(1, int(monitor_index or 1))
        self._agent_name = agent_name or "Veil"
        self._ready = False

        self.setWindowTitle("Veil Meet Copilot")
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.resize(420, 380)
        self._place_corner()

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.view = QWebEngineView(self)
        self.view.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.view.page().setBackgroundColor(QColor(0, 0, 0, 0))

        self._bridge = _MeetBridge(self)
        self._channel = QWebChannel(self.view.page())
        self._channel.registerObject("meetBridge", self._bridge)
        self.view.page().setWebChannel(self._channel)
        self._bridge.ready.connect(self._on_ready)
        self._bridge.ask_req.connect(self.ask_question.emit)
        self._bridge.hide_req.connect(self.hide)
        self._bridge.dragged.connect(lambda dx, dy: self.move(self.x() + dx, self.y() + dy))
        self.view.setHtml(inject_webchannel(MEET_HTML))
        lay.addWidget(self.view)

    def _on_ready(self) -> None:
        self._ready = True
        self.view.page().runJavaScript(f"setAgentName({json.dumps(self._agent_name)})")

    def _place_corner(self) -> None:
        displays = ScreenCapture.list_displays()
        screens = QGuiApplication.screens()
        screen, _ = match_qt_screen(self._monitor, displays, screens)
        screen = screen or QGuiApplication.primaryScreen()
        if screen:
            g = screen.availableGeometry()
            self.move(g.x() + g.width() - self.width() - 24, g.y() + 48)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        set_capture_excluded(int(self.winId()), self._stealth)

    def set_stealth(self, enabled: bool) -> None:
        self._stealth = bool(enabled)
        if self.isVisible():
            set_capture_excluded(int(self.winId()), self._stealth)

    def set_status(self, text: str) -> None:
        if self._ready:
            self.view.page().runJavaScript(f"setStatus({json.dumps(text)})")

    def show_gist(self, question: str, gist: str) -> None:
        if self._ready:
            self.view.page().runJavaScript(f"setGist({json.dumps(question)}, {json.dumps(gist)})")

    def append_gist(self, chunk: str) -> None:
        if self._ready and chunk:
            self.view.page().runJavaScript(f"appendGist({json.dumps(chunk)})")
