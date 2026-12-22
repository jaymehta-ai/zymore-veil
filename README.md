# Veil

**Veil** is an open-source, Windows-native, meeting-stealth voice and vision desktop AI agent built from scratch in Python 3.12 + PySide6 + Win32.

- **Direct Windows Installer (`v0.2.26`):** [Download `VeilSetup-0.2.26.exe`](https://github.com/jaymehta-ai/zymore-veil/releases/download/v0.2.26/VeilSetup-0.2.26.exe) (first-time install) · [App Patch `VeilPatch-0.2.26.zip`](https://github.com/jaymehta-ai/zymore-veil/releases/download/v0.2.26/VeilPatch-0.2.26.zip) · [All Releases](https://github.com/jaymehta-ai/zymore-veil/releases)
- **CallVeil (Phone Remote):** [callveil.zymore.tech](https://callveil.zymore.tech)
- **Zymore:** [zymore.tech](https://www.zymore.tech) · [labs.zymore.tech](https://labs.zymore.tech)
- **Architecture & Onboarding:** Read [`ARCHITECTURE.md`](ARCHITECTURE.md) for a plain-English system diagram and file map, or [`SPEC.md`](SPEC.md) for the full technical specification.

## Key Features
- **Connect Anything (Multi-CLI & Multi-Model Router):**
  - **Codex CLI:** Auto-detects installed `codex.exe` / `@openai/codex`, with multi-account `CODEX_HOME` profile switching, custom `docker exec` container overrides, and automatic rate-limit failover.
  - **Google Antigravity, Claude CLI & OpenCode CLI:** Native connectors with **1-Click CLI Setup & Login** directly inside Veil.
  - **Direct APIs & Local AI:** Google Gemini, OpenAI, OpenRouter, and local Ollama vision models.
- **Universal Plugins & MCP Ecosystem:**
  - 1-click **Playwright** and **GitHub MCP** installers, plus custom prompt skills and executable `/plugin` CLI tools shared across Codex, Antigravity, Gemini, OpenAI, OpenRouter, and Ollama.
- **3 Execution Modes:**
  - **Hybrid Mode:** Automatically decides whether a task needs your display or can run silently via CLI.
  - **Streaming Mode:** Continuous live desktop capture (`2.5 FPS` ring buffer), DPI-aware Win32 `SendInput`, in-process `IUIAutomation` COM trees, Chrome/Edge CDP DOM fast-path (`:9222`), and Set-of-Marks (`show numbers`) targeting.
  - **Offline / CLI-Only Mode:** Runs tasks purely in the background without touching your display or mouse while keeping CallVeil phone calls and notifications active.
- **True Meeting Stealth (`WDA_EXCLUDEFROMCAPTURE`):**
  - All Veil windows (Zymore Buddy / Capsule companion, subtitles, Workspace chat, Settings, approval dialogs, and docked Stealth Browser) stay invisible on Discord, Google Meet, Zoom, Teams, and OBS screen shares.
  - **Built-In Stealth Veil Browser:** Docked Chromium pane side-by-side inside Workspace with an explicit `Allowed / Off` automation toggle.
- **CallVeil (Live Phone Calls & Remote Control From Anywhere):**
  - Talk to your desktop agent in real time from your phone ([callveil.zymore.tech](https://callveil.zymore.tech)), switch execution modes (`Hybrid / Streaming / Offline`) and permissions (`Turbo / Auto / Review`) remotely, and receive **Away Phone Alerts** (rings your phone or sends a notification when a task needs approval).
- **Meeting Audio Intelligence & Two-Way Voice:**
  - **Speech-to-Text:** Local `faster-whisper` (CPU/CUDA) or cloud STT with Silero VAD, Smart Turn detection, custom vocabulary, and voice-enrolled wake words (`Hey Veil`, `Hey Friday`, or custom aliases).
  - **Continuous Conversation & Barge-In:** 5-minute idle countdown with live barge-in interruption and context-aware voice dictation.
  - **Text-to-Speech:** Windows SAPI, Microsoft Edge neural voices (`Jarvis` preset), Kokoro, ElevenLabs, and Chatterbox with live chunk streaming.
  - **Meeting Audio:** Listens to live meeting audio and can assist or act on spoken requests.
- **Safety, Companion UX & Auto-Updates:**
  - **Zymore Buddy & Zymore Capsule** companions with 4 monochrome themes (`Obsidian`, `Paper Light`, `Midnight`, `OLED Contrast`), tray background mode (`Ctrl+Space`), SurrealDB session memory with PII redaction, and an instant physical mouse / double-`Esc` kill switch.
  - **Reliable Auto-Updates:** Atomic config persistence across updates, SHA-256 verified patch downloads, and automatic relaunch.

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
