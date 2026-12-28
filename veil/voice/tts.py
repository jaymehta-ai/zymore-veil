"""Text-to-Speech engine: Clause-chunked low-latency Edge Neural (PyAV in-memory decode) & Kokoro ONNX + SAPI."""

from __future__ import annotations

import asyncio
import concurrent.futures
import ctypes
import io
import os
import queue
import re
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import httpx

from ..config import default_config_dir

KOKORO_MODEL_URL = (
    "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx"
)
KOKORO_VOICES_URL = (
    "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin"
)


@dataclass(frozen=True)
class VoicePreset:
    id: str
    label: str
    edge_voice: str
    edge_rate: str
    edge_pitch: str
    kokoro_voice: str
    kokoro_speed: float


VOICE_PRESETS: dict[str, VoicePreset] = {
    "female": VoicePreset(
        id="female",
        label="Ava — Expressive Natural Female",
        edge_voice="en-US-AvaMultilingualNeural",
        edge_rate="+6%",
        edge_pitch="+0Hz",
        kokoro_voice="af_heart",
        kokoro_speed=1.06,
    ),
    "male": VoicePreset(
        id="male",
        label="Andrew — Expressive Natural Male",
        edge_voice="en-US-AndrewMultilingualNeural",
        edge_rate="+7%",
        edge_pitch="-1Hz",
        kokoro_voice="am_adam",
        kokoro_speed=1.06,
    ),
    "jarvis": VoicePreset(
        id="jarvis",
        label="Jarvis — Warm British AI",
        edge_voice="en-GB-RyanNeural",
        edge_rate="+8%",
        edge_pitch="-3Hz",
        kokoro_voice="bm_george",
        kokoro_speed=1.08,
    ),
}


def clean_speech_text(text: str) -> str:
    """Strip markdown, URLs, file paths, slashes, and code symbols so TTS sounds fluent and natural."""
    cleaned = text or ""
    cleaned = re.sub(r"```[\s\S]*?```", " code snippet ", cleaned)
    cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned)
    # Replace markdown links [Label](url) with just Label
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", cleaned)
    # Strip URLs (http/https/www)
    cleaned = re.sub(r"https?://\S+", "", cleaned)
    cleaned = re.sub(r"\bwww\.\S+", "", cleaned)
    # Strip Windows drive paths like C:\Users\foo\bar.exe -> bar.exe (or drop long path prefixes)
    cleaned = re.sub(
        r"\b[A-Za-z]:\\(?:[^\s\\/:*?\"<>|]+\\)+([^\s\\/:*?\"<>|]+)",
        r"\1",
        cleaned,
    )
    # Strip remaining backslashes, forward slashes, pipes, HTML tags, arrows, and brackets
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    cleaned = cleaned.replace("->", " to ").replace("=>", " ").replace("→", " to ")
    cleaned = re.sub(r"[/\\|{}\[\]<>^~*_#`]+", " ", cleaned)
    # Strip bullet markers at start of lines
    cleaned = re.sub(r"(?:^|\s)[•\-–—]+\s+", " ", cleaned)
    # Clean repeated punctuation and collapse whitespace
    cleaned = re.sub(r"([.!?,:;])\1+", r"\1", cleaned)
    cleaned = re.sub(r"\s+([.!?,:;])", r"\1", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def split_speech_clauses(text: str, min_chars: int = 85, fast_start: bool = False) -> list[str]:
    """Keep short/medium replies in a single call for zero gap; split only long replies (or fast-start first words)."""
    cleaned = (text or "").strip()
    if not cleaned:
        return []
    if fast_start and len(cleaned) > 36:
        # Emit an ultra-fast opening phrase (3-6 words) so audio starts immediately, then stream the rest.
        cut = -1
        for sep in (". ", "! ", "? ", "; ", ", "):
            pos = cleaned.find(sep, 14, 52)
            if pos > 0:
                cut = pos + 1
                break
        if cut < 0 and len(cleaned) > 48:
            cut = cleaned.rfind(" ", 18, 42)
        if cut > 12:
            head = cleaned[:cut].strip()
            tail = cleaned[cut:].strip()
            if head and tail:
                return [head, *split_speech_clauses(tail, min_chars=min_chars, fast_start=False)]
    if min_chars >= 40 and len(cleaned) <= 130:
        return [cleaned]
    parts = re.split(r"(?<=[.!?;])\s+", cleaned)
    clauses: list[str] = []
    buf = ""
    for part in parts:
        p = part.strip()
        if not p:
            continue
        # For the very first clause, allow breaking on a comma only if long so audio starts fast without choppiness.
        if not clauses and len(p) > 64 and ", " in p:
            first, rest = p.split(", ", 1)
            if len(first.strip()) >= 24:
                clauses.append(first.strip())
                p = rest.strip()
        buf = f"{buf} {p}".strip() if buf else p
        if len(buf) >= min_chars:
            clauses.append(buf)
            buf = ""
    if buf:
        if clauses and len(buf) < 20:
            clauses[-1] = f"{clauses[-1]} {buf}".strip()
        else:
            clauses.append(buf)
    return clauses or [cleaned]


def ensure_kokoro_models() -> tuple[Path, Path]:
    """Download Kokoro v1.0 ONNX & voices into %APPDATA%/Veil/models/kokoro if absent."""
    model_dir = default_config_dir() / "models" / "kokoro"
    model_dir.mkdir(parents=True, exist_ok=True)
    model_path = model_dir / "kokoro-v1.0.onnx"
    voices_path = model_dir / "voices-v1.0.bin"

    for url, target in ((KOKORO_VOICES_URL, voices_path), (KOKORO_MODEL_URL, model_path)):
        if target.is_file() and target.stat().st_size > 1024:
            continue
        tmp = target.with_suffix(target.suffix + ".tmp")
        with httpx.Client(timeout=180.0, follow_redirects=True) as client:
            with client.stream("GET", url) as resp:
                resp.raise_for_status()
                with open(tmp, "wb") as f:
                    for chunk in resp.iter_bytes(chunk_size=1024 * 256):
                        f.write(chunk)
        tmp.replace(target)
    return model_path, voices_path


def _decode_mp3_pcm(mp3_bytes: bytes):
    """Decode MP3 bytes purely in memory using PyAV (no temp files or winmm MCI lag)."""
    import av
    import numpy as np

    pcm_parts: list[np.ndarray] = []
    sample_rate = 24000
    with av.open(io.BytesIO(mp3_bytes), format="mp3") as container:
        stream = next((s for s in container.streams if s.type == "audio"), None)
        if stream is None:
            return None, sample_rate
        resampler = av.audio.resampler.AudioResampler(format="flt", layout="mono", rate=stream.rate or 24000)
        sample_rate = stream.rate or 24000
        for frame in container.decode(stream):
            for out in resampler.resample(frame):
                arr = out.to_ndarray().reshape(-1).astype(np.float32)
                if arr.size:
                    pcm_parts.append(arr)
    if not pcm_parts:
        return None, sample_rate
    return np.concatenate(pcm_parts), sample_rate


def _trim_pcm_silence(samples, sample_rate: int, threshold: float = 0.006, keep_ms: int = 14):
    """Strip leading and trailing MP3/neural dead air so consecutive sentences flow like human speech."""
    import numpy as np

    if samples is None or len(samples) == 0:
        return samples
    active = np.flatnonzero(np.abs(samples) >= float(threshold))
    if active.size == 0:
        return samples
    pad = max(0, int((sample_rate or 24000) * keep_ms / 1000.0))
    start = max(0, int(active[0]) - pad)
    end = min(len(samples), int(active[-1]) + pad + 1)
    return samples[start:end]


def synthesize_soft_breath(sample_rate: int = 24000, duration_ms: int = 92, peak: float = 0.022):
    """Synthesize a soft, natural vocal-tract inhale breath (~115ms total) between sentences."""
    import numpy as np

    sr = max(8000, int(sample_rate or 24000))
    n_breath = max(240, int(sr * duration_ms / 1000.0))
    n_pre = int(sr * 0.012)
    n_post = int(sr * 0.014)
    rng = np.random.default_rng()
    raw = rng.normal(0.0, 1.0, size=n_breath).astype(np.float32)
    # Soft bandpass shaping (warm inhale air without low rumble or harsh hiss)
    k_lp = np.ones(11, dtype=np.float32) / 11.0
    k_hp = np.ones(45, dtype=np.float32) / 45.0
    low_passed = np.convolve(np.convolve(raw, k_lp, mode="same"), k_lp, mode="same")
    rumble = np.convolve(low_passed, k_hp, mode="same")
    shaped = low_passed - 0.82 * rumble
    # Asymmetric human inhale envelope (gentle rise, soft taper)
    t = np.linspace(0.0, 1.0, num=n_breath, dtype=np.float32)
    env = np.maximum(0.0, np.sin(np.pi * np.power(t, 0.78)).astype(np.float32)) ** 1.45
    breath = shaped * env
    mx = float(np.max(np.abs(breath))) or 1.0
    breath = (breath / mx) * float(peak)
    return np.concatenate(
        [
            np.zeros(n_pre, dtype=np.float32),
            breath.astype(np.float32),
            np.zeros(n_post, dtype=np.float32),
        ]
    )


def resolve_output_device_index(device_name: str | None) -> int | None:
    """Resolve a configured playback device name (e.g., paired headphones) to a sounddevice index."""
    clean = (device_name or "").strip()
    if not clean or clean.lower() == "auto":
        return None
    try:
        import sounddevice as sd

        all_devs = sd.query_devices()
        low = clean.lower()
        best_idx: int | None = None
        best_wasapi = False
        for idx, dev in enumerate(all_devs):
            if int(dev.get("max_output_channels") or 0) <= 0:
                continue
            name = str(dev.get("name") or "").strip()
            if not name:
                continue
            if name == clean or low in name.lower():
                try:
                    ha_name = str(sd.query_hostapis(dev["hostapi"]).get("name") or "").lower()
                except Exception:
                    ha_name = ""
                is_wasapi = "wasapi" in ha_name
                if best_idx is None or (is_wasapi and not best_wasapi):
                    best_idx = idx
                    best_wasapi = is_wasapi
        return best_idx
    except Exception:
        return None


class TextToSpeech:
    """Non-blocking clause-streaming TTS with Female/Male/Jarvis presets and race-free barge-in."""

    def __init__(
        self,
        enabled: bool = True,
        engine: str = "edge",
        preset: str = "jarvis",
        voice: str = "en-GB-OliverNeural",
        kokoro_voice: str = "bm_george",
        rate: int = 1,
        natural_breathing: bool = True,
        stream_live: bool = True,
        elevenlabs_api_key: str = "",
        elevenlabs_voice_id: str = "JBFqnCBsd6RMkjVDRZzb",
        openai_api_key: str = "",
        output_device: str = "auto",
        on_speaking_change: Callable[[bool, str], None] | None = None,
    ) -> None:
        self.enabled = enabled
        self.engine = engine
        self.preset = preset
        self.voice = voice
        self.kokoro_voice = kokoro_voice
        self.rate = rate
        self.natural_breathing = bool(natural_breathing)
        self.stream_live = bool(stream_live)
        self.elevenlabs_api_key = elevenlabs_api_key or os.environ.get("ELEVENLABS_API_KEY", "").strip()
        self.elevenlabs_voice_id = elevenlabs_voice_id or "JBFqnCBsd6RMkjVDRZzb"
        self.openai_api_key = openai_api_key or os.environ.get("OPENAI_API_KEY", "").strip()
        self.output_device = (output_device or "auto").strip() or "auto"
        self.on_speaking_change = on_speaking_change
        self._queue: queue.Queue[tuple[int, str] | None] = queue.Queue()
        self._cancel_event = threading.Event()
        self._utterance_lock = threading.Lock()
        self._utterance_seq = 0
        self._active_seq = 0
        self._sapi_voice = None
        self._kokoro = None
        self._chatterbox = None
        self._worker = threading.Thread(target=self._run_worker, daemon=True)
        self._worker.start()

    def configure(
        self,
        enabled: bool,
        engine: str,
        preset: str = "jarvis",
        voice: str = "en-GB-RyanNeural",
        kokoro_voice: str = "bm_george",
        rate: int = 1,
        natural_breathing: bool | None = None,
        stream_live: bool | None = None,
        elevenlabs_api_key: str | None = None,
        elevenlabs_voice_id: str | None = None,
        openai_api_key: str | None = None,
        output_device: str | None = None,
    ) -> None:
        self.enabled = enabled
        self.engine = engine
        self.preset = preset
        self.voice = voice
        self.kokoro_voice = kokoro_voice
        self.rate = rate
        if natural_breathing is not None:
            self.natural_breathing = bool(natural_breathing)
        if stream_live is not None:
            self.stream_live = bool(stream_live)
        if elevenlabs_api_key is not None:
            self.elevenlabs_api_key = elevenlabs_api_key or os.environ.get("ELEVENLABS_API_KEY", "").strip()
        if elevenlabs_voice_id is not None:
            self.elevenlabs_voice_id = elevenlabs_voice_id or "JBFqnCBsd6RMkjVDRZzb"
        if openai_api_key is not None:
            self.openai_api_key = openai_api_key or os.environ.get("OPENAI_API_KEY", "").strip()
        if output_device is not None:
            self.output_device = (output_device or "auto").strip() or "auto"
        if not enabled or engine == "off":
            self.stop()

    def _resolved_edge_params(self) -> tuple[str, str, str]:
        p = VOICE_PRESETS.get(self.preset)
        if p and self.preset != "custom":
            return p.edge_voice, p.edge_rate, p.edge_pitch
        return self.voice or "en-GB-OliverNeural", "+4%", "+0Hz"

    def _resolved_kokoro_params(self) -> tuple[str, float]:
        p = VOICE_PRESETS.get(self.preset)
        if p and self.preset != "custom":
            return p.kokoro_voice, p.kokoro_speed
        return self.kokoro_voice or "bm_george", 1.0

    def speak(self, text: str) -> None:
        if not self.enabled or self.engine == "off":
            return
        spoken = clean_speech_text(text)
        if not spoken:
            return
        self.stop(notify=False)
        with self._utterance_lock:
            self._utterance_seq += 1
            seq = self._utterance_seq
            self._active_seq = seq
            self._cancel_event.clear()
        self._queue.put((seq, spoken))

    def speak_stream(self, text_chunks) -> None:
        """Speak an iterable of streaming text chunks phrase-by-phrase without waiting for completion."""
        if not self.enabled or self.engine == "off":
            return
        self.stop(notify=False)
        with self._utterance_lock:
            self._utterance_seq += 1
            seq = self._utterance_seq
            self._active_seq = seq
            self._cancel_event.clear()

        def _feed() -> None:
            buf = ""
            for raw in text_chunks:
                if self._is_stale(seq):
                    return
                buf += str(raw or "")
                # Flush at the first clause boundary, or after a short opening
                # phrase so synthesis can begin while the model is still replying.
                if any(p in buf for p in (". ", "! ", "? ", "; ", "\n")) or (len(buf) >= 24 and " " in buf):
                    cut = max(buf.rfind(". "), buf.rfind("! "), buf.rfind("? "), buf.rfind("; "), buf.rfind("\n"))
                    if cut > 0:
                        emit, buf = buf[: cut + 1], buf[cut + 1 :]
                    else:
                        sp = buf.rfind(" ")
                        emit, buf = (buf[:sp], buf[sp + 1 :]) if sp > 12 else (buf, "")
                    cleaned = clean_speech_text(emit)
                    if cleaned and not self._is_stale(seq):
                        self._queue.put((seq, cleaned))
            tail = clean_speech_text(buf)
            if tail and not self._is_stale(seq):
                self._queue.put((seq, tail))

        threading.Thread(target=_feed, daemon=True).start()

    def stop(self, notify: bool = True) -> None:
        with self._utterance_lock:
            self._utterance_seq += 1
            self._cancel_event.set()
        while not self._queue.empty():
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break
        if self._sapi_voice is not None:
            try:
                self._sapi_voice.Speak("", 3)
            except Exception:
                pass
        try:
            winmm = getattr(ctypes, "windll", None)
            if winmm is not None:
                winmm.winmm.mciSendStringW("stop veil_tts_mp3", None, 0, None)
                winmm.winmm.mciSendStringW("close veil_tts_mp3", None, 0, None)
        except Exception:
            pass
        try:
            # Abort any active streaming OutputStream immediately for instant barge-in.
            active_stream = getattr(self, "_active_stream", None)
            if active_stream is not None:
                try:
                    active_stream.abort()
                except Exception:
                    pass
            import sounddevice as sd

            sd.stop()
        except Exception:
            pass
        if notify and self.on_speaking_change:
            self.on_speaking_change(False, "")

    def shutdown(self) -> None:
        self.stop()
        self._queue.put(None)

    def _is_stale(self, seq: int) -> bool:
        return self._cancel_event.is_set() or seq != self._utterance_seq

    def _play_pcm(self, samples, sample_rate: int, seq: int) -> None:
        import sounddevice as sd

        if self._is_stale(seq) or samples is None or len(samples) == 0:
            return
        dev_idx = resolve_output_device_index(self.output_device)
        sd.play(samples, samplerate=sample_rate, device=dev_idx, blocking=False)
        while not self._is_stale(seq):
            stream = sd.get_stream()
            if stream is None or not stream.active:
                break
            sd.sleep(10)
        if self._is_stale(seq):
            sd.stop()

    def _stream_pcm_chunks(self, chunks_iter, sample_rate: int, seq: int) -> bool:
        """Write float32 mono PCM chunks into one persistent OutputStream as they arrive."""
        import numpy as np
        import sounddevice as sd

        played_any = False
        sr = max(8000, int(sample_rate or 24000))
        dev_idx = resolve_output_device_index(self.output_device)
        with sd.OutputStream(samplerate=sr, channels=1, dtype="float32", device=dev_idx) as stream:
            self._active_stream = stream
            try:
                for chunk in chunks_iter:
                    if self._is_stale(seq):
                        return True
                    if chunk is None or len(chunk) == 0:
                        continue
                    arr = np.asarray(chunk, dtype=np.float32).reshape(-1, 1)
                    try:
                        stream.write(arr)
                    except Exception:
                        if self._is_stale(seq):
                            return True
                        raise
                    played_any = True
            finally:
                self._active_stream = None
        return played_any

    def _run_worker(self) -> None:
        try:
            import comtypes
            import comtypes.client

            comtypes.CoInitialize()
            try:
                self._sapi_voice = comtypes.client.CreateObject("SAPI.SpVoice")
            except Exception:
                self._sapi_voice = None
        except Exception:
            self._sapi_voice = None

        while True:
            item = self._queue.get()
            if item is None:
                break
            seq, text = item
            if self._is_stale(seq):
                continue

            if self.on_speaking_change:
                self.on_speaking_change(True, text)
            try:
                if self.engine == "elevenlabs":
                    if not self._speak_elevenlabs(text, seq):
                        if not self._speak_edge_with_fallback(text, seq):
                            self._speak_sapi(text, seq)
                elif self.engine == "openai":
                    if not self._speak_openai(text, seq):
                        if not self._speak_edge_with_fallback(text, seq):
                            self._speak_sapi(text, seq)
                elif self.engine == "supertonic3":
                    if not self._speak_supertonic3(text, seq):
                        if not self._speak_kokoro(text, seq):
                            if not self._speak_edge_with_fallback(text, seq):
                                self._speak_sapi(text, seq)
                elif self.engine == "zonos3":
                    if not self._speak_zonos3(text, seq):
                        if not self._speak_kokoro(text, seq):
                            if not self._speak_edge_with_fallback(text, seq):
                                self._speak_sapi(text, seq)
                elif self.engine == "chatterbox":
                    if not self._speak_chatterbox(text, seq):
                        if not self._speak_edge_with_fallback(text, seq):
                            self._speak_sapi(text, seq)
                elif self.engine == "kokoro":
                    if not self._speak_kokoro(text, seq):
                        self._speak_sapi(text, seq)
                elif self.engine == "edge":
                    if not self._speak_edge_with_fallback(text, seq):
                        if not self._speak_kokoro(text, seq):
                            self._speak_sapi(text, seq)
                elif self.engine == "fast":
                    self._speak_sapi(text, seq, fast=True)
                else:
                    self._speak_sapi(text, seq)
            finally:
                # Only clear UI speaking state when no more streamed clauses for this utterance remain queued.
                has_more_same_seq = False
                try:
                    with self._queue.mutex:
                        has_more_same_seq = any(isinstance(q, tuple) and q[0] == seq for q in self._queue.queue)
                except Exception:
                    pass
                if seq == self._utterance_seq and not has_more_same_seq and self.on_speaking_change:
                    self.on_speaking_change(False, "")

    def _speak_elevenlabs(self, text: str, seq: int) -> bool:
        """Ultra-natural ElevenLabs Flash v2.5 speech with raw PCM streaming (~75ms TTFB)."""
        key = self.elevenlabs_api_key or os.environ.get("ELEVENLABS_API_KEY", "").strip()
        if not key or self._is_stale(seq):
            return False
        voice_id = (self.elevenlabs_voice_id or "JBFqnCBsd6RMkjVDRZzb").strip()
        url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}/stream?output_format=pcm_24000"
        payload = {
            "text": text,
            "model_id": "eleven_flash_v2_5",
            "voice_settings": {
                "stability": 0.42,
                "similarity_boost": 0.80,
                "style": 0.35,
                "use_speaker_boost": True,
            },
        }
        try:
            import numpy as np

            def _iter_pcm():
                rem = b""
                with httpx.Client(timeout=20.0) as client:
                    with client.stream(
                        "POST",
                        url,
                        headers={"xi-api-key": key, "Content-Type": "application/json"},
                        json=payload,
                    ) as resp:
                        if resp.status_code != 200:
                            return
                        for raw in resp.iter_bytes(chunk_size=4096):
                            if self._is_stale(seq):
                                return
                            buf = rem + raw
                            even = len(buf) - (len(buf) % 2)
                            rem = buf[even:]
                            if even > 0:
                                yield np.frombuffer(buf[:even], dtype=np.int16).astype(np.float32) / 32768.0

            return self._stream_pcm_chunks(_iter_pcm(), 24000, seq)
        except Exception:
            return False

    def _speak_openai(self, text: str, seq: int) -> bool:
        """OpenAI gpt-4o-mini-tts live PCM streaming."""
        key = self.openai_api_key or os.environ.get("OPENAI_API_KEY", "").strip()
        if not key or self._is_stale(seq):
            return False
        voice_map = {"female": "coral", "male": "ash", "jarvis": "onyx"}
        oa_voice = voice_map.get(self.preset, "onyx")
        try:
            import numpy as np

            def _iter_pcm():
                rem = b""
                with httpx.Client(timeout=20.0) as client:
                    with client.stream(
                        "POST",
                        "https://api.openai.com/v1/audio/speech",
                        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                        json={
                            "model": "gpt-4o-mini-tts",
                            "voice": oa_voice,
                            "input": text,
                            "response_format": "pcm",
                            "speed": 1.05,
                        },
                    ) as resp:
                        if resp.status_code != 200:
                            return
                        for raw in resp.iter_bytes(chunk_size=4096):
                            if self._is_stale(seq):
                                return
                            buf = rem + raw
                            even = len(buf) - (len(buf) % 2)
                            rem = buf[even:]
                            if even > 0:
                                yield np.frombuffer(buf[:even], dtype=np.int16).astype(np.float32) / 32768.0

            return self._stream_pcm_chunks(_iter_pcm(), 24000, seq)
        except Exception:
            return False

    def _speak_chatterbox(self, text: str, seq: int) -> bool:
        """Optional local GPU Chatterbox TTS (expressive human breaths & emotion, zero API cost)."""
        try:
            import numpy as np
            from chatterbox.tts import ChatterboxTTS

            if self._chatterbox is None:
                import torch

                device = "cuda" if torch.cuda.is_available() else "cpu"
                self._chatterbox = ChatterboxTTS.from_pretrained(device=device)
            if self._is_stale(seq):
                return True
            wav = self._chatterbox.generate(text, exaggeration=0.45, cfg_weight=0.5)
            arr = wav.squeeze().detach().cpu().numpy().astype(np.float32)
            self._play_pcm(arr, int(self._chatterbox.sr), seq)
            return True
        except Exception:
            return False

    def _speak_supertonic3(self, text: str, seq: int) -> bool:
        """Tier 1 CPU-only sherpa-onnx Supertonic 3 int8 streaming TTS (~145 MB, zero GPU contention)."""
        try:
            import sherpa_onnx  # type: ignore

            from .model_pack import local_models_dir

            model_dir = local_models_dir() / "sherpa-onnx-supertonic-3-tts-int8"
            if not model_dir.is_dir():
                return False
            tts = getattr(self, "_supertonic_tts", None)
            if tts is None and hasattr(sherpa_onnx, "OfflineTts"):
                onnx_file = next(model_dir.glob("*.onnx"), None)
                tokens_file = model_dir / "tokens.txt"
                if not onnx_file or not tokens_file.is_file():
                    return False
                cfg = sherpa_onnx.OfflineTtsConfig(
                    model=sherpa_onnx.OfflineTtsModelConfig(
                        vits=sherpa_onnx.OfflineTtsVitsModelConfig(
                            model=str(onnx_file),
                            tokens=str(tokens_file),
                            data_dir=str(model_dir / "espeak-ng-data") if (model_dir / "espeak-ng-data").is_dir() else "",
                        ),
                        num_threads=4,
                        provider="cpu",
                    )
                )
                tts = sherpa_onnx.OfflineTts(cfg)
                self._supertonic_tts = tts
            if tts is None:
                return False
            clauses = split_speech_clauses(text, fast_start=self.stream_live)
            if not clauses:
                return True
            sr = int(getattr(tts, "sample_rate", 24000) or 24000)

            def _iter():
                for clause in clauses:
                    if self._is_stale(seq):
                        return
                    audio = tts.generate(clause, sid=0, speed=1.06)
                    samples = getattr(audio, "samples", None)
                    if samples is not None and len(samples) > 0:
                        yield _trim_pcm_silence(samples, sr, keep_ms=12)

            return self._stream_pcm_chunks(_iter(), sr, seq)
        except Exception:
            return False

    def _speak_zonos3(self, text: str, seq: int) -> bool:
        """Tier 2 Studio Voice ZONOS3-Mini GGUF hook (44.1kHz, Apache-2.0 weights); falls back cleanly if not installed."""
        try:
            from .model_pack import local_models_dir

            model_dir = local_models_dir() / "zonos3-mini-gguf"
            if not (model_dir / "backbone-ptq.gguf").is_file():
                return False
            return False  # Ready for ZONOS3-Mini GGUF runtime binding when installed
        except Exception:
            return False

    def _speak_kokoro(self, text: str, seq: int) -> bool:
        try:
            from kokoro_onnx import Kokoro

            if self._kokoro is None:
                model_path, voices_path = ensure_kokoro_models()
                self._kokoro = Kokoro(str(model_path), str(voices_path))

            k_voice, k_speed = self._resolved_kokoro_params()
            lang = "en-gb" if k_voice.startswith("b") else "en-us"
            clauses = split_speech_clauses(text, fast_start=self.stream_live)
            if not clauses:
                return True

            # Synthesize next micro-clause in parallel while streaming current PCM continuously.
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                def _synth(c: str):
                    samples, sr = self._kokoro.create(c, voice=k_voice, speed=k_speed, lang=lang)
                    return _trim_pcm_silence(samples, sr, keep_ms=14), int(sr or 24000)

                pending = pool.submit(_synth, clauses[0])
                first_samples, sr = pending.result()
                if self._is_stale(seq):
                    return True

                def _iter_kokoro():
                    nonlocal pending
                    for idx in range(len(clauses)):
                        if self._is_stale(seq):
                            return
                        samples, cur_sr = (first_samples, sr) if idx == 0 else pending.result()
                        if idx + 1 < len(clauses) and not self._is_stale(seq):
                            pending = pool.submit(_synth, clauses[idx + 1])
                        if idx > 0 and self.natural_breathing:
                            yield synthesize_soft_breath(cur_sr)
                        if samples is not None and len(samples) > 0:
                            yield samples

                return self._stream_pcm_chunks(_iter_kokoro(), sr, seq)
        except Exception:
            return False

    def _speak_sapi(self, text: str, seq: int, fast: bool = False) -> None:
        if self._sapi_voice is None or self._is_stale(seq):
            return
        try:
            target_rate = max(3, int(self.rate) + 2) if fast else int(self.rate)
            self._sapi_voice.Rate = max(-10, min(10, target_rate))
            voices = self._sapi_voice.GetVoices()
            want_female = self.preset == "female"
            want_male = self.preset in {"male", "jarvis"}
            for i in range(voices.Count):
                v = voices.Item(i)
                desc = v.GetDescription().lower()
                if self.voice and self.voice.lower() in desc:
                    self._sapi_voice.Voice = v
                    break
                if want_female and ("zira" in desc or "hazel" in desc or "susan" in desc):
                    self._sapi_voice.Voice = v
                    break
                if want_male and ("george" in desc or "david" in desc or "mark" in desc):
                    self._sapi_voice.Voice = v
                    break
            self._sapi_voice.Speak(text, 1)
            while not self._is_stale(seq):
                if self._sapi_voice.WaitUntilDone(60):
                    break
            if self._is_stale(seq):
                self._sapi_voice.Speak("", 3)
        except Exception:
            pass

    def _fetch_edge_mp3(self, clause: str, voice: str, rate: str, pitch: str, seq: int) -> bytes:
        import edge_tts

        async def _fetch() -> bytes:
            comm = edge_tts.Communicate(clause, voice, rate=rate, pitch=pitch)
            chunks: list[bytes] = []
            async for msg in comm.stream():
                if self._is_stale(seq):
                    return b""
                if msg.get("type") == "audio":
                    chunks.append(msg["data"])
            return b"".join(chunks)

        return asyncio.run(_fetch())

    def _fetch_and_decode_edge(self, clause: str, voice: str, rate: str, pitch: str, seq: int):
        mp3_bytes = self._fetch_edge_mp3(clause, voice, rate, pitch, seq)
        if not mp3_bytes or self._is_stale(seq):
            return b"", None, 24000
        try:
            pcm, sr = _decode_mp3_pcm(mp3_bytes)
            if pcm is not None and len(pcm) > 0:
                pcm = _trim_pcm_silence(pcm, sr, keep_ms=14)
            return mp3_bytes, pcm, sr
        except Exception:
            return mp3_bytes, None, 24000

    def _stream_edge_live(self, text: str, voice: str, rate: str, pitch: str, seq: int) -> bool:
        """Stream Edge Neural MP3 chunks and decode+play each incoming frame live with zero sentence wait."""
        import av
        import edge_tts
        import numpy as np
        import sounddevice as sd

        pcm_q: queue.Queue[np.ndarray | None] = queue.Queue(maxsize=48)
        err_box: list[BaseException] = []

        def _put_safe(item: np.ndarray | None) -> bool:
            """Enqueue PCM without deadlocking if the consumer exited early on barge-in."""
            while not self._is_stale(seq):
                try:
                    pcm_q.put(item, timeout=0.15)
                    return True
                except queue.Full:
                    continue
            return False

        def _producer() -> None:
            codec = av.CodecContext.create("mp3", "r")
            resampler = av.audio.resampler.AudioResampler(format="flt", layout="mono", rate=24000)
            trimmed_head = False

            async def _run() -> None:
                nonlocal trimmed_head
                comm = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch)
                async for msg in comm.stream():
                    if self._is_stale(seq):
                        return
                    if msg.get("type") != "audio":
                        continue
                    for pkt in codec.parse(msg["data"]):
                        for frame in codec.decode(pkt):
                            for out in resampler.resample(frame):
                                arr = out.to_ndarray().reshape(-1).astype(np.float32)
                                if not arr.size:
                                    continue
                                if not trimmed_head:
                                    nz = np.flatnonzero(np.abs(arr) >= 0.004)
                                    if nz.size == 0:
                                        continue
                                    arr = arr[max(0, int(nz[0]) - 240) :]
                                    trimmed_head = True
                                if not _put_safe(arr):
                                    return
                # Flush remaining decoder frames
                for frame in codec.decode(None):
                    for out in resampler.resample(frame):
                        arr = out.to_ndarray().reshape(-1).astype(np.float32)
                        if arr.size and not _put_safe(arr):
                            return

            try:
                asyncio.run(_run())
            except BaseException as exc:
                err_box.append(exc)
            finally:
                try:
                    pcm_q.put(None, timeout=0.1)
                except queue.Full:
                    pass

        prod = threading.Thread(target=_producer, daemon=True)
        prod.start()
        played_any = False
        dev_idx = resolve_output_device_index(self.output_device)
        with sd.OutputStream(samplerate=24000, channels=1, dtype="float32", device=dev_idx) as stream:
            self._active_stream = stream
            try:
                while not self._is_stale(seq):
                    try:
                        chunk = pcm_q.get(timeout=0.015)
                    except queue.Empty:
                        continue
                    if chunk is None:
                        break
                    try:
                        stream.write(chunk.reshape(-1, 1))
                    except Exception:
                        if self._is_stale(seq):
                            return True
                        raise
                    played_any = True
            finally:
                self._active_stream = None
        if self._is_stale(seq):
            return True
        return played_any and not err_box

    def _speak_edge_with_fallback(self, text: str, seq: int) -> bool:
        try:
            voice, rate, pitch = self._resolved_edge_params()
            clauses = split_speech_clauses(text, min_chars=60 if self.natural_breathing else 85, fast_start=True)
            if not clauses:
                return True
            # When streaming a single short sentence (or breathing disabled), stream directly with zero wait.
            if self.stream_live and (not self.natural_breathing or len(clauses) == 1):
                if self._stream_edge_live(text, voice, rate, pitch, seq):
                    return True

            # Prefetch & decode the next clause in parallel while the current clause plays,
            # inserting a soft natural inhale breath between clauses when natural_breathing is enabled.
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                pending = pool.submit(self._fetch_and_decode_edge, clauses[0], voice, rate, pitch, seq)
                for idx in range(len(clauses)):
                    if self._is_stale(seq):
                        return True
                    mp3_bytes, pcm, sr = pending.result()
                    if idx + 1 < len(clauses) and not self._is_stale(seq):
                        pending = pool.submit(self._fetch_and_decode_edge, clauses[idx + 1], voice, rate, pitch, seq)
                    if not mp3_bytes or self._is_stale(seq):
                        return False

                    if pcm is not None and len(pcm) > 0:
                        if idx > 0 and self.natural_breathing:
                            import numpy as np

                            breath = synthesize_soft_breath(sr)
                            pcm = np.concatenate([breath, pcm])
                        self._play_pcm(pcm, sr, seq)
                    elif not self._play_mp3_mci(mp3_bytes, seq):
                        return False
            return True
        except Exception:
            return False

    def _play_mp3_mci(self, mp3_bytes: bytes, seq: int) -> bool:
        tmp_path: str | None = None
        alias = "veil_tts_mp3"
        try:
            fd, tmp_path = tempfile.mkstemp(prefix="veil_tts_", suffix=".mp3")
            with os.fdopen(fd, "wb") as f:
                f.write(mp3_bytes)
            winmm = ctypes.windll.winmm
            winmm.mciSendStringW(f"close {alias}", None, 0, None)
            err = winmm.mciSendStringW(f'open "{tmp_path}" type mpegvideo alias {alias}', None, 0, None)
            if err != 0:
                return False
            winmm.mciSendStringW(f"play {alias}", None, 0, None)
            buf = ctypes.create_unicode_buffer(64)
            while not self._is_stale(seq):
                winmm.mciSendStringW(f"status {alias} mode", buf, 64, None)
                if buf.value.strip().lower() != "playing":
                    break
                time.sleep(0.04)
            winmm.mciSendStringW(f"stop {alias}", None, 0, None)
            winmm.mciSendStringW(f"close {alias}", None, 0, None)
            return True
        except Exception:
            return False
        finally:
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass
