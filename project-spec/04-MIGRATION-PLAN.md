# Veil — Clean Rebuild / Compaction Plan

To keep Veil working at every step while cutting ~50% of the codebase and ~85% of the installer size, execute in **4 clean phases** on a dedicated branch (`refactor/lean-cli-harness`), then merge to `main`:

## Phase 1 — Delete Heavy Voice/ML Bloat & Dead Backends
- Delete `veil/voice/model_pack.py` and `veil/voice/models.json`.
- Strip Kokoro, Supertonic 3, ZONOS3, Sherpa-ONNX, and CUDA DLL loaders from `veil/voice/tts.py`, `veil/voice/stt.py`, and `veil/ui/app.py`.
- Strip legacy `ConversationService` and `google-antigravity` SDK paths from `veil/connectors/antigravity.py` (keep pure `agy_cli` only).
- **Gate:** Voice & Antigravity tests pass; 0 references to `kokoro`, `sherpa`, `zonos`, `supertonic`, or `cuda`.

## Phase 2 — Delete Macros, Agent Mode, Pin-Ref & 2.5 FPS Streaming
- Delete `veil/macros.py` and remove the Automations tab & macro handlers from `dashboard.py`, `dashboard_html.py`, `app.py`, and `router.py`.
- Remove `agent_mode`, `pin_ref_mode`, and `FrameStreamBuffer` from `config.py`, `router.py`, `app.py`, `bar.py`, and `win32/screen.py`.
- **Gate:** Non-UI test suite passes cleanly; `dashboard_html.py` and `app.py` drop by ~1,500+ lines.

## Phase 3 — Replace Legacy `router.py` (2,367 lines) with Lean `harness.py` (~500 lines)
- Split the thin CLI pass-through path (`agy`, `codex`, `claude_cli`, `opencode_cli`) from the optional API fallback loop (`gemini`, `openai`, `openrouter`, `ollama`).
- CLI path: `<10ms` overhead, 3-part brief, direct `!cmd` terminal, millisecond live streaming, native MCP execution (`veil --mcp` + all external MCPs).
- Meet Mode path: routes speaker questions/demo tasks natively and renders a concise **Gist** in the translucent floating `MeetWindow`.
- **Gate:** All unit & integration tests pass; total `veil/` line count drops below ~11,000 lines.

## Phase 4 — Verify, Package & Ship (`v0.3.0`)
- Run full pytest suite + live smoke test with `agy` CLI & `MeetWindow`.
- Build `VeilPatch-0.3.0.zip` (~8–10 MB) and `VeilSetup-0.3.0.exe` (~200 MB, CPU-only).
- Merge `refactor/lean-cli-harness` → `main` and push tag `v0.3.0`.
