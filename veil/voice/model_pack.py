"""Local sherpa-onnx two-tier voice model manifest, SHA-256 verification, and storage paths."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any


def local_models_dir() -> Path:
    """Return %LOCALAPPDATA%\\Veil\\models (or ~/.local/share/Veil/models) to avoid roaming profile bloat."""
    local_app = os.environ.get("LOCALAPPDATA")
    base = Path(local_app) if local_app else (Path.home() / ".local" / "share")
    return base / "Veil" / "models"


def load_voice_manifest() -> dict[str, Any]:
    path = Path(__file__).with_name("models.json")
    return json.loads(path.read_text(encoding="utf-8"))


def verify_file_sha256(path: Path, expected_sha256: str) -> bool:
    if not expected_sha256:
        return path.is_file()
    if not path.is_file():
        return False
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 256), b""):
            h.update(chunk)
    return h.hexdigest().lower() == expected_sha256.strip().lower()


def tier_install_status(models_root: Path | None = None) -> dict[str, Any]:
    """Inspect which Tier 1 / Tier 2 components are present under %LOCALAPPDATA%\\Veil\\models."""
    root = models_root or local_models_dir()
    manifest = load_voice_manifest()
    out: dict[str, Any] = {"models_root": str(root), "tiers": {}}
    for tier_key, tier_info in (manifest.get("tiers") or {}).items():
        comps = []
        installed_count = 0
        for comp in tier_info.get("components") or []:
            rel = comp.get("dir") or comp.get("file") or ""
            target = root / rel if rel else root
            files = comp.get("files") or []
            if files and target.is_dir():
                present = all((target / fn).is_file() for fn in files)
            else:
                present = target.exists()
            if present:
                installed_count += 1
            comps.append({"id": comp.get("id"), "name": comp.get("name"), "present": present, "license": comp.get("license", "")})
        out["tiers"][tier_key] = {
            "label": tier_info.get("label", tier_key),
            "installed": installed_count == len(comps) and len(comps) > 0,
            "installed_count": installed_count,
            "total_count": len(comps),
            "components": comps,
        }
    return out


VOICE_PROFILES: dict[str, dict[str, Any]] = {
    "lightweight": {
        "id": "lightweight",
        "label": "Veil Lightweight (~140 MB models · CPU, Zero VRAM)",
        "stt_engine": "faster-whisper",
        "whisper_model": "base.en",
        "whisper_device": "cpu",
        "tts_engine": "edge",
        "tts_stream_live": True,
        "download_mb": 140,
    },
    "normal": {
        "id": "normal",
        "label": "Veil Normal (RTX 3050 6GB · large-v3-turbo + Kokoro v1.0 · ~1.15 GB)",
        "stt_engine": "faster-whisper",
        "whisper_model": "large-v3-turbo",
        "whisper_device": "auto",
        "tts_engine": "kokoro",
        "tts_stream_live": True,
        "download_mb": 1150,
    },
}


def install_voice_profile(profile_id: str, progress_cb=None) -> dict[str, Any]:
    """Download and return config settings for Veil Lightweight or Veil Normal (<2 GB total)."""
    pid = (profile_id or "lightweight").strip().lower()
    if pid not in VOICE_PROFILES:
        pid = "lightweight"
    spec = dict(VOICE_PROFILES[pid])
    if pid == "normal":
        if progress_cb:
            progress_cb("Downloading Whisper large-v3-turbo (~810 MB)…")
        from faster_whisper.utils import download_model

        download_model("large-v3-turbo")
        if progress_cb:
            progress_cb("Downloading Kokoro v1.0 neural voice (~337 MB)…")
        from .tts import ensure_kokoro_models

        ensure_kokoro_models()
        if progress_cb:
            progress_cb("Veil Normal ready (large-v3-turbo + Kokoro v1.0).")
    else:
        if progress_cb:
            progress_cb("Veil Lightweight active (base.en CPU + Edge live streaming).")
    return spec
