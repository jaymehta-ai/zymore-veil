"""CallVeil internet calling client: pairs Veil PC with callveil.zymore.tech PWA for free two-way voice calls."""

from __future__ import annotations

import asyncio
import base64
import io
import json
import os
import secrets
import threading
import time
import urllib.parse
import wave
from pathlib import Path
from typing import Any, Callable

import httpx

from .config import default_config_dir


def play_ring_chime(cycles: int = 2) -> None:
    """Play a gentle 2-tone phone ring chime via sounddevice (non-fatal if audio device unavailable)."""
    try:
        import numpy as np
        import sounddevice as sd

        sr = 24000
        dur = 0.28
        t = np.linspace(0.0, dur, int(sr * dur), endpoint=False, dtype=np.float32)
        env = np.sin(np.pi * t / dur).astype(np.float32)
        tone = (0.14 * (np.sin(2 * np.pi * 440.0 * t) + 0.7 * np.sin(2 * np.pi * 480.0 * t)) * env).astype(np.float32)
        gap = np.zeros(int(sr * 0.14), dtype=np.float32)
        phrase = np.concatenate([tone, gap, tone])
        for i in range(max(1, cycles)):
            sd.play(phrase, samplerate=sr, blocking=True)
            if i + 1 < cycles:
                time.sleep(0.25)
    except Exception:
        pass


def ensure_callveil_credentials(config: Any, rotate: bool = False) -> tuple[str, str]:
    """Ensure persistent, unguessable device_id (96-bit) and call_secret (192-bit) exist on config."""
    changed = False
    dev = "" if rotate else (getattr(config, "callveil_device_id", "") or "").strip()
    sec = "" if rotate else (getattr(config, "callveil_secret", "") or "").strip()
    if not dev:
        dev = f"veil-{secrets.token_hex(12)}"
        config.callveil_device_id = dev
        changed = True
    if not sec or len(sec) < 16:
        sec = secrets.token_urlsafe(24)
        config.callveil_secret = sec
        changed = True
    if changed and hasattr(config, "save"):
        try:
            config.save()
        except Exception:
            pass
    return dev, sec


def build_pair_url(config: Any) -> str:
    base = (getattr(config, "callveil_url", "") or "https://callveil.zymore.tech").strip().rstrip("/")
    dev, sec = ensure_callveil_credentials(config)
    return f"{base}/?device={urllib.parse.quote(dev)}&secret={urllib.parse.quote(sec)}"


def get_pairing_info(config: Any) -> dict[str, str]:
    """Return structured CallVeil pairing details (link, Pairing ID, Pair Key, server URL)."""
    base = (getattr(config, "callveil_url", "") or "https://callveil.zymore.tech").strip().rstrip("/")
    dev, sec = ensure_callveil_credentials(config)
    return {
        "server_url": base,
        "device_id": dev,
        "secret": sec,
        "pair_url": f"{base}/?device={urllib.parse.quote(dev)}&secret={urllib.parse.quote(sec)}",
    }


def vapid_keys_path(config_dir: Path | None = None) -> Path:
    """Return persistent VAPID keypair path (%APPDATA%\\Veil\\vapid_keys.json)."""
    return (config_dir or default_config_dir()) / "vapid_keys.json"


def _b64url_decode(data: str) -> bytes:
    pad = "=" * ((4 - len(data) % 4) % 4)
    return base64.urlsafe_b64decode(data + pad)


def ensure_vapid_keys(config_dir: Path | None = None, subject: str = "mailto:callveil@zymore.tech") -> dict[str, str]:
    """Load or generate & persist an EC P-256 VAPID keypair for RFC 8291 Web Push."""
    path = vapid_keys_path(config_dir)
    if path.is_file():
        try:
            existing = json.loads(path.read_text(encoding="utf-8"))
            pub = str(existing.get("public_key") or "").strip()
            priv_pem = str(existing.get("private_pem") or "").strip()
            if pub and priv_pem and len(_b64url_decode(pub)) == 65 and "BEGIN" in priv_pem:
                return {
                    "public_key": pub,
                    "private_pem": priv_pem,
                    "subject": str(existing.get("subject") or subject).strip() or subject,
                }
        except Exception:
            pass

    from cryptography.hazmat.primitives import serialization
    from py_vapid import Vapid

    vapid = Vapid()
    vapid.generate_keys()
    pub_bytes = vapid.public_key.public_bytes(
        serialization.Encoding.X962,
        serialization.PublicFormat.UncompressedPoint,
    )
    pub_b64 = base64.urlsafe_b64encode(pub_bytes).rstrip(b"=").decode("ascii")
    priv_pem = vapid.private_pem().decode("utf-8").strip()
    payload = {
        "public_key": pub_b64,
        "private_pem": priv_pem,
        "subject": subject,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    os.replace(tmp, path)
    return payload


def synthesize_mp3_bytes(text: str, voice: str = "en-US-AndrewNeural") -> bytes:
    """Synthesize spoken MP3 bytes for direct CallVeil phone streaming (zero PC speaker playback)."""
    import re

    clean = re.sub(r"```[\s\S]*?```", " ", str(text or ""))
    clean = re.sub(r"[`*_#>\[\]()]", " ", clean)
    clean = " ".join(clean.split()).strip()[:1600]
    if not clean:
        return b""
    try:
        import edge_tts

        async def _gen() -> bytes:
            comm = edge_tts.Communicate(clean, voice or "en-US-AndrewNeural")
            chunks: list[bytes] = []
            async for chunk in comm.stream():
                if chunk.get("type") == "audio" and chunk.get("data"):
                    chunks.append(chunk["data"])
            return b"".join(chunks)

        return asyncio.run(_gen())
    except Exception:
        return b""


def decode_audio_to_wav16k(audio_bytes: bytes, mime: str = "") -> bytes:
    """Decode incoming phone WebM/Opus/Ogg/WAV audio into 16 kHz mono PCM16 WAV for Whisper STT."""
    if not audio_bytes:
        return b""
    if audio_bytes[:4] == b"RIFF":
        return audio_bytes
    try:
        import av
        import numpy as np

        fmt = "webm" if "webm" in (mime or "").lower() else None
        pcm_parts: list[np.ndarray] = []
        try:
            container = av.open(io.BytesIO(audio_bytes), format=fmt)
        except Exception:
            container = av.open(io.BytesIO(audio_bytes))
        with container:
            stream = next((s for s in container.streams if s.type == "audio"), None)
            if stream is None:
                return b""
            resampler = av.audio.resampler.AudioResampler(format="s16", layout="mono", rate=16000)
            for frame in container.decode(stream):
                for out in resampler.resample(frame):
                    arr = out.to_ndarray().reshape(-1)
                    if arr.size:
                        pcm_parts.append(arr)
            # Flush buffered samples from the resampler so short utterances aren't clipped.
            for out in resampler.resample(None):
                arr = out.to_ndarray().reshape(-1)
                if arr.size:
                    pcm_parts.append(arr)
        if not pcm_parts:
            return b""
        pcm = np.concatenate(pcm_parts).astype(np.int16)
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(16000)
            wf.writeframes(pcm.tobytes())
        return buf.getvalue()
    except Exception:
        return b""


class CallVeilClient:
    """Persistent outbound WebSocket & ring-push client connecting Veil PC to callveil.zymore.tech."""

    def __init__(
        self,
        config: Any,
        on_voice_audio: Callable[[bytes, str], tuple[str, str, bytes]] | None = None,
        on_voice_text: Callable[[str], tuple[str, bytes]] | None = None,
        on_call_state: Callable[[bool, str], None] | None = None,
        on_control: Callable[[dict[str, Any]], dict[str, Any] | None] | None = None,
        get_pc_state: Callable[[], dict[str, Any]] | None = None,
        config_dir: Path | None = None,
    ) -> None:
        self.config = config
        self._config_dir = config_dir
        self.on_voice_audio = on_voice_audio  # (raw_bytes, mime) -> (user_text, reply_text, tts_mp3_bytes)
        self.on_voice_text = on_voice_text  # (text) -> (reply_text, tts_mp3_bytes)
        self.on_call_state = on_call_state  # (active, info)
        self.on_control = on_control
        self.get_pc_state = get_pc_state
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._ws_send_queue: list[str] = []
        self._ws_lock = threading.Lock()
        self._active_ws: Any = None
        self._active_loop: Any = None
        self._send_wake: asyncio.Event | None = None
        self.phone_available: bool = True
        self.notifications_enabled: bool = True
        self._pending_approvals: dict[str, tuple[threading.Event, list[bool]]] = {}

    def start(self) -> None:
        if not getattr(self.config, "callveil_enabled", True):
            return
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._close_active_ws()

    def _close_active_ws(self) -> None:
        ws = getattr(self, "_active_ws", None)
        loop = getattr(self, "_active_loop", None)
        if ws is not None and loop is not None:
            try:
                asyncio.run_coroutine_threadsafe(ws.close(), loop)
            except Exception:
                pass

    def reconnect(self) -> None:
        """Reconnect immediately using updated CallVeil credentials/URL from config."""
        if not getattr(self.config, "callveil_enabled", True):
            self.stop()
            return
        if self._thread is not None and self._thread.is_alive():
            self._close_active_ws()
        else:
            self.start()

    def send_pc_state(self, state: dict[str, Any]) -> None:
        self._enqueue({"type": "pc_state", **state})

    def end_call(self, reason: str = "Call ended by Veil PC.") -> dict[str, Any]:
        """Cut / hang up an active or ringing CallVeil call from the PC side."""
        msg = (reason or "Call ended by Veil PC.").strip()
        self._enqueue({"type": "call_end", "reason": msg})
        if self.on_call_state:
            try:
                self.on_call_state(False, msg)
            except Exception:
                pass
        return {"ok": True, "ended": True, "message": msg}

    def send_approval_request(self, description: str, evt: threading.Event, box: list[bool]) -> str:
        req_id = secrets.token_hex(6)
        with self._ws_lock:
            self._pending_approvals[req_id] = (evt, box)
        self._enqueue({"type": "approval_request", "id": req_id, "description": description})
        return req_id

    def clear_approval_request(self, req_id: str) -> None:
        with self._ws_lock:
            removed = self._pending_approvals.pop(req_id, None)
        if removed is not None and req_id:
            self._enqueue({"type": "approval_resolved", "id": req_id})

    def publish_vapid_config(self) -> bool:
        """Ensure VAPID keypair exists and register the public key with CallVeil's Durable Object."""
        try:
            keys = ensure_vapid_keys(self._config_dir)
        except Exception:
            return False
        base = (getattr(self.config, "callveil_url", "") or "https://callveil.zymore.tech").strip().rstrip("/")
        dev, sec = ensure_callveil_credentials(self.config)
        try:
            with httpx.Client(timeout=8.0) as client:
                resp = client.post(
                    f"{base}/api/push-config",
                    json={"device": dev, "secret": sec, "vapid_public_key": keys["public_key"]},
                )
            return resp.status_code == 200 and bool(resp.json().get("ok"))
        except Exception:
            return False

    def fetch_push_subscriptions(self) -> list[dict[str, Any]]:
        """Fetch stored Web Push subscriptions for this paired device from CallVeil."""
        base = (getattr(self.config, "callveil_url", "") or "https://callveil.zymore.tech").strip().rstrip("/")
        dev, sec = ensure_callveil_credentials(self.config)
        try:
            with httpx.Client(timeout=8.0) as client:
                resp = client.get(
                    f"{base}/api/subscriptions",
                    params={"device": dev, "secret": sec},
                )
            if resp.status_code != 200:
                return []
            data = resp.json()
            subs = data.get("subscriptions") if isinstance(data, dict) else None
            if not isinstance(subs, list):
                return []
            valid: list[dict[str, Any]] = []
            for sub in subs:
                if isinstance(sub, dict) and sub.get("endpoint") and isinstance(sub.get("keys"), dict):
                    keys = sub["keys"]
                    if keys.get("p256dh") and keys.get("auth"):
                        valid.append(sub)
            return valid
        except Exception:
            return []

    def send_web_push_notifications(
        self,
        reason: str,
        mode: str = "ring",
        call_id: str = "",
    ) -> dict[str, Any]:
        """Dispatch RFC 8291 encrypted VAPID Web Push (Urgency: high, TTL: 60) to all registered subscriptions."""
        try:
            import pywebpush
            from py_vapid import Vapid
        except Exception as exc:
            return {"sent": 0, "total": 0, "errors": [f"pywebpush unavailable: {exc}"]}

        try:
            keys = ensure_vapid_keys(self._config_dir)
            vapid_obj = Vapid.from_pem(keys["private_pem"].encode("utf-8"))
        except Exception as exc:
            return {"sent": 0, "total": 0, "errors": [f"vapid key error: {exc}"]}

        subs = self.fetch_push_subscriptions()
        if not subs:
            return {"sent": 0, "total": 0, "errors": []}

        dev, sec = ensure_callveil_credentials(self.config)
        agent_name = (getattr(self.config, "agent_name", "") or "Veil").strip() or "Veil"
        msg = (reason or "Veil needs your attention on your PC.").strip()
        cid = call_id or secrets.token_hex(6)
        payload = {
            "type": "incoming_call" if mode == "ring" else "notify",
            "caller": agent_name,
            "title": f"{agent_name} is calling" if mode == "ring" else f"{agent_name} Alert",
            "body": msg,
            "reason": msg,
            "call_id": cid,
            "device": dev,
            "secret": sec,
            "url": f"/?device={urllib.parse.quote(dev)}&secret={urllib.parse.quote(sec)}&ring=1&call_id={urllib.parse.quote(cid)}",
        }
        payload_json = json.dumps(payload)
        subject = keys.get("subject") or "mailto:callveil@zymore.tech"

        sent = 0
        errors: list[str] = []
        expired: list[str] = []
        for sub in subs:
            try:
                pywebpush.webpush(
                    subscription_info=sub,
                    data=payload_json,
                    vapid_private_key=vapid_obj,
                    vapid_claims={"sub": subject},
                    ttl=60,
                    headers={"Urgency": "high"},
                    timeout=8,
                )
                sent += 1
            except Exception as exc:
                status_code = getattr(getattr(exc, "response", None), "status_code", None)
                if status_code in (404, 410):
                    expired.append(str(sub.get("endpoint") or ""))
                errors.append(str(exc))

        if expired:
            base = (getattr(self.config, "callveil_url", "") or "https://callveil.zymore.tech").strip().rstrip("/")
            try:
                with httpx.Client(timeout=5.0) as client:
                    for ep in expired:
                        if ep:
                            client.post(
                                f"{base}/api/subscriptions",
                                json={"device": dev, "secret": sec, "remove_endpoint": ep},
                            )
            except Exception:
                pass

        return {"sent": sent, "total": len(subs), "errors": errors}

    def ring_phone(self, reason: str = "", mode: str | None = None) -> dict[str, Any]:
        """Ring or notify the user's paired CallVeil PWA on their phone (VAPID Web Push + WS relay)."""
        if not self.notifications_enabled:
            return {
                "ok": True,
                "channel": "suppressed",
                "mode": "off",
                "notified": 0,
                "message": "Phone notifications are stopped by user.",
            }
        base = (getattr(self.config, "callveil_url", "") or "https://callveil.zymore.tech").strip().rstrip("/")
        dev, sec = ensure_callveil_credentials(self.config)
        msg = (reason or "Veil needs your attention on your PC.").strip()
        cfg_mode = str(getattr(self.config, "callveil_notify_mode", "call") or "call").lower()
        effective_mode = mode if mode in {"ring", "notify"} else ("notify" if (not self.phone_available or cfg_mode == "notify") else "ring")
        call_id = secrets.token_hex(6)

        # 1. ALWAYS dispatch high-priority VAPID Web Push FIRST so closed/background Android PWAs wake up.
        web_push_res = self.send_web_push_notifications(msg, mode=effective_mode, call_id=call_id)
        web_push_sent = int(web_push_res.get("sent") or 0)

        # 2. Also relay over /api/push WebSocket for instant in-app ringing if the PWA is open.
        try:
            with httpx.Client(timeout=8.0) as client:
                resp = client.post(
                    f"{base}/api/push",
                    json={"device": dev, "secret": sec, "reason": msg, "mode": effective_mode, "call_id": call_id},
                )
            data = resp.json() if resp.status_code == 200 else {"ok": False, "status": resp.status_code}
            if resp.status_code in (401, 403):
                return {
                    "ok": False,
                    "channel": "callveil",
                    "mode": effective_mode,
                    "notified": web_push_sent,
                    "web_push_sent": web_push_sent,
                    "call_id": call_id,
                    "message": "CallVeil pairing secret mismatch — re-pair your phone from Settings -> CallVeil.",
                }
            if data.get("suppressed"):
                return {
                    "ok": False,
                    "channel": "suppressed",
                    "mode": "off",
                    "notified": 0,
                    "web_push_sent": web_push_sent,
                    "call_id": call_id,
                    "message": "Phone notifications are muted on your CallVeil app.",
                }
            ws_notified = int(data.get("notified") or 0) if data.get("ok") else 0
            total_notified = web_push_sent + ws_notified
            if total_notified > 0:
                verb = "Notified" if effective_mode == "notify" else "Ringing"
                return {
                    "ok": True,
                    "channel": "callveil",
                    "mode": effective_mode,
                    "notified": total_notified,
                    "web_push_sent": web_push_sent,
                    "ws_notified": ws_notified,
                    "call_id": call_id,
                    "message": f"{verb} your CallVeil app ({msg}).",
                }
            if data.get("ok"):
                return {
                    "ok": False,
                    "channel": "callveil",
                    "mode": effective_mode,
                    "notified": 0,
                    "web_push_sent": 0,
                    "ws_notified": 0,
                    "call_id": call_id,
                    "message": "No phone is connected or subscribed to CallVeil right now — open CallVeil on your phone and enable Alerts.",
                }
        except Exception as exc:
            if web_push_sent > 0:
                verb = "Notified" if effective_mode == "notify" else "Ringing"
                return {
                    "ok": True,
                    "channel": "web_push",
                    "mode": effective_mode,
                    "notified": web_push_sent,
                    "web_push_sent": web_push_sent,
                    "ws_notified": 0,
                    "call_id": call_id,
                    "message": f"{verb} your CallVeil app via Web Push ({msg}).",
                }
            if effective_mode == "ring":
                play_ring_chime(cycles=2)
            return {"ok": False, "channel": "local_ring", "notified": 0, "message": f"CallVeil unreachable ({exc}); rang locally."}

        if effective_mode == "ring":
            play_ring_chime(cycles=2)
            return {"ok": False, "channel": "local_ring", "notified": 0, "message": "Could not reach your phone on CallVeil; rang locally instead."}
        return {"ok": False, "channel": "callveil", "notified": 0, "message": f"Phone notification could not be delivered ({msg})."}

    def _enqueue(self, payload: dict[str, Any]) -> None:
        with self._ws_lock:
            # Cap queue length so offline periods never build unbounded stale messages.
            if len(self._ws_send_queue) >= 64:
                self._ws_send_queue.pop(0)
            self._ws_send_queue.append(json.dumps(payload))
        loop = getattr(self, "_active_loop", None)
        wake = getattr(self, "_send_wake", None)
        if loop is not None and wake is not None:
            try:
                loop.call_soon_threadsafe(wake.set)
            except Exception:
                pass

    def _run_loop(self) -> None:
        while not self._stop.is_set():
            if not getattr(self.config, "callveil_enabled", True):
                time.sleep(2.0)
                continue
            try:
                asyncio.run(self._ws_session())
            except Exception:
                pass
            for _ in range(40):
                if self._stop.is_set():
                    return
                time.sleep(0.1)

    async def _ws_session(self) -> None:
        import websockets

        base = (getattr(self.config, "callveil_url", "") or "https://callveil.zymore.tech").strip().rstrip("/")
        dev, sec = ensure_callveil_credentials(self.config)
        ws_base = base.replace("https://", "wss://", 1).replace("http://", "ws://", 1)
        url = f"{ws_base}/api/signal?device={urllib.parse.quote(dev)}&secret={urllib.parse.quote(sec)}&role=pc"

        async with websockets.connect(url, open_timeout=8, ping_interval=25, ping_timeout=15) as ws:
            self._active_ws = ws
            self._active_loop = asyncio.get_running_loop()
            self._send_wake = asyncio.Event()
            try:
                vapid_keys = ensure_vapid_keys(self._config_dir)
                await ws.send(json.dumps({"type": "push_config", "vapid_public_key": vapid_keys["public_key"]}))
            except Exception:
                pass
            if self.get_pc_state:
                try:
                    await ws.send(json.dumps({"type": "pc_state", **self.get_pc_state()}))
                except Exception:
                    pass
            async def _sender() -> None:
                while not self._stop.is_set():
                    out: list[str] = []
                    with self._ws_lock:
                        if self._ws_send_queue:
                            out = list(self._ws_send_queue)
                            self._ws_send_queue.clear()
                    for item in out:
                        await ws.send(item)
                    if self._send_wake is not None:
                        self._send_wake.clear()
                        with self._ws_lock:
                            has_more = bool(self._ws_send_queue)
                        if not has_more:
                            try:
                                await asyncio.wait_for(self._send_wake.wait(), timeout=0.15)
                            except asyncio.TimeoutError:
                                pass
                    else:
                        await asyncio.sleep(0.05)

            async def _handle_voice_text(txt: str) -> None:
                try:
                    reply, tts_bytes = await asyncio.to_thread(self.on_voice_text, txt)
                except Exception:
                    reply, tts_bytes = "", b""
                if reply:
                    self._enqueue({"type": "agent_reply", "text": reply, "has_tts": bool(tts_bytes)})
                else:
                    self._enqueue({"type": "turn_ack", "empty": True})
                if tts_bytes:
                    self._enqueue({
                        "type": "tts_audio",
                        "audio_b64": base64.b64encode(tts_bytes).decode("ascii"),
                        "mime": "audio/mpeg",
                    })

            async def _handle_voice_audio(raw_audio: bytes, mime: str) -> None:
                try:
                    u_txt, reply, tts_bytes = await asyncio.to_thread(self.on_voice_audio, raw_audio, mime)
                except Exception:
                    u_txt, reply, tts_bytes = "", "", b""
                if u_txt:
                    self._enqueue({"type": "user_transcript", "text": u_txt})
                if reply:
                    self._enqueue({"type": "agent_reply", "text": reply, "has_tts": bool(tts_bytes)})
                else:
                    self._enqueue({"type": "turn_ack", "empty": True})
                if tts_bytes:
                    self._enqueue({
                        "type": "tts_audio",
                        "audio_b64": base64.b64encode(tts_bytes).decode("ascii"),
                        "mime": "audio/mpeg",
                    })

            send_task = asyncio.create_task(_sender())
            bg_tasks: set[asyncio.Task[Any]] = set()
            call_active = False
            try:
                async for raw in ws:
                    if self._stop.is_set():
                        break
                    try:
                        msg = json.loads(raw)
                    except Exception:
                        continue
                    if not isinstance(msg, dict):
                        continue
                    mtype = msg.get("type")
                    if mtype == "presence":
                        if "available" in msg:
                            self.phone_available = bool(msg.get("available", True))
                        if "notifications" in msg:
                            self.notifications_enabled = bool(msg.get("notifications", True))
                    elif mtype == "approval_response":
                        req_id = str(msg.get("id") or "")
                        approved = bool(msg.get("approved", False))
                        with self._ws_lock:
                            pair = self._pending_approvals.pop(req_id, None)
                        if pair is not None:
                            p_evt, p_box = pair
                            p_box[0] = approved
                            p_evt.set()
                    elif mtype == "control" and self.on_control:
                        try:
                            new_state = await asyncio.to_thread(self.on_control, msg)
                            if isinstance(new_state, dict):
                                self._enqueue({"type": "pc_state", **new_state})
                        except Exception:
                            pass
                    elif mtype == "call_start":
                        call_active = True
                        # Never block the asyncio WS event loop with synchronous audio playback.
                        t_chime = asyncio.create_task(asyncio.to_thread(play_ring_chime, 1))
                        bg_tasks.add(t_chime)
                        t_chime.add_done_callback(bg_tasks.discard)
                        if self.on_call_state:
                            self.on_call_state(True, "Phone connected on CallVeil")
                        self._enqueue({"type": "call_accepted"})
                    elif mtype == "call_end":
                        call_active = False
                        if self.on_call_state:
                            self.on_call_state(False, "CallVeil ended")
                    elif mtype == "voice_text" and self.on_voice_text:
                        txt = str(msg.get("text") or "").strip()
                        if txt:
                            t = asyncio.create_task(_handle_voice_text(txt))
                            bg_tasks.add(t)
                            t.add_done_callback(bg_tasks.discard)
                    elif mtype == "voice_audio" and self.on_voice_audio:
                        b64 = str(msg.get("audio_b64") or "")
                        mime = str(msg.get("mime") or "audio/webm")
                        if b64:
                            try:
                                raw_audio = base64.b64decode(b64)
                            except Exception:
                                continue
                            t = asyncio.create_task(_handle_voice_audio(raw_audio, mime))
                            bg_tasks.add(t)
                            t.add_done_callback(bg_tasks.discard)
            finally:
                self._active_ws = None
                self._active_loop = None
                self._send_wake = None
                with self._ws_lock:
                    self._ws_send_queue.clear()
                    # Unblock any pending phone approvals cleanly on disconnect instead of hanging 120s.
                    for _, (p_evt, p_box) in list(self._pending_approvals.items()):
                        p_box[0] = False
                        p_evt.set()
                    self._pending_approvals.clear()
                if call_active and self.on_call_state:
                    try:
                        self.on_call_state(False, "CallVeil disconnected")
                    except Exception:
                        pass
                for t in list(bg_tasks):
                    t.cancel()
                send_task.cancel()
