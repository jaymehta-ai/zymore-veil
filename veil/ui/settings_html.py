"""Sleek, pruned dark-glass WebEngine Settings HTML/CSS/JS UI for Veil v0.3.0."""

SETTINGS_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<style>
  :root {
    --bg: rgba(11, 15, 25, 0.96);
    --card: rgba(255, 255, 255, 0.045);
    --border: rgba(255, 255, 255, 0.11);
    --text: #F8FAFC;
    --sub: #94A3B8;
    --accent: #38BDF8;
    --green: #34D399;
    --input-bg: rgba(255, 255, 255, 0.06);
  }
  * { box-sizing: border-box; -webkit-font-smoothing: antialiased; }
  html, body {
    margin: 0; padding: 0; width: 100%; height: 100%;
    background: transparent; color: var(--text);
    font-family: "Segoe UI Variable", "Segoe UI", -apple-system, sans-serif;
    user-select: none; overflow: hidden;
  }
  .shell {
    width: 100%; height: 100%; border-radius: 20px;
    background: linear-gradient(180deg, rgba(16, 22, 36, 0.96) 0%, rgba(10, 14, 24, 0.98) 100%);
    border: 1px solid rgba(255, 255, 255, 0.14);
    box-shadow: 0 24px 64px rgba(0, 0, 0, 0.62), inset 0 1px 0 rgba(255, 255, 255, 0.14);
    display: flex; flex-direction: column; overflow: hidden;
  }
  .header {
    padding: 15px 20px; display: flex; align-items: center; justify-content: space-between;
    border-bottom: 1px solid rgba(255, 255, 255, 0.08); cursor: grab;
  }
  .header:active { cursor: grabbing; }
  .title-wrap { display: flex; align-items: center; gap: 10px; }
  .orb-dot {
    width: 14px; height: 14px; border-radius: 50%;
    background: conic-gradient(from 0deg, #38BDF8, #A855F7, #F472B6, #38BDF8);
    box-shadow: 0 0 12px rgba(56, 189, 248, 0.7);
  }
  .header h1 { margin: 0; font-size: 15px; font-weight: 600; letter-spacing: -0.02em; }
  .close-x {
    width: 28px; height: 28px; border-radius: 50%;
    border: 1px solid rgba(255, 255, 255, 0.12); background: rgba(255, 255, 255, 0.06);
    color: #CBD5E1; font-size: 15px; cursor: pointer;
    display: flex; align-items: center; justify-content: center;
  }
  .close-x:hover { background: rgba(255, 255, 255, 0.15); color: #fff; }
  .content {
    flex: 1; overflow-y: auto; padding: 14px 20px 18px;
    display: flex; flex-direction: column; gap: 14px;
  }
  .content::-webkit-scrollbar { width: 5px; }
  .content::-webkit-scrollbar-thumb { background: rgba(255,255,255,0.16); border-radius: 5px; }
  .section-label {
    font-size: 11px; font-weight: 600; letter-spacing: 0.08em;
    text-transform: uppercase; color: #7DD3FC; margin: 0 0 6px 4px;
  }
  .card {
    background: var(--card); border: 1px solid var(--border); border-radius: 16px;
    padding: 12px 14px; display: flex; flex-direction: column; gap: 11px;
  }
  .status-item { display: flex; align-items: center; gap: 10px; font-size: 12.5px; }
  .status-dot { width: 8px; height: 8px; border-radius: 50%; background: #475569; flex-shrink: 0; }
  .status-dot.on { background: var(--green); box-shadow: 0 0 8px rgba(52, 211, 153, 0.75); }
  .status-name { font-weight: 600; color: #F1F5F9; }
  .status-detail { color: var(--sub); font-size: 11.5px; }
  .row {
    display: flex; align-items: center; justify-content: space-between;
    gap: 14px; min-height: 34px;
  }
  .row-label { font-size: 13px; font-weight: 500; color: #E2E8F0; }
  .row-sub { font-size: 11.5px; color: var(--sub); margin-top: 2px; }
  select, input[type="text"], input[type="password"] {
    width: 245px; height: 34px; border-radius: 10px;
    border: 1px solid rgba(255, 255, 255, 0.13); background: var(--input-bg);
    color: #F8FAFC; font-family: inherit; font-size: 12.5px; padding: 0 10px; outline: none;
  }
  select option { background: #0F172A; color: #F8FAFC; }
  select:focus, input:focus, textarea:focus { border-color: var(--accent); }
  .switch { position: relative; width: 44px; height: 25px; flex-shrink: 0; }
  .switch input { opacity: 0; width: 0; height: 0; }
  .slider {
    position: absolute; inset: 0; border-radius: 999px;
    background: rgba(255, 255, 255, 0.16); cursor: pointer; transition: background 200ms ease;
  }
  .slider::before {
    content: ""; position: absolute; width: 19px; height: 19px; left: 3px; top: 3px;
    border-radius: 50%; background: #FFFFFF; box-shadow: 0 2px 5px rgba(0, 0, 0, 0.35);
    transition: transform 200ms cubic-bezier(0.22, 1.25, 0.36, 1);
  }
  .switch input:checked + .slider { background: linear-gradient(135deg, #38BDF8, #6366F1); }
  .switch input:checked + .slider::before { transform: translateX(19px); }
  .footer {
    padding: 12px 20px 16px; border-top: 1px solid rgba(255, 255, 255, 0.08);
    display: flex; justify-content: space-between; align-items: center; gap: 10px;
  }
  .btn {
    height: 34px; padding: 0 14px; border-radius: 10px; font-family: inherit;
    font-size: 12.5px; font-weight: 600; cursor: pointer;
    border: 1px solid rgba(255,255,255,0.14); background: rgba(255,255,255,0.06);
    color: #E2E8F0; transition: all 150ms ease;
  }
  .btn:hover { background: rgba(255,255,255,0.13); }
  .btn-primary {
    border: none; background: linear-gradient(135deg, #38BDF8 0%, #818CF8 100%);
    color: #06101F; box-shadow: 0 6px 20px rgba(56, 189, 248, 0.3);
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
      <div class="section-label">Provider, Model &amp; Permissions</div>
      <div class="card">
        <div class="row">
          <div class="row-label">Provider</div>
          <select id="provider">
            <option value="auto">Auto (Antigravity → Codex → Claude → OpenCode → API)</option>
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
          <div>
            <div class="row-label">Model</div>
            <div class="row-sub">Blank = provider default</div>
          </div>
          <div style="display:flex; gap:6px; align-items:center;">
            <input id="model" type="text" style="width:175px;" placeholder="Provider default" />
            <button class="btn" id="btnRefreshModels" type="button" onclick="bridge && bridge.on_refresh_models()">Refresh</button>
          </div>
        </div>
        <div class="row">
          <div>
            <div class="row-label">Default Reasoning Effort</div>
            <div class="row-sub">Low default; clamped automatically to each model's supported levels</div>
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
            <div class="row-label">Permission Mode</div>
            <div class="row-sub">CLI flags: <code id="permFlagPreview" style="color:#38BDF8;">agy --effort low --mode auto</code></div>
          </div>
          <select id="permission_mode">
            <option value="auto">Auto (Default)</option>
            <option value="review">Review / Manual</option>
            <option value="bypass">Bypass / Full</option>
          </select>
        </div>
        <div class="row">
          <div>
            <div class="row-label">API Key (Optional)</div>
            <div class="row-sub">Used for REST providers or cloud STT fallback</div>
          </div>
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

    <div>
      <div class="section-label">Display Access &amp; Target Monitor</div>
      <div class="card">
        <div class="row">
          <div>
            <div class="row-label">Display Access Default</div>
            <div class="row-sub">Hybrid lets the CLI view/act on demand; Off hard-blocks all display tools</div>
          </div>
          <select id="execution_mode">
            <option value="hybrid">Hybrid (On-Demand Display Access)</option>
            <option value="off">Off (No Display Access — Hard Blocked)</option>
          </select>
        </div>
        <div class="row">
          <div>
            <div class="row-label">Target Monitor</div>
            <div class="row-sub" id="screenSummary">Detecting connected displays…</div>
          </div>
          <select id="target_monitor"></select>
        </div>
      </div>
    </div>

    <div>
      <div class="section-label">Voice, Meet Audio &amp; Subtitles</div>
      <div class="card">
        <div class="row">
          <div>
            <div class="row-label">Sound Enabled (Two-Way vs Subtitles Only)</div>
            <div class="row-sub">ON = Mic launches native two-way live voice; OFF = Mic records, auto-submits after silence, shows subtitles only</div>
          </div>
          <label class="switch"><input id="sound_enabled" type="checkbox" /><span class="slider"></span></label>
        </div>
        <div class="row">
          <div>
            <div class="row-label">One-Way Silence Auto-Submit Timer</div>
            <div class="row-sub" id="vadPauseLabel">Wait 1.0s (1000 ms) of silence before sending</div>
          </div>
          <div style="display:flex; align-items:center; gap:10px; width:245px;">
            <input id="vad_silence_ms" type="range" min="500" max="2500" step="100" value="1000" style="flex:1; accent-color:#38BDF8;" />
            <span id="vadPauseVal" style="font-size:12px; color:#7DD3FC; min-width:44px; text-align:right;">1.0s</span>
          </div>
        </div>
        <div class="row">
          <div>
            <div class="row-label">Show live subtitles above companion</div>
            <div class="row-sub">Optional floating caption pill above companion (always hidden when idle)</div>
          </div>
          <label class="switch"><input id="show_subtitles" type="checkbox" /><span class="slider"></span></label>
        </div>
        <div class="row">
          <div>
            <div class="row-label">Meeting Audio Device (WASAPI Loopback)</div>
            <div class="row-sub">Auto follows active call speakers/headset, or pin a specific output device</div>
          </div>
          <select id="meet_audio_device">
            <option value="auto">Auto (Default Output)</option>
          </select>
        </div>
        <div class="row">
          <div>
            <div class="row-label">Local STT Whisper Model</div>
            <div class="row-sub" id="cachedModelsHint">Lazy-loaded only when Meet Mode or One-Way Mic starts</div>
          </div>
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
    </div>

    <div>
      <div class="section-label">Personal Context (profile.md)</div>
      <div class="card">
        <div class="row">
          <div class="row-label">Agent name</div>
          <input id="agent_name" type="text" placeholder="Veil" />
        </div>
        <div class="row">
          <div class="row-label">What should Veil call you?</div>
          <input id="user_nickname" type="text" placeholder="e.g. Jay" />
        </div>
        <div class="row">
          <div class="row-label">First name</div>
          <input type="text" id="profile_first_name" placeholder="First name" />
        </div>
        <div class="row">
          <div class="row-label">Last name</div>
          <input type="text" id="profile_last_name" placeholder="Last name" />
        </div>
        <div class="row">
          <div class="row-label">Email address</div>
          <input type="text" id="profile_email" placeholder="you@example.com" />
        </div>
        <div class="row">
          <div class="row-label">Phone number</div>
          <input type="text" id="profile_phone" placeholder="+1 ..." />
        </div>
        <div class="row" style="align-items:flex-start;">
          <div>
            <div class="row-label">Personal context</div>
            <div class="row-sub">Saved locally in %APPDATA%\Veil\profile.md</div>
          </div>
          <textarea id="personal_context" rows="3" style="width:245px;background:rgba(255,255,255,0.06);border:1px solid rgba(255,255,255,0.14);border-radius:10px;color:#F8FAFC;padding:7px 9px;font-family:inherit;font-size:12px;" placeholder="Role, preferences, context..."></textarea>
        </div>
      </div>
    </div>

    <div>
      <div class="section-label">Appearance, Hotkey &amp; Tools</div>
      <div class="card">
        <div class="row">
          <div class="row-label">Appearance Theme</div>
          <select id="ui_style">
            <option value="obsidian">Obsidian Black (Dark)</option>
            <option value="paper">Paper White (Light)</option>
            <option value="midnight">Midnight Slate (Dark)</option>
            <option value="contrast">High-Contrast OLED (Black)</option>
          </select>
        </div>
        <div class="row">
          <div class="row-label">Companion Floating Style</div>
          <select id="bar_style">
            <option value="pet">Companion Buddy</option>
            <option value="island">Capsule Bar</option>
          </select>
        </div>
        <div class="row">
          <div>
            <div class="row-label">Global Show / Recover Hotkey</div>
            <div class="row-sub">Brings companion back on-screen anytime</div>
          </div>
          <input id="hotkey" type="text" value="Ctrl+Space" readonly style="opacity:0.75; cursor:default;" />
        </div>
        <div class="row">
          <div>
            <div class="row-label">Meeting Stealth (WDA_EXCLUDEFROMCAPTURE)</div>
            <div class="row-sub">Hide Veil windows from Zoom, Meet, Discord &amp; OBS screen shares</div>
          </div>
          <label class="switch"><input id="stealth_capture" type="checkbox" /><span class="slider"></span></label>
        </div>
        <div class="row">
          <div>
            <div class="row-label">Open Workspace on startup</div>
            <div class="row-sub">Show the full Veil Workspace chat window on launch</div>
          </div>
          <label class="switch"><input id="open_dashboard_on_start" type="checkbox" /><span class="slider"></span></label>
        </div>
        <div class="row">
          <div>
            <div class="row-label">Start hidden in system tray</div>
            <div class="row-sub">Open anytime with Ctrl+Space</div>
          </div>
          <label class="switch"><input id="start_hidden" type="checkbox" /><span class="slider"></span></label>
        </div>
        <div class="row">
          <div>
            <div class="row-label">CLI Debug Terminal (Optional)</div>
            <div class="row-sub">Normal runs stay hidden in ConPTY; open a terminal only for debugging</div>
          </div>
          <button class="btn" id="btnOpenDebugTerminal" type="button" onclick="bridge && bridge.on_open_debug_terminal()">Open Debug Terminal</button>
        </div>
        <div class="row">
          <div>
            <div class="row-label">App Updates</div>
            <div class="row-sub" id="updateStatusLine">Checking version…</div>
            <div id="updateProgressWrap" style="display:none; margin-top:6px; width:240px; height:6px; border-radius:999px; background:rgba(255,255,255,0.1); overflow:hidden;">
              <div id="updateProgressBar" style="width:0%; height:100%; background:linear-gradient(90deg,#38BDF8,#818CF8); transition:width 140ms linear;"></div>
            </div>
          </div>
          <div style="display:flex; gap:6px; align-items:center;">
            <label class="switch" title="Auto-check updates on launch"><input id="auto_check_updates" type="checkbox" /><span class="slider"></span></label>
            <button class="btn" id="btnCheckUpdate" type="button">Check Updates</button>
            <button class="btn btn-primary" id="btnInstallUpdate" type="button" style="display:none;">Install</button>
          </div>
        </div>
      </div>
    </div>
  </div>

  <div class="footer">
    <span style="font-size:11px; color:var(--sub); opacity:0.75;">Veil v0.3.0 · Zymore Technologies</span>
    <div style="display:flex; gap:8px;">
      <button class="btn" id="btnCancel" type="button">Cancel</button>
      <button class="btn btn-primary" id="btnSave" type="button">Save Changes</button>
    </div>
  </div>
</div>

<script src="qrc:///qtwebchannel/qwebchannel.js"></script>
<script>
let bridge = null;

function escHtml(s) {
  return String(s ?? "")
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}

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
  monSel.value = prevChoice || String(payload.target_monitor || 1);
  document.getElementById("screenSummary").textContent =
    `${displays.length || 1} display${displays.length === 1 ? "" : "s"} detected`;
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

  const cached = payload.cached_whisper_models || [];
  const hint = document.getElementById("cachedModelsHint");
  if (hint && cached.length) {
    hint.textContent = `Cached locally: ${cached.slice(0, 5).join(", ")}${cached.length > 5 ? "…" : ""}`;
  }

  for (const id of [
    "provider","model","thinking_effort","permission_mode","api_key","ollama_url","ollama_model",
    "execution_mode","meet_audio_device","whisper_model","whisper_device",
    "agent_name","user_nickname","profile_first_name","profile_last_name","profile_email","profile_phone","personal_context",
    "ui_style","bar_style","hotkey"
  ]) {
    const el = document.getElementById(id);
    if (el && c[id] !== undefined) el.value = c[id];
  }

  const pf = document.getElementById("permFlagPreview");
  if (pf && payload.permission_preview) pf.textContent = payload.permission_preview;

  const vadEl = document.getElementById("vad_silence_ms");
  if (vadEl) {
    vadEl.value = c.vad_silence_ms || 1000;
    updateVadLabel(vadEl.value);
  }

  for (const id of ["sound_enabled","show_subtitles","stealth_capture","open_dashboard_on_start","start_hidden","auto_check_updates"]) {
    const el = document.getElementById(id);
    if (el) el.checked = !!c[id];
  }

  if (payload.app_version) {
    setUpdateStatus(`Current version v${payload.app_version}`, false);
  }

  updateStatuses({
    statuses: payload.statuses || [],
    displays: payload.displays || [],
    target_monitor: c.target_monitor || 1,
  });
  document.getElementById("target_monitor").value = String(c.target_monitor || 1);
}

function collect() {
  const data = {};
  for (const id of [
    "provider","model","thinking_effort","permission_mode","api_key","ollama_url","ollama_model",
    "execution_mode","meet_audio_device","whisper_model","whisper_device",
    "agent_name","user_nickname","profile_first_name","profile_last_name","profile_email","profile_phone","personal_context",
    "ui_style","bar_style","hotkey"
  ]) {
    const el = document.getElementById(id);
    if (el) data[id] = el.value;
  }
  data.vad_silence_ms = Number(document.getElementById("vad_silence_ms").value || 1000);
  data.target_monitor = Number(document.getElementById("target_monitor").value || 1);
  for (const id of ["sound_enabled","show_subtitles","stealth_capture","open_dashboard_on_start","start_hidden","auto_check_updates"]) {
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
