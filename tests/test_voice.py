"""Tests for optional local voice helpers (only imported when explicitly used)."""

from __future__ import annotations

import numpy as np

from veil.voice.audio import pcm16_to_wav, resample_pcm16_to_16k_mono
from veil.voice.wake import match_wake_word


def test_audio_resampler_and_wav_roundtrip():
    # 48kHz stereo 100ms -> 16kHz mono 1600 samples
    stereo_48k = np.zeros((4800, 2), dtype=np.int16).tobytes()
    mono_16k = resample_pcm16_to_16k_mono(stereo_48k, src_rate=48000, src_channels=2)
    assert len(mono_16k) == 1600 * 2
    wav = pcm16_to_wav(mono_16k, sample_rate=16000)
    assert wav.startswith(b"RIFF")


def test_wake_word_matching():
    res = match_wake_word("Hey Veil open notes", "Veil", enabled=True)
    assert res.matched is True
    assert "open notes" in res.command.lower()
    miss = match_wake_word("random background speech", "Veil", enabled=True)
    assert miss.matched is False


def test_loopback_recorder_device_selection_and_enumeration():
    from veil.voice.audio import LoopbackRecorder, list_loopback_devices

    rec = LoopbackRecorder(on_utterance=lambda _b: None, device_name="auto")
    assert rec.preferred_device == "auto"
    rec.set_device("Speakers (USB Audio) [Loopback]")
    assert rec.preferred_device == "Speakers (USB Audio) [Loopback]"
    devices = list_loopback_devices()
    assert isinstance(devices, list)
