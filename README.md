# Veil

**Veil** is an open-source, Windows-native, meeting-stealth voice and vision desktop AI agent built from scratch in Python 3.12 + PySide6 + Win32.

- **Direct Windows Installer (`v0.1.1`):** [Download `VeilSetup-0.1.1.exe`](https://github.com/jaymehta-ai/zymore-veil/releases/download/v0.1.1/VeilSetup-0.1.1.exe)
- **Technical Specification:** Read [`SPEC.md`](SPEC.md) for the full architecture, subsystems, configuration schema, and verification summary.

## Key Features
- **Meeting Stealth (`WDA_EXCLUDEFROMCAPTURE`):** All Veil windows (floating bar, overlay badges, settings, approval dialogs) can be hidden from Discord, Google Meet, Zoom, Teams, and OBS screen shares while remaining visible to you.
- **Background Tray Mode:** Hide the floating bar completely into the Windows system tray with one click (`—`) or voice (`"hide"`), and summon it anytime with `Ctrl+Space`.
- **Two-Way Voice & Continuous Conversation Mode:**
  - **Speech-to-Text:** Adaptive noise-floor VAD + `faster-whisper` (local CPU/CUDA) or OpenAI/Gemini cloud transcription.
  - **Conversation Mode (5-Minute Idle Countdown):** Stays continuously listening between turns after waking (`Hey Veil` / `Hey Friday`) with a live pill countdown, speaks a warning if idle near expiry, and automatically returns to wake-word standby after 5 minutes.
  - **Text-to-Speech:** Instant offline Windows SAPI or Microsoft Edge neural voices with barge-in interruption (just start speaking to interrupt Veil).
- **Direct Windows-Native Control:** In-process `IUIAutomation` COM inspection (no PowerShell spawning), DPI-aware Win32 `SendInput` mouse/keyboard control, Start Menu app launching, and safety confirmation dialogs before risky actions.
- **Flexible AI Connectors:**
  - **OpenAI / ChatGPT (Codex CLI):** Auto-detects an installed `codex.exe` / `@openai/codex` session via stdio JSON-RPC.
  - **Google Antigravity:** Connects via `ConversationService`, the `google-antigravity` Python SDK, or the `agy` CLI when installed.
  - **Direct APIs & Local AI:** Google Gemini API, OpenAI API, OpenRouter, and Ollama local vision models.

## Quick Start

```powershell
cd veil
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m veil
```

To enable the optional `google-antigravity` Python SDK connector:

```powershell
.\.venv\Scripts\python.exe -m pip install google-antigravity
```

## Built-In Local Commands (Zero Latency)
- `open downloads` / `open notepad` / `open chrome`
- `scroll down` / `scroll up`
- `show numbers` → `click 2`
- `click <button name>` / `type <text>` / `press ctrl+c`
- `hide` / `stealth on` / `stealth off` / `mute`

## License

Source-available strictly for **personal, non-commercial use only**. Commercial resale, B2B deployment, and offering Veil as a product or service to third-party companies are prohibited without a separate written license from Zymore Technologies (`support@zymore.tech`). See [LICENSE](LICENSE) for complete terms.
