"""Microphone capture (Silero VAD + RMS) and Windows WASAPI output loopback capture."""

from __future__ import annotations

import collections
import io
import json
import os
import subprocess
import sys
import threading
import time
import wave
from typing import Callable

import numpy as np

from ..resources import find_resource
from ..win32.subprocess_util import no_window_kwargs

_PA_LOCK = threading.Lock()
_LOOPBACK_CACHE: tuple[float, list[dict[str, object]]] | None = None
_LOOPBACK_CACHE_TTL_SEC = 10.0

SAMPLE_RATE = 16000
BLOCK_SAMPLES = 320  # 20 ms at 16 kHz


def pcm16_to_wav(pcm_bytes: bytes, sample_rate: int = SAMPLE_RATE) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    return buf.getvalue()


def resample_pcm16_to_16k_mono(raw_pcm: bytes, src_rate: int, src_channels: int) -> bytes:
    """Convert multi-channel PCM16 at any Windows WASAPI output rate into 16kHz mono PCM16."""
    if not raw_pcm:
        return b""
    samples = np.frombuffer(raw_pcm, dtype=np.int16).astype(np.float32)
    if src_channels > 1:
        usable = (len(samples) // src_channels) * src_channels
        samples = samples[:usable].reshape(-1, src_channels).mean(axis=1)
    if len(samples) == 0:
        return b""
    if src_rate != SAMPLE_RATE and len(samples) > 1:
        # Fast box-filter decimation for clean integer multiples (e.g. 48kHz -> 16kHz)
        if src_rate > SAMPLE_RATE and src_rate % SAMPLE_RATE == 0:
            factor = src_rate // SAMPLE_RATE
            usable = (len(samples) // factor) * factor
            if usable >= factor:
                samples = samples[:usable].reshape(-1, factor).mean(axis=1)
                return np.clip(samples, -32768, 32767).astype(np.int16).tobytes()
        new_len = max(1, int(round(len(samples) * SAMPLE_RATE / float(src_rate))))
        x_old = np.linspace(0.0, 1.0, num=len(samples), endpoint=False)
        x_new = np.linspace(0.0, 1.0, num=new_len, endpoint=False)
        samples = np.interp(x_new, x_old, samples)
    return np.clip(samples, -32768, 32767).astype(np.int16).tobytes()


class StreamingSileroVAD:
    """Stateful streaming Silero v6 ONNX voice probability estimator (<0.5ms per 32ms window)."""

    WINDOW_SAMPLES = 512
    CONTEXT_SAMPLES = 64

    def __init__(self) -> None:
        self._session = None
        self._h = np.zeros((1, 1, 128), dtype=np.float32)
        self._c = np.zeros((1, 1, 128), dtype=np.float32)
        self._context = np.zeros((1, self.CONTEXT_SAMPLES), dtype=np.float32)
        self._buf = np.zeros(0, dtype=np.float32)
        self._last_prob = 0.0
        self._available = False
        self._load()

    def _load(self) -> None:
        try:
            import faster_whisper
            import onnxruntime

            model_path = os.path.join(
                os.path.dirname(faster_whisper.__file__),
                "assets",
                "silero_vad_v6.onnx",
            )
            if not os.path.isfile(model_path):
                bundled = find_resource("faster_whisper/assets/silero_vad_v6.onnx")
                model_path = str(bundled) if bundled is not None else ""
            if not model_path or not os.path.isfile(model_path):
                return
            opts = onnxruntime.SessionOptions()
            opts.inter_op_num_threads = 1
            opts.intra_op_num_threads = 1
            opts.enable_cpu_mem_arena = False
            opts.log_severity_level = 4
            self._session = onnxruntime.InferenceSession(
                model_path,
                providers=["CPUExecutionProvider"],
                sess_options=opts,
            )
            self._available = True
        except Exception:
            self._session = None
            self._available = False

    @property
    def available(self) -> bool:
        return self._available

    def reset(self) -> None:
        self._h.fill(0.0)
        self._c.fill(0.0)
        self._context.fill(0.0)
        self._buf = np.zeros(0, dtype=np.float32)
        self._last_prob = 0.0

    def push_pcm16(self, pcm_bytes: bytes) -> float | None:
        """Feed PCM16 samples; returns latest speech probability [0..1] if available."""
        if not self._available or self._session is None or not pcm_bytes:
            return None
        chunk = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32768.0
        if chunk.size == 0:
            return self._last_prob
        self._buf = np.concatenate((self._buf, chunk)) if self._buf.size else chunk
        while self._buf.size >= self.WINDOW_SAMPLES:
            win = self._buf[: self.WINDOW_SAMPLES].reshape(1, self.WINDOW_SAMPLES)
            self._buf = self._buf[self.WINDOW_SAMPLES :]
            inp = np.concatenate((self._context, win), axis=1)
            self._context = win[:, -self.CONTEXT_SAMPLES :]
            out, self._h, self._c = self._session.run(
                None,
                {"input": inp, "h": self._h, "c": self._c},
            )
            self._last_prob = float(out.reshape(-1)[0])
        return self._last_prob


class VoiceDetector:
    """Adaptive RMS + optional Silero ONNX Voice Activity Detector with pre-roll."""

    def __init__(
        self,
        rms_threshold: float = 0.006,
        silence_ms: int = 900,
        max_utterance_ms: int = 25000,
        pre_roll_blocks: int = 15,
        use_silero: bool = False,
        silero_threshold: float = 0.35,
    ) -> None:
        self.rms_threshold = max(0.003, float(rms_threshold))
        self.silence_blocks = max(5, int(silence_ms / 20))
        self.max_blocks = max(50, int(max_utterance_ms / 20))
        self.pre_roll: collections.deque[bytes] = collections.deque(maxlen=pre_roll_blocks)
        self.silero_threshold = float(silero_threshold)
        self._silero = StreamingSileroVAD() if use_silero else None
        self.use_silero = bool(use_silero and self._silero and self._silero.available)
        self._speaking_guard = False
        self.reset()

    def set_options(
        self,
        rms_threshold: float | None = None,
        silence_ms: int | None = None,
        use_silero: bool | None = None,
    ) -> None:
        if rms_threshold is not None:
            self.rms_threshold = max(0.003, float(rms_threshold))
        if silence_ms is not None:
            self.silence_blocks = max(5, int(int(silence_ms) / 20))
        if use_silero is not None:
            if use_silero and self._silero is None:
                self._silero = StreamingSileroVAD()
            self.use_silero = bool(use_silero and self._silero and self._silero.available)

    def set_speaking_guard(self, active: bool) -> None:
        """Raise speech gate while Veil is speaking aloud to prevent speaker bleed while preserving barge-in."""
        self._speaking_guard = active
        if active:
            self.reset()

    def active_pcm(self) -> bytes:
        """Return a snapshot of raw 16kHz PCM16 frames for the currently active utterance."""
        if not self.active or not self.frames:
            return b""
        return b"".join(self.frames)

    def reset(self) -> None:
        self.active = False
        self.loud_streak = 0
        self.quiet_streak = 0
        self.noise_floor = self.rms_threshold * 0.4
        self.frames: list[bytes] = []
        self.pre_roll.clear()
        if self._silero is not None:
            self._silero.reset()

    @staticmethod
    def compute_rms(pcm_bytes: bytes) -> float:
        if not pcm_bytes:
            return 0.0
        samples = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32768.0
        return float(np.sqrt(np.mean(samples * samples)))

    def push(self, pcm_bytes: bytes) -> tuple[float, bytes | None, bool]:
        """Process one ~20ms PCM16 chunk. Returns (level_0_to_1, completed_wav_or_none, speech_started_now)."""
        rms = self.compute_rms(pcm_bytes)
        base_thresh = self.rms_threshold * (2.4 if self._speaking_guard else 1.0)
        gate = max(base_thresh, self.noise_floor * (3.0 if self._speaking_guard else 2.4))
        loud = rms >= gate

        if self.use_silero and self._silero is not None:
            prob = self._silero.push_pcm16(pcm_bytes)
            if prob is not None:
                prob_thresh = max(self.silero_threshold, 0.65) if self._speaking_guard else self.silero_threshold
                # Either neural speech is confident above noise floor, or strong clean speech energy
                loud = (prob >= prob_thresh and rms >= base_thresh * 0.65) or (rms >= gate * 2.5)

        started_now = False
        min_streak = 4 if self._speaking_guard else 3

        if not self.active:
            if not loud:
                self.noise_floor = self.noise_floor * 0.96 + rms * 0.04
            self.pre_roll.append(pcm_bytes)
            self.loud_streak = self.loud_streak + 1 if loud else 0
            if self.loud_streak >= min_streak:
                self.active = True
                started_now = True
                self.quiet_streak = 0
                self.frames = list(self.pre_roll)
                self.pre_roll.clear()
        else:
            self.frames.append(pcm_bytes)
            if loud:
                self.quiet_streak = 0
            else:
                self.quiet_streak += 1

            if self.quiet_streak >= self.silence_blocks or len(self.frames) >= self.max_blocks:
                wav_bytes = pcm16_to_wav(b"".join(self.frames), SAMPLE_RATE)
                self.reset()
                return min(1.0, rms * 10.0), wav_bytes, started_now

        return min(1.0, rms * 10.0), None, started_now


class MicRecorder:
    """Thread-safe sounddevice microphone listener with Silero VAD, streaming partials & barge-in support."""

    def __init__(
        self,
        on_utterance: Callable[[bytes], None],
        on_speech_start: Callable[[], None] | None = None,
        on_level: Callable[[float], None] | None = None,
        on_error: Callable[[str], None] | None = None,
        on_partial_pcm: Callable[[bytes, int], None] | None = None,
        partial_interval_ms: int = 320,
        rms_threshold: float = 0.006,
        silence_ms: int = 650,
        use_silero: bool = True,
    ) -> None:
        self.on_utterance = on_utterance
        self.on_speech_start = on_speech_start
        self.on_level = on_level
        self.on_error = on_error
        self.on_partial_pcm = on_partial_pcm
        self._partial_blocks = max(6, int(partial_interval_ms / 20))
        self.detector = VoiceDetector(
            rms_threshold=rms_threshold,
            silence_ms=silence_ms,
            use_silero=use_silero,
        )
        self._stream = None
        self._lock = threading.Lock()
        self._running = False
        self._paused = False
        self._level_tick = 0
        self._active_ticks = 0
        self._utterance_seq = 1

    @property
    def is_running(self) -> bool:
        return self._running

    def set_paused(self, paused: bool) -> None:
        with self._lock:
            self._paused = paused
            if paused:
                self.detector.reset()

    def set_speaking_guard(self, speaking: bool, allow_barge_in: bool = True) -> None:
        """Keep mic listening with a higher speech gate during TTS when barge-in is enabled."""
        with self._lock:
            if speaking and not allow_barge_in:
                self._paused = True
                self.detector.reset()
                return
            self._paused = False
            self.detector.set_speaking_guard(speaking)

    def start_interval_capture(self) -> None:
        with self._lock:
            self._interval_frames: list[bytes] = []
            self._interval_active = True

    def stop_interval_capture(self) -> bytes:
        with self._lock:
            self._interval_active = False
            frames = list(getattr(self, "_interval_frames", []))
            self._interval_frames = []
        if not frames:
            return b""
        return pcm16_to_wav(b"".join(frames), SAMPLE_RATE)

    def set_vad_options(
        self,
        rms_threshold: float | None = None,
        silence_ms: int | None = None,
        use_silero: bool | None = None,
    ) -> None:
        with self._lock:
            self.detector.set_options(
                rms_threshold=rms_threshold,
                silence_ms=silence_ms,
                use_silero=use_silero,
            )

    def start(self) -> None:
        with self._lock:
            if self._running:
                return
            import sounddevice as sd

            self.detector.reset()
            self._paused = False
            self._running = True
            self._level_tick = 0

            def _callback(indata, frames, time_info, status):
                if not self._running or self._paused:
                    return
                pcm = bytes(indata)
                if getattr(self, "_interval_active", False):
                    self._interval_frames.append(pcm)
                level, wav_bytes, started = self.detector.push(pcm)
                self._level_tick += 1
                # Emit audio level at ~20Hz instead of 50Hz to avoid UI/WebEngine IPC overhead.
                if self.on_level and (self._level_tick % 3 == 0 or started):
                    self.on_level(level)
                if started:
                    self._active_ticks = 0
                    if self.on_speech_start:
                        self.on_speech_start()
                if self.detector.active and wav_bytes is None:
                    self._active_ticks += 1
                    if (
                        self.on_partial_pcm
                        and self._active_ticks % self._partial_blocks == 0
                        and len(self.detector.frames) >= 12
                    ):
                        snapshot = self.detector.active_pcm()
                        if snapshot:
                            self.on_partial_pcm(snapshot, self._utterance_seq)
                if wav_bytes is not None:
                    self._active_ticks = 0
                    self._utterance_seq += 1
                    self.on_utterance(wav_bytes)

            try:
                self._stream = sd.RawInputStream(
                    samplerate=SAMPLE_RATE,
                    blocksize=BLOCK_SAMPLES,
                    channels=1,
                    dtype="int16",
                    callback=_callback,
                )
                self._stream.start()
            except Exception as exc:
                self._running = False
                self._stream = None
                if self.on_error:
                    self.on_error(f"Microphone error: {exc}")
                else:
                    raise

    def stop(self) -> None:
        with self._lock:
            self._running = False
            stream = self._stream
            self._stream = None
            self.detector.reset()
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass


def list_output_devices() -> list[dict[str, object]]:
    """Return available audio playback devices (headphones, earphones, speakers) via sounddevice."""
    devices: list[dict[str, object]] = []
    try:
        import sounddevice as sd

        all_devs = sd.query_devices()
        try:
            def_out_idx = int(sd.default.device[1])
        except Exception:
            def_out_idx = -1
        def_name = ""
        if 0 <= def_out_idx < len(all_devs):
            def_name = str(all_devs[def_out_idx].get("name") or "").strip()

        by_name: dict[str, dict[str, object]] = {}
        for idx, dev in enumerate(all_devs):
            if int(dev.get("max_output_channels") or 0) <= 0:
                continue
            name = str(dev.get("name") or "").strip()
            if not name or name == "Microsoft Sound Mapper - Output":
                continue
            try:
                ha_name = str(sd.query_hostapis(dev["hostapi"]).get("name") or "")
            except Exception:
                ha_name = ""
            is_wasapi = "wasapi" in ha_name.lower()
            prev = by_name.get(name)
            if prev is None or (is_wasapi and not prev.get("_wasapi")):
                by_name[name] = {
                    "index": idx,
                    "name": name,
                    "is_default": bool(def_name and name == def_name),
                    "_wasapi": is_wasapi,
                }
        for item in by_name.values():
            item.pop("_wasapi", None)
            devices.append(item)
    except Exception:
        devices = []
    return devices


def list_loopback_devices(*, force_refresh: bool = False) -> list[dict[str, object]]:
    """Return all Windows WASAPI loopback output devices safely (cached + isolated from PortAudio aborts)."""
    global _LOOPBACK_CACHE
    now = time.monotonic()
    if not force_refresh and _LOOPBACK_CACHE is not None and (now - _LOOPBACK_CACHE[0]) < _LOOPBACK_CACHE_TTL_SEC:
        return [dict(d) for d in _LOOPBACK_CACHE[1]]

    devices: list[dict[str, object]] = []
    # Isolate PortAudio enumeration in a child process when unfrozen so a C-level
    # PortAudio assert (pa_front.c:232) cannot abort the Veil GUI process.
    if sys.platform == "win32" and not getattr(sys, "frozen", False):
        probe_code = (
            "import json, pyaudiowpatch as pyaudio\n"
            "pa = pyaudio.PyAudio()\n"
            "try:\n"
            "    try:\n"
            "        def_name = str(pa.get_default_wasapi_loopback().get('name') or '')\n"
            "    except Exception:\n"
            "        def_name = ''\n"
            "    out, seen = [], set()\n"
            "    for dev in pa.get_loopback_device_info_generator():\n"
            "        name = str(dev.get('name') or '').strip()\n"
            "        if not name or name in seen:\n"
            "            continue\n"
            "        seen.add(name)\n"
            "        out.append({'index': int(dev['index']), 'name': name, "
            "'is_default': bool(def_name and name == def_name), "
            "'sample_rate': int(dev.get('defaultSampleRate') or 48000), "
            "'channels': max(1, int(dev.get('maxInputChannels') or 2))})\n"
            "    print(json.dumps(out))\n"
            "finally:\n"
            "    pa.terminate()\n"
        )
        try:
            proc = subprocess.run(
                [sys.executable, "-c", probe_code],
                capture_output=True,
                text=True,
                timeout=4.0,
                **no_window_kwargs(),
            )
            if proc.returncode == 0 and proc.stdout.strip():
                parsed = json.loads(proc.stdout.strip().splitlines()[-1])
                if isinstance(parsed, list):
                    devices = [d for d in parsed if isinstance(d, dict) and d.get("name")]
        except Exception:
            devices = []
        _LOOPBACK_CACHE = (now, devices)
        return [dict(d) for d in devices]

    pa = None
    with _PA_LOCK:
        try:
            import pyaudiowpatch as pyaudio

            pa = pyaudio.PyAudio()
            default_name = ""
            try:
                default_dev = pa.get_default_wasapi_loopback()
                default_name = str(default_dev.get("name") or "")
            except Exception:
                default_name = ""

            seen: set[str] = set()
            for dev in pa.get_loopback_device_info_generator():
                name = str(dev.get("name") or "").strip()
                if not name or name in seen:
                    continue
                seen.add(name)
                devices.append(
                    {
                        "index": int(dev["index"]),
                        "name": name,
                        "is_default": bool(default_name and name == default_name),
                        "sample_rate": int(dev.get("defaultSampleRate") or 48000),
                        "channels": max(1, int(dev.get("maxInputChannels") or 2)),
                    }
                )
        except Exception:
            devices = []
        finally:
            if pa is not None:
                try:
                    pa.terminate()
                except Exception:
                    pass
    _LOOPBACK_CACHE = (now, devices)
    return [dict(d) for d in devices]


class LoopbackRecorder:
    """Non-blocking callback-based Windows WASAPI loopback capture with live device switching."""

    def __init__(
        self,
        on_utterance: Callable[[bytes], None],
        on_error: Callable[[str], None] | None = None,
        on_level: Callable[[float], None] | None = None,
        on_device_changed: Callable[[str], None] | None = None,
        device_name: str = "auto",
        rms_threshold: float = 0.008,
        silence_ms: int = 900,
    ) -> None:
        self.on_utterance = on_utterance
        self.on_error = on_error
        self.on_level = on_level
        self.on_device_changed = on_device_changed
        self._preferred_device = (device_name or "auto").strip() or "auto"
        self.detector = VoiceDetector(
            rms_threshold=rms_threshold,
            silence_ms=silence_ms,
            max_utterance_ms=20000,
            use_silero=True,
        )
        self._lock = threading.Lock()
        self._stop_evt = threading.Event()
        self._running = False
        self._paused = False
        self._thread: threading.Thread | None = None
        self.device_name: str = ""
        self._level_tick = 0

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def preferred_device(self) -> str:
        return self._preferred_device

    def set_paused(self, paused: bool) -> None:
        """Pause while Veil itself is speaking so Veil doesn't transcribe its own TTS output."""
        with self._lock:
            self._paused = paused
            if paused:
                self.detector.reset()

    def start_interval_capture(self) -> None:
        with self._lock:
            self._interval_frames: list[bytes] = []
            self._interval_active = True

    def stop_interval_capture(self) -> bytes:
        with self._lock:
            self._interval_active = False
            frames = list(getattr(self, "_interval_frames", []))
            self._interval_frames = []
        if not frames:
            return b""
        return pcm16_to_wav(b"".join(frames), SAMPLE_RATE)

    def set_device(self, device_name: str) -> None:
        """Switch the active loopback device live without restarting Veil."""
        clean = (device_name or "auto").strip() or "auto"
        was_running = self._running
        self._preferred_device = clean
        if was_running:
            self.stop()
            self.start()

    def start(self) -> None:
        with self._lock:
            if self._running:
                return
            self.detector.reset()
            self._paused = False
            self._running = True
            self._stop_evt.clear()
            self._thread = threading.Thread(target=self._run_loop, daemon=True, name="veil-loopback")
            self._thread.start()

    def _resolve_device(self, pa) -> dict:
        pref = self._preferred_device
        if pref and pref.lower() != "auto":
            for dev in pa.get_loopback_device_info_generator():
                name = str(dev.get("name") or "").strip()
                if name == pref or pref.lower() in name.lower():
                    return dev
        return pa.get_default_wasapi_loopback()

    def _run_loop(self) -> None:
        pa = None
        stream = None
        try:
            import pyaudiowpatch as pyaudio

            with _PA_LOCK:
                pa = pyaudio.PyAudio()
            active_idx = -1

            def _open_for_device(dev: dict):
                nonlocal stream, active_idx
                if stream is not None:
                    try:
                        stream.stop_stream()
                        stream.close()
                    except Exception:
                        pass
                    stream = None

                dev_name = str(dev.get("name") or "Default Output")
                src_rate = int(dev.get("defaultSampleRate") or 48000)
                src_channels = max(1, int(dev.get("maxInputChannels") or 2))
                chunk_frames = max(256, int(src_rate * 0.02))  # ~20ms
                self.device_name = dev_name
                active_idx = int(dev["index"])
                self._level_tick = 0
                self.detector.reset()
                if self.on_device_changed:
                    try:
                        self.on_device_changed(dev_name)
                    except Exception:
                        pass

                def _cb(in_data, _frame_count, _time_info, _status):
                    if not self._running or self._stop_evt.is_set():
                        return (None, pyaudio.paComplete)
                    if self._paused or not in_data:
                        return (None, pyaudio.paContinue)
                    mono_16k = resample_pcm16_to_16k_mono(in_data, src_rate, src_channels)
                    if not mono_16k:
                        return (None, pyaudio.paContinue)
                    if getattr(self, "_interval_active", False):
                        self._interval_frames.append(mono_16k)
                    level, wav_bytes, started = self.detector.push(mono_16k)
                    self._level_tick += 1
                    if self.on_level and (self._level_tick % 5 == 0 or started):
                        try:
                            self.on_level(level)
                        except Exception:
                            pass
                    if wav_bytes is not None:
                        try:
                            self.on_utterance(wav_bytes)
                        except Exception:
                            pass
                    return (None, pyaudio.paContinue)

                stream = pa.open(
                    format=pyaudio.paInt16,
                    channels=src_channels,
                    rate=src_rate,
                    input=True,
                    input_device_index=active_idx,
                    frames_per_buffer=chunk_frames,
                    stream_callback=_cb,
                )
                stream.start_stream()

            _open_for_device(self._resolve_device(pa))

            # Non-blocking monitor loop: in "auto" mode, follow default output changes (e.g. headset/call join)
            while self._running and not self._stop_evt.wait(timeout=2.5):
                if self._preferred_device.lower() == "auto":
                    try:
                        cur_def = pa.get_default_wasapi_loopback()
                        if int(cur_def["index"]) != active_idx:
                            _open_for_device(cur_def)
                    except Exception:
                        pass
        except Exception as exc:
            self._running = False
            if self.on_error:
                self.on_error(f"Meeting audio error: {exc}")
        finally:
            if stream is not None:
                try:
                    stream.stop_stream()
                    stream.close()
                except Exception:
                    pass
            if pa is not None:
                with _PA_LOCK:
                    try:
                        pa.terminate()
                    except Exception:
                        pass

    def stop(self) -> None:
        with self._lock:
            self._running = False
            self._stop_evt.set()
            self.detector.reset()
            thr = self._thread
            self._thread = None
        if thr is not None and thr.is_alive() and thr is not threading.current_thread():
            thr.join(timeout=1.5)
