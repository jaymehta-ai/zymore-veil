"""Sleek Apple-inspired dark-glass Settings HTML/CSS UI for Veil."""

SETTINGS_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<style>
  :root {
    --bg: #080B14;
    --card: rgba(255, 255, 255, 0.045);
    --card-border: rgba(255, 255, 255, 0.09);
    --input-bg: rgba(255, 255, 255, 0.06);
    --text: #FAFAFA;
    --sub: #A1A1AA;
    --accent: #FAFAFA;
    --green: #34D399;
  }

  * { box-sizing: border-box; -webkit-font-smoothing: antialiased; }
  select { color-scheme: dark; }
  select option { background-color: #0B0E17; color: #F8FAFC; }

  html, body {
    margin: 0;
    padding: 0;
    width: 100%;
    height: 100%;
    background: transparent;
    font-family: "Segoe UI Variable", "Segoe UI", -apple-system, sans-serif;
    color: var(--text);
    overflow: hidden;
  }

  .shell {
    width: 100%;
    height: 100%;
    border-radius: 22px;
    background: linear-gradient(180deg, rgba(16, 20, 32, 0.98) 0%, rgba(9, 12, 20, 0.99) 100%);
    border: 1px solid rgba(255, 255, 255, 0.14);
    display: flex;
    flex-direction: column;
    overflow: hidden;
  }

  /* Header */
  .header {
    padding: 16px 20px 14px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    border-bottom: 1px solid rgba(255, 255, 255, 0.08);
    cursor: grab;
  }
  .header:active { cursor: grabbing; }

  .title-wrap {
    display: flex;
    align-items: center;
    gap: 10px;
  }

  .orb-dot {
    width: 18px;
    height: 18px;
    border-radius: 50%;
    background: conic-gradient(from 0deg, #38BDF8, #A855F7, #F472B6, #FBBF24, #38BDF8);
    box-shadow: 0 0 12px rgba(56, 189, 248, 0.45);
  }

  h1 {
    margin: 0;
    font-size: 16px;
    font-weight: 600;
    letter-spacing: -0.015em;
  }

  .close-x {
    width: 28px;
    height: 28px;
    border-radius: 50%;
    border: 1px solid rgba(255,255,255,0.12);
    background: rgba(255,255,255,0.06);
    color: #CBD5E1;
    cursor: pointer;
    font-size: 15px;
    display: flex;
    align-items: center;
    justify-content: center;
  }
  .close-x:hover { background: rgba(255,255,255,0.15); color: #fff; }

  /* Scroll body */
  .content {
    flex: 1;
    overflow-y: auto;
    padding: 16px 20px;
    display: flex;
    flex-direction: column;
    gap: 16px;
  }
  .content::-webkit-scrollbar { width: 5px; }
  .content::-webkit-scrollbar-thumb { background: rgba(255,255,255,0.14); border-radius: 5px; }

  .section-label {
    font-size: 11px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    color: #7DD3FC;
    margin: 0 0 8px 4px;
  }

  .card {
    background: var(--card);
    border: 1px solid var(--card-border);
    border-radius: 16px;
    padding: 12px 14px;
    display: flex;
    flex-direction: column;
    gap: 10px;
  }

  /* Detected connections pills */
  .status-item {
    display: flex;
    align-items: flex-start;
    gap: 10px;
    padding: 4px 0;
  }
  .status-dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    margin-top: 5px;
    flex-shrink: 0;
    background: #475569;
  }
  .status-dot.on {
    background: var(--green);
    box-shadow: 0 0 10px rgba(52, 211, 153, 0.8);
  }
  .status-name { font-size: 13px; font-weight: 600; color: #F1F5F9; }
  .status-detail { font-size: 12px; color: var(--sub); line-height: 1.35; }

  /* Form rows */
  .row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 14px;
    min-height: 34px;
  }
  .row-label {
    font-size: 13px;
    font-weight: 500;
    color: #E2E8F0;
  }
  .row-sub {
    font-size: 11.5px;
    color: var(--sub);
    margin-top: 2px;
  }

  select, input[type="text"], input[type="password"] {
    width: 245px;
    height: 34px;
    border-radius: 10px;
    border: 1px solid rgba(255, 255, 255, 0.13);
    background: var(--input-bg);
    color: #F8FAFC;
    font-family: inherit;
    font-size: 12.5px;
    padding: 0 10px;
    outline: none;
  }
  select option { background: #0F172A; color: #F8FAFC; }
  select:focus, input:focus { border-color: var(--accent); }

  /* Apple Toggle Switch */
  .switch {
    position: relative;
    width: 44px;
    height: 25px;
    flex-shrink: 0;
  }
  .switch input { opacity: 0; width: 0; height: 0; }
  .slider {
    position: absolute;
    inset: 0;
    border-radius: 999px;
    background: rgba(255, 255, 255, 0.16);
    cursor: pointer;
    transition: background 200ms ease;
  }
  .slider::before {
    content: "";
    position: absolute;
    width: 19px;
    height: 19px;
    left: 3px;
    top: 3px;
    border-radius: 50%;
    background: #FFFFFF;
    box-shadow: 0 2px 5px rgba(0, 0, 0, 0.35);
    transition: transform 200ms cubic-bezier(0.22, 1.25, 0.36, 1);
  }
  .switch input:checked + .slider {
    background: linear-gradient(135deg, #38BDF8, #6366F1);
  }
  .switch input:checked + .slider::before {
    transform: translateX(19px);
  }

  /* Footer */
  .footer {
    padding: 12px 20px 16px;
    border-top: 1px solid rgba(255, 255, 255, 0.08);
    display: flex;
    justify-content: flex-end;
    gap: 10px;
  }

  .btn {
    height: 36px;
    padding: 0 18px;
    border-radius: 11px;
    font-family: inherit;
    font-size: 13px;
    font-weight: 600;
    cursor: pointer;
    border: 1px solid rgba(255,255,255,0.14);
    background: rgba(255,255,255,0.06);
    color: #E2E8F0;
    transition: all 160ms ease;
  }
  .btn:hover { background: rgba(255,255,255,0.12); }

  .btn-primary {
    border: none;
    background: linear-gradient(135deg, #38BDF8 0%, #818CF8 100%);
    color: #06101F;
    box-shadow: 0 6px 20px rgba(56, 189, 248, 0.35);
  }
  .btn-primary:hover { filter: brightness(1.08); transform: translateY(-1px); }
</style>
</head>
<body>
<div class="shell">
  <div class="header" id="dragHeader">
    <div class="title-wrap">
      <div class="orb-dot"></div>
      <h1>Veil Settings</h1>
    </div>
    <button class="close-x" id="btnClose">×</button>
  </div>

  <div class="content">
    <div>
      <div class="section-label">Detected AI Connections</div>
      <div class="card" id="statusList"></div>
    </div>

    <div>
      <div class="section-label">Agent Identity &amp; Wake Word</div>
      <div class="card">
        <div class="row">
          <div>
            <div class="row-label">Agent name</div>
            <div class="row-sub">Default wake-up word (e.g. Veil, Jarvis, Friday)</div>
          </div>
          <input id="agent_name" type="text" placeholder="Veil" />
        </div>
        <div class="row">
          <div>
            <div class="row-label">What should Veil call you?</div>
            <div class="row-sub">Nickname used in startup greeting ("Hi &lt;name&gt;, how are you?")</div>
          </div>
          <input id="user_nickname" type="text" placeholder="e.g. Jay" />
        </div>
        <div class="row">
          <div>
            <div class="row-label">Greet on startup</div>
            <div class="row-sub">Speak a friendly greeting when Veil opens</div>
          </div>
          <label class="switch"><input id="greet_on_start" type="checkbox" /><span class="slider"></span></label>
        </div>
        <div class="row">
          <div>
            <div class="row-label">Require wake word in standby</div>
            <div class="row-sub" id="wakeHint">Say "Hey Veil" or "Veil open Chrome" when mic is waiting</div>
          </div>
          <label class="switch"><input id="wake_word_enabled" type="checkbox" /><span class="slider"></span></label>
        </div>
        <div class="row">
          <div>
            <div class="row-label">Custom wake word override</div>
            <div class="row-sub">Leave blank to use Agent name automatically</div>
          </div>
          <input id="wake_word" type="text" placeholder="Same as Agent name" />
        </div>
        <div class="row">
          <div>
            <div class="row-label">Train wake word on your voice</div>
            <div class="row-sub" id="wakeTrainStatus">Speak your wake word 5 times so Veil learns your voice &amp; accent</div>
          </div>
          <div style="display:flex; gap:6px; align-items:center;">
            <button class="btn" id="btnTrainWake" style="height:34px; padding:0 10px;">Train (5x)</button>
            <button class="btn" id="btnClearWake" style="height:34px; padding:0 10px;">Clear</button>
          </div>
        </div>
        <div class="row">
          <div>
            <div class="row-label">Continuous conversation mode</div>
            <div class="row-sub">Keep listening between turns after waking until idle countdown expires</div>
          </div>
          <label class="switch"><input id="conversation_mode" type="checkbox" /><span class="slider"></span></label>
        </div>
        <div class="row">
          <div>
            <div class="row-label">Conversation idle countdown</div>
            <div class="row-sub">Warn before returning to wake-word standby (5 minutes default)</div>
          </div>
          <select id="conversation_timeout_sec">
            <option value="60">1 minute (60s)</option>
            <option value="180">3 minutes (180s)</option>
            <option value="300">5 minutes (300s · Default)</option>
            <option value="600">10 minutes (600s)</option>
            <option value="900">15 minutes (900s)</option>
          </select>
        </div>
      </div>
    </div>

    <div>
      <div class="section-label">AI Brain &amp; Vision Grounding</div>
      <div class="card">
        <div class="row">
          <div class="row-label">Provider</div>
          <select id="provider">
            <option value="auto">Auto (Codex → Claude → OpenCode → Antigravity → API → Ollama)</option>
            <option value="codex">ChatGPT (Codex CLI)</option>
            <option value="claude_cli">Claude CLI</option>
            <option value="opencode_cli">OpenCode CLI</option>
            <option value="antigravity">Google Antigravity</option>
            <option value="gemini">Google Gemini API</option>
            <option value="openai">OpenAI API</option>
            <option value="openrouter">OpenRouter</option>
            <option value="ollama">Ollama (Local Vision)</option>
          </select>
        </div>
        <div class="row">
          <div class="row-label">Model override</div>
          <input id="model" type="text" placeholder="Blank = provider default" />
        </div>
        <div class="row">
          <div class="row-label">API Key</div>
          <input id="api_key" type="password" placeholder="Optional (or GEMINI/OPENAI_API_KEY)" />
        </div>
        <div class="row">
          <div>
            <div class="row-label">Codex account profile</div>
            <div class="row-sub" id="codexProfileHint">Switch or isolate free Codex accounts via CODEX_HOME</div>
          </div>
          <div style="display:flex; gap:6px; align-items:center;">
            <select id="codex_active_profile" style="width:140px;"></select>
            <button class="btn" id="btnAddCodexProf" style="height:34px; padding:0 8px;">+ Add</button>
            <button class="btn" id="btnLoginCodexProf" style="height:34px; padding:0 8px;">Login</button>
            <button class="btn" id="btnDelCodexProf" style="height:34px; padding:0 8px;">Del</button>
          </div>
        </div>
        <div class="row">
          <div>
            <div class="row-label">Custom Codex command (Docker / override)</div>
            <div class="row-sub">Leave blank for local Codex, or e.g. docker exec -i codex-2 codex</div>
          </div>
          <input id="codex_command_override" type="text" placeholder="docker exec -i codex-2 codex" />
        </div>
        <div class="row">
          <div>
            <div class="row-label">Auto-switch Codex on usage limit</div>
            <div class="row-sub">Rotate to next Codex profile automatically when quota is hit</div>
          </div>
          <label class="switch"><input id="codex_auto_failover" type="checkbox" /><span class="slider"></span></label>
        </div>
        <div class="row">
          <div class="row-label">Antigravity mode</div>
          <select id="antigravity_mode">
            <option value="auto">Auto</option>
            <option value="conversation_service">ConversationService</option>
            <option value="sdk">Python SDK</option>
            <option value="agy_cli">agy CLI</option>
          </select>
        </div>
        <div class="row">
          <div class="row-label">Ollama URL</div>
          <input id="ollama_url" type="text" placeholder="http://127.0.0.1:11434" />
        </div>
        <div class="row">
          <div class="row-label">Ollama model</div>
          <input id="ollama_model" type="text" placeholder="qwen2.5vl:7b" />
        </div>
        <div class="row">
          <div>
            <div class="row-label">Low-Token Eco Mode</div>
            <div class="row-sub">Shorter context, low reasoning effort &amp; compact prompts</div>
          </div>
          <label class="switch"><input id="low_token_mode" type="checkbox" /><span class="slider"></span></label>
        </div>
        <div class="row">
          <div>
            <div class="row-label">Screenshot quality</div>
            <div class="row-sub">Higher resolution helps click small icons &amp; browser buttons</div>
          </div>
          <select id="screenshot_quality">
            <option value="eco">Eco (960px · Lowest tokens)</option>
            <option value="balanced">Balanced (1280px · Crisp text &amp; fast)</option>
            <option value="sharp">Sharp (1600px · Best small-target precision)</option>
          </select>
        </div>
        <div class="row">
          <div>
            <div class="row-label">Set-of-Mark control badges</div>
            <div class="row-sub">Overlay [1] [2] UIA tags on AI screenshots for exact clicking</div>
          </div>
          <label class="switch"><input id="use_som_overlay" type="checkbox" /><span class="slider"></span></label>
        </div>
        <div class="row">
          <div>
            <div class="row-label">Continuous screen stream (live 2.5 FPS)</div>
            <div class="row-sub">Keep a rolling live frame buffer ready during visual &amp; multi-step tasks</div>
          </div>
          <label class="switch"><input id="continuous_screen_stream" type="checkbox" /><span class="slider"></span></label>
        </div>
        <div class="row">
          <div>
            <div class="row-label">Share screen in conversation</div>
            <div class="row-sub">Turn OFF for pure 1-on-1 voice/text chat with zero screenshots shared</div>
          </div>
          <label class="switch"><input id="share_screen_in_conversation" type="checkbox" /><span class="slider"></span></label>
        </div>
      </div>
    </div>

    <div>
      <div class="section-label">Two-Way Voice (STT &amp; TTS)</div>
      <div class="card">
        <div class="row">
          <div>
            <div class="row-label">One-Click Voice Edition</div>
            <div class="row-sub" id="voiceProfileStatus">Lightweight (base.en CPU + Edge) or Normal (RTX 3050 6GB: large-v3-turbo + Kokoro v1.0, &lt;2 GB total)</div>
          </div>
          <div style="display:flex; gap:6px; align-items:center;">
            <button class="btn" id="btnProfileLight" style="height:34px; padding:0 10px;">Lightweight</button>
            <button class="btn btn-primary" id="btnProfileNormal" style="height:34px; padding:0 10px;">Normal (RTX 3050)</button>
          </div>
        </div>
        <div class="row">
          <div class="row-label">Speech-to-Text engine</div>
          <select id="stt_engine">
            <option value="faster-whisper">Local Whisper (faster-whisper)</option>
            <option value="sherpa-nemotron">Nemotron 3.5 Streaming (sherpa-onnx CPU)</option>
            <option value="sherpa-moonshine">Moonshine v2 Streaming (Tiny EN CPU)</option>
            <option value="openai">OpenAI Transcribe</option>
            <option value="gemini">Gemini Audio</option>
          </select>
        </div>
        <div class="row">
          <div class="row-label">Whisper model</div>
          <select id="whisper_model">
            <option value="base">base (Fast multilingual — ~1.2s CPU)</option>
            <option value="base.en">base.en (Ultra-fast English — ~0.62s CPU / &lt;0.15s GPU)</option>
            <option value="distil-small.en">distil-small.en (Accurate English)</option>
            <option value="tiny">tiny (Lightest)</option>
            <option value="small">small (Multilingual accuracy)</option>
            <option value="medium">medium (Heavy)</option>
            <option value="distil-large-v3">distil-large-v3 (Best English)</option>
            <option value="large-v3-turbo">large-v3-turbo (Fastest High-Accuracy)</option>
          </select>
        </div>
        <div class="row">
          <div class="row-label">Whisper compute device</div>
          <select id="whisper_device">
            <option value="auto">Auto (NVIDIA GPU CUDA → CPU)</option>
            <option value="cuda">GPU (NVIDIA CUDA float16)</option>
            <option value="cpu">CPU (int8)</option>
          </select>
        </div>
        <div class="row">
          <div class="row-label">Voice detection (VAD)</div>
          <select id="vad_engine">
            <option value="silero">Silero Neural VAD (Fast, rejects noise)</option>
            <option value="rms">Energy RMS Gate (Classic)</option>
          </select>
        </div>
        <div class="row">
          <div>
            <div class="row-label">End-of-speech pause</div>
            <div class="row-sub" id="vadPauseLabel">Wait 1.5s of silence before sending</div>
          </div>
          <div style="display:flex; align-items:center; gap:10px; width:245px;">
            <input id="vad_silence_ms" type="range" min="300" max="3000" step="100" value="1500" style="flex:1; accent-color:#38BDF8;" />
            <span id="vadPauseVal" style="font-size:12px; color:#7DD3FC; min-width:44px; text-align:right;">1.5s</span>
          </div>
        </div>
        <div class="row">
          <div>
            <div class="row-label">Voice barge-in (interrupt)</div>
            <div class="row-sub">Stop spoken reply immediately when you start talking</div>
          </div>
          <label class="switch"><input id="barge_in_enabled" type="checkbox" /><span class="slider"></span></label>
        </div>
        <div class="row">
          <div>
            <div class="row-label">Spoken replies (TTS)</div>
            <div class="row-sub">Veil talks back naturally after each command</div>
          </div>
          <label class="switch"><input id="tts_enabled" type="checkbox" /><span class="slider"></span></label>
        </div>
        <div class="row">
          <div class="row-label">Voice personality</div>
          <div style="display:flex; gap:8px; align-items:center;">
            <select id="tts_preset" style="width:175px;">
              <option value="jarvis">Jarvis — Crisp British AI</option>
              <option value="female">Ava — Warm Fluent Female</option>
              <option value="male">Andrew — Fluent Natural Male</option>
              <option value="custom">Custom Voice Below</option>
            </select>
            <button class="btn" id="btnPreviewVoice" style="height:34px; padding:0 10px;">Test</button>
          </div>
        </div>
        <div class="row">
          <div class="row-label">Voice engine</div>
          <select id="tts_engine">
            <option value="edge">Edge Neural (Live streaming + SAPI fallback)</option>
            <option value="kokoro">Kokoro ONNX (Natural offline neural)</option>
            <option value="supertonic3">Supertonic 3 (sherpa-onnx Tier 1 CPU)</option>
            <option value="zonos3">ZONOS3-Mini (Tier 2 Studio Voice 44.1kHz)</option>
            <option value="openai">OpenAI Neural (gpt-4o-mini-tts streaming)</option>
            <option value="elevenlabs">ElevenLabs Flash v2.5 (PCM stream)</option>
            <option value="fast">Instant Local (Zero-delay SAPI)</option>
            <option value="sapi">Windows SAPI (Basic offline)</option>
            <option value="off">Off</option>
          </select>
        </div>
        <div class="row">
          <div>
            <div class="row-label">Live-stream speech (word-by-word)</div>
            <div class="row-sub">Play audio chunks immediately as they arrive instead of waiting for full sentences</div>
          </div>
          <label class="switch"><input id="tts_stream_live" type="checkbox" /><span class="slider"></span></label>
        </div>
        <div class="row">
          <div>
            <div class="row-label">Speech &amp; narration mode</div>
            <div class="row-sub">Speak all actions, ask questions only, or complete mute</div>
          </div>
          <select id="speech_mode">
            <option value="all">Full Conversation (Speak all actions)</option>
            <option value="questions_only">Ask Only (Silent actions, speak questions)</option>
            <option value="silent">Complete Mute (Silent execution)</option>
          </select>
        </div>
        <div class="row">
          <div class="row-label">Edge voice (if Custom)</div>
          <select id="tts_voice">
            <option value="en-GB-OliverNeural">Oliver (British Male / Jarvis)</option>
            <option value="en-US-AvaNeural">Ava (Warm US Female)</option>
            <option value="en-US-AndrewNeural">Andrew (Fluent US Male)</option>
            <option value="en-US-BrianNeural">Brian (Clear US Male)</option>
            <option value="en-GB-HollieNeural">Hollie (British Female)</option>
            <option value="en-AU-WilliamMultilingualNeural">William (Australian Male)</option>
          </select>
        </div>
        <div class="row">
          <div class="row-label">Kokoro voice (if Custom)</div>
          <select id="kokoro_voice">
            <option value="bm_george">bm_george (British Male / Jarvis)</option>
            <option value="af_heart">af_heart (Natural Female)</option>
            <option value="af_bella">af_bella (Warm Female)</option>
            <option value="am_adam">am_adam (Natural Male)</option>
            <option value="am_michael">am_michael (Deep Male)</option>
            <option value="bf_emma">bf_emma (British Female)</option>
          </select>
        </div>
      </div>
    </div>

    <div>
      <div class="section-label">Screens &amp; Open Windows</div>
      <div class="card">
        <div class="row">
          <div>
            <div class="row-label">Target screen for Veil</div>
            <div class="row-sub" id="screenSummary">Detecting connected displays &amp; open windows…</div>
          </div>
          <select id="target_monitor"></select>
        </div>
        <div id="windowsSummary" class="row-sub" style="line-height:1.45; max-height:92px; overflow-y:auto;"></div>
      </div>
    </div>

    <div>
      <div class="section-label">Meeting Audio, Stealth &amp; Safety</div>
      <div class="card">
        <div class="row">
          <div>
            <div class="row-label">Hear meeting / output audio</div>
            <div class="row-sub">Capture other callers via Windows WASAPI loopback</div>
          </div>
          <label class="switch"><input id="listen_meeting_audio" type="checkbox" /><span class="slider"></span></label>
        </div>
        <div class="row">
          <div>
            <div class="row-label">Meeting audio device (WASAPI Loopback)</div>
            <div class="row-sub">Auto follows active call speakers/headset, or pin a specific output device</div>
          </div>
          <select id="meet_audio_device">
            <option value="auto">Auto (Default Output)</option>
          </select>
        </div>
        <div class="row">
          <div>
            <div class="row-label">Act on meeting host commands</div>
            <div class="row-sub">Execute desktop &amp; browser commands spoken by the meeting host</div>
          </div>
          <label class="switch"><input id="meet_act_on_commands" type="checkbox" /><span class="slider"></span></label>
        </div>
        <div class="row">
          <div>
            <div class="row-label">CallVeil Internet Calling (PWA)</div>
            <div class="row-sub">Pair your phone at callveil.zymore.tech for free two-way voice calls</div>
          </div>
          <label class="switch"><input id="callveil_enabled" type="checkbox" /><span class="slider"></span></label>
        </div>
        <div class="row">
          <div>
            <div class="row-label">CallVeil server URL</div>
            <div class="row-sub" id="callveilPairHint">Copy pair link to install &amp; ring on Android</div>
          </div>
          <input id="callveil_url" type="text" placeholder="https://callveil.zymore.tech" />
        </div>
        <div class="row">
          <div class="row-label">Pair Phone &amp; Test Ring</div>
          <div style="display:flex; gap:6px; align-items:center; flex-wrap:wrap;">
            <button class="btn" id="btnCopyPairLink" style="height:34px; padding:0 10px;">Copy Pair Link</button>
            <button class="btn" id="btnRegenCallVeil" style="height:34px; padding:0 10px;">New Keys</button>
            <button class="btn" id="btnTestCallVeil" style="height:34px; padding:0 10px;">Ring Phone</button>
          </div>
        </div>
        <div class="row">
          <div>
            <div class="row-label">Pairing Device ID</div>
            <div class="row-sub" id="cvDeviceDisplay" style="font-family:monospace;">Generating…</div>
          </div>
          <button class="btn" id="btnCopyCvDevice" style="height:34px; padding:0 10px;">Copy ID</button>
        </div>
        <div class="row">
          <div>
            <div class="row-label">Pairing Call Secret</div>
            <div class="row-sub" id="cvSecretDisplay" style="font-family:monospace;">••••••••••••</div>
          </div>
          <div style="display:flex; gap:6px; align-items:center;">
            <button class="btn" id="btnToggleCvSecret" style="height:34px; padding:0 10px;">Show</button>
            <button class="btn" id="btnCopyCvSecret" style="height:34px; padding:0 10px;">Copy Secret</button>
          </div>
        </div>
        <div class="row">
          <div>
            <div class="row-label">Away Phone Alerts</div>
            <div class="row-sub">Forward permission prompts to your phone when you're away from PC</div>
          </div>
          <label class="switch"><input id="away_phone_alerts" type="checkbox" /><span class="slider"></span></label>
        </div>
        <div class="row">
          <div>
            <div class="row-label">Phone Alert Style</div>
            <div class="row-sub">Ring as an incoming call or send a quiet notification</div>
          </div>
          <select id="callveil_notify_mode">
            <option value="call">Ring Phone (Call me)</option>
            <option value="notify">Notification Only (Busy)</option>
          </select>
        </div>
        <div class="row">
          <div>
            <div class="row-label">Meeting Stealth</div>
            <div class="row-sub">Hide Veil from Discord, Google Meet, Zoom &amp; OBS shares</div>
          </div>
          <label class="switch"><input id="stealth_capture" type="checkbox" /><span class="slider"></span></label>
        </div>
        <div class="row">
          <div>
            <div class="row-label">Display Access (Hard Kill Switch)</div>
            <div class="row-sub">Hybrid lets the CLI view/act on demand; Off hard-blocks all screen/UI/CDP tools</div>
          </div>
          <select id="execution_mode">
            <option value="hybrid">Hybrid (On-Demand Display Access)</option>
            <option value="off">Off (No Display Access — Hard Blocked)</option>
          </select>
        </div>
        <div class="row">
          <div>
            <div class="row-label">Local Voice Stack (Opt-In: Whisper + Silero + TTS)</div>
            <div class="row-sub">Off by default so startup stays instant; enable only if you want Veil local voice fallback</div>
          </div>
          <label class="switch"><input id="local_voice_enabled" type="checkbox" /><span class="slider"></span></label>
        </div>
        <div class="row">
          <div>
            <div class="row-label">Voice Backend Routing</div>
            <div class="row-sub">Auto prefers CLI native voice first (agy / codex) and falls back to local voice only if opted in</div>
          </div>
          <select id="voice_backend">
            <option value="auto">Auto (CLI Native First)</option>
            <option value="cli_native">CLI Native Only</option>
            <option value="veil_local">Veil Local Voice Only</option>
          </select>
        </div>
        <div class="row">
          <div>
            <div class="row-label">Appearance Style &amp; Theme</div>
            <div class="row-sub">Choose Dark/Light monochrome style across Veil</div>
          </div>
          <select id="ui_style">
            <option value="obsidian">Obsidian Black (Dark)</option>
            <option value="paper">Paper White (Light)</option>
            <option value="midnight">Midnight Slate (Dark)</option>
            <option value="contrast">High-Contrast OLED (Black)</option>
          </select>
        </div>
        <div class="row">
          <div>
            <div class="row-label">Zymore Floating Style</div>
            <div class="row-sub">Choose Zymore Buddy companion or Zymore Capsule bar</div>
          </div>
          <select id="bar_style">
            <option value="pet">Zymore Buddy (Companion)</option>
            <option value="island">Zymore Capsule (Bar)</option>
          </select>
        </div>
        <div class="row">
          <div>
            <div class="row-label">Open chat window on startup</div>
            <div class="row-sub">Automatically open the full Veil chat &amp; workspace panel when launched</div>
          </div>
          <label class="switch"><input id="open_dashboard_on_start" type="checkbox" /><span class="slider"></span></label>
        </div>
        <div class="row">
          <div>
            <div class="row-label">Start hidden in background tray</div>
            <div class="row-sub">Open anytime with Ctrl+Space</div>
          </div>
          <label class="switch"><input id="start_hidden" type="checkbox" /><span class="slider"></span></label>
        </div>
        <div class="row">
          <div>
            <div class="row-label">Default Reasoning Effort</div>
            <div class="row-sub">Default is Low for fast turns; clamped automatically to each model's supported levels</div>
          </div>
          <select id="thinking_effort">
            <option value="low">Low (Default)</option>
            <option value="medium">Medium</option>
            <option value="high">High</option>
            <option value="xhigh">XHigh</option>
            <option value="max">Max</option>
            <option value="ultra">Ultra</option>
          </select>
        </div>
        <div class="row">
          <div>
            <div class="row-label">Action permission mode</div>
            <div class="row-sub">Resolved CLI command: <code id="permFlagPreview" style="color:#38BDF8;">agy --effort low --mode auto</code></div>
          </div>
          <select id="permission_mode">
            <option value="auto">Auto (Default)</option>
            <option value="review">Review / Manual</option>
            <option value="bypass">Bypass / Full</option>
          </select>
        </div>
        <div class="row">
          <div>
            <div class="row-label">Show live subtitles above companion</div>
            <div class="row-sub">Optional floating caption pill above the companion (always hidden when idle)</div>
          </div>
          <label class="switch"><input id="show_subtitles" type="checkbox" /><span class="slider"></span></label>
        </div>
        <div class="row">
          <div>
            <div class="row-label">One-way subtitle mode (No TTS)</div>
            <div class="row-sub">Speak to Veil and see replies only as subtitles above the companion with zero spoken audio</div>
          </div>
          <label class="switch"><input id="one_way_subtitles" type="checkbox" /><span class="slider"></span></label>
        </div>
        <div class="row">
          <div>
            <div class="row-label">CLI Debug Terminal (Optional)</div>
            <div class="row-sub">Normal voice &amp; agent runs stay 100% hidden in ConPTY; open a terminal only for debugging</div>
          </div>
          <button class="btn" id="btnOpenDebugTerminal" type="button" style="height:34px; padding:0 12px;" onclick="bridge && bridge.on_open_debug_terminal()">Open Debug Terminal</button>
        </div>
        <div class="row">
          <div>
            <div class="row-label">Redact PII &amp; keys in activity log</div>
            <div class="row-sub">Mask emails, Bearer tokens &amp; API keys in saved history</div>
          </div>
          <label class="switch"><input id="redact_pii_in_history" type="checkbox" /><span class="slider"></span></label>
        </div>
        <div class="row">
          <div>
            <div class="row-label">Save screenshots in Dashboard</div>
            <div class="row-sub">Keep turn screenshots for review (turn off for privacy/speed)</div>
          </div>
          <label class="switch"><input id="save_screenshots_in_history" type="checkbox" /><span class="slider"></span></label>
        </div>
      </div>
    </div>

    <div>
      <div class="section-label">Personal Context &amp; Autofill Profile</div>
      <div class="card">
        <div class="row">
          <div class="row-label">First name</div>
          <input type="text" id="profile_first_name" placeholder="Jay" />
        </div>
        <div class="row">
          <div class="row-label">Last name</div>
          <input type="text" id="profile_last_name" placeholder="Mehta" />
        </div>
        <div class="row">
          <div class="row-label">Email address</div>
          <input type="text" id="profile_email" placeholder="you@example.com" />
        </div>
        <div class="row">
          <div class="row-label">Phone number</div>
          <input type="text" id="profile_phone" placeholder="+91 ..." />
        </div>
        <div class="row" style="align-items:flex-start;">
          <div>
            <div class="row-label">Personal context window</div>
            <div class="row-sub">Shared with all attached CLIs &amp; autofill</div>
          </div>
          <textarea id="personal_context" rows="3" style="width:280px;background:rgba(255,255,255,0.06);border:1px solid rgba(255,255,255,0.14);border-radius:8px;color:#F8FAFC;padding:6px 8px;font-size:12px;" placeholder="Role, company, preferences, addresses..."></textarea>
        </div>
      </div>
    </div>

    <div>
      <div class="section-label">App Updates &amp; Version</div>
      <div class="card">
        <div class="row">
          <div>
            <div class="row-label">Auto-update on launch</div>
            <div class="row-sub" id="updateStatusLine">Automatically downloads &amp; installs lightweight patches on launch…</div>
            <div id="updateProgressWrap" style="display:none; margin-top:6px; width:260px; height:6px; border-radius:999px; background:rgba(255,255,255,0.1); overflow:hidden;">
              <div id="updateProgressBar" style="width:0%; height:100%; background:linear-gradient(90deg,#38BDF8,#818CF8); transition:width 140ms linear;"></div>
            </div>
          </div>
          <label class="switch"><input id="auto_check_updates" type="checkbox" /><span class="slider"></span></label>
        </div>
        <div class="row">
          <div>
            <div class="row-label">Send anonymous install &amp; usage diagnostics</div>
            <div class="row-sub">Shares only an anonymous install ID, app version, and OS for quality improvement. <a href="https://labs.zymore.tech/terms" target="_blank" style="color:inherit;text-decoration:underline;">Terms &amp; Privacy</a></div>
          </div>
          <label class="switch"><input id="telemetry_enabled" type="checkbox" /><span class="slider"></span></label>
        </div>
        <div class="row">
          <div>
            <div class="row-label">Update manifest / Releases URL</div>
            <div class="row-sub">Host a JSON manifest or GitHub Releases latest API URL</div>
          </div>
          <input id="update_manifest_url" type="text" placeholder="https://.../update.json" />
        </div>
        <div class="row" style="justify-content:flex-end; gap:8px;">
          <button class="btn" id="btnCheckUpdate">Check for Updates</button>
          <button class="btn btn-primary" id="btnInstallUpdate" style="display:none;">Download &amp; Install Update</button>
        </div>
      </div>
    </div>
  </div>

  <div class="footer" style="justify-content:space-between; align-items:center;">
    <span style="font-size:11px; color:var(--sub); opacity:0.75;">Developed by Zymore Technologies (Jay Mehta)</span>
    <div style="display:flex; gap:8px;">
      <button class="btn" id="btnCancel">Cancel</button>
      <button class="btn btn-primary" id="btnSave">Save Changes</button>
    </div>
  </div>
</div>

<script src="qrc:///qtwebchannel/qwebchannel.js"></script>
<script>
let bridge = null;

function escHtml(s) {
  return String(s ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

// Refresh only live provider/display/window status panels without touching user-edited inputs.
function updateStatuses(payload) {
  const list = document.getElementById("statusList");
  list.innerHTML = "";
  for (const st of payload.statuses || []) {
    const row = document.createElement("div");
    row.className = "status-item";
    row.innerHTML = `
      <div class="status-dot ${st.available ? "on" : ""}"></div>
      <div>
        <div class="status-name">${escHtml(st.name)}</div>
        <div class="status-detail">${escHtml(st.detail)}</div>
      </div>`;
    list.appendChild(row);
  }

  const displays = payload.displays || [];
  const windows = payload.windows || [];
  const monSel = document.getElementById("target_monitor");
  const prevChoice = monSel.value;
  monSel.innerHTML = "";
  for (const d of displays) {
    const opt = document.createElement("option");
    opt.value = String(d.index);
    opt.textContent = d.name;
    monSel.appendChild(opt);
  }
  if (!displays.length) {
    const opt = document.createElement("option");
    opt.value = "1";
    opt.textContent = "Display 1 (Primary)";
    monSel.appendChild(opt);
  }
  const desired = prevChoice || String(payload.target_monitor || 1);
  monSel.value = desired;
  document.getElementById("screenSummary").textContent =
    `${displays.length} screen${displays.length === 1 ? "" : "s"} · ${windows.length} open window${windows.length === 1 ? "" : "s"}`;
  document.getElementById("windowsSummary").innerHTML = windows
    .slice(0, 12)
    .map(w => `• [Display ${escHtml(w.monitor)}] ${escHtml(w.title || "")}`)
    .join("<br>");
}

function hydrate(payload) {
  const c = payload.config || {};
  const loopDevs = payload.loopback_devices || [];
  const meetSel = document.getElementById("meet_audio_device");
  if (meetSel) {
    meetSel.innerHTML = `<option value="auto">Auto (Default Output)</option>`;
    for (const d of loopDevs) {
      const opt = document.createElement("option");
      opt.value = String(d.name || "");
      opt.textContent = d.is_default ? `${d.name} ★` : String(d.name || "");
      meetSel.appendChild(opt);
    }
    const wantDev = c.meet_audio_device || "auto";
    if ([...meetSel.options].some(o => o.value === wantDev)) meetSel.value = wantDev;
  }

  for (const id of ["agent_name","user_nickname","wake_word","provider","model","thinking_effort","api_key","codex_command_override","antigravity_mode","ollama_url","ollama_model","voice_backend","stt_engine","whisper_model","whisper_device","vad_engine","speech_mode","tts_preset","tts_engine","tts_voice","kokoro_voice","meet_audio_device","permission_mode","execution_mode","ui_style","bar_style","update_manifest_url","callveil_url","callveil_notify_mode","profile_first_name","profile_last_name","profile_email","profile_phone","personal_context"]) {
    const el = document.getElementById(id);
    if (el && c[id] !== undefined) el.value = c[id];
  }
  const pf = document.getElementById("permFlagPreview");
  if (pf && payload.permission_preview) pf.textContent = payload.permission_preview;
  window._codexProfiles = Array.isArray(c.codex_profiles) ? c.codex_profiles : [];
  renderCodexProfiles(c.codex_active_profile || "");
  window._cvDevice = c.callveil_device_id || "";
  window._cvSecret = c.callveil_secret || "";
  window._cvSecretVisible = false;
  renderCallVeilKeys();
  updateWakeHint();
  const vadEl = document.getElementById("vad_silence_ms");
  if (vadEl) {
    vadEl.value = c.vad_silence_ms || 1500;
    updateVadLabel(vadEl.value);
  }
  if (c.conversation_timeout_sec !== undefined) {
    const ct = document.getElementById("conversation_timeout_sec");
    if (ct) ct.value = String(c.conversation_timeout_sec);
  }
  for (const id of ["greet_on_start","local_voice_enabled","show_subtitles","one_way_subtitles","wake_word_enabled","conversation_mode","low_token_mode","codex_auto_failover","use_som_overlay","barge_in_enabled","tts_enabled","tts_stream_live","listen_meeting_audio","callveil_enabled","away_phone_alerts","stealth_capture","open_dashboard_on_start","start_hidden","redact_pii_in_history","save_screenshots_in_history","auto_check_updates"]) {
    const el = document.getElementById(id);
    if (el) el.checked = !!c[id];
  }
  if (payload.app_version) {
    setUpdateStatus(`Current version v${payload.app_version}`, false);
  }

  updateStatuses({
    statuses: payload.statuses || [],
    displays: payload.displays || [],
    windows: payload.windows || [],
    target_monitor: c.target_monitor || 1,
  });
  document.getElementById("target_monitor").value = String(c.target_monitor || 1);
}

function updateWakeHint() {
  const custom = (document.getElementById("wake_word").value || "").trim();
  const name = (document.getElementById("agent_name").value || "").trim() || "Veil";
  const ww = custom || name;
  document.getElementById("wakeHint").textContent = `Say "Hey ${ww}" or "${ww} open Chrome" when mic is in standby`;
}
document.getElementById("agent_name").addEventListener("input", updateWakeHint);
document.getElementById("wake_word").addEventListener("input", updateWakeHint);

function updateVadLabel(ms) {
  const sec = (Number(ms) / 1000).toFixed(1);
  document.getElementById("vadPauseVal").textContent = `${sec}s`;
  document.getElementById("vadPauseLabel").textContent = `Wait ${sec}s (${ms} ms) of silence before sending`;
}
document.getElementById("vad_silence_ms").addEventListener("input", (e) => updateVadLabel(e.target.value));

function collect() {
  const data = {};
  for (const id of ["agent_name","user_nickname","wake_word","provider","model","thinking_effort","api_key","codex_active_profile","codex_command_override","antigravity_mode","ollama_url","ollama_model","voice_backend","stt_engine","whisper_model","whisper_device","vad_engine","speech_mode","tts_preset","tts_engine","tts_voice","kokoro_voice","meet_audio_device","permission_mode","execution_mode","ui_style","bar_style","update_manifest_url","callveil_url","callveil_notify_mode","profile_first_name","profile_last_name","profile_email","profile_phone","personal_context"]) {
    const el = document.getElementById(id);
    if (el) data[id] = el.value;
  }
  data.codex_profiles = window._codexProfiles || [];
  data.callveil_device_id = window._cvDevice || "";
  data.callveil_secret = window._cvSecret || "";
  data.vad_silence_ms = Number(document.getElementById("vad_silence_ms").value || 750);
  data.conversation_timeout_sec = Number(document.getElementById("conversation_timeout_sec").value || 300);
  data.target_monitor = Number(document.getElementById("target_monitor").value || 1);
  for (const id of ["greet_on_start","local_voice_enabled","show_subtitles","one_way_subtitles","wake_word_enabled","conversation_mode","low_token_mode","codex_auto_failover","use_som_overlay","barge_in_enabled","tts_enabled","tts_stream_live","listen_meeting_audio","callveil_enabled","away_phone_alerts","stealth_capture","open_dashboard_on_start","start_hidden","redact_pii_in_history","save_screenshots_in_history","auto_check_updates"]) {
    const el = document.getElementById(id);
    if (el) data[id] = el.checked;
  }
  return data;
}

function setWakeTrainStatus(text, training) {
  const el = document.getElementById("wakeTrainStatus");
  if (el && text) el.textContent = text;
  const btn = document.getElementById("btnTrainWake");
  if (btn) btn.textContent = training ? "Listening…" : "Train (5x)";
}

function setVoiceProfileStatus(text, profile) {
  const el = document.getElementById("voiceProfileStatus");
  if (el && text) el.textContent = text;
  if (profile === "normal") {
    document.getElementById("stt_engine").value = "faster-whisper";
    document.getElementById("whisper_model").value = "large-v3-turbo";
    document.getElementById("whisper_device").value = "auto";
    document.getElementById("tts_engine").value = "kokoro";
    const sl = document.getElementById("tts_stream_live");
    if (sl) sl.checked = true;
  } else if (profile === "lightweight") {
    document.getElementById("stt_engine").value = "faster-whisper";
    document.getElementById("whisper_model").value = "base.en";
    document.getElementById("whisper_device").value = "cpu";
    document.getElementById("tts_engine").value = "edge";
    const sl = document.getElementById("tts_stream_live");
    if (sl) sl.checked = true;
  }
}

function setUpdateStatus(text, canInstall, pct) {
  const el = document.getElementById("updateStatusLine");
  if (el) el.textContent = text || "";
  const btn = document.getElementById("btnInstallUpdate");
  if (btn) btn.style.display = canInstall ? "inline-flex" : "none";
  const wrap = document.getElementById("updateProgressWrap");
  const bar = document.getElementById("updateProgressBar");
  if (wrap && bar) {
    if (typeof pct === "number" && pct >= 0 && pct <= 100) {
      wrap.style.display = "block";
      bar.style.width = `${pct}%`;
    } else {
      wrap.style.display = "none";
      bar.style.width = "0%";
    }
  }
}

document.getElementById("btnClose").addEventListener("click", () => bridge && bridge.on_cancel());
document.getElementById("btnCancel").addEventListener("click", () => bridge && bridge.on_cancel());
document.getElementById("btnSave").addEventListener("click", () => bridge && bridge.on_save(JSON.stringify(collect())));
document.getElementById("btnPreviewVoice").addEventListener("click", () => bridge && bridge.on_preview_voice(JSON.stringify(collect())));
document.getElementById("btnProfileLight").addEventListener("click", () => {
  setVoiceProfileStatus("Switching to Veil Lightweight (base.en CPU + Edge Live)…", "lightweight");
  bridge && bridge.on_apply_voice_profile("lightweight");
});
document.getElementById("btnProfileNormal").addEventListener("click", () => {
  setVoiceProfileStatus("Downloading Veil Normal (~1.15 GB: large-v3-turbo + Kokoro v1.0)…", "");
  bridge && bridge.on_apply_voice_profile("normal");
});
function renderCallVeilKeys() {
  const devEl = document.getElementById("cvDeviceDisplay");
  const secEl = document.getElementById("cvSecretDisplay");
  const togEl = document.getElementById("btnToggleCvSecret");
  if (devEl) devEl.textContent = window._cvDevice || "(not generated yet)";
  if (secEl) {
    const s = window._cvSecret || "";
    secEl.textContent = window._cvSecretVisible ? (s || "(not generated yet)") : (s ? "•".repeat(Math.min(18, s.length)) : "(not generated yet)");
  }
  if (togEl) togEl.textContent = window._cvSecretVisible ? "Hide" : "Show";
}

function randomHex(bytes) {
  const buf = new Uint8Array(bytes);
  crypto.getRandomValues(buf);
  return Array.from(buf, b => b.toString(16).padStart(2, "0")).join("");
}

function randomUrlSafe(bytes) {
  const buf = new Uint8Array(bytes);
  crypto.getRandomValues(buf);
  return btoa(String.fromCharCode(...buf)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function copyTextReliable(text) {
  const value = String(text || "");
  if (!value) return false;
  if (bridge && typeof bridge.on_copy_text === "function") {
    bridge.on_copy_text(value);
  }
  if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
    navigator.clipboard.writeText(value).catch(() => {});
  }
  try {
    const ta = document.createElement("textarea");
    ta.value = value;
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.focus();
    ta.select();
    document.execCommand("copy");
    document.body.removeChild(ta);
  } catch (_) {}
  return true;
}

document.getElementById("btnCopyPairLink").addEventListener("click", () => {
  const base = (document.getElementById("callveil_url").value || "https://callveil.zymore.tech").trim().replace(/\/+$/, "");
  const link = `${base}/?device=${encodeURIComponent(window._cvDevice || "")}&secret=${encodeURIComponent(window._cvSecret || "")}`;
  copyTextReliable(link);
  document.getElementById("callveilPairHint").textContent = "Copied pair link! Open on Android Chrome & install.";
});
document.getElementById("btnCopyCvDevice").addEventListener("click", () => {
  copyTextReliable(window._cvDevice || "");
  document.getElementById("callveilPairHint").textContent = "Copied Device ID.";
});
document.getElementById("btnCopyCvSecret").addEventListener("click", () => {
  copyTextReliable(window._cvSecret || "");
  document.getElementById("callveilPairHint").textContent = "Copied Call Secret.";
});
document.getElementById("btnToggleCvSecret").addEventListener("click", () => {
  window._cvSecretVisible = !window._cvSecretVisible;
  renderCallVeilKeys();
});
document.getElementById("btnRegenCallVeil").addEventListener("click", () => {
  window._cvDevice = "veil-" + randomHex(12);
  window._cvSecret = randomUrlSafe(24);
  renderCallVeilKeys();
  document.getElementById("callveilPairHint").textContent = "Generated new keys — click Save to apply.";
});
function renderCodexProfiles(selectedName) {
  const sel = document.getElementById("codex_active_profile");
  if (!sel) return;
  const list = window._codexProfiles || [];
  sel.innerHTML = "";
  const defOpt = document.createElement("option");
  defOpt.value = "";
  defOpt.textContent = "Default (~/.codex)";
  sel.appendChild(defOpt);
  for (const p of list) {
    const opt = document.createElement("option");
    opt.value = p.name;
    opt.textContent = p.name;
    sel.appendChild(opt);
  }
  sel.value = selectedName || "";
}

document.getElementById("btnAddCodexProf").addEventListener("click", () => {
  const raw = window.prompt("New Codex profile name (e.g. Account 2):", `Account ${(window._codexProfiles || []).length + 2}`);
  const name = (raw || "").trim();
  if (!name) return;
  const list = window._codexProfiles || [];
  if (!list.some((p) => p.name.toLowerCase() === name.toLowerCase())) {
    list.push({ name, codex_home: "", command: "" });
  }
  window._codexProfiles = list;
  renderCodexProfiles(name);
  document.getElementById("codexProfileHint").textContent = `Added '${name}'. Click Login to sign in.`;
});

document.getElementById("btnDelCodexProf").addEventListener("click", () => {
  const sel = document.getElementById("codex_active_profile");
  const cur = (sel.value || "").trim();
  if (!cur) return;
  window._codexProfiles = (window._codexProfiles || []).filter((p) => p.name !== cur);
  renderCodexProfiles("");
});

document.getElementById("btnLoginCodexProf").addEventListener("click", () => {
  const cur = (document.getElementById("codex_active_profile").value || "").trim();
  const cmd = (document.getElementById("codex_command_override").value || "").trim();
  document.getElementById("codexProfileHint").textContent = `Opening login for '${cur || "Default"}'...`;
  bridge && bridge.on_login_codex(JSON.stringify({ name: cur, command: cmd }));
});

document.getElementById("btnTestCallVeil").addEventListener("click", () => {
  bridge && bridge.on_test_callveil("Test ring from Veil Settings");
  document.getElementById("callveilPairHint").textContent = "Ring sent to CallVeil!";
});
document.getElementById("btnTrainWake").addEventListener("click", () => {
  const ww = (document.getElementById("wake_word").value || "").trim() || (document.getElementById("agent_name").value || "").trim() || "Veil";
  setWakeTrainStatus(`Speak "${ww}" clearly 5 times (0/5)…`, true);
  bridge && bridge.on_train_wake(ww);
});
document.getElementById("btnClearWake").addEventListener("click", () => {
  const ww = (document.getElementById("wake_word").value || "").trim() || (document.getElementById("agent_name").value || "").trim() || "Veil";
  setWakeTrainStatus("Cleared voice training for wake word.", false);
  bridge && bridge.on_clear_wake(ww);
});
document.getElementById("btnCheckUpdate").addEventListener("click", () => {
  setUpdateStatus("Checking for updates…", false);
  bridge && bridge.on_check_updates(document.getElementById("update_manifest_url").value || "");
});
document.getElementById("btnInstallUpdate").addEventListener("click", () => {
  setUpdateStatus("Downloading & verifying update…", false);
  bridge && bridge.on_install_update();
});

let dragging = false, lx = 0, ly = 0;
document.getElementById("dragHeader").addEventListener("mousedown", (e) => {
  if (e.target.closest("button")) return;
  dragging = true; lx = e.screenX; ly = e.screenY;
});
window.addEventListener("mousemove", (e) => {
  if (!dragging || !bridge) return;
  const dx = e.screenX - lx, dy = e.screenY - ly;
  lx = e.screenX; ly = e.screenY;
  if (dx || dy) bridge.on_drag(dx, dy);
});
window.addEventListener("mouseup", () => { dragging = false; });

new QWebChannel(qt.webChannelTransport, (channel) => {
  bridge = channel.objects.settingsBridge;
  bridge.on_ready();
});
</script>
</body>
</html>
"""
