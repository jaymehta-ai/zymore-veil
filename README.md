# Veil (`v0.4.0`)

**Veil** is an open-source, Windows-native, meeting-stealth multi-CLI desktop AI agent built in Python 3.12 + PySide6 + Win32 with a shared React + TypeScript + Tailwind Workspace UI.

- **Direct Windows Installer (`v0.4.0`):** [All Releases](https://github.com/jaymehta-ai/zymore-veil/releases) (`VeilSetup-0.4.0.exe`)
- **CallVeil (Phone Remote):** [callveil.zymore.tech](https://callveil.zymore.tech)
- **Architecture & Spec:** [`ARCHITECTURE.md`](ARCHITECTURE.md) · [`SPEC.md`](SPEC.md)

## Core Capabilities

- **Unified ACP v1 Client + Multi-CLI Fallback:**
  - Connects to **Google Antigravity (`agy acp`)**, **OpenCode (`opencode acp`)**, **Claude Code (`claude-agent-acp`)**, and **Codex (`codex-acp`)** over one Agent Client Protocol v1 stdio client (`veil/connectors/acp_client.py`), falling back cleanly to native direct CLI connectors when an ACP binary is missing.
  - Emits a structured 5-stage live turn stream (`turn_start`, `thinking_delta`/`thinking_done`, `step_*`, `text_delta`, `file_changes`, `turn_done`).
  - Dynamic model & reasoning-effort catalog (`veil/connectors/model_catalog.py`), default `low` effort, and isolated REST fallback (**Gemini**, **OpenAI**, **OpenRouter**, **Ollama**).
  - Unified permission modes (**`Auto`** default, **`Review`**, **`Turbo` / `bypass`**) with always-on-top `ApprovalDialog` and WebSocket `permission_prompt` forwarding.
- **Shared React + TypeScript + Tailwind UI & Local Server:**
  - Embedded local HTTP + WebSocket server (`veil/server.py`, `127.0.0.1:<port>`, `/ws`, `/api/health`, `/api/state`) serving the code-split Vite/React frontend (`frontend/dist`) to the stealth Workspace window and remote PWA clients.
  - Offline-first system fonts, React `ErrorBoundary`, `renderProcessTerminated` auto-recovery, solid scrims (no `backdrop-blur` compositor flicker), instant hide/show Workspace reopen, and Windows 11 Snap Layouts via physical DPI-aware `WM_NCHITTEST`.
- **Hidden ConPTY Native Voice (`pywinpty` + `pyte`) & Dictate Mode:**
  - Live two-way CLI voice runs inside a hidden Windows ConPTY parsed through a `pyte` VT100 emulator (`veil/connectors/pty_voice.py`) with zero visible terminal windows and automatic `agy` voice handshake.
  - Optional `auto_start_voice`, concise direct greeting using `%APPDATA%\Veil\profile.md`, and separate composer **Dictate** mode powered by lazy-loaded `faster-whisper` STT.
- **Skydive-Style Capture, Batched Actions & Stealth Annotations (`Veil --mcp`):**
  - **2 Display Access modes + hard kill switch:** `hybrid` (default) and `off` (enforced inside `mcp_bridge.py` and `mcp_server.py`).
  - Primary `dxcam` DXGI screen capture (`winrt` -> `mss` fallback) at native full resolution with local `wait_for_settle` change detection.
  - Batched `veil_desktop_act` returning verified foreground/focus state plus inline MCP `image` content blocks in one turn.
  - Click-through, capture-excluded `AnnotateOverlay` (`WDA_EXCLUDEFROMCAPTURE`) paired with OCR-grounded `veil_annotate` (`winocr`).
  - Chrome/Edge CDP (`:9222`) fast-path and Win32 `SendInput` + registry app launcher.
- **True Meeting Stealth & Meet Mode:**
  - All top-level Veil windows apply `WDA_EXCLUDEFROMCAPTURE` (verified via `GetWindowDisplayAffinity`). `Ctrl+Space` reliably recovers and toggles the floating companion orb.
  - Meet Mode assists during mock interviews using `PyAudioWPatch` WASAPI loopback capture (subprocess-isolated and cached) with output routed exclusively to the stealth HUD.
- **Global Zero-DB Conversation Retention & Personal Profile:**
  - Canonical store at `%APPDATA%\Veil\conversations\` (`index.json`, `<id>/meta.json`, append-only `transcript.jsonl`, `handoff.md`) with automatic migration from legacy `.veil/conversations/` folders and cross-CLI handoff.
  - User-editable `%APPDATA%\Veil\profile.md` served via `veil_get_profile`.
- **Plugins & Universal Installer:**
  - Auto-registers `Veil --mcp` across installed CLIs and installs native CLI plugins or generic stdio/HTTP MCP servers from GitHub URLs, `owner/repo`, npm/uvx packages, or remote MCP URLs (`shell=False`, confirmation-gated).

## Build the Windows Installer Package

### Prerequisites
- Windows 10/11 (x64), Python 3.11+ (3.12 recommended), Node.js 18+ (for rebuilding `frontend/dist`), and [Inno Setup 6/7](https://jrsoftware.org/isinfo.php).

### Run from Source
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
cd frontend; npm install; npm run build; cd ..
.\.venv\Scripts\python.exe -m veil
```

Optional local voice extras (for offline Dictate / Meet Mode transcription / fallback TTS):

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[local-voice]"
```

### Build `VeilSetup-0.4.0.exe`
```powershell
cd frontend; npm run build; cd ..
.\.venv\Scripts\python.exe -m PyInstaller --noconfirm Veil.spec
"C:\Users\mjay8\AppData\Local\Programs\Inno Setup 7\ISCC.exe" installer\veil.iss
```

This outputs the single double-clickable installer package at `dist\installer\VeilSetup-0.4.0.exe` (wrapping the full `dist\Veil\` runtime, React frontend, `winpty`, and `dxcam` binaries with Start Menu/Desktop shortcuts and an uninstaller).

## License

Source-available strictly for **personal, non-commercial use only**. See [LICENSE](LICENSE).
