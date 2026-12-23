# Veil — Technical Specification (`v0.3.0`)

**Project:** Veil (`veil-desktop`)  
**Version:** `0.3.0`  
**Platform:** Windows 10 (2004+) / Windows 11, Python 3.12 + PySide6 + Win32  
**License:** Zymore Source-Available Personal Non-Commercial License (see [`LICENSE`](LICENSE))

---

## 1. Core Architectural Constraints

1. **Direct Native CLI Pass-Through:** Forward user turns straight to warm CLI sessions (`agy`, `codex`, `claude`, `opencode`) without duplicate JSON planning loops or rulebook `.md` wrappers. Log `spawn_ms`, `first_token_ms`, `tool_call_ms`, and `total_ms` per turn.
2. **Hard Display Access Kill Switch (2 Modes):** Only `hybrid` (CLI calls MCP display tools on demand) and `off` (hard-blocked in `mcp_bridge.py` and `mcp_server.py`). Continuous `2.5 FPS` streaming and screenshot resizing are removed.
3. **Pixel-Accurate Grounding & Verification:**
   - `veil_screenshot` returns native full-resolution frames with monitor `origin`, `width`, `height`, and `dpi_scale_pct` (`coord_space: "pixel"`).
   - `veil_ui_controls` runs bounded BFS COM traversal (`max_depth=10`, `max_visited=450`, `max_controls=40`, `max_chars=6000`) and returns `focused_element` + explicit pixel rects/centers.
   - `veil_desktop_act` returns verified post-action `foreground_window`, `focused_element`, and `win32_error` on every call.
4. **Native-First Voice (`local_voice_enabled = False`):** Zero `faster-whisper`, Silero VAD, CUDA, or TTS imports at startup. `voice_backend` (`auto` | `cli_native` | `veil_local`) routes `agy` and `codex` to native CLI voice first and falls back to opt-in local voice only when enabled.
5. **Meet Mode (Mock Interviews):** Routes output exclusively to the stealth `meet_window.py` HUD (`WDA_EXCLUDEFROMCAPTURE`), sends a single `[Veil Context]` event on toggle ON/OFF, and tags streams `[INTERVIEWER / MEETING]` vs `[USER]`.
6. **Zero-DB Persistence:**
   - Conversations live in `.veil/conversations/<id>/` (`meta.json`, `transcript.jsonl`, `handoff.md`) with automatic cross-CLI handoff.
   - User personal context lives in `%APPDATA%\Veil\profile.md` (gitignored, editable in Settings, served via `veil_get_profile`).

---

## 2. Per-CLI Permission Mapping (Default: `auto`)

| CLI | `auto` (Default) | `review` | `bypass` |
|---|---|---|---|
| `antigravity` (`agy`) | `--mode auto` *(falls back to `--mode accept-edits` if rejected by Workspace account)* | `--mode plan` | `--dangerously-skip-permissions` |
| `codex` | `--sandbox workspace-write --ask-for-approval on-request` | `--sandbox read-only --ask-for-approval on-request` | `--yolo` |
| `claude_cli` | `--permission-mode auto` | `--permission-mode default` | `--permission-mode bypassPermissions` |
| `opencode_cli` | `--auto` | `opencode.json` (`permissions: ask`) | `--auto` |

---

## 3. Single Built-In MCP Server (`Veil --mcp`)

Stdio JSON-RPC 2.0 (`PROTOCOL_VERSION = "2024-11-05"`), zero Qt/Whisper imports, logs to `stderr` only, exposing exactly 6 raw tools:
- `veil_screenshot`
- `veil_ui_controls`
- `veil_desktop_act`
- `veil_cdp_eval`
- `veil_get_profile`
- `veil_call_user`

Auto-registered natively via `agy mcp add` (`~/.gemini/config/mcp_config.json`), `codex mcp add` (`~/.codex/config.toml`), `claude mcp add` (`~/.claude.json`), and OpenCode `opencode.json`.
