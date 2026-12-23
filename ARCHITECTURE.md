# Veil — Architecture Guide (`v0.4.0`)

## 1. System Overview

```mermaid
flowchart TD
    subgraph UI["Stealth Desktop UI (WDA_EXCLUDEFROMCAPTURE)"]
        Bar["Floating Pill / Companion\n(veil/ui/bar.py, island_html.py)"]
        WS["Workspace + Shared React UI\n(veil/ui/dashboard.py -> frontend/dist)"]
        Meet["Meet Mode HUD\n(veil/ui/meet_window.py)"]
        Annot["Click-Through AnnotateOverlay\n(veil/ui/annotate_overlay.py)"]
        Approval["Always-on-Top ApprovalDialog\n(veil/ui/approval.py)"]
        Settings["Settings + profile.md\n(veil/ui/settings.py)"]
    end

    Server["LocalUnifiedServer\n127.0.0.1:<port> HTTP + /ws\n(veil/server.py)"]
    App["VeilApplication\n(veil/ui/app.py)"]
    Router["AgentRouter\n(veil/connectors/router.py)"]
    Conv["%APPDATA%/Veil/conversations/\n(veil/conversations.py)"]

    subgraph Agents["Unified ACP v1 + Fallback CLIs & Voice"]
        ACP["ACPClient (stdio JSON-RPC)\nagy / opencode / claude / codex\n(acp_client.py)"]
        Direct["Direct CLI Connectors\n(antigravity, codex, claude_cli, opencode_cli)"]
        Voice["HiddenConPTYVoice (pywinpty + pyte)\n(pty_voice.py)"]
        REST["Direct REST Fallback\n(openai_compat.py)"]
    end

    subgraph MCP["Single Native MCP Server (Veil --mcp)"]
        Bridge["MCPBridgeServer (127.0.0.1 Bearer)\n+ Hard Display Access Gate\n(mcp_bridge.py)"]
        ServerMCP["Stdio JSON-RPC (7 tools)\n(mcp_server.py)"]
    end

    subgraph Win32["Win32 Eyes & Hands (veil/win32/)"]
        Screen["dxcam DXGI + Settle Detect\n(screen.py)"]
        UIA["Bounded UIA COM\n(uia.py)"]
        CDP["Chrome CDP :9222\n(cdp.py)"]
        Input["Win32 SendInput + Launcher\n(input.py)"]
    end

    WS <--> Server <--> App
    Bar --> App
    Meet --> App
    Settings --> App
    App --> Annot
    App --> Approval
    App --> Router
    Router <--> Conv
    Router --> ACP
    Router --> Direct
    Router --> Voice
    Router --> REST

    ACP <--> ServerMCP
    Direct <--> ServerMCP
    ServerMCP <--> Bridge --> App
    App --> Screen
    App --> UIA
    App --> CDP
    App --> Input
```

## 2. Execution & UI Data Flow

1. **Pre-Warmed Shared React Workspace:** At startup, `LocalUnifiedServer` binds an IPv4 loopback port (`127.0.0.1`) serving `frontend/dist` and `/ws`. `DashboardDialog` pre-loads the URL once with `--no-proxy-server` and hides instead of destroying on close, making reopen near-instant with zero reload flicker.
2. **Unified ACP v1 + 5-Stage Streaming Pipeline:** `AgentRouter` prefers `ACPClient` (`agy acp`, `opencode acp`, `claude-agent-acp`, `codex-acp`) and falls back to direct CLI connectors or REST providers. Every turn streams typed events (`turn_start`, `thinking_delta`, `thinking_done`, `step_start`, `step_update`, `step_done`, `text_delta`, `file_changes`, `turn_done`) over `/ws` and persists untruncated turns to `%APPDATA%\Veil\conversations\<id>\transcript.jsonl`.
3. **Hidden ConPTY Native Voice:** `HiddenConPTYVoice` runs native CLI live voice inside a hidden Windows ConPTY (`pywinpty`) backed by a `pyte` VT100 screen emulator, filtering TUI chrome/ANSI/splash/autocomplete lines and deduplicating repaints. For `agy 1.6.3`, startup waits for the ready status bar and executes the `/voice` -> `Esc` -> `/voice` handshake while keeping `--dangerously-skip-permissions` stripped from interactive voice args.
4. **Single Native MCP Server (`Veil --mcp`):** Exposes 7 tools (`veil_screenshot`, `veil_ui_controls`, `veil_desktop_act`, `veil_cdp_eval`, `veil_annotate`, `veil_get_profile`, `veil_call_user`) with zero Qt/Whisper imports and JSON-RPC-only stdout.
5. **Skydive-Style Batch Action Loop:** `veil_desktop_act` accepts a single action or up to 6 batched actions, runs `wait_for_settle()` via `dxcam` (ignoring caret-sized jitter), enforces the hard Display Access gate and `ApprovalDialog`/`permission_prompt` checks, and returns verified foreground/focus state alongside an inline MCP `image` content block.
6. **Hard Display Access Kill Switch:** When `execution_mode == "off"`, `MCPBridgeServer` and `mcp_server.py` immediately return `{"blocked": true, "reason": "Display access is turned off"}` for screen/UI/CDP/annotate tools and halt active input loops.
7. **Isolated Audio & Lazy STT:** `PyAudioWPatch` loopback enumeration runs cached in an isolated subprocess to prevent PortAudio initialization crashes on state broadcasts. Local `faster-whisper` STT loads lazily on demand for Dictate Mode and Meet Mode.

## 3. Core Directory Map

- `frontend/`: Shared React + TypeScript + Tailwind + Vite Workspace UI (`src/components/`, `src/lib/ws.ts`, `src/lib/normalize.ts`). Bundled into `frontend/dist` and resolved in frozen builds via `veil.resources.find_resource("frontend/dist")`.
- `veil/server.py`: Local HTTP + WebSocket server (`127.0.0.1:<port>`, `/api/health`, `/api/state`, `/ws`).
- `veil/config.py`: `VeilConfig`, `%APPDATA%\Veil\profile.md`, voice presets, and per-CLI permission flag resolver (`auto` / `review` / `bypass`).
- `veil/conversations.py`: Canonical `%APPDATA%\Veil\conversations\` store with atomic `index.json`, `meta.json`, append-only `transcript.jsonl`, `handoff.md`, and legacy `.veil/conversations/` migration.
- `veil/mcp_server.py`, `veil/mcp_bridge.py`, `veil/mcp_installer.py`: Single native MCP server (7 tools), Bearer loopback bridge, and CLI auto-registration.
- `veil/plugins.py`: Native CLI plugin installers + universal GitHub/URL/npm/HTTP-MCP installer (`shell=False`, confirmation-gated).
- `veil/connectors/`: `acp_client.py`, `pty_voice.py`, `model_catalog.py`, `router.py`, `antigravity.py`, `codex.py`, `claude_cli.py`, `opencode_cli.py`, `openai_compat.py`, `local_commands.py`, `cli_setup.py`.
- `veil/win32/`: `screen.py` (`dxcam` DXGI -> `winrt` -> `mss` + `wait_for_settle`), `uia.py`, `cdp.py`, `input.py`, `dpi.py`, `stealth.py`, `subprocess_util.py`.
- `veil/ui/`: `app.py`, `bar.py`, `dashboard.py`, `browser_pane.py`, `annotate_overlay.py`, `approval.py`, `meet_window.py`, `overlay.py`, `settings.py`, `island_html.py`, `meet_html.py`, `settings_html.py`, `dashboard_html.py`.
- `veil/voice/`: `audio.py` (subprocess-isolated WASAPI loopback), `stt.py`, `tts.py`, `wake.py`, `model_pack.py`.
- `Veil.spec` & `installer/veil.iss`: PyInstaller one-dir spec (`dist\Veil\`) wrapped by Inno Setup 7 into the single-file installer `dist\installer\VeilSetup-0.4.0.exe`.
