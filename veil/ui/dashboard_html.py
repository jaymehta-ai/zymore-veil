"""Antigravity / Claude / ChatGPT-inspired Workspace UI for Veil (Chat, Dictation, Plugins & Browser toggle)."""

DASHBOARD_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<style>
  :root {
    --bg-app: #0A0D16;
    --bg-side: #0E121F;
    --bg-main: #0B0F1A;
    --bg-card: rgba(255, 255, 255, 0.04);
    --line: rgba(255, 255, 255, 0.09);
    --text: #F8FAFC;
    --muted: #94A3B8;
    --accent: #38BDF8;
    --indigo: #818CF8;
    --emerald: #34D399;
  }

  * { box-sizing: border-box; -webkit-font-smoothing: antialiased; }
  html, body {
    margin: 0;
    padding: 0;
    width: 100%;
    height: 100%;
    background: var(--bg-app);
    font-family: "Segoe UI Variable", "Segoe UI", -apple-system, BlinkMacSystemFont, sans-serif;
    color: var(--text);
    overflow: hidden;
  }

  .workspace {
    width: 100%;
    height: 100%;
    display: grid;
    grid-template-columns: 236px minmax(0, 1fr);
    background: var(--bg-app);
    overflow: hidden;
  }

  /* ── LEFT ANTIGRAVITY / CLAUDE SIDEBAR ─────────────────────────────────── */
  .sidebar {
    background: var(--bg-side);
    border-right: 1px solid var(--line);
    display: flex;
    flex-direction: column;
    min-height: 0;
    padding: 14px 12px;
    gap: 12px;
  }

  .brand-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 2px 4px 6px;
    cursor: grab;
  }
  .brand-left { display: flex; align-items: center; gap: 9px; }
  .orb {
    width: 18px; height: 18px; border-radius: 50%;
    background: conic-gradient(from 0deg, #38BDF8, #A855F7, #F472B6, #FBBF24, #38BDF8);
    flex-shrink: 0;
  }
  .brand-title { font-size: 14px; font-weight: 700; letter-spacing: -0.015em; }

  .new-chat-btn {
    width: 100%;
    height: 36px;
    border-radius: 10px;
    border: 1px solid rgba(56, 189, 248, 0.35);
    background: rgba(56, 189, 248, 0.12);
    color: #E0F2FE;
    font-family: inherit;
    font-size: 12.5px;
    font-weight: 600;
    cursor: pointer;
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 7px;
  }
  .new-chat-btn:hover { background: rgba(56, 189, 248, 0.22); }

  .nav-tabs {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 5px;
    background: rgba(255, 255, 255, 0.04);
    padding: 4px;
    border-radius: 10px;
    border: 1px solid var(--line);
  }
  .nav-tab {
    height: 29px;
    border-radius: 7px;
    border: none;
    background: transparent;
    color: var(--muted);
    font-family: inherit;
    font-size: 12px;
    font-weight: 600;
    cursor: pointer;
  }
  .nav-tab.active {
    background: rgba(255, 255, 255, 0.11);
    color: #FFFFFF;
  }

  .search {
    width: 100%;
    height: 31px;
    border-radius: 9px;
    border: 1px solid var(--line);
    background: rgba(255, 255, 255, 0.04);
    color: var(--text);
    font-family: inherit;
    font-size: 12px;
    padding: 0 10px;
    outline: none;
  }
  .search:focus { border-color: var(--accent); }

  .side-label {
    font-size: 10.5px;
    font-weight: 700;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: #64748B;
    padding: 2px 4px;
  }

  .side-history {
    flex: 1;
    overflow-y: auto;
    display: flex;
    flex-direction: column;
    gap: 4px;
  }
  .side-history::-webkit-scrollbar { width: 4px; }
  .side-history::-webkit-scrollbar-thumb { background: rgba(255,255,255,0.14); border-radius: 4px; }

  .hist-item {
    width: 100%;
    padding: 8px 9px;
    border-radius: 9px;
    border: 1px solid transparent;
    background: transparent;
    color: #CBD5E1;
    text-align: left;
    font-family: inherit;
    font-size: 12px;
    cursor: pointer;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .hist-item:hover { background: rgba(255, 255, 255, 0.06); border-color: rgba(255,255,255,0.08); }

  .side-footer {
    border-top: 1px solid var(--line);
    padding-top: 10px;
    display: flex;
    flex-direction: column;
    gap: 7px;
  }
  .cli-pill {
    font-size: 11.5px;
    color: #94A3B8;
    padding: 7px 9px;
    border-radius: 9px;
    background: rgba(255,255,255,0.035);
    border: 1px solid var(--line);
    display: flex;
    align-items: center;
    gap: 7px;
  }
  .cli-dot {
    width: 7px; height: 7px; border-radius: 50%;
    background: var(--emerald);
    flex-shrink: 0;
  }

  /* ── MAIN WORKSPACE COLUMN ─────────────────────────────────────────────── */
  .main-col {
    display: flex;
    flex-direction: column;
    min-width: 0;
    min-height: 0;
    background: var(--bg-main);
  }

  .topbar {
    height: 48px;
    padding: 0 16px;
    border-bottom: 1px solid var(--line);
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    cursor: grab;
  }
  .topbar:active { cursor: grabbing; }
  .top-left { display: flex; align-items: center; gap: 10px; min-width: 0; }
  .top-left h1 { margin: 0; font-size: 14px; font-weight: 600; color: #F1F5F9; white-space: nowrap; }
  .top-sub { font-size: 11.5px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }

  .toolbar { display: flex; align-items: center; gap: 7px; }
  .btn {
    height: 30px;
    padding: 0 11px;
    border-radius: 9px;
    border: 1px solid rgba(255,255,255,0.13);
    background: rgba(255,255,255,0.05);
    color: #E2E8F0;
    font-family: inherit;
    font-size: 11.5px;
    font-weight: 600;
    cursor: pointer;
    display: inline-flex;
    align-items: center;
    gap: 6px;
  }
  .btn:hover { background: rgba(255,255,255,0.12); }
  .btn.active-cyan { background: rgba(56, 189, 248, 0.18); border-color: rgba(56, 189, 248, 0.5); color: #BAE6FD; }
  .btn.active-emerald { background: rgba(16, 185, 129, 0.18); border-color: rgba(52, 211, 153, 0.5); color: #6EE7B7; }
  .btn-danger { color: #FCA5A5; border-color: rgba(248, 113, 113, 0.34); }
  .btn-danger:hover { background: rgba(239, 68, 68, 0.22); }
  .close-x {
    width: 28px; height: 28px; border-radius: 50%;
    border: 1px solid rgba(255,255,255,0.12);
    background: rgba(255,255,255,0.05);
    color: #CBD5E1; cursor: pointer; font-size: 15px;
  }
  .close-x:hover { background: rgba(255,255,255,0.15); color: #fff; }

  /* ── CHAT TIMELINE (CLAUDE / CHATGPT / ANTIGRAVITY STREAM) ─────────────── */
  .view-pane { flex: 1; min-height: 0; display: flex; flex-direction: column; }
  .view-pane.hidden { display: none; }

  .timeline {
    flex: 1;
    overflow-y: auto;
    padding: 20px 24px 12px;
    display: flex;
    flex-direction: column;
    gap: 18px;
  }
  .timeline::-webkit-scrollbar { width: 6px; }
  .timeline::-webkit-scrollbar-thumb { background: rgba(255,255,255,0.14); border-radius: 6px; }

  .chat-col {
    width: 100%;
    max-width: 780px;
    margin: 0 auto;
    display: flex;
    flex-direction: column;
    gap: 18px;
  }

  .empty {
    margin: 60px auto 0;
    text-align: center;
    color: #64748B;
    font-size: 14px;
    line-height: 1.6;
    max-width: 440px;
  }
  .empty h2 { color: #E2E8F0; font-size: 19px; font-weight: 600; margin: 0 0 8px; }

  .turn {
    display: flex;
    flex-direction: column;
    gap: 10px;
    border-bottom: 1px solid rgba(255, 255, 255, 0.05);
    padding-bottom: 16px;
  }

  .user-row { display: flex; justify-content: flex-end; align-items: flex-start; gap: 8px; }
  .user-bubble {
    max-width: 82%;
    padding: 10px 14px;
    border-radius: 16px 16px 4px 16px;
    background: rgba(56, 189, 248, 0.14);
    border: 1px solid rgba(56, 189, 248, 0.28);
    color: #F8FAFC;
    font-size: 13.5px;
    line-height: 1.48;
    user-select: text;
    white-space: pre-wrap;
  }

  .assistant-row { display: flex; gap: 12px; align-items: flex-start; }
  .assistant-avatar {
    width: 24px; height: 24px; border-radius: 50%; margin-top: 2px; flex-shrink: 0;
    background: conic-gradient(from 0deg, #38BDF8, #A855F7, #F472B6, #38BDF8);
  }
  .assistant-body { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 8px; }

  .meta {
    display: flex; align-items: center; justify-content: space-between;
    font-size: 11px; color: #64748B;
  }
  .meta-left { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }

  .badge {
    padding: 2px 7px; border-radius: 999px;
    background: rgba(255,255,255,0.06);
    border: 1px solid rgba(255,255,255,0.1);
    color: #94A3B8; font-size: 10.5px; font-weight: 600;
  }
  .badge.provider { color: #6EE7B7; border-color: rgba(52,211,153,0.3); background: rgba(52,211,153,0.1); }
  .badge.meeting { color: #C7D2FE; border-color: rgba(129,140,248,0.35); background: rgba(129,140,248,0.14); }

  .reply-text {
    font-size: 13.5px;
    line-height: 1.58;
    color: #E2E8F0;
    user-select: text;
    white-space: pre-wrap;
  }

  .actions-row { display: flex; flex-wrap: wrap; gap: 6px; }
  .act-chip {
    padding: 2px 8px; border-radius: 7px;
    background: rgba(255,255,255,0.05); border: 1px solid var(--line);
    font-size: 11px; color: #94A3B8; font-family: Consolas, monospace;
  }

  .thumb-wrap {
    width: 210px; border-radius: 10px; overflow: hidden;
    border: 1px solid rgba(255,255,255,0.14); cursor: zoom-in;
  }
  .thumb-wrap img { width: 100%; display: block; object-fit: cover; }

  .del-btn {
    padding: 2px 7px; border-radius: 6px;
    border: 1px solid rgba(248, 113, 113, 0.25);
    background: transparent; color: #FCA5A5; font-size: 10.5px; cursor: pointer;
    opacity: 0.7;
  }
  .del-btn:hover { opacity: 1; background: rgba(239, 68, 68, 0.22); }

  /* ── ANTIGRAVITY-STYLE COMPOSER + LIVE DICTATION INTO CHAT ─────────────── */
  .composer-outer {
    padding: 10px 24px 16px;
    background: linear-gradient(180deg, rgba(11,15,26,0) 0%, #0A0D16 28%);
  }
  .composer-inner {
    max-width: 780px;
    margin: 0 auto;
    display: flex;
    flex-direction: column;
    gap: 8px;
  }
  .plugin-chips {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
  }
  .plugin-chip {
    padding: 3px 9px;
    border-radius: 999px;
    border: 1px solid rgba(129, 140, 248, 0.35);
    background: rgba(129, 140, 248, 0.12);
    color: #C7D2FE;
    font-size: 11px;
    font-weight: 600;
    cursor: pointer;
  }
  .plugin-chip:hover { background: rgba(129, 140, 248, 0.25); }

  .composer-status {
    display: none;
    align-items: center;
    gap: 8px;
    font-size: 12px;
    color: #7DD3FC;
    padding-left: 4px;
  }
  .status-dot { width: 7px; height: 7px; border-radius: 50%; background: #38BDF8; }

  .dictate-live-banner {
    display: none;
    align-items: center;
    gap: 8px;
    padding: 6px 11px;
    border-radius: 10px;
    background: rgba(16, 185, 129, 0.12);
    border: 1px solid rgba(52, 211, 153, 0.35);
    color: #A7F3D0;
    font-size: 12px;
  }

  .composer-box {
    background: rgba(255, 255, 255, 0.055);
    border: 1px solid rgba(255, 255, 255, 0.14);
    border-radius: 16px;
    padding: 10px 12px 8px;
    display: flex;
    flex-direction: column;
    gap: 8px;
  }
  .composer-box:focus-within { border-color: rgba(56, 189, 248, 0.72); background: rgba(255, 255, 255, 0.075); }

  #chatInput {
    width: 100%;
    min-height: 36px;
    max-height: 150px;
    resize: none;
    border: none;
    outline: none;
    background: transparent;
    color: #F8FAFC;
    font-family: inherit;
    font-size: 13.5px;
    line-height: 1.45;
  }
  #chatInput::placeholder { color: #64748B; }

  .composer-actions {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
  }
  .composer-left-tools { display: flex; align-items: center; gap: 6px; }
  .send-btn {
    height: 30px; padding: 0 15px; border-radius: 9px; border: none;
    background: linear-gradient(135deg, #38BDF8 0%, #818CF8 100%);
    color: #06101F; font-family: inherit; font-size: 12px; font-weight: 700; cursor: pointer;
  }
  .send-btn:disabled { opacity: 0.45; cursor: not-allowed; }

  /* ── PLUGINS MANAGER VIEW ──────────────────────────────────────────────── */
  .plugins-scroll {
    flex: 1;
    overflow-y: auto;
    padding: 20px 24px;
  }
  .plugins-inner { max-width: 760px; margin: 0 auto; display: flex; flex-direction: column; gap: 18px; }
  .plugin-form {
    background: var(--bg-card);
    border: 1px solid var(--line);
    border-radius: 14px;
    padding: 16px;
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 10px;
  }
  .plugin-form .full { grid-column: 1 / -1; }
  .plugin-form input, .plugin-form textarea {
    width: 100%;
    border-radius: 9px;
    border: 1px solid rgba(255,255,255,0.13);
    background: rgba(255,255,255,0.04);
    color: #F8FAFC;
    font-family: inherit;
    font-size: 12.5px;
    padding: 8px 10px;
    outline: none;
  }
  .plugin-form textarea { min-height: 64px; resize: vertical; }
  .plugin-form input:focus, .plugin-form textarea:focus { border-color: var(--accent); }
  .plugin-card {
    background: var(--bg-card);
    border: 1px solid var(--line);
    border-radius: 13px;
    padding: 14px;
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    gap: 14px;
  }
  .plugin-card h3 { margin: 0 0 4px; font-size: 14px; }
  .plugin-card p { margin: 0 0 6px; font-size: 12.5px; color: var(--muted); }
  .plugin-code { font-family: Consolas, monospace; font-size: 11px; color: #7DD3FC; }

  .lightbox {
    display: none; position: fixed; inset: 0;
    background: rgba(3, 6, 14, 0.9);
    align-items: center; justify-content: center; padding: 24px; z-index: 99; cursor: zoom-out;
  }
  .lightbox img { max-width: 100%; max-height: 100%; border-radius: 14px; border: 1px solid rgba(255,255,255,0.22); }
</style>
</head>
<body>
<div class="workspace">
  <aside class="sidebar">
    <div class="brand-row" id="dragSidebar">
      <div class="brand-left">
        <div class="orb"></div>
        <span class="brand-title" id="brandTitle">Veil</span>
      </div>
    </div>
    <button class="new-chat-btn" id="btnNewChat">+ New Chat</button>
    <div class="nav-tabs">
      <button class="nav-tab active" id="tabChat">Chat</button>
      <button class="nav-tab" id="tabPlugins">Plugins (0)</button>
    </div>
    <input class="search" id="searchBox" type="text" placeholder="Search chat history…" />
    <div class="side-label">Session Turns</div>
    <div class="side-history" id="sideHistory"></div>
    <div class="side-footer">
      <div class="cli-pill"><span class="cli-dot"></span><span id="cliLabel">All CLIs &amp; Plugins Ready</span></div>
      <button class="btn btn-danger" id="btnClear" style="width:100%; justify-content:center;">Clear History</button>
    </div>
  </aside>

  <main class="main-col">
    <div class="topbar" id="dragHeader">
      <div class="top-left">
        <h1 id="dashTitle">Veil Workspace</h1>
        <span class="top-sub" id="browserPermHint">Veil Browser: Off</span>
      </div>
      <div class="toolbar">
        <button class="btn" id="btnBrowserPane" title="Open/hide Veil's built-in browser sidecar">Veil Browser</button>
        <button class="btn" id="btnRefresh">Refresh</button>
        <button class="close-x" id="btnClose">×</button>
      </div>
    </div>

    <div class="view-pane" id="chatView">
      <div class="timeline" id="timeline"><div class="chat-col" id="chatCol"></div></div>
      <div class="composer-outer">
        <div class="composer-inner">
          <div class="plugin-chips" id="pluginChips"></div>
          <div class="dictate-live-banner" id="dictateBanner">
            <span class="status-dot" style="background:#34D399;"></span>
            <span id="dictatePreview">Dictate Active — speak freely; words type directly into this chat box until you stop it.</span>
          </div>
          <div class="composer-status" id="composerStatus">
            <span class="status-dot"></span>
            <span id="composerStatusText">Working on it…</span>
          </div>
          <div class="composer-box">
            <textarea id="chatInput" rows="1" placeholder="Ask anything, run a /plugin, or toggle Dictate to write by voice…"></textarea>
            <div class="composer-actions">
              <div class="composer-left-tools">
                <button class="btn" id="btnChatDictate" title="Continuously dictate spoken words directly into this chat box">Dictate</button>
              </div>
              <button class="send-btn" id="btnSend">Send ↑</button>
            </div>
          </div>
        </div>
      </div>
    </div>

    <div class="view-pane hidden" id="pluginsView">
      <div class="plugins-scroll">
        <div class="plugins-inner">
          <div>
            <h2 style="margin:0 0 4px; font-size:16px;">Universal CLI &amp; Skill Plugins</h2>
            <p style="margin:0; font-size:12.5px; color:#94A3B8;">Plugins added here automatically attach to Codex CLI, Google Antigravity, Gemini, OpenAI, and Ollama, and can also run directly via <code>/plugin-id</code>.</p>
          </div>
          <div class="plugin-form">
            <input id="plName" type="text" placeholder="Plugin name (e.g. Git Summary)" />
            <input id="plDesc" type="text" placeholder="Short description (optional)" />
            <textarea id="plInstr" class="full" placeholder="Instructions / skill prompt injected into every connected CLI…"></textarea>
            <input id="plCmd" class="full" type="text" placeholder="Optional CLI command template (e.g. git status -sb or python tool.py {input})" />
            <div class="full" style="display:flex; justify-content:flex-end;">
              <button class="send-btn" id="btnAddPlugin">+ Add Plugin</button>
            </div>
          </div>
          <div id="pluginList" style="display:flex; flex-direction:column; gap:10px;"></div>
        </div>
      </div>
    </div>
  </main>
</div>

<div class="lightbox" id="lightbox"><img id="lightboxImg" alt="Captured screen" /></div>

<script src="qrc:///qtwebchannel/qwebchannel.js"></script>
<script>
let bridge = null;
let allEntries = [];
let allPlugins = [];
let agentName = "Veil";
let chatDictating = false;

function esc(s) {
  return (s || "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

function setAgentName(name) {
  agentName = (name || "Veil").trim() || "Veil";
  document.getElementById("brandTitle").textContent = agentName;
  document.getElementById("dashTitle").textContent = `${agentName} Workspace`;
  document.getElementById("chatInput").placeholder = `Chat with ${agentName}, use /plugin, or click Dictate to type by voice…`;
}

function setBusy(busy, statusText) {
  const st = document.getElementById("composerStatus");
  const txt = document.getElementById("composerStatusText");
  const btn = document.getElementById("btnSend");
  st.style.display = busy ? "flex" : "none";
  if (statusText) txt.textContent = statusText;
  btn.disabled = !!busy;
}

function focusComposer() {
  document.getElementById("chatInput").focus();
}

function setBrowserState(paneOpen, allowed) {
  const btn = document.getElementById("btnBrowserPane");
  const hint = document.getElementById("browserPermHint");
  btn.classList.toggle("active-cyan", !!paneOpen);
  btn.textContent = paneOpen ? "Hide Browser" : "Veil Browser";
  hint.textContent = paneOpen
    ? (allowed ? "Veil Browser: Allowed to act here" : "Veil Browser: Read-only (toggle 'Veil Control' inside browser to allow)")
    : (allowed ? "Veil Browser: Allowed when opened" : "Veil Browser: Off");
}

function setChatDictationState(active) {
  chatDictating = !!active;
  const btn = document.getElementById("btnChatDictate");
  const banner = document.getElementById("dictateBanner");
  btn.classList.toggle("active-emerald", chatDictating);
  btn.textContent = chatDictating ? "Dictating (Active)" : "Dictate";
  banner.style.display = chatDictating ? "flex" : "none";
  if (!chatDictating) {
    document.getElementById("dictatePreview").textContent =
      "Dictate Active — speak freely; words type directly into this chat box until you stop it.";
  }
}

function setChatDictationPreview(text) {
  if (!chatDictating) return;
  const clean = (text || "").trim();
  document.getElementById("dictatePreview").textContent = clean
    ? `Hearing: "${clean}"`
    : "Dictate Active — speak freely; words type directly into this chat box until you stop it.";
}

function appendChatDictation(text) {
  const clean = (text || "").trim();
  if (!clean) return;
  const inp = document.getElementById("chatInput");
  const cur = inp.value;
  inp.value = cur ? (cur.endsWith(" ") ? cur + clean : cur + " " + clean) : clean;
  autoGrow(inp);
  inp.focus();
  setChatDictationPreview("");
}

function autoGrow(el) {
  el.style.height = "auto";
  el.style.height = Math.min(150, Math.max(36, el.scrollHeight)) + "px";
}

function renderPlugins(plugins) {
  allPlugins = plugins || [];
  const enabledCount = allPlugins.filter(p => p.enabled).length;
  document.getElementById("tabPlugins").textContent = `Plugins (${enabledCount})`;
  document.getElementById("cliLabel").textContent = enabledCount
    ? `Attached CLIs · ${enabledCount} plugin${enabledCount === 1 ? "" : "s"} active`
    : "All CLIs Connected";

  const chips = document.getElementById("pluginChips");
  chips.innerHTML = "";
  for (const p of allPlugins.filter(x => x.enabled && x.command)) {
    const c = document.createElement("button");
    c.className = "plugin-chip";
    c.textContent = `/${p.id}`;
    c.title = p.description || p.name;
    c.addEventListener("click", () => {
      const inp = document.getElementById("chatInput");
      inp.value = `/${p.id} ` + inp.value;
      inp.focus();
    });
    chips.appendChild(c);
  }

  const list = document.getElementById("pluginList");
  list.innerHTML = "";
  if (!allPlugins.length) {
    list.innerHTML = `<div style="color:#64748B;font-size:13px;">No plugins yet. Add one above—it will automatically work with Codex CLI, Antigravity, Gemini, OpenAI, and Ollama.</div>`;
    return;
  }
  for (const p of allPlugins) {
    const card = document.createElement("div");
    card.className = "plugin-card";
    card.innerHTML = `
      <div style="min-width:0; flex:1;">
        <h3>${esc(p.name)} <span class="badge">/${esc(p.id)}</span></h3>
        ${p.description ? `<p>${esc(p.description)}</p>` : ""}
        ${p.instructions ? `<p style="color:#CBD5E1;">Skill: ${esc(p.instructions)}</p>` : ""}
        ${p.command ? `<div class="plugin-code">$ ${esc(p.command)}</div>` : ""}
      </div>
      <div style="display:flex; gap:6px; align-items:center;">
        <button class="btn ${p.enabled ? "active-emerald" : ""}" data-toggle="${esc(p.id)}">${p.enabled ? "Enabled" : "Disabled"}</button>
        <button class="btn btn-danger" data-del="${esc(p.id)}">Remove</button>
      </div>
    `;
    card.querySelector("[data-toggle]").addEventListener("click", () => bridge && bridge.on_toggle_plugin(p.id));
    card.querySelector("[data-del]").addEventListener("click", () => bridge && bridge.on_delete_plugin(p.id));
    list.appendChild(card);
  }
}

function render(entries) {
  allEntries = entries || [];
  const q = document.getElementById("searchBox").value.trim().toLowerCase();
  const filtered = q
    ? allEntries.filter(e =>
        (e.prompt || "").toLowerCase().includes(q) ||
        (e.reply || "").toLowerCase().includes(q) ||
        (e.provider || "").toLowerCase().includes(q))
    : allEntries;

  const side = document.getElementById("sideHistory");
  side.innerHTML = "";
  for (const item of [...filtered].reverse().slice(0, 25)) {
    const btn = document.createElement("button");
    btn.className = "hist-item";
    btn.textContent = item.prompt || "(turn)";
    btn.title = item.prompt || "";
    btn.addEventListener("click", () => {
      switchTab("chat");
      const target = document.getElementById("turn-" + item.id);
      if (target) target.scrollIntoView({ behavior: "smooth", block: "center" });
    });
    side.appendChild(btn);
  }

  const col = document.getElementById("chatCol");
  col.innerHTML = "";
  if (!filtered.length) {
    col.innerHTML = `<div class="empty"><h2>${esc(agentName)} Workspace</h2>Start a conversation below, toggle <strong>Dictate</strong> to write by voice straight into the composer, add universal CLI plugins, or open <strong>Veil Browser</strong> on the right.</div>`;
    return;
  }

  for (const item of filtered) {
    const turn = document.createElement("div");
    turn.className = "turn";
    turn.id = "turn-" + item.id;

    const uRow = document.createElement("div");
    uRow.className = "user-row";
    uRow.innerHTML = `<div class="user-bubble">${esc(item.prompt)}</div>`;
    turn.appendChild(uRow);

    const aRow = document.createElement("div");
    aRow.className = "assistant-row";
    const srcLow = (item.source || "").toLowerCase();
    const srcCls = srcLow.includes("meeting") ? "badge meeting" : "badge";
    const acts = (item.actions || []).map(a => `<span class="act-chip">${esc(a)}</span>`).join("");

    aRow.innerHTML = `
      <div class="assistant-avatar"></div>
      <div class="assistant-body">
        <div class="meta">
          <div class="meta-left">
            <span class="badge provider">${esc(item.provider)}</span>
            <span class="${srcCls}">${esc(item.source)}</span>
            <span>${esc(item.timestamp)}</span>
          </div>
          <button class="del-btn" data-id="${esc(item.id)}" title="Delete turn">Delete</button>
        </div>
        ${acts ? `<div class="actions-row">${acts}</div>` : ""}
        <div class="reply-text">${esc(item.reply)}</div>
      </div>
    `;
    aRow.querySelector(".del-btn").addEventListener("click", () => bridge && bridge.on_delete_entry(item.id));

    if (item.screenshot_b64) {
      const tw = document.createElement("div");
      tw.className = "thumb-wrap";
      const img = document.createElement("img");
      img.src = "data:image/jpeg;base64," + item.screenshot_b64;
      tw.appendChild(img);
      tw.addEventListener("click", () => {
        document.getElementById("lightboxImg").src = img.src;
        document.getElementById("lightbox").style.display = "flex";
      });
      aRow.querySelector(".assistant-body").appendChild(tw);
    }

    turn.appendChild(aRow);
    col.appendChild(turn);
  }
  const tl = document.getElementById("timeline");
  tl.scrollTop = tl.scrollHeight;
}

function switchTab(tab) {
  const isChat = tab === "chat";
  document.getElementById("tabChat").classList.toggle("active", isChat);
  document.getElementById("tabPlugins").classList.toggle("active", !isChat);
  document.getElementById("chatView").classList.toggle("hidden", !isChat);
  document.getElementById("pluginsView").classList.toggle("hidden", isChat);
}

function sendChat() {
  const inp = document.getElementById("chatInput");
  const val = inp.value.trim();
  if (!val || !bridge) return;
  inp.value = "";
  autoGrow(inp);
  setBusy(true, `Sending to ${agentName}…`);
  bridge.on_send_message(val);
}

document.getElementById("tabChat").addEventListener("click", () => switchTab("chat"));
document.getElementById("tabPlugins").addEventListener("click", () => switchTab("plugins"));
document.getElementById("lightbox").addEventListener("click", () => { document.getElementById("lightbox").style.display = "none"; });
document.getElementById("searchBox").addEventListener("input", () => render(allEntries));
document.getElementById("btnNewChat").addEventListener("click", () => { switchTab("chat"); bridge && bridge.on_new_chat(); });
document.getElementById("btnRefresh").addEventListener("click", () => bridge && bridge.on_refresh());
document.getElementById("btnClear").addEventListener("click", () => bridge && bridge.on_clear());
document.getElementById("btnClose").addEventListener("click", () => bridge && bridge.on_close());
document.getElementById("btnBrowserPane").addEventListener("click", () => bridge && bridge.on_toggle_browser_pane());
document.getElementById("btnChatDictate").addEventListener("click", () => bridge && bridge.on_toggle_chat_dictation());
document.getElementById("btnSend").addEventListener("click", sendChat);

document.getElementById("btnAddPlugin").addEventListener("click", () => {
  const name = document.getElementById("plName").value.trim();
  if (!name || !bridge) return;
  bridge.on_add_plugin(JSON.stringify({
    name,
    description: document.getElementById("plDesc").value.trim(),
    instructions: document.getElementById("plInstr").value.trim(),
    command: document.getElementById("plCmd").value.trim()
  }));
  document.getElementById("plName").value = "";
  document.getElementById("plDesc").value = "";
  document.getElementById("plInstr").value = "";
  document.getElementById("plCmd").value = "";
});

const chatInput = document.getElementById("chatInput");
chatInput.addEventListener("input", () => autoGrow(chatInput));
chatInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    sendChat();
  }
});

let dragging = false, lx = 0, ly = 0;
for (const handleId of ["dragHeader", "dragSidebar"]) {
  document.getElementById(handleId).addEventListener("mousedown", (e) => {
    if (e.target.closest("button") || e.target.closest("input")) return;
    dragging = true; lx = e.screenX; ly = e.screenY;
  });
}
window.addEventListener("mousemove", (e) => {
  if (!dragging || !bridge) return;
  const dx = e.screenX - lx, dy = e.screenY - ly;
  lx = e.screenX; ly = e.screenY;
  if (dx || dy) bridge.on_drag(dx, dy);
});
window.addEventListener("mouseup", () => { dragging = false; });

new QWebChannel(qt.webChannelTransport, (channel) => {
  bridge = channel.objects.dashBridge;
  bridge.on_ready();
});
</script>
</body>
</html>
"""
