import io
import wave

import numpy as np

from veil.voice.audio import (
    BLOCK_SAMPLES,
    SAMPLE_RATE,
    LoopbackRecorder,
    MicRecorder,
    StreamingSileroVAD,
    VoiceDetector,
    pcm16_to_wav,
    resample_pcm16_to_16k_mono,
)
from veil.voice.stt import StreamingDictationStabilizer, wav_bytes_to_float32
from veil.voice.tts import VOICE_PRESETS, TextToSpeech, clean_speech_text, split_speech_clauses
from veil.voice.wake import match_wake_word


def test_vad_detects_speech_and_emits_wav():
    vad = VoiceDetector(rms_threshold=0.015, silence_ms=100, pre_roll_blocks=3)
    silence = (np.zeros(BLOCK_SAMPLES, dtype=np.int16)).tobytes()
    loud = (np.full(BLOCK_SAMPLES, 4000, dtype=np.int16)).tobytes()

    # Ambient silence should not trigger speech
    for _ in range(5):
        _, wav_out, started = vad.push(silence)
        assert wav_out is None
        assert started is False

    # 3 consecutive loud blocks start speech
    started_seen = False
    for _ in range(4):
        _, wav_out, started = vad.push(loud)
        started_seen = started_seen or started
        assert wav_out is None
    assert started_seen is True

    # Silence tail completes utterance and outputs valid WAV
    emitted = None
    for _ in range(8):
        _, wav_out, _ = vad.push(silence)
        if wav_out is not None:
            emitted = wav_out
            break

    assert emitted is not None
    with wave.open(io.BytesIO(emitted), "rb") as wf:
        assert wf.getnchannels() == 1
        assert wf.getframerate() == SAMPLE_RATE
        assert wf.getnframes() > 0


def test_clean_speech_text_strips_markdown():
    raw = "Done! Check [this link](https://example.com) and run `dir`.\n```python\nprint(1)\n```"
    cleaned = clean_speech_text(raw)
    assert "https://example.com" not in cleaned
    assert "`" not in cleaned
    assert "this link" in cleaned


def test_tts_lifecycle_clean():
    tts = TextToSpeech(enabled=True, engine="sapi", preset="jarvis")
    assert set(VOICE_PRESETS.keys()) == {"female", "male", "jarvis"}
    assert tts._resolved_edge_params()[0] == "en-GB-RyanNeural"
    tts.stop()
    tts.shutdown()


def test_wav_bytes_to_float32():
    wav_bytes = pcm16_to_wav((np.full(1600, 16384, dtype=np.int16)).tobytes(), SAMPLE_RATE)
    arr = wav_bytes_to_float32(wav_bytes, target_rate=16000)
    assert arr.dtype == np.float32
    assert arr.shape == (1600,)
    assert np.allclose(arr, 0.5, atol=1e-3)


def test_resample_48k_stereo_to_16k_mono():
    # 480 frames * 2 channels at 48kHz = 10ms -> 160 samples mono at 16kHz
    stereo_48k = np.full((480, 2), 8000, dtype=np.int16).tobytes()
    mono_16k = resample_pcm16_to_16k_mono(stereo_48k, src_rate=48000, src_channels=2)
    arr = np.frombuffer(mono_16k, dtype=np.int16)
    assert arr.shape == (160,)
    assert np.allclose(arr, 8000, atol=5)


def test_loopback_recorder_lifecycle():
    rec = LoopbackRecorder(on_utterance=lambda b: None)
    assert rec.is_running is False
    rec.stop()


def test_vad_customizable_silence_ms():
    vad = VoiceDetector(rms_threshold=0.012, silence_ms=1400)
    assert vad.silence_blocks == 70
    vad.set_options(silence_ms=2000)
    assert vad.silence_blocks == 100


def test_wake_word_default_and_custom_names():
    # Default "Veil" + phonetic alias "whale"
    m1 = match_wake_word("Hey Veil, open Chrome", wake_word="Veil", enabled=True)
    assert m1.matched is True and m1.wake_only is False and m1.command == "open Chrome"

    m_alias = match_wake_word("whale scroll down", wake_word="Veil", enabled=True)
    assert m_alias.matched is True and m_alias.command == "scroll down"

    # Custom user-chosen agent name ("Jarvis" / "Friday")
    m_jarvis = match_wake_word("Jarvis", wake_word="Jarvis", enabled=True)
    assert m_jarvis.matched is True and m_jarvis.wake_only is True and m_jarvis.command == ""

    m_friday = match_wake_word("Okay Friday open VS Code", wake_word="Friday", enabled=True)
    assert m_friday.matched is True and m_friday.command == "open VS Code"

    # Background speech without wake word is ignored
    m_bg = match_wake_word("can everyone see my screen right now", wake_word="Jarvis", enabled=True)
    assert m_bg.matched is False


def test_silero_vad_and_clause_splitting_and_barge_in_guard():
    silero = StreamingSileroVAD()
    assert silero.available is True
    chunk = (np.zeros(512, dtype=np.int16)).tobytes()
    prob = silero.push_pcm16(chunk)
    assert prob is not None and 0.0 <= prob <= 1.0

    clauses = split_speech_clauses("Opening Chrome now. Navigating directly to YouTube for you.", min_chars=15)
    assert len(clauses) == 2

    rec = MicRecorder(on_utterance=lambda b: None, use_silero=True)
    rec.set_speaking_guard(True, allow_barge_in=True)
    assert rec._paused is False and rec.detector._speaking_guard is True
    rec.set_speaking_guard(False, allow_barge_in=True)
    assert rec.detector._speaking_guard is False


def test_streaming_dictation_stabilizer_and_active_pcm():
    stab = StreamingDictationStabilizer()
    # Pass 1: single tentative word stays buffered
    assert stab.push_partial("hello") == ""
    # Pass 2: 'hello' agreed across 2 passes -> types immediately while user keeps speaking
    assert stab.push_partial("hello world") == "hello "
    # Pass 3: 'world' agreed across passes 2 and 3
    assert stab.push_partial("hello world how are") == "world "
    # Pass 4: 'how are' agreed across passes 3 and 4
    assert stab.push_partial("hello world how are you") == "how are "
    # Final flush appends trailing words cleanly
    assert stab.finalize("hello world how are you") == "you "

    vad = VoiceDetector(rms_threshold=0.012, silence_ms=200, use_silero=False)
    loud = (np.full(BLOCK_SAMPLES, 5000, dtype=np.int16)).tobytes()
    for _ in range(4):
        vad.push(loud)
    assert vad.active is True
    assert len(vad.active_pcm()) >= BLOCK_SAMPLES * 2 * 4


def test_whisper_custom_vocabulary_and_context_cleanup_dictation():
    from veil.voice.stt import build_whisper_prompt, cleanup_dictation

    p = build_whisper_prompt(
        agent_name="Friday",
        custom_vocabulary="Zymore, BoundaryWard, QWebChannel",
        active_window="Visual Studio Code",
    )
    assert "Friday" in p
    assert "BoundaryWard" in p and "QWebChannel" in p
    assert "Visual Studio Code" in p

    assert cleanup_dictation("um hello team please review", "Gmail - Compose") == "Hello team please review."
    assert cleanup_dictation("uh def compute_score.", "main.py - Visual Studio Code") == "def compute_score"


def test_tts_natural_breathing_waveform():
    from veil.voice.tts import synthesize_soft_breath

    breath = synthesize_soft_breath(sample_rate=24000, duration_ms=190, peak=0.022)
    assert breath.dtype == np.float32
    assert 4500 <= len(breath) <= 5200
    assert 0.0 < float(np.max(np.abs(breath))) <= 0.025


def test_tts_strips_slashes_paths_and_stt_defaults_english():
    from veil.voice.stt import SpeechToText

    raw = r"Opened C:\Users\mjay8\Downloads\report.pdf -> ready | {ok: true} / check www.example.com"
    cleaned = clean_speech_text(raw)
    assert "\\" not in cleaned
    assert "/" not in cleaned
    assert "|" not in cleaned
    assert "{" not in cleaned and "}" not in cleaned
    assert "->" not in cleaned
    assert "www.example.com" not in cleaned
    assert "report.pdf" in cleaned

    seen_kwargs: list[dict] = []

    class FakeModel:
        def transcribe(self, audio_np, **kwargs):
            seen_kwargs.append(kwargs)
            return [], None

    stt = SpeechToText(engine="faster-whisper", model_size="base")
    stt._model = FakeModel()
    stt._loaded_device = "cuda"

    audio = np.zeros(16000, dtype=np.float32)
    stt._transcribe_array(audio, final=True)
    stt._transcribe_array(audio, final=False)
    assert seen_kwargs[0]["language"] == "en"
    assert seen_kwargs[0]["beam_size"] == 1
    assert seen_kwargs[0]["vad_filter"] is False
    assert seen_kwargs[0]["temperature"] == 0.0
    assert seen_kwargs[1]["beam_size"] == 1


def test_hey_friday_custom_wake_word_and_voice_enrollment(tmp_path):
    import io
    import wave
    import numpy as np
    from veil.voice.wake import WakeEnrollmentStore, match_wake_word

    # "Hey Friday" and phonetic variants work out of the box
    m1 = match_wake_word("Hey Friday, open Chrome", "Friday", enabled=True)
    assert m1.matched and not m1.wake_only and m1.command == "open Chrome"

    m2 = match_wake_word("So hey Fri day", "Friday", enabled=True)
    assert m2.matched and m2.wake_only

    # Trained phonetic aliases work for any custom name
    m3 = match_wake_word("Jarvus open Spotify", "Jarvis", enabled=True, extra_aliases=["jarvus"])
    assert m3.matched and m3.command == "open Spotify"

    # Build synthetic 0.6s tone WAVs to simulate 5 spoken wake-word samples
    sr = 16000
    t = np.linspace(0.0, 0.6, int(sr * 0.6), endpoint=False, dtype=np.float32)
    sig = (0.3 * np.sin(2 * np.pi * 440.0 * t)).astype(np.float32)
    pcm16 = (sig * 32767.0).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm16.tobytes())
    sample_wav = buf.getvalue()

    store = WakeEnrollmentStore(path=tmp_path / "wake_enrollment.json")
    info = store.enroll_samples("Jarvis", [sample_wav] * 5, ["Jarvis", "Jarvus", "Hey Jarvis", "Jarvis", "Charvis"])
    assert info["samples"] == 5
    assert "jarvus" in info["aliases"]
    assert store.matches_audio("Jarvis", sample_wav) is True


def test_tts_fast_start_micro_chunking_and_startup_config(tmp_path):
    from veil.config import VeilConfig
    from veil.voice.tts import split_speech_clauses

    clauses = split_speech_clauses(
        "I opened Chrome for you, and now I am navigating to your dashboard right away.",
        fast_start=True,
    )
    assert len(clauses) >= 2
    assert len(clauses[0]) <= 55

    cfg_path = tmp_path / "config.json"
    cfg = VeilConfig(open_dashboard_on_start=False, tts_stream_live=True, wake_word_aliases=["jarvus"])
    cfg.save(cfg_path)
    loaded = VeilConfig.load(cfg_path)
    assert loaded.open_dashboard_on_start is False
    assert loaded.tts_stream_live is True
    assert loaded.wake_word_aliases == ["jarvus"]


def test_one_on_one_no_screen_mode_and_sherpa_manifest_and_zoneminder(monkeypatch, tmp_path):
    from veil.config import VeilConfig
    from veil.connectors.base import AgentTurn
    from veil.connectors.router import AgentRouter
    from veil.plugins import MARKETPLACE_CATALOG
    from veil.voice.model_pack import load_voice_manifest, tier_install_status

    # ZoneMinder plugin is in Marketplace catalog
    assert any(item["id"] == "zoneminder" for item in MARKETPLACE_CATALOG)

    # Tier 1 & Tier 2 sherpa-onnx manifest structure
    manifest = load_voice_manifest()
    t1_ids = {c["id"] for c in manifest["tiers"]["tier1_core"]["components"]}
    assert {"silero_vad", "smart_turn_v3_2", "nemotron_3_5_asr", "supertonic_3_tts", "webrtc_aec3"}.issubset(t1_ids)
    t2_ids = {c["id"] for c in manifest["tiers"]["tier2_studio"]["components"]}
    assert "zonos3_mini" in t2_ids
    status = tier_install_status(tmp_path)
    assert status["tiers"]["tier1_core"]["installed"] is False

    # 1-on-1 conversation mode skips screenshots even when agent_mode + continuous_screen_stream are on
    cfg = VeilConfig(
        provider="gemini",
        api_key="test-key",
        agent_mode=True,
        continuous_screen_stream=True,
        share_screen_in_conversation=False,
    )
    router = AgentRouter(cfg)
    try:
        captured = []
        monkeypatch.setattr(router, "_capture_shot", lambda: captured.append(1))
        monkeypatch.setattr(router, "_inspect_controls", lambda **kw: ("Chat", []))

        class FakeProv:
            id = "gemini"
            name = "Gemini"

            def plan_step(self, prompt, shot, ctx, history):
                assert not shot.jpeg_bytes and "no screenshot attached" in ctx.lower()
                return AgentTurn(reply="Pure 1-on-1 reply.", actions=[], done=True)

        monkeypatch.setattr(router, "select_provider", lambda: FakeProv())
        res = router.run_command("explain this architecture", source="Voice")
        assert "1-on-1" in res.reply
        assert captured == []
    finally:
        router.close()


def test_voice_profiles_lightweight_and_normal_under_2gb(monkeypatch):
    from veil.voice.model_pack import VOICE_PROFILES, install_voice_profile

    assert VOICE_PROFILES["lightweight"]["whisper_model"] == "base.en"
    assert VOICE_PROFILES["normal"]["whisper_model"] == "large-v3-turbo"
    assert VOICE_PROFILES["normal"]["tts_engine"] == "kokoro"
    assert VOICE_PROFILES["normal"]["download_mb"] <= 1250

    seen = []
    monkeypatch.setattr("faster_whisper.utils.download_model", lambda name: seen.append(("stt", name)))
    monkeypatch.setattr("veil.voice.tts.ensure_kokoro_models", lambda: seen.append(("tts", "kokoro")))

    msgs = []
    spec_norm = install_voice_profile("normal", progress_cb=msgs.append)
    assert spec_norm["id"] == "normal"
    assert seen == [("stt", "large-v3-turbo"), ("tts", "kokoro")]
    assert len(msgs) >= 2

    spec_light = install_voice_profile("lightweight")
    assert spec_light["id"] == "lightweight"
    assert spec_light["whisper_device"] == "cpu"


def test_whisper_hallucination_preserves_unicode_and_valid_replies():
    from veil.voice.stt import _is_whisper_hallucination

    assert _is_whisper_hallucination("thanks for watching") is True
    assert _is_whisper_hallucination("mbc 뉴스") is True
    assert _is_whisper_hallucination("you you you") is True
    # Valid replies & non-Latin scripts must NEVER be dropped
    assert _is_whisper_hallucination("thank you") is False
    assert _is_whisper_hallucination("नमस्ते वेइल") is False
    assert _is_whisper_hallucination("こんにちは") is False


def test_wake_word_no_everyday_false_positives():
    from veil.voice.wake import _candidate_forms, match_wake_word

    assert match_wake_word("Well I think we should go", "Veil").matched is False
    assert match_wake_word("Will you send the report", "Veil").matched is False
    assert match_wake_word("Pay the bill please", "Veil").matched is False
    assert match_wake_word("Hey Veil open Chrome", "Veil").matched is True
    # Empty/punctuation-only extra aliases must not inject 'veil' into custom wake words
    forms = _candidate_forms("Nova", extra_aliases=["", "!!!"])
    assert "veil" not in forms

