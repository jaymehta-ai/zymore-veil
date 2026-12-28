"""Local Unified HTTP + WebSocket Server (`127.0.0.1:<port>`, endpoint `/ws`) for React UI & CallVeil local sync."""

from __future__ import annotations

import asyncio
import http
import json
import mimetypes
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable
import urllib.parse


def _default_frontend_dist() -> Path:
    from .resources import find_resource

    found = find_resource("frontend/dist")
    if found is not None:
        return found
    return Path(__file__).resolve().parent.parent / "frontend" / "dist"


class LocalUnifiedServer:
    """Lightweight localhost HTTP + WebSocket server broadcasting 5-stage turn events & state snapshots."""

    def __init__(
        self,
        *,
        get_state: Callable[[], dict[str, Any]],
        handle_action: Callable[[str, dict[str, Any]], dict[str, Any] | None],
        host: str = "127.0.0.1",
        port: int = 0,
        frontend_dist: Path | None = None,
    ) -> None:
        self.get_state = get_state
        self.handle_action = handle_action
        self.host = host
        self.requested_port = int(port or 0)
        self.port: int = 0
        self.frontend_dist = frontend_dist if frontend_dist is not None else _default_frontend_dist()

        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._stop_evt: asyncio.Event | None = None
        self._clients: set[Any] = set()
        self._clients_lock = threading.Lock()
        self._pending_approvals: dict[str, tuple[threading.Event, list[bool]]] = {}
        self._first_snapshot_logged = False
        self._started_at: float = 0.0

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive() and self.port > 0

    @property
    def http_url(self) -> str:
        return f"http://{self.host}:{self.port}" if self.port else ""

    @property
    def ws_url(self) -> str:
        return f"ws://{self.host}:{self.port}/ws" if self.port else ""

    def has_frontend_dist(self) -> bool:
        return bool(self.frontend_dist and (self.frontend_dist / "index.html").is_file())

    def start(self, timeout: float = 5.0) -> int:
        if self.is_running:
            return self.port
        self._started_at = time.monotonic()
        self._ready.clear()
        self._thread = threading.Thread(target=self._run_thread, daemon=True, name="veil-local-ws")
        self._thread.start()
        self._ready.wait(timeout=max(0.5, float(timeout)))
        if self.port > 0:
            print(
                f"[veil-perf] local_server_ready url={self.http_url} ready_ms={(time.monotonic() - self._started_at) * 1000.0:.1f}",
                file=sys.stderr,
                flush=True,
            )
        return self.port

    def stop(self) -> None:
        loop = self._loop
        stop_evt = self._stop_evt
        if loop is not None and stop_evt is not None:
            try:
                loop.call_soon_threadsafe(stop_evt.set)
            except Exception:
                pass
        thr = self._thread
        self._thread = None
        if thr is not None and thr.is_alive() and thr is not threading.current_thread():
            thr.join(timeout=2.0)
        self.port = 0

    def register_approval(self, req_id: str, evt: threading.Event, box: list[bool], description: str) -> None:
        with self._clients_lock:
            self._pending_approvals[req_id] = (evt, box)
        self.broadcast({"type": "permission_prompt", "id": req_id, "description": description})

    def resolve_approval(self, req_id: str, approved: bool) -> bool:
        with self._clients_lock:
            pair = self._pending_approvals.pop(req_id, None)
        if pair is None:
            return False
        evt, box = pair
        box[0] = bool(approved)
        evt.set()
        self.broadcast({"type": "permission_resolved", "id": req_id, "approved": bool(approved)})
        return True

    def clear_approval(self, req_id: str) -> None:
        with self._clients_lock:
            removed = self._pending_approvals.pop(req_id, None)
        if removed is not None:
            self.broadcast({"type": "permission_resolved", "id": req_id})

    def broadcast(self, payload: dict[str, Any]) -> None:
        loop = self._loop
        if loop is None or not self.port:
            return
        raw = json.dumps(payload, ensure_ascii=False)

        async def _send_all() -> None:
            for ws in list(self._clients):
                try:
                    await ws.send(raw)
                except Exception:
                    self._clients.discard(ws)

        try:
            asyncio.run_coroutine_threadsafe(_send_all(), loop)
        except Exception:
            pass

    def broadcast_state(self) -> None:
        try:
            state = self.get_state()
        except Exception:
            return
        self.broadcast({"type": "state_snapshot", "state": state})

    def broadcast_turn_event(self, evt: dict[str, Any]) -> None:
        if not isinstance(evt, dict):
            return
        self.broadcast({"type": "turn_event", **evt})

    def broadcast_voice_state(self, status: str) -> None:
        self.broadcast({"type": "voice_state", "status": str(status or "idle")})

    def broadcast_dictation_text(self, text: str, *, final: bool = True) -> None:
        self.broadcast({"type": "dictation_text", "text": str(text or ""), "final": bool(final)})

    def _serve_http_request(self, connection: Any, request: Any):
        """Handle non-WebSocket HTTP requests (`/api/health`, `/api/state`, static `frontend/dist`)."""
        from websockets.datastructures import Headers
        from websockets.http11 import Response

        headers_in = request.headers
        upgrade = str(headers_in.get("Upgrade") or "").lower()
        parsed = urllib.parse.urlparse(request.path)
        req_path = parsed.path or "/"

        if upgrade == "websocket":
            origin = str(headers_in.get("Origin") or "").strip()
            if origin:
                origin_parts = urllib.parse.urlparse(origin)
                try:
                    origin_port = origin_parts.port
                except ValueError:
                    origin_port = None
                if (
                    origin_parts.scheme != "http"
                    or origin_parts.hostname != "127.0.0.1"
                    or origin_port != self.port
                ):
                    return Response(
                        403,
                        "Forbidden",
                        Headers([("Content-Type", "text/plain")]),
                        b"WebSocket origin is not allowed",
                    )
            if req_path in {"/ws", "/"}:
                return None
            return Response(404, "Not Found", Headers([("Content-Type", "text/plain")]), b"Unknown WebSocket endpoint")

        def _json_resp(status: int, obj: dict[str, Any]):
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            hdrs = Headers(
                [
                    ("Content-Type", "application/json; charset=utf-8"),
                    ("Content-Length", str(len(body))),
                    ("Cache-Control", "no-store"),
                ]
            )
            return Response(status, http.HTTPStatus(status).phrase, hdrs, body)

        if req_path == "/api/health":
            return _json_resp(
                200,
                {
                    "ok": True,
                    "service": "veil-local",
                    "port": self.port,
                    "has_frontend": self.has_frontend_dist(),
                },
            )

        if req_path == "/api/state":
            try:
                return _json_resp(200, {"ok": True, "state": self.get_state()})
            except Exception as exc:
                return _json_resp(500, {"ok": False, "error": str(exc)})

        if self.has_frontend_dist():
            dist_root = self.frontend_dist.resolve()
            rel = req_path.lstrip("/") or "index.html"
            candidate = (dist_root / rel).resolve()
            try:
                candidate.relative_to(dist_root)
            except ValueError:
                return _json_resp(403, {"ok": False, "error": "Forbidden"})
            if not candidate.is_file():
                candidate = dist_root / "index.html"
            if candidate.is_file():
                data = candidate.read_bytes()
                ctype = mimetypes.guess_type(str(candidate))[0] or "application/octet-stream"
                hdrs = Headers(
                    [
                        ("Content-Type", ctype),
                        ("Content-Length", str(len(data))),
                        ("Cache-Control", "no-cache"),
                    ]
                )
                return Response(200, "OK", hdrs, data)

        return _json_resp(404, {"ok": False, "error": "frontend/dist not built yet; use /ws or /api/state"})

    async def _ws_handler(self, websocket: Any) -> None:
        self._clients.add(websocket)
        try:
            try:
                t_s = time.monotonic()
                snap = await asyncio.to_thread(self.get_state)
                raw_snap = json.dumps({"type": "state_snapshot", "state": snap}, ensure_ascii=False)
                await websocket.send(raw_snap)
                if not self._first_snapshot_logged:
                    self._first_snapshot_logged = True
                    print(
                        f"[veil-perf] first_ws_snapshot_sent size_kb={len(raw_snap.encode('utf-8')) / 1024.0:.1f} gen_ms={(time.monotonic() - t_s) * 1000.0:.1f}",
                        file=sys.stderr,
                        flush=True,
                    )
            except Exception:
                pass

            async for raw in websocket:
                if not isinstance(raw, str):
                    continue
                try:
                    msg = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                if not isinstance(msg, dict):
                    continue

                action = str(msg.get("action") or msg.get("type") or "").strip()
                req_id = msg.get("request_id") or msg.get("id")
                if not action:
                    continue

                if action == "ping":
                    await websocket.send(json.dumps({"type": "pong", "request_id": req_id}))
                    continue

                if action == "get_state":
                    snap = await asyncio.to_thread(self.get_state)
                    await websocket.send(
                        json.dumps({"type": "state_snapshot", "request_id": req_id, "state": snap}, ensure_ascii=False)
                    )
                    continue

                if action == "approve_action":
                    approval_id = str(msg.get("approval_id") or msg.get("id") or "")
                    approved = bool(msg.get("approved", False))
                    ok = self.resolve_approval(approval_id, approved)
                    await websocket.send(
                        json.dumps({"type": "action_result", "action": action, "request_id": req_id, "ok": ok})
                    )
                    continue

                try:
                    result = await asyncio.to_thread(self.handle_action, action, msg)
                    resp_payload: dict[str, Any] = {
                        "type": "action_result",
                        "action": action,
                        "request_id": req_id,
                        "ok": True,
                    }
                    if isinstance(result, dict):
                        resp_payload.update(result)
                    await websocket.send(json.dumps(resp_payload, ensure_ascii=False))
                except Exception as exc:
                    await websocket.send(
                        json.dumps(
                            {
                                "type": "action_result",
                                "action": action,
                                "request_id": req_id,
                                "ok": False,
                                "error": str(exc),
                            },
                            ensure_ascii=False,
                        )
                    )
        finally:
            self._clients.discard(websocket)

    def _run_thread(self) -> None:
        async def _runner() -> None:
            from websockets.asyncio.server import serve

            self._loop = asyncio.get_running_loop()
            self._stop_evt = asyncio.Event()
            async with serve(
                self._ws_handler,
                self.host,
                self.requested_port,
                process_request=self._serve_http_request,
            ) as srv:
                for sock in srv.sockets:
                    addr = sock.getsockname()
                    if isinstance(addr, tuple) and len(addr) >= 2:
                        self.port = int(addr[1])
                        break
                self._ready.set()
                await self._stop_evt.wait()

        try:
            asyncio.run(_runner())
        except Exception:
            self._ready.set()
        finally:
            self._loop = None
            self._stop_evt = None
