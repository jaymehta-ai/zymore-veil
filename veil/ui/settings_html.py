"""Antigravity-matched left-rail Settings UI (Preferences / Agent / System) on Onyx tokens."""

SETTINGS_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<style>
  :root {
    --rail: #111216;
    --pane: #0A0B0E;
    --card: #12141A;
    --line: rgba(255, 255, 255, 0.08);
    --line-strong: rgba(255, 255, 255, 0.14);
    --text: #F4F5F7;
    --sub: #8A909E;
    --blue: #2563EB;
    --green: #34D399;
    --active: rgba(255, 255, 255, 0.08);
  }
  * { box-sizing: border-box; -webkit-font-smoothing: antialiased; cursor: default !important; }
  html, body {
    margin: 0; padding: 0; width: 100%; height: 100%;
    background: transparent; color: var(--text);
    font-family: "Google Sans", "Inter", "Segoe UI Variable", "Segoe UI", system-ui, sans-serif;
    user-select: none; overflow: hidden;
  }
  .shell {
    width: 100%; height: 100%; border-radius: 16px;
    background: var(--pane);
    border: 1px solid var(--line-strong);
    box-shadow: 0 24px 64px rgba(0, 0, 0, 0.65);
    display: flex; overflow: hidden;
  }

  /* Left Rail */
  .rail {
    width: 210px; flex-shrink: 0;
    background: var(--rail);
    border-right: 1px solid var(--line);
    padding: 14px 10px;
    display: flex; flex-direction: column; gap: 4px;
  }
  .rail-search {
    width: 100%; height: 32px; padding: 0 10px; margin-bottom: 8px;
    border-radius: 9px; border: 1px solid var(--line);
    background: rgba(255, 255, 255, 0.05); color: var(--text);
    font-family: inherit; font-size: 12.5px; outline: none;
  }
  .rail-search:focus { border-color: var(--blue); }
  .rail-group {
    font-size: 10.5px; font-weight: 600; letter-spacing: 0.08em;
    text-transform: uppercase; color: var(--sub);
    padding: 10px 10px 4px;
  }
  .rail-item {
    width: 100%; height: 32px; padding: 0 10px;
    border-radius: 8px; border: none; background: transparent;
    color: #CBD1DC; font-family: inherit; font-size: 13px;
    display: flex; align-items: center; gap: 8px;
    cursor: pointer; text-align: left;
  }
  .rail-item:hover { background: rgba(255, 255, 255, 0.05); color: var(--text); }
  .rail-item.active { background: var(--active); color: var(--text); font-weight: 500; }

  /* Right Pane */
  .right { flex: 1; min-width: 0; display: flex; flex-direction: column; }
  .pane-hdr {
    padding: 16px 22px 10px;
    display: flex; align-items: flex-start; justify-content: space-between;
    cursor: grab;
  }
  .pane-hdr:active { cursor: grabbing; }
  .pane-hdr h1 { margin: 0; font-size: 18px; font-weight: 600; letter-spacing: -0.02em; }
  .pane-hdr p { margin: 3px 0 0; font-size: 12.5px; color: var(--sub); }
  .close-x {
    width: 28px; height: 28px; border-radius: 8px;
    border: none; background: transparent; color: var(--sub);
    font-size: 16px; cursor: pointer;
    display: flex; align-items: center; justify-content: center;
  }
  .close-x:hover { background: rgba(255, 255, 255, 0.08); color: var(--text); }

  .pane-scroll {
    flex: 1; overflow-y: auto; padding: 6px 22px 18px;
    display: flex; flex-direction: column; gap: 14px;
  }
  .pane-scroll::-webkit-scrollbar { width: 5px; }
  .pane-scroll::-webkit-scrollbar-thumb { background: rgba(255, 255, 255, 0.14); border-radius: 5px; }

  .sec-panel { display: none; flex-direction: column; gap: 14px; }
  .sec-panel.active { display: flex; }

  .group-title { font-size: 12px; font-weight: 600; color: #D8DCE4; margin: 4px 0 6px 2px; }
  .card {
    background: var(--card); border: 1px solid var(--line); border-radius: 12px;
    padding: 4px 14px; display: flex; flex-direction: column;
  }
  .row {
    display: flex; align-items: center; justify-content: space-between;
    gap: 14px; padding: 11px 0; border-bottom: 1px solid var(--line);
  }
  .row:last-child { border-bottom: none; }
  .row-label { font-size: 13px; font-weight: 500; color: var(--text); }
  .row-sub { font-size: 11.5px; color: var(--sub); margin-top: 2px; line-height: 1.38; }

  select, input[type="text"], input[type="password"] {
    width: 220px; height: 32px; border-radius: 8px;
    border: 1px solid var(--line-strong); background: rgba(255, 255, 255, 0.05);
    color: var(--text); font-family: inherit; font-size: 12.5px; padding: 0 9px; outline: none;
  }
  select option { background: #111318; color: var(--text); }
  select:focus, input:focus, textarea:focus { border-color: var(--blue); }

  .switch { position: relative; width: 40px; height: 22px; flex-shrink: 0; }
  .switch input { opacity: 0; width: 0; height: 0; }
  .slider {
    position: absolute; inset: 0; border-radius: 999px;
    background: rgba(255, 255, 255, 0.16); cursor: pointer; transition: background 180ms;
  }
  .slider::before {
    content: ""; position: absolute; width: 16px; height: 16px; left: 3px; top: 3px;
    border-radius: 50%; background: #FFFFFF; transition: transform 180ms;
  }
  .switch input:checked + .slider { background: var(--blue); }
  .switch input:checked + .slider::before { transform: translateX(18px); }

  .status-item { display: flex; align-items: center; gap: 10px; padding: 8px 0; border-bottom: 1px solid var(--line); }
  .status-item:last-child { border-bottom: none; }
  .status-dot { width: 8px; height: 8px; border-radius: 50%; background: #4B5563; flex-shrink: 0; }
  .status-dot.on { background: var(--green); }

  .footer {
    padding: 12px 22px; border-top: 1px solid var(--line);
    display: flex; align-items: center; justify-content: space-between;
  }
  .btn {
    height: 32px; padding: 0 13px; border-radius: 8px; font-family: inherit;
    font-size: 12.5px; font-weight: 500; cursor: pointer;
    border: 1px solid var(--line-strong); background: rgba(255, 255, 255, 0.06);
    color: var(--text);
  }
  .btn:hover { background: rgba(255, 255, 255, 0.12); }
  .btn-primary { border: none; background: #FFFFFF; color: #0A0B0E; font-weight: 600; }
  .btn-primary:hover { opacity: 0.9; }
  .seg-ctrl {
    display: inline-flex; padding: 3px; border-radius: 9px;
    border: 1px solid var(--line-strong); background: rgba(255, 255, 255, 0.04);
    gap: 2px;
  }
  .seg-btn {
    border: none; background: transparent; color: var(--sub);
    font-family: inherit; font-size: 12px; font-weight: 500;
    padding: 5px 12px; border-radius: 6px; cursor: pointer;
    transition: background 120ms, color 120ms;
  }
  .seg-btn:hover { color: var(--text); }
  .seg-btn.active { background: var(--active); color: var(--text); font-weight: 600; }
</style>
</head>
<body>
<div class="shell">
  <!-- Left Rail -->
  <aside class="rail">
    <input class="rail-search" id="railSearch" placeholder="Search settings" oninput="filterSettings(this.value)" />
    <div class="rail-group">Preferences</div>
    <button class="rail-item active" data-sec="general" onclick="selectSection('general', 'General', 'Interface layout, startup, and window behavior.')">⚙ General</button>
    <button class="rail-item" data-sec="appearance" onclick="selectSection('appearance', 'Appearance', 'Visual theme, companion style, and stealth.')">🎨 Appearance</button>
    <button class="rail-item" data-sec="voice" onclick="selectSection('voice', 'Voice &amp; Meet', 'Mic + Sound mode, 1s silence timer, Meet loopback audio, and local STT.')">🎙 Voice &amp; Meet</button>

    <div class="rail-group">Agent</div>
    <button class="rail-item" data-sec="models" onclick="selectSection('models', 'Models', 'Active provider, model override, effort, and API keys.')">✦ Models</button>
    <button class="rail-item" data-sec="permissions" onclick="selectSection('permissions', 'Permissions', 'CLI permission flags and Display Access kill switch.')">🛡 Permissions</button>
    <button class="rail-item" data-sec="profile" onclick="selectSection('profile', 'Personal Context', 'Local profile saved in %APPDATA%\\Veil\\profile.md.')">🪪 Personal Context</button>

    <div class="rail-group">System</div>
    <button class="rail-item" data-sec="system" onclick="selectSection('system', 'Environments', 'Detected CLIs, target monitor, debug terminal, and updates.')">🖥 Environments</button>
  </aside>

  <!-- Right Content Pane -->
  <div class="right">
    <div class="pane-hdr" id="dragHeader">
      <div>
        <h1 id="secTitle">General</h1>
        <p id="secSub">Interface layout, startup, and window behavior.</p>
      </div>
      <button class="close-x" id="btnClose">×</button>
    </div>

    <div class="pane-scroll">
      <!-- General -->
      <div class="sec-panel active" id="sec-general">
        <div class="card">
          <div class="row">
            <div><div class="row-label">Open Workspace on startup</div><div class="row-sub">Show the full Veil Workspace chat window when launched</div></div>
            <label class="switch"><input id="open_dashboard_on_start" type="checkbox" /><span class="slider"></span></label>
          </div>
          <div class="row">
            <div><div class="row-label">Start hidden in system tray</div><div class="row-sub">Keep Veil running quietly until Ctrl+Space is pressed</div></div>
            <label class="switch"><input id="start_hidden" type="checkbox" /><span class="slider"></span></label>
          </div>
          <div class="row">
            <div><div class="row-label">Global Show / Recover Hotkey</div><div class="row-sub">Recovers companion strictly inside your target monitor</div></div>
            <input id="hotkey" type="text" value="Ctrl+Space" readonly style="opacity:0.75;" />
          </div>
          <div class="row">
            <div><div class="row-label">Target Monitor</div><div class="row-sub" id="screenSummary">Detecting connected displays…</div></div>
            <select id="target_monitor"></select>
          </div>
        </div>
      </div>

      <!-- Appearance -->
      <div class="sec-panel" id="sec-appearance">
        <div class="card">
          <div class="row">
            <div><div class="row-label">Theme</div><div class="row-sub">Onyx Dark or Crisp Paper Light</div></div>
            <select id="ui_style">
              <option value="obsidian">Onyx Dark (#070708)</option>
              <option value="paper">Paper Light (#FFFFFF)</option>
              <option value="midnight">Midnight Slate</option>
              <option value="contrast">High-Contrast OLED</option>
            </select>
          </div>
          <div class="row">
            <div><div class="row-label">Companion Floating Style</div><div class="row-sub">Buddy avatar or compact capsule bar</div></div>
            <select id="bar_style">
              <option value="pet">Companion Buddy</option>
              <option value="island">Capsule Bar</option>
            </select>
          </div>
          <div class="row">
            <div><div class="row-label">Meeting Stealth (WDA_EXCLUDEFROMCAPTURE)</div><div class="row-sub">Hide Veil windows from Zoom, Meet, Discord &amp; OBS screen shares</div></div>
            <label class="switch"><input id="stealth_capture" type="checkbox" /><span class="slider"></span></label>
          </div>
        </div>

        <div class="group-title">Chat</div>
        <div class="card">
          <div class="row">
            <div>
              <div class="row-label">Conversation steps</div>
              <div class="row-sub">Default collapses finished thinking &amp; tool steps; Verbose keeps them expanded</div>
            </div>
            <div class="seg-ctrl" id="conversation_steps_mode" role="group" aria-label="Conversation steps">
              <button type="button" class="seg-btn active" data-val="default" onclick="setConversationStepsMode('default')">Default</button>
              <button type="button" class="seg-btn" data-val="verbose" onclick="setConversationStepsMode('verbose')">Verbose</button>
            </div>
          </div>
        </div>
      </div>

      <!-- Voice & Meet -->
      <div class="sec-panel" id="sec-voice">
        <div class="card">
          <div class="row">
            <div><div class="row-label">Use Local Voice for All Models (Default)</div><div class="row-sub">ON = Codex, Claude &amp; AGY all use local STT + neural TTS; OFF = native CLI /voice</div></div>
            <label class="switch"><input id="local_voice_enabled" type="checkbox" /><span class="slider"></span></label>
          </div>
          <div class="row">
            <div><div class="row-label">Voice Persona (Male / Female)</div><div class="row-sub">Natural neural voices used across all models</div></div>
            <div style="display:flex; gap:6px; align-items:center;">
              <select id="tts_preset">
                <option value="male">Male — Andrew (Warm Natural)</option>
                <option value="female">Female — Ava (Expressive Natural)</option>
                <option value="jarvis">Male — Jarvis (British AI)</option>
              </select>
              <button class="btn" id="btnPreviewVoice" type="button">Test</button>
            </div>
          </div>
          <div class="row">
            <div><div class="row-label">TTS Engine</div><div class="row-sub">Edge Neural streams live; Kokoro v1.0 runs 100% offline locally</div></div>
            <select id="tts_engine">
              <option value="edge">Edge Neural (Streaming)</option>
              <option value="kokoro">Kokoro v1.0 ONNX (Offline Local)</option>
              <option value="sapi">Windows SAPI (Fallback)</option>
            </select>
          </div>
          <div class="row">
            <div><div class="row-label">Natural Breathing Effect</div><div class="row-sub">Adds soft inhale breaths between sentences for realistic live voice</div></div>
            <label class="switch"><input id="tts_natural_breathing" type="checkbox" /><span class="slider"></span></label>
          </div>
          <div class="row">
            <div><div class="row-label">Sound Enabled (Two-Way vs Subtitles Only)</div><div class="row-sub">ON = Two-way live voice; OFF = 1s silence auto-submit subtitles only</div></div>
            <label class="switch"><input id="sound_enabled" type="checkbox" /><span class="slider"></span></label>
          </div>
          <div class="row">
            <div><div class="row-label">CLI Voice Appearance / Preset</div><div class="row-sub" id="cliVoiceSub">Select from available voices for the active CLI</div></div>
            <select id="cli_voice"><option value="">Default</option></select>
          </div>
          <div class="row">
            <div><div class="row-label">One-Way Silence Auto-Submit Timer</div><div class="row-sub" id="vadPauseLabel">Wait 1.0s (1000 ms) of silence before sending</div></div>
            <div style="display:flex; align-items:center; gap:8px; width:220px;">
              <input id="vad_silence_ms" type="range" min="500" max="2500" step="100" value="1000" style="flex:1; accent-color:#2563EB;" />
              <span id="vadPauseVal" style="font-size:12px; color:#93C5FD; min-width:36px; text-align:right;">1.0s</span>
            </div>
          </div>
          <div class="row">
            <div><div class="row-label">Show live subtitles above companion</div><div class="row-sub">Optional floating caption pill above companion (always hidden when idle)</div></div>
            <label class="switch"><input id="show_subtitles" type="checkbox" /><span class="slider"></span></label>
          </div>
          <div class="row">
            <div><div class="row-label">Voice Output Device (Headphones / Earphones)</div><div class="row-sub">Send Veil/CLI spoken audio to a specific paired headphone or earphone</div></div>
            <select id="tts_output_device"><option value="auto">Auto (Default Output)</option></select>
          </div>
          <div class="row">
            <div><div class="row-label">Meeting Audio Device (WASAPI Loopback)</div><div class="row-sub">Auto follows active call speakers/headset, or pin an output device</div></div>
            <select id="meet_audio_device"><option value="auto">Auto (Default Output)</option></select>
          </div>
          <div class="row">
            <div><div class="row-label">Local STT Whisper Model</div><div class="row-sub" id="cachedModelsHint">Lazy-loaded only when Meet Mode or One-Way Mic starts</div></div>
            <select id="whisper_model">
              <option value="base">base (Fast multilingual)</option>
              <option value="base.en">base.en (Ultra-fast English)</option>
              <option value="tiny">tiny (Lightest)</option>
              <option value="small">small (Balanced)</option>
              <option value="distil-small.en">distil-small.en</option>
              <option value="medium">medium</option>
              <option value="distil-large-v3">distil-large-v3</option>
              <option value="large-v3-turbo">large-v3-turbo (High accuracy)</option>
            </select>
          </div>
          <div class="row">
            <div class="row-label">Local STT Compute Device</div>
            <select id="whisper_device">
              <option value="auto">Auto (CUDA GPU → CPU)</option>
              <option value="cuda">NVIDIA CUDA GPU</option>
              <option value="cpu">CPU (int8)</option>
            </select>
          </div>
        </div>

        <div class="group-title">CallVeil Phone Remote (Direct Audio Stream)</div>
        <div class="card">
          <div class="row">
            <div><div class="row-label">Enable CallVeil Phone Link</div><div class="row-sub" id="callveilHint">Pair your phone at callveil.zymore.tech for two-way remote voice calls</div></div>
            <label class="switch"><input id="callveil_enabled" type="checkbox" /><span class="slider"></span></label>
          </div>
          <div class="row">
            <div><div class="row-label">CallVeil Server URL</div><div class="row-sub">Default: https://callveil.zymore.tech</div></div>
            <input id="callveil_url" type="text" placeholder="https://callveil.zymore.tech" />
          </div>
          <div class="row">
            <div><div class="row-label">Pairing ID</div><div class="row-sub">Enter this ID in CallVeil PWA if pairing manually</div></div>
            <div style="display:flex; gap:6px; align-items:center;">
              <input id="cvDeviceId" type="text" readonly style="width:168px; font-family:Consolas,monospace; font-size:11.5px;" />
              <button class="btn" id="btnCopyPairId" type="button">Copy ID</button>
            </div>
          </div>
          <div class="row">
            <div><div class="row-label">Pair Key</div><div class="row-sub">Secret key paired with your Pairing ID</div></div>
            <div style="display:flex; gap:6px; align-items:center;">
              <input id="cvPairKey" type="text" readonly style="width:168px; font-family:Consolas,monospace; font-size:11.5px;" />
              <button class="btn" id="btnCopyPairKey" type="button">Copy Key</button>
            </div>
          </div>
          <div class="row">
            <div><div class="row-label">Pair Phone &amp; Test Ring</div><div class="row-sub" id="cvDeviceHint" style="font-family:Consolas,monospace;">Generating…</div></div>
            <div style="display:flex; gap:6px; align-items:center;">
              <button class="btn" id="btnCopyPairLink" type="button">Copy Link</button>
              <button class="btn" id="btnTestCallVeil" type="button">Ring</button>
              <button class="btn" id="btnRegenCallVeil" type="button">New Keys</button>
            </div>
          </div>
          <div class="row">
            <div><div class="row-label">Away Phone Approval Alerts</div><div class="row-sub">Forward risky action prompts to your paired phone</div></div>
            <label class="switch"><input id="away_phone_alerts" type="checkbox" /><span class="slider"></span></label>
          </div>
        </div>
      </div>

      <!-- Models -->
      <div class="sec-panel" id="sec-models">
        <div class="card">
          <div class="row">
            <div class="row-label">Provider</div>
            <select id="provider">
              <option value="auto">Auto (Antigravity → Codex → Claude → OpenCode)</option>
              <option value="antigravity">Google Antigravity (agy)</option>
              <option value="codex">ChatGPT (Codex CLI)</option>
              <option value="claude_cli">Claude Code CLI</option>
              <option value="opencode_cli">OpenCode CLI</option>
              <option value="gemini">Google Gemini API</option>
              <option value="openai">OpenAI API</option>
              <option value="openrouter">OpenRouter</option>
              <option value="ollama">Ollama (Local)</option>
            </select>
          </div>
          <div class="row">
            <div><div class="row-label">Model</div><div class="row-sub" id="modelCountHint">Pre-fetched from selected CLI</div></div>
            <div style="display:flex; gap:6px; align-items:center;">
              <select id="model" style="width:190px;"></select>
              <button class="btn" id="btnRefreshModels" type="button" onclick="refreshSettingsModels()">Refresh</button>
            </div>
          </div>
          <div class="row">
            <div><div class="row-label">Default Reasoning Effort</div><div class="row-sub">Low default; clamped to supported levels per model</div></div>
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
            <div><div class="row-label">API Key (Optional)</div><div class="row-sub">For REST providers or cloud STT fallback</div></div>
            <input id="api_key" type="password" placeholder="Optional API key" />
          </div>
          <div class="row">
            <div class="row-label">Ollama URL</div>
            <input id="ollama_url" type="text" placeholder="http://127.0.0.1:11434" />
          </div>
          <div class="row">
            <div class="row-label">Ollama Model</div>
            <input id="ollama_model" type="text" placeholder="qwen2.5vl:7b" />
          </div>
        </div>
      </div>

      <!-- Permissions -->
      <div class="sec-panel" id="sec-permissions">
        <div class="card">
          <div class="row">
            <div>
              <div class="row-label">Action Permission Mode</div>
              <div class="row-sub">CLI flags: <code id="permFlagPreview" style="color:#60A5FA;">agy --effort low --mode auto</code></div>
            </div>
            <select id="permission_mode">
              <option value="auto">Auto (Default)</option>
              <option value="review">Review / Manual</option>
              <option value="bypass">Bypass / Full</option>
            </select>
          </div>
          <div class="row">
            <div><div class="row-label">Display Access Default</div><div class="row-sub">Hybrid lets CLI view/act on demand; Off hard-blocks all display tools</div></div>
            <select id="execution_mode">
              <option value="hybrid">Hybrid (On-Demand Display Access)</option>
              <option value="off">Off (Hard Blocked)</option>
            </select>
          </div>
        </div>
      </div>

      <!-- Personal Context -->
      <div class="sec-panel" id="sec-profile">
        <div class="card">
          <div class="row"><div class="row-label">Agent name</div><input id="agent_name" type="text" placeholder="Veil" /></div>
          <div class="row"><div class="row-label">Preferred name</div><input id="user_nickname" type="text" placeholder="e.g. Jay" /></div>
          <div class="row"><div class="row-label">First name</div><input id="profile_first_name" type="text" /></div>
          <div class="row"><div class="row-label">Last name</div><input id="profile_last_name" type="text" /></div>
          <div class="row"><div class="row-label">Email</div><input id="profile_email" type="text" /></div>
          <div class="row"><div class="row-label">Phone</div><input id="profile_phone" type="text" /></div>
          <div class="row" style="align-items:flex-start;">
            <div><div class="row-label">Personal context</div><div class="row-sub">Saved to %APPDATA%\Veil\profile.md</div></div>
            <textarea id="personal_context" rows="3" style="width:220px;background:rgba(255,255,255,0.05);border:1px solid var(--line-strong);border-radius:8px;color:var(--text);padding:7px 9px;font-family:inherit;font-size:12px;"></textarea>
          </div>
        </div>
      </div>

      <!-- System / Environments -->
      <div class="sec-panel" id="sec-system">
        <div>
          <div class="group-title">Detected AI Connections</div>
          <div class="card" id="statusList"></div>
        </div>
        <div class="card">
          <div class="row">
            <div><div class="row-label">CLI Debug Terminal (Optional)</div><div class="row-sub">Normal runs stay hidden in ConPTY; open a terminal only for debugging</div></div>
            <button class="btn" id="btnOpenDebugTerminal" type="button" onclick="bridge && bridge.on_open_debug_terminal()">Open Debug Terminal</button>
          </div>
          <div class="row">
            <div>
              <div class="row-label">App Updates</div>
              <div class="row-sub" id="updateStatusLine">Checking version…</div>
              <div id="updateProgressWrap" style="display:none; margin-top:6px; width:210px; height:5px; border-radius:999px; background:rgba(255,255,255,0.1); overflow:hidden;">
                <div id="updateProgressBar" style="width:0%; height:100%; background:var(--blue);"></div>
              </div>
            </div>
            <div style="display:flex; gap:6px; align-items:center;">
              <label class="switch" title="Auto-check updates"><input id="auto_check_updates" type="checkbox" /><span class="slider"></span></label>
              <button class="btn" id="btnCheckUpdate" type="button">Check</button>
              <button class="btn btn-primary" id="btnInstallUpdate" type="button" style="display:none;">Install</button>
            </div>
          </div>
        </div>
      </div>
    </div>

    <div class="footer">
      <span style="font-size:11.5px; color:var(--sub);">Veil v0.4.0 · Zymore Technologies</span>
      <div style="display:flex; gap:8px;">
        <button class="btn" id="btnCancel" type="button">Cancel</button>
        <button class="btn btn-primary" id="btnSave" type="button">Save Changes</button>
      </div>
    </div>
  </div>
</div>

<script src="qrc:///qtwebchannel/qwebchannel.js"></script>
<script>
let bridge = null;

function escHtml(s) {
  return String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

window._conversationStepsMode = "default";
function setConversationStepsMode(mode) {
  const clean = String(mode || "default").toLowerCase() === "verbose" ? "verbose" : "default";
  window._conversationStepsMode = clean;
  document.querySelectorAll("#conversation_steps_mode .seg-btn").forEach(btn => {
    btn.classList.toggle("active", btn.dataset.val === clean);
  });
}

function selectSection(id, title, sub) {
  document.querySelectorAll(".rail-item").forEach(b => b.classList.toggle("active", b.dataset.sec === id));
  document.querySelectorAll(".sec-panel").forEach(p => p.classList.toggle("active", p.id === `sec-${id}`));
  document.getElementById("secTitle").textContent = title;
  document.getElementById("secSub").textContent = sub;
}

function filterSettings(q) {
  const clean = (q || "").trim().toLowerCase();
  if (!clean) return;
  for (const p of document.querySelectorAll(".sec-panel")) {
    if ((p.textContent || "").toLowerCase().includes(clean)) {
      const id = p.id.replace("sec-", "");
      const btn = document.querySelector(`.rail-item[data-sec="${id}"]`);
      if (btn) btn.click();
      break;
    }
  }
}

function updateStatuses(payload) {
  const list = document.getElementById("statusList");
  if (list) {
    list.innerHTML = "";
    for (const st of payload.statuses || []) {
      const row = document.createElement("div");
      row.className = "status-item";
      row.innerHTML = `<div class="status-dot ${st.available ? "on" : ""}"></div>
        <div><div style="font-weight:600;font-size:12.5px;">${escHtml(st.name)}</div><div class="row-sub">${escHtml(st.detail)}</div></div>`;
      list.appendChild(row);
    }
  }
  const displays = payload.displays || [];
  const monSel = document.getElementById("target_monitor");
  if (monSel) {
    const prev = monSel.value;
    monSel.innerHTML = "";
    for (const d of displays) {
      const opt = document.createElement("option");
      opt.value = String(d.index);
      opt.textContent = d.name;
      monSel.appendChild(opt);
    }
    if (!displays.length) {
      const opt = document.createElement("option");
      opt.value = "1"; opt.textContent = "Display 1 (Primary)";
      monSel.appendChild(opt);
    }
    monSel.value = prev || String(payload.target_monitor || 1);
  }
  const ss = document.getElementById("screenSummary");
  if (ss) ss.textContent = `${displays.length || 1} display${displays.length === 1 ? "" : "s"} detected`;
}

function updateVadLabel(ms) {
  const sec = (Number(ms) / 1000).toFixed(1);
  document.getElementById("vadPauseVal").textContent = `${sec}s`;
  document.getElementById("vadPauseLabel").textContent = `Wait ${sec}s (${ms} ms) of silence before sending`;
}
document.getElementById("vad_silence_ms").addEventListener("input", (e) => updateVadLabel(e.target.value));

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

  const outDevs = payload.output_devices || [];
  const outSel = document.getElementById("tts_output_device");
  if (outSel) {
    outSel.innerHTML = `<option value="auto">Auto (Default Output)</option>`;
    for (const d of outDevs) {
      const opt = document.createElement("option");
      opt.value = String(d.name || "");
      opt.textContent = d.is_default ? `${d.name} ★` : String(d.name || "");
      outSel.appendChild(opt);
    }
    const wantOut = c.tts_output_device || "auto";
    if ([...outSel.options].some(o => o.value === wantOut)) outSel.value = wantOut;
  }

  const cached = payload.cached_whisper_models || [];
  const hint = document.getElementById("cachedModelsHint");
  if (hint && cached.length) {
    hint.textContent = `Cached locally: ${cached.slice(0, 5).join(", ")}${cached.length > 5 ? "…" : ""}`;
  }

  window._discoveredModels = window._discoveredModels || [];
  window._desiredModel = c.model || "";
  function renderModelsForProvider(prov, wantedModel) {
    const sel = document.getElementById("model");
    const hint = document.getElementById("modelCountHint");
    if (!sel) return;
    const list = (window._discoveredModels || []).filter(m => !prov || prov === "auto" || m.provider === prov);
    if (hint) {
      hint.textContent = list.length ? `${list.length} models available for ${prov || "all"}` : `No models loaded for ${prov || "auto"} — click Refresh`;
    }
    if (!list.length) {
      const val = wantedModel || "";
      sel.innerHTML = `<option value="${escHtml(val)}">${escHtml(val || "Provider default")}</option>`;
      sel.value = val;
      return;
    }
    sel.innerHTML = list.map(m => `<option value="${escHtml(m.model)}">${escHtml(m.title || m.model)}</option>`).join("");
    const match = list.find(m => m.model === wantedModel || m.family === wantedModel);
    sel.value = match ? match.model : list[0].model;
    const curObj = list.find(m => m.model === sel.value);
    const effSel = document.getElementById("thinking_effort");
    if (effSel && curObj && Array.isArray(curObj.supported_efforts) && curObj.supported_efforts.length) {
      const prevEff = effSel.value;
      effSel.innerHTML = curObj.supported_efforts.map(e => `<option value="${escHtml(e)}">${escHtml(e.charAt(0).toUpperCase() + e.slice(1))}</option>`).join("");
      effSel.value = curObj.supported_efforts.includes(prevEff) ? prevEff : curObj.supported_efforts[0];
    }
  }
  window.setDiscoveredModels = function(models) {
    window._discoveredModels = Array.isArray(models) ? models : [];
    const btn = document.getElementById("btnRefreshModels");
    if (btn) { btn.disabled = false; btn.textContent = "Refresh"; }
    const pEl = document.getElementById("provider");
    const mEl = document.getElementById("model");
    renderModelsForProvider(pEl ? pEl.value : (c.provider || "auto"), (mEl && mEl.value) || window._desiredModel || "");
  };
  window.refreshSettingsModels = function() {
    const btn = document.getElementById("btnRefreshModels");
    if (btn) { btn.disabled = true; btn.textContent = "Refreshing…"; }
    if (window.bridge && window.bridge.on_refresh_models) window.bridge.on_refresh_models();
  };

  window._cliVoicePresets = payload.cli_voice_presets || {};
  function renderCliVoices(prov, selectedVoice) {
    const sel = document.getElementById("cli_voice");
    if (!sel) return;
    const key = (prov === "auto" || !prov) ? "antigravity" : prov;
    const list = window._cliVoicePresets[key] || window._cliVoicePresets["antigravity"] || [{id: "", label: "Default"}];
    sel.innerHTML = list.map(v => `<option value="${escHtml(v.id)}">${escHtml(v.label)}</option>`).join("");
    if (selectedVoice && [...sel.options].some(o => o.value === selectedVoice)) sel.value = selectedVoice;
    else sel.value = "";
  }
  renderCliVoices(c.provider || "auto", c.cli_voice || "");
  const provEl = document.getElementById("provider");
  if (provEl && !provEl._voiceBound) {
    provEl._voiceBound = true;
    provEl.addEventListener("change", (e) => {
      const nextProv = e.target.value;
      renderCliVoices(nextProv, "");
      renderModelsForProvider(nextProv, "");
      const hasAny = (window._discoveredModels || []).some(m => nextProv === "auto" || m.provider === nextProv);
      if (!hasAny && window.refreshSettingsModels) window.refreshSettingsModels();
    });
  }
  const modelSelEl = document.getElementById("model");
  if (modelSelEl && !modelSelEl._effBound) {
    modelSelEl._effBound = true;
    modelSelEl.addEventListener("change", () => {
      const pEl = document.getElementById("provider");
      renderModelsForProvider(pEl ? pEl.value : "auto", modelSelEl.value);
    });
  }

  window._cvDevice = c.callveil_device_id || "";
  window._cvSecret = c.callveil_secret || "";
  setConversationStepsMode(c.conversation_steps_mode || "default");
  const cvIdInput = document.getElementById("cvDeviceId");
  if (cvIdInput) cvIdInput.value = window._cvDevice || "";
  const cvKeyInput = document.getElementById("cvPairKey");
  if (cvKeyInput) cvKeyInput.value = window._cvSecret || "";
  const cvDevEl = document.getElementById("cvDeviceHint");
  if (cvDevEl) cvDevEl.textContent = window._cvDevice ? `ID: ${window._cvDevice}` : "Not generated yet";

  for (const id of [
    "provider","model","thinking_effort","permission_mode","api_key","ollama_url","ollama_model",
    "execution_mode","meet_audio_device","tts_output_device","cli_voice","tts_preset","tts_engine","whisper_model","whisper_device","callveil_url",
    "agent_name","user_nickname","profile_first_name","profile_last_name","profile_email","profile_phone","personal_context",
    "ui_style","bar_style","hotkey"
  ]) {
    const el = document.getElementById(id);
    if (el && c[id] !== undefined) el.value = c[id];
  }
  const pf = document.getElementById("permFlagPreview");
  if (pf && payload.permission_preview) pf.textContent = payload.permission_preview;
  const vadEl = document.getElementById("vad_silence_ms");
  if (vadEl) { vadEl.value = c.vad_silence_ms || 1000; updateVadLabel(vadEl.value); }
  for (const id of ["sound_enabled","local_voice_enabled","tts_natural_breathing","show_subtitles","callveil_enabled","away_phone_alerts","stealth_capture","open_dashboard_on_start","start_hidden","auto_check_updates"]) {
    const el = document.getElementById(id);
    if (el) el.checked = !!c[id];
  }
  if (payload.app_version) setUpdateStatus(`Current version v${payload.app_version}`, false);
  updateStatuses({ statuses: payload.statuses || [], displays: payload.displays || [], target_monitor: c.target_monitor || 1 });
  const monSel = document.getElementById("target_monitor");
  if (monSel) monSel.value = String(c.target_monitor || 1);
}

function collect() {
  const data = {};
  for (const id of [
    "provider","model","thinking_effort","permission_mode","api_key","ollama_url","ollama_model",
    "execution_mode","meet_audio_device","tts_output_device","cli_voice","tts_preset","tts_engine","whisper_model","whisper_device","callveil_url",
    "agent_name","user_nickname","profile_first_name","profile_last_name","profile_email","profile_phone","personal_context",
    "ui_style","bar_style","hotkey"
  ]) {
    const el = document.getElementById(id);
    if (el) data[id] = el.value;
  }
  data.callveil_device_id = window._cvDevice || "";
  data.callveil_secret = window._cvSecret || "";
  data.conversation_steps_mode = window._conversationStepsMode || "default";
  data.vad_silence_ms = Number(document.getElementById("vad_silence_ms").value || 1000);
  data.target_monitor = Number(document.getElementById("target_monitor").value || 1);
  for (const id of ["sound_enabled","local_voice_enabled","tts_natural_breathing","show_subtitles","callveil_enabled","away_phone_alerts","stealth_capture","open_dashboard_on_start","start_hidden","auto_check_updates"]) {
    const el = document.getElementById(id);
    if (el) data[id] = el.checked;
  }
  return data;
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
      wrap.style.display = "block"; bar.style.width = `${pct}%`;
    } else {
      wrap.style.display = "none"; bar.style.width = "0%";
    }
  }
}

document.getElementById("btnCopyPairLink")?.addEventListener("click", () => {
  const base = (document.getElementById("callveil_url")?.value || "https://callveil.zymore.tech").trim().replace(/\/+$/, "");
  const link = `${base}/?device=${encodeURIComponent(window._cvDevice || "")}&secret=${encodeURIComponent(window._cvSecret || "")}`;
  if (bridge && bridge.on_copy_text) bridge.on_copy_text(link);
  const h = document.getElementById("callveilHint");
  if (h) h.textContent = "Copied pair link! Open on your phone browser to pair & install.";
});
document.getElementById("btnCopyPairId")?.addEventListener("click", () => {
  if (bridge && bridge.on_copy_text) bridge.on_copy_text(window._cvDevice || "");
  const h = document.getElementById("callveilHint");
  if (h) h.textContent = "Copied Pairing ID! Paste it into CallVeil PWA.";
});
document.getElementById("btnCopyPairKey")?.addEventListener("click", () => {
  if (bridge && bridge.on_copy_text) bridge.on_copy_text(window._cvSecret || "");
  const h = document.getElementById("callveilHint");
  if (h) h.textContent = "Copied Pair Key! Paste it into CallVeil PWA.";
});
document.getElementById("btnTestCallVeil")?.addEventListener("click", () => {
  if (bridge && bridge.on_test_callveil) bridge.on_test_callveil("Test ring from Veil Settings");
  const h = document.getElementById("callveilHint");
  if (h) h.textContent = "Test ring sent to CallVeil!";
});
document.getElementById("btnRegenCallVeil")?.addEventListener("click", () => {
  const hex = (n) => Array.from(crypto.getRandomValues(new Uint8Array(n)), b => b.toString(16).padStart(2, "0")).join("");
  const b64u = (n) => btoa(String.fromCharCode(...crypto.getRandomValues(new Uint8Array(n)))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  window._cvDevice = "veil-" + hex(12);
  window._cvSecret = b64u(24);
  const cvIdInput = document.getElementById("cvDeviceId");
  if (cvIdInput) cvIdInput.value = window._cvDevice;
  const cvKeyInput = document.getElementById("cvPairKey");
  if (cvKeyInput) cvKeyInput.value = window._cvSecret;
  const cvDevEl = document.getElementById("cvDeviceHint");
  if (cvDevEl) cvDevEl.textContent = `ID: ${window._cvDevice} (click Save)`;
});
document.getElementById("btnPreviewVoice")?.addEventListener("click", () => {
  if (bridge && bridge.on_preview_voice) {
    bridge.on_preview_voice(JSON.stringify({
      tts_preset: document.getElementById("tts_preset")?.value || "male",
      tts_engine: document.getElementById("tts_engine")?.value || "edge",
      tts_natural_breathing: !!document.getElementById("tts_natural_breathing")?.checked
    }));
  }
});
document.getElementById("btnClose").addEventListener("click", () => bridge && bridge.on_cancel());
document.getElementById("btnCancel").addEventListener("click", () => bridge && bridge.on_cancel());
document.getElementById("btnSave").addEventListener("click", () => bridge && bridge.on_save(JSON.stringify(collect())));
document.getElementById("btnCheckUpdate").addEventListener("click", () => {
  setUpdateStatus("Checking for updates…", false);
  bridge && bridge.on_check_updates("");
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
