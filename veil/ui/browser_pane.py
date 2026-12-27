"""Embedded Chromium browser pane for Veil with explicit user permission toggle."""

from __future__ import annotations

import json
import threading
import time
import urllib.parse
from typing import Any

from PySide6.QtCore import QObject, Qt, QThread, QUrl, Signal, Slot
from PySide6.QtGui import QColor
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


class _MainThreadInvoker(QObject):
    """Dispatches callables safely onto the Qt UI thread from worker threads."""

    call_req = Signal(object, object, object)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.call_req.connect(self._execute, Qt.ConnectionType.QueuedConnection)

    @Slot(object, object, object)
    def _execute(self, fn, evt: threading.Event, box: dict[str, Any]) -> None:
        try:
            box["result"] = fn()
        except Exception as exc:
            box["error"] = exc
        finally:
            evt.set()

    def invoke(self, fn, timeout: float = 10.0) -> Any:
        if QThread.currentThread() == self.thread():
            return fn()
        evt = threading.Event()
        box: dict[str, Any] = {}
        self.call_req.emit(fn, evt, box)
        if not evt.wait(timeout=timeout):
            raise TimeoutError("Timed out waiting for Veil Browser UI action.")
        if "error" in box:
            raise box["error"]
        return box.get("result")


class VeilBrowserPane(QWidget):
    """Docked built-in browser window inside Veil Workspace with an explicit Veil-control toggle."""

    control_toggled = Signal(bool)
    close_requested = Signal()

    HOME_URL = "https://www.google.com"

    def __init__(self, allow_control: bool = False, parent=None) -> None:
        super().__init__(parent)
        self._allow_control = bool(allow_control)
        self._invoker = _MainThreadInvoker(self)

        self.setObjectName("VeilBrowserPane")
        self.setStyleSheet(
            """
            QWidget#VeilBrowserPane {
              background: #0B101B;
              border-left: 1px solid rgba(255, 255, 255, 0.10);
            }
            QPushButton.navBtn {
              min-width: 28px; height: 28px; border-radius: 8px;
              border: 1px solid rgba(255, 255, 255, 0.13);
              background: rgba(255, 255, 255, 0.06);
              color: #CBD5E1; font-size: 13px; font-weight: 600;
            }
            QPushButton.navBtn:hover { background: rgba(255, 255, 255, 0.14); color: #FFFFFF; }
            QLineEdit#urlBar {
              height: 28px; border-radius: 8px; padding: 0 10px;
              border: 1px solid rgba(255, 255, 255, 0.13);
              background: rgba(255, 255, 255, 0.05);
              color: #F1F5F9; font-size: 12px;
            }
            QLineEdit#urlBar:focus { border-color: #38BDF8; }
            QPushButton#allowCtrlBtn {
              height: 28px; padding: 0 11px; border-radius: 999px;
              font-size: 11.5px; font-weight: 600;
              border: 1px solid rgba(255, 255, 255, 0.15);
              background: rgba(255, 255, 255, 0.06);
              color: #94A3B8;
            }
            QPushButton#allowCtrlBtn[allowed="true"] {
              border-color: rgba(52, 211, 153, 0.65);
              background: rgba(16, 185, 129, 0.22);
              color: #6EE7B7;
            }
            """
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        bar = QWidget(self)
        bar.setFixedHeight(44)
        bar_lay = QHBoxLayout(bar)
        bar_lay.setContentsMargins(10, 6, 10, 6)
        bar_lay.setSpacing(6)

        self.btn_back = QPushButton("‹", bar)
        self.btn_back.setProperty("class", "navBtn")
        self.btn_back.setObjectName("navBack")
        self.btn_back.setStyleSheet(
            "min-width:28px;height:28px;border-radius:8px;border:1px solid rgba(255,255,255,0.13);"
            "background:rgba(255,255,255,0.06);color:#CBD5E1;font-size:14px;"
        )
        self.btn_fwd = QPushButton("›", bar)
        self.btn_fwd.setStyleSheet(self.btn_back.styleSheet())
        self.btn_reload = QPushButton("↻", bar)
        self.btn_reload.setStyleSheet(self.btn_back.styleSheet())

        self.url_bar = QLineEdit(bar)
        self.url_bar.setObjectName("urlBar")
        self.url_bar.setPlaceholderText("Enter URL or let Veil navigate here…")

        self.btn_allow = QPushButton(bar)
        self.btn_allow.setObjectName("allowCtrlBtn")
        self.btn_allow.setCheckable(True)
        self.btn_allow.setChecked(self._allow_control)
        self._sync_allow_button()

        self.btn_close = QPushButton("×", bar)
        self.btn_close.setToolTip("Hide Veil Browser pane")
        self.btn_close.setStyleSheet(self.btn_back.styleSheet())

        bar_lay.addWidget(self.btn_back)
        bar_lay.addWidget(self.btn_fwd)
        bar_lay.addWidget(self.btn_reload)
        bar_lay.addWidget(self.url_bar, 1)
        bar_lay.addWidget(self.btn_allow)
        bar_lay.addWidget(self.btn_close)

        self.view = QWebEngineView(self)
        self.view.page().setBackgroundColor(QColor("#0F172A"))
        self.view.setUrl(QUrl(self.HOME_URL))

        root.addWidget(bar)
        root.addWidget(self.view, 1)

        self.btn_back.clicked.connect(self.view.back)
        self.btn_fwd.clicked.connect(self.view.forward)
        self.btn_reload.clicked.connect(self.view.reload)
        self.url_bar.returnPressed.connect(self._on_url_entered)
        self.btn_allow.clicked.connect(self._on_allow_clicked)
        self.btn_close.clicked.connect(self.close_requested.emit)
        self.view.urlChanged.connect(lambda qurl: self.url_bar.setText(qurl.toString()))

    def _sync_allow_button(self) -> None:
        self.btn_allow.setChecked(self._allow_control)
        self.btn_allow.setProperty("allowed", "true" if self._allow_control else "false")
        self.btn_allow.setText(
            "Veil Control: Allowed" if self._allow_control else "Veil Control: Off"
        )
        self.btn_allow.style().unpolish(self.btn_allow)
        self.btn_allow.style().polish(self.btn_allow)

    def _on_allow_clicked(self) -> None:
        self._allow_control = bool(self.btn_allow.isChecked())
        self._sync_allow_button()
        self.control_toggled.emit(self._allow_control)

    def _on_url_entered(self) -> None:
        raw = self.url_bar.text().strip()
        if not raw:
            return
        if not raw.startswith(("http://", "https://")):
            raw = f"https://{raw}" if "." in raw and " " not in raw else f"https://www.google.com/search?q={urllib.parse.quote_plus(raw)}"
        self.view.setUrl(QUrl(raw))

    def set_allow_control(self, allowed: bool) -> None:
        self._allow_control = bool(allowed)
        self._sync_allow_button()

    @property
    def is_control_allowed(self) -> bool:
        return self._allow_control

    # ── Worker-thread-safe automation interface for AgentRouter ──────────────
    def _eval_js(self, script: str, timeout: float = 4.0) -> Any:
        result_box: dict[str, Any] = {}
        done = threading.Event()

        def _kick() -> None:
            def _cb(val: Any) -> None:
                result_box["value"] = val
                done.set()

            self.view.page().runJavaScript(script, _cb)

        self._invoker.invoke(_kick)
        if QThread.currentThread() == self.thread():
            # Wait briefly using event loop if called synchronously on UI thread
            from PySide6.QtWidgets import QApplication

            deadline = time.monotonic() + timeout
            while not done.is_set() and time.monotonic() < deadline:
                QApplication.processEvents()
                time.sleep(0.01)
        else:
            done.wait(timeout=timeout)
        return result_box.get("value")

    def navigate(self, url: str) -> str:
        if not self._allow_control:
            raise PermissionError("Veil Browser DOM control is off (toggle 'Veil Control' in toolbar or use veil_desktop_act click(x, y)).")
        clean = (url or "").strip()
        if not clean:
            return "No URL specified."
        if not clean.startswith(("http://", "https://", "about:")):
            clean = f"https://{clean}"

        def _go() -> None:
            if not self.isVisible():
                self.show()
            self.view.setUrl(QUrl(clean))
            self.url_bar.setText(clean)

        self._invoker.invoke(_go)
        time.sleep(0.15)
        return f"Opened {clean} inside Veil Browser."

    def scroll(self, delta: int) -> str:
        if not self._allow_control:
            raise PermissionError("Veil Browser DOM control is off (toggle 'Veil Control' in toolbar or use veil_desktop_act scroll).")
        dy = -int((delta or 3) * 140)
        self._eval_js(f"window.scrollBy({{top: {dy}, behavior: 'smooth'}}); true;")
        return "Scrolled Veil Browser."

    def press_key(self, shortcut: str) -> str:
        if not self._allow_control:
            raise PermissionError("Veil Browser DOM control is off (toggle 'Veil Control' in toolbar or use veil_desktop_act press).")
        key = (shortcut or "").strip().lower()
        if key in {"enter", "return"}:
            self._eval_js(
                """(() => {
                  const el = document.activeElement;
                  if (el && el.form) { el.form.submit(); return true; }
                  if (el) {
                    el.dispatchEvent(new KeyboardEvent('keydown', {key:'Enter', code:'Enter', bubbles:true}));
                    el.dispatchEvent(new KeyboardEvent('keyup', {key:'Enter', code:'Enter', bubbles:true}));
                    return true;
                  }
                  return false;
                })()"""
            )
        return ""

    def type_text(self, text: str, submit: bool = False) -> str:
        if not self._allow_control:
            raise PermissionError("Veil Browser DOM control is off (toggle 'Veil Control' in toolbar or use veil_desktop_act type).")
        payload = json.dumps(text)
        submit_js = "if (el.form) el.form.submit();" if submit else ""
        self._eval_js(
            f"""(() => {{
              let el = document.activeElement;
              if (!el || (el.tagName !== 'INPUT' && el.tagName !== 'TEXTAREA' && !el.isContentEditable)) {{
                el = document.querySelector('input[type="search"], input[name="q"], input[name="search_query"], textarea, input[type="text"], input:not([type])');
              }}
              if (!el) return false;
              el.focus();
              if (el.isContentEditable) {{
                el.textContent = {payload};
              }} else {{
                el.value = {payload};
              }}
              el.dispatchEvent(new Event('input', {{ bubbles: true }}));
              el.dispatchEvent(new Event('change', {{ bubbles: true }}));
              {submit_js}
              return true;
            }})()"""
        )
        return ""

    def click_target(self, target: str = "", x_norm: float | None = None, y_norm: float | None = None) -> str:
        if not self._allow_control:
            raise PermissionError("Veil Browser DOM control is off (toggle 'Veil Control' in toolbar or use veil_desktop_act click(x, y)).")
        if target:
            t_json = json.dumps(target.strip().lower())
            clicked = self._eval_js(
                f"""(() => {{
                  const want = {t_json};
                  const els = Array.from(document.querySelectorAll('a, button, input[type="submit"], [role="button"], input, textarea'));
                  const hit = els.find(e => ((e.innerText || e.value || e.placeholder || e.getAttribute('aria-label') || '').toLowerCase().includes(want)));
                  if (hit) {{ hit.focus(); hit.click(); return (hit.innerText || hit.getAttribute('aria-label') || want).trim(); }}
                  return '';
                }})()"""
            )
            if clicked:
                return f"Clicked {clicked} in Veil Browser."
            raise RuntimeError(f"Could not find '{target}' in Veil Browser.")
        if x_norm is not None and y_norm is not None:
            self._eval_js(
                f"""(() => {{
                  const px = Math.round({float(x_norm)} / 1000.0 * window.innerWidth);
                  const py = Math.round({float(y_norm)} / 1000.0 * window.innerHeight);
                  const el = document.elementFromPoint(px, py);
                  if (el) {{ el.focus(); el.click(); return true; }}
                  return false;
                }})()"""
            )
            return "Clicked inside Veil Browser."
        return ""

    def get_state(self) -> dict[str, Any]:
        info = self._eval_js(
            """(() => ({
              url: location.href || '',
              title: document.title || '',
              items: Array.from(document.querySelectorAll('a, button, input, textarea, [role="button"]'))
                .slice(0, 28)
                .map((el, i) => `[${i+1}] ${el.tagName.toLowerCase()}: ${(el.innerText || el.placeholder || el.getAttribute('aria-label') || '').trim().slice(0, 50)}`)
            }))()"""
        )
        if isinstance(info, dict):
            return info
        try:
            url_txt = str(self._invoker.invoke(self.url_bar.text, timeout=2.0) or "")
        except Exception:
            url_txt = ""
        return {"url": url_txt, "title": "", "items": []}
