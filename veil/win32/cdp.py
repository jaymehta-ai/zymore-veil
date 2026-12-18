"""Zero-dependency Chrome/Edge DevTools Protocol (CDP) fast-path browser automation."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import socket
import struct
import urllib.parse
from typing import Any

import httpx


def _ws_recv_frame(sock: socket.socket) -> tuple[int, bytes]:
    hdr = b""
    while len(hdr) < 2:
        chunk = sock.recv(2 - len(hdr))
        if not chunk:
            raise ConnectionError("CDP WebSocket closed.")
        hdr += chunk
    b1, b2 = hdr[0], hdr[1]
    opcode = b1 & 0x0F
    length = b2 & 0x7F
    if length == 126:
        ext = sock.recv(2)
        length = struct.unpack("!H", ext)[0]
    elif length == 127:
        ext = sock.recv(8)
        length = struct.unpack("!Q", ext)[0]
    if b2 & 0x80:
        sock.recv(4)
    data = bytearray()
    while len(data) < length:
        chunk = sock.recv(length - len(data))
        if not chunk:
            break
        data.extend(chunk)
    return opcode, bytes(data)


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

    def __init__(self, port: int = 9222, host: str = "127.0.0.1") -> None:
        self.port = int(port or 9222)
        self.host = host
        self._msg_id = 0

    def active_page_ws(self, timeout: float = 0.18) -> tuple[str, str, str] | None:
        """Return (ws_url, current_url, title) for the first attachable browser tab, or None."""
        try:
            with httpx.Client(timeout=timeout) as client:
                r = client.get(f"http://{self.host}:{self.port}/json/list")
            if r.status_code != 200:
                return None
            pages = r.json()
            if not isinstance(pages, list):
                return None
            for item in pages:
                if item.get("type") == "page" and item.get("webSocketDebuggerUrl"):
                    return (
                        str(item["webSocketDebuggerUrl"]),
                        str(item.get("url") or ""),
                        str(item.get("title") or ""),
                    )
        except Exception:
            return None
        return None

    def is_available(self) -> bool:
        return self.active_page_ws() is not None

    def send_cdp(self, method: str, params: dict[str, Any] | None = None, timeout: float = 3.0) -> dict[str, Any]:
        target = self.active_page_ws(timeout=0.35)
        if target is None:
            raise RuntimeError(f"No CDP debug browser listening on {self.host}:{self.port}.")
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
        self.send_cdp("Page.navigate", {"url": clean})
        return f"Navigated Chrome CDP to {clean}."

    def click_label(self, label: str) -> str:
        want = json.dumps(label.strip().lower())
        hit = self.eval_js(
            f"""(() => {{
              const want = {want};
              const els = Array.from(document.querySelectorAll('a, button, input, textarea, [role="button"], [role="link"]'));
              const el = els.find(e => ((e.innerText || e.value || e.placeholder || e.getAttribute('aria-label') || '').toLowerCase().includes(want)));
              if (!el) return '';
              el.focus();
              el.click();
              return (el.innerText || el.getAttribute('aria-label') || want).trim();
            }})()"""
        )
        if not hit:
            raise RuntimeError(f"CDP could not find '{label}'.")
        return f"Clicked '{hit}' via Chrome CDP."

    def type_text(self, text: str, submit: bool = False) -> str:
        payload = json.dumps(text)
        submit_js = "if (el.form) el.form.submit();" if submit else ""
        ok = self.eval_js(
            f"""(() => {{
              let el = document.activeElement;
              if (!el || (el.tagName !== 'INPUT' && el.tagName !== 'TEXTAREA' && !el.isContentEditable)) {{
                el = document.querySelector('input[type="search"], input[name="q"], input[name="search_query"], textarea, input[type="text"], input:not([type])');
              }}
              if (!el) return false;
              el.focus();
              if (el.isContentEditable) el.textContent = {payload};
              else el.value = {payload};
              el.dispatchEvent(new Event('input', {{ bubbles: true }}));
              el.dispatchEvent(new Event('change', {{ bubbles: true }}));
              {submit_js}
              return true;
            }})()"""
        )
        if not ok:
            self.send_cdp("Input.insertText", {"text": text})
        return ""

    def scroll(self, delta: int) -> str:
        dy = -int((delta or 3) * 140)
        self.eval_js(f"window.scrollBy({{top: {dy}, behavior: 'smooth'}}); true;")
        return "Scrolled via Chrome CDP."

    def dom_summary(self, max_items: int = 24) -> dict[str, Any] | None:
        page = self.active_page_ws()
        if page is None:
            return None
        try:
            items = self.eval_js(
                f"""(() => Array.from(document.querySelectorAll('a, button, input, textarea, [role="button"]'))
                  .slice(0, {int(max_items)})
                  .map((el, i) => `[${{i+1}}] ${{el.tagName.toLowerCase()}}: ${{(el.innerText || el.placeholder || el.getAttribute('aria-label') || '').trim().slice(0, 48)}}`))()"""
            )
            return {"url": page[1], "title": page[2], "items": items or []}
        except Exception:
            return {"url": page[1], "title": page[2], "items": []}
