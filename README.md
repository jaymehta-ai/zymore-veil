# Veil (`v0.3.0`)

**Veil** is an open-source, Windows-native, meeting-stealth multi-CLI desktop AI agent built in Python 3.12 + PySide6 + Win32.

- **Direct Windows Installer (`v0.3.0`):** [All Releases](https://github.com/jaymehta-ai/zymore-veil/releases)
- **CallVeil (Phone Remote):** [callveil.zymore.tech](https://callveil.zymore.tech)
- **Architecture & Spec:** [`ARCHITECTURE.md`](ARCHITECTURE.md) · [`SPEC.md`](SPEC.md)

## Core Capabilities

- **Direct Multi-CLI Pass-Through (Sub-10s Warm Turns):**
  - Native auto-detection, 1-click setup/login, and transparent pass-through for **Google Antigravity (`agy`)**, **Codex (`codex`)**, **Claude Code (`claude`)**, and **OpenCode (`opencode`)** — no duplicate planning loops or rulebook wrappers.
  - Isolated direct REST fallback for **Gemini**, **OpenAI**, **OpenRouter**, and local **Ollama**.
  - Unified permission levels (**`auto`** default, `review`, `bypass`) mapped dynamically to each CLI's native flags.
- **2 Display Access Modes + Hard Kill Switch:**
  - **`hybrid` (Default):** The active CLI decides when to call `Veil --mcp` tools (`veil_screenshot`, `veil_ui_controls`, `veil_desktop_act`, `veil_cdp_eval`).
  - **`off` (No Display Access):** Hard-blocked directly inside `mcp_bridge.py` / `mcp_server.py` with a dedicated **Display Access On/Off** button on the Dynamic Island pill, Workspace header, and Meet HUD.
- **Pixel-Accurate Desktop Eyes & Hands (`Veil --mcp`):**
  - Native full-resolution screenshots with monitor origin & DPI metadata (1:1 physical pixel alignment, zero resizing drift).
  - Bounded in-process `IUIAutomation` COM inspection (depth/node/char limits + focused element + pixel rects) and verified post-action responses from every `veil_desktop_act` call.
  - Chrome/Edge CDP (`:9222`) fast-path and Win32 `SendInput` + registry app launcher.
- **True Meeting Stealth (`WDA_EXCLUDEFROMCAPTURE`) & Meet Mode:**
  - Floating Dynamic Island / companion bar, Workspace, Settings, docked Stealth Browser, Set-of-Marks overlay, and Meet Mode HUD stay invisible on screen shares (`Ctrl+Space` tray toggle).
  - Meet Mode assists during mock interviews, routing output exclusively to the stealth HUD with `[INTERVIEWER / MEETING]` vs `[USER]` stream tagging.
- **Native-First Live Voice (Local Voice Off by Default):**
  - Zero `faster-whisper`, Silero VAD, CUDA, or TTS imports at startup (`local_voice_enabled = False`).
  - Routes live voice natively to `agy` / `codex` first, with optional opt-in local voice fallback in Settings.
- **Zero-DB Folder Conversations & Local Profile:**
  - Plain-file conversations in `.veil/conversations/<id>/` (`meta.json`, `transcript.jsonl`, `handoff.md`) with automatic cross-CLI context handoff.
  - Local user-editable `%APPDATA%\Veil\profile.md` served via `veil_get_profile`.
- **Native Plugins + Universal URL/GitHub Installer:**
  - Auto-registers `Veil --mcp` across installed CLIs and installs native CLI plugins or generic stdio/HTTP MCP servers from any GitHub URL, `owner/repo`, npm/uvx package, or remote MCP URL (`shell=False`, confirmation-gated).

## Quick Start

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m veil
```

Optional local voice stack (only needed if you opt into Local Voice in Settings):

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[local-voice]"
```

## License

Source-available strictly for **personal, non-commercial use only**. See [LICENSE](LICENSE).
