# Veil — Technical Specification (v0.2.1)

**Project:** Veil (`veil-desktop`)  
**Publisher:** Zymore Technologies / Zymore Labs  
**Repository:** https://github.com/jaymehta-ai/zymore-veil  
**Download:** https://github.com/jaymehta-ai/zymore-veil/releases/download/v0.2.1/VeilSetup-0.2.1.exe  
**License:** Zymore Source-Available Personal Non-Commercial License (v1.0) — see [`LICENSE`](LICENSE)

---

## 1. Purpose & Design Goals

Veil is a Windows-native, two-way voice and vision desktop AI copilot engineered around three systems constraints:

1. **Hardware-Level Capture Stealth:** Every visible surface (floating bar, Set-of-Mark overlays, settings window, activity dashboard, confirmation prompt, and Meet HUD) must stay invisible to screen shares and display recordings (Discord, Google Meet, Microsoft Teams, Zoom, OBS) while remaining crisp and interactive locally.
2. **Low-Latency Voice & Local Dispatch:** Speech-to-text, wake-word detection, voice barge-in, and deterministic OS actions (app launching, scrolling, numbered UI clicking, stealth toggles) must execute locally without cloud round-trips whenever possible.
3. **Direct Windows-Native Control:** Inspect UI elements and synthesize input through in-process Windows COM APIs (`IUIAutomation`) and `SendInput` rather than spawning intermediate shells (`PowerShell` or `cmd.exe`).

---

## 2. System Architecture Overview

```text
Mic Audio (16kHz PCM) ──▶ Silero v6 VAD ──▶ faster-whisper (CUDA float16 / CPU int8)
                                                      │
WASAPI Loopback ──────▶ 16kHz Mono Resampler ─────────┼──▶ Wake / Command Gate (wake.py)
                                                      ▼
Screen (mss) + UIA COM (IUIAutomation) ──▶ AgentRouter (connectors/router.py)
                                              │
                 ┌────────────────────────────┼────────────────────────────┐
                 ▼                            ▼                            ▼
        Local Fast-Path             AI Brain Connectors             Meet Copilot Mode
    (local_commands.py +          (Codex CLI JSON-RPC /             (MEET_AGENT.md +
     Win32 Input / Registry)       Antigravity / Gemini /            translucent HUD)
                                   OpenAI / OpenRouter /
                                   Ollama qwen2.5vl)
                 │                            │
                 └──────────────┬─────────────┘
                                ▼
              Permission Gate (turbo / auto / request_review)
                                │
                                ▼
         Win32 SendInput / UIA Invoke + Neural TTS (Edge / Kokoro / SAPI)
```

---

## 3. Core Subsystem Specifications

### 3.1 Capture Stealth & Windowing (`veil/win32/stealth.py`, `veil/win32/dpi.py`, `veil/ui/`)

| Surface | Module | Function |
|---|---|---|
| Floating Dynamic Island pill | `veil/ui/bar.py`, `veil/ui/island_html.py` | Clean borderless pill (no outer rectangular shadow halos) with live status, mic/meet/stealth/dictate controls, inline waveform, and above-bar subtitles |
| Set-of-Mark (`SoM`) overlay | `veil/ui/overlay.py` | Numbered click badges `[1..N]` projected over discovered interactive controls |
| Translucent Meet Copilot HUD | `veil/ui/meet_window.py`, `veil/ui/meet_html.py` | Scannable live answer cards driven by WASAPI speaker loopback |
| Antigravity-Style Workspace & Browser | `veil/ui/dashboard.py`, `veil/ui/dashboard_html.py`, `veil/ui/browser_pane.py` | Full workspace shell (`_` / `□` / `×` & resize grip), inline Model Switcher & Permission selector, Running/Idle threads with collapsible step accordions, Automations (Macros), Full-Page Plugins Hub (`Marketplace` + `Installed`), persistent Chat Dictation, and docked Chromium pane with `Veil Control` toggle |
| Settings & Live Auto-Updater | `veil/ui/settings.py`, `veil/ui/settings_html.py`, `veil/updater.py` | Voice preset selector, GPU/CPU Whisper config, monitor selector, hotkey, and streaming auto-updater with live MB/`%` progress & silent restart |
| Risky Action Gate | `veil/ui/approval.py` | Interactive confirmation modal before destructive or external side-effecting steps |

- **Display Affinity Enforcement:** `set_capture_excluded(hwnd, excluded=True)` calls Win32 `SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE)` (`0x00000011`) and immediately reads back `GetWindowDisplayAffinity` to confirm Windows 10 (2004+) / Windows 11 accepted the affinity.
- **DPI & Multi-Monitor Targeting:** `ensure_dpi_aware()` initializes per-monitor DPI awareness before creating Qt/Win32 windows. `target_monitor` (`1..N`) binds screen capture and coordinate normalization (`0..1000` logical space) to the selected display.
- **Background Tray & Hotkey:** Minimizes completely to the Windows system tray (`start_hidden` or `hide`) and toggles visibility via the configurable global hotkey (default `Ctrl+Space`).

### 3.2 Two-Way Audio, VAD, Streaming STT & TTS (`veil/voice/`)

- **Audio Capture (`veil/voice/audio.py`):**
  - Captures microphone PCM at `16,000 Hz`, mono, `16-bit` (`BLOCK_SAMPLES = 320`, `20 ms` frames).
  - Runs `StreamingSileroVAD` (`512`-sample window + `64`-sample context) for speech probability estimation with adaptive RMS fallback (`vad_rms_threshold = 0.012`), configurable end-of-speech pause (`vad_silence_ms = 650`), and barge-in interruption (`barge_in_enabled = True`).
  - Captures system output audio via Windows WASAPI loopback (`PyAudioWPatch`) and resamples multi-channel output (`resample_pcm16_to_16k_mono`) using fast integer-multiple decimation (e.g., `48 kHz -> 16 kHz`) or linear interpolation.
- **Speech-to-Text (`veil/voice/stt.py`):**
  - Primary engine: `faster-whisper` with automatic NVIDIA CUDA 12 DLL path discovery (`register_cuda_dlls()` scanning both `venv` and PyInstaller `_internal/nvidia/*/bin`), selecting CUDA (`float16`) when available or CPU (`int8`) fallback.
  - Supports streaming chunk snapshots (`streaming_stt = True`), live cursor dictation (`dictation_mode`), configurable model tier (`tiny`, `base`, `base.en`, `small`, `medium`, `distil-large-v3`), and cloud fallback (`openai`, `gemini`).
- **Text-to-Speech (`veil/voice/tts.py`):**
  - Supports Microsoft `edge-tts` neural voices (presets `jarvis`, `male`, `female`, `custom`; default `en-GB-OliverNeural`), offline `kokoro-onnx` (`bm_george`), and Windows SAPI.
  - Any spoken user onset during TTS playback immediately interrupts speech output (`< 200 ms` barge-in target path via streaming VAD).
- **Wake Word & Continuous Conversation Mode (`veil/voice/wake.py`, `veil/ui/app.py`):**
  - Customizable `agent_name` and `wake_word` (defaulting to `agent_name`).
  - With `conversation_mode = True` (default), waking activates a continuous listening session governed by a `5:00` (`conversation_timeout_sec = 300`) idle countdown shown live in the Dynamic Island pill; active speech or assistant replies reset the countdown back to `5:00`, a spoken/pill warning triggers at `conversation_warning_sec = 30` seconds left before shutting off, and expiry returns the mic cleanly to wake-word standby.

### 3.3 OS Grounding, Fast-Path Dispatch & Reasoning Router (`veil/win32/`, `veil/connectors/`)

- **Zero-LLM Fast Path (`veil/connectors/local_commands.py`):**
  - Executes deterministic commands locally without invoking any LLM: OS app launches (`open chrome`, `open notepad`, `open downloads`), URL navigation (`resolve_web_url`), viewport scrolling, `show numbers` + `click <N>`, key combos, and window stealth/hide/mute toggles.
- **In-Process UI Automation & Screen Capture (`veil/win32/uia.py`, `veil/win32/screen.py`):**
  - Queries live focused windows and visible interactive controls (`UIA_BUTTON`, `UIA_EDIT`, `UIA_HYPERLINK`, `UIA_MENUITEM`, `UIA_TABITEM`, etc.) using cached in-process `IUIAutomation` COM interfaces and `Invoke` / `Toggle` patterns—never spawning external shells.
  - Captures display frames through `mss` with three configurable bandwidth/detail profiles (`eco`, `balanced`, `sharp`).
- **Direct OS Registry App Launching & Input (`veil/win32/input.py`):**
  - Resolves installed Windows executables directly from App Paths registry keys and Start Menu shortcuts, bypassing shell command resolution.
  - Synthesizes mouse and keyboard events via DPI-aware `SendInput` (`MOUSEEVENTF_VIRTUALDESK | MOUSEEVENTF_ABSOLUTE` for multi-monitor virtual desktop coordinates and Unicode / virtual-key scancodes).
- **AI Brain Connectors (`veil/connectors/`):**
  - `codex.py`: Auto-detects an existing OpenAI Codex CLI session (`codex.exe` / `@openai/codex`) and communicates over stdio JSON-RPC.
  - `antigravity.py`: Connects to Google Antigravity via `agy` CLI, `google-antigravity` Python SDK, or `ConversationService`.
  - `openai_compat.py`: Supports direct REST inference via Google Gemini, OpenAI, OpenRouter, and local Ollama vision models (`qwen2.5vl:7b`).
- **Context, Prompting & Safety (`router.py`, `AGENT.md`, `MEET_AGENT.md`, `config.py`):**
  - **Session Memory:** Maintains ephemeral in-session turn context (`_session_tasks` deque + short turn history); clears immediately on `"new task"` or process termination.
  - **Permission Tiers:** Supports `turbo`, `auto`, and `request_review`, plus explicit confirmation prompts (`confirm_risky_actions`) before risky actions (messaging, deleting files, form submission, purchases) and prompt-injection separation for on-screen text and overheard meeting audio.

---

## 4. Configuration Schema (`%APPDATA%\Veil\config.json`)

Veil persists settings in `%APPDATA%\Veil\config.json` (`config_version: 6`) via `VeilConfig` (`veil/config.py`). Key configuration groups:
- **Identity & Wake:** `agent_name`, `wake_word_enabled`, `wake_word`, `wake_grace_sec`, `conversation_mode`, `conversation_timeout_sec`, `conversation_warning_sec`
- **Provider:** `provider` (`auto` | `codex` | `claude_cli` | `opencode_cli` | `antigravity` | `gemini` | `openai` | `openrouter` | `ollama`), `model`, `api_key`, `ollama_url`, `ollama_model`, `antigravity_mode`
- **Voice:** `stt_engine`, `whisper_model`, `whisper_device`, `streaming_stt`, `dictation_mode`, `vad_engine`, `vad_silence_ms`, `barge_in_enabled`, `tts_engine`, `tts_preset`, `tts_voice`, `kokoro_voice`
- **Vision & Privacy:** `screenshot_quality`, `use_som_overlay`, `listen_meeting_audio`, `low_token_mode`, `save_screenshots_in_history`, `redact_pii_in_history`
- **Window, Plugins, Browser & Safety:** `target_monitor`, `hotkey`, `stealth_capture`, `start_hidden`, `allow_internal_browser`, `show_browser_pane`, `update_manifest_url`, `auto_check_updates`, `permission_mode`, `confirm_risky_actions`, `max_agent_steps` (`plugins.json` stored alongside `config.json`)

---

## 5. Verification, Packaging & Distribution

| Artifact / Check | Observed Specification |
|---|---|
| Automated Test Suite (`tests/`) | `50 passed in 40.60s` + `test_non_visual_chat_skips_screenshot_capture` (`1 passed in 1.34s`, `51` total passing) covering Win32 DPI/display specs, delta UIA trees, CDP fallback, connectors (`codex`, `claude_cli`, `opencode_cli`, `antigravity`), no-screenshot chat fast-path, Pin-Reference mode, Tier-1/Tier-2 escalation, macros, universal plugins, built-in browser gating, updater hydration fix, Conversation Mode 5-minute countdown/warning, continuous Chat Dictate, and UI controls |
| Frozen Binary (`Veil.spec`) | Built with PyInstaller `6.22.3` (Python `3.12.6`, `PySide6.QtWebEngineWidgets` + `QtWebChannel` + CUDA 12 DLLs); `dist\Veil\Veil.exe` (`14,220,962` bytes), verified clean startup under Windows 11 (`ProcessAlive=True`, `MainWindowTitle=Veil`) |
| Standalone Installer (`installer/veil.iss`) | Compiled via Inno Setup (`162.641 sec`) into `VeilSetup-0.2.2.exe` (`1,552,128,098` bytes, SHA-256 `04542A5D8D0291FEB7BBEC91FD50F80759148A250414E861D8CEE42257E3A2BF`) with silent upgrade relaunch and bundled `LICENSE` |

---

## 6. Known Boundaries & Non-Goals

- **Windows-Only Architecture:** Built explicitly around `WDA_EXCLUDEFROMCAPTURE`, WASAPI loopback, `IUIAutomation` COM, Windows App Paths registry resolution, and Win32 `SendInput`; macOS and Linux are out of scope.
- **Compute & Model Requirements:** Bundled CUDA 12 libraries accelerate local `faster-whisper` inference on NVIDIA GPUs and fall back to `int8` CPU execution otherwise; full multimodal screen reasoning requires either an active local Codex/Antigravity/Ollama session or user-supplied API credentials.
- **Personal Non-Commercial License:** Source code and installer releases are restricted strictly to personal, non-commercial use under Zymore Source-Available Personal Non-Commercial License (v1.0).
