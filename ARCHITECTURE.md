# Veil — Architecture Guide (`v0.3.0`)

## 1. System Overview

```mermaid
flowchart TD
    subgraph UI["Stealth Desktop UI (WDA_EXCLUDEFROMCAPTURE)"]
        Bar["Floating Pill / Companion\n(veil/ui/bar.py)"]
        WS["Workspace + Stealth Browser\n(veil/ui/dashboard.py, browser_pane.py)"]
        Meet["Meet Mode HUD\n(veil/ui/meet_window.py)"]
        Settings["Settings + profile.md\n(veil/ui/settings.py)"]
    end

    App["VeilApplication\n(veil/ui/app.py)"]
    Router["AgentRouter\n(veil/connectors/router.py)"]
    Conv[".veil/conversations/<id>/\n(veil/conversations.py)"]

    subgraph CLIs["Native CLIs (Direct Pass-Through)"]
        Agy["Antigravity (agy stream-json)\n(antigravity.py)"]
        Codex["Codex CLI\n(codex.py)"]
        Claude["Claude Code CLI\n(claude_cli.py)"]
        OpenCode["OpenCode CLI\n(opencode_cli.py)"]
    end

    REST["Direct REST Fallback\n(openai_compat.py)"]

    subgraph MCP["Single Native MCP Server (Veil --mcp)"]
        Bridge["MCPBridgeServer (127.0.0.1 Bearer)\n+ Hard Display Access Gate\n(mcp_bridge.py)"]
        Server["Stdio JSON-RPC (6 raw tools)\n(mcp_server.py)"]
    end

    subgraph Win32["Win32 Eyes & Hands (veil/win32/)"]
        Screen["Native Full-Res Capture\n(screen.py)"]
        UIA["Bounded UIA COM\n(uia.py)"]
        CDP["Chrome CDP :9222\n(cdp.py)"]
        Input["Win32 SendInput + Launcher\n(input.py)"]
    end

    Bar --> App
    WS --> App
    Meet --> App
    Settings --> App
    App --> Router
    Router <--> Conv
    Router --> Agy
    Router --> Codex
    Router --> Claude
    Router --> OpenCode
    Router --> REST

    Agy <--> Server
    Codex <--> Server
    Claude <--> Server
    OpenCode <--> Server
    Server <--> Bridge --> App
    App --> Screen
    App --> UIA
    App --> CDP
    App --> Input
```

## 2. Command & Tool Flow

1. **Direct Pass-Through:** `AgentRouter` forwards user prompts directly to the active CLI's warm session (`agy --input-format stream-json --output-format stream-json`, `codex exec`, `claude -p --resume`, `opencode run`). No forced screenshots, UIA dumps, or JSON retry loops are injected.
2. **Session Context & Cross-CLI Handoff:** On session start, Veil prepends a minimal ~5-line context header from `%APPDATA%\Veil\profile.md` + active Display Access mode. If the user switches CLIs mid-conversation, `ConversationStore.build_handoff_context()` prepends `handoff.md` + recent turns from `transcript.jsonl`.
3. **Single Native MCP Server (`Veil --mcp`):** Exposes 6 raw tools (`veil_screenshot`, `veil_ui_controls`, `veil_desktop_act`, `veil_cdp_eval`, `veil_get_profile`, `veil_call_user`) with zero Qt/Whisper imports and JSON-RPC-only stdout.
4. **Hard Display Access Kill Switch:** When `execution_mode == "off"`, `MCPBridgeServer` and `mcp_server.py` immediately return `{"blocked": true, "reason": "Display access is turned off"}` for all 4 display tools and halt active input.
5. **Native-First Voice:** `local_voice_enabled` defaults to `False`. Zero local STT/VAD/TTS modules are imported at startup unless the user explicitly opts in via Settings.

## 3. Core Directory Map

- `veil/config.py`: `VeilConfig`, `%APPDATA%\Veil\profile.md`, per-CLI permission flag resolver (`auto` / `review` / `bypass`).
- `veil/conversations.py`: Folder-based `.veil/conversations/<id>/` (`meta.json`, `transcript.jsonl`, `handoff.md`).
- `veil/mcp_server.py`, `veil/mcp_bridge.py`, `veil/mcp_installer.py`: Single native MCP server, Bearer bridge, and CLI auto-registration.
- `veil/plugins.py`: Native CLI plugin installers + universal GitHub/URL/npm/HTTP-MCP installer (`shell=False`, confirmation-gated).
- `veil/connectors/`: Direct pass-through CLI connectors (`antigravity.py`, `codex.py`, `claude_cli.py`, `opencode_cli.py`), isolated REST fallback (`openai_compat.py`), narrow slash/UI matcher (`local_commands.py`), and `router.py`.
- `veil/win32/`: Native full-res `screen.py`, bounded `uia.py`, `cdp.py`, `input.py`, `dpi.py`, `stealth.py`.
- `veil/ui/`: `app.py`, `bar.py`, `dashboard.py`, `browser_pane.py`, `meet_window.py`, `overlay.py`, `settings.py`, `approval.py`.
- `veil/voice/`: Lazy opt-in local voice stack (`audio.py`, `stt.py`, `tts.py`, `wake.py`).
