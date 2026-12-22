# Veil — Target File Structure & Deletion Manifest

## Target Compact Directory Tree (~7,500–9,000 Lines Total)

```text
veil/
├── __init__.py               # Version & app name
├── __main__.py               # Entry point (--mcp stdio server or Qt desktop UI)
├── config.py                 # Clean VeilConfig dataclass (~150 lines)
├── memory.py                 # SurrealDB RAG + thread history (~350 lines)
├── history.py                # Activity log with PII redaction (~180 lines)
├── call_agent.py             # CallVeil mobile companion client (~350 lines)
├── updater.py                # GitHub Release delta patch & installer updater (~220 lines)
├── resources.py              # Frozen/dev asset path resolver (~40 lines)
│
├── mcp/
│   ├── server.py             # `veil --mcp` stdio JSON-RPC server (~220 lines)
│   ├── bridge.py             # Local 127.0.0.1 HTTP bridge to live Veil UI (~110 lines)
│   └── registry.py           # Auto-register `veil` + auto-describe N connected MCPs (~220 lines)
│
├── connectors/
│   ├── base.py               # AgentTurn, ProviderStatus, API action schema, Meet prompt (~200 lines)
│   ├── harness.py            # Thin CLI pass-through + 3-part brief + !cmd + API fallback (~450 lines)
│   ├── antigravity.py        # Pure `agy` CLI persistent stream-json client (~280 lines)
│   ├── codex.py              # Persistent Codex app-server client (~450 lines)
│   ├── claude_cli.py         # Pure `claude` CLI runner (~110 lines)
│   ├── opencode_cli.py       # Pure `opencode` CLI runner (~130 lines)
│   └── openai_compat.py      # Gemini / OpenAI / OpenRouter / Ollama API fallback (~280 lines)
│
├── win32/
│   ├── screen.py             # Display 1/2 mss capture + JPEG encode (~180 lines)
│   ├── uia.py                # Windows UI Automation control tree (~280 lines)
│   ├── input.py              # Win32 SendInput mouse/keyboard/app launch (~450 lines)
│   ├── cdp.py                # Chrome/Edge DevTools Protocol client (~280 lines)
│   ├── stealth.py            # WDA_EXCLUDEFROMCAPTURE + DPI helpers (~120 lines)
│   └── subprocess_util.py    # CREATE_NO_WINDOW helper (~20 lines)
│
├── voice/
│   ├── audio.py              # MicRecorder (Silero/RMS VAD) + WASAPI LoopbackRecorder (~320 lines)
│   ├── stt.py                # CPU-only faster-whisper (int8) + OpenAI/Gemini API STT (~220 lines)
│   ├── tts.py                # Edge Neural live-stream TTS + Windows SAPI fallback (~300 lines)
│   └── wake.py               # Wake-word matching & voice enrollment (~180 lines)
│
└── ui/
    ├── app.py                # Main VeilApplication controller (~900 lines)
    ├── dashboard.py          # Workspace Chat Terminal window (~380 lines)
    ├── dashboard_html.py     # Lean Chat + Streaming + Plugins + Context UI (~1,100 lines)
    ├── bar.py + bar_html.py  # Translucent floating stealth bar (~600 lines)
    ├── meet_window.py        # Separate translucent Meet Gist overlay (~140 lines)
    ├── meet_html.py          # Meet Gist overlay HTML/CSS/JS (~280 lines)
    ├── settings.py           # Minimal Settings window (~250 lines)
    ├── settings_html.py      # Minimal Settings HTML/CSS/JS (~650 lines)
    ├── dialogs.py            # ApprovalDialog (~120 lines)
    └── web.py                # QWebChannel injector (~30 lines)
```

---

## Explicit DELETE List (Dead Code & Bloat to Remove)

| Target | Why It's Being Deleted | Est. Lines Saved |
|---|---|---|
| `veil/voice/model_pack.py` + `veil/voice/models.json` | Kokoro, Supertonic 3, ZONOS3, Sherpa-ONNX model pack downloaders | ~350 |
| Kokoro / Supertonic 3 / ZONOS3 / Sherpa code in `tts.py` & `stt.py` | Heavy GPU/ONNX voice backends replaced by CPU-only Whisper + Edge/SAPI | ~500 |
| `register_cuda_dlls()` & CUDA hooks in `stt.py` | Zero GPU/CUDA dependency | ~80 |
| `veil/macros.py` + Automations tab + macro UI/handlers | User wants AI to handle tasks organically, not scripted macros | ~650 |
| `ConversationService` & `google-antigravity` SDK code in `antigravity.py` | Antigravity always uses `agy` CLI | ~180 |
| `agent_mode`, `pin_ref_mode`, `FrameStreamBuffer` (2.5 FPS), `multi_step` retry loops in `router.py` & `app.py` | Modern CLIs handle multi-step & vision natively via MCP | ~1,400 |
| `veil/connectors/local_commands.py` (optional trim) | Keep only instant OS/UI commands (`hide`, `stop`, `end call`, `new task`), let CLIs handle everything else | ~200 |
| `veil/ui/overlay.py` (SoM number overlay) | Keep minimal or remove if CLI uses `veil_ui_controls` / `veil_screenshot` directly | ~150 |
| Redundant UI chrome (`island_html.py` duplication, RTX 3050 buttons, unused settings) | Single clean bar + streamlined Settings | ~1,200 |
| **Total Estimated Reduction** | **20,866 lines → ~8,500–10,000 lines (and ~1.5 GB → ~200 MB installer)** | **~10,000+ lines** |
