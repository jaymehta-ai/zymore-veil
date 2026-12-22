# Veil — Product Vision & End-Product Definition

## What Veil Is
**Veil** is a fast, ultra-lightweight Windows desktop **UI + MCP Harness** that connects you directly to your local AI CLIs (**Antigravity `agy`**, **Codex CLI**, **Claude CLI**, **OpenCode CLI**) — with optional API support (**Gemini, OpenAI, OpenRouter, Ollama**) for users who bring their own key.

Veil gives your CLI superpowers without ever getting in its way:
1. **Direct CLI Chat & Terminal UI:** Talk to `agy` / `codex` / `claude` / `opencode` in a clean Windows workspace with **millisecond live streaming**, instant model/provider switching, and direct `!cmd` / `$ cmd` shell execution.
2. **Built-in Veil MCP Server (`veil --mcp`):** Automatically attaches to your CLIs and gives them Windows desktop sight & control (`veil_screenshot`, `veil_ui_controls`, `veil_desktop_act`, `veil_cdp_eval`), long-term SurrealDB RAG memory (`veil_memory_*`), personal profile (`veil_get_profile`), and phone calling/alerts (`veil_call_user` via CallVeil).
3. **Auto-Discovered External MCPs:** Whenever you connect another MCP (Blender, DaVinci Resolve, Premiere Pro, Playwright, GitHub, Gmail, etc.), Veil automatically detects it and tells the CLI what it is and what it does.
4. **Translucent Stealth Meet Copilot:** A separate transparent, screen-capture-excluded floating window (`WDA_EXCLUDEFROMCAPTURE`) that listens to meeting/interview audio, executes demo/coding tasks natively via your CLI, and displays a crisp **Gist** on screen.
5. **Lightweight Voice Fallback:** Uses CPU-only `faster-whisper` (`int8`) + Edge/SAPI TTS **only** for API providers, CLIs without built-in voice, and Meet speaker audio — zero heavy GPU/CUDA/Kokoro bloat.
6. **CallVeil Mobile Companion:** Ring your phone, send urgent phone notifications, cut calls, or send voice commands remotely from your phone.

---

## What Veil Is NOT
- **Not a second brain or wrapper restricting the CLI:** No forced JSON-action-per-turn schemas for CLIs, no multi-step retry loops fighting the CLI, no micromanaged prompt walls.
- **Not an "Agent Mode" framework:** Modern CLIs (`agy`, `codex`, `claude`) already decide for themselves when a task needs multi-step execution.
- **Not a macro recorder:** No scripted macros or hardcoded app workflows.
- **Not a 1.5 GB GPU ML suite:** No bundled NVIDIA CUDA 12 DLLs, no Kokoro ONNX, no ZONOS3, no Sherpa-ONNX packs. Target installer size: **~180–220 MB**.

---

## The 3-Part Harness Brief
Every CLI session receives only **three** clean, dynamic pieces of context:
1. **Personal Context & SurrealDB RAG:** Who the user is (e.g., *"Hi, this is Jay Mehta, address him as sir"*) and access to personal profile + SurrealDB RAG memory when needed.
2. **Connected MCPs (`N` active):** Veil's MCP tools (calling, messaging, desktop/browser control, RAG) plus every external MCP server connected to the CLI, each auto-described in one line.
3. **Persona & Channel:** The user's chosen agent name (e.g., `Veil`, `Friday`, `Jarvis`). In Voice/CallVeil mode, act naturally and sharply like **Jarvis / Friday**; in the text chat window, respond directly like a **native CLI**.
