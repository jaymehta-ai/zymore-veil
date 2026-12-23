"""Localhost-only Bearer-authenticated HTTP bridge so `Veil --mcp` shares the live GUI and Display Access gate."""

from __future__ import annotations

import json
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

from .config import default_config_dir

DISPLAY_METHODS = frozenset({"screenshot", "ui_controls", "desktop_act", "cdp_eval", "annotate"})


class MCPBridgeServer:
    """Thread-safe 127.0.0.1 HTTP JSON bridge for Veil's built-in MCP server."""

    def __init__(
        self,
        handler: Callable[[str, dict[str, Any]], dict[str, Any]],
        bridge_file: Path | None = None,
        is_display_allowed: Callable[[], bool] | None = None,
    ) -> None:
        self._handler = handler
        self._is_display_allowed = is_display_allowed
        self.bridge_file = bridge_file or (default_config_dir() / "mcp_bridge.json")
        self._token = secrets.token_urlsafe(24)
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self.port: int = 0

    def start(self) -> int:
        if self._server is not None:
            return self.port
        bridge = self

        class _ReqHandler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def do_GET(self) -> None:  # noqa: N802
                if self.path == "/health":
                    body = b'{"ok":true}'
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                self.send_response(404)
                self.end_headers()

            def do_POST(self) -> None:  # noqa: N802
                if self.path != "/rpc":
                    self.send_response(404)
                    self.end_headers()
                    return
                auth = self.headers.get("Authorization", "")
                if not secrets.compare_digest(auth, f"Bearer {bridge._token}"):
                    try:
                        rem = min(int(self.headers.get("Content-Length", "0") or 0), 65536)
                        if rem > 0:
                            self.rfile.read(rem)
                    except Exception:
                        pass
                    self.send_response(401)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                try:
                    length = int(self.headers.get("Content-Length", "0") or 0)
                    if length < 0 or length > 16 * 1024 * 1024:
                        self.send_response(413)
                        self.end_headers()
                        return
                    raw = self.rfile.read(length)
                    req = json.loads(raw.decode("utf-8"))
                    method = str(req.get("method") or "")
                    params = req.get("params") or {}
                    # Hard Display Access kill switch enforced directly inside the bridge.
                    if (
                        method in DISPLAY_METHODS
                        and bridge._is_display_allowed is not None
                        and not bridge._is_display_allowed()
                    ):
                        result = {"blocked": True, "reason": "Display access is turned off"}
                    else:
                        result = bridge._handler(method, params)
                    body = json.dumps({"ok": True, "result": result}).encode("utf-8")
                    self.send_response(200)
                except Exception as exc:
                    body = json.dumps({"ok": False, "error": str(exc)}).encode("utf-8")
                    self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        class _DaemonHTTPServer(ThreadingHTTPServer):
            daemon_threads = True
            block_on_close = False

        self._server = _DaemonHTTPServer(("127.0.0.1", 0), _ReqHandler)
        self.port = int(self._server.server_address[1])
        self.bridge_file.parent.mkdir(parents=True, exist_ok=True)
        base_url = f"http://127.0.0.1:{self.port}"
        self.bridge_file.write_text(
            json.dumps({"url": f"{base_url}/rpc", "health_url": f"{base_url}/health", "token": self._token}),
            encoding="utf-8",
        )
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self.port

    def stop(self) -> None:
        srv = self._server
        self._server = None
        if srv is not None:
            try:
                srv.shutdown()
                srv.server_close()
            except Exception:
                pass
        try:
            if self.bridge_file.is_file():
                self.bridge_file.unlink()
        except OSError:
            pass
