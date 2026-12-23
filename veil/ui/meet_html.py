"""Sleek translucent dark-glass Meet & Mock Interview Copilot HTML/CSS/JS UI."""

MEET_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<style>
  :root {
    --bg: rgba(9, 13, 22, 0.78);
    --card: rgba(255, 255, 255, 0.055);
    --border: rgba(255, 255, 255, 0.14);
    --text: #F8FAFC;
    --muted: #94A3B8;
    --cyan: #38BDF8;
    --indigo: #818CF8;
    --emerald: #34D399;
  }

  * { box-sizing: border-box; -webkit-font-smoothing: antialiased; }

  html, body {
    margin: 0;
    padding: 0;
    width: 100%;
    height: 100%;
    background: transparent;
    color: var(--text);
    font-family: "Segoe UI Variable", "Segoe UI", -apple-system, sans-serif;
    overflow: hidden;
  }

  .shell {
    width: 100%;
    height: 100%;
    border-radius: 20px;
    background: linear-gradient(180deg, rgba(14, 19, 32, 0.80) 0%, rgba(7, 10, 18, 0.86) 100%);
    border: 1px solid rgba(129, 140, 248, 0.30);
    box-shadow:
      0 20px 48px rgba(0, 0, 0, 0.52),
      inset 0 1px 0 rgba(255, 255, 255, 0.18);
    display: flex;
    flex-direction: column;
    overflow: hidden;
  }

  .header {
    padding: 11px 14px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    border-bottom: 1px solid rgba(255, 255, 255, 0.09);
    cursor: grab;
  }
  .header:active { cursor: grabbing; }

  .brand {
    display: flex;
    align-items: center;
    gap: 8px;
    min-width: 0;
  }
  .orb-dot {
    width: 11px;
    height: 11px;
    border-radius: 50%;
    background: conic-gradient(from 0deg, #38BDF8, #818CF8, #F472B6, #38BDF8);
    box-shadow: 0 0 10px rgba(129, 140, 248, 0.8);
    flex-shrink: 0;
  }
  .title {
    font-size: 12.5px;
    font-weight: 600;
    color: #E2E8F0;
    white-space: nowrap;
  }
  .status-badge {
    font-size: 10.5px;
    font-weight: 600;
    padding: 2px 8px;
    border-radius: 999px;
    background: rgba(129, 140, 248, 0.22);
    border: 1px solid rgba(129, 140, 248, 0.45);
    color: #C7D2FE;
    white-space: nowrap;
  }
  .status-badge.busy {
    background: rgba(56, 189, 248, 0.22);
    border-color: rgba(56, 189, 248, 0.55);
    color: #BAE6FD;
  }

  .actions {
    display: flex;
    align-items: center;
    gap: 5px;
  }
  .icon-btn {
    width: 24px;
    height: 24px;
    border-radius: 50%;
    border: 1px solid rgba(255, 255, 255, 0.14);
    background: rgba(255, 255, 255, 0.06);
    color: #CBD5E1;
    cursor: pointer;
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 13px;
    transition: all 140ms ease;
  }
  .icon-btn:hover { background: rgba(255, 255, 255, 0.16); color: #fff; }
  .icon-btn.quit:hover { background: rgba(239, 68, 68, 0.35); border-color: rgba(248, 113, 113, 0.65); color: #FECACA; }

  .heard-box {
    margin: 10px 14px 0;
    padding: 8px 11px;
    border-radius: 12px;
    background: rgba(99, 102, 241, 0.13);
    border: 1px solid rgba(129, 140, 248, 0.28);
    font-size: 12px;
    line-height: 1.38;
    color: #E0E7FF;
  }
  .heard-top {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    margin-bottom: 5px;
  }
  .heard-label {
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 0.07em;
    text-transform: uppercase;
    color: #A5B4FC;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .device-sel {
    max-width: 175px;
    height: 22px;
    border-radius: 7px;
    border: 1px solid rgba(255, 255, 255, 0.16);
    background: rgba(15, 23, 42, 0.88);
    color: #E2E8F0;
    font-size: 10.5px;
    padding: 0 6px;
    outline: none;
  }
  .device-sel option { background: #0F172A; color: #F8FAFC; }
  .rms-wrap {
    width: 100%;
    height: 4px;
    border-radius: 999px;
    background: rgba(255, 255, 255, 0.10);
    overflow: hidden;
    margin-bottom: 6px;
  }
  .rms-fill {
    width: 0%;
    height: 100%;
    border-radius: 999px;
    background: linear-gradient(90deg, #38BDF8, #34D399);
    transition: width 80ms linear;
  }
  .stt-banner {
    display: none;
    margin: 8px 14px 0;
    padding: 7px 10px;
    border-radius: 10px;
    background: rgba(245, 158, 11, 0.16);
    border: 1px solid rgba(245, 158, 11, 0.42);
    color: #FDE68A;
    font-size: 11.5px;
    line-height: 1.38;
  }

  .body {
    flex: 1;
    overflow-y: auto;
    padding: 12px 15px;
    display: flex;
    flex-direction: column;
    gap: 10px;
    user-select: text;
  }
  .body::-webkit-scrollbar { width: 4px; }
  .body::-webkit-scrollbar-thumb { background: rgba(255, 255, 255, 0.18); border-radius: 4px; }

  .placeholder {
    color: var(--muted);
    font-size: 12.5px;
    line-height: 1.5;
    padding: 12px 4px;
  }

  .answer-card {
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 11px 13px;
    font-size: 13px;
    line-height: 1.48;
    color: #E2E8F0;
  }
  .answer-card h3 {
    margin: 8px 0 4px;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    color: #7DD3FC;
  }
  .answer-card h3:first-child { margin-top: 0; }
  .answer-card ul {
    margin: 4px 0 6px 18px;
    padding: 0;
  }
  .answer-card li {
    margin-bottom: 4px;
  }
  .answer-card p {
    margin: 3px 0 6px;
  }
  .answer-card code {
    font-family: Consolas, monospace;
    font-size: 12px;
    background: rgba(56, 189, 248, 0.14);
    border-radius: 5px;
    padding: 1px 5px;
    color: #BAE6FD;
  }
  .answer-card pre {
    background: rgba(2, 6, 14, 0.72);
    border: 1px solid rgba(255, 255, 255, 0.12);
    border-radius: 9px;
    padding: 8px 10px;
    overflow-x: auto;
    font-family: Consolas, monospace;
    font-size: 11.5px;
    color: #E2E8F0;
    margin: 6px 0;
  }

  .footer {
    padding: 9px 12px 11px;
    border-top: 1px solid rgba(255, 255, 255, 0.08);
    display: flex;
    align-items: center;
    gap: 6px;
  }
  .input-wrap {
    flex: 1;
    display: flex;
    align-items: center;
    gap: 6px;
    background: rgba(255, 255, 255, 0.06);
    border: 1px solid rgba(255, 255, 255, 0.13);
    border-radius: 12px;
    padding: 2px 5px 2px 10px;
  }
  .input-wrap input {
    flex: 1;
    border: none;
    outline: none;
    background: transparent;
    color: #F8FAFC;
    font-family: inherit;
    font-size: 12.5px;
    height: 26px;
  }
  .input-wrap input::placeholder { color: #64748B; }
  .send-btn {
    width: 24px;
    height: 24px;
    border-radius: 50%;
    border: none;
    background: #F8FAFC;
    color: #0B1020;
    font-weight: 700;
    cursor: pointer;
    display: flex;
    align-items: center;
    justify-content: center;
  }
</style>
</head>
<body>
<div class="shell">
  <div class="header" id="dragHeader">
    <div class="brand">
      <div class="orb-dot"></div>
      <span class="title" id="winTitle">Veil · Meet Copilot</span>
      <span class="status-badge" id="statusBadge">Listening Audio</span>
    </div>
    <div class="actions">
      <button class="icon-btn" id="btnDisplay" title="Toggle Display Access (Hybrid / Off)" style="width:auto;padding:0 8px;font-size:11px;font-weight:600;">Display ON</button>
      <button class="icon-btn" id="btnClear" title="Clear answer">⌫</button>
      <button class="icon-btn" id="btnHide" title="Hide Meet window">−</button>
      <button class="icon-btn quit" id="btnQuit" title="Terminate Veil completely">×</button>
    </div>
  </div>

  <div class="stt-banner" id="sttBanner"></div>

  <div class="heard-box">
    <div class="heard-top">
      <div class="heard-label" id="heardDeviceLabel">Listening to: Auto</div>
      <select class="device-sel" id="meetDeviceSel" title="Select WASAPI loopback output device">
        <option value="auto">Auto (Default Output)</option>
      </select>
    </div>
    <div class="rms-wrap"><div class="rms-fill" id="rmsFill"></div></div>
    <div id="heardText">Waiting for speech on speakers/headset…</div>
  </div>

  <div class="body" id="answerArea">
    <div class="placeholder">
      Meet Mode is active. When a speaker asks a question in a meeting or mock interview, a fast, structured answer with explanation appears here automatically.
    </div>
  </div>

  <div class="footer">
    <div class="input-wrap">
      <input id="askInput" type="text" placeholder="Ask a fast follow-up in Meet Mode…" />
      <button class="send-btn" id="btnSend" title="Send">↑</button>
    </div>
  </div>
</div>

<script src="qrc:///qtwebchannel/qwebchannel.js"></script>
<script>
let bridge = null;

function esc(s) {
  return String(s || "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

function formatStructuredMarkdown(raw) {
  let html = esc(raw || "");
  // Fenced code blocks
  html = html.replace(/```[a-zA-Z0-9_-]*\n?([\s\S]*?)```/g, (_, code) => `<pre>${code.trim()}</pre>`);
  // Headings like **Answer:**, **Explanation:**, **Key Tip:**
  html = html.replace(/\*\*([^*]+:)\*\*/g, (_, h) => `<h3>${h.replace(/:$/, "")}</h3>`);
  html = html.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  html = html.replace(/`([^`]+)`/g, "<code>$1</code>");

  const lines = html.split(/\r?\n/);
  let out = [];
  let inList = false;
  for (const line of lines) {
    const trimmed = line.trim();
    if (!trimmed) {
      if (inList) { out.push("</ul>"); inList = false; }
      continue;
    }
    const bullet = trimmed.match(/^[-*•]\s+(.*)$/);
    if (bullet) {
      if (!inList) { out.push("<ul>"); inList = true; }
      out.push(`<li>${bullet[1]}</li>`);
    } else {
      if (inList) { out.push("</ul>"); inList = false; }
      if (trimmed.startsWith("<h3>") || trimmed.startsWith("<pre>")) {
        out.push(trimmed);
      } else {
        out.push(`<p>${trimmed}</p>`);
      }
    }
  }
  if (inList) out.push("</ul>");
  return out.join("\n");
}

function setAgentName(name) {
  const who = (name || "Veil").trim() || "Veil";
  document.getElementById("winTitle").textContent = `${who} · Meet Copilot`;
}

function setHeard(text) {
  document.getElementById("heardText").textContent = (text || "").trim() || "Waiting for speech on speakers/headset…";
}

function setAudioDevices(devices, selected) {
  const sel = document.getElementById("meetDeviceSel");
  if (!sel) return;
  const list = Array.isArray(devices) ? devices : [];
  sel.innerHTML = `<option value="auto">Auto (Default Output)</option>` + list.map(d => {
    const name = String(d.name || "");
    const label = d.is_default ? `${name} ★` : name;
    return `<option value="${esc(name)}">${esc(label)}</option>`;
  }).join("");
  const want = selected || "auto";
  if ([...sel.options].some(o => o.value === want)) sel.value = want;
}

function setAudioLevel(level, deviceName) {
  const fill = document.getElementById("rmsFill");
  if (fill) {
    const pct = Math.max(0, Math.min(100, Math.round((Number(level) || 0) * 100)));
    fill.style.width = `${pct}%`;
  }
  if (deviceName) {
    const lbl = document.getElementById("heardDeviceLabel");
    if (lbl) lbl.textContent = `Listening to: ${deviceName}`;
  }
}

function setSttNotice(text) {
  const el = document.getElementById("sttBanner");
  if (!el) return;
  const clean = (text || "").trim();
  if (clean) {
    el.textContent = clean;
    el.style.display = "block";
  } else {
    el.textContent = "";
    el.style.display = "none";
  }
}

function setStatus(text, busy) {
  const b = document.getElementById("statusBadge");
  b.textContent = text || (busy ? "Answering…" : "Listening Audio");
  b.classList.toggle("busy", !!busy);
}

function setAnswer(question, answer) {
  if (question) setHeard(question);
  const area = document.getElementById("answerArea");
  const clean = (answer || "").trim();
  if (!clean) {
    area.innerHTML = `<div class="placeholder">Meet Mode is active. Listening for the next question…</div>`;
    return;
  }
  area.innerHTML = `<div class="answer-card">${formatStructuredMarkdown(clean)}</div>`;
  area.scrollTop = 0;
}

function submitAsk() {
  const inp = document.getElementById("askInput");
  const val = inp.value.trim();
  if (!val || !bridge) return;
  inp.value = "";
  bridge.on_ask(val);
}

document.getElementById("btnSend").addEventListener("click", submitAsk);
document.getElementById("askInput").addEventListener("keydown", (e) => {
  if (e.key === "Enter") submitAsk();
});
function setDisplayAccess(enabled) {
  const b = document.getElementById("btnDisplay");
  if (!b) return;
  b.textContent = enabled ? "Display ON" : "Display OFF";
  b.style.background = enabled ? "rgba(34,197,94,0.22)" : "rgba(239,68,68,0.28)";
  b.style.color = enabled ? "#86EFAC" : "#FCA5A5";
}

document.getElementById("meetDeviceSel")?.addEventListener("change", (e) => {
  if (bridge && bridge.on_select_device) bridge.on_select_device(e.target.value || "auto");
});
document.getElementById("btnDisplay").addEventListener("click", () => bridge && bridge.on_toggle_display());
document.getElementById("btnClear").addEventListener("click", () => setAnswer("", ""));
document.getElementById("btnHide").addEventListener("click", () => bridge && bridge.on_hide());
document.getElementById("btnQuit").addEventListener("click", () => bridge && bridge.on_quit());

let dragging = false, lx = 0, ly = 0;
document.getElementById("dragHeader").addEventListener("mousedown", (e) => {
  if (e.target.closest("button")) return;
  dragging = true;
  lx = e.screenX;
  ly = e.screenY;
});
window.addEventListener("mousemove", (e) => {
  if (!dragging || !bridge) return;
  const dx = e.screenX - lx;
  const dy = e.screenY - ly;
  lx = e.screenX;
  ly = e.screenY;
  if (dx || dy) bridge.on_drag(dx, dy);
});
window.addEventListener("mouseup", () => { dragging = false; });

new QWebChannel(qt.webChannelTransport, (channel) => {
  bridge = channel.objects.meetBridge;
  bridge.on_ready();
});
</script>
</body>
</html>
"""
