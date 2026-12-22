"""Sleek Stealth CLI Harness Workspace HTML/CSS/JS (4 themes, live ms streaming, 1-Click MCP Hub, CLI Voice & Settings)."""

WORKSPACE_HTML = r"""<!DOCTYPE html>
<html lang="en" data-style="obsidian">
<head>
<meta charset="utf-8" />
<style>
  :root, html[data-style="obsidian"] {
    --bg-app:#09090B; --bg-side:#0E0E12; --bg-elev:#141418; --composer:#111115;
    --line:rgba(255,255,255,0.10); --line-hi:rgba(255,255,255,0.22);
    --text:#FAFAFA; --muted:#A1A1AA; --accent:#FAFAFA; --accent-ink:#09090B;
    --pill:rgba(255,255,255,0.06); --pill-h:rgba(255,255,255,0.12);
    --cyan:#38BDF8; --emerald:#34D399; --red:#F87171;
  }
  html[data-style="paper"] {
    --bg-app:#FAFAFA; --bg-side:#F4F4F5; --bg-elev:#FFFFFF; --composer:#FFFFFF;
    --line:rgba(10,10,10,0.12); --line-hi:rgba(10,10,10,0.26);
    --text:#0A0A0A; --muted:#52525B; --accent:#0A0A0A; --accent-ink:#FAFAFA;
    --pill:rgba(10,10,10,0.06); --pill-h:rgba(10,10,10,0.11);
  }
  html[data-style="midnight"] {
    --bg-app:#0C0F14; --bg-side:#11151C; --bg-elev:#171C26; --composer:#141923;
    --line:rgba(255,255,255,0.10); --line-hi:rgba(255,255,255,0.22);
    --text:#F4F4F5; --muted:#94A3B8; --accent:#F4F4F5; --accent-ink:#09090B;
  }
  html[data-style="contrast"] {
    --bg-app:#000000; --bg-side:#050505; --bg-elev:#0A0A0A; --composer:#0A0A0A;
    --line:rgba(255,255,255,0.18); --line-hi:rgba(255,255,255,0.36);
    --text:#FFFFFF; --muted:#B3B3B3; --accent:#FFFFFF; --accent-ink:#000000;
  }
  * { box-sizing:border-box; -webkit-font-smoothing:antialiased; }
  html, body { margin:0; padding:0; width:100%; height:100%; background:var(--bg-app); color:var(--text); font-family:"Segoe UI Variable","Segoe UI",sans-serif; overflow:hidden; }
  .app { display:flex; flex-direction:column; width:100%; height:100%; }
  .titlebar { height:40px; display:flex; align-items:center; justify-content:space-between; padding:0 12px; border-bottom:1px solid var(--line); background:var(--bg-side); user-select:none; cursor:grab; }
  .tb-l, .tb-r { display:flex; align-items:center; gap:8px; }
  .orb { width:10px; height:10px; border-radius:50%; background:conic-gradient(#38BDF8,#818CF8,#34D399,#38BDF8); }
  .tb-title { font-size:13px; font-weight:600; }
  .pill-btn { height:26px; padding:0 10px; border-radius:8px; border:1px solid var(--line); background:var(--pill); color:var(--text); font-size:11.5px; cursor:pointer; display:inline-flex; align-items:center; gap:5px; }
  .pill-btn:hover { background:var(--pill-h); border-color:var(--line-hi); }
  .pill-btn.active { border-color:var(--cyan); color:var(--cyan); }
  .body { flex:1; display:flex; min-height:0; }
  .side { width:236px; background:var(--bg-side); border-right:1px solid var(--line); display:flex; flex-direction:column; padding:10px; gap:6px; }
  .nav-btn { width:100%; text-align:left; padding:8px 10px; border-radius:9px; border:1px solid transparent; background:transparent; color:var(--text); font-size:12.5px; cursor:pointer; display:flex; align-items:center; justify-content:space-between; }
  .nav-btn:hover { background:var(--pill); }
  .nav-btn.active { background:var(--pill-h); border-color:var(--line); font-weight:600; }
  .badge { font-size:10.5px; padding:1px 7px; border-radius:999px; background:var(--pill); color:var(--muted); }
  .threads { flex:1; overflow-y:auto; margin-top:6px; border-top:1px solid var(--line); padding-top:8px; display:flex; flex-direction:column; gap:3px; }
  .th-item { padding:6px 8px; border-radius:7px; font-size:12px; color:var(--muted); cursor:pointer; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
  .th-item:hover, .th-item.active { background:var(--pill); color:var(--text); }
  .main { flex:1; display:flex; flex-direction:column; min-width:0; }
  .panel { display:none; flex:1; flex-direction:column; min-height:0; }
  .panel.active { display:flex; }
  .chat-scroll { flex:1; overflow-y:auto; padding:18px 24px; display:flex; flex-direction:column; gap:16px; }
  .turn { max-width:860px; width:100%; margin:0 auto; display:flex; flex-direction:column; gap:8px; }
  .u-msg { align-self:flex-end; background:var(--pill-h); border:1px solid var(--line); padding:9px 14px; border-radius:14px 14px 4px 14px; font-size:13.5px; max-width:82%; white-space:pre-wrap; }
  .a-msg { align-self:flex-start; background:transparent; font-size:13.5px; line-height:1.58; white-space:pre-wrap; width:100%; font-family:"Segoe UI Variable","Segoe UI",sans-serif; }
  .a-meta { font-size:11px; color:var(--muted); display:flex; gap:8px; align-items:center; flex-wrap:wrap; }
  .act-tag { font-size:10.5px; padding:2px 7px; border-radius:6px; background:var(--pill); border:1px solid var(--line); color:var(--cyan); font-family:Consolas,monospace; }
  .dock { padding:10px 24px 14px; border-top:1px solid var(--line); background:var(--bg-app); }
  .dock-in { max-width:860px; margin:0 auto; }
  .strip { display:flex; align-items:center; gap:8px; margin-bottom:6px; font-size:11.5px; color:var(--muted); }
  .composer { background:var(--composer); border:1px solid var(--line-hi); border-radius:14px; padding:10px 12px; display:flex; flex-direction:column; gap:8px; }
  .composer textarea { width:100%; background:transparent; border:none; outline:none; color:var(--text); font-size:13.5px; font-family:inherit; resize:none; line-height:1.45; }
  .cbar { display:flex; align-items:center; justify-content:space-between; gap:8px; flex-wrap:wrap; }
  .cbar-l, .cbar-r { display:flex; align-items:center; gap:6px; flex-wrap:wrap; }
  select, input[type="text"], input[type="password"], textarea.field {
    background:var(--bg-elev); color:var(--text); border:1px solid var(--line); border-radius:8px; padding:5px 9px; font-size:12px; outline:none;
  }
  .send-btn { height:30px; padding:0 14px; border-radius:9px; border:none; background:var(--accent); color:var(--accent-ink); font-weight:700; font-size:12.5px; cursor:pointer; }
  .stop-btn { height:30px; padding:0 12px; border-radius:9px; border:1px solid var(--red); background:rgba(248,113,113,0.14); color:var(--red); font-weight:600; font-size:12px; cursor:pointer; display:none; }
  .page { flex:1; overflow-y:auto; padding:22px 28px; }
  .page-in { max-width:820px; margin:0 auto; display:flex; flex-direction:column; gap:14px; }
  .card { background:var(--bg-elev); border:1px solid var(--line); border-radius:12px; padding:14px 16px; display:flex; flex-direction:column; gap:10px; }
  .row { display:flex; align-items:center; justify-content:space-between; gap:12px; }
  .grid { display:grid; grid-template-columns:repeat(auto-fill,minmax(240px,1fr)); gap:10px; }
  .mcp-tile { background:var(--bg-elev); border:1px solid var(--line); border-radius:11px; padding:12px; display:flex; flex-direction:column; justify-content:space-between; gap:8px; }
  .muted { color:var(--muted); font-size:12px; }
  h2 { margin:0; font-size:17px; }
  h3 { margin:0; font-size:13.5px; }
</style>
</head>
<body>
<div class="app">
  <div class="titlebar" id="titlebar">
    <div class="tb-l">
      <div class="orb"></div>
      <span class="tb-title" id="tbTitle">Veil · CLI Harness</span>
      <span class="badge" id="statusPill">Ready</span>
    </div>
    <div class="tb-r">
      <button class="pill-btn" onclick="bridge && bridge.on_toggle_meet()" title="Toggle Translucent Stealth Meet Overlay">👁 Meet Gist</button>
      <button class="pill-btn" id="stealthBtn" onclick="bridge && bridge.on_toggle_stealth()">🛡 Stealth: On</button>
      <button class="pill-btn" onclick="cycleTheme()">◐ Theme</button>
      <button class="pill-btn" onclick="bridge && bridge.on_minimize()">─</button>
      <button class="pill-btn" onclick="bridge && bridge.on_maximize()">□</button>
      <button class="pill-btn" onclick="bridge && bridge.on_close()">×</button>
    </div>
  </div>

  <div class="body">
    <aside class="side">
      <button class="nav-btn" onclick="newSession()"><span>+ New Session</span></button>
      <button class="nav-btn active" id="nav-chat" onclick="showTab('chat')"><span>⌘ CLI Terminal</span></button>
      <button class="nav-btn" id="nav-mcps" onclick="showTab('mcps')"><span>🔌 MCP Hub</span><span class="badge" id="mcpCount">1</span></button>
      <button class="nav-btn" id="nav-context" onclick="showTab('context')"><span>🪪 Personal Context</span></button>
      <button class="nav-btn" id="nav-settings" onclick="showTab('settings')"><span>⚙ Settings</span></button>
      <div class="threads" id="threadList"></div>
    </aside>

    <main class="main">
      <!-- CLI TERMINAL CHAT -->
      <section class="panel active" id="tab-chat">
        <div class="chat-scroll" id="chatScroll"></div>
        <div class="dock">
          <div class="dock-in">
            <div class="strip">
              <span>🖥 Local Harness</span>
              <button class="pill-btn" id="wsBtn" onclick="bridge && bridge.on_pick_workspace()">📁 Global Workspace</button>
              <button class="pill-btn" onclick="bridge && bridge.on_clear_workspace()">Reset</button>
              <span style="margin-left:auto;" class="muted">Tip: prefix <code>!cmd</code> for instant PowerShell</span>
            </div>
            <div class="composer">
              <textarea id="chatInput" rows="2" placeholder="Talk to your CLI (agy / Codex / Claude / OpenCode), use /slash commands, or !cmd for PowerShell…"></textarea>
              <div class="cbar">
                <div class="cbar-l">
                  <select id="providerSel" onchange="onProviderChange()">
                    <option value="auto">Auto (Smart CLI)</option>
                    <option value="antigravity">Antigravity (agy CLI)</option>
                    <option value="codex">Codex CLI (ChatGPT)</option>
                    <option value="claude_cli">Claude CLI</option>
                    <option value="opencode_cli">OpenCode CLI</option>
                    <option value="gemini">Gemini API</option>
                    <option value="openai">OpenAI API</option>
                    <option value="openrouter">OpenRouter API</option>
                    <option value="ollama">Ollama (Local)</option>
                  </select>
                  <select id="modelSel" onchange="onModelChange()" style="max-width:210px;">
                    <option value="">Default Model</option>
                  </select>
                  <select id="voicePresetSel" title="Native CLI Voice Preset">
                    <option value="default">🎙 Native CLI Voice</option>
                    <option value="jarvis">🎙 Jarvis / Friday</option>
                    <option value="onyx">🎙 Codex · Onyx</option>
                    <option value="coral">🎙 Codex · Coral</option>
                    <option value="ash">🎙 Codex · Ash</option>
                  </select>
                  <button class="pill-btn" onclick="launchCliVoice()" title="Open CLI's built-in voice mode directly">▶ Talk</button>
                </div>
                <div class="cbar-r">
                  <button class="pill-btn" id="modeBtn" onclick="cycleExecMode()">🔀 Hybrid</button>
                  <button class="stop-btn" id="stopBtn" onclick="bridge && bridge.on_cancel()">■ Stop</button>
                  <button class="send-btn" id="sendBtn" onclick="sendPrompt()">Send →</button>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      <!-- 1-CLICK UNIVERSAL MCP HUB -->
      <section class="panel" id="tab-mcps">
        <div class="page"><div class="page-in">
          <div class="row">
            <div><h2>Universal MCP Hub (1-Click Sync)</h2><div class="muted">Install any MCP once — Veil syncs it automatically into agy, Codex, Claude, and OpenCode.</div></div>
            <button class="pill-btn" onclick="bridge && bridge.on_sync_veil_mcp()">↻ Sync All CLIs</button>
          </div>
          <div class="card">
            <h3>Connected MCPs</h3>
            <div class="grid" id="connectedMcpGrid"></div>
          </div>
          <div class="card">
            <h3>1-Click MCP Catalog</h3>
            <div class="grid" id="catalogMcpGrid"></div>
          </div>
          <div class="card">
            <h3>Add Custom MCP Server (Syncs to All CLIs)</h3>
            <div class="row">
              <input id="cMcpName" type="text" placeholder="Name (e.g. premiere-pro)" style="flex:1;" />
              <input id="cMcpCmd" type="text" placeholder="Command (e.g. npx or uvx)" style="flex:1;" />
              <input id="cMcpArgs" type="text" placeholder="Args (space-separated)" style="flex:2;" />
              <button class="send-btn" onclick="addCustomMcp()">Install</button>
            </div>
          </div>
        </div></div>
      </section>

      <!-- PERSONAL CONTEXT & RAG -->
      <section class="panel" id="tab-context">
        <div class="page"><div class="page-in">
          <div><h2>Personal Context &amp; SurrealDB RAG</h2><div class="muted">Shared automatically in the 3-part brief and `veil_get_profile` across every CLI.</div></div>
          <div class="card">
            <div class="row"><span>Agent Name (e.g. Veil, Friday, Jarvis)</span><input id="ctxAgentName" type="text" style="width:260px;" /></div>
            <div class="row"><span>First Name</span><input id="ctxFirst" type="text" style="width:260px;" /></div>
            <div class="row"><span>Last Name</span><input id="ctxLast" type="text" style="width:260px;" /></div>
            <div class="row"><span>Address As / Nickname</span><input id="ctxNick" type="text" placeholder="e.g. Jay or sir" style="width:260px;" /></div>
            <div class="row"><span>Email</span><input id="ctxEmail" type="text" style="width:260px;" /></div>
            <div class="row"><span>Phone</span><input id="ctxPhone" type="text" style="width:260px;" /></div>
            <div style="display:flex;flex-direction:column;gap:6px;">
              <span>Personal Notes / Context</span>
              <textarea id="ctxNotes" class="field" rows="4" placeholder="Role, preferences, projects, key paths…"></textarea>
            </div>
            <div class="row"><span id="ctxSavedMsg" class="muted"></span><button class="send-btn" onclick="saveContext()">Save Context</button></div>
          </div>
        </div></div>
      </section>

      <!-- MINIMAL SETTINGS -->
      <section class="panel" id="tab-settings">
        <div class="page"><div class="page-in">
          <div><h2>Harness Settings</h2><div class="muted">Lean CLI configuration — zero heavy local voice/GPU bloat.</div></div>
          <div class="card" id="providerStatusCard"><h3>Detected CLIs &amp; Backends</h3><div id="statusRows" class="muted">Detecting…</div></div>
          <div class="card">
            <h3>CLI &amp; Optional API Settings</h3>
            <div class="row"><span>Model Override</span><input id="setModel" type="text" placeholder="Blank = CLI default" style="width:280px;" /></div>
            <div class="row"><span>Optional API Key (Gemini / OpenAI / OpenRouter)</span><input id="setApiKey" type="password" placeholder="Optional" style="width:280px;" /></div>
            <div class="row"><span>Custom Codex Command</span><input id="setCodexCmd" type="text" placeholder="e.g. docker exec -i codex codex" style="width:280px;" /></div>
            <div class="row"><span>Target Display (MCP Screenshots &amp; Overlay)</span><select id="setDisplay" style="width:280px;"></select></div>
            <div class="row"><span>Safety Permission Mode</span>
              <select id="setPerm" style="width:280px;">
                <option value="auto">Auto (Confirm risky MCP actions)</option>
                <option value="turbo">Turbo (Instant, no prompts)</option>
                <option value="request_review">Request Review (Plan mode)</option>
              </select>
            </div>
            <div class="row"><span>CallVeil URL</span><input id="setCallUrl" type="text" style="width:280px;" /></div>
            <div class="row">
              <button class="pill-btn" onclick="bridge && bridge.on_test_call()">📞 Test CallVeil Ring</button>
              <button class="send-btn" onclick="saveSettings()">Save Settings</button>
            </div>
          </div>
        </div></div>
      </section>
    </main>
  </div>
</div>
<script src="qrc:///qtwebchannel/qwebchannel.js"></script>
<script>
let bridge = null, themes = ['obsidian','paper','midnight','contrast'], themeIdx = 0;
let messages = [], livePrompt = '', liveText = '', execMode = 'hybrid', stealthOn = true;

new QWebChannel(qt.webChannelTransport, (ch) => { bridge = ch.objects.veilBridge; bridge.on_ready(); });

function esc(s){ return String(s||'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;'); }
function showTab(id){
  for(const t of ['chat','mcps','context','settings']){
    document.getElementById('tab-'+t).classList.toggle('active', t===id);
    document.getElementById('nav-'+t).classList.toggle('active', t===id);
  }
}
function applyTheme(name){
  const idx = themes.indexOf(name); themeIdx = idx >= 0 ? idx : 0;
  document.documentElement.setAttribute('data-style', themes[themeIdx]);
}
function cycleTheme(){
  themeIdx = (themeIdx + 1) % themes.length;
  applyTheme(themes[themeIdx]);
  bridge && bridge.on_set_theme(themes[themeIdx]);
}
function setBusy(busy, label){
  document.getElementById('statusPill').textContent = label || (busy ? 'Running…' : 'Ready');
  document.getElementById('stopBtn').style.display = busy ? 'inline-block' : 'none';
  document.getElementById('sendBtn').disabled = !!busy;
}
function renderChat(){
  const host = document.getElementById('chatScroll');
  let html = '';
  for(const m of messages){
    const acts = (m.actions||[]).map(a=>`<span class="act-tag">${esc(a)}</span>`).join('');
    html += `<div class="turn">
      <div class="u-msg">${esc(m.prompt)}</div>
      <div class="a-msg">${esc(m.reply)}</div>
      <div class="a-meta"><span>${esc(m.provider||'CLI')}</span>${m.elapsed_ms ? `<span>${m.elapsed_ms}ms</span>`:''}${acts}</div>
    </div>`;
  }
  if(livePrompt){
    html += `<div class="turn"><div class="u-msg">${esc(livePrompt)}</div><div class="a-msg" id="liveMsg">${esc(liveText||'…')}</div></div>`;
  }
  if(!html){
    html = `<div style="margin:auto;text-align:center;max-width:460px;">
      <h2>Veil CLI Harness Ready</h2>
      <p class="muted">Unified UI for Antigravity (agy), Codex, Claude, and OpenCode — with 11 built-in Veil MCP tools, 1-click Universal MCP sync, native CLI voice, and direct <code>!cmd</code> PowerShell.</p>
    </div>`;
  }
  host.innerHTML = html;
  host.scrollTop = host.scrollHeight;
}
function startStream(prompt){ livePrompt = prompt; liveText = ''; renderChat(); }
function appendStream(chunk){
  liveText += String(chunk||'');
  const el = document.getElementById('liveMsg');
  if(el){ el.textContent = liveText; const sc = document.getElementById('chatScroll'); sc.scrollTop = sc.scrollHeight; }
  else renderChat();
}
function finishTurn(turn){
  livePrompt = ''; liveText = '';
  if(turn && turn.prompt) messages.push(turn);
  renderChat();
}
function setThreadMessages(list){
  messages = [];
  for(let i=0; i<(list||[]).length; i++){
    if(list[i].role==='user'){
      const next = (i+1<list.length && list[i+1].role==='assistant') ? list[++i] : null;
      messages.push({prompt:list[i].content, reply:next?next.content:'', provider:'History', actions:[]});
    }
  }
  renderChat();
}
function setThreads(list, activeId){
  const el = document.getElementById('threadList');
  el.innerHTML = (list||[]).slice(0,25).map(t=>`<div class="th-item ${t.tid===activeId?'active':''}" onclick="bridge && bridge.on_select_thread('${esc(t.tid)}')">${esc(t.title||'Session')}</div>`).join('');
}
function sendPrompt(){
  const inp = document.getElementById('chatInput');
  const v = inp.value.trim(); if(!v || !bridge) return;
  inp.value = '';
  startStream(v);
  bridge.on_send(v);
}
document.getElementById('chatInput').addEventListener('keydown', (e)=>{ if(e.key==='Enter' && !e.shiftKey){ e.preventDefault(); sendPrompt(); }});
function newSession(){ messages=[]; livePrompt=''; liveText=''; renderChat(); bridge && bridge.on_new_session(); }
function onProviderChange(){ bridge && bridge.on_set_provider(document.getElementById('providerSel').value); }
function onModelChange(){ bridge && bridge.on_set_model(document.getElementById('modelSel').value); }
function launchCliVoice(){ bridge && bridge.on_launch_voice(document.getElementById('voicePresetSel').value); }
function cycleExecMode(){
  execMode = execMode === 'hybrid' ? 'offline' : 'hybrid';
  document.getElementById('modeBtn').textContent = execMode === 'hybrid' ? '🔀 Hybrid' : '📴 Offline';
  bridge && bridge.on_set_exec_mode(execMode);
}
function setState(st){
  if(st.agent_name) document.getElementById('tbTitle').textContent = `${st.agent_name} · CLI Harness`;
  if(st.ui_style) applyTheme(st.ui_style);
  if(st.provider) document.getElementById('providerSel').value = st.provider;
  if(st.execution_mode){ execMode = st.execution_mode; document.getElementById('modeBtn').textContent = execMode==='offline'?'📴 Offline':'🔀 Hybrid'; }
  stealthOn = !!st.stealth_capture;
  document.getElementById('stealthBtn').textContent = stealthOn ? '🛡 Stealth: On' : '🛡 Stealth: Off';
  document.getElementById('stealthBtn').classList.toggle('active', stealthOn);
  const ws = st.workspace_dir || '';
  document.getElementById('wsBtn').textContent = ws ? ('📁 ' + ws.split(/[\\/]/).pop()) : '📁 Global Workspace';
  document.getElementById('ctxAgentName').value = st.agent_name || 'Veil';
  document.getElementById('ctxFirst').value = st.profile_first_name || '';
  document.getElementById('ctxLast').value = st.profile_last_name || '';
  document.getElementById('ctxNick').value = st.user_nickname || '';
  document.getElementById('ctxEmail').value = st.profile_email || '';
  document.getElementById('ctxPhone').value = st.profile_phone || '';
  document.getElementById('ctxNotes').value = st.personal_context || '';
  document.getElementById('setModel').value = st.model || '';
  document.getElementById('setApiKey').value = st.api_key || '';
  document.getElementById('setCodexCmd').value = st.codex_command_override || '';
  document.getElementById('setPerm').value = st.permission_mode || 'auto';
  document.getElementById('setCallUrl').value = st.callveil_url || '';
}
function setModels(models, current){
  const sel = document.getElementById('modelSel');
  sel.innerHTML = `<option value="">Default Model</option>` + (models||[]).map(m=>`<option value="${esc(m.model)}">${esc(m.title)} (${esc(m.sub)})</option>`).join('');
  if(current) sel.value = current;
}
function setStatusesAndDisplays(statuses, displays, targetMon){
  document.getElementById('statusRows').innerHTML = (statuses||[]).map(s=>`<div class="row"><span>${s.available?'🟢':'⚪'} ${esc(s.name)}</span><span class="muted">${esc(s.detail)}</span></div>`).join('');
  const dSel = document.getElementById('setDisplay');
  dSel.innerHTML = (displays||[]).map(d=>`<option value="${d.index}">${esc(d.name)}</option>`).join('') || `<option value="1">Display 1</option>`;
  dSel.value = String(targetMon || 1);
}
function setMcps(connected, catalog){
  document.getElementById('mcpCount').textContent = String((connected||[]).length);
  const connNames = new Set((connected||[]).map(m=>m.name.toLowerCase()));
  document.getElementById('connectedMcpGrid').innerHTML = (connected||[]).map(m=>`
    <div class="mcp-tile">
      <div><h3>${esc(m.name)} ${m.builtin?'<span class="badge">Built-in</span>':''}</h3><div class="muted" style="margin-top:4px;">${esc(m.description)}</div></div>
      ${m.builtin ? '' : `<button class="pill-btn" onclick="bridge && bridge.on_remove_mcp('${esc(m.name)}')">Remove from all CLIs</button>`}
    </div>`).join('');
  document.getElementById('catalogMcpGrid').innerHTML = (catalog||[]).map(c=>{
    const has = connNames.has(c.id.toLowerCase());
    return `<div class="mcp-tile">
      <div><h3>${esc(c.name)}</h3><div class="muted" style="margin-top:4px;">${esc(c.description)}</div></div>
      <button class="${has?'pill-btn':'send-btn'}" onclick="bridge && bridge.on_install_catalog_mcp('${esc(c.id)}')">${has?'✓ Synced to All CLIs':'1-Click Install All CLIs'}</button>
    </div>`;
  }).join('');
}
function addCustomMcp(){
  const n = document.getElementById('cMcpName').value.trim();
  const c = document.getElementById('cMcpCmd').value.trim();
  const a = document.getElementById('cMcpArgs').value.trim();
  if(!n || !c || !bridge) return;
  bridge.on_install_custom_mcp(n, c, a);
  document.getElementById('cMcpName').value=''; document.getElementById('cMcpCmd').value=''; document.getElementById('cMcpArgs').value='';
}
function saveContext(){
  if(!bridge) return;
  bridge.on_save_context(JSON.stringify({
    agent_name: document.getElementById('ctxAgentName').value.trim() || 'Veil',
    profile_first_name: document.getElementById('ctxFirst').value.trim(),
    profile_last_name: document.getElementById('ctxLast').value.trim(),
    user_nickname: document.getElementById('ctxNick').value.trim(),
    profile_email: document.getElementById('ctxEmail').value.trim(),
    profile_phone: document.getElementById('ctxPhone').value.trim(),
    personal_context: document.getElementById('ctxNotes').value.trim(),
  }));
  document.getElementById('ctxSavedMsg').textContent = 'Saved & synced to all CLIs.';
}
function saveSettings(){
  if(!bridge) return;
  bridge.on_save_settings(JSON.stringify({
    model: document.getElementById('setModel').value.trim(),
    api_key: document.getElementById('setApiKey').value.trim(),
    codex_command_override: document.getElementById('setCodexCmd').value.trim(),
    target_monitor: Number(document.getElementById('setDisplay').value || 1),
    permission_mode: document.getElementById('setPerm').value,
    callveil_url: document.getElementById('setCallUrl').value.trim(),
  }));
}
let drag=false, sx=0, sy=0;
document.getElementById('titlebar').addEventListener('mousedown',(e)=>{ if(e.target.tagName==='BUTTON')return; drag=true; sx=e.screenX; sy=e.screenY; });
window.addEventListener('mousemove',(e)=>{ if(!drag||!bridge)return; bridge.on_drag(e.screenX-sx,e.screenY-sy); sx=e.screenX; sy=e.screenY; });
window.addEventListener('mouseup',()=>{ drag=false; });
</script>
</body></html>"""
