"""Zero-dependency Chrome/Edge DevTools Protocol (CDP) fast-path browser automation."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import socket
import struct
import time
import urllib.parse
from typing import Any

import httpx


def _ws_recv_exact(sock: socket.socket, n: int) -> bytes:
    """Read exactly `n` bytes from a TCP socket or raise ConnectionError on premature EOF."""
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("CDP WebSocket closed unexpectedly.")
        buf.extend(chunk)
    return bytes(buf)


def _ws_recv_frame(sock: socket.socket) -> tuple[int, bytes]:
    """Receive one complete RFC 6455 WebSocket message (handling fragmentation, masking, and Ping)."""
    msg_opcode = 0
    fragments: list[bytes] = []
    while True:
        hdr = _ws_recv_exact(sock, 2)
        b1, b2 = hdr[0], hdr[1]
        fin = bool(b1 & 0x80)
        opcode = b1 & 0x0F
        masked = bool(b2 & 0x80)
        length = b2 & 0x7F
        if length == 126:
            length = struct.unpack("!H", _ws_recv_exact(sock, 2))[0]
        elif length == 127:
            length = struct.unpack("!Q", _ws_recv_exact(sock, 8))[0]
        mask_key = _ws_recv_exact(sock, 4) if masked else b""
        payload = _ws_recv_exact(sock, length) if length else b""
        if masked and payload:
            payload = bytes(b ^ mask_key[i % 4] for i, b in enumerate(payload))
        # Respond to Ping (0x9) with masked Pong (0xA) and keep reading.
        if opcode == 0x9:
            p_mask = os.urandom(4)
            p_hdr = bytearray([0x8A, 0x80 | min(125, len(payload))])
            p_hdr.extend(p_mask)
            p_body = bytes(b ^ p_mask[i % 4] for i, b in enumerate(payload[:125]))
            sock.sendall(bytes(p_hdr) + p_body)
            continue
        if opcode == 0xA:
            continue
        if opcode != 0:
            msg_opcode = opcode
        fragments.append(payload)
        if fin:
            return msg_opcode, b"".join(fragments)


def _ws_send_text(sock: socket.socket, text: str) -> None:
    payload = text.encode("utf-8")
    mask_key = os.urandom(4)
    hdr = bytearray([0x81])
    n = len(payload)
    if n < 126:
        hdr.append(0x80 | n)
    elif n < 65536:
        hdr.append(0x80 | 126)
        hdr.extend(struct.pack("!H", n))
    else:
        hdr.append(0x80 | 127)
        hdr.extend(struct.pack("!Q", n))
    hdr.extend(mask_key)
    masked = bytes(b ^ mask_key[i % 4] for i, b in enumerate(payload))
    sock.sendall(bytes(hdr) + masked)


class CDPClient:
    """Fast localhost CDP connector for Chromium/Edge launched with --remote-debugging-port."""

    _BROWSER_SUFFIXES = (
        " - google chrome",
        " - microsoft edge",
        " - microsoft\u200b edge",
        " - brave",
        " - chromium",
        " - vivaldi",
        " - opera",
    )

    def __init__(self, port: int = 9222, host: str = "127.0.0.1") -> None:
        self.port = int(port or 9222)
        self.host = host
        self._msg_id = 0
        self._last_url = ""
        self._unavailable_until = 0.0

    def _detect_active_tab_title(self) -> str:
        """Read the active browser tab title from the foreground or topmost browser window."""
        try:
            from .uia import WindowsUIA

            uia = WindowsUIA()
            _, fg_title = uia.foreground_info()
            candidates: list[str] = [fg_title] if fg_title else []
            if hasattr(uia, "list_open_windows"):
                for w in uia.list_open_windows():
                    t = getattr(w, "title", "") or ""
                    if t and t not in candidates:
                        candidates.append(t)
            for raw in candidates:
                low = raw.strip().lower()
                for suffix in self._BROWSER_SUFFIXES:
                    idx = low.rfind(suffix)
                    if idx > 0:
                        tab_title = low[:idx].strip()
                        # Strip optional Edge profile suffix like " - personal" if present
                        if suffix.endswith("edge") and tab_title.endswith(" - personal"):
                            tab_title = tab_title[: -len(" - personal")].strip()
                        return tab_title
        except Exception:
            pass
        return ""

    def active_page_ws(self, timeout: float = 0.18, prefer_hint: str = "") -> tuple[str, str, str] | None:
        """Return (ws_url, current_url, title) for the matching/active browser tab, or None."""
        # Fast negative cache: avoid repeated TCP connection-refused stalls when Chrome :9222 isn't open.
        if time.monotonic() < self._unavailable_until:
            return None
        try:
            # Localhost CDP must bypass system HTTP_PROXY env vars.
            with httpx.Client(timeout=timeout, trust_env=False) as client:
                r = client.get(f"http://{self.host}:{self.port}/json/list")
            if r.status_code != 200:
                self._unavailable_until = time.monotonic() + 3.0
                return None
            pages = r.json()
            if not isinstance(pages, list):
                return None
            hint = (prefer_hint or "").strip().lower()
            win_tab = self._detect_active_tab_title()
            last_url = (self._last_url or "").strip().lower()

            exact_win_match: tuple[str, str, str] | None = None
            partial_win_match: tuple[str, str, str] | None = None
            last_url_match: tuple[str, str, str] | None = None
            http_fallback: tuple[str, str, str] | None = None
            fallback: tuple[str, str, str] | None = None

            for item in pages:
                if item.get("type") == "page" and item.get("webSocketDebuggerUrl"):
                    cand = (
                        str(item["webSocketDebuggerUrl"]),
                        str(item.get("url") or ""),
                        str(item.get("title") or ""),
                    )
                    if fallback is None:
                        fallback = cand
                    low_url = cand[1].lower()
                    low_title = cand[2].strip().lower()
                    if hint and (hint in low_url or hint in low_title):
                        return cand
                    if win_tab and low_title:
                        if low_title == win_tab and exact_win_match is None:
                            exact_win_match = cand
                        elif (win_tab.startswith(low_title) or low_title in win_tab) and partial_win_match is None:
                            partial_win_match = cand
                    if last_url and last_url_match is None and (low_url == last_url or last_url in low_url):
                        last_url_match = cand
                    if http_fallback is None and low_url.startswith(("http://", "https://")):
                        http_fallback = cand
            return exact_win_match or partial_win_match or last_url_match or http_fallback or fallback
        except Exception:
            self._unavailable_until = time.monotonic() + 3.0
            return None
        return None

    def is_available(self) -> bool:
        return self.active_page_ws() is not None

    def send_cdp(self, method: str, params: dict[str, Any] | None = None, timeout: float = 3.0) -> dict[str, Any]:
        target = self.active_page_ws(timeout=0.35)
        if target is None:
            raise RuntimeError(
                f"Chrome DevTools (CDP) is not attached on {self.host}:{self.port}. "
                "Use veil_desktop_act (click/type/press/scroll) for normal desktop/browser control, "
                "or launch Chrome with --remote-debugging-port=9222 for CDP."
            )
        ws_url, _, _ = target
        parsed = urllib.parse.urlparse(ws_url)
        host = parsed.hostname or self.host
        port = parsed.port or self.port
        path = parsed.path or "/"
        if parsed.query:
            path += "?" + parsed.query

        key = base64.b64encode(os.urandom(16)).decode("ascii")
        self._msg_id += 1
        req_id = self._msg_id
        req_json = json.dumps({"id": req_id, "method": method, "params": params or {}})

        with socket.create_connection((host, port), timeout=timeout) as sock:
            handshake = (
                f"GET {path} HTTP/1.1\r\n"
                f"Host: {host}:{port}\r\n"
                "Upgrade: websocket\r\n"
                "Connection: Upgrade\r\n"
                f"Sec-WebSocket-Key: {key}\r\n"
                "Sec-WebSocket-Version: 13\r\n\r\n"
            )
            sock.sendall(handshake.encode("ascii"))
            resp = b""
            while b"\r\n\r\n" not in resp:
                chunk = sock.recv(1024)
                if not chunk:
                    raise ConnectionError("CDP handshake failed.")
                resp += chunk
            if b"101 " not in resp.split(b"\r\n", 1)[0]:
                raise ConnectionError("CDP server rejected WebSocket upgrade.")

            # Verify RFC 6455 Sec-WebSocket-Accept lightly & send RPC
            _ws_send_text(sock, req_json)
            while True:
                op, data = _ws_recv_frame(sock)
                if op == 8:
                    raise ConnectionError("CDP closed connection.")
                if op != 1:
                    continue
                msg = json.loads(data.decode("utf-8"))
                if msg.get("id") == req_id:
                    if "error" in msg:
                        raise RuntimeError(f"CDP error: {msg['error']}")
                    return msg.get("result") or {}

    def eval_js(self, expression: str, timeout: float = 3.0) -> Any:
        res = self.send_cdp(
            "Runtime.evaluate",
            {"expression": expression, "returnByValue": True, "awaitPromise": False},
            timeout=timeout,
        )
        return (res.get("result") or {}).get("value")

    def navigate(self, url: str) -> str:
        clean = url if url.startswith(("http://", "https://")) else f"https://{url}"
        self._last_url = clean
        self.send_cdp("Page.navigate", {"url": clean})
        return f"Navigated Chrome CDP to {clean}."

    def click_label(self, label: str) -> str:
        want = json.dumps(label.strip().lower())
        hit = self.eval_js(
            f"""(() => {{
              const want = {want};
              const sel = 'a, button, input, textarea, [role="button"], [role="link"], [role="listitem"], [role="textbox"], [contenteditable="true"], [aria-label], [tabindex="0"]';
              const els = Array.from(document.querySelectorAll(sel));
              const visible = els.filter(e => {{
                const r = e.getBoundingClientRect();
                return r.width >= 4 && r.height >= 4;
              }});
              const el = visible.find(e => ((e.innerText || e.value || e.placeholder || e.getAttribute('aria-label') || '').toLowerCase().includes(want)));
              if (!el) return '';
              el.scrollIntoView({{ block: 'center', inline: 'center' }});
              el.focus();
              el.click();
              return (el.innerText || el.getAttribute('aria-label') || want).trim().slice(0, 60);
            }})()"""
        )
        if not hit:
            raise RuntimeError(f"CDP could not find '{label}'.")
        return f"Clicked '{hit}' via Chrome CDP."

    def type_text(self, text: str, submit: bool = False) -> str:
        focus_kind = self.eval_js(
            """(() => {
              let el = document.activeElement;
              const isEditable = el && (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA' || el.isContentEditable || el.getAttribute('role') === 'textbox');
              if (!isEditable) {
                el = document.querySelector('[contenteditable="true"][role="textbox"], [contenteditable="true"], input[type="search"], input[name="q"], input[name="search_query"], input[placeholder*="Search" i], input[aria-label*="Search" i], textarea, input[type="text"], input:not([type])');
              }
              if (!el) return 'none';
              el.focus();
              el.click();
              return (el.isContentEditable || el.getAttribute('role') === 'textbox') ? 'editable' : 'input';
            })()"""
        )
        if focus_kind == "none":
            raise RuntimeError("No editable input found via CDP.")
        # Always use Chromium Input.insertText so React / Lexical SPAs (Instagram, WhatsApp) update state.
        self.send_cdp("Input.insertText", {"text": text})
        if submit:
            self.press_key("Enter")
        return ""

    def press_key(self, key: str) -> str:
        norm = (key or "").strip().lower().replace("_", "").replace("-", "").replace(" ", "")
        key_map = {
            "enter": ("Enter", "Enter", 13),
            "return": ("Enter", "Enter", 13),
            "escape": ("Escape", "Escape", 27),
            "esc": ("Escape", "Escape", 27),
            "tab": ("Tab", "Tab", 9),
            "backspace": ("Backspace", "Backspace", 8),
            "space": (" ", "Space", 32),
            "delete": ("Delete", "Delete", 46),
            "del": ("Delete", "Delete", 46),
            "pagedown": ("PageDown", "PageDown", 34),
            "pgdn": ("PageDown", "PageDown", 34),
            "pageup": ("PageUp", "PageUp", 33),
            "pgup": ("PageUp", "PageUp", 33),
            "home": ("Home", "Home", 36),
            "end": ("End", "End", 35),
            "up": ("ArrowUp", "ArrowUp", 38),
            "arrowup": ("ArrowUp", "ArrowUp", 38),
            "down": ("ArrowDown", "ArrowDown", 40),
            "arrowdown": ("ArrowDown", "ArrowDown", 40),
            "left": ("ArrowLeft", "ArrowLeft", 37),
            "arrowleft": ("ArrowLeft", "ArrowLeft", 37),
            "right": ("ArrowRight", "ArrowRight", 39),
            "arrowright": ("ArrowRight", "ArrowRight", 39),
        }
        if norm not in key_map:
            raise RuntimeError(f"CDP press_key unsupported for '{key}'.")
        k_name, k_code, vk = key_map[norm]
        for ev_type in ("keyDown", "keyUp"):
            self.send_cdp(
                "Input.dispatchKeyEvent",
                {
                    "type": ev_type,
                    "key": k_name,
                    "code": k_code,
                    "windowsVirtualKeyCode": vk,
                    "nativeVirtualKeyCode": vk,
                },
            )
        return f"Pressed {k_code} via Chrome CDP."

    def scroll(self, delta: int) -> str:
        dy = -int((delta or 3) * 140)
        self.eval_js(f"window.scrollBy({{top: {dy}, behavior: 'smooth'}}); true;")
        return "Scrolled via Chrome CDP."

    def dom_summary(self, max_items: int = 36) -> dict[str, Any] | None:
        page = self.active_page_ws()
        if page is None:
            return None
        try:
            items = self.eval_js(
                f"""(() => {{
                  const sel = 'a, button, input, textarea, [role="button"], [role="link"], [role="listitem"], [role="textbox"], [contenteditable="true"], [aria-label], [tabindex="0"]';
                  const out = [];
                  const seen = new Set();
                  for (const el of document.querySelectorAll(sel)) {{
                    if (out.length >= {int(max_items)}) break;
                    const r = el.getBoundingClientRect();
                    if (r.width < 4 || r.height < 4 || r.bottom < 0 || r.top > window.innerHeight) continue;
                    const label = (el.innerText || el.placeholder || el.getAttribute('aria-label') || '').replace(/\\s+/g, ' ').trim().slice(0, 48);
                    if (!label && !el.isContentEditable && el.tagName !== 'INPUT' && el.tagName !== 'TEXTAREA') continue;
                    const cx = Math.round(r.left + r.width / 2);
                    const cy = Math.round(r.top + r.height / 2);
                    const key = label + '@' + Math.round(cx / 10) + ',' + Math.round(cy / 10);
                    if (seen.has(key)) continue;
                    seen.add(key);
                    const role = el.getAttribute('role') || el.tagName.toLowerCase();
                    out.push(`[${{out.length + 1}}] ${{role}}: ${{label || 'input'}} @(${{cx}},${{cy}})`);
                  }}
                  return out;
                }})()"""
            )
            return {"url": page[1], "title": page[2], "items": items or []}
        except Exception:
            return {"url": page[1], "title": page[2], "items": []}
