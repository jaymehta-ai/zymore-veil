"""Persistent configuration, profile.md management, and per-CLI permission mapping for Veil."""

from __future__ import annotations

import json
import os
import threading
from dataclasses import asdict, dataclass, field
from pathlib import Path

_CONFIG_LOCK = threading.RLock()


def default_config_dir() -> Path:
    appdata = os.environ.get("APPDATA")
    base = Path(appdata) if appdata else Path.home() / ".config"
    return base / "Veil"


def profile_md_path(config_dir: Path | None = None) -> Path:
    """Return the user-editable local profile.md path (%APPDATA%\\Veil\\profile.md)."""
    return (config_dir or default_config_dir()) / "profile.md"


def load_profile_md(config_dir: Path | None = None) -> str:
    """Read %APPDATA%\\Veil\\profile.md if present."""
    p = profile_md_path(config_dir)
    if p.is_file():
        try:
            return p.read_text(encoding="utf-8").strip()
        except OSError:
            return ""
    return ""


def save_profile_md(text: str, config_dir: Path | None = None) -> Path:
    """Atomically save %APPDATA%\\Veil\\profile.md."""
    p = profile_md_path(config_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text((text or "").strip() + ("\n" if (text or "").strip() else ""), encoding="utf-8")
    os.replace(tmp, p)
    return p


def normalize_permission_mode(mode: str) -> str:
    """Normalize legacy or current permission mode into 'auto' | 'review' | 'bypass'."""
    low = (mode or "auto").strip().lower()
    if low in {"bypass", "turbo", "full", "yolo"}:
        return "bypass"
    if low in {"review", "request_review", "manual", "ask"}:
        return "review"
    return "auto"


CLI_VOICE_PRESETS: dict[str, list[dict[str, str]]] = {
    "antigravity": [
        {"id": "", "label": "Default (Antigravity)"},
        {"id": "Puck", "label": "Puck — Upbeat & lively"},
        {"id": "Charon", "label": "Charon — Informative & calm"},
        {"id": "Kore", "label": "Kore — Firm & clear"},
        {"id": "Fenrir", "label": "Fenrir — Excitable & warm"},
        {"id": "Aoede", "label": "Aoede — Breezy & natural"},
        {"id": "Leda", "label": "Leda — Youthful & bright"},
        {"id": "Orus", "label": "Orus — Deep & steady"},
        {"id": "Zephyr", "label": "Zephyr — Bright & crisp"},
    ],
    "codex": [
        {"id": "", "label": "Default (Codex)"},
        {"id": "alloy", "label": "Alloy — Neutral & balanced"},
        {"id": "ash", "label": "Ash — Clear & conversational"},
        {"id": "ballad", "label": "Ballad — Warm & melodic"},
        {"id": "coral", "label": "Coral — Friendly & expressive"},
        {"id": "echo", "label": "Echo — Smooth & resonant"},
        {"id": "sage", "label": "Sage — Calm & thoughtful"},
        {"id": "shimmer", "label": "Shimmer — Soft & bright"},
        {"id": "verse", "label": "Verse — Dynamic & articulate"},
        {"id": "marin", "label": "Marin — Natural & clear"},
        {"id": "cedar", "label": "Cedar — Grounded & warm"},
    ],
    "claude_cli": [{"id": "", "label": "Dictation only (no spoken CLI voice)"}],
    "opencode_cli": [{"id": "", "label": "No built-in CLI voice"}],
}


def get_cli_voice_presets(provider_id: str) -> list[dict[str, str]]:
    pid = (provider_id or "antigravity").strip().lower()
    if pid == "auto":
        pid = "antigravity"
    return list(CLI_VOICE_PRESETS.get(pid, CLI_VOICE_PRESETS["antigravity"]))


def normalize_display_mode(mode: str) -> str:
    """Normalize legacy or current display access mode into 'hybrid' | 'off'."""
    low = (mode or "hybrid").strip().lower()
    if low in {"off", "offline", "disabled", "none"}:
        return "off"
    return "hybrid"


def resolve_cli_permission_flags(provider_id: str, permission_mode: str = "auto") -> list[str]:
    """Map Veil's unified permission level ('auto' | 'review' | 'bypass') to each CLI's native flags."""
    pid = (provider_id or "").strip().lower()
    lvl = normalize_permission_mode(permission_mode)

    if pid in {"antigravity", "agy"}:
        if lvl == "bypass":
            return ["--mode", "accept-edits", "--dangerously-skip-permissions"]
        if lvl == "review":
            return ["--mode", "plan"]
        return ["--mode", "auto"]

    if pid == "codex":
        if lvl == "bypass":
            return ["--yolo"]
        if lvl == "review":
            return ["--sandbox", "read-only", "--ask-for-approval", "on-request"]
        return ["--sandbox", "workspace-write", "--ask-for-approval", "on-request"]

    if pid in {"claude_cli", "claude"}:
        if lvl == "bypass":
            return ["--permission-mode", "bypassPermissions"]
        if lvl == "review":
            return ["--permission-mode", "default"]
        return ["--permission-mode", "auto"]

    if pid in {"opencode_cli", "opencode"}:
        if lvl == "review":
            return []  # OpenCode uses permissions: "ask" in opencode.json(c)
        return ["--auto"]

    return []


def clamp_effort(effort: str, supported: list[str] | tuple[str, ...]) -> str:
    """Clamp requested effort to the closest supported level (preferring lowest supported if 'low' is unsupported)."""
    clean = (effort or "low").strip().lower().replace("extra_high", "xhigh")
    levels = [str(x).strip().lower().replace("extra_high", "xhigh") for x in (supported or []) if str(x).strip()]
    if not levels:
        return clean if clean != "none" else "low"
    if clean in levels:
        return clean
    order = ("low", "medium", "high", "xhigh", "max", "ultra")
    for cand in order:
        if cand in levels:
            return cand
    return levels[0]


def format_cli_command_preview(
    provider_id: str,
    model: str = "",
    effort: str = "low",
    permission_mode: str = "auto",
    supported_efforts: list[str] | None = None,
) -> str:
    """Human-readable preview of the exact CLI flags resolved for Settings."""
    pid = (provider_id or "antigravity").strip().lower()
    if pid == "auto":
        pid = "antigravity"
    eff = clamp_effort(effort, supported_efforts or [])
    perm = resolve_cli_permission_flags(pid, permission_mode)
    parts: list[str] = []
    if pid == "antigravity":
        if model:
            parts.extend(["--model", model])
            if not any(model.lower().endswith(f"-{s}") for s in ("none", "low", "medium", "high", "xhigh", "max")):
                parts.extend(["--effort", eff])
        else:
            parts.extend(["--effort", eff])
        parts.extend(perm)
        return "agy " + " ".join(parts)
    if pid == "codex":
        if model:
            parts.extend(["-m", model])
        if supported_efforts is None or eff in supported_efforts:
            parts.extend(["-c", f"model_reasoning_effort={eff}"])
        parts.extend(perm)
        return "codex " + " ".join(parts)
    if pid == "claude_cli":
        if model:
            parts.extend(["--model", model])
        parts.extend(["--effort", eff, *perm])
        return "claude " + " ".join(parts)
    if pid == "opencode_cli":
        if model:
            parts.extend(["--model", model])
        parts.extend(perm)
        return "opencode " + " ".join(parts)
    return format_cli_permission_preview(pid, permission_mode)


def format_cli_permission_preview(provider_id: str, permission_mode: str = "auto") -> str:
    """Human-readable flag preview shown next to the Permission dropdown in Settings."""
    pid = (provider_id or "").strip().lower()
    lvl = normalize_permission_mode(permission_mode)
    flags = resolve_cli_permission_flags(pid, lvl)
    if flags:
        return " ".join(flags)
    if pid in {"opencode_cli", "opencode"} and lvl == "review":
        return "opencode.json permissions=ask"
    return "(handled by Veil approval gate)"


@dataclass
class VeilConfig:
    config_version: int = 10
    agent_name: str = "Veil"
    user_nickname: str = ""
    greet_on_start: bool = True

    # Provider & CLI settings
    provider: str = "auto"  # auto | antigravity | codex | claude_cli | opencode_cli | gemini | openai | openrouter | ollama
    model: str = ""
    fast_model: str = ""
    thinking_effort: str = "low"  # low (default) | medium | high | xhigh | max | ultra
    codex_profiles: list[dict[str, str]] = field(default_factory=list)
    codex_active_profile: str = ""
    codex_command_override: str = ""
    codex_auto_failover: bool = True
    agent_mode: bool = False
    api_key: str = ""
    ollama_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen2.5vl:7b"
    antigravity_mode: str = "auto"  # auto | agy_cli | sdk | conversation_service

    # Unified voice defaults: Local Voice ON by default for ALL providers (Codex, Claude, AGY, etc.)
    auto_start_voice: bool = True
    local_voice_enabled: bool = True
    voice_backend: str = "veil_local"  # veil_local | cli_native | auto
    wake_word_enabled: bool = False
    wake_word: str = ""
    wake_word_aliases: list[str] = field(default_factory=list)
    wake_grace_sec: int = 18
    conversation_mode: bool = True
    conversation_timeout_sec: int = 300
    conversation_warning_sec: int = 30
    stt_engine: str = "faster-whisper"  # faster-whisper | sherpa-parakeet | openai | gemini
    whisper_model: str = "base"
    whisper_device: str = "auto"
    custom_vocabulary: str = ""
    streaming_stt: bool = True
    dictation_mode: bool = False
    context_cleanup_dictation: bool = True
    clipboard_paste_dictation: bool = True
    vad_engine: str = "silero"  # silero | rms
    vad_rms_threshold: float = 0.006
    vad_silence_ms: int = 1000  # 1.0s silence auto-submit in Mic ON + Sound OFF mode
    sound_enabled: bool = True  # Mic ON + Sound ON = Two-Way Live; Sound OFF = One-Way Subtitles Only
    cli_voice: str = ""  # Selected native CLI voice preset (e.g., Puck/Kore/Charon for agy, alloy/sage for codex)
    barge_in_enabled: bool = True
    tts_enabled: bool = True
    speech_mode: str = "all"  # all | questions_only | silent
    tts_engine: str = "edge"  # edge | kokoro | elevenlabs | chatterbox | sapi | fast | off
    tts_preset: str = "male"
    tts_voice: str = "en-US-AndrewMultilingualNeural"
    kokoro_voice: str = "am_adam"
    elevenlabs_api_key: str = ""
    elevenlabs_voice_id: str = "JBFqnCBsd6RMkjVDRZzb"
    tts_rate: int = 1
    tts_natural_breathing: bool = True
    tts_stream_live: bool = True
    tts_output_device: str = "auto"  # "auto" (Windows default) or exact playback device name (e.g., headphones)
    voice_profile: str = "lightweight"

    # CallVeil phone remote
    callveil_enabled: bool = True
    callveil_url: str = "https://callveil.zymore.tech"
    callveil_device_id: str = ""
    callveil_secret: str = ""
    away_phone_alerts: bool = False
    callveil_notify_mode: str = "call"  # call | notify

    # Personal Context (synced with %APPDATA%\Veil\profile.md)
    profile_first_name: str = ""
    profile_last_name: str = ""
    profile_email: str = ""
    profile_phone: str = ""
    personal_context: str = ""

    # Display Access (2 modes: 'hybrid' | 'off') & Meet Mode
    execution_mode: str = "hybrid"  # hybrid | off
    use_som_overlay: bool = True
    listen_meeting_audio: bool = False
    meet_audio_device: str = "auto"  # "auto" or exact WASAPI loopback device name
    allow_internal_browser: bool = False
    show_browser_pane: bool = False
    enable_cdp: bool = True
    cdp_port: int = 9222
    history_window: int = 20
    low_token_mode: bool = True
    save_screenshots_in_history: bool = False
    redact_pii_in_history: bool = True

    # Window, display, stealth, permissions & updates
    target_monitor: int = 1
    hotkey: str = "Ctrl+Space"
    stealth_capture: bool = True
    start_hidden: bool = False
    open_dashboard_on_start: bool = True
    dashboard_width: int = 980
    dashboard_height: int = 700
    workspace_dir: str = ""
    recent_workspaces: list[str] = field(default_factory=list)
    ui_style: str = "obsidian"
    bar_style: str = "pet"
    conversation_steps_mode: str = "default"  # default | verbose
    show_subtitles: bool = False  # Optional live subtitle pill above companion (off when idle)
    one_way_subtitles: bool = False  # Speak -> show replies only as subtitles above companion (no spoken TTS)
    permission_mode: str = "auto"  # auto | review | bypass
    confirm_risky_actions: bool = True
    hardware_override_pause: bool = True
    max_agent_steps: int = 12
    bar_x: int | None = None
    bar_y: int | None = None
    update_manifest_url: str = "https://api.github.com/repos/jaymehta-ai/zymore-veil/releases/latest"
    auto_check_updates: bool = True
    terms_accepted: bool = False

    @property
    def display_access_enabled(self) -> bool:
        return normalize_display_mode(self.execution_mode) != "off"

    @classmethod
    def load(cls, path: Path | None = None) -> "VeilConfig":
        with _CONFIG_LOCK:
            target = path or (default_config_dir() / "config.json")
            bak = target.with_suffix(".json.bak")
            raw = None
            for candidate in (target, bak):
                if not candidate.exists():
                    continue
                try:
                    parsed = json.loads(candidate.read_text(encoding="utf-8"))
                    if isinstance(parsed, dict):
                        raw = parsed
                        break
                except (OSError, json.JSONDecodeError):
                    continue
            if raw is None:
                return cls()
            valid_fields = set(cls.__dataclass_fields__)
            filtered = {k: v for k, v in raw.items() if k in valid_fields}
            cfg = cls(**filtered)
            # Stealth MUST always start ON whenever Veil is reopened (in-session toggle OFF is temporary).
            cfg.stealth_capture = True
            cfg.execution_mode = normalize_display_mode(cfg.execution_mode)
            cfg.permission_mode = normalize_permission_mode(cfg.permission_mode)
            csm = str(getattr(cfg, "conversation_steps_mode", "default") or "default").strip().lower()
            cfg.conversation_steps_mode = "verbose" if csm == "verbose" else "default"
            if cfg.voice_backend not in {"auto", "cli_native", "veil_local"}:
                cfg.voice_backend = "auto"
            if raw.get("config_version", 1) < 10:
                # Upgrade cleanly: Local Voice ON by default for all providers, TTS & natural breathing ON
                cfg.local_voice_enabled = True
                cfg.voice_backend = "veil_local"
                cfg.tts_enabled = True
                cfg.tts_natural_breathing = True
                if cfg.tts_preset not in {"female", "male", "jarvis"}:
                    cfg.tts_preset = "male"
                cfg.config_version = 10
                try:
                    cfg.save(target)
                except OSError:
                    pass
            return cfg

    @property
    def effective_wake_word(self) -> str:
        return (self.wake_word or "").strip() or (self.agent_name or "").strip() or "Veil"

    @property
    def display_user_name(self) -> str:
        """Best display name for greetings and profile header."""
        return self.resolve_preferred_address()

    def resolve_preferred_address(self, config_dir: Path | None = None) -> str:
        """Resolve a short clean display name/address (<=3 words, <=30 chars, zero bio text)."""
        import re

        def _clean_short(raw: str) -> str:
            # Split at bio/clause delimiters without truncating honorifics like "Mr.", "Mrs.", "Ms.", "Dr.", "Prof."
            orig = re.sub(r"\([^)]*\)", "", str(raw or "")).strip().strip("\"'")
            orig = re.split(
                r"(?<!\bMr)(?<!\bMrs)(?<!\bMs)(?<!\bDr)(?<!\bProf)\.|[,;|\n—–]|(?<=\s)-(?=\s)",
                orig,
                maxsplit=1,
            )[0].strip()
            s_clean = " ".join(orig.split())
            if not s_clean:
                return ""
            words = s_clean.split()
            if len(words) > 3:
                words = words[:2]
            out = " ".join(words)
            if len(out) > 30:
                out = out[:30].rsplit(" ", 1)[0].strip() or out[:30].strip()
            # Reject obvious non-name fragments (file paths, URLs, resume lines)
            if any(ch in out for ch in ("/", "\\", "_", "@")):
                return ""
            return out

        for cand in (self.user_nickname,):
            cleaned = _clean_short(cand)
            if cleaned:
                return cleaned

        md = load_profile_md(config_dir)
        if md:
            preferred_keys = {"preferred name", "address me as", "address as", "call me", "address", "nickname"}
            fallback_name = ""
            for raw_ln in md.splitlines():
                ln = raw_ln.strip().lstrip("-*# ").strip()
                if ":" not in ln:
                    continue
                k, v = ln.split(":", 1)
                kl = k.strip().lower()
                if kl in preferred_keys:
                    cleaned = _clean_short(v)
                    if cleaned:
                        return cleaned
                elif kl == "name" and not fallback_name:
                    cleaned = _clean_short(v)
                    if cleaned:
                        fallback_name = cleaned
            if fallback_name:
                return fallback_name

        return _clean_short(self.profile_first_name)

    def resolve_codex_target(self) -> tuple[str, str, str]:
        active = (self.codex_active_profile or "").strip()
        global_cmd = (self.codex_command_override or "").strip()
        if active:
            for item in (self.codex_profiles or []):
                if not isinstance(item, dict):
                    continue
                if str(item.get("name") or "").strip().lower() == active.lower():
                    name = str(item.get("name") or "").strip()
                    slug = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in name.lower()).strip("-") or "acct"
                    home_dir = str(item.get("codex_home") or "").strip() or str(
                        default_config_dir() / "codex_profiles" / slug
                    )
                    cmd = str(item.get("command") or "").strip() or global_cmd
                    return name, home_dir, cmd
        return "", "", global_cmd

    def active_listen_timeout_sec(self) -> int:
        if self.conversation_mode:
            return max(30, int(self.conversation_timeout_sec or 300))
        return max(5, int(self.wake_grace_sec or 18))

    def save(self, path: Path | None = None) -> Path:
        with _CONFIG_LOCK:
            target = path or (default_config_dir() / "config.json")
            target.parent.mkdir(parents=True, exist_ok=True)
            self.execution_mode = normalize_display_mode(self.execution_mode)
            self.permission_mode = normalize_permission_mode(self.permission_mode)
            csm = str(getattr(self, "conversation_steps_mode", "default") or "default").strip().lower()
            self.conversation_steps_mode = "verbose" if csm == "verbose" else "default"
            data = asdict(self)
            # Always persist stealth_capture=True so reopening Veil always starts with meeting stealth ON.
            data["stealth_capture"] = True
            payload = json.dumps(data, indent=2)
            if target.exists():
                try:
                    existing = target.read_text(encoding="utf-8")
                    if existing.strip():
                        target.with_suffix(".json.bak").write_text(existing, encoding="utf-8")
                except OSError:
                    pass
            tmp = target.with_suffix(".json.tmp")
            tmp.write_text(payload, encoding="utf-8")
            os.replace(tmp, target)
            return target

    def format_personal_context(self, config_dir: Path | None = None) -> str:
        """Return user personal context from %APPDATA%\\Veil\\profile.md (falling back to config fields)."""
        md = load_profile_md(config_dir)
        parts: list[str] = []
        full_name = " ".join(
            x.strip() for x in (self.profile_first_name, self.profile_last_name) if (x or "").strip()
        ).strip()
        if self.user_nickname.strip():
            parts.append(f"Preferred Name: {self.user_nickname.strip()}")
        if full_name:
            parts.append(f"Full Name: {full_name}")
        if self.profile_email.strip():
            parts.append(f"Email: {self.profile_email.strip()}")
        if self.profile_phone.strip():
            parts.append(f"Phone: {self.profile_phone.strip()}")

        notes = md or (self.personal_context or "").strip()
        if not parts and not notes:
            return ""
        lines = ["[User Profile]"]
        if parts:
            lines.append(" | ".join(parts))
        if notes:
            lines.append(notes)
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
