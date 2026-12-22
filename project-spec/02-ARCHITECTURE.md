# Veil — Target Architecture

## High-Level Flow

```mermaid
flowchart LR
    U["User (Chat / Voice / Meet / Phone)"] --> UI["Veil UI Layer (PySide6 + WebEngine)"]
    UI --> Core["Thin Harness Core (Direct CLI Pass-Through)"]
    Core -->|"3-Part Brief + Raw Prompt"| CLI["Native CLIs (agy / codex / claude / opencode)"]
    Core -->|"API Fallback"| API["OpenAI / Gemini / OpenRouter / Ollama"]
    CLI <-->|"Stdio MCP"| MCP["Veil MCP Server (veil --mcp)"]
    CLI <-->|"Stdio/HTTP MCP"| ExtMCP["External MCPs (Blender, DaVinci, Playwright, ...)"]
    MCP --> Bridge["Local HTTP MCP Bridge (127.0.0.1)"]
    Bridge --> Win32["Win32 Engine (Display 1/2 Screen, UIA, Input, CDP)"]
    Bridge --> RAG["SurrealDB RAG Memory + Personal Profile"]
    Bridge --> Phone["CallVeil Mobile Bridge"]
    CLI -->|"Live Stream (ms)"| UI
```

## Five Clean Layers

### 1. UI Layer (`veil/ui/`)
- **Workspace Chat Window (`dashboard.py` + `dashboard_html.py`):** Non-conversation chat acts as a native CLI & terminal (`!cmd` / `$ cmd` runs directly in PowerShell; AI replies stream token-by-token straight into the DOM in milliseconds; instant Provider/Model switcher; Workspace folder picker).
- **Floating Stealth Bar (`bar.py` + `bar_html.py`):** Minimal always-on-top translucent pill/buddy (`WDA_EXCLUDEFROMCAPTURE`) for quick voice/text, Meet toggle, and status.
- **Translucent Meet Window (`meet_window.py` + `meet_html.py`):** Separate transparent, capture-excluded floating card shown when Meet Mode is active — displays the crisp **Gist** of what the AI answered or executed natively.
- **Minimal Settings (`settings.py` + `settings_html.py`):**
  - Provider (`auto`, `antigravity`, `codex`, `claude_cli`, `opencode_cli`, `gemini`, `openai`, `openrouter`, `ollama`)
  - Model override & optional API key
  - Custom Codex command / profiles
  - Target Display (`Display 1`, `Display 2`, ...)
  - Personal Context & Agent Name
  - Meet Mode & CallVeil
  - Lightweight CPU Voice fallback settings

### 2. Thin Harness Core (`veil/core/`)
- **`harness.py` (replaces the 2,367-line `router.py`):**
  - Direct `!cmd` / `$ cmd` terminal execution (0 ms LLM overhead).
  - Builds the **3-Part Brief** (Personal Context/RAG + auto-described MCPs + Persona/Channel).
  - Passes user prompts **straight through** to the active CLI with live `on_stream` token forwarding.
  - Zero pre-turn screenshot/UIA overhead for CLIs (the CLI calls `veil_screenshot` / `veil_ui_controls` only when it wants the screen).
  - Simple API fallback loop **only** for API providers (`gemini`, `openai`, `openrouter`, `ollama`) that don't have native MCP tool execution.
- **`memory.py`:** SurrealDB embedded RAG + conversation threads.
- **`mcp_registry.py`:** Auto-registers `veil --mcp` across CLIs and auto-discovers + describes all connected external MCP servers (15s TTL cache).

### 3. Connectors (`veil/connectors/`)
- **`antigravity.py`:** Pure `agy` CLI (`--input-format stream-json --output-format stream-json`, `--dangerously-skip-permissions` in headless mode). No legacy SDK or ConversationService dead code.
- **`codex.py`:** Persistent `codex app-server` JSON-RPC client with live `item/agentMessage/delta` streaming and custom command/profile support.
- **`claude_cli.py` / `opencode_cli.py`:** Clean native CLI pass-through runners.
- **`openai_compat.py`:** Optional API connector (Gemini, OpenAI, OpenRouter, Ollama) for users without a local CLI.

### 4. Veil MCP Server & Win32 Engine (`veil/mcp/` + `veil/win32/`)
- **`veil --mcp`** exposes:
  - `veil_screenshot`, `veil_ui_controls`, `veil_desktop_act`, `veil_cdp_eval` (respecting configured `Display 1 / Display 2` and `Offline` mode)
  - `veil_call_user` (`ring` / `notify` / `end`), `veil_notify`, `veil_ask_user`
  - `veil_memory_search`, `veil_memory_remember`, `veil_memory_forget`, `veil_get_profile`
- **Safety:** Risky actions (`risky: true`) still trigger Veil's `ApprovalDialog` (and CallVeil phone approval when away).

### 5. Lightweight Audio & CallVeil (`veil/voice/` + `veil/callveil.py`)
- **CPU-only `faster-whisper` (`int8`)** — used strictly for API providers, CLIs without native voice, and Meet WASAPI loopback audio.
- **Edge Neural TTS + Windows SAPI fallback** — zero local GPU models.
- **CallVeil client** — WebSocket + push alerts + cut-call support.

---

## Performance Targets
| Metric | Target |
|---|---|
| Harness overhead before CLI starts | **< 10 ms** |
| First streamed token visible in chat | **Instant (same ms as CLI stdout)** |
| End-to-end multi-step task (e.g. file → WhatsApp → call) | **~6–10 seconds** (matching native `agy`) |
| Total Python codebase size | **~7,000–9,000 lines** (down from 20,866) |
| Standalone Windows Installer (`VeilSetup.exe`) | **~180–220 MB** (down from 1,493 MB) |
| GPU VRAM usage | **0 MB** |
