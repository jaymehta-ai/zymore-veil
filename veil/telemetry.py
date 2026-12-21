"""Anonymous install & active-user telemetry heartbeat for Veil."""

from __future__ import annotations

import platform
import threading
import uuid
from pathlib import Path

import httpx

from . import __version__
from .config import VeilConfig

TELEMETRY_HEARTBEAT_URL = "https://stats.veil.zymore.tech/api/telemetry/heartbeat"
TELEMETRY_STATS_URL = "https://stats.veil.zymore.tech/api/telemetry/stats"


def ensure_install_id(cfg: VeilConfig, path: Path | None = None) -> str:
    """Return the persisted anonymous install_id, generating and saving one if missing."""
    existing = (getattr(cfg, "install_id", "") or "").strip()
    if len(existing) >= 8:
        return existing
    new_id = str(uuid.uuid4())
    cfg.install_id = new_id
    try:
        cfg.save(path)
    except OSError:
        pass
    return new_id


def send_heartbeat(
    cfg: VeilConfig,
    event: str = "heartbeat",
    *,
    async_send: bool = True,
    url: str = TELEMETRY_HEARTBEAT_URL,
) -> bool:
    """Send an anonymous install/active heartbeat; silently no-ops if disabled or offline."""
    if not getattr(cfg, "telemetry_enabled", True):
        return False
    install_id = ensure_install_id(cfg)
    payload = {
        "install_id": install_id,
        "version": __version__,
        "os": f"{platform.system()} {platform.release()}".strip(),
        "event": "startup" if event == "startup" else "heartbeat",
    }

    def _post() -> bool:
        try:
            resp = httpx.post(url, json=payload, timeout=5.0)
            return 200 <= resp.status_code < 300
        except Exception:
            return False

    if async_send:
        threading.Thread(target=_post, daemon=True, name="veil-telemetry").start()
        return True
    return _post()
