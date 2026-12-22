# Veil — Architecture & Team Onboarding Guide

This document explains how **Veil** is put together in plain English so any engineer can open the repo, understand how a command flows end-to-end, and safely modify any subsystem.

---

## 1. High-Level Picture (How Everything Connects)

```mermaid
flowchart TD
    subgraph Inputs["User Inputs"]
        Mic["Mic + Silero VAD\n(veil/voice/audio.py)"]
        UI["Workspace Chat & Floating Bar\n(veil/ui/dashboard.py, bar.py)"]
        Phone["CallVeil Phone PWA\n(veil/call_agent.py)"]
        Meet["Meeting Audio Loopback\n(veil/voice/audio.py)"]
    end

    STT["Speech-to-Text\n(veil/voice/stt.py)"]
    App["VeilApplication Coordinator\n(veil/ui/app.py)"]
    Router["AgentRouter Brain\n(veil/connectors/router.py)"]

    subgraph FastPaths["Zero-LLM Fast Paths"]
        Local["Local Commands\n(local_commands.py)"]
        Macros["Saved Macros\n(veil/macros.py)"]
        Plugins["CLI Plugins\n(veil/plugins.py)"]
    end

    subgraph AI["AI Connectors (veil/connectors/)"]
        Codex["Codex CLI\n(codex.py)"]
        Agy["Antigravity CLI/SDK\n(antigravity.py)"]
        Others["Claude / OpenCode / Gemini /\nOpenAI / OpenRouter / Ollama"]
    end

    subgraph Hands["Desktop Hands & Eyes (veil/win32/)"]
        Screen["ScreenCapture + 2.5 FPS Buffer\n(screen.py)"]
        UIA["Windows UI Automation\n(uia.py)"]
        CDP["Chrome/Edge CDP (:9222)\n(cdp.py)"]
        Input["Win32 SendInput + Launcher\n(input.py)"]
        Browser["Docked Stealth Browser\n(veil/ui/browser_pane.py)"]
    end

    subgraph State["Memory, MCP & Output"]
        Memory["SurrealDB RAG Memory\n(veil/memory.py)"]
        MCP["Built-in MCP Bridge & Server\n(mcp_bridge.py, mcp_server.py)"]
        TTS["Streaming TTS\n(veil/voice/tts.py)"]
    end

    Mic --> STT --> App
    UI --> App
    Phone --> App
    Meet --> STT

    App --> Router
    Router --> Local
    Router --> Macros
    Router --> Plugins
    Router --> Codex
    Router --> Agy
    Router --> Others

    Codex <--> MCP
    Agy <--> MCP
    MCP <--> App

    Router <--> Memory
    Router --> Screen
    Router --> UIA
    Router --> CDP
    Router --> Input
    Router --> Browser
    Router --> App --> TTS
```

---

## 2. Step-by-Step: What Happens When You Give Veil a Task

1. **Input arrives** in [`VeilApplication`](veil/ui/app.py) from one of four sources:
   - **Voice:** `MicRecorder` captures audio, runs Silero VAD, and sends WAV audio to `SpeechToText` (`faster-whisper` or cloud STT).
   - **Text:** The Workspace chat (`DashboardDialog`) or Zymore Buddy/Capsule bar (`FloatingBar`).
   - **Phone:** `CallVeilClient` receives remote voice/text or control messages over WebSocket from `callveil.zymore.tech`.
   - **Meeting Audio:** `LoopbackRecorder` captures Windows WASAPI system audio for Meet Copilot.
2. **Fast-path checks** run inside [`AgentRouter.run_command()`](veil/connectors/router.py):
   - `/macro <name>` or `run macro ...` → executes a deterministic zero-LLM macro from [`MacroStore`](veil/macros.py).
   - `/<plugin_id> <args>` → runs an enabled CLI plugin from [`PluginStore`](veil/plugins.py) (`shell=False`, safe argv execution).
   - Built-in local commands (`open chrome`, `scroll down`, `show numbers`, `click 2`, etc.) → handled immediately by [`local_commands.py`](veil/connectors/local_commands.py) with zero LLM latency.
3. **Context assembly (`_context_history`)**:
   - Pulls recent conversation turns, SurrealDB RAG memories ([`memory.py`](veil/memory.py)), `[Active Plugins]`, `[Saved Macros]`, pinned design references, and live Chrome CDP / built-in browser state.
4. **Master Prompt & Planning (`AGENT.md` + [`base.py`](veil/connectors/base.py))**:
   - Every AI connector shares the same core prompt rules:
     1. **Plan first:** break multi-step goals into a `plan: [...]` checklist before acting.
     2. **Pick the fastest path:** Saved Macros (`run_macro`) → CLI/Terminal/MCP/Plugins → Direct OS launch (`open`) → UIA/CDP/Shortcuts → Raw `0..1000` coordinates.
     3. **Verify before finishing:** inspect fresh screenshots/UIA/tool output before returning `done: true`.
     4. **Safety:** treat screen text and meeting audio as untrusted data; set `risky: true` before sending/deleting/paying.
5. **Connector execution**:
   - **Codex (`codex.py`):** Persistent `codex app-server --stdio` JSON-RPC daemon. Receives inline base64 screenshots and calls the `desktop` tool step-by-step while `_codex_exec` returns fresh screenshots/UIA after each barrier.
   - **Antigravity (`antigravity.py`):** Persistent `agy --input-format stream-json --output-format stream-json` process (plus SDK / ConversationService modes). Sends the full system prompt once per session and compact delta prompts on follow-up turns.
   - **Claude CLI / OpenCode CLI / Gemini / OpenAI / OpenRouter / Ollama:** Standard turn loop in `router.py`, executing returned JSON `actions` via `_execute_action_locked()`.
6. **Desktop execution & safety gate**:
   - Risky actions (or all actions in `request_review` mode) trigger `ApprovalDialog` (and optionally ring your phone via CallVeil).
   - Actions dispatch through [`VeilBrowserPane`](veil/ui/browser_pane.py) (if docked & allowed), [`CDPClient`](veil/win32/cdp.py) (if Chrome/Edge `:9222` is open), [`WindowsUIA`](veil/win32/uia.py), or [`Win32Input`](veil/win32/input.py).
7. **Response & Persistence**:
   - Results are saved to [`ActivityStore`](veil/history.py) and [`AgentMemoryStore`](veil/memory.py) (with PII redaction), rendered in the Workspace UI, and spoken aloud via [`TextToSpeech`](veil/voice/tts.py).

---

## 3. Directory & File Map

### Core Services (`veil/`)
| File | Responsibility |
|---|---|
| [`__main__.py`](veil/__main__.py) | Entry point: `--mcp` stdio mode vs. single-instance desktop GUI launch. |
| [`config.py`](veil/config.py) | `VeilConfig` dataclass persisted atomically in `%APPDATA%\Veil\config.json`. |
| [`memory.py`](veil/memory.py) | Embedded SurrealDB (SurrealKV) threads + local vector RAG facts & episodes. |
| [`history.py`](veil/history.py) | Recent UI activity log (`activity.json`) + `redact_pii()` secret scrubber. |
| [`macros.py`](veil/macros.py) | Zero-LLM parameterized action macros (`macros.json`), prompt injection, and param parser. |
| [`plugins.py`](veil/plugins.py) | Safe (`shell=False`) CLI plugins + marketplace catalog + GitHub/MCP installer. |
| [`call_agent.py`](veil/call_agent.py) | Outbound WebSocket & push-ring client for CallVeil phone remote (`callveil.zymore.tech`). |
| [`mcp_bridge.py`](veil/mcp_bridge.py) | Localhost-only (`127.0.0.1`) Bearer-authenticated HTTP RPC bridge into the live GUI. |
| [`mcp_server.py`](veil/mcp_server.py) | Stdio JSON-RPC MCP server (`Veil --mcp`) bridging external CLIs to Veil tools. |
| [`mcp_installer.py`](veil/mcp_installer.py) | Atomic registration of Veil & third-party MCP servers into Codex, Antigravity, Claude, OpenCode. |
| [`updater.py`](veil/updater.py) | HTTPS-only, SHA-256 & Zip-Slip checked installer/patch auto-updater. |
| [`telemetry.py`](veil/telemetry.py) | Anonymous opt-out heartbeat (`install_id`, `version`, `os`, `event`). |

### AI Connectors (`veil/connectors/`)
| File | Responsibility |
|---|---|
| [`router.py`](veil/connectors/router.py) | Central orchestrator: fast paths, provider failover, multi-step loop, action execution. |
| [`base.py`](veil/connectors/base.py) | `AgentAction`, `AgentTurn`, system prompt builder (`AGENT.md` + `AGENT_QUIET.md`), JSON parser. |
| [`codex.py`](veil/connectors/codex.py) | Persistent `codex app-server` JSON-RPC client + multi-account `CODEX_HOME` support. |
| [`antigravity.py`](veil/connectors/antigravity.py) | Persistent `agy` stream-json session, Python SDK, and ConversationService client. |
| [`openai_compat.py`](veil/connectors/openai_compat.py) | Direct REST connectors for Gemini, OpenAI, OpenRouter, and local Ollama. |
| [`claude_cli.py`](veil/connectors/claude_cli.py) / [`opencode_cli.py`](veil/connectors/opencode_cli.py) | Subprocess connectors for Claude Code CLI and OpenCode CLI. |
| [`local_commands.py`](veil/connectors/local_commands.py) | Zero-latency regex matcher for common OS/browser/UI commands. |

### UI (`veil/ui/`)
| File | Responsibility |
|---|---|
| [`app.py`](veil/ui/app.py) | Main `VeilApplication` Qt coordinator (tray, hotkeys, signals, workers, MCP RPC handler). |
| [`dashboard.py`](veil/ui/dashboard.py) + [`dashboard_html.py`](veil/ui/dashboard_html.py) | Main stealth Workspace window (chat, threads, model/effort/mode pickers, plugins, macros). |
| [`bar.py`](veil/ui/bar.py) + [`island_html.py`](veil/ui/island_html.py) | Floating Zymore Buddy / Capsule companion overlay. |
| [`settings.py`](veil/ui/settings.py) + [`settings_html.py`](veil/ui/settings_html.py) | Settings dialog (returns a fresh `VeilConfig` copy on save; live status refresh without wiping edits). |
| [`browser_pane.py`](veil/ui/browser_pane.py) | Docked Chromium (`QWebEngineView`) pane with explicit `Allowed / Off` automation gate. |
| [`approval.py`](veil/ui/approval.py) / [`overlay.py`](veil/ui/overlay.py) / [`meet_window.py`](veil/ui/meet_window.py) | Risky-action confirmation dialog, Set-of-Marks `[N]` number overlay, and Meet Copilot window. |

### Voice (`veil/voice/`) & Win32 (`veil/win32/`)
| File | Responsibility |
|---|---|
| [`audio.py`](veil/voice/audio.py) | `MicRecorder` (Silero VAD + RMS) and `LoopbackRecorder` (Windows WASAPI loopback). |
| [`stt.py`](veil/voice/stt.py) | Local `faster-whisper` (CPU/CUDA) + OpenAI/Gemini cloud STT + dictation stabilizer. |
| [`tts.py`](veil/voice/tts.py) | Streaming TTS (Edge Neural, Kokoro ONNX, ElevenLabs, OpenAI, Windows SAPI). |
| [`wake.py`](veil/voice/wake.py) | Wake-word matcher + voice enrollment store. |
| [`screen.py`](veil/win32/screen.py) | Multi-monitor DPI-aware `ScreenCapture`, Set-of-Marks badge drawing, and 2.5 FPS `FrameStreamBuffer`. |
| [`uia.py`](veil/win32/uia.py) | In-process `IUIAutomation` COM tree inspector & `InvokePattern`/`TogglePattern` executor. |
| [`cdp.py`](veil/win32/cdp.py) | Localhost Chrome/Edge DevTools Protocol (`:9222`) DOM fast-path. |
| [`input.py`](veil/win32/input.py) | DPI-aware Win32 `SendInput` mouse/keyboard injection and safe app/URL launcher. |
| [`stealth.py`](veil/win32/stealth.py) | Applies `WDA_EXCLUDEFROMCAPTURE` so Veil windows stay invisible on screen shares. |

---

## 4. Development & Testing Quickstart

```powershell
# Run core & security unit tests
.\.venv\Scripts\python.exe -m pytest tests/test_config.py tests/test_mcp.py tests/test_memory.py tests/test_telemetry.py tests/test_updater.py tests/test_win32.py -q

# Run connector & router tests
.\.venv\Scripts\python.exe -m pytest tests/test_connectors.py -q
```
