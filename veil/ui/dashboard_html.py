"""Antigravity-matched Veil Workspace UI (Onyx Dark & Crisp Light themes, 5-stage turns, Turn Dot Rail, Copy All, full Markdown)."""

DASHBOARD_HTML = r"""<!DOCTYPE html>
<html lang="en" data-style="obsidian">
<head>
<meta charset="utf-8" />
<style>
  * { box-sizing: border-box; cursor: default !important; }
  :root, :root[data-style="obsidian"], :root[data-style="midnight"], :root[data-style="contrast"] {
    --shell: #0E0F12;
    --surface: #070708;
    --card: #111318;
    --card-hover: #181B22;
    --composer: #121419;
    --user-bubble: #181B22;
    --line: rgba(255, 255, 255, 0.08);
    --line-strong: rgba(255, 255, 255, 0.14);
    --text: #F4F5F7;
    --text-2: #C7CBD4;
    --muted: #7C8290;
    --pill-bg: rgba(255, 255, 255, 0.055);
    --pill-hover: rgba(255, 255, 255, 0.10);
    --active-nav: rgba(255, 255, 255, 0.085);
    --accent: #FFFFFF;
    --accent-ink: #0A0A0C;
    --blue: #3B82F6;
    --green: #34D399;
    --red: #F87171;
    --code-bg: #111319;
    --inline-code-bg: rgba(255, 255, 255, 0.08);
    --think-bg: rgba(255, 255, 255, 0.025);
    --shadow: 0 12px 32px rgba(0, 0, 0, 0.48);
  }
  :root[data-style="paper"] {
    --shell: #F5F6F8;
    --surface: #FFFFFF;
    --card: #F8F9FB;
    --card-hover: #EEF0F4;
    --composer: #FFFFFF;
    --user-bubble: #F1F3F5;
    --line: rgba(15, 23, 42, 0.08);
    --line-strong: rgba(15, 23, 42, 0.14);
    --text: #0A0A0C;
    --text-2: #2D3340;
    --muted: #667085;
    --pill-bg: rgba(15, 23, 42, 0.045);
    --pill-hover: rgba(15, 23, 42, 0.085);
    --active-nav: #E8EAED;
    --accent: #0A0A0C;
    --accent-ink: #FFFFFF;
    --blue: #2563EB;
    --green: #059669;
    --red: #DC2626;
    --code-bg: #F6F7F9;
    --inline-code-bg: rgba(15, 23, 42, 0.06);
    --think-bg: rgba(15, 23, 42, 0.025);
    --shadow: 0 8px 26px rgba(15, 23, 42, 0.08);
  }

  * { box-sizing: border-box; -webkit-font-smoothing: antialiased; }
  html, body {
    margin: 0; padding: 0; width: 100%; height: 100%;
    background: var(--shell); color: var(--text);
    font-family: "Google Sans", "Inter", "Segoe UI Variable", "Segoe UI", system-ui, sans-serif;
    font-size: 14px; overflow: hidden;
  }

  .app-frame {
    width: 100%; height: 100%;
    display: flex; flex-direction: column;
    background: var(--shell);
    overflow: hidden;
  }

  /* ── Top Title Bar (continuous matte with sidebar) ───────────────────── */
  .topbar {
    height: 40px; flex-shrink: 0;
    display: flex; align-items: center; justify-content: space-between;
    padding: 0 10px 0 12px;
    background: var(--shell);
    user-select: none;
  }
  .tb-left {
    display: flex; align-items: center; gap: 4px;
    width: 232px; flex-shrink: 0;
  }
  .brand-btn {
    display: inline-flex; align-items: center; gap: 5px;
    height: 28px; padding: 0 6px; border-radius: 7px;
    border: none; background: transparent; color: var(--text);
    cursor: pointer; font-weight: 600; font-size: 13px;
  }
  .brand-btn:hover { background: var(--pill-hover); }
  .tb-icon {
    width: 28px; height: 28px; border-radius: 7px;
    border: none; background: transparent; color: var(--muted);
    display: inline-flex; align-items: center; justify-content: center;
    cursor: pointer; font-size: 14px; transition: background 120ms, color 120ms;
  }
  .tb-icon:hover { background: var(--pill-hover); color: var(--text); }
  .tb-icon.active { color: var(--text); background: var(--active-nav); }

  .tb-center {
    flex: 1; min-width: 0;
    display: flex; align-items: center; gap: 6px;
    padding: 0 12px; font-size: 13px; color: var(--muted);
  }
  .tb-ws-crumb { color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 180px; }
  .tb-title-crumb {
    color: var(--text); font-weight: 500;
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
    cursor: pointer; padding: 2px 6px; border-radius: 6px;
  }
  .tb-title-crumb:hover { background: var(--pill-hover); }
  .busy-dot {
    width: 7px; height: 7px; border-radius: 50%;
    background: var(--blue); display: none; flex-shrink: 0;
    box-shadow: 0 0 8px rgba(59, 130, 246, 0.8);
  }
  .busy-dot.on { display: inline-block; }

  .tb-right {
    display: flex; align-items: center; gap: 4px; flex-shrink: 0;
  }
  .tb-pill-btn {
    height: 26px; padding: 0 9px; border-radius: 7px;
    border: 1px solid var(--line); background: var(--pill-bg);
    color: var(--text-2); font-family: inherit; font-size: 11.5px; font-weight: 500;
    display: inline-flex; align-items: center; gap: 5px;
    cursor: pointer; transition: background 120ms, color 120ms, border-color 120ms;
  }
  .tb-pill-btn:hover { background: var(--pill-hover); color: var(--text); border-color: var(--line-strong); }
  .tb-pill-btn.copied { color: var(--green); border-color: rgba(52, 211, 153, 0.45); }
  .stealth-badge {
    height: 24px; padding: 0 8px; border-radius: 999px;
    border: 1px solid var(--line); background: var(--pill-bg);
    color: var(--muted); font-size: 11px; font-weight: 500;
    display: inline-flex; align-items: center; gap: 5px;
  }
  .stealth-badge .s-dot {
    width: 6px; height: 6px; border-radius: 50%; background: var(--muted);
  }
  .stealth-badge.on { color: var(--text-2); }
  .stealth-badge.on .s-dot { background: var(--green); }

  .win-btn {
    width: 30px; height: 28px; border-radius: 7px;
    border: none; background: transparent; color: var(--muted);
    display: inline-flex; align-items: center; justify-content: center;
    cursor: pointer; font-size: 12px;
  }
  .win-btn:hover { background: var(--pill-hover); color: var(--text); }
  .win-btn.close:hover { background: rgba(239, 68, 68, 0.2); color: var(--red); }

  /* ── Workspace Shell ─────────────────────────────────────────────────── */
  .workspace {
    flex: 1; min-height: 0;
    display: flex; background: var(--shell);
    padding: 0 8px 8px 0;
  }

  /* ── Left Sidebar (Collapsible, ~244px) ──────────────────────────────── */
  .sidebar {
    width: 244px; flex-shrink: 0;
    display: flex; flex-direction: column;
    padding: 2px 10px 6px 10px;
    background: var(--shell);
    user-select: none;
    transition: width 160ms ease, padding 160ms ease, opacity 140ms ease;
  }
  .workspace.sidebar-collapsed .sidebar {
    width: 0; padding: 0; overflow: hidden; opacity: 0;
  }

  .new-chat-btn {
    width: 100%; height: 34px; padding: 0 11px;
    border-radius: 10px;
    border: 1px solid var(--line-strong);
    background: transparent; color: var(--text);
    font-family: inherit; font-size: 13px; font-weight: 500;
    display: flex; align-items: center; gap: 8px;
    cursor: pointer; margin-bottom: 6px;
    transition: background 120ms ease;
  }
  .new-chat-btn:hover { background: var(--pill-hover); }

  .side-nav { display: flex; flex-direction: column; gap: 2px; margin-bottom: 10px; }
  .side-item {
    width: 100%; height: 32px; padding: 0 10px;
    border-radius: 8px; border: none; background: transparent;
    color: var(--text-2); font-family: inherit; font-size: 13px; font-weight: 450;
    display: flex; align-items: center; justify-content: space-between;
    cursor: pointer; text-align: left;
    transition: background 120ms, color 120ms;
  }
  .side-item:hover { background: var(--pill-bg); color: var(--text); }
  .side-item.active { background: var(--active-nav); color: var(--text); font-weight: 500; }
  .side-item-l { display: flex; align-items: center; gap: 9px; min-width: 0; }
  .side-badge {
    font-size: 11px; color: var(--muted); padding: 1px 6px;
    border-radius: 999px; background: var(--pill-bg);
  }

  .search-wrap { display: none; margin-bottom: 8px; }
  .search-wrap.open { display: block; }
  .search-input {
    width: 100%; height: 30px; padding: 0 10px;
    border-radius: 8px; border: 1px solid var(--line-strong);
    background: var(--card); color: var(--text);
    font-family: inherit; font-size: 12.5px; outline: none;
  }
  .search-input:focus { border-color: var(--blue); }

  .sec-hdr {
    display: flex; align-items: center; justify-content: space-between;
    padding: 8px 10px 4px;
    font-size: 11px; font-weight: 500; color: var(--muted);
  }
  .clear-link {
    border: none; background: transparent; color: var(--muted);
    font-size: 11px; cursor: pointer; padding: 1px 4px; border-radius: 4px;
  }
  .clear-link:hover { color: var(--text); background: var(--pill-hover); }

  .thread-scroll {
    flex: 1; min-height: 0; overflow-y: auto;
    display: flex; flex-direction: column; gap: 1px;
    padding-right: 2px;
  }
  .thread-row {
    position: relative;
    display: flex; align-items: center; justify-content: space-between; gap: 6px;
    height: 32px; padding: 0 10px; border-radius: 8px;
    cursor: pointer; color: var(--text-2); font-size: 13px;
    transition: background 110ms, color 110ms;
  }
  .thread-row:hover { background: var(--pill-bg); color: var(--text); }
  .thread-row.active { background: var(--active-nav); color: var(--text); font-weight: 500; }
  .thread-title {
    flex: 1; min-width: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  }
  .thread-age { font-size: 11.5px; color: var(--muted); flex-shrink: 0; }
  .thread-actions {
    display: none; align-items: center; gap: 2px; flex-shrink: 0;
  }
  .thread-row:hover .thread-age { display: none; }
  .thread-row:hover .thread-actions { display: flex; }
  .ta-btn {
    width: 22px; height: 22px; border-radius: 5px;
    border: none; background: transparent; color: var(--muted);
    cursor: pointer; font-size: 11px;
    display: inline-flex; align-items: center; justify-content: center;
  }
  .ta-btn:hover { background: var(--pill-hover); color: var(--text); }
  .ta-btn.del:hover { color: var(--red); }

  .side-footer {
    padding-top: 8px; margin-top: 4px;
    border-top: 1px solid var(--line);
    display: flex; flex-direction: column; gap: 2px;
  }

  /* ── Center Elevated Rounded Surface Card ────────────────────────────── */
  .main-card {
    flex: 1; min-width: 0; min-height: 0;
    background: var(--surface);
    border: 1px solid var(--line);
    border-radius: 14px;
    display: flex; flex-direction: column;
    overflow: hidden;
    position: relative;
  }

  .view-panel { display: none; flex: 1; min-height: 0; flex-direction: column; }
  .view-panel.active { display: flex; }

  /* ── Chat Stage + Left-Edge Turn Dot Rail ────────────────────────────── */
  .chat-stage {
    position: relative;
    flex: 1; min-height: 0;
    display: flex;
  }
  .turn-dot-rail {
    position: absolute;
    left: 10px; top: 50%; transform: translateY(-50%);
    z-index: 10;
    display: none;
    flex-direction: column; align-items: center; gap: 7px;
    padding: 8px 4px;
    max-height: 70%; overflow-y: auto;
  }
  .turn-dot-rail.visible { display: flex; }
  .turn-dot-rail::-webkit-scrollbar { width: 0; height: 0; }
  .turn-dot {
    width: 6px; height: 6px; border-radius: 50%;
    border: none; padding: 0; cursor: pointer;
    background: var(--muted); opacity: 0.35;
    transition: transform 140ms ease, opacity 140ms ease, background 140ms ease;
    flex-shrink: 0;
  }
  .turn-dot:hover { opacity: 0.8; transform: scale(1.35); }
  .turn-dot.active {
    background: var(--text); opacity: 0.95; transform: scale(1.35);
  }

  /* ── Chat Scroll & Messages (ZERO truncation / clipping on body) ─────── */
  .chat-scroll {
    flex: 1; min-height: 0; overflow-y: auto;
    padding: 24px 28px 16px 32px;
    display: flex; flex-direction: column;
  }
  .chat-container {
    width: 100%; max-width: 760px; margin: 0 auto;
    display: flex; flex-direction: column; gap: 20px;
    flex: 1;
  }

  .empty-state {
    flex: 1; display: flex; flex-direction: column;
    align-items: center; justify-content: center;
    gap: 16px; text-align: center; padding: 40px 16px 64px;
    user-select: none;
  }
  .empty-logo { width: 54px; height: 54px; opacity: 0.24; color: var(--text); }
  .empty-greeting {
    font-size: 22px; font-weight: 500; letter-spacing: -0.02em;
    color: var(--text); margin: 0;
  }

  .msg-row { display: flex; flex-direction: column; width: 100%; }
  .msg-row.user { align-items: flex-end; }
  .msg-row.assistant { align-items: flex-start; }

  .user-bubble {
    max-width: 82%;
    padding: 10px 15px;
    border-radius: 16px;
    background: var(--user-bubble);
    border: 1px solid var(--line);
    color: var(--text);
    font-size: 14px; line-height: 1.55;
    white-space: pre-wrap; word-break: break-word;
    user-select: text;
  }

  /* Unified 5-Stage Assistant Turn Container */
  .asst-wrap {
    width: 100%;
    display: flex; flex-direction: column; gap: 8px;
    user-select: text;
  }

  /* ── Stage A: Live Thinking Accordion ────────────────────────────────── */
  .think-acc {
    display: flex; flex-direction: column; gap: 4px;
  }
  .think-hdr {
    align-self: flex-start;
    display: inline-flex; align-items: center; gap: 6px;
    border: none; background: transparent;
    color: var(--muted); font-family: inherit; font-size: 12.5px; font-weight: 500;
    padding: 3px 6px 3px 2px; border-radius: 6px; cursor: pointer;
    user-select: none; transition: color 120ms, background 120ms;
  }
  .think-hdr:hover { color: var(--text); background: var(--pill-bg); }
  .think-chev {
    display: inline-block; width: 12px; font-size: 11px; text-align: center;
    transition: transform 140ms ease;
  }
  .think-pulse {
    width: 6px; height: 6px; border-radius: 50%;
    background: var(--blue);
    animation: thinkPulse 1.1s ease-in-out infinite;
  }
  @keyframes thinkPulse {
    0%, 100% { opacity: 0.35; transform: scale(0.85); }
    50% { opacity: 1; transform: scale(1.15); }
  }
  .think-body {
    margin-left: 8px;
    padding: 8px 12px;
    border-left: 2px solid var(--line-strong);
    border-radius: 0 8px 8px 0;
    background: var(--think-bg);
    color: var(--muted);
    font-size: 12.5px; line-height: 1.55;
    white-space: pre-wrap; word-break: break-word;
    max-height: 220px; overflow-y: auto;
    user-select: text;
  }

  /* ── Stage B: Live Tool / Action Steps Accordion ─────────────────────── */
  .steps-acc {
    border: 1px solid var(--line);
    border-radius: 10px;
    background: var(--card);
    overflow: hidden;
  }
  .steps-hdr {
    width: 100%; border: none; background: transparent;
    cursor: pointer; padding: 7px 11px;
    font-family: inherit; font-size: 12.5px; color: var(--muted);
    display: flex; align-items: center; gap: 7px; text-align: left;
    user-select: none; transition: color 120ms, background 120ms;
  }
  .steps-hdr:hover { color: var(--text); background: var(--pill-bg); }
  .steps-list {
    padding: 4px 10px 8px; border-top: 1px solid var(--line);
    display: flex; flex-direction: column; gap: 3px;
  }
  .step-wrap { display: flex; flex-direction: column; }
  .step-row {
    width: 100%; border: none; background: transparent;
    display: flex; align-items: center; justify-content: space-between; gap: 8px;
    padding: 4px 6px; border-radius: 6px;
    color: var(--text-2); font-family: inherit; font-size: 12px;
    cursor: pointer; text-align: left;
  }
  .step-row:hover { background: var(--pill-bg); color: var(--text); }
  .step-left {
    display: inline-flex; align-items: center; gap: 7px; min-width: 0;
  }
  .step-ico {
    width: 15px; text-align: center; color: var(--muted); flex-shrink: 0; font-size: 11.5px;
  }
  .step-lbl {
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  }
  .step-right {
    display: inline-flex; align-items: center; gap: 6px;
    flex-shrink: 0; font-size: 11px; color: var(--muted);
  }
  .step-spin {
    width: 10px; height: 10px; border-radius: 50%;
    border: 1.5px solid var(--line-strong); border-top-color: var(--blue);
    animation: stepSpin 0.75s linear infinite; display: inline-block;
  }
  @keyframes stepSpin { to { transform: rotate(360deg); } }
  .step-ok { color: var(--green); font-weight: 700; }
  .step-err { color: var(--red); font-weight: 700; }
  .step-detail {
    margin: 2px 6px 4px 24px;
    padding: 6px 9px; border-radius: 6px;
    background: var(--code-bg); border: 1px solid var(--line);
    color: var(--muted);
    font-family: "JetBrains Mono", "Cascadia Code", Consolas, monospace;
    font-size: 11.5px; line-height: 1.45;
    white-space: pre-wrap; word-break: break-word;
    max-height: 160px; overflow-y: auto;
  }

  /* ── Stage C: Single Live-Streaming Markdown Response ────────────────── */
  .asst-body {
    color: var(--text);
    font-size: 14px; line-height: 1.68;
    word-break: break-word;
    overflow: visible;
  }
  .asst-body p { margin: 0 0 10px; }
  .asst-body p:last-child { margin-bottom: 0; }
  .asst-body h1, .asst-body h2, .asst-body h3, .asst-body h4 {
    margin: 14px 0 6px; font-weight: 600; letter-spacing: -0.015em; color: var(--text);
  }
  .asst-body h1 { font-size: 18px; }
  .asst-body h2 { font-size: 16px; }
  .asst-body h3 { font-size: 14.5px; }
  .asst-body h4 { font-size: 13.5px; }
  .asst-body ul, .asst-body ol { margin: 4px 0 10px 20px; padding: 0; }
  .asst-body li { margin-bottom: 4px; }
  .asst-body blockquote {
    margin: 8px 0; padding: 4px 12px;
    border-left: 2.5px solid var(--line-strong);
    color: var(--text-2);
  }
  .asst-body hr {
    border: none; border-top: 1px solid var(--line); margin: 12px 0;
  }
  .asst-body a { color: var(--blue); text-decoration: none; }
  .asst-body a:hover { text-decoration: underline; }
  .asst-body code {
    font-family: "JetBrains Mono", "Cascadia Code", Consolas, monospace;
    font-size: 12.5px;
    background: var(--inline-code-bg);
    padding: 1.5px 5.5px; border-radius: 5px;
  }
  .asst-body table {
    width: 100%; border-collapse: collapse; margin: 10px 0;
    font-size: 13px; border: 1px solid var(--line); border-radius: 8px;
  }
  .asst-body th, .asst-body td {
    padding: 7px 10px; border: 1px solid var(--line); text-align: left;
  }
  .asst-body th {
    background: var(--card); font-weight: 600; color: var(--text);
  }
  .code-block {
    margin: 10px 0; border-radius: 10px;
    border: 1px solid var(--line);
    background: var(--code-bg); overflow: hidden;
  }
  .code-hdr {
    display: flex; align-items: center; justify-content: space-between;
    padding: 6px 12px; border-bottom: 1px solid var(--line);
    font-size: 11.5px; color: var(--muted);
  }
  .code-lang {
    font-family: "JetBrains Mono", "Cascadia Code", Consolas, monospace;
    font-size: 11px; text-transform: lowercase;
  }
  .code-copy {
    border: none; background: transparent; color: var(--muted);
    font-size: 11.5px; cursor: pointer; padding: 2px 7px; border-radius: 5px;
  }
  .code-copy:hover { background: var(--pill-hover); color: var(--text); }
  .code-copy.copied { color: var(--green); }
  .code-block pre {
    margin: 0; padding: 12px; overflow-x: auto;
    font-family: "JetBrains Mono", "Cascadia Code", Consolas, monospace;
    font-size: 12.5px; line-height: 1.55; color: var(--text);
  }
  .code-block pre code { background: transparent; padding: 0; }

  .turn-error {
    padding: 8px 11px; border-radius: 8px;
    border: 1px solid rgba(248, 113, 113, 0.35);
    background: rgba(248, 113, 113, 0.08);
    color: var(--red); font-size: 12.5px;
  }

  /* ── Stage D: File Changes Summary Bar ───────────────────────────────── */
  .files-bar {
    border: 1px solid var(--line);
    border-radius: 10px;
    background: var(--card);
    overflow: hidden;
  }
  .files-hdr {
    width: 100%; border: none; background: transparent;
    padding: 8px 12px; cursor: pointer;
    display: flex; align-items: center; justify-content: space-between; gap: 10px;
    font-family: inherit; font-size: 12.5px; color: var(--text-2);
    user-select: none;
  }
  .files-hdr:hover { background: var(--pill-bg); color: var(--text); }
  .files-meta { display: inline-flex; align-items: center; gap: 8px; font-weight: 500; }
  .fc-add { color: var(--green); font-family: "JetBrains Mono", Consolas, monospace; font-size: 12px; }
  .fc-del { color: var(--red); font-family: "JetBrains Mono", Consolas, monospace; font-size: 12px; }
  .files-review {
    display: inline-flex; align-items: center; gap: 4px;
    font-size: 12px; color: var(--muted); font-weight: 500;
  }
  .files-list {
    border-top: 1px solid var(--line);
    padding: 6px 10px 8px;
    display: flex; flex-direction: column; gap: 4px;
  }
  .file-row {
    display: flex; align-items: center; justify-content: space-between; gap: 10px;
    padding: 3px 4px; font-size: 12px;
  }
  .file-path {
    font-family: "JetBrains Mono", Consolas, monospace;
    color: var(--text-2); overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
  }
  .file-stat {
    display: inline-flex; align-items: center; gap: 6px; flex-shrink: 0;
  }
  .file-badge {
    font-size: 10.5px; font-weight: 600; padding: 1px 5px; border-radius: 4px;
    background: var(--pill-bg); color: var(--muted); text-transform: uppercase;
  }

  /* ── Stage E: Minimal Message Footer ─────────────────────────────────── */
  .asst-foot {
    display: flex; align-items: center; gap: 10px;
    font-size: 11.5px; color: var(--muted); padding-top: 2px;
    user-select: none;
  }
  .foot-btn {
    border: none; background: transparent; color: var(--muted);
    cursor: pointer; font-family: inherit; font-size: 12px;
    padding: 2px 6px; border-radius: 5px;
    display: inline-flex; align-items: center; gap: 4px;
  }
  .foot-btn:hover { background: var(--pill-hover); color: var(--text); }
  .foot-btn.copied { color: var(--green); }

  /* ── Bottom Composer Card (exact Antigravity rounded pill card) ──────── */
  .composer-wrap {
    padding: 6px 20px 18px;
    flex-shrink: 0;
  }
  .composer-inner {
    width: 100%; max-width: 720px; margin: 0 auto;
    position: relative;
  }
  .composer-box {
    border-radius: 18px;
    border: 1px solid var(--line-strong);
    background: var(--composer);
    box-shadow: var(--shadow);
    display: flex; flex-direction: column;
    overflow: visible;
  }
  .harness-strip {
    display: flex; align-items: center; gap: 10px; flex-wrap: wrap;
    padding: 8px 14px 7px;
    border-bottom: 1px solid var(--line);
    font-size: 12px; color: var(--muted);
    user-select: none;
  }
  .harness-btn {
    display: inline-flex; align-items: center; gap: 5px;
    border: none; background: transparent; color: var(--muted);
    font-family: inherit; font-size: 12px; cursor: pointer;
    padding: 2px 6px; border-radius: 6px;
  }
  .harness-btn:hover { background: var(--pill-hover); color: var(--text); }
  .disp-chip {
    margin-left: auto;
    display: inline-flex; align-items: center; gap: 5px;
    border: 1px solid var(--line); background: var(--pill-bg);
    color: var(--text-2); font-size: 11.5px; font-weight: 500;
    padding: 2px 9px; border-radius: 999px; cursor: pointer;
  }
  .disp-chip.off { border-color: rgba(248, 113, 113, 0.45); color: var(--red); }

  #chatInput {
    width: 100%; border: none; outline: none; resize: none;
    background: transparent; color: var(--text);
    font-family: inherit; font-size: 14px; line-height: 1.5;
    padding: 12px 15px 6px; min-height: 44px; max-height: 180px;
  }
  #chatInput::placeholder { color: var(--muted); }

  .composer-bar {
    display: flex; align-items: center; justify-content: space-between;
    padding: 6px 10px 9px 10px; gap: 8px;
  }
  .comp-left, .comp-right { display: flex; align-items: center; gap: 6px; }
  .plus-btn, .mic-circle {
    width: 30px; height: 30px; border-radius: 50%;
    border: none; background: transparent; color: var(--muted);
    display: inline-flex; align-items: center; justify-content: center;
    cursor: pointer; font-size: 14px; position: relative;
    transition: background 120ms, color 120ms;
  }
  .plus-btn:hover, .mic-circle:hover { background: var(--pill-hover); color: var(--text); }
  .mic-circle.active { color: var(--text); background: var(--active-nav); }
  .mic-dot {
    position: absolute; top: 3px; right: 3px;
    width: 6px; height: 6px; border-radius: 50%;
    background: var(--green); display: none;
  }
  .mic-circle.active .mic-dot { display: block; }

  .sel-pill {
    height: 28px; padding: 0 9px; border-radius: 8px;
    border: none; background: transparent; color: var(--text-2);
    font-family: inherit; font-size: 12.5px; font-weight: 500;
    display: inline-flex; align-items: center; gap: 5px; cursor: pointer;
  }
  .sel-pill:hover { background: var(--pill-hover); color: var(--text); }

  .send-circle {
    width: 32px; height: 32px; border-radius: 50%;
    border: none; background: var(--accent); color: var(--accent-ink);
    display: inline-flex; align-items: center; justify-content: center;
    cursor: pointer; font-size: 15px; font-weight: 700;
    transition: transform 110ms, opacity 120ms;
  }
  .send-circle:hover { opacity: 0.9; transform: scale(1.04); }

  /* ── Popovers (unique toggleDashPopover, zero togglePopover collision) ─ */
  .popover {
    display: none; position: absolute; bottom: calc(100% + 8px);
    min-width: 240px; max-width: 320px; z-index: 60;
    border-radius: 12px; border: 1px solid var(--line-strong);
    background: var(--card); box-shadow: var(--shadow);
    padding: 6px; flex-direction: column; gap: 2px;
  }
  .popover.open { display: flex; }
  .popover.left { left: 0; }
  .popover.right { right: 0; }
  .popover.effort-sub { left: 248px; min-width: 150px; }
  .pop-title {
    display: flex; align-items: center; justify-content: space-between;
    padding: 6px 8px; font-size: 11px; font-weight: 600; color: var(--muted);
    text-transform: uppercase; letter-spacing: 0.05em;
  }
  .popover-scroll { max-height: 260px; overflow-y: auto; display: flex; flex-direction: column; gap: 2px; }
  .pop-item {
    width: 100%; border: none; background: transparent; color: var(--text);
    font-family: inherit; font-size: 12.5px; padding: 7px 9px; border-radius: 8px;
    display: flex; align-items: center; justify-content: space-between; gap: 8px;
    cursor: pointer; text-align: left;
  }
  .pop-item:hover { background: var(--pill-hover); }
  .pop-meta { font-size: 11px; color: var(--muted); }

  /* ── Plugins & Personal Context Pages ────────────────────────────────── */
  .hub-page { flex: 1; overflow-y: auto; padding: 28px 32px; }
  .hub-inner { max-width: 820px; margin: 0 auto; display: flex; flex-direction: column; gap: 18px; }
  .hub-hdr { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
  .hub-hdr h1 { margin: 0; font-size: 20px; font-weight: 600; letter-spacing: -0.02em; }
  .seg-tabs {
    display: inline-flex; padding: 3px; border-radius: 10px;
    border: 1px solid var(--line); background: var(--card);
  }
  .seg-tab {
    border: none; background: transparent; color: var(--muted);
    font-family: inherit; font-size: 12.5px; font-weight: 500;
    padding: 5px 12px; border-radius: 7px; cursor: pointer;
  }
  .seg-tab.active { background: var(--active-nav); color: var(--text); }
  .hub-input {
    width: 100%; height: 36px; padding: 0 12px; border-radius: 10px;
    border: 1px solid var(--line-strong); background: var(--card); color: var(--text);
    font-family: inherit; font-size: 13px; outline: none;
  }
  .hub-input:focus { border-color: var(--blue); }
  .plug-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
  .plug-card {
    padding: 14px 16px; border-radius: 12px;
    border: 1px solid var(--line); background: var(--card);
    display: flex; align-items: center; justify-content: space-between; gap: 12px;
  }
  .btn {
    height: 32px; padding: 0 13px; border-radius: 9px;
    border: 1px solid var(--line-strong); background: var(--pill-bg);
    color: var(--text); font-family: inherit; font-size: 12.5px; font-weight: 500;
    cursor: pointer;
  }
  .btn:hover { background: var(--pill-hover); }
  .btn-primary { border-color: var(--accent); background: var(--accent); color: var(--accent-ink); }

  .ctx-card {
    padding: 18px 20px; border-radius: 14px;
    border: 1px solid var(--line); background: var(--card);
    display: flex; flex-direction: column; gap: 12px;
  }
  .ctx-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
  .ctx-label { font-size: 12px; color: var(--muted); margin-bottom: 4px; display: block; }
  .ctx-ta {
    width: 100%; min-height: 110px; padding: 10px 12px; border-radius: 10px;
    border: 1px solid var(--line-strong); background: var(--surface); color: var(--text);
    font-family: inherit; font-size: 13px; resize: vertical; outline: none;
  }

  ::-webkit-scrollbar { width: 6px; height: 6px; }
  ::-webkit-scrollbar-thumb { background: rgba(128, 134, 148, 0.28); border-radius: 999px; }
</style>
</head>
<body>
<div class="app-frame">
  <!-- ── Top Title Bar ──────────────────────────────────────────────────── -->
  <div class="topbar" id="dragHeader">
    <div class="tb-left">
      <button class="brand-btn" onclick="switchView('chat')" title="Workspace">
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" aria-hidden="true">
          <rect x="2" y="2" width="20" height="20" rx="6" fill="currentColor" fill-opacity="0.14" stroke="currentColor" stroke-width="1.6"/>
          <rect x="7.5" y="8" width="3" height="8" rx="1.5" fill="currentColor"/>
          <rect x="13.5" y="8" width="3" height="8" rx="1.5" fill="currentColor"/>
        </svg>
        <span id="brandTitle">Veil</span>
      </button>
      <button class="tb-icon" id="btnSidebarToggle" onclick="toggleSidebar()" title="Toggle Sidebar">◫</button>
      <button class="tb-icon" onclick="toggleSearchBar()" title="Search conversations (Ctrl+K)">🔍</button>
    </div>

    <div class="tb-center">
      <span class="tb-ws-crumb" id="topWsCrumb">This Computer</span>
      <span>/</span>
      <span class="tb-title-crumb" id="topTitleCrumb" onclick="renameActiveThread()" title="Click to rename conversation">New Conversation</span>
      <span class="busy-dot" id="busyDot"></span>
    </div>

    <div class="tb-right">
      <button class="tb-pill-btn" id="copyAllBtn" style="display:none;" onclick="copyAllConversation()" title="Copy entire conversation as clean Markdown">Copy All</button>
      <span class="stealth-badge on" id="stealthIndicator" title="Meeting Stealth (WDA_EXCLUDEFROMCAPTURE)"><span class="s-dot"></span><span id="stealthLabel">Stealth</span></span>
      <button class="tb-icon" id="styleBtn" onclick="dashBridge && dashBridge.on_cycle_style()" title="Switch Dark / Light theme">☾</button>
      <button class="tb-icon" id="browserBtn" onclick="dashBridge && dashBridge.on_toggle_browser_pane()" title="Toggle Right Side Panel / Stealth Browser (Ctrl+Shift+M)">▤</button>
      <button class="win-btn" onclick="dashBridge && dashBridge.on_minimize()" title="Minimize">─</button>
      <button class="win-btn" id="maxBtn" onclick="dashBridge && dashBridge.on_toggle_maximize()" title="Maximize">□</button>
      <button class="win-btn close" onclick="dashBridge && dashBridge.on_close()" title="Hide">✕</button>
    </div>
  </div>

  <!-- ── Workspace Body ─────────────────────────────────────────────────── -->
  <div class="workspace" id="workspaceRoot">
    <aside class="sidebar">
      <button class="new-chat-btn" onclick="startNewChat()">
        <span>+</span><span>New Conversation</span>
      </button>

      <div class="side-nav">
        <button class="side-item" id="navPlugins" onclick="switchView('plugins')">
          <span class="side-item-l"><span>⌘</span><span>Plugins</span></span>
          <span class="side-badge" id="plugCount">0</span>
        </button>
        <button class="side-item" id="navContext" onclick="switchView('context')">
          <span class="side-item-l"><span>🪪</span><span>Personal Context</span></span>
        </button>
      </div>

      <div class="search-wrap" id="searchWrap">
        <input class="search-input" id="searchInput" placeholder="Search conversations…" oninput="renderThreads()" />
      </div>

      <div class="sec-hdr">
        <span>Conversations</span>
        <button class="clear-link" onclick="dashBridge && dashBridge.on_clear()" title="Clear all conversations">Clear</button>
      </div>
      <div class="thread-scroll" id="threadList"></div>

      <div class="side-footer">
        <button class="side-item" onclick="dashBridge && dashBridge.on_open_settings()">
          <span class="side-item-l"><span>⚙</span><span>Settings</span></span>
        </button>
      </div>
    </aside>

    <!-- ── Center Rounded Surface Card ──────────────────────────────────── -->
    <main class="main-card">
      <!-- Chat View -->
      <section class="view-panel active" id="viewChat">
        <div class="chat-stage">
          <nav class="turn-dot-rail" id="turnDotRail" aria-label="Conversation turns"></nav>
          <div class="chat-scroll" id="chatScroll">
            <div class="chat-container" id="chatList"></div>
          </div>
        </div>

        <div class="composer-wrap">
          <div class="composer-inner">
            <!-- Model Popover -->
            <div class="popover left" id="modelPopover" onclick="event.stopPropagation()">
              <div class="pop-title">
                <span>Models &amp; CLIs</span>
                <button class="ta-btn" title="Refresh Models" onclick="dashBridge && dashBridge.on_refresh_models()">↻</button>
              </div>
              <div class="popover-scroll" id="modelList"></div>
            </div>
            <!-- Effort Sub-Popover -->
            <div class="popover effort-sub" id="effortPopover" onclick="event.stopPropagation()">
              <div class="pop-title"><span>Effort</span></div>
              <div id="effortList"></div>
            </div>
            <!-- Permission Popover -->
            <div class="popover right" id="permPopover" onclick="event.stopPropagation()">
              <div class="pop-title"><span>Permission Mode</span></div>
              <button class="pop-item" onclick="selectPermission('auto')"><span>🛡 Auto (Default)</span><span class="pop-meta">Native auto</span></button>
              <button class="pop-item" onclick="selectPermission('review')"><span>🔒 Review / Manual</span><span class="pop-meta">Ask first</span></button>
              <button class="pop-item" onclick="selectPermission('bypass')"><span>⚡ Bypass / Full</span><span class="pop-meta">No prompts</span></button>
            </div>
            <!-- Workspace Folder Popover -->
            <div class="popover left" id="wsPopover" onclick="event.stopPropagation()">
              <div class="pop-title">
                <span>Workspace Folder</span>
                <button class="ta-btn" onclick="pickWorkspaceFolder()">📂</button>
              </div>
              <div id="wsActivePath" style="font-size:11px;color:var(--muted);padding:2px 8px 6px;word-break:break-all;">Global / Any Folder</div>
              <button class="pop-item" onclick="pickWorkspaceFolder()"><span>📂 Browse Folder…</span><span class="pop-meta">Open</span></button>
              <div class="popover-scroll" id="wsRecentList"></div>
              <button class="pop-item" onclick="clearWorkspaceFolder()"><span>🌐 Global (No folder lock)</span></button>
            </div>

            <div class="composer-box">
              <div class="harness-strip">
                <span>🖥 This Computer</span>
                <button class="harness-btn" id="wsPickerBtn" onclick="toggleDashPopover('wsPopover', event)">
                  <span>📁</span><span id="wsLabel">No Workspace</span><span>▾</span>
                </button>
                <button class="disp-chip" id="screenShareBtn" onclick="dashBridge && dashBridge.on_cycle_exec_mode()" title="Hard Kill Switch: Toggle Display Access">👁 Display ON</button>
              </div>

              <textarea id="chatInput" rows="1" placeholder="Ask anything, @ to mention, / for actions"></textarea>

              <div class="composer-bar">
                <div class="comp-left">
                  <button class="plus-btn" title="Insert /" onclick="insertSlash()">+</button>
                  <button class="sel-pill" id="modelPickerBtn" onclick="toggleDashPopover('modelPopover', event)">
                    <span>✦</span>
                    <span id="modelLabel">Auto</span>
                    <span id="effortChip" style="color:var(--muted);">Low</span>
                    <span style="opacity:0.6;">▾</span>
                  </button>
                </div>
                <div class="comp-right">
                  <button class="sel-pill" id="permBtn" onclick="toggleDashPopover('permPopover', event)">
                    <span id="permLabel">🛡 Auto</span>
                    <span style="opacity:0.6;">▾</span>
                  </button>
                  <button class="mic-circle" id="dictateBtn" title="Mic ON/OFF" onclick="dashBridge && dashBridge.on_toggle_chat_dictation()">🎙<span class="mic-dot"></span></button>
                  <button class="mic-circle" id="soundBtn" title="Sound ON (Two-Way) / OFF (Subtitles Only)" onclick="dashBridge && dashBridge.on_toggle_sound()">🔊</button>
                  <button class="send-circle" id="sendBtn" onclick="onSendOrStop()" title="Send">↑</button>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      <!-- Plugins View -->
      <section class="view-panel" id="viewPlugins">
        <div class="hub-page">
          <div class="hub-inner">
            <div class="hub-hdr">
              <h1>Plugins</h1>
              <div class="seg-tabs">
                <button class="seg-tab active" id="segInstalled" onclick="setPlugTab('installed')">Installed</button>
                <button class="seg-tab" id="segInstallUrl" onclick="setPlugTab('install')">Install URL / GitHub</button>
              </div>
            </div>

            <div style="display:flex; gap:8px;">
              <input class="hub-input" id="githubPlugInput" placeholder="GitHub URL, owner/repo, npm package, or remote HTTP/SSE MCP URL…" />
              <button class="btn btn-primary" onclick="installUniversalPlugin()">Install</button>
            </div>
            <div id="plugStatus" style="font-size:12px; color:var(--muted);"></div>

            <div class="plug-grid" id="plugGrid"></div>
          </div>
        </div>
      </section>

      <!-- Personal Context View -->
      <section class="view-panel" id="viewContext">
        <div class="hub-page">
          <div class="hub-inner">
            <div class="hub-hdr">
              <h1>Personal Context</h1>
              <button class="btn btn-primary" onclick="savePersonalContext()">Save Profile</button>
            </div>
            <div class="ctx-card">
              <div class="ctx-grid">
                <div><label class="ctx-label">First Name</label><input class="hub-input" id="ctxFirst" /></div>
                <div><label class="ctx-label">Last Name</label><input class="hub-input" id="ctxLast" /></div>
                <div><label class="ctx-label">Email</label><input class="hub-input" id="ctxEmail" /></div>
                <div><label class="ctx-label">Phone</label><input class="hub-input" id="ctxPhone" /></div>
              </div>
              <div>
                <label class="ctx-label">About You (%APPDATA%\Veil\profile.md)</label>
                <textarea class="ctx-ta" id="ctxBio" placeholder="Role, preferences, tools, background…"></textarea>
              </div>
            </div>
          </div>
        </div>
      </section>
    </main>
  </div>
</div>

<script src="qrc:///qtwebchannel/qwebchannel.js"></script>
<script>
let dashBridge = null;
let agentName = "Veil";
let userNickname = "";
let conversationStepsMode = "default"; // "default" | "verbose"
let threads = [];
let activeTid = "";
let messages = [];
let isBusy = false;
let discoveredModels = [];
let pluginsList = [];
let modelState = { provider: "auto", model: "", effort: "low", permission_mode: "auto", exec_mode: "hybrid" };
let _thinkingTicker = null;
let _activeDotTurn = -1;

function esc(s) {
  return String(s ?? "")
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}
function escJs(s) { return String(s ?? "").replace(/\\/g, "\\\\").replace(/'/g, "\\'"); }

function parseTimestampSec(ts) {
  if (!ts) return 0;
  if (typeof ts === "number") return ts > 1e12 ? ts / 1000 : ts;
  const num = Number(ts);
  if (!Number.isNaN(num) && num > 0) return num > 1e12 ? num / 1000 : num;
  const parsed = Date.parse(String(ts));
  return Number.isNaN(parsed) ? 0 : parsed / 1000;
}

function formatAge(ts) {
  const t = parseTimestampSec(ts);
  if (!t) return "";
  const sec = Math.max(0, Math.floor(Date.now() / 1000 - t));
  if (sec < 60) return "now";
  if (sec < 3600) return `${Math.floor(sec / 60)}m`;
  if (sec < 86400) return `${Math.floor(sec / 3600)}h`;
  return `${Math.floor(sec / 86400)}d`;
}

function formatRelativeTime(ts) {
  const t = parseTimestampSec(ts);
  if (!t) return "just now";
  const sec = Math.max(0, Math.floor(Date.now() / 1000 - t));
  if (sec < 15) return "just now";
  if (sec < 60) return `${sec}s ago`;
  if (sec < 3600) return `${Math.floor(sec / 60)}m ago`;
  if (sec < 86400) return `${Math.floor(sec / 3600)}h ago`;
  return `${Math.floor(sec / 86400)}d ago`;
}

function formatDurationSec(ms) {
  const n = Math.max(0, Number(ms || 0));
  if (n < 1000) return `${(n / 1000).toFixed(1)}s`;
  const s = n / 1000;
  return s < 10 ? `${s.toFixed(1)}s` : `${Math.round(s)}s`;
}

function inlineMd(text) {
  let h = esc(text);
  h = h.replace(/`([^`\n]+)`/g, "<code>$1</code>");
  h = h.replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>");
  h = h.replace(/~~([^~\n]+)~~/g, "<del>$1</del>");
  h = h.replace(/(^|[^*])\*([^*\n]+)\*(?!\*)/g, "$1<em>$2</em>");
  h = h.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>');
  return h;
}

function isTableSep(line) {
  return /^\s*\|?(\s*:?-{3,}:?\s*\|)+\s*:?-{3,}:?\s*\|?\s*$/.test(line);
}

function splitTableRow(line) {
  let s = line.trim();
  if (s.startsWith("|")) s = s.slice(1);
  if (s.endsWith("|")) s = s.slice(0, -1);
  return s.split("|").map(c => c.trim());
}

function renderMarkdown(raw) {
  const src = String(raw ?? "");
  if (!src) return "";
  const parts = src.split(/(```[\s\S]*?```)/g);
  return parts.map((chunk, idx) => {
    if (chunk.startsWith("```") && chunk.endsWith("```") && chunk.length >= 6) {
      const inner = chunk.slice(3, -3);
      const nl = inner.indexOf("\n");
      const lang = nl >= 0 ? inner.slice(0, nl).trim() : "";
      const code = nl >= 0 ? inner.slice(nl + 1) : inner;
      const cid = `cb_${idx}_${Math.random().toString(36).slice(2, 7)}`;
      return `<div class="code-block"><div class="code-hdr"><span class="code-lang">${esc(lang || "text")}</span><button class="code-copy" onclick="copyCodeBlock('${cid}', this)">Copy</button></div><pre><code id="${cid}">${esc(code)}</code></pre></div>`;
    }
    const lines = chunk.split(/\r?\n/);
    const out = [];
    let i = 0;
    let inUl = false;
    let inOl = false;

    const closeLists = () => {
      if (inUl) { out.push("</ul>"); inUl = false; }
      if (inOl) { out.push("</ol>"); inOl = false; }
    };

    while (i < lines.length) {
      const ln = lines[i];
      if (!ln.trim()) {
        closeLists();
        i++;
        continue;
      }

      // Markdown Table
      if (ln.includes("|") && i + 1 < lines.length && isTableSep(lines[i + 1])) {
        closeLists();
        const headers = splitTableRow(ln);
        i += 2;
        const bodyRows = [];
        while (i < lines.length && lines[i].trim() && lines[i].includes("|")) {
          bodyRows.push(splitTableRow(lines[i]));
          i++;
        }
        const ths = headers.map(h => `<th>${inlineMd(h)}</th>`).join("");
        const trs = bodyRows.map(r => `<tr>${headers.map((_, ci) => `<td>${inlineMd(r[ci] ?? "")}</td>`).join("")}</tr>`).join("");
        out.push(`<table><thead><tr>${ths}</tr></thead><tbody>${trs}</tbody></table>`);
        continue;
      }

      // Horizontal rule
      if (/^\s*(?:---+|___+|\*\*\*+)\s*$/.test(ln)) {
        closeLists();
        out.push("<hr />");
        i++;
        continue;
      }

      // Headings
      const hm = ln.match(/^(#{1,4})\s+(.*)$/);
      if (hm) {
        closeLists();
        const lvl = hm[1].length;
        out.push(`<h${lvl}>${inlineMd(hm[2])}</h${lvl}>`);
        i++;
        continue;
      }

      // Blockquote
      const bq = ln.match(/^\s*>\s?(.*)$/);
      if (bq) {
        closeLists();
        out.push(`<blockquote>${inlineMd(bq[1])}</blockquote>`);
        i++;
        continue;
      }

      // Unordered list
      const ul = ln.match(/^\s*[-*•]\s+(.*)$/);
      if (ul) {
        if (inOl) { out.push("</ol>"); inOl = false; }
        if (!inUl) { out.push("<ul>"); inUl = true; }
        out.push(`<li>${inlineMd(ul[1])}</li>`);
        i++;
        continue;
      }

      // Ordered list
      const ol = ln.match(/^\s*\d+\.\s+(.*)$/);
      if (ol) {
        if (inUl) { out.push("</ul>"); inUl = false; }
        if (!inOl) { out.push("<ol>"); inOl = true; }
        out.push(`<li>${inlineMd(ol[1])}</li>`);
        i++;
        continue;
      }

      closeLists();
      out.push(`<p>${inlineMd(ln)}</p>`);
      i++;
    }
    closeLists();
    return out.join("\n");
  }).join("\n");
}

function flashCopied(btn, originalText) {
  if (!btn) return;
  const orig = originalText || btn.dataset.origLabel || btn.textContent;
  btn.dataset.origLabel = orig;
  btn.textContent = "✓ Copied";
  btn.classList.add("copied");
  clearTimeout(btn._copyTimer);
  btn._copyTimer = setTimeout(() => {
    btn.textContent = orig;
    btn.classList.remove("copied");
  }, 1500);
}

function copyCodeBlock(id, btn) {
  const el = document.getElementById(id);
  if (el) {
    copyText(el.textContent || "");
    flashCopied(btn, "Copy");
  }
}

function copyText(txt) {
  if (dashBridge && dashBridge.on_copy_text) dashBridge.on_copy_text(String(txt || ""));
}

function copyMessage(idx, btn) {
  const m = messages[idx];
  if (!m) return;
  copyText(String(m.text ?? m.content ?? "").trim());
  flashCopied(btn, "Copy");
}

function copyAllConversation() {
  if (!messages || !messages.length) return;
  const blocks = [];
  for (const m of messages) {
    const role = (m.role || "user").toLowerCase() === "assistant" ? "Assistant" : "User";
    const body = String(m.text ?? m.content ?? "").trim();
    if (!body) continue;
    blocks.push(`${role}:\n${body}`);
  }
  if (!blocks.length) return;
  copyText(blocks.join("\n\n"));
  flashCopied(document.getElementById("copyAllBtn"), "Copy All");
}

function updateCopyAllVisibility() {
  const btn = document.getElementById("copyAllBtn");
  if (!btn) return;
  const hasAny = Array.isArray(messages) && messages.some(m => String(m.text ?? m.content ?? "").trim().length > 0);
  btn.style.display = hasAny ? "inline-flex" : "none";
}

function setStealthState(enabled) {
  const el = document.getElementById("stealthIndicator");
  const lbl = document.getElementById("stealthLabel");
  if (!el) return;
  const on = !!enabled;
  el.classList.toggle("on", on);
  if (lbl) lbl.textContent = on ? "Stealth" : "Stealth Off";
}

function normalizeMessage(raw) {
  const m = Object.assign({}, raw || {});
  m.role = (m.role || "user").toLowerCase();
  m.text = String(m.text ?? m.content ?? "");
  m.content = m.text;
  m.thinking_text = String(m.thinking_text || "");
  m.thinking_ms = Number(m.thinking_ms || 0);
  m.thinking_tokens = Number(m.thinking_tokens || 0);
  m.thinking_active = !!m.thinking_active;
  m.thinking_started_at = Number(m.thinking_started_at || 0);
  if (m.thinking_expanded === undefined) m.thinking_expanded = null;
  m.steps = Array.isArray(m.steps) ? m.steps.map(s => Object.assign({
    step_id: "", kind: "mcp", label: "Tool", detail: "", status: "done", duration_ms: 0, expanded: false
  }, s)) : [];
  if (m.steps_expanded === undefined) m.steps_expanded = null;
  m.file_changes = Array.isArray(m.file_changes) ? m.file_changes : [];
  m.files_expanded = !!m.files_expanded;
  m.duration_ms = Number(m.duration_ms || 0);
  m.streaming = !!m.streaming;
  m.error = String(m.error || "");
  return m;
}

function stepIcon(kind, label) {
  const k = String(kind || "").toLowerCase();
  const l = String(label || "").toLowerCase();
  if (l.includes("veil_screenshot") || l.includes("screenshot")) return "◫";
  if (l.includes("veil_desktop_act") || l.includes("desktop")) return "⌘";
  if (l.includes("veil_ui_controls") || l.includes("ui_controls")) return "⊞";
  if (l.includes("veil_annotate") || l.includes("annotate")) return "✎";
  if (k === "run" || l.startsWith("ran")) return "›_";
  if (k === "edit" || k === "create" || l.startsWith("edited")) return "✎";
  if (k === "analyze" || l.startsWith("analyzed")) return "◎";
  if (k === "search") return "⌕";
  if (k === "browser") return "◰";
  return "◈";
}

function renderStageA(m, idx) {
  const hasThinking = m.thinking_active || m.thinking_text.trim().length > 0 || m.thinking_ms > 0;
  if (!hasThinking) return "";
  const isOpen = m.thinking_expanded !== null
    ? !!m.thinking_expanded
    : (conversationStepsMode === "verbose");
  const chev = isOpen ? "▾" : "▸";
  let label = "";
  if (m.thinking_active) {
    const elapsed = m.thinking_started_at ? Math.max(0, Date.now() - m.thinking_started_at) : m.thinking_ms;
    label = `Thinking · ${formatDurationSec(elapsed)}`;
  } else {
    const secStr = m.thinking_ms > 0 ? formatDurationSec(m.thinking_ms) : "a moment";
    const tokStr = m.thinking_tokens > 0 ? ` · ${m.thinking_tokens} tokens` : "";
    label = `Thought for ${secStr}${tokStr}`;
  }
  const pulse = m.thinking_active ? `<span class="think-pulse"></span>` : "";
  const body = isOpen
    ? `<div class="think-body" data-think-body="${idx}">${esc(m.thinking_text || (m.thinking_active ? "Reasoning…" : ""))}</div>`
    : "";
  return `<div class="think-acc" data-stage-a="${idx}">
    <button type="button" class="think-hdr" onclick="toggleThinking(${idx})">
      <span class="think-chev">${chev}</span>${pulse}<span data-think-lbl="${idx}">${esc(label)}</span>
    </button>
    ${body}
  </div>`;
}

function renderStageB(m, idx) {
  const steps = m.steps || [];
  if (!steps.length) return "";
  const runningCount = steps.filter(s => s.status === "running").length;
  const totalMs = steps.reduce((acc, s) => acc + Number(s.duration_ms || 0), 0) || m.duration_ms || 0;
  const isOpen = m.steps_expanded !== null
    ? !!m.steps_expanded
    : (runningCount > 0 || conversationStepsMode === "verbose");
  const chev = isOpen ? "▾" : "▸";
  const countWord = steps.length === 1 ? "1 step" : `${steps.length} steps`;
  const hdrText = runningCount > 0
    ? `Working · ${countWord}`
    : `Worked for ${totalMs > 0 ? formatDurationSec(totalMs) : "0.1s"} · ${countWord}`;
  const hdrSpin = runningCount > 0 ? `<span class="step-spin"></span>` : `<span class="think-chev">${chev}</span>`;

  let listHtml = "";
  if (isOpen) {
    listHtml = `<div class="steps-list">${steps.map((st, sIdx) => {
      const ico = stepIcon(st.kind, st.label);
      const statusHtml = st.status === "running"
        ? `<span class="step-spin"></span>`
        : (st.status === "error" ? `<span class="step-err">✕</span>` : `<span class="step-ok">✓</span>`);
      const durHtml = st.duration_ms ? `<span>${formatDurationSec(st.duration_ms)}</span>` : "";
      const detailHtml = (st.expanded && st.detail)
        ? `<div class="step-detail">${esc(st.detail)}</div>`
        : "";
      return `<div class="step-wrap">
        <button type="button" class="step-row" onclick="toggleStepDetail(${idx}, ${sIdx})">
          <span class="step-left"><span class="step-ico">${ico}</span><span class="step-lbl">${esc(st.label || st.kind || "Step")}</span></span>
          <span class="step-right">${durHtml}${statusHtml}</span>
        </button>
        ${detailHtml}
      </div>`;
    }).join("")}</div>`;
  }
  return `<div class="steps-acc" data-stage-b="${idx}">
    <button type="button" class="steps-hdr" onclick="toggleStepsAccordion(${idx})">
      ${hdrSpin}<span>${esc(hdrText)}</span>
    </button>
    ${listHtml}
  </div>`;
}

function renderStageC(m, idx) {
  const errHtml = m.error ? `<div class="turn-error">${esc(m.error)}</div>` : "";
  return `<div class="asst-body" data-stage-c="${idx}">${renderMarkdown(m.text)}</div>${errHtml}`;
}

function renderStageD(m, idx) {
  const files = m.file_changes || [];
  if (!files.length) return "";
  const totalAdd = files.reduce((a, f) => a + Number(f.added || 0), 0);
  const totalDel = files.reduce((a, f) => a + Number(f.removed || 0), 0);
  const nLabel = files.length === 1 ? "1 file changed" : `${files.length} files changed`;
  const listHtml = m.files_expanded
    ? `<div class="files-list">${files.map(f => {
        const badge = String(f.status || "M").slice(0, 1).toUpperCase();
        return `<div class="file-row">
          <span class="file-path" title="${esc(f.path || "")}">${esc(f.path || "")}</span>
          <span class="file-stat">
            <span class="fc-add">+${Number(f.added || 0)}</span>
            <span class="fc-del">-${Number(f.removed || 0)}</span>
            <span class="file-badge">${esc(badge)}</span>
          </span>
        </div>`;
      }).join("")}</div>`
    : "";
  return `<div class="files-bar" data-stage-d="${idx}">
    <button type="button" class="files-hdr" onclick="toggleFileChanges(${idx})">
      <span class="files-meta">
        <span>${esc(nLabel)}</span>
        <span class="fc-add">+${totalAdd}</span>
        <span class="fc-del">-${totalDel}</span>
      </span>
      <span class="files-review">Review ${m.files_expanded ? "▾" : "›"}</span>
    </button>
    ${listHtml}
  </div>`;
}

function renderStageE(m, idx) {
  if (m.streaming) return "";
  const hasBody = String(m.text || "").trim().length > 0;
  if (!hasBody && !m.duration_ms) return "";
  const rel = formatRelativeTime(m.ts);
  const dur = m.duration_ms ? ` · ${formatDurationSec(m.duration_ms)}` : "";
  return `<div class="asst-foot" data-stage-e="${idx}">
    ${hasBody ? `<button type="button" class="foot-btn" onclick="copyMessage(${idx}, this)" title="Copy clean Markdown">Copy</button>` : ""}
    <span>${esc(rel + dur)}</span>
  </div>`;
}

function renderAssistantInner(m, idx) {
  return `<div class="asst-wrap">
    ${renderStageA(m, idx)}
    ${renderStageB(m, idx)}
    ${renderStageC(m, idx)}
    ${renderStageD(m, idx)}
    ${renderStageE(m, idx)}
  </div>`;
}

function patchAssistantTurn(idx) {
  const m = messages[idx];
  if (!m || m.role !== "assistant") return;
  const row = document.querySelector(`.msg-row.assistant[data-msg-idx="${idx}"]`);
  if (!row) {
    renderChat();
    return;
  }
  row.innerHTML = renderAssistantInner(m, idx);
  const tb = row.querySelector(`[data-think-body="${idx}"]`);
  if (tb && m.thinking_active) tb.scrollTop = tb.scrollHeight;
  updateCopyAllVisibility();
}

function patchAssistantMarkdownOnly(idx) {
  const m = messages[idx];
  if (!m || m.role !== "assistant") return;
  const bodyEl = document.querySelector(`[data-stage-c="${idx}"]`);
  if (!bodyEl) {
    patchAssistantTurn(idx);
    return;
  }
  bodyEl.innerHTML = renderMarkdown(m.text);
  const scroll = document.getElementById("chatScroll");
  if (scroll) {
    const nearBottom = (scroll.scrollHeight - scroll.scrollTop - scroll.clientHeight) < 120;
    if (nearBottom) scroll.scrollTop = scroll.scrollHeight;
  }
  updateCopyAllVisibility();
}

function toggleThinking(idx) {
  const m = messages[idx];
  if (!m) return;
  const currentlyOpen = m.thinking_expanded !== null
    ? !!m.thinking_expanded
    : (conversationStepsMode === "verbose");
  m.thinking_expanded = !currentlyOpen;
  patchAssistantTurn(idx);
}

function toggleStepsAccordion(idx) {
  const m = messages[idx];
  if (!m) return;
  const runningCount = (m.steps || []).filter(s => s.status === "running").length;
  const currentlyOpen = m.steps_expanded !== null
    ? !!m.steps_expanded
    : (runningCount > 0 || conversationStepsMode === "verbose");
  m.steps_expanded = !currentlyOpen;
  patchAssistantTurn(idx);
}

function toggleStepDetail(msgIdx, stepIdx) {
  const m = messages[msgIdx];
  if (!m || !m.steps || !m.steps[stepIdx]) return;
  m.steps[stepIdx].expanded = !m.steps[stepIdx].expanded;
  patchAssistantTurn(msgIdx);
}

function toggleFileChanges(idx) {
  const m = messages[idx];
  if (!m) return;
  m.files_expanded = !m.files_expanded;
  patchAssistantTurn(idx);
}

function ensureThinkingTicker() {
  const anyActive = messages.some(m => m.role === "assistant" && m.thinking_active);
  if (anyActive && !_thinkingTicker) {
    _thinkingTicker = setInterval(() => {
      let stillActive = false;
      messages.forEach((m, idx) => {
        if (m.role === "assistant" && m.thinking_active) {
          stillActive = true;
          const lbl = document.querySelector(`[data-think-lbl="${idx}"]`);
          if (lbl) {
            const elapsed = m.thinking_started_at ? Math.max(0, Date.now() - m.thinking_started_at) : m.thinking_ms;
            lbl.textContent = `Thinking · ${formatDurationSec(elapsed)}`;
          }
        }
      });
      if (!stillActive) {
        clearInterval(_thinkingTicker);
        _thinkingTicker = null;
      }
    }, 200);
  } else if (!anyActive && _thinkingTicker) {
    clearInterval(_thinkingTicker);
    _thinkingTicker = null;
  }
}

function buildTurnGroups() {
  // Group messages into turns (each user prompt starts a new turn; orphan assistant starts one too)
  const groups = [];
  for (let i = 0; i < messages.length; i++) {
    const m = messages[i];
    if (m.role === "user" || groups.length === 0) {
      groups.push({ turnIndex: groups.length, firstMsgIdx: i, label: String(m.text || m.content || "").slice(0, 48) });
    }
  }
  return groups;
}

function renderTurnDotRail() {
  const rail = document.getElementById("turnDotRail");
  if (!rail) return;
  const groups = buildTurnGroups();
  if (!groups.length) {
    rail.classList.remove("visible");
    rail.innerHTML = "";
    return;
  }
  rail.classList.add("visible");
  const activeIdx = _activeDotTurn >= 0 && _activeDotTurn < groups.length ? _activeDotTurn : groups.length - 1;
  rail.innerHTML = groups.map((g, gi) => {
    const active = gi === activeIdx ? "active" : "";
    const tip = g.label ? `Turn ${gi + 1}: ${g.label}` : `Turn ${gi + 1}`;
    return `<button type="button" class="turn-dot ${active}" title="${esc(tip)}" onclick="scrollToTurn(${g.firstMsgIdx}, ${gi})"></button>`;
  }).join("");
}

function scrollToTurn(firstMsgIdx, turnIdx) {
  _activeDotTurn = turnIdx;
  const target = document.querySelector(`.msg-row[data-msg-idx="${firstMsgIdx}"]`);
  if (target) target.scrollIntoView({ behavior: "smooth", block: "start" });
  renderTurnDotRail();
}

function syncActiveDotOnScroll() {
  const scroll = document.getElementById("chatScroll");
  if (!scroll || !messages.length) return;
  const groups = buildTurnGroups();
  if (!groups.length) return;
  const topEdge = scroll.getBoundingClientRect().top + 80;
  let best = 0;
  for (let gi = 0; gi < groups.length; gi++) {
    const el = document.querySelector(`.msg-row[data-msg-idx="${groups[gi].firstMsgIdx}"]`);
    if (el && el.getBoundingClientRect().top <= topEdge) best = gi;
  }
  if (best !== _activeDotTurn) {
    _activeDotTurn = best;
    const dots = document.querySelectorAll("#turnDotRail .turn-dot");
    dots.forEach((d, i) => d.classList.toggle("active", i === best));
  }
}

document.getElementById("chatScroll")?.addEventListener("scroll", () => {
  window.requestAnimationFrame(syncActiveDotOnScroll);
}, { passive: true });

function findOrCreateTurnIndex(turnId, userText, ts) {
  const tid = String(turnId || "");
  if (tid) {
    for (let i = messages.length - 1; i >= 0; i--) {
      if (messages[i].role === "assistant" && messages[i].turn_id === tid) return i;
    }
  } else {
    for (let i = messages.length - 1; i >= 0; i--) {
      if (messages[i].role === "assistant" && messages[i].streaming) return i;
    }
  }
  const cleanUser = String(userText || "").trim();
  if (cleanUser) {
    const last = messages[messages.length - 1];
    if (!last || last.role !== "user" || String(last.text || "").trim() !== cleanUser) {
      messages.push(normalizeMessage({ role: "user", text: cleanUser, ts: ts || Date.now() / 1000 }));
    }
  }
  const turnObj = normalizeMessage({
    role: "assistant",
    turn_id: tid || `turn_${Date.now()}`,
    text: "",
    streaming: true,
    ts: ts || Date.now() / 1000,
  });
  messages.push(turnObj);
  _activeDotTurn = -1;
  renderChat();
  return messages.length - 1;
}

function onTurnEvent(evt) {
  if (!evt || typeof evt !== "object") return;
  const kind = String(evt.event || "");
  const tid = String(evt.turn_id || "");

  if (kind === "turn_start") {
    findOrCreateTurnIndex(tid, evt.user_text, evt.ts);
    return;
  }

  const idx = findOrCreateTurnIndex(tid, "", evt.ts);
  const m = messages[idx];
  if (!m) return;

  if (kind === "thinking_delta") {
    if (!m.thinking_active) {
      m.thinking_active = true;
      m.thinking_started_at = Date.now();
    }
    m.thinking_text += String(evt.text || "");
    ensureThinkingTicker();
    const tb = document.querySelector(`[data-think-body="${idx}"]`);
    if (tb) {
      tb.textContent = m.thinking_text;
      tb.scrollTop = tb.scrollHeight;
    } else {
      patchAssistantTurn(idx);
    }
    return;
  }

  if (kind === "thinking_done") {
    m.thinking_active = false;
    const elapsed = m.thinking_started_at ? Math.max(0, Date.now() - m.thinking_started_at) : 0;
    m.thinking_ms = Number(evt.duration_ms || elapsed || m.thinking_ms || 0);
    if (evt.tokens !== undefined) m.thinking_tokens = Number(evt.tokens || 0);
    ensureThinkingTicker();
    patchAssistantTurn(idx);
    return;
  }

  if (kind === "step_start" || kind === "step_update" || kind === "step_done") {
    const sid = String(evt.step_id || `step_${m.steps.length + 1}`);
    let st = m.steps.find(s => s.step_id === sid);
    if (!st) {
      st = {
        step_id: sid,
        kind: String(evt.kind || "mcp"),
        label: String(evt.label || evt.kind || "Step"),
        detail: String(evt.detail || ""),
        status: kind === "step_done" ? String(evt.status || "done") : String(evt.status || "running"),
        duration_ms: Number(evt.duration_ms || 0),
        expanded: false,
      };
      m.steps.push(st);
    } else {
      if (evt.kind) st.kind = String(evt.kind);
      if (evt.label) st.label = String(evt.label);
      if (evt.detail !== undefined && evt.detail !== "") st.detail = String(evt.detail);
      if (evt.status) st.status = String(evt.status);
      else if (kind === "step_done") st.status = "done";
      if (evt.duration_ms !== undefined) st.duration_ms = Number(evt.duration_ms || 0);
    }
    patchAssistantTurn(idx);
    return;
  }

  if (kind === "text_delta") {
    const chunk = String(evt.text || "");
    if (!chunk) return;
    m.text += chunk;
    m.content = m.text;
    patchAssistantMarkdownOnly(idx);
    return;
  }

  if (kind === "file_changes") {
    m.file_changes = Array.isArray(evt.files) ? evt.files : [];
    patchAssistantTurn(idx);
    return;
  }

  if (kind === "turn_done") {
    m.streaming = false;
    m.thinking_active = false;
    if (evt.full_text !== undefined && String(evt.full_text).length > 0) {
      m.text = String(evt.full_text);
      m.content = m.text;
    }
    if (evt.thinking_text) m.thinking_text = String(evt.thinking_text);
    if (evt.thinking_ms !== undefined && Number(evt.thinking_ms) > 0) m.thinking_ms = Number(evt.thinking_ms);
    if (Array.isArray(evt.steps) && evt.steps.length) {
      m.steps = evt.steps.map(s => Object.assign({
        step_id: "", kind: "mcp", label: "Step", detail: "", status: "done", duration_ms: 0, expanded: false
      }, s));
    }
    if (Array.isArray(evt.file_changes) && evt.file_changes.length) {
      m.file_changes = evt.file_changes;
    }
    if (evt.duration_ms !== undefined) m.duration_ms = Number(evt.duration_ms || 0);
    if (evt.aborted) m.aborted = true;
    if (evt.error) m.error = String(evt.error);
    ensureThinkingTicker();
    patchAssistantTurn(idx);
    renderTurnDotRail();
  }
}

function onStepEvent(evt) {
  if (!evt || typeof evt !== "object") return;
  if (evt.event) {
    onTurnEvent(evt);
    return;
  }
  // Legacy step event fallback
  const st = String(evt.status || "running").toLowerCase();
  onTurnEvent({
    event: st === "running" ? "step_start" : "step_done",
    turn_id: evt.turn_id || "",
    step_id: evt.id || evt.step_id || `legacy_${evt.label || "step"}`,
    kind: evt.type || evt.kind || "mcp",
    label: evt.label || evt.title || "Tool",
    detail: evt.detail || "",
    status: st === "error" ? "error" : (st === "running" ? "running" : "done"),
    duration_ms: Number(evt.duration_ms || 0),
  });
}

function switchView(name) {
  document.querySelectorAll(".view-panel").forEach(el => el.classList.remove("active"));
  document.querySelectorAll(".side-item").forEach(el => el.classList.remove("active"));
  const map = { chat: "viewChat", plugins: "viewPlugins", context: "viewContext" };
  document.getElementById(map[name] || "viewChat")?.classList.add("active");
  if (name === "plugins") document.getElementById("navPlugins")?.classList.add("active");
  if (name === "context") document.getElementById("navContext")?.classList.add("active");
}

function toggleSidebar() {
  document.getElementById("workspaceRoot")?.classList.toggle("sidebar-collapsed");
}

function toggleSearchBar() {
  const w = document.getElementById("searchWrap");
  if (!w) return;
  w.classList.toggle("open");
  if (w.classList.contains("open")) {
    document.getElementById("workspaceRoot")?.classList.remove("sidebar-collapsed");
    setTimeout(() => document.getElementById("searchInput")?.focus(), 40);
  }
}

function closeAllPopovers() {
  ["modelPopover", "effortPopover", "permPopover", "wsPopover"].forEach(id => {
    document.getElementById(id)?.classList.remove("open");
  });
}

function toggleDashPopover(id, ev) {
  if (ev && typeof ev.stopPropagation === "function") ev.stopPropagation();
  const el = document.getElementById(id);
  if (!el) return;
  const wasOpen = el.classList.contains("open");
  closeAllPopovers();
  if (!wasOpen) el.classList.add("open");
}

document.addEventListener("click", closeAllPopovers);
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") closeAllPopovers();
  if (e.ctrlKey && e.key.toLowerCase() === "k") { e.preventDefault(); toggleSearchBar(); }
  if (e.ctrlKey && e.key === ",") { e.preventDefault(); dashBridge && dashBridge.on_open_settings(); }
  if (e.ctrlKey && e.shiftKey && e.key.toLowerCase() === "m") { e.preventDefault(); dashBridge && dashBridge.on_toggle_browser_pane(); }
});

function renderThreads() {
  const host = document.getElementById("threadList");
  if (!host) return;
  const q = (document.getElementById("searchInput")?.value || "").trim().toLowerCase();
  const filtered = (threads || []).filter(t => {
    if (!q) return true;
    return String(t.title || "").toLowerCase().includes(q) || String(t.workspace_path || "").toLowerCase().includes(q);
  });
  if (!filtered.length) {
    host.innerHTML = `<div style="padding:10px;font-size:12px;color:var(--muted);">No conversations yet</div>`;
    return;
  }
  host.innerHTML = filtered.map(t => {
    const cid = String(t.id || t.tid || "");
    const active = cid && cid === activeTid ? "active" : "";
    const pinIcon = t.pinned ? "📌 " : "";
    return `<div class="thread-row ${active}" onclick="selectThread('${escJs(cid)}')">
      <span class="thread-title" title="${esc(t.title || 'New Conversation')}">${pinIcon}${esc(t.title || "New Conversation")}</span>
      <span class="thread-age">${formatAge(t.updated_at)}</span>
      <span class="thread-actions" onclick="event.stopPropagation()">
        <button class="ta-btn" title="Rename" onclick="promptRenameThread('${escJs(cid)}','${escJs(t.title || '')}')">✎</button>
        <button class="ta-btn" title="Pin" onclick="dashBridge && dashBridge.on_pin_thread('${escJs(cid)}')">📌</button>
        <button class="ta-btn del" title="Delete" onclick="dashBridge && dashBridge.on_delete_thread('${escJs(cid)}')">🗑</button>
      </span>
    </div>`;
  }).join("");
  const cur = threads.find(t => (t.id || t.tid) === activeTid);
  const titleEl = document.getElementById("topTitleCrumb");
  if (titleEl) titleEl.textContent = cur ? (cur.title || "New Conversation") : "New Conversation";
}

function renderChat() {
  const host = document.getElementById("chatList");
  const scroll = document.getElementById("chatScroll");
  if (!host) return;
  if (!messages || !messages.length) {
    const who = (userNickname || "").trim();
    const greet = who ? `Good to see you, ${esc(who)}. What's next?` : `Good to see you. What's next?`;
    host.innerHTML = `<div class="empty-state">
      <svg class="empty-logo" viewBox="0 0 48 48" fill="none" aria-hidden="true">
        <rect x="4" y="4" width="40" height="40" rx="12" fill="currentColor" fill-opacity="0.16" stroke="currentColor" stroke-width="2.4"/>
        <rect x="15" y="16" width="6" height="16" rx="3" fill="currentColor"/>
        <rect x="27" y="16" width="6" height="16" rx="3" fill="currentColor"/>
      </svg>
      <h2 class="empty-greeting">${greet}</h2>
    </div>`;
    updateCopyAllVisibility();
    renderTurnDotRail();
    ensureThinkingTicker();
    return;
  }
  host.innerHTML = messages.map((m, idx) => {
    if (m.role === "user") {
      return `<div class="msg-row user" data-msg-idx="${idx}"><div class="user-bubble">${esc(m.text)}</div></div>`;
    }
    return `<div class="msg-row assistant" data-msg-idx="${idx}" data-turn-id="${esc(m.turn_id || "")}">${renderAssistantInner(m, idx)}</div>`;
  }).join("");
  updateCopyAllVisibility();
  renderTurnDotRail();
  ensureThinkingTicker();
  if (scroll) scroll.scrollTop = scroll.scrollHeight;
}

function selectThread(cid) {
  activeTid = cid;
  _activeDotTurn = -1;
  switchView("chat");
  renderThreads();
  dashBridge && dashBridge.on_select_thread(cid);
}

function startNewChat() {
  activeTid = "";
  messages = [];
  _activeDotTurn = -1;
  switchView("chat");
  renderThreads();
  renderChat();
  dashBridge && dashBridge.on_new_chat();
}

function promptRenameThread(cid, curTitle) {
  const next = window.prompt("Rename conversation:", curTitle || "");
  if (next && next.trim() && dashBridge && dashBridge.on_rename_thread) {
    dashBridge.on_rename_thread(cid, next.trim());
  }
}

function renameActiveThread() {
  if (!activeTid) return;
  const cur = threads.find(t => (t.id || t.tid) === activeTid);
  promptRenameThread(activeTid, cur ? cur.title : "");
}

function setMemoryThreads(list, tid) {
  threads = Array.isArray(list) ? list : [];
  if (tid !== undefined && tid !== null) activeTid = String(tid || "");
  renderThreads();
}

function setThreadMessages(list, tid) {
  messages = Array.isArray(list) ? list.map(normalizeMessage) : [];
  if (tid !== undefined && tid !== null) activeTid = String(tid || "");
  _activeDotTurn = -1;
  renderThreads();
  renderChat();
}

function setAgentName(name) {
  agentName = (name || "Veil").trim() || "Veil";
  const b = document.getElementById("brandTitle");
  if (b) b.textContent = agentName;
}

function setContextState(ctx) {
  if (!ctx) return;
  userNickname = ctx.user_nickname || ctx.first_name || "";
  const nextStepsMode = String(ctx.conversation_steps_mode || "default").toLowerCase() === "verbose" ? "verbose" : "default";
  const stepsModeChanged = nextStepsMode !== conversationStepsMode;
  conversationStepsMode = nextStepsMode;
  if (ctx.stealth_capture !== undefined) setStealthState(!!ctx.stealth_capture);
  const f = (id, v) => { const el = document.getElementById(id); if (el) el.value = v || ""; };
  f("ctxFirst", ctx.first_name); f("ctxLast", ctx.last_name);
  f("ctxEmail", ctx.email); f("ctxPhone", ctx.phone); f("ctxBio", ctx.personal_context);
  if (!messages.length || stepsModeChanged) renderChat();
}

function savePersonalContext() {
  if (!dashBridge || !dashBridge.on_save_context) return;
  dashBridge.on_save_context(JSON.stringify({
    profile_first_name: document.getElementById("ctxFirst")?.value || "",
    profile_last_name: document.getElementById("ctxLast")?.value || "",
    profile_email: document.getElementById("ctxEmail")?.value || "",
    profile_phone: document.getElementById("ctxPhone")?.value || "",
    personal_context: document.getElementById("ctxBio")?.value || "",
  }));
}

function setWorkspaceState(wsDir, recents) {
  const clean = (wsDir || "").trim();
  const parts = clean ? clean.replace(/\\+/g, "/").split("/").filter(Boolean) : [];
  const name = parts.length ? parts[parts.length - 1] : "No Workspace";
  const lbl = document.getElementById("wsLabel");
  const top = document.getElementById("topWsCrumb");
  const active = document.getElementById("wsActivePath");
  const list = document.getElementById("wsRecentList");
  if (lbl) lbl.textContent = name;
  if (top) top.textContent = parts.length ? name : "This Computer";
  if (active) active.textContent = clean || "Global / Any Folder";
  if (list) {
    list.innerHTML = (Array.isArray(recents) ? recents : []).map(p => {
      const segs = String(p).replace(/\\+/g, "/").split("/").filter(Boolean);
      const shortName = segs.length ? segs[segs.length - 1] : p;
      return `<button class="pop-item" onclick="selectWorkspaceFolder('${escJs(p)}')"><span>📁 ${esc(shortName)}</span><span class="pop-meta">${p === clean ? "✓" : ""}</span></button>`;
    }).join("");
  }
}
function pickWorkspaceFolder() { closeAllPopovers(); dashBridge && dashBridge.on_pick_workspace(); }
function selectWorkspaceFolder(p) { closeAllPopovers(); dashBridge && dashBridge.on_select_workspace(p); }
function clearWorkspaceFolder() { closeAllPopovers(); dashBridge && dashBridge.on_clear_workspace(); }

function setDiscoveredModels(list) {
  discoveredModels = Array.isArray(list) ? list : [];
  renderModelPopover();
}

function renderModelPopover() {
  const host = document.getElementById("modelList");
  if (!host) return;
  const items = discoveredModels.length ? discoveredModels : [{ provider: "antigravity", model: "", title: "Antigravity (Default)", supported_efforts: ["low", "medium", "high", "xhigh"] }];
  host.innerHTML = items.map(m => {
    const prov = String(m.provider || "antigravity");
    const mod = String(m.model || "");
    const active = prov === modelState.provider && mod === modelState.model;
    return `<button class="pop-item" onclick="selectModel('${escJs(prov)}','${escJs(mod)}')">
      <span>✦ ${esc(m.title || mod || prov)}</span>
      <span class="pop-meta">${active ? "✓" : esc(prov)}</span>
    </button>`;
  }).join("");
  const cur = items.find(m => m.provider === modelState.provider && m.model === modelState.model) || items[0];
  const levels = (cur && Array.isArray(cur.supported_efforts) && cur.supported_efforts.length) ? cur.supported_efforts : ["low", "medium", "high", "xhigh"];
  const effHost = document.getElementById("effortList");
  if (effHost) {
    effHost.innerHTML = levels.map(l => `<button class="pop-item" onclick="selectEffort('${escJs(l)}')"><span>${esc(l.charAt(0).toUpperCase() + l.slice(1))}</span><span class="pop-meta">${l === modelState.effort ? "✓" : ""}</span></button>`).join("");
  }
}

function selectModel(provider, model) {
  closeAllPopovers();
  modelState.provider = provider;
  modelState.model = model;
  dashBridge && dashBridge.on_select_model(provider, model);
}
function selectEffort(eff) {
  closeAllPopovers();
  modelState.effort = eff;
  dashBridge && dashBridge.on_select_effort(eff);
}
function selectPermission(mode) {
  closeAllPopovers();
  modelState.permission_mode = mode || "auto";
  updatePermChip();
  dashBridge && dashBridge.on_select_permission(mode);
}
function updatePermChip() {
  const permNames = { bypass: "⚡ Bypass", auto: "🛡 Auto", review: "🔒 Review" };
  const el = document.getElementById("permLabel");
  if (el) el.textContent = permNames[modelState.permission_mode] || "🛡 Auto";
}

function setModelState(provider, model, fastModel, permMode, statuses, effort, agentMode, shareScreen, execMode) {
  modelState.provider = provider || "auto";
  modelState.model = model || "";
  modelState.effort = effort || "low";
  modelState.permission_mode = permMode || "auto";
  modelState.exec_mode = execMode || (shareScreen === false ? "off" : "hybrid");
  const ml = document.getElementById("modelLabel");
  const ec = document.getElementById("effortChip");
  if (ml) ml.textContent = model || (provider === "auto" ? "Auto" : provider);
  if (ec) ec.textContent = (modelState.effort || "low").replace(/^\w/, c => c.toUpperCase());
  updatePermChip();
  const dispBtn = document.getElementById("screenShareBtn");
  if (dispBtn) {
    const on = modelState.exec_mode !== "off";
    dispBtn.textContent = on ? "👁 Display ON" : "🚫 Display OFF";
    dispBtn.classList.toggle("off", !on);
  }
  renderModelPopover();
}

function setVoiceState(micOn, soundOn) {
  const mb = document.getElementById("dictateBtn");
  const sb = document.getElementById("soundBtn");
  if (mb) mb.classList.toggle("active", !!micOn);
  if (sb) {
    sb.classList.toggle("active", !!soundOn);
    sb.textContent = soundOn ? "🔊" : "🔇";
  }
}

function setBusy(busy) {
  isBusy = !!busy;
  document.getElementById("busyDot")?.classList.toggle("on", isBusy);
  const btn = document.getElementById("sendBtn");
  if (btn) btn.textContent = isBusy ? "■" : "↑";
}

function onSendOrStop() {
  if (isBusy) {
    dashBridge && dashBridge.on_kill_task("");
    return;
  }
  const inp = document.getElementById("chatInput");
  const val = (inp?.value || "").trim();
  if (!val || !dashBridge) return;
  inp.value = "";
  autoResizeInput();
  messages.push(normalizeMessage({ role: "user", text: val, ts: Date.now() / 1000 }));
  _activeDotTurn = -1;
  renderChat();
  dashBridge.on_send_message(val);
}

function insertSlash() {
  const inp = document.getElementById("chatInput");
  if (!inp) return;
  inp.value = "/" + inp.value;
  inp.focus();
}

function autoResizeInput() {
  const inp = document.getElementById("chatInput");
  if (!inp) return;
  inp.style.height = "auto";
  inp.style.height = Math.min(180, Math.max(44, inp.scrollHeight)) + "px";
}
document.getElementById("chatInput")?.addEventListener("input", autoResizeInput);
document.getElementById("chatInput")?.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); onSendOrStop(); }
});

function setPlugins(installed) {
  pluginsList = Array.isArray(installed) ? installed : [];
  const badge = document.getElementById("plugCount");
  if (badge) badge.textContent = String(pluginsList.length);
  const grid = document.getElementById("plugGrid");
  if (!grid) return;
  if (!pluginsList.length) {
    grid.innerHTML = `<div style="color:var(--muted);font-size:13px;">No plugins installed yet. Paste a GitHub URL, npm package, or MCP URL above to install natively.</div>`;
    return;
  }
  grid.innerHTML = pluginsList.map(p => `<div class="plug-card">
    <div><div style="font-weight:600;font-size:13.5px;">${esc(p.name || p.id)}</div><div style="font-size:12px;color:var(--muted);">${esc(p.description || p.command || "")}</div></div>
    <button class="btn" title="Forget this Veil record; provider-side installs are unchanged" onclick="dashBridge && dashBridge.on_delete_plugin('${escJs(p.id)}')">Forget</button>
  </div>`).join("");
}

function installUniversalPlugin() {
  const inp = document.getElementById("githubPlugInput");
  const spec = (inp?.value || "").trim();
  if (!spec || !dashBridge) return;
  const st = document.getElementById("plugStatus");
  if (st) st.textContent = `Inspecting ${spec}…`;
  dashBridge.on_install_github_plugin(spec);
  inp.value = "";
}

function setPlugTab(tab) {
  document.getElementById("segInstalled")?.classList.toggle("active", tab === "installed");
  document.getElementById("segInstallUrl")?.classList.toggle("active", tab === "install");
}

function applyUiStyle(style) {
  const s = (style || "obsidian").toLowerCase();
  document.documentElement.setAttribute("data-style", s);
  const sb = document.getElementById("styleBtn");
  if (sb) sb.textContent = s === "paper" ? "☀" : "☾";
}

function setBrowserState(visible) {
  document.getElementById("browserBtn")?.classList.toggle("active", !!visible);
}
function setChatDictationState(active) {
  document.getElementById("dictateBtn")?.classList.toggle("active", !!active);
}
function setChatDictationPreview() {}
function appendChatDictation(txt) {
  const inp = document.getElementById("chatInput");
  if (inp && txt) { inp.value = (inp.value ? inp.value + " " : "") + txt; autoResizeInput(); }
}
window.setWindowMaximized = function(isMax) {
  const mb = document.getElementById("maxBtn");
  if (mb) mb.textContent = isMax ? "❐" : "□";
};
const setWindowMaximized = window.setWindowMaximized;
function focusComposer() {
  const inp = document.getElementById("chatInput");
  if (inp) inp.focus();
}
function clearRunningTasks() {}
function render() {}

let dragging = false, lx = 0, ly = 0;
document.getElementById("dragHeader")?.addEventListener("mousedown", (e) => {
  if (e.target.closest("button") || e.target.closest(".tb-title-crumb")) return;
  dragging = true; lx = e.screenX; ly = e.screenY;
});
window.addEventListener("mousemove", (e) => {
  if (!dragging || !dashBridge) return;
  const dx = e.screenX - lx, dy = e.screenY - ly;
  lx = e.screenX; ly = e.screenY;
  if (dx || dy) dashBridge.on_drag(dx, dy);
});
window.addEventListener("mouseup", () => { dragging = false; });

new QWebChannel(qt.webChannelTransport, (channel) => {
  dashBridge = channel.objects.dashBridge;
  dashBridge.on_ready();
});
</script>
</body>
</html>
"""
