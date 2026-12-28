"""Speech-to-Text engine: local faster-whisper (thread-safe + CUDA) and pooled cloud STT."""

from __future__ import annotations

import base64
import io
import os
import sys
import threading
import wave
from pathlib import Path
from typing import Any

import httpx
import numpy as np

from ..resources import resource_roots

_CUDA_DLL_HANDLES: list[Any] = []
_CUDA_DIRS_ADDED = False


def register_cuda_dlls() -> None:
    """Register NVIDIA CUDA 12 DLL directories across venv and frozen PyInstaller bundles on Windows."""
    global _CUDA_DIRS_ADDED
    if _CUDA_DIRS_ADDED or sys.platform != "win32":
        return
    _CUDA_DIRS_ADDED = True

    candidate_roots: list[Path] = [
        Path(sys.prefix) / "Lib" / "site-packages" / "nvidia",
        *[r / "nvidia" for r in resource_roots()],
    ]
    extra_paths: list[str] = []
    for nvidia_root in candidate_roots:
        if not nvidia_root.is_dir():
            continue
        for bin_dir in nvidia_root.glob("*/bin"):
            if bin_dir.is_dir():
                s = str(bin_dir)
                if s not in extra_paths:
                    extra_paths.append(s)
                    if hasattr(os, "add_dll_directory"):
                        try:
                            _CUDA_DLL_HANDLES.append(os.add_dll_directory(s))
                        except OSError:
                            pass
    if extra_paths:
        os.environ["PATH"] = os.pathsep.join(extra_paths) + os.pathsep + os.environ.get("PATH", "")


def build_whisper_prompt(
    agent_name: str = "Veil",
    custom_vocabulary: str = "",
    active_window: str = "",
) -> str:
    # Keep prompt ultra-concise so Whisper spells Veil/wake-word accurately without hallucinating unused apps.
    who = (agent_name or "").strip() or "Veil"
    base_names = f"{who}, Veil" if who.lower() != "veil" else "Veil"
    vocab = ", ".join(t.strip() for t in (custom_vocabulary or "").split(",") if t.strip())
    if not vocab:
        return f"{base_names}."
    parts = [f"Commands for {base_names}: {vocab}."]
    if active_window:
        parts.append(f"Window: {active_window[:48]}.")
    return " ".join(parts)


_CODE_WIN_HINTS = ("visual studio", "vs code", "vscode", "cursor", "windsurf", "pycharm", "powershell", "terminal", "cmd", "antigravity")
_MAIL_WIN_HINTS = ("gmail", "outlook", "thunderbird", "proton mail", "mail")


def cleanup_dictation(text: str, active_window: str = "") -> str:
    """Apply lightweight context-aware cleanup & punctuation formatting by active application."""
    import re

    cleaned = re.sub(r"^(?:um+|uh+|erm+)\b[\s,]*", "", (text or "").strip(), flags=re.IGNORECASE)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
    if not cleaned:
        return ""
    win_low = (active_window or "").lower()
    if any(h in win_low for h in _CODE_WIN_HINTS):
        # Preserve exact identifier casing in IDEs/terminals; trim accidental trailing period on short identifiers
        if len(cleaned.split()) <= 4 and cleaned.endswith("."):
            cleaned = cleaned[:-1]
        return cleaned
    # Capitalize opening character cleanly for chat/email/notes
    cleaned = cleaned[0].upper() + cleaned[1:]
    if any(h in win_low for h in _MAIL_WIN_HINTS) and cleaned[-1] not in ".!?":
        cleaned += "."
    return cleaned


# Known Whisper silence-hallucination artifacts (YouTube outro/subtitle noise only — never block real replies like "thank you" or "bye").
_HALLUCINATION_PHRASES = {
    "thanks for watching",
    "thank you for watching",
    "subscribe",
    "like and subscribe",
    "see you next time",
    "amara.org",
    "subtitles by",
    "mbc 뉴스",
}


def _is_whisper_hallucination(text: str) -> bool:
    """Filter out known Whisper silence artifacts while preserving non-Latin scripts and valid short replies."""
    import re

    # Keep Unicode word characters so Hindi, Japanese, Korean, Arabic, etc. are never dropped!
    norm = re.sub(r"[^\w\s]", "", (text or "").lower(), flags=re.UNICODE).strip()
    if not norm:
        return True
    if norm in _HALLUCINATION_PHRASES:
        return True
    # Repeated single-word loops like "you you you"
    words = norm.split()
    if len(words) >= 3 and len(set(words)) == 1:
        return True
    return False


DEFAULT_WHISPER_PROMPT = build_whisper_prompt("Veil")


def wav_bytes_to_float32(wav_bytes: bytes, target_rate: int = 16000) -> np.ndarray:
    """Decode PCM16 WAV bytes directly into a 1D float32 numpy array (bypasses PyAV)."""
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        channels = wf.getnchannels()
        rate = wf.getframerate()
        raw = wf.readframes(wf.getnframes())
    if not raw:
        return np.zeros(0, dtype=np.float32)

    pcm = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if channels > 1:
        pcm = pcm.reshape(-1, channels).mean(axis=1)
    if rate != target_rate and len(pcm) > 1:
        new_len = max(1, int(round(len(pcm) * target_rate / rate)))
        x_old = np.linspace(0.0, 1.0, num=len(pcm), endpoint=False)
        x_new = np.linspace(0.0, 1.0, num=new_len, endpoint=False)
        pcm = np.interp(x_new, x_old, pcm).astype(np.float32)
    return np.ascontiguousarray(pcm, dtype=np.float32)


def list_cached_whisper_models() -> list[str]:
    """Return locally cached faster-whisper model names without importing faster_whisper."""
    found: list[str] = []
    seen: set[str] = set()
    roots: list[Path] = []
    hf_home = os.environ.get("HF_HUB_CACHE") or os.environ.get("HUGGINGFACE_HUB_CACHE")
    if hf_home:
        roots.append(Path(hf_home))
    roots.append(Path.home() / ".cache" / "huggingface" / "hub")
    appdata = os.environ.get("APPDATA")
    if appdata:
        roots.append(Path(appdata) / "Veil" / "models")

    for root in roots:
        if not root.is_dir():
            continue
        try:
            for entry in root.iterdir():
                if not entry.is_dir():
                    continue
                low = entry.name.lower()
                if "faster-whisper-" in low:
                    slug = low.split("faster-whisper-", 1)[1].strip()
                elif "faster-distil-whisper-" in low:
                    slug = "distil-" + low.split("faster-distil-whisper-", 1)[1].strip()
                else:
                    continue
                if slug and slug not in seen:
                    seen.add(slug)
                    found.append(slug)
        except OSError:
            continue
    return sorted(found)


class SpeechToText:
    """Lazy-loading local Whisper STT with automatic CUDA->CPU fallback and connection-pooled cloud options."""

    def __init__(
        self,
        engine: str = "faster-whisper",
        model_size: str = "base",
        device: str = "auto",
        api_key: str = "",
        agent_name: str = "Veil",
        custom_vocabulary: str = "",
    ) -> None:
        self.engine = engine
        self.model_size = model_size
        self.device = device
        self.api_key = api_key
        self.agent_name = agent_name
        self.custom_vocabulary = custom_vocabulary
        self.active_window = ""
        self._model: Any = None
        self._loaded_device: str = ""
        self._lock = threading.Lock()
        self._infer_lock = threading.Lock()
        self._http: httpx.Client | None = None

    def _client(self) -> httpx.Client:
        if self._http is None or self._http.is_closed:
            self._http = httpx.Client(timeout=30.0)
        return self._http

    def configure(
        self,
        engine: str,
        model_size: str,
        device: str,
        api_key: str = "",
        agent_name: str | None = None,
        custom_vocabulary: str | None = None,
    ) -> None:
        changed = (engine, model_size, device) != (self.engine, self.model_size, self.device)
        self.engine = engine
        self.model_size = model_size
        self.device = device
        self.api_key = api_key
        if agent_name is not None:
            self.agent_name = agent_name
        if custom_vocabulary is not None:
            self.custom_vocabulary = custom_vocabulary
        if changed:
            with self._lock:
                self._model = None
                self._loaded_device = ""
                self._sherpa_rec = None

    def _get_whisper_model(self, force_cpu: bool = False):
        with self._lock:
            if self._model is not None and not force_cpu:
                return self._model
            register_cuda_dlls()
            from faster_whisper import WhisperModel

            if force_cpu or self.device == "cpu":
                attempts = [("cpu", "int8")]
            else:
                attempts = [("cuda", "int8_float16"), ("cuda", "float16"), ("cpu", "int8")]

            cached_models = set(list_cached_whisper_models())
            prefer_local = self.model_size.strip().lower() in cached_models
            last_err: Exception | None = None
            for dev, compute in attempts:
                try:
                    if prefer_local:
                        try:
                            self._model = WhisperModel(
                                self.model_size,
                                device=dev,
                                compute_type=compute,
                                local_files_only=True,
                            )
                            self._loaded_device = dev
                            return self._model
                        except Exception:
                            pass
                    self._model = WhisperModel(self.model_size, device=dev, compute_type=compute)
                    self._loaded_device = dev
                    return self._model
                except Exception as exc:
                    last_err = exc
            raise RuntimeError(f"Failed to load Whisper model '{self.model_size}': {last_err}")

    def warmup(self) -> None:
        if self.engine == "faster-whisper":
            try:
                model = self._get_whisper_model()
                with self._infer_lock:
                    segs, _ = model.transcribe(
                        np.zeros(4800, dtype=np.float32),
                        beam_size=1,
                        vad_filter=False,
                        without_timestamps=True,
                    )
                    list(segs)
            except Exception:
                pass

    @staticmethod
    def pcm_bytes_to_float32(pcm_bytes: bytes) -> np.ndarray:
        if not pcm_bytes:
            return np.zeros(0, dtype=np.float32)
        return np.ascontiguousarray(np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32768.0)

    def transcribe_pcm(
        self,
        pcm_bytes: bytes,
        language: str | None = None,
        initial_prompt: str | None = None,
        urgent: bool = False,
    ) -> str:
        """Transcribe raw 16kHz mono PCM16 directly in memory (used for real-time streaming STT)."""
        if not pcm_bytes or self.engine != "faster-whisper":
            return ""
        audio_np = self.pcm_bytes_to_float32(pcm_bytes)
        if audio_np.size < 3200:  # < 200ms
            return ""
        audio_np = self._prepare_audio(audio_np)
        if audio_np.size == 0:
            return ""
        if not urgent and self._infer_lock.locked():
            return ""
        prompt = (
            initial_prompt
            if initial_prompt is not None
            else build_whisper_prompt(self.agent_name, self.custom_vocabulary, self.active_window)
        )
        return self._transcribe_array(audio_np, language, initial_prompt=prompt, final=urgent)

    def transcribe(
        self,
        wav_bytes: bytes,
        language: str | None = None,
        initial_prompt: str | None = None,
    ) -> str:
        if not wav_bytes:
            return ""
        if self.engine == "openai" and self.api_key:
            try:
                txt = self._transcribe_openai(wav_bytes, language)
                return "" if _is_whisper_hallucination(txt) else txt
            except Exception:
                pass
        if self.engine == "gemini" and self.api_key:
            try:
                txt = self._transcribe_gemini(wav_bytes)
                return "" if _is_whisper_hallucination(txt) else txt
            except Exception:
                pass
        if self.engine in {"sherpa-nemotron", "sherpa-moonshine", "sherpa-parakeet"}:
            sherpa_txt = self._transcribe_sherpa(wav_bytes)
            if sherpa_txt is not None:
                return sherpa_txt
        prompt = (
            initial_prompt
            if initial_prompt is not None
            else build_whisper_prompt(self.agent_name, self.custom_vocabulary, self.active_window)
        )
        return self._transcribe_local(wav_bytes, language, initial_prompt=prompt)

    def _prepare_audio(self, audio_np: np.ndarray) -> np.ndarray:
        if audio_np.size == 0:
            return audio_np
        rms = float(np.sqrt(np.mean(audio_np * audio_np)))
        peak = float(np.max(np.abs(audio_np)))
        if rms < 0.0025 and peak < 0.015:
            return np.zeros(0, dtype=np.float32)
        if 0.015 <= peak < 0.25:
            gain = min(8.0, 0.5 / peak)
            return np.clip(audio_np * gain, -1.0, 1.0).astype(np.float32)
        return audio_np

    def _transcribe_local(
        self,
        wav_bytes: bytes,
        language: str | None = None,
        initial_prompt: str | None = None,
    ) -> str:
        audio_np = self._prepare_audio(wav_bytes_to_float32(wav_bytes, target_rate=16000))
        if audio_np.size == 0:
            return ""
        return self._transcribe_array(audio_np, language, initial_prompt=initial_prompt)

    def _transcribe_array(
        self,
        audio_np: np.ndarray,
        language: str | None = None,
        initial_prompt: str | None = None,
        final: bool = True,
    ) -> str:
        if audio_np.size == 0:
            return ""

        model = self._get_whisper_model()
        # Default to English + greedy decoding (beam_size=1) and skip redundant internal VAD
        # because MicRecorder already segments utterances with Silero VAD.
        resolved_lang = None if language == "auto" else (language or "en")
        kwargs: dict[str, Any] = {
            "language": resolved_lang,
            "beam_size": 1,
            "temperature": 0.0,
            "no_speech_threshold": 0.62,
            "compression_ratio_threshold": 2.4,
            "log_prob_threshold": -1.0,
            "vad_filter": False,
            "condition_on_previous_text": False,
            "without_timestamps": True,
        }
        if initial_prompt:
            kwargs["initial_prompt"] = initial_prompt

        with self._infer_lock:
            try:
                segments, _ = model.transcribe(audio_np, **kwargs)
                out = " ".join(seg.text.strip() for seg in segments if seg.text).strip()
                return "" if (final and _is_whisper_hallucination(out)) else out
            except Exception as exc:
                if self._loaded_device == "cuda" and ("cublas" in str(exc).lower() or "cuda" in str(exc).lower()):
                    model = self._get_whisper_model(force_cpu=True)
                    segments, _ = model.transcribe(audio_np, **kwargs)
                    out = " ".join(seg.text.strip() for seg in segments if seg.text).strip()
                    return "" if (final and _is_whisper_hallucination(out)) else out
                raise

    def _transcribe_sherpa(self, wav_bytes: bytes) -> str | None:
        """Optional CPU-only sherpa-onnx STT (Parakeet TDT / Nemotron 3.5 / Moonshine v2); returns None to fall back cleanly."""
        try:
            import sherpa_onnx  # type: ignore

            from .model_pack import local_models_dir

            root = local_models_dir()
            if self.engine == "sherpa-parakeet":
                model_dir = root / "sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8"
            elif self.engine == "sherpa-moonshine":
                model_dir = root / "sherpa-onnx-moonshine-v2-streaming-en"
            else:
                model_dir = root / "sherpa-onnx-nemotron-3.5-asr-streaming-0.6b-560ms-int8"
            if not model_dir.is_dir():
                return None
            audio_np = wav_bytes_to_float32(wav_bytes, target_rate=16000)
            if audio_np.size == 0:
                return ""
            tokens = model_dir / "tokens.txt"
            if not tokens.is_file():
                return None
            rec = getattr(self, "_sherpa_rec", None)
            if self.engine == "sherpa-parakeet":
                if rec is None:
                    enc = next(model_dir.glob("*encoder*.onnx"), None)
                    dec = next(model_dir.glob("*decoder*.onnx"), None)
                    joiner = next(model_dir.glob("*joiner*.onnx"), None)
                    if enc and dec and joiner and hasattr(sherpa_onnx, "OfflineRecognizer"):
                        rec = sherpa_onnx.OfflineRecognizer.from_transducer(
                            tokens=str(tokens),
                            encoder=str(enc),
                            decoder=str(dec),
                            joiner=str(joiner),
                            num_threads=4,
                            provider="cpu",
                            model_type="nemo_transducer",
                        )
                        self._sherpa_rec = rec
                if rec is None:
                    return None
                stream = rec.create_stream()
                stream.accept_waveform(16000, audio_np)
                rec.decode_stream(stream)
                return str(getattr(stream.result, "text", "") or "").strip()

            if rec is None:
                enc = next(model_dir.glob("*encoder*.onnx"), None)
                dec = next(model_dir.glob("*decoder*.onnx"), None)
                joiner = next(model_dir.glob("*joiner*.onnx"), None)
                if enc and dec and joiner and hasattr(sherpa_onnx, "OnlineRecognizer"):
                    rec = sherpa_onnx.OnlineRecognizer.from_transducer(
                        tokens=str(tokens),
                        encoder=str(enc),
                        decoder=str(dec),
                        joiner=str(joiner),
                        num_threads=4,
                        provider="cpu",
                    )
                    self._sherpa_rec = rec
            if rec is None:
                return None
            stream = rec.create_stream()
            stream.accept_waveform(16000, audio_np)
            stream.input_finished()
            while rec.is_ready(stream):
                rec.decode_stream(stream)
            return str(rec.get_result(stream) or "").strip()
        except Exception:
            return None

    def _transcribe_openai(self, wav_bytes: bytes, language: str | None = None) -> str:
        files = {"file": ("speech.wav", wav_bytes, "audio/wav")}
        data = {
            "model": "gpt-transcribe",
            "prompt": build_whisper_prompt(self.agent_name, self.custom_vocabulary, self.active_window),
        }
        if language:
            data["languages"] = [language]
        resp = self._client().post(
            "https://api.openai.com/v1/audio/transcriptions",
            headers={"Authorization": f"Bearer {self.api_key}"},
            files=files,
            data=data,
        )
        resp.raise_for_status()
        return (resp.json().get("text") or "").strip()

    def _transcribe_gemini(self, wav_bytes: bytes) -> str:
        b64 = base64.b64encode(wav_bytes).decode("ascii")
        payload = {
            "contents": [
                {
                    "parts": [
                        {"text": "Transcribe the spoken command verbatim. Return only the transcript."},
                        {"inline_data": {"mime_type": "audio/wav", "data": b64}},
                    ]
                }
            ]
        }
        resp = self._client().post(
            "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent",
            headers={"x-goog-api-key": self.api_key},
            json=payload,
        )
        resp.raise_for_status()
        data = resp.json()
        candidates = data.get("candidates") or []
        if not candidates:
            return ""
        parts = candidates[0].get("content", {}).get("parts", [])
        return "".join(p.get("text", "") for p in parts).strip()

    def close(self) -> None:
        if self._http is not None and not self._http.is_closed:
            try:
                self._http.close()
            except Exception:
                pass


class StreamingDictationStabilizer:
    """LocalAgreement-2 word stabilizer for flicker-free real-time GPU dictation."""

    def __init__(self) -> None:
        self._committed_count = 0
        self._prev_words: list[str] = []

    def reset(self) -> None:
        self._committed_count = 0
        self._prev_words = []

    @staticmethod
    def _norm(word: str) -> str:
        return "".join(ch for ch in word.lower() if ch.isalnum())

    def push_partial(self, hypothesis: str) -> str:
        words = [w for w in (hypothesis or "").strip().split() if w]
        if not words:
            return ""
        # Require at least 2 consecutive partial passes agreeing on leading words before typing.
        limit = min(len(self._prev_words), len(words) - 1)
        agreed = 0
        for idx in range(limit):
            if self._norm(self._prev_words[idx]) == self._norm(words[idx]):
                agreed += 1
            else:
                break
        self._prev_words = words
        if agreed > self._committed_count:
            new_words = words[self._committed_count : agreed]
            self._committed_count = agreed
            return " ".join(new_words) + " "
        return ""

    def finalize(self, final_text: str) -> str:
        words = [w for w in (final_text or "").strip().split() if w]
        remaining = words[self._committed_count :]
        self.reset()
        if not remaining:
            return ""
        return " ".join(remaining) + " "
