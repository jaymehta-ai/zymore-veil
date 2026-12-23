# Veil — Technical Specification (`v0.4.0`)

**Project:** Veil (`veil-desktop`)  
**Version:** `0.4.0`  
**Platform:** Windows 10 (2004+) / Windows 11 (x64), Python 3.12 + PySide6 + Win32 + React/Vite  
**Installer:** `dist\installer\VeilSetup-0.4.0.exe` (Inno Setup 7 wrapping PyInstaller `dist\Veil\`)  
**License:** Zymore Source-Available Personal Non-Commercial License (see [`LICENSE`](LICENSE))

---

## 1. Core Architectural Contracts

1. **Unified ACP v1 Client with Direct CLI Fallback:** `veil/connectors/acp_client.py` speaks JSON-RPC 2.0 ACP v1 over stdio (`initialize`, `session/new`, `session/load`, `session/prompt`, `session/cancel`, `session/set_mode`, `session/request_permission`, `session/update`) for `agy acp`, `opencode acp`, `claude-agent-acp`, and `codex-acp`. Mode-change notifications (`accept-edits`, `default`, `auto`, `plan`) update state only and never emit assistant prose. Direct CLI connectors remain available when ACP binaries are absent.
2. **Local Unified Server & Shared React UI:** `veil/server.py` binds `127.0.0.1:<port>` (IPv4 only, `--no-proxy-server` on Qt WebEngine) serving `frontend/dist`, `/api/health`, `/api/state`, and `/ws`. `DashboardDialog` stays pre-warmed and hides on close, wraps root React in `ErrorBoundary`, normalizes incoming WS payloads defensively, auto-reloads on `renderProcessTerminated`, uses physical 125%-safe `WM_NCHITTEST` via `GetWindowRect` for Win11 Snap Layouts, and avoids `backdrop-blur` rules for flicker-free rendering.
3. **Hidden ConPTY Live Voice & Lazy Dictate:**
   - Live CLI voice runs in `HiddenConPTYVoice` (`pywinpty` + `pyte` VT100 screen emulation) with zero visible console windows.
   - `voice_state` transitions strictly from `connecting` -> `listening` only after confirmed live banner detection (resetting cleanly to `idle` on failure/timeout).
   - Broadcasts use lightweight `voice_state` updates with `screen_sig` diffing and consecutive `(role, text)` dedup.
   - Composer **Dictate** mode uses lazy-loaded `faster-whisper` STT without launching a spoken call.
4. **Hard Display Access Kill Switch (2 Modes):** `hybrid` (CLI calls MCP display tools on demand) and `off` (hard-blocked in `mcp_bridge.py` and `mcp_server.py`, returning `{"blocked": true, "reason": "Display access is turned off"}`).
5. **Skydive-Style Capture, Action & Annotation Pipeline:**
   - `screen.py` uses `dxcam` (`backend="dxgi"`, `processor_backend="numpy"`) with fallback `winrt` -> `mss`, returning native full-resolution frames with monitor `origin`, `width`, `height`, and `dpi_scale_pct` (`coord_space: "pixel"`).
   - `wait_for_settle()` detects UI stabilization locally while ignoring caret-sized jitter.
   - `veil_desktop_act` supports single or batched actions (up to 6 steps), aborts on kill switch/error/review denial, and returns verified `foreground_window`, `focused_element`, `settled`, `settle_ms`, `changed_bbox`, and an inline MCP `image` content block (`frame_mode="full" | "changed_crop" | "none"`).
   - `veil_annotate` renders click-through, `WDA_EXCLUDEFROMCAPTURE` vector overlays on `AnnotateOverlay` with optional `winocr` text-target grounding and auto-expiring TTL.
6. **Global Zero-DB Persistence:**
   - Conversations live in `%APPDATA%\Veil\conversations\` with atomic `index.json`, `<id>/meta.json`, append-only `transcript.jsonl`, and `handoff.md`. Legacy `<workspace>\.veil\conversations\*` folders auto-migrate on startup.
   - Personal context lives in `%APPDATA%\Veil\profile.md` (gitignored, served via `veil_get_profile`, with short clean name extraction preserving honorifics).
7. **Packaging & Frozen Resources:**
   - `veil.resources.find_resource()` resolves `frontend/dist` and assets across both source checkouts and PyInstaller `_internal/`.
   - `installer/veil.iss` compiles `dist\Veil\*` into a single LZMA2-compressed installer executable `dist\installer\VeilSetup-0.4.0.exe` (x64, per-user by default under `%LOCALAPPDATA%\Programs\Veil`, Start Menu/Desktop shortcuts, optional auto-start, uninstaller).

---

## 2. Per-CLI Permission Mapping (Default: `auto`)

| CLI | `auto` (Default) | `review` | `bypass` / `turbo` |
|---|---|---|---|
| `antigravity` (`agy`) | `--mode auto` *(falls back to `--mode accept-edits` if rejected by Workspace account)* | `--mode plan` | `--mode accept-edits --dangerously-skip-permissions` *(stripped from interactive ConPTY voice)* |
| `codex` | `--sandbox workspace-write --ask-for-approval on-request` | `--sandbox read-only --ask-for-approval on-request` | `--yolo` |
| `claude_cli` | `--permission-mode auto` | `--permission-mode default` | `--permission-mode bypassPermissions` |
| `opencode_cli` | `--auto` | `opencode.json` (`permissions: ask`) | `--auto` |

In `review` mode, destructive/gated actions raise an always-on-top `ApprovalDialog` and broadcast `permission_prompt` over `/ws` instead of silently cancelling.

---

## 3. Single Built-In MCP Server (`Veil --mcp`)

Stdio JSON-RPC 2.0 (`PROTOCOL_VERSION = "2024-11-05"`), zero Qt/Whisper imports, logs to `stderr` only, exposing **7 tools**:
- `veil_screenshot`
- `veil_ui_controls`
- `veil_desktop_act`
- `veil_cdp_eval`
- `veil_annotate`
- `veil_get_profile`
- `veil_call_user`

Auto-registered natively via `agy mcp add` (`~/.gemini/config/mcp_config.json`), `codex mcp add` (`~/.codex/config.toml`), `claude mcp add` (`~/.claude.json`), and OpenCode `opencode.json`.
