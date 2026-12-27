"""Local sherpa-onnx two-tier voice model manifest, SHA-256 verification, and storage paths."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from ..win32.subprocess_util import no_window_kwargs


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
        "label": "Veil Lightweight (~140 MB · faster-whisper base.en + Edge)",
        "stt_engine": "faster-whisper",
        "whisper_model": "base.en",
        "whisper_device": "cpu",
        "tts_engine": "edge",
        "tts_stream_live": True,
        "download_mb": 140,
    },
    "parakeet": {
        "id": "parakeet",
        "label": "NVIDIA Parakeet TDT 0.6B (~650 MB · sherpa-onnx + Edge/Kokoro)",
        "stt_engine": "sherpa-parakeet",
        "whisper_model": "base.en",
        "whisper_device": "cpu",
        "tts_engine": "edge",
        "tts_stream_live": True,
        "download_mb": 650,
    },
    "normal": {
        "id": "normal",
        "label": "Veil Normal (~1.15 GB · large-v3-turbo + Kokoro v1.0)",
        "stt_engine": "faster-whisper",
        "whisper_model": "large-v3-turbo",
        "whisper_device": "auto",
        "tts_engine": "kokoro",
        "tts_stream_live": True,
        "download_mb": 1150,
    },
}


def local_voice_install_status(models_root: Path | None = None) -> dict[str, dict[str, Any]]:
    """Return install status for each one-click local voice profile."""
    root = models_root or local_models_dir()
    has_fw = importlib.util.find_spec("faster_whisper") is not None
    has_sherpa = importlib.util.find_spec("sherpa_onnx") is not None
    parakeet_dir = root / "sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8"
    parakeet_ready = has_sherpa and parakeet_dir.is_dir() and (parakeet_dir / "tokens.txt").is_file()

    try:
        from .stt import list_cached_whisper_models

        cached_whisper = set(list_cached_whisper_models())
    except Exception:
        cached_whisper = set()

    from ..config import default_config_dir

    kokoro_dir = default_config_dir() / "models" / "kokoro"
    kokoro_ready = (kokoro_dir / "kokoro-v1.0.onnx").is_file() and (kokoro_dir / "voices-v1.0.bin").is_file()

    return {
        "lightweight": {
            **VOICE_PROFILES["lightweight"],
            "installed": has_fw and any("base" in m for m in cached_whisper),
        },
        "parakeet": {
            **VOICE_PROFILES["parakeet"],
            "installed": parakeet_ready,
        },
        "normal": {
            **VOICE_PROFILES["normal"],
            "installed": has_fw and ("large-v3-turbo" in cached_whisper) and kokoro_ready,
        },
    }


def _pip_install(pkg: str, progress_cb=None) -> None:
    if progress_cb:
        progress_cb(f"Installing {pkg}…")
    proc = subprocess.run(
        [sys.executable, "-m", "pip", "install", pkg],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
        **no_window_kwargs(),
    )
    if proc.returncode != 0:
        raise RuntimeError(f"pip install {pkg} failed: {(proc.stderr or proc.stdout or '')[:240]}")


def install_voice_profile(profile_id: str, progress_cb=None) -> dict[str, Any]:
    """Download and return config settings for Veil Lightweight, Parakeet, or Veil Normal."""
    pid = (profile_id or "lightweight").strip().lower()
    if pid not in VOICE_PROFILES:
        pid = "lightweight"
    spec = dict(VOICE_PROFILES[pid])
    if pid == "parakeet":
        if importlib.util.find_spec("sherpa_onnx") is None:
            _pip_install("sherpa-onnx", progress_cb=progress_cb)
        if progress_cb:
            progress_cb("Downloading NVIDIA Parakeet TDT 0.6B v2 (~650 MB)…")
        from huggingface_hub import snapshot_download

        target_dir = local_models_dir() / "sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8"
        target_dir.mkdir(parents=True, exist_ok=True)
        snapshot_download(
            repo_id="csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8",
            local_dir=str(target_dir),
        )
        if progress_cb:
            progress_cb("NVIDIA Parakeet TDT 0.6B ready.")
    elif pid == "normal":
        if importlib.util.find_spec("kokoro_onnx") is None:
            _pip_install("kokoro-onnx", progress_cb=progress_cb)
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
            progress_cb("Downloading Whisper base.en (~140 MB)…")
        from faster_whisper.utils import download_model

        download_model("base.en")
        if progress_cb:
            progress_cb("Veil Lightweight ready (base.en CPU + Edge live streaming).")
    return spec
