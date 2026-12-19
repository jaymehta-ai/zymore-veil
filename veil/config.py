"""Persistent configuration for Veil."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path


def default_config_dir() -> Path:
    appdata = os.environ.get("APPDATA")
    base = Path(appdata) if appdata else Path.home() / ".config"
    return base / "Veil"


@dataclass
class VeilConfig:
    config_version: int = 6
    agent_name: str = "Veil"
    wake_word_enabled: bool = True
    wake_word: str = ""  # Blank = automatically use agent_name
    wake_grace_sec: int = 18  # Seconds Veil stays awake for follow-ups when conversation_mode is off
    conversation_mode: bool = True  # Continuous listening conversation mode after waking
    conversation_timeout_sec: int = 300  # 5-minute idle countdown before returning to wake-word standby
    conversation_warning_sec: int = 30  # Warn user before shutting down continuous listening

    provider: str = "auto"  # auto | codex | claude_cli | opencode_cli | antigravity | gemini | openai | openrouter | ollama
    model: str = ""
    fast_model: str = ""  # Optional Tier-1 lightweight model (e.g. gemini-2.5-flash) for routine steps
    thinking_effort: str = "medium"  # low | medium | high | extra_high
    agent_mode: bool = False  # Continuous autonomous screen-capture loop until task completes
    api_key: str = ""
    ollama_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen2.5vl:7b"
    antigravity_mode: str = "auto"  # auto | agy_cli | sdk | conversation_service

    # Voice (STT & TTS)
    stt_engine: str = "faster-whisper"  # faster-whisper | openai | gemini
    whisper_model: str = "base"  # tiny | base | base.en | small | medium | distil-large-v3 | large-v3-turbo
    whisper_device: str = "auto"  # auto | cpu | cuda
    custom_vocabulary: str = ""  # Comma-separated custom glossary terms for Whisper STT
    streaming_stt: bool = True
    dictation_mode: bool = False
    context_cleanup_dictation: bool = True  # App-aware formatting & casing cleanup
    clipboard_paste_dictation: bool = True  # Fast save->paste->restore for longer chunks
    vad_engine: str = "silero"  # silero | rms
    vad_rms_threshold: float = 0.012
    vad_silence_ms: int = 1150
    barge_in_enabled: bool = True
    tts_enabled: bool = True
    speech_mode: str = "all"  # all (Full Convo) | questions_only (Quiet actions, speak only if asking) | silent (Complete mute)
    tts_engine: str = "edge"  # elevenlabs | chatterbox | edge | kokoro | sapi | fast | off
    tts_preset: str = "jarvis"  # female | male | jarvis | custom
    tts_voice: str = "en-GB-RyanNeural"
    kokoro_voice: str = "bm_george"
    elevenlabs_api_key: str = ""
    elevenlabs_voice_id: str = "JBFqnCBsd6RMkjVDRZzb"  # George (expressive warm British AI)
    tts_rate: int = 1  # -10..10 for SAPI
    tts_natural_breathing: bool = True  # Soft intake breaths & natural pauses between sentences

    # Personal Context & Autofill Profile (shared with attached CLIs)
    profile_first_name: str = ""
    profile_last_name: str = ""
    profile_email: str = ""
    profile_phone: str = ""
    personal_context: str = ""

    # Vision, Screenshot Quality, Meeting audio & context
    screenshot_quality: str = "balanced"  # eco (960px/65) | balanced (1280px/80) | sharp (1600px/88)
    use_som_overlay: bool = True
    continuous_screen_stream: bool = False  # Background 2.5 FPS ring buffer for instant live visual context
    screen_stream_fps: float = 2.5  # 2-3 FPS default live capture rate when streaming screen to CLI
    delta_uia_trees: bool = True  # Send changed UIA elements between consecutive steps
    listen_meeting_audio: bool = False
    allow_internal_browser: bool = False  # User toggle allowing Veil to act inside its built-in browser
    show_browser_pane: bool = False  # Whether the built-in browser pane opens beside the workspace chat
    enable_cdp: bool = True  # Attach to external Chrome/Edge CDP debugging port when open
    cdp_port: int = 9222
    history_window: int = 20
    low_token_mode: bool = True
    save_screenshots_in_history: bool = True
    redact_pii_in_history: bool = True

    # Window, display, stealth, safety & updates
    target_monitor: int = 1
    hotkey: str = "Ctrl+Space"
    stealth_capture: bool = True
    start_hidden: bool = False
    permission_mode: str = "auto"  # turbo | auto | request_review
    confirm_risky_actions: bool = True
    hardware_override_pause: bool = True  # Abort loop immediately if physical mouse/double-Esc intervenes
    max_agent_steps: int = 12
    max_agent_minutes: int = 60  # Up to 60-minute continuous autonomous missions in Agent Mode
    bar_x: int | None = None
    bar_y: int | None = None
    update_manifest_url: str = "https://api.github.com/repos/jaymehta-ai/zymore-veil/releases/latest"
    auto_check_updates: bool = True

    @classmethod
    def load(cls, path: Path | None = None) -> "VeilConfig":
        target = path or (default_config_dir() / "config.json")
        if not target.exists():
            return cls()
        try:
            raw = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return cls()
        if not isinstance(raw, dict):
            return cls()
        valid_fields = {f for f in cls.__dataclass_fields__}
        filtered = {k: v for k, v in raw.items() if k in valid_fields}
        cfg = cls(**filtered)
        # Upgrade older configs once to fluent Edge neural voice, Silero VAD & GitHub updater defaults.
        if raw.get("config_version", 1) < 6:
            if cfg.tts_engine == "sapi":
                cfg.tts_engine = "edge"
            if not cfg.tts_voice:
                cfg.tts_voice = "en-GB-OliverNeural"
            if cfg.whisper_model == "small" and raw.get("config_version", 1) == 2:
                cfg.whisper_model = "base"
            if raw.get("config_version", 1) < 4 and cfg.vad_silence_ms < 700:
                cfg.vad_silence_ms = 900
            if not cfg.update_manifest_url:
                cfg.update_manifest_url = "https://api.github.com/repos/jaymehta-ai/zymore-veil/releases/latest"
            cfg.config_version = 6
            try:
                cfg.save(target)
            except OSError:
                pass
        return cfg

    @property
    def effective_wake_word(self) -> str:
        return (self.wake_word or "").strip() or (self.agent_name or "").strip() or "Veil"

    def active_listen_timeout_sec(self) -> int:
        """Return active listening window in seconds (5 min in conversation mode)."""
        if self.conversation_mode:
            return max(30, int(self.conversation_timeout_sec or 300))
        return max(5, int(self.wake_grace_sec or 18))

    def screenshot_profile(self) -> tuple[int, int]:
        """Return (max_edge, jpeg_quality) based on screenshot_quality & low_token_mode."""
        q = (self.screenshot_quality or "balanced").lower().strip()
        if q == "sharp":
            return (1600, 88)
        if q == "eco":
            return (960, 65)
        # balanced (default) gives sharp text/icons without burning excessive tokens
        return (1280, 78) if self.low_token_mode else (1440, 84)

    def save(self, path: Path | None = None) -> Path:
        target = path or (default_config_dir() / "config.json")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        return target

    def format_personal_context(self) -> str:
        """Build a concise user profile & personal context block for attached CLIs and autofill."""
        parts: list[str] = []
        full_name = " ".join(
            x.strip() for x in (self.profile_first_name, self.profile_last_name) if (x or "").strip()
        ).strip()
        if self.profile_first_name.strip():
            parts.append(f"First Name: {self.profile_first_name.strip()}")
        if self.profile_last_name.strip():
            parts.append(f"Last Name: {self.profile_last_name.strip()}")
        if full_name:
            parts.append(f"Full Name: {full_name}")
        if self.profile_email.strip():
            parts.append(f"Email: {self.profile_email.strip()}")
        if self.profile_phone.strip():
            parts.append(f"Phone: {self.profile_phone.strip()}")
        notes = (self.personal_context or "").strip()
        if not parts and not notes:
            return ""
        lines = ["[User Personal Profile & Context — autofill forms with these details when relevant]"]
        if parts:
            lines.append(" | ".join(parts))
        if notes:
            lines.append(f"Personal Context: {notes}")
        return "\n".join(lines)

    def resolve_api_key(self, provider: str) -> str:
        if self.api_key.strip():
            return self.api_key.strip()
        env_map = {
            "openai": "OPENAI_API_KEY",
            "gemini": "GEMINI_API_KEY",
            "openrouter": "OPENROUTER_API_KEY",
        }
        env_name = env_map.get(provider, "")
        return os.environ.get(env_name, "").strip() if env_name else ""
