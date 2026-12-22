"""Antigravity-exact Workspace UI for Veil: Model Switcher, Running Brain Steps, Full-Page Plugins Hub & Browser Toggle."""

DASHBOARD_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<style>
  :root,
  html[data-style="obsidian"] {
    --bg-app: #09090B;
    --bg-side: #0E0E12;
    --bg-main: #09090B;
    --bg-elev: #141418;
    --bg-card: rgba(255, 255, 255, 0.03);
    --line: rgba(255, 255, 255, 0.10);
    --line-strong: rgba(255, 255, 255, 0.22);
    --text: #FAFAFA;
    --muted: #A1A1AA;
    --accent: #FAFAFA;
    --accent-ink: #09090B;
    --pill-bg: rgba(255, 255, 255, 0.06);
    --pill-hover: rgba(255, 255, 255, 0.12);
    --composer-bg: #111115;
    --indigo: #D4D4D8;
    --emerald: #34D399;
    --amber: #FBBF24;
    --red: #F87171;
  }

  html[data-style="paper"] {
    --bg-app: #FAFAFA;
    --bg-side: #F4F4F5;
    --bg-main: #FAFAFA;
    --bg-elev: #FFFFFF;
    --bg-card: rgba(10, 10, 10, 0.03);
    --line: rgba(10, 10, 10, 0.12);
    --line-strong: rgba(10, 10, 10, 0.26);
    --text: #0A0A0A;
    --muted: #52525B;
    --accent: #0A0A0A;
    --accent-ink: #FAFAFA;
    --pill-bg: rgba(10, 10, 10, 0.06);
    --pill-hover: rgba(10, 10, 10, 0.11);
    --composer-bg: #FFFFFF;
    --indigo: #27272A;
    --emerald: #15803D;
    --amber: #B45309;
    --red: #B91C1C;
  }

  html[data-style="midnight"] {
    --bg-app: #0C0F14;
    --bg-side: #11151C;
    --bg-main: #0C0F14;
    --bg-elev: #171C26;
    --bg-card: rgba(255, 255, 255, 0.035);
    --line: rgba(255, 255, 255, 0.10);
    --line-strong: rgba(255, 255, 255, 0.22);
    --text: #F4F4F5;
    --muted: #94A3B8;
    --accent: #F4F4F5;
    --accent-ink: #09090B;
    --pill-bg: rgba(255, 255, 255, 0.06);
    --pill-hover: rgba(255, 255, 255, 0.12);
    --composer-bg: #141923;
    --indigo: #CBD5E1;
    --emerald: #34D399;
    --amber: #FBBF24;
    --red: #F87171;
  }

  html[data-style="contrast"] {
    --bg-app: #000000;
    --bg-side: #050505;
    --bg-main: #000000;
    --bg-elev: #0A0A0A;
    --bg-card: rgba(255, 255, 255, 0.04);
    --line: rgba(255, 255, 255, 0.18);
    --line-strong: rgba(255, 255, 255, 0.36);
    --text: #FFFFFF;
    --muted: #B3B3B3;
    --accent: #FFFFFF;
    --accent-ink: #000000;
    --pill-bg: rgba(255, 255, 255, 0.08);
    --pill-hover: rgba(255, 255, 255, 0.16);
    --composer-bg: #0A0A0A;
    --indigo: #E5E5E5;
    --emerald: #4ADE80;
    --amber: #FACC15;
    --red: #F87171;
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

  .app-frame {
    width: 100%;
    height: 100%;
    display: flex;
    flex-direction: column;
    background: var(--bg-app);
  }

  /* ── TOP ANTIGRAVITY CHROME BAR ────────────────────────────────────────── */
  .topbar {
    height: 44px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 0 10px 0 14px;
    border-bottom: 1px solid var(--line);
    background: var(--bg-side);
    flex-shrink: 0;
    user-select: none;
    cursor: grab;
  }
  .topbar-left {
    display: flex;
    align-items: center;
    gap: 10px;
    min-width: 0;
  }
  .orb {
    width: 18px;
    height: 18px;
    border-radius: 50%;
    background: var(--accent);
    border: 1px solid var(--line-strong);
    flex-shrink: 0;
  }
  .crumb {
    display: flex;
    align-items: center;
    gap: 7px;
    font-size: 13px;
    font-weight: 600;
    color: var(--text);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .crumb-sep { color: #475569; }
  .crumb-sub { color: var(--muted); font-weight: 500; }
  .busy-dot {
    width: 8px; height: 8px; border-radius: 50%;
    background: var(--emerald);
    display: none;
    animation: pulse 1.2s ease-in-out infinite;
  }
  .busy-dot.active { display: inline-block; }
  @keyframes pulse { 0%, 100% { opacity: 0.45; transform: scale(0.85); } 50% { opacity: 1; transform: scale(1.1); } }

  .topbar-right {
    display: flex;
    align-items: center;
    gap: 6px;
    cursor: default;
  }
  .tb-pill {
    height: 28px;
    padding: 0 11px;
    border-radius: 999px;
    border: 1px solid var(--line);
    background: var(--pill-bg);
    color: var(--text);
    font-family: inherit;
    font-size: 11.5px;
    font-weight: 600;
    cursor: pointer;
    display: inline-flex;
    align-items: center;
    gap: 6px;
  }
  .tb-pill:hover { background: var(--pill-hover); color: var(--text); }
  .tb-pill.active { border-color: var(--accent); background: var(--accent); color: var(--accent-ink); }
  .tb-pill.ctrl-on { border-color: rgba(52, 211, 153, 0.55); background: rgba(16, 185, 129, 0.18); color: #6EE7B7; }

  .win-btn {
    width: 30px;
    height: 28px;
    border-radius: 7px;
    border: none;
    background: transparent;
    color: #94A3B8;
    font-size: 13px;
    font-weight: 600;
    cursor: pointer;
    display: inline-flex;
    align-items: center;
    justify-content: center;
  }
  .win-btn:hover { background: rgba(255, 255, 255, 0.10); color: #FFFFFF; }
  .win-btn.close:hover { background: rgba(239, 68, 68, 0.85); color: #FFFFFF; }

  /* ── WORKSPACE SPLIT BODY ──────────────────────────────────────────────── */
  .workspace {
    flex: 1;
    min-height: 0;
    display: grid;
    grid-template-columns: 244px minmax(0, 1fr);
    background: var(--bg-app);
  }
  .workspace.no-sidebar { grid-template-columns: minmax(0, 1fr); }
  .workspace.no-sidebar .sidebar { display: none; }

  /* ── LEFT ANTIGRAVITY SIDEBAR ──────────────────────────────────────────── */
  .sidebar {
    background: var(--bg-side);
    border-right: 1px solid var(--line);
    display: flex;
    flex-direction: column;
    min-height: 0;
    padding: 10px 9px 10px;
    gap: 8px;
  }

  .side-nav {
    display: flex;
    flex-direction: column;
    gap: 3px;
  }
  .side-item {
    width: 100%;
    height: 33px;
    padding: 0 10px;
    border-radius: 8px;
    border: 1px solid transparent;
    background: transparent;
    color: var(--text);
    font-family: inherit;
    font-size: 12.5px;
    font-weight: 500;
    cursor: pointer;
    display: flex;
    align-items: center;
    justify-content: space-between;
    text-align: left;
  }
  .side-item:hover { background: var(--pill-bg); color: var(--text); }
  .side-item.active { background: var(--pill-hover); border-color: var(--line-strong); color: var(--text); font-weight: 600; }
  .side-item-l { display: flex; align-items: center; gap: 9px; min-width: 0; }
  .side-ic { font-size: 13px; width: 16px; text-align: center; opacity: 0.9; }
  .side-badge {
    font-size: 10.5px;
    padding: 1px 6px;
    border-radius: 999px;
    background: var(--pill-bg);
    color: var(--text);
    font-weight: 700;
  }

  .search {
    width: 100%;
    height: 30px;
    border-radius: 8px;
    border: 1px solid var(--line);
    background: var(--bg-card);
    color: var(--text);
    font-family: inherit;
    font-size: 12px;
    padding: 0 9px;
    outline: none;
  }
  .search:focus { border-color: var(--accent); }

  .sec-hdr {
    display: flex;
    align-items: center;
    justify-content: space-between;
    font-size: 11px;
    font-weight: 600;
    color: #64748B;
    padding: 4px 6px 2px;
  }

  .thread-scroll {
    flex: 1;
    min-height: 0;
    overflow-y: auto;
    display: flex;
    flex-direction: column;
    gap: 2px;
    padding-right: 2px;
  }
  .thread-row {
    width: 100%;
    padding: 7px 8px;
    border-radius: 8px;
    border: 1px solid transparent;
    background: transparent;
    color: var(--text);
    text-align: left;
    cursor: pointer;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    font-family: inherit;
  }
  .thread-row:hover { background: var(--pill-bg); }
  .thread-row.running { background: rgba(52, 211, 153, 0.08); border-color: rgba(52, 211, 153, 0.25); }
  .thread-row.selected { background: var(--pill-hover); border-color: var(--line-strong); color: var(--text); font-weight: 600; }
  .thread-title {
    font-size: 12px;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    flex: 1;
  }
  .thread-age { font-size: 10.5px; color: #64748B; flex-shrink: 0; }
  .run-dots { color: var(--emerald); font-weight: 700; font-size: 11px; flex-shrink: 0; }

  .side-footer {
    border-top: 1px solid var(--line);
    padding-top: 8px;
    display: flex;
    flex-direction: column;
    gap: 3px;
  }
  .clear-link {
    background: none; border: none; color: #64748B; font-size: 11px; cursor: pointer; font-family: inherit;
  }
  .clear-link:hover { color: #FCA5A5; }

  /* ── MAIN WORKSPACE CONTENT ────────────────────────────────────────────── */
  .main {
    display: flex;
    flex-direction: column;
    min-width: 0;
    min-height: 0;
    background: var(--bg-main);
    position: relative;
  }

  .view-panel { display: none; flex: 1; min-height: 0; flex-direction: column; }
  .view-panel.active { display: flex; }

  /* ── CHAT STREAM & WORKED ACCORDIONS ───────────────────────────────────── */
  .chat-scroll {
    flex: 1;
    min-height: 0;
    overflow-y: auto;
    padding: 20px 28px 18px;
    display: flex;
    flex-direction: column;
    gap: 16px;
  }
  .chat-container {
    width: 100%;
    max-width: 820px;
    margin: 0 auto;
    display: flex;
    flex-direction: column;
    gap: 18px;
  }

  .empty-state {
    margin: 44px auto;
    max-width: 540px;
    text-align: center;
    padding: 28px 24px;
    border-radius: 18px;
    border: 1px solid var(--line);
    background: rgba(255, 255, 255, 0.025);
  }
  .empty-state h2 { margin: 8px 0 8px; font-size: 19px; font-weight: 700; }
  .empty-state p { margin: 0 0 14px; font-size: 13px; color: var(--muted); line-height: 1.5; }
  .chip-row { display: flex; flex-wrap: wrap; justify-content: center; gap: 7px; }
  .chip {
    padding: 6px 11px;
    border-radius: 999px;
    border: 1px solid var(--line);
    background: var(--pill-bg);
    color: var(--text);
    font-size: 11.5px;
    cursor: pointer;
    font-family: inherit;
  }
  .chip:hover { border-color: var(--line-strong); background: var(--pill-hover); }

  .turn { display: flex; flex-direction: column; gap: 8px; flex-shrink: 0; }
  .user-bubble {
    align-self: flex-end;
    max-width: 88%;
    height: auto;
    flex-shrink: 0;
    overflow: visible;
    background: var(--pill-hover);
    border: 1px solid var(--line-strong);
    border-radius: 16px 16px 4px 16px;
    padding: 11px 15px;
    font-size: 13.5px;
    line-height: 1.5;
    color: var(--text);
    white-space: pre-wrap;
    overflow-wrap: anywhere;
    word-break: break-word;
  }

  .step-accordion {
    border-radius: 10px;
    border: 1px solid var(--line);
    background: rgba(255, 255, 255, 0.025);
    overflow: hidden;
  }
  .step-acc-hdr {
    width: 100%;
    padding: 8px 12px;
    border: none;
    background: transparent;
    color: var(--muted);
    font-family: inherit;
    font-size: 12px;
    font-weight: 500;
    cursor: pointer;
    display: flex;
    align-items: center;
    justify-content: space-between;
  }
  .step-acc-hdr:hover { color: var(--text); background: var(--pill-bg); }
  .step-acc-body {
    display: none;
    padding: 8px 12px 10px;
    border-top: 1px solid var(--line);
    font-size: 11.5px;
    color: var(--muted);
    line-height: 1.5;
  }
  .step-accordion.open .step-acc-body { display: block; }
  .act-row { display: flex; flex-wrap: wrap; gap: 5px; margin-top: 5px; }
  .act-pill {
    font-size: 10.5px;
    padding: 2px 8px;
    border-radius: 6px;
    border: 1px solid var(--line-strong);
    background: var(--pill-bg);
    color: var(--text);
  }

  .assistant-msg {
    font-size: 13.5px;
    line-height: 1.62;
    color: var(--text);
    padding: 2px 4px;
    white-space: pre-wrap;
  }
  .shot-box {
    margin-top: 6px;
    max-width: 440px;
    border-radius: 10px;
    overflow: hidden;
    border: 1px solid var(--line);
    cursor: pointer;
  }
  .shot-box img { width: 100%; display: block; }
  .turn-foot {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    color: #64748B;
    font-size: 11px;
  }
  .save-macro-btn {
    padding: 3px 9px;
    border-radius: 6px;
    border: 1px solid var(--line);
    background: rgba(255, 255, 255, 0.04);
    color: #94A3B8;
    font-size: 11px;
    cursor: pointer;
    font-family: inherit;
  }
  .save-macro-btn:hover { color: #FFFFFF; border-color: var(--line-strong); }

  /* ── FLOATING ANTIGRAVITY COMPOSER (SCREENSHOT 2 & 3) ──────────────────── */
  .composer-wrap {
    padding: 8px 28px 16px;
    position: relative;
  }
  .composer-inner {
    max-width: 820px;
    margin: 0 auto;
    position: relative;
  }
  .dict-strip {
    display: none;
    align-items: center;
    justify-content: space-between;
    padding: 6px 12px;
    margin-bottom: 6px;
    border-radius: 10px;
    border: 1px solid rgba(239, 68, 68, 0.35);
    background: rgba(239, 68, 68, 0.10);
    font-size: 11.5px;
    color: #FECACA;
  }
  .dict-strip.active { display: flex; }

  .harness-strip {
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 0 4px 6px;
    font-size: 12px;
    color: var(--muted);
  }
  .harness-item {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    color: var(--muted);
    user-select: none;
  }
  .harness-btn {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    background: transparent;
    border: 1px solid transparent;
    border-radius: 7px;
    padding: 3px 8px;
    color: var(--text);
    font-family: inherit;
    font-size: 12px;
    font-weight: 500;
    cursor: pointer;
    max-width: 340px;
  }
  .harness-btn:hover { background: var(--pill-bg); border-color: var(--line); }
  .harness-btn span#wsLabel { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

  .composer-box {
    border-radius: 16px;
    border: 1px solid var(--line-strong);
    background: var(--composer-bg);
    padding: 12px 14px 10px;
    display: flex;
    flex-direction: column;
    gap: 10px;
  }
  .composer-box:focus-within { border-color: var(--accent); }
  .composer-box textarea {
    width: 100%;
    min-height: 28px;
    max-height: 340px;
    resize: none;
    overflow-y: auto;
    border: none;
    outline: none;
    background: transparent;
    color: var(--text);
    font-family: inherit;
    font-size: 13.5px;
    line-height: 1.48;
  }
  .composer-bar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
  }
  .comp-left, .comp-right {
    display: flex;
    align-items: center;
    gap: 7px;
  }

  .plus-btn {
    width: 28px; height: 28px; border-radius: 8px;
    border: 1px solid transparent;
    background: transparent;
    color: #94A3B8;
    font-size: 16px;
    cursor: pointer;
  }
  .plus-btn:hover { background: rgba(255, 255, 255, 0.08); color: #FFFFFF; }

  .sel-pill {
    height: 28px;
    padding: 0 10px;
    border-radius: 8px;
    border: 1px solid var(--line);
    background: var(--pill-bg);
    color: var(--text);
    font-family: inherit;
    font-size: 12px;
    font-weight: 500;
    cursor: pointer;
    display: inline-flex;
    align-items: center;
    gap: 6px;
  }
  .sel-pill:hover { background: var(--pill-hover); color: var(--text); }
  .sparkle { color: var(--text); font-size: 12px; }

  .mic-circle {
    width: 30px; height: 30px; border-radius: 50%;
    border: 1px solid var(--line-strong);
    background: var(--pill-bg);
    color: var(--text);
    cursor: pointer;
    font-size: 13px;
    display: inline-flex; align-items: center; justify-content: center;
  }
  .mic-circle:hover { background: var(--pill-hover); }
  .mic-circle.active {
    border-color: rgba(248, 113, 113, 0.85);
    background: #DC2626;
    color: #FFFFFF;
  }

  .send-circle {
    width: 30px; height: 30px; border-radius: 50%;
    border: none;
    background: var(--accent);
    color: var(--accent-ink);
    font-size: 14px;
    font-weight: 700;
    cursor: pointer;
    display: inline-flex; align-items: center; justify-content: center;
  }
  .send-circle:hover { opacity: 0.88; }
  .send-circle:disabled { opacity: 0.45; cursor: wait; }

  /* ── POPOVERS (MODEL PICKER / PERMISSION PICKER MATCHING SCREENSHOT 2) ───── */
  .popover {
    display: none;
    position: absolute;
    bottom: 58px;
    width: 310px;
    max-height: 360px;
    overflow-y: auto;
    border-radius: 14px;
    border: 1px solid var(--line-strong);
    background: var(--bg-elev);
    box-shadow: 0 20px 50px rgba(0, 0, 0, 0.45);
    padding: 8px;
    z-index: 200;
  }
  .popover.open { display: block; }
  .popover.left { left: 0; width: 328px; overflow: visible; max-height: none; }
  .popover-scroll { max-height: 310px; overflow-y: auto; }
  .popover.effort-sub {
    left: 336px;
    bottom: 132px;
    width: 176px;
    max-height: none;
    overflow: visible;
  }
  .popover.right { right: 56px; width: 228px; }
  .refresh-mini {
    background: none; border: none; color: #94A3B8; cursor: pointer;
    font-size: 13px; padding: 1px 5px; border-radius: 5px;
  }
  .refresh-mini:hover { background: rgba(255,255,255,0.09); color: #FFFFFF; }
  .cli-dot {
    font-size: 10px; padding: 1px 6px; border-radius: 999px; font-weight: 600;
  }
  .cli-dot.on { background: rgba(52, 211, 153, 0.16); color: #6EE7B7; }
  .cli-dot.off { background: rgba(255, 255, 255, 0.06); color: #64748B; }
  .agent-pill {
    height: 30px; padding: 0 13px; border-radius: 999px;
    border: 1px solid var(--line-strong);
    background: var(--pill-bg);
    color: var(--text); font-family: inherit; font-size: 12px; font-weight: 700;
    cursor: pointer; display: inline-flex; align-items: center; gap: 6px;
  }
  .agent-pill:hover { background: var(--pill-hover); }
  .agent-pill.active {
    border-color: var(--accent);
    background: var(--accent);
    color: var(--accent-ink);
  }
  .pop-title {
    font-size: 11px; font-weight: 700; color: #64748B;
    padding: 4px 8px 6px;
    display: flex; justify-content: space-between; align-items: center;
  }
  .pop-item {
    width: 100%;
    padding: 8px 10px;
    border-radius: 9px;
    border: none;
    background: transparent;
    color: var(--text);
    font-family: inherit;
    font-size: 12.5px;
    cursor: pointer;
    display: flex;
    align-items: center;
    justify-content: space-between;
    text-align: left;
    gap: 8px;
  }
  .pop-item:hover { background: var(--pill-bg); }
  .pop-item.selected { background: var(--pill-hover); color: var(--text); font-weight: 600; }
  .pop-meta { font-size: 10.5px; color: #64748B; }
  .pop-div { height: 1px; background: var(--line); margin: 6px 4px; }

  /* ── FULL-PAGE PLUGINS HUB (MATCHING SCREENSHOT 1) ─────────────────────── */
  .hub-page {
    flex: 1;
    min-height: 0;
    overflow-y: auto;
    padding: 26px 36px 36px;
  }
  .hub-inner { max-width: 920px; margin: 0 auto; display: flex; flex-direction: column; gap: 20px; }
  .hub-hdr {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
  }
  .hub-hdr h1 { margin: 0; font-size: 21px; font-weight: 700; }
  .seg-tabs {
    display: inline-flex;
    padding: 3px;
    border-radius: 999px;
    border: 1px solid var(--line);
    background: rgba(255, 255, 255, 0.035);
    gap: 2px;
  }
  .seg-tab {
    height: 28px;
    padding: 0 14px;
    border-radius: 999px;
    border: none;
    background: transparent;
    color: var(--muted);
    font-family: inherit;
    font-size: 12px;
    font-weight: 600;
    cursor: pointer;
  }
  .seg-tab.active { background: rgba(255, 255, 255, 0.12); color: #FFFFFF; }

  .hub-search-row { display: flex; gap: 10px; align-items: center; }
  .hub-search {
    flex: 1;
    height: 36px;
    border-radius: 999px;
    border: 1px solid var(--line);
    background: rgba(255, 255, 255, 0.04);
    color: var(--text);
    padding: 0 16px;
    font-family: inherit;
    font-size: 13px;
    outline: none;
  }
  .hub-search:focus { border-color: rgba(56, 189, 248, 0.55); }

  .featured-banner {
    display: grid;
    grid-template-columns: 1.15fr 1fr;
    border-radius: 16px;
    border: 1px solid var(--line);
    background: linear-gradient(125deg, #101A3B 0%, #0E1528 52%, #111827 100%);
    overflow: hidden;
    min-height: 185px;
  }
  .feat-tiles {
    padding: 22px;
    display: grid;
    grid-template-columns: repeat(3, 48px);
    gap: 14px;
    align-content: center;
    justify-content: center;
    background: radial-gradient(circle at 30% 40%, rgba(56, 189, 248, 0.22), transparent 65%);
  }
  .feat-icon {
    width: 48px; height: 48px; border-radius: 12px;
    border: 1px solid rgba(255, 255, 255, 0.14);
    background: rgba(9, 13, 24, 0.85);
    display: flex; align-items: center; justify-content: center;
    font-weight: 800; font-size: 16px; color: #E2E8F0;
  }
  .feat-info {
    padding: 24px 26px;
    display: flex;
    flex-direction: column;
    justify-content: center;
    gap: 8px;
  }
  .feat-tag { font-size: 11px; color: #7DD3FC; font-weight: 600; text-transform: uppercase; letter-spacing: 0.04em; }
  .feat-info h2 { margin: 0; font-size: 18px; }
  .feat-info p { margin: 0; font-size: 12.5px; color: var(--muted); line-height: 1.45; }

  .plug-grid {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 12px;
  }
  .plug-tile {
    border-radius: 12px;
    border: 1px solid var(--line);
    background: rgba(255, 255, 255, 0.025);
    padding: 13px 15px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
  }
  .plug-tile:hover { border-color: var(--line-strong); background: rgba(255, 255, 255, 0.04); }
  .plug-tile-l { display: flex; align-items: center; gap: 12px; min-width: 0; }
  .plug-avatar {
    width: 36px; height: 36px; border-radius: 9px;
    display: flex; align-items: center; justify-content: center;
    font-weight: 800; font-size: 14px; color: #0B0F1A;
    flex-shrink: 0;
  }
  .plug-tile-txt { min-width: 0; }
  .plug-tile-name { font-size: 13px; font-weight: 650; color: var(--text); }
  .plug-tile-desc {
    font-size: 11.5px; color: var(--muted);
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 250px;
  }

  .btn {
    height: 30px; padding: 0 12px; border-radius: 8px;
    border: 1px solid var(--line); background: var(--pill-bg);
    color: var(--text); font-family: inherit; font-size: 12px; font-weight: 600;
    cursor: pointer;
  }
  .btn:hover { background: var(--pill-hover); }
  .btn-primary {
    border-color: var(--accent);
    background: var(--accent);
    color: var(--accent-ink);
  }
  .btn-primary:hover { opacity: 0.88; }
  .btn-danger:hover { border-color: rgba(248, 113, 113, 0.5); color: #FCA5A5; }

  .custom-plug-form {
    border-radius: 14px; border: 1px solid var(--line);
    background: rgba(255, 255, 255, 0.03);
    padding: 16px; display: none; flex-direction: column; gap: 9px;
  }
  .custom-plug-form.open { display: flex; }
  .custom-plug-form input, .custom-plug-form textarea {
    width: 100%; border-radius: 8px; border: 1px solid var(--line);
    background: var(--composer-bg); color: var(--text);
    padding: 8px 10px; font-family: inherit; font-size: 12px; outline: none;
  }

  .lightbox {
    display: none; position: fixed; inset: 0; background: rgba(2, 6, 23, 0.92);
    z-index: 90; align-items: center; justify-content: center; padding: 20px;
  }
  .lightbox.open { display: flex; }
  .lightbox img { max-width: 96%; max-height: 92%; border-radius: 12px; border: 1px solid var(--line); }

  ::-webkit-scrollbar { width: 6px; height: 6px; }
  ::-webkit-scrollbar-thumb { background: rgba(255, 255, 255, 0.16); border-radius: 999px; }
</style>
</head>
<body>
<div class="app-frame">
  <div class="topbar" id="dragHeader">
    <div class="topbar-left">
      <div class="orb"></div>
      <div class="crumb">
        <span id="brandTitle">Veil</span>
        <span class="crumb-sep">/</span>
        <span class="crumb-sub" id="crumbView">Workspace Chat</span>
        <span class="busy-dot" id="busyDot"></span>
      </div>
    </div>
    <div class="topbar-right">
      <button class="tb-pill" id="styleBtn" onclick="dashBridge.on_cycle_style()" title="Switch Veil appearance style (Obsidian / Paper Light / Midnight / OLED)">🎨 Obsidian</button>
      <button class="tb-pill" id="copyChatBtn" onclick="copyEntireChat()" title="Copy entire chat transcript">Copy Chat</button>
      <button class="tb-pill" id="browserBtn" onclick="dashBridge.on_toggle_browser_pane()">Veil Browser</button>
      <button class="tb-pill" onclick="toggleSidebar()" title="Toggle Sidebar">◫</button>
      <button class="win-btn" onclick="dashBridge.on_minimize()" title="Minimize">─</button>
      <button class="win-btn" id="maxBtn" onclick="dashBridge.on_toggle_maximize()" title="Maximize">□</button>
      <button class="win-btn close" onclick="dashBridge.on_close()" title="Hide">✕</button>
    </div>
  </div>

  <div class="workspace" id="workspaceRoot">
    <aside class="sidebar">
      <div class="side-nav">
        <button class="side-item" onclick="startNewChat()">
          <span class="side-item-l"><span class="side-ic">+</span>New Conversation</span>
        </button>
        <button class="side-item active" id="navChat" onclick="switchView('chat')">
          <span class="side-item-l"><span class="side-ic">💬</span>Workspace</span>
        </button>
        <button class="side-item" id="navAutomations" onclick="switchView('automations')">
          <span class="side-item-l"><span class="side-ic">⏱</span>Automations</span>
          <span class="side-badge" id="macroCount">0</span>
        </button>
        <button class="side-item" id="navPlugins" onclick="switchView('plugins')">
          <span class="side-item-l"><span class="side-ic">⌘</span>Plugins</span>
          <span class="side-badge" id="plugCount">0</span>
        </button>
        <button class="side-item" id="navContext" onclick="switchView('context')">
          <span class="side-item-l"><span class="side-ic">🪪</span>Personal Context</span>
        </button>
      </div>

      <input class="search" id="searchInput" placeholder="Search conversations…" oninput="renderChat()" />

      <div id="runningSection" style="display:none;">
        <div class="sec-hdr"><span>Running</span></div>
        <div id="runningList"></div>
      </div>

      <div class="sec-hdr">
        <span>Idle</span>
        <button class="clear-link" onclick="dashBridge.on_clear()">Clear</button>
      </div>
      <div class="thread-scroll" id="idleList"></div>

      <div class="side-footer">
        <button class="side-item" onclick="dashBridge.on_open_settings()">
          <span class="side-item-l"><span class="side-ic">⚙</span>Settings</span>
        </button>
        <div style="font-size:10.5px; color:var(--muted); opacity:0.68; padding:6px 10px 2px;">Developed by Zymore Technologies (Jay Mehta)</div>
      </div>
    </aside>

    <main class="main">
      <!-- ── CHAT WORKSPACE VIEW ──────────────────────────────────────────── -->
      <section class="view-panel active" id="viewChat">
        <div class="chat-scroll" id="chatScroll">
          <div class="chat-container" id="chatList"></div>
        </div>

        <div class="composer-wrap">
          <div class="composer-inner">
            <!-- Model Switcher Popover + Thinking Effort Submenu (Screenshot) -->
            <div class="popover left" id="modelPopover" onclick="event.stopPropagation()">
              <div class="pop-title">
                <span>Model &amp; Connected CLIs</span>
                <button class="refresh-mini" title="Refresh detected CLIs" onclick="dashBridge.on_refresh_models()">↻</button>
              </div>
              <div class="popover-scroll" id="modelList"></div>
            </div>
            <div class="popover effort-sub" id="effortPopover" onclick="event.stopPropagation()">
              <div class="pop-title"><span>Thinking effort</span></div>
              <button class="pop-item" id="eff-low" onclick="selectEffort('low')"><span>Low</span><span class="pop-meta" id="effchk-low"></span></button>
              <button class="pop-item" id="eff-medium" onclick="selectEffort('medium')"><span>Medium</span><span class="pop-meta" id="effchk-medium"></span></button>
              <button class="pop-item" id="eff-high" onclick="selectEffort('high')"><span>High</span><span class="pop-meta" id="effchk-high"></span></button>
              <button class="pop-item" id="eff-extra_high" onclick="selectEffort('extra_high')"><span>Extra High</span><span class="pop-meta" id="effchk-extra_high"></span></button>
            </div>
            <!-- Permission Mode Popover -->
            <div class="popover right" id="permPopover" onclick="event.stopPropagation()">
              <div class="pop-title"><span>Execution Safety Mode</span></div>
              <button class="pop-item" onclick="selectPermission('turbo')"><span>⚡ Turbo (Instant)</span><span class="pop-meta">No prompts</span></button>
              <button class="pop-item" onclick="selectPermission('auto')"><span>🛡 Auto (Balanced)</span><span class="pop-meta">Risky gate</span></button>
              <button class="pop-item" onclick="selectPermission('request_review')"><span>🔒 Request Review</span><span class="pop-meta">All steps</span></button>
            </div>
            <!-- Workspace Folder Strip + Popover (Anchored directly above strip) -->
            <div class="harness-wrap" style="position:relative;">
              <div class="popover left" id="wsPopover" onclick="event.stopPropagation()" style="bottom:calc(100% + 6px);left:0;">
                <div class="pop-title">
                  <span>Workspace Folder</span>
                  <button class="refresh-mini" title="Open File Explorer" onclick="pickWorkspaceFolder()">Browse…</button>
                </div>
                <div id="wsActivePath" style="font-size:11px;color:var(--muted);padding:4px 8px 6px;word-break:break-all;">Global / Any Folder</div>
                <button class="pop-item" onclick="pickWorkspaceFolder()" style="font-weight:600;">
                  <span>📂 Open File Explorer…</span><span class="pop-meta">Choose</span>
                </button>
                <div class="popover-scroll" id="wsRecentList"></div>
                <button class="pop-item" onclick="clearWorkspaceFolder()" style="margin-top:4px;border-top:1px solid var(--line);padding-top:8px;">
                  <span>🌐 Global (No folder lock)</span>
                </button>
              </div>

              <div class="harness-strip">
                <span class="harness-item" title="Running locally on this PC">🖥 This Computer</span>
                <button class="harness-btn" id="wsPickerBtn" onclick="togglePopover('wsPopover', event)" title="Select or switch workspace folder">
                  <span>📁</span>
                  <span id="wsLabel">No Workspace</span>
                  <span style="opacity:0.6;">▾</span>
                </button>
                <button class="harness-btn" id="wsBrowseBtn" onclick="pickWorkspaceFolder()" title="Open File Explorer to choose a folder" style="padding:2px 7px;font-size:11px;opacity:0.85;">Browse…</button>
              </div>
            </div>

            <div class="dict-strip" id="dictBanner">
              <span id="dictPreview">🎙 Dictating live into chat composer…</span>
              <button class="btn" style="height:22px;font-size:11px;" onclick="dashBridge.on_toggle_chat_dictation()">Stop Dictation</button>
            </div>

            <div class="composer-box">
              <textarea id="chatInput" rows="2" placeholder="Ask anything, run !cmd terminal command, /plugin, or click the mic to dictate…"></textarea>
              <div class="composer-bar">
                <div class="comp-left">
                  <button class="plus-btn" title="Insert /" onclick="insertSlash()">+</button>
                  <button class="sel-pill" id="modelPickerBtn" onclick="toggleModelPopover(event)">
                    <span class="sparkle">✦</span>
                    <span id="modelLabel">Auto (Smart CLI)</span>
                    <span id="effortChip" style="opacity:0.65;font-size:11px;">Medium</span>
                    <span style="opacity:0.6;">▾</span>
                  </button>
                </div>
                <div class="comp-right">
                  <button class="agent-pill" id="speechBtn" title="Cycle Speech Mode: Speak All / Ask Only / Complete Mute" onclick="cycleSpeechMode()">🔊 Speak All</button>
                  <button class="agent-pill" id="screenShareBtn" title="Cycle Execution Mode: Hybrid (Auto) / Streaming (Screen) / Offline (CLI Only)" onclick="dashBridge.on_cycle_exec_mode()">🔀 Hybrid</button>
                  <button class="agent-pill" id="agentModeBtn" title="Toggle Agent Mode: dictated tasks run autonomously until done" onclick="dashBridge.on_toggle_agent_mode()">⚡ Agent</button>
                  <button class="sel-pill" id="permBtn" onclick="togglePopover('permPopover', event)">
                    <span id="permLabel">🛡 Auto</span>
                    <span style="opacity:0.6;">▾</span>
                  </button>
                  <button class="mic-circle" id="dictateBtn" title="Continuous Live Chat Dictation" onclick="dashBridge.on_toggle_chat_dictation()">🎙</button>
                  <button class="send-circle" id="sendBtn" onclick="submitChat()" title="Send">→</button>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      <!-- ── FULL-PAGE PLUGINS HUB (SCREENSHOT 1) ─────────────────────────── -->
      <section class="view-panel" id="viewPlugins">
        <div class="hub-page">
          <div class="hub-inner">
            <div class="hub-hdr">
              <h1>Plugins</h1>
              <div style="display:flex;align-items:center;gap:10px;">
                <button class="btn btn-primary" onclick="toggleCustomPlugForm()">+ Add Custom CLI Plugin</button>
                <div class="seg-tabs">
                  <button class="seg-tab active" id="segMarket" onclick="setPlugTab('marketplace')">Marketplace</button>
                  <button class="seg-tab" id="segInstalled" onclick="setPlugTab('installed')">Installed</button>
                </div>
              </div>
            </div>

            <div class="custom-plug-form" id="customPlugForm">
              <strong style="font-size:13px;">Create Universal Plugin (Works on Codex, Antigravity, Gemini, OpenAI, OpenRouter &amp; Ollama)</strong>
              <input id="pName" placeholder="Plugin name (e.g. Deploy Status)" />
              <input id="pDesc" placeholder="Short description of when Veil should use it" />
              <input id="pCmd" placeholder="Optional CLI command template (e.g. python tool.py {input})" />
              <textarea id="pInst" rows="3" placeholder="Prompt/skill instructions shared with every attached CLI"></textarea>
              <div style="display:flex;gap:8px;justify-content:flex-end;">
                <button class="btn" onclick="toggleCustomPlugForm(false)">Cancel</button>
                <button class="btn btn-primary" onclick="savePlugin()">Save Plugin</button>
              </div>
            </div>

            <div class="hub-search-row" style="display:flex;gap:8px;align-items:center;">
              <input class="hub-search" id="plugSearch" style="flex:1;" placeholder="Search plugins across Marketplace &amp; Installed…" oninput="renderPlugins()" />
              <input class="hub-search" id="ghMcpInput" style="flex:1.2;" placeholder="GitHub repo URL or npm/uvx MCP (e.g. https://github.com/... or @playwright/mcp@latest)" />
              <button class="btn btn-primary" onclick="installFromGithub()">Install GitHub / MCP</button>
            </div>

            <div id="marketContent">
              <div class="featured-banner" id="featuredBanner">
                <div class="feat-tiles">
                  <div class="feat-icon" style="background:#0EA5E9;color:#082F49;">CDP</div>
                  <div class="feat-icon" style="background:#1E293B;color:#38BDF8;">GIT</div>
                  <div class="feat-icon" style="background:#312E81;color:#A5B4FC;">IDE</div>
                  <div class="feat-icon" style="background:#1F2937;color:#F9A8D4;">UI</div>
                  <div class="feat-icon" style="background:#064E3B;color:#6EE7B7;">SYS</div>
                  <div class="feat-icon" style="background:#3B0764;color:#E9D5FF;">AI</div>
                </div>
                <div class="feat-info">
                  <span class="feat-tag">Featured Veil Pack</span>
                  <h2>Chrome DevTools CDP &amp; Universal CLI Hub</h2>
                  <p>Attach DOM/ARIA fast-path browser automation plus reusable slash commands across Codex CLI, Google Antigravity, Gemini, and Ollama.</p>
                  <div style="margin-top:6px;">
                    <button class="btn btn-primary" onclick="installPack('chrome-cdp')">Install Featured Pack</button>
                  </div>
                </div>
              </div>
              <div class="sec-hdr" style="margin-top:18px;font-size:12px;"><span>Recommended Packs</span></div>
              <div class="plug-grid" id="marketGrid"></div>
            </div>

            <div id="installedContent" style="display:none;">
              <div class="plug-grid" id="installedGrid"></div>
            </div>
          </div>
        </div>
      </section>

      <!-- ── AUTOMATIONS / ZERO-LLM MACROS VIEW ───────────────────────────── -->
      <section class="view-panel" id="viewAutomations">
        <div class="hub-page">
          <div class="hub-inner">
            <div class="hub-hdr">
              <h1>Automations &amp; Recorded Macros</h1>
              <button class="btn btn-primary" onclick="saveLastAsMacro()">+ Save Last Workflow as Macro</button>
            </div>
            <p style="margin:0;color:var(--muted);font-size:12.5px;">Deterministic zero-LLM workflows recorded from Veil sessions. Trigger anytime via <code>/macro &lt;name&gt;</code>, voice <code>"run macro &lt;name&gt;"</code>, or click Run below.</p>
            <div class="plug-grid" id="macroGrid"></div>
          </div>
        </div>
      </section>

      <!-- ── PERSONAL CONTEXT & AUTOFILL PROFILE VIEW ─────────────────────── -->
      <section class="view-panel" id="viewContext">
        <div class="hub-page">
          <div class="hub-inner">
            <div class="hub-hdr">
              <h1>Personal Context &amp; Autofill Profile</h1>
              <button class="btn btn-primary" onclick="savePersonalContext()">Save Context</button>
            </div>
            <p style="margin:0 0 12px 0;color:var(--muted);font-size:12.5px;">Shared across every attached CLI (Codex, Antigravity, Claude, OpenCode, Gemini) so forms autofill automatically without asking you for every detail.</p>
            <div class="custom-plug-form" style="display:flex;">
              <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;">
                <input id="ctxFirstName" placeholder="First Name (e.g. Jay)" oninput="scheduleContextAutoSave()" />
                <input id="ctxLastName" placeholder="Last Name (e.g. Mehta)" oninput="scheduleContextAutoSave()" />
                <input id="ctxEmail" placeholder="Email Address" oninput="scheduleContextAutoSave()" />
                <input id="ctxPhone" placeholder="Phone Number" oninput="scheduleContextAutoSave()" />
              </div>
              <textarea id="ctxNotes" rows="5" placeholder="Personal context window (role, company, preferences, addresses, bio, etc.)" oninput="scheduleContextAutoSave()"></textarea>
              <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;">
                <label style="font-size:12px;color:var(--muted);">Voice Narration Mode:
                  <select id="ctxSpeechMode" onchange="selectSpeechMode(this.value)" style="margin-left:6px;background:var(--composer-bg);color:var(--text);border:1px solid var(--line-strong);border-radius:8px;padding:4px 8px;">
                    <option value="all">Full Conversation (Speak all actions)</option>
                    <option value="questions_only">Ask Only (Silent actions, speak questions)</option>
                    <option value="silent">Complete Mute (Silent execution)</option>
                  </select>
                </label>
                <span id="ctxSavedHint" style="font-size:12px;color:#34D399;"></span>
              </div>
            </div>
            <div style="margin-top:16px;">
              <div class="sec-hdr" style="padding:0;margin-bottom:8px;"><span>Agentic RAG Memory Search (SurrealDB)</span></div>
              <div style="display:flex;gap:8px;margin-bottom:10px;">
                <input id="memSearchInput" class="hub-search" style="flex:1;" placeholder="Search Veil's long-term SurrealDB memory &amp; past episodes…" oninput="scheduleMemSearch(this.value)" />
                <button class="btn" onclick="if(dashBridge && dashBridge.on_search_memory) dashBridge.on_search_memory(document.getElementById('memSearchInput').value)">Search</button>
              </div>
              <div id="memResultsList" style="display:flex;flex-direction:column;gap:6px;"></div>
            </div>
          </div>
        </div>
      </section>
    </main>
  </div>
</div>

<div class="lightbox" id="lightbox" onclick="this.classList.remove('open')">
  <img id="lightboxImg" src="" alt="Screenshot" />
</div>

<script>
  let entries = [];
  let threadMessages = [];
  let memoryThreads = [];
  let activeThreadId = '';
  let plugins = [];
  let catalog = [];
  let macros = [];
  let activeTasks = [];
  let agentName = 'Veil';
  let currentView = 'chat';
  let plugTab = 'marketplace';
  let isBusy = false;
  let browserVisible = false;
  let browserCtrlAllowed = false;
  let chatDictating = false;
  let modelState = { provider: 'auto', model: '', fast_model: '', permission_mode: 'auto', thinking_effort: 'medium', agent_mode: false, share_screen: true, exec_mode: 'hybrid', statuses: [] };
  let discoveredModels = [
    { provider: 'auto', model: '', title: 'Auto (Best Available CLI)', sub: 'Refreshing installed CLIs…', available: true, supports_effort: true }
  ];

  const EFFORT_LABELS = { low: 'Low', medium: 'Medium', high: 'High', extra_high: 'Extra High' };

  function setDiscoveredModels(list) {
    if (Array.isArray(list) && list.length) {
      discoveredModels = list;
      renderModelPopover();
    }
  }

  function esc(s) {
    return String(s || '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  // Safe escaping for strings embedded inside single-quoted JS inline onclick handlers (handles Windows '\\' paths).
  function escJs(s) {
    return esc(
      String(s || '')
        .replace(/\\/g, '\\\\')
        .replace(/'/g, "\\'")
        .replace(/\r/g, '\\r')
        .replace(/\n/g, '\\n')
    );
  }

  function applyUiStyle(style) {
    const s = ['obsidian', 'paper', 'midnight', 'contrast'].includes(style) ? style : 'obsidian';
    document.documentElement.setAttribute('data-style', s);
    const btn = document.getElementById('styleBtn');
    const labels = {
      obsidian: '🎨 Obsidian',
      paper: '☀️ Paper Light',
      midnight: '🌑 Midnight',
      contrast: '⬛ OLED Mono'
    };
    if (btn) btn.textContent = labels[s] || '🎨 Obsidian';
  }

  function setAgentName(name, logoUrl) {
    agentName = name || 'Veil';
    document.getElementById('brandTitle').textContent = agentName;
    if (logoUrl) {
      document.querySelectorAll('.orb').forEach(el => {
        el.style.background = `url(${logoUrl}) center/cover no-repeat`;
        el.style.border = 'none';
      });
    }
  }

  function setWindowMaximized(isMax) {
    const b = document.getElementById('maxBtn');
    if (b) b.textContent = isMax ? '❐' : '□';
  }

  function toggleSidebar() {
    document.getElementById('workspaceRoot').classList.toggle('no-sidebar');
  }

  function switchView(view) {
    currentView = view;
    ['chat', 'plugins', 'automations', 'context'].forEach(v => {
      document.getElementById('view' + v.charAt(0).toUpperCase() + v.slice(1)).classList.toggle('active', v === view);
    });
    document.getElementById('navChat').classList.toggle('active', view === 'chat');
    document.getElementById('navPlugins').classList.toggle('active', view === 'plugins');
    document.getElementById('navAutomations').classList.toggle('active', view === 'automations');
    document.getElementById('navContext').classList.toggle('active', view === 'context');
    const labels = { chat: 'Workspace Chat', plugins: 'Plugins', automations: 'Automations & Macros', context: 'Personal Context' };
    document.getElementById('crumbView').textContent = labels[view] || 'Workspace';
  }

  let currentSpeechMode = 'all';
  const SPEECH_MODE_META = {
    all: '🔊 Speak All',
    questions_only: '💬 Ask Only',
    silent: '🔇 Mute'
  };

  function setMemoryThreads(threads, activeTid) {
    memoryThreads = threads || [];
    if (activeTid !== undefined) activeThreadId = activeTid || '';
    renderThreads();
  }

  function setThreadMessages(msgs, activeTid) {
    threadMessages = Array.isArray(msgs) ? msgs : [];
    if (activeTid !== undefined) activeThreadId = activeTid || '';
    renderThreads();
    renderChat();
  }

  let _memSearchTimer = null;
  function scheduleMemSearch(val) {
    if (_memSearchTimer) clearTimeout(_memSearchTimer);
    _memSearchTimer = setTimeout(() => {
      if (dashBridge && dashBridge.on_search_memory) dashBridge.on_search_memory(val || '');
    }, 200);
  }

  function setMemoryResults(hits) {
    const host = document.getElementById('memResultsList');
    if (!host) return;
    if (!hits || !hits.length) {
      host.innerHTML = '<div style="font-size:12px;color:var(--muted);">No matching memories found yet.</div>';
      return;
    }
    host.innerHTML = '';
    for (const h of hits) {
      const card = document.createElement('div');
      card.style.cssText = 'padding:8px 10px;border-radius:10px;background:rgba(255,255,255,0.04);border:1px solid var(--line-strong);font-size:12px;';
      const hdr = document.createElement('div');
      hdr.style.cssText = 'display:flex;justify-content:space-between;align-items:center;color:var(--muted);font-size:11px;margin-bottom:3px;gap:8px;';
      const left = document.createElement('span');
      left.textContent = `${h.kind || 'memory'} · score ${h.score ?? ''}`;
      const right = document.createElement('span');
      right.style.cssText = 'display:flex;align-items:center;gap:8px;';
      const ts = document.createElement('span');
      ts.textContent = h.timestamp || '';
      right.appendChild(ts);
      if (h.key) {
        const delBtn = document.createElement('button');
        delBtn.className = 'btn';
        delBtn.style.cssText = 'height:18px;padding:0 6px;font-size:10px;color:#FCA5A5;';
        delBtn.textContent = 'Delete';
        delBtn.addEventListener('click', () => {
          if (dashBridge && dashBridge.on_delete_memory) {
            dashBridge.on_delete_memory(String(h.kind || ''), String(h.key || ''));
          }
          card.remove();
        });
        right.appendChild(delBtn);
      }
      hdr.appendChild(left);
      hdr.appendChild(right);
      const body = document.createElement('div');
      body.textContent = h.text || '';
      card.appendChild(hdr);
      card.appendChild(body);
      host.appendChild(card);
    }
  }

  function selectThread(tid) {
    activeThreadId = tid || '';
    renderThreads();
    if (dashBridge && dashBridge.on_select_thread) {
      dashBridge.on_select_thread(activeThreadId);
    }
    switchView('chat');
  }

  function setSpeechModeUI(mode) {
    currentSpeechMode = (mode && SPEECH_MODE_META[mode]) ? mode : 'all';
    const btn = document.getElementById('speechBtn');
    if (btn) {
      btn.textContent = SPEECH_MODE_META[currentSpeechMode];
      btn.classList.toggle('active', currentSpeechMode !== 'all');
    }
    const sel = document.getElementById('ctxSpeechMode');
    if (sel) sel.value = currentSpeechMode;
  }

  function selectSpeechMode(mode) {
    setSpeechModeUI(mode);
    if (dashBridge && dashBridge.on_select_speech_mode) {
      dashBridge.on_select_speech_mode(currentSpeechMode);
    }
  }

  function cycleSpeechMode() {
    const order = ['all', 'questions_only', 'silent'];
    const next = order[(order.indexOf(currentSpeechMode) + 1) % order.length];
    selectSpeechMode(next);
  }

  window._ctxHydrated = false;
  function setContextState(ctx) {
    if (!ctx) return;
    document.getElementById('ctxFirstName').value = ctx.first_name || '';
    document.getElementById('ctxLastName').value = ctx.last_name || '';
    document.getElementById('ctxEmail').value = ctx.email || '';
    document.getElementById('ctxPhone').value = ctx.phone || '';
    document.getElementById('ctxNotes').value = ctx.personal_context || '';
    setSpeechModeUI(ctx.speech_mode || 'all');
    window._ctxHydrated = true;
    const onboardModal = document.getElementById('onboardingModal');
    if (onboardModal) {
      const nickInput = document.getElementById('onboardNickname');
      const telCheck = document.getElementById('onboardTelemetry');
      if (nickInput && !nickInput.value) nickInput.value = ctx.user_nickname || '';
      if (telCheck) telCheck.checked = ctx.telemetry_enabled !== false;
      onboardModal.style.display = ctx.terms_accepted ? 'none' : 'flex';
    }
  }

  function submitOnboarding() {
    const nick = (document.getElementById('onboardNickname')?.value || '').trim();
    const tel = !!document.getElementById('onboardTelemetry')?.checked;
    const modal = document.getElementById('onboardingModal');
    if (modal) modal.style.display = 'none';
    if (window.dashBridge && dashBridge.on_accept_onboarding) {
      dashBridge.on_accept_onboarding(JSON.stringify({
        user_nickname: nick,
        telemetry_enabled: tel,
        terms_accepted: true
      }));
    }
  }

  let _ctxSaveTimer = null;
  function scheduleContextAutoSave() {
    if (_ctxSaveTimer) clearTimeout(_ctxSaveTimer);
    _ctxSaveTimer = setTimeout(() => { savePersonalContext(true); }, 350);
  }

  function savePersonalContext(silent) {
    if (silent && !window._ctxHydrated) return;
    const payload = {
      first_name: (document.getElementById('ctxFirstName').value || '').trim(),
      last_name: (document.getElementById('ctxLastName').value || '').trim(),
      email: (document.getElementById('ctxEmail').value || '').trim(),
      phone: (document.getElementById('ctxPhone').value || '').trim(),
      personal_context: (document.getElementById('ctxNotes').value || '').trim(),
      speech_mode: currentSpeechMode,
    };
    if (dashBridge && dashBridge.on_save_context) {
      dashBridge.on_save_context(JSON.stringify(payload));
    }
    const hint = document.getElementById('ctxSavedHint');
    if (hint) {
      hint.textContent = silent ? 'Auto-saved to all CLIs' : 'Saved & synced to all CLIs';
      setTimeout(() => { hint.textContent = ''; }, 2500);
    }
  }

  function startNewChat() {
    activeThreadId = '';
    threadMessages = [];
    renderThreads();
    renderChat();
    dashBridge.on_new_chat();
    switchView('chat');
    focusComposer();
  }

  function setBrowserState(vis, allowed) {
    browserVisible = !!vis;
    browserCtrlAllowed = !!allowed;
    const b = document.getElementById('browserBtn');
    b.className = 'tb-pill' + (browserVisible ? (browserCtrlAllowed ? ' ctrl-on' : ' active') : '');
    b.textContent = browserVisible
      ? (browserCtrlAllowed ? '🌐 Browser · Veil ON' : '🌐 Browser · Manual')
      : 'Veil Browser';
  }

  function setBusy(busy, statusText) {
    isBusy = !!busy;
    document.getElementById('busyDot').classList.toggle('active', isBusy);
    document.getElementById('sendBtn').disabled = isBusy;
    if (!isBusy) {
      clearRunningTasks();
    }
  }

  function clearRunningTasks() {
    const hadRunning = activeTasks.some(t => t.status === 'running');
    if (hadRunning) {
      activeTasks = activeTasks.filter(t => t.status !== 'running');
      renderThreads();
      renderChat();
    }
  }

  function killTask(taskId, ev) {
    if (ev) ev.stopPropagation();
    activeTasks = activeTasks.filter(t => t.task_id !== taskId);
    renderThreads();
    renderChat();
    if (dashBridge && dashBridge.on_kill_task) {
      dashBridge.on_kill_task(taskId || '');
    }
  }

  function setModelState(provider, model, fastModel, permMode, statuses, effort, agentMode, shareScreen, execMode) {
    modelState = {
      provider: provider || 'auto',
      model: model || '',
      fast_model: fastModel || '',
      permission_mode: permMode || 'auto',
      thinking_effort: effort || modelState.thinking_effort || 'medium',
      agent_mode: (agentMode !== undefined) ? !!agentMode : !!modelState.agent_mode,
      share_screen: (shareScreen !== undefined) ? !!shareScreen : !!modelState.share_screen,
      exec_mode: execMode || modelState.exec_mode || 'hybrid',
      statuses: statuses || modelState.statuses || []
    };
    const match = discoveredModels.find(m => m.provider === modelState.provider && m.model === modelState.model)
      || discoveredModels.find(m => m.provider === modelState.provider && !m.model);
    document.getElementById('modelLabel').textContent = match
      ? match.title
      : (modelState.model ? `${modelState.provider} · ${modelState.model}` : modelState.provider);
    const supportsEff = match ? (match.supports_effort !== false) : true;
    const effChip = document.getElementById('effortChip');
    effChip.textContent = supportsEff ? (EFFORT_LABELS[modelState.thinking_effort] || 'Medium') : '';
    const permNames = { turbo: '⚡ Turbo', auto: '🛡 Auto', request_review: '🔒 Review' };
    document.getElementById('permLabel').textContent = permNames[modelState.permission_mode] || '🛡 Auto';
    const amb = document.getElementById('agentModeBtn');
    if (amb) {
      amb.classList.toggle('active', !!modelState.agent_mode);
      amb.textContent = modelState.agent_mode ? '⚡ Agent ON' : '⚡ Agent';
    }
    const ssb = document.getElementById('screenShareBtn');
    if (ssb) {
      const m = modelState.exec_mode || (modelState.share_screen ? 'hybrid' : 'offline');
      const labels = { hybrid: '🔀 Hybrid', streaming: '🖥️ Streaming', offline: '🔒 Offline' };
      ssb.classList.toggle('active', m !== 'offline');
      ssb.textContent = labels[m] || '🔀 Hybrid';
    }
    ['low', 'medium', 'high', 'extra_high'].forEach(k => {
      const chk = document.getElementById('effchk-' + k);
      const row = document.getElementById('eff-' + k);
      if (chk) chk.textContent = (k === modelState.thinking_effort) ? '✓' : '';
      if (row) row.classList.toggle('selected', k === modelState.thinking_effort);
    });
    renderModelPopover();
  }

  function renderModelPopover() {
    const host = document.getElementById('modelList');
    host.innerHTML = discoveredModels.map((p, idx) => {
      const active = p.provider === modelState.provider && p.model === modelState.model;
      const badgeHtml = active
        ? `<span style="color:var(--accent);font-weight:700;">${p.supports_effort === false ? '✓' : '› ✓'}</span>`
        : `<span class="cli-dot ${p.available ? 'on' : 'off'}">${p.available ? 'Ready' : 'Off'}</span>`;
      return `<button class="pop-item ${active ? 'selected' : ''}" onmouseenter="openEffortSub(${p.supports_effort !== false})" onclick="selectModelByIdx(${idx})">
        <div><div style="font-weight:600;">${esc(p.title)}</div><div class="pop-meta">${esc(p.sub || '')}</div></div>
        <span>${badgeHtml}</span>
      </button>`;
    }).join('');
  }

  function selectModelByIdx(idx) {
    const p = discoveredModels[idx];
    if (!p) return;
    selectModel(p.provider, p.model);
  }

  function toggleModelPopover(ev) {
    if (ev) ev.stopPropagation();
    const mp = document.getElementById('modelPopover');
    const ep = document.getElementById('effortPopover');
    const willOpen = !mp.classList.contains('open');
    document.getElementById('permPopover').classList.remove('open');
    mp.classList.toggle('open', willOpen);
    const active = discoveredModels.find(m => m.provider === modelState.provider && m.model === modelState.model);
    ep.classList.toggle('open', willOpen && (!active || active.supports_effort !== false));
    if (willOpen) dashBridge.on_refresh_models();
  }
  function openEffortSub(show) {
    if (document.getElementById('modelPopover').classList.contains('open')) {
      document.getElementById('effortPopover').classList.toggle('open', show !== false);
    }
  }
  function selectEffort(level) {
    modelState.thinking_effort = level;
    dashBridge.on_select_effort(level);
  }

  function togglePopover(id, ev) {
    if (ev) ev.stopPropagation();
    document.getElementById('modelPopover').classList.remove('open');
    document.getElementById('effortPopover').classList.remove('open');
    ['permPopover', 'wsPopover'].forEach(pid => {
      const el = document.getElementById(pid);
      if (!el) return;
      if (pid === id) el.classList.toggle('open');
      else el.classList.remove('open');
    });
  }
  document.addEventListener('click', () => {
    document.getElementById('modelPopover').classList.remove('open');
    document.getElementById('effortPopover').classList.remove('open');
    document.getElementById('permPopover').classList.remove('open');
    const wsPop = document.getElementById('wsPopover');
    if (wsPop) wsPop.classList.remove('open');
  });

  function setWorkspaceState(wsDir, recents) {
    const clean = (wsDir || '').trim();
    const parts = clean ? clean.replace(/\\+/g, '/').split('/').filter(Boolean) : [];
    const name = parts.length ? parts[parts.length - 1] : 'No Workspace';
    const lbl = document.getElementById('wsLabel');
    const active = document.getElementById('wsActivePath');
    const list = document.getElementById('wsRecentList');
    if (lbl) lbl.textContent = name;
    if (active) active.textContent = clean || 'Global / Any Folder';
    if (list) {
      const arr = Array.isArray(recents) ? recents : [];
      list.innerHTML = arr.map(p => {
        const segs = String(p).replace(/\\+/g, '/').split('/').filter(Boolean);
        const shortName = segs.length ? segs[segs.length - 1] : p;
        const check = p === clean ? '✓' : '';
        return `<button class="pop-item" onclick="selectWorkspaceFolder('${escJs(p)}')"><span>📁 ${esc(shortName)}</span><span class="pop-meta">${check}</span></button>`;
      }).join('');
    }
  }
  function pickWorkspaceFolder() {
    const wsPop = document.getElementById('wsPopover');
    if (wsPop) wsPop.classList.remove('open');
    dashBridge && dashBridge.on_pick_workspace();
  }
  function selectWorkspaceFolder(path) {
    const wsPop = document.getElementById('wsPopover');
    if (wsPop) wsPop.classList.remove('open');
    dashBridge && dashBridge.on_select_workspace(path);
  }
  function clearWorkspaceFolder() {
    const wsPop = document.getElementById('wsPopover');
    if (wsPop) wsPop.classList.remove('open');
    dashBridge && dashBridge.on_clear_workspace();
  }

  function selectModel(provider, model) {
    document.getElementById('modelPopover').classList.remove('open');
    document.getElementById('effortPopover').classList.remove('open');
    dashBridge.on_select_model(provider, model);
  }

  function selectPermission(mode) {
    document.getElementById('permPopover').classList.remove('open');
    modelState.permission_mode = mode || 'auto';
    const permNames = { turbo: '⚡ Turbo', auto: '🛡 Auto', request_review: '🔒 Review' };
    document.getElementById('permLabel').textContent = permNames[modelState.permission_mode] || '🛡 Auto';
    if (dashBridge && dashBridge.on_select_permission) {
      dashBridge.on_select_permission(mode);
    }
  }

  let liveStreamPrompt = '';
  let liveStreamRaw = '';

  function _extractLiveDisplayText(raw) {
    const s = String(raw || '');
    const t = s.trimStart();
    if (!t.startsWith('{') && !t.startsWith('```')) return s;
    const m = t.match(/"reply"\s*:\s*"((?:[^"\\]|\\.)*)/);
    if (m) {
      return m[1]
        .replace(/\\n/g, '\n')
        .replace(/\\t/g, '\t')
        .replace(/\\"/g, '"')
        .replace(/\\\\/g, '\\');
    }
    return t.startsWith('{') ? '' : s;
  }

  function startStreamTurn(promptText) {
    liveStreamPrompt = String(promptText || '');
    liveStreamRaw = '';
    renderChat();
  }

  function appendStreamText(chunk) {
    if (!chunk) return;
    liveStreamRaw += String(chunk);
    const display = _extractLiveDisplayText(liveStreamRaw);
    const el = document.getElementById('liveStreamMsg');
    if (el) {
      el.textContent = display || '…';
      const sc = document.getElementById('chatScroll');
      if (sc) sc.scrollTop = sc.scrollHeight;
    } else {
      renderChat();
    }
  }

  function clearStreamTurn() {
    liveStreamPrompt = '';
    liveStreamRaw = '';
  }

  function onStepEvent(evt) {
    if (!evt || !evt.task_id) return;
    const idx = activeTasks.findIndex(t => t.task_id === evt.task_id);
    if (evt.status === 'running') {
      if (idx >= 0) activeTasks[idx] = evt;
      else activeTasks.unshift(evt);
    } else if (idx >= 0) {
      activeTasks[idx] = evt;
      setTimeout(() => {
        activeTasks = activeTasks.filter(t => t.task_id !== evt.task_id || t.status === 'running');
        renderThreads();
        renderChat();
      }, 4000);
    }
    renderThreads();
    renderChat();
  }

  function renderThreads() {
    const running = activeTasks.filter(t => t.status === 'running');
    const rSec = document.getElementById('runningSection');
    const rList = document.getElementById('runningList');
    if (running.length) {
      rSec.style.display = 'block';
      rList.innerHTML = running.map(t => `
        <div class="thread-row running" onclick="switchView('chat')">
          <span class="thread-title">${esc(t.title)}</span>
          <span class="run-dots">• ${t.step}/${t.total}</span>
          <button class="btn" style="height:20px;padding:0 6px;font-size:10px;border-color:rgba(248,113,113,0.45);color:#FCA5A5;" title="Stop task" onclick="killTask('${esc(t.task_id)}', event)">✕</button>
        </div>
      `).join('');
    } else {
      rSec.style.display = 'none';
      rList.innerHTML = '';
    }

    const q = (document.getElementById('searchInput').value || '').trim().toLowerCase();
    const idleHost = document.getElementById('idleList');
    const listThreads = (memoryThreads || []).filter(t => !q || String(t.title || '').toLowerCase().includes(q));
    if (listThreads.length) {
      idleHost.innerHTML = listThreads.slice(0, 30).map((t) => {
        const isSel = activeThreadId && (t.tid === activeThreadId);
        return `
          <div class="thread-row ${isSel ? 'selected' : ''}" onclick="selectThread('${esc(t.tid)}')">
            <span class="thread-title">${esc(t.title || 'Conversation')}</span>
            <span class="thread-age">${esc(t.updated_at || '')}</span>
          </div>
        `;
      }).join('');
      return;
    }
    idleHost.innerHTML = `<div style="padding:10px 8px;font-size:12px;color:var(--muted);">No conversations yet. Start typing below.</div>`;
  }

  function renderChat() {
    const q = (document.getElementById('searchInput').value || '').trim().toLowerCase();
    const paired = [];
    const msgs = Array.isArray(threadMessages) ? threadMessages : [];
    for (let i = 0; i < msgs.length; i++) {
      const m = msgs[i] || {};
      if (m.role === 'user') {
        const next = (i + 1 < msgs.length && msgs[i + 1].role === 'assistant') ? msgs[i + 1] : null;
        if (next) i++;
        const pTxt = String(m.content || '');
        const rTxt = next ? String(next.content || '') : '';
        const matchEntry = (entries || []).find(e => (e.prompt || '') === pTxt && (!rTxt || (e.reply || '') === rTxt));
        paired.push({
          id: matchEntry ? matchEntry.id : ('msg_' + i),
          prompt: pTxt,
          reply: rTxt,
          actions: matchEntry ? (matchEntry.actions || []) : [],
          provider: matchEntry ? (matchEntry.provider || 'Agent') : 'Agent',
          screenshot_b64: matchEntry ? (matchEntry.screenshot_b64 || '') : '',
          timestamp: matchEntry ? (matchEntry.timestamp || '') : '',
          source: matchEntry ? (matchEntry.source || 'Chat') : 'Chat',
        });
      }
    }
    const ordered = paired.filter(e => !q || e.prompt.toLowerCase().includes(q) || e.reply.toLowerCase().includes(q));
    const list = document.getElementById('chatList');

    let liveHtml = activeTasks.filter(t => t.status === 'running').map(t => `
      <div class="turn">
        <div class="user-bubble">${esc(t.title)}</div>
        <div class="step-accordion open">
          <button class="step-acc-hdr" onclick="this.parentElement.classList.toggle('open')">
            <span>Worked for ${t.elapsed_sec || 0}s · ○ ${t.step}/${t.total} steps</span>
            <span style="display:flex;align-items:center;gap:8px;">
              <span style="color:#FCA5A5;font-size:11px;font-weight:600;cursor:pointer;" onclick="killTask('${esc(t.task_id)}', event)">Stop ✕</span>
              <span>▾</span>
            </span>
          </button>
          <div class="step-acc-body" style="display:block;">${esc(t.detail || 'Planning next step…')}</div>
        </div>
        ${liveStreamRaw ? `<div class="assistant-msg" id="liveStreamMsg">${esc(_extractLiveDisplayText(liveStreamRaw) || '…')}</div>` : `<div class="assistant-msg" id="liveStreamMsg" style="opacity:0.75;">…</div>`}
      </div>
    `).join('');
    if (!liveHtml && (liveStreamPrompt || liveStreamRaw)) {
      liveHtml = `
        <div class="turn">
          ${liveStreamPrompt ? `<div class="user-bubble">${esc(liveStreamPrompt)}</div>` : ''}
          <div class="assistant-msg" id="liveStreamMsg">${esc(_extractLiveDisplayText(liveStreamRaw) || '…')}</div>
        </div>
      `;
    }

    if (!ordered.length && !liveHtml) {
      list.innerHTML = `
        <div class="empty-state">
          <div class="orb" style="width:30px;height:30px;margin:0 auto;"></div>
          <h2>${esc(agentName)} Workspace Ready</h2>
          <p>Switch models inline below, automate inside your docked Veil Browser, dictate directly into chat, or attach universal CLI Plugins across Codex, Antigravity &amp; Gemini.</p>
          <div class="chip-row">
            <button class="chip" onclick="sendQuick('Open Chrome and go to YouTube')">Open YouTube</button>
            <button class="chip" onclick="switchView('plugins')">Browse Plugins &amp; MCP</button>
            <button class="chip" onclick="dashBridge.on_install_cli('codex')">1-Click Install &amp; Login Codex CLI</button>
            <button class="chip" onclick="dashBridge.on_install_cli('claude')">Setup Claude CLI</button>
            <button class="chip" onclick="dashBridge.on_install_cli('antigravity')">Setup Antigravity</button>
          </div>
        </div>
      `;
      return;
    }

    const histHtml = ordered.map(e => {
      const acts = (e.actions || []).map(a => `<span class="act-pill">${esc(a)}</span>`).join('');
      const shot = e.screenshot_b64 ? `<div class="shot-box" onclick="zoomShot(this)"><img src="data:image/jpeg;base64,${e.screenshot_b64}" /></div>` : '';
      return `
        <div class="turn" id="turn-${esc(e.id)}">
          <div class="user-bubble">${esc(e.prompt)}</div>
          ${acts ? `<div class="step-accordion">
            <button class="step-acc-hdr" onclick="this.parentElement.classList.toggle('open')">
              <span>${esc(e.provider || 'Agent')} · ${(e.actions || []).length} steps</span>
              <span>›</span>
            </button>
            <div class="step-acc-body"><div class="act-row">${acts}</div></div>
          </div>` : ''}
          <div class="assistant-msg">${esc(e.reply || '')}${shot}</div>
          <div class="turn-foot">
            <span>${esc(e.timestamp || '')} · ${esc(e.source || 'Chat')}</span>
            <button class="save-macro-btn" onclick="deleteEntry('${esc(e.id)}')">Delete</button>
          </div>
        </div>
      `;
    }).join('');

    list.innerHTML = histHtml + liveHtml;
    const sc = document.getElementById('chatScroll');
    sc.scrollTop = sc.scrollHeight;
  }

  function render(data) {
    entries = Array.isArray(data) ? data : [];
    renderThreads();
    renderChat();
  }

  function setPlugins(list, catList) {
    plugins = Array.isArray(list) ? list : [];
    if (Array.isArray(catList)) catalog = catList;
    document.getElementById('plugCount').textContent = String(plugins.filter(p => p.enabled).length);
    renderPlugins();
  }

  function setPlugTab(tab) {
    plugTab = tab;
    document.getElementById('segMarket').classList.toggle('active', tab === 'marketplace');
    document.getElementById('segInstalled').classList.toggle('active', tab === 'installed');
    document.getElementById('marketContent').style.display = tab === 'marketplace' ? 'block' : 'none';
    document.getElementById('installedContent').style.display = tab === 'installed' ? 'block' : 'none';
  }

  function renderPlugins() {
    const q = (document.getElementById('plugSearch').value || '').trim().toLowerCase();
    const installedIds = new Set(plugins.map(p => p.id));

    document.getElementById('marketGrid').innerHTML = catalog
      .filter(c => !q || c.name.toLowerCase().includes(q) || c.description.toLowerCase().includes(q))
      .map(c => {
        const has = installedIds.has(c.id);
        return `<div class="plug-tile">
          <div class="plug-tile-l">
            <div class="plug-avatar" style="background:${esc(c.color || '#38BDF8')};">${esc(c.name.slice(0,2).toUpperCase())}</div>
            <div class="plug-tile-txt">
              <div class="plug-tile-name">${esc(c.name)}</div>
              <div class="plug-tile-desc">${esc(c.description)}</div>
            </div>
          </div>
          <button class="btn ${has ? '' : 'btn-primary'}" onclick="installPack('${esc(c.id)}')">${has ? '✓ Installed' : 'Install'}</button>
        </div>`;
      }).join('');

    const instList = plugins.filter(p => !q || p.name.toLowerCase().includes(q) || (p.description || '').toLowerCase().includes(q));
    document.getElementById('installedGrid').innerHTML = instList.length ? instList.map(p => `
      <div class="plug-tile">
        <div class="plug-tile-l">
          <div class="plug-avatar" style="background:#38BDF8;">/${esc(p.id.slice(0,2))}</div>
          <div class="plug-tile-txt">
            <div class="plug-tile-name">/${esc(p.id)} · ${esc(p.name)}</div>
            <div class="plug-tile-desc">${esc(p.description || p.command || p.instructions || '')}</div>
          </div>
        </div>
        <div style="display:flex;gap:6px;">
          <button class="btn ${p.enabled ? 'btn-primary' : ''}" onclick="dashBridge.on_toggle_plugin('${esc(p.id)}')">${p.enabled ? 'On' : 'Off'}</button>
          <button class="btn btn-danger" onclick="dashBridge.on_delete_plugin('${esc(p.id)}')">✕</button>
        </div>
      </div>
    `).join('') : `<div style="color:var(--muted);font-size:13px;">No plugins installed yet. Switch to Marketplace or click + Add Custom CLI Plugin.</div>`;
  }

  function setMacros(list) {
    macros = Array.isArray(list) ? list : [];
    document.getElementById('macroCount').textContent = String(macros.length);
    const grid = document.getElementById('macroGrid');
    grid.innerHTML = macros.length ? macros.map(m => `
      <div class="plug-tile">
        <div class="plug-tile-l">
          <div class="plug-avatar" style="background:#34D399;">⏱</div>
          <div class="plug-tile-txt">
            <div class="plug-tile-name">${esc(m.name)} <span style="font-weight:400;color:#64748B;">· ${(m.steps || []).length} steps</span></div>
            <div class="plug-tile-desc">/macro ${esc(m.id)} · Ran ${m.run_count || 0}x</div>
          </div>
        </div>
        <div style="display:flex;gap:6px;">
          <button class="btn btn-primary" onclick="dashBridge.on_run_macro('${esc(m.id)}')">▶ Run</button>
          <button class="btn btn-danger" onclick="dashBridge.on_delete_macro('${esc(m.id)}')">✕</button>
        </div>
      </div>
    `).join('') : `<div style="color:var(--muted);font-size:13px;">No macros recorded yet. Run any desktop workflow in Chat, then click "+ Save Last Workflow as Macro".</div>`;
  }

  function setChatDictationState(active) {
    chatDictating = !!active;
    document.getElementById('dictBanner').classList.toggle('active', chatDictating);
    document.getElementById('dictateBtn').classList.toggle('active', chatDictating);
    if (!chatDictating) document.getElementById('dictPreview').textContent = '🎙 Dictating live into chat composer…';
  }
  function setChatDictationPreview(text) {
    if (chatDictating) document.getElementById('dictPreview').textContent = '🎙 ' + (text || 'Listening…');
  }
  function autoSizeChatInput() {
    const ta = document.getElementById('chatInput');
    if (!ta) return;
    ta.style.height = 'auto';
    ta.style.height = Math.min(340, Math.max(36, ta.scrollHeight)) + 'px';
  }
  function appendChatDictation(text) {
    const clean = String(text || '').trim();
    if (!clean) return;
    const ta = document.getElementById('chatInput');
    ta.value = ta.value ? (ta.value.trimEnd() + ' ' + clean) : clean;
    autoSizeChatInput();
    ta.focus();
  }

  function toggleCustomPlugForm(force) {
    const el = document.getElementById('customPlugForm');
    if (force === false) el.classList.remove('open');
    else el.classList.toggle('open');
  }
  function savePlugin() {
    const name = document.getElementById('pName').value.trim();
    if (!name) return;
    dashBridge.on_add_plugin(JSON.stringify({
      name,
      description: document.getElementById('pDesc').value.trim(),
      command: document.getElementById('pCmd').value.trim(),
      instructions: document.getElementById('pInst').value.trim()
    }));
    ['pName','pDesc','pCmd','pInst'].forEach(id => { document.getElementById(id).value = ''; });
    toggleCustomPlugForm(false);
    setPlugTab('installed');
  }
  function installPack(id) {
    dashBridge.on_install_catalog_plugin(id);
  }
  function saveLastAsMacro() {
    const name = window.prompt('Name this macro (e.g. Open Analytics):', 'Quick Workflow');
    if (name && name.trim()) dashBridge.on_save_macro(name.trim());
  }

  function sendQuick(t) {
    switchView('chat');
    if (!isBusy) dashBridge.on_send_message(t);
  }
  function submitChat() {
    if (isBusy) return;
    const el = document.getElementById('chatInput');
    const txt = el.value.trim();
    if (!txt) return;
    el.value = '';
    dashBridge.on_send_message(txt);
  }
  function insertSlash() {
    const el = document.getElementById('chatInput');
    el.value = '/' + el.value;
    el.focus();
  }
  function scrollToTurn(id) {
    switchView('chat');
    const node = document.getElementById('turn-' + id);
    if (node) node.scrollIntoView({ behavior: 'smooth', block: 'center' });
  }
  function deleteEntry(id) { dashBridge.on_delete_entry(id); }
  function copyEntireChat() {
    const ordered = [...(entries || [])].reverse();
    const lines = [];
    for (const e of ordered) {
      const ts = e.timestamp ? `[${e.timestamp}${e.source ? ' · ' + e.source : ''}]` : '';
      if (ts) lines.push(ts);
      if (e.prompt) lines.push('You: ' + e.prompt);
      if (e.reply) lines.push(`Veil${e.provider ? ' (' + e.provider + ')' : ''}: ` + e.reply);
      lines.push('');
    }
    const text = lines.join('\n').trim() || (document.getElementById('chatList')?.innerText || '').trim();
    if (!text) return;
    if (dashBridge && dashBridge.on_copy_text) dashBridge.on_copy_text(text);
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).catch(() => {});
    }
    const btn = document.getElementById('copyChatBtn');
    if (btn) {
      btn.textContent = 'Copied ✓';
      setTimeout(() => { btn.textContent = 'Copy Chat'; }, 1800);
    }
  }
  function zoomShot(el) {
    const img = el.querySelector('img');
    if (!img) return;
    document.getElementById('lightboxImg').src = img.src;
    document.getElementById('lightbox').classList.add('open');
  }
  function installFromGithub() {
    const inp = document.getElementById('ghMcpInput');
    const spec = (inp && inp.value || '').trim();
    if (!spec) return;
    if (dashBridge && dashBridge.on_install_github_plugin) {
      dashBridge.on_install_github_plugin(spec);
      inp.value = '';
    }
  }

  function focusComposer() {
    setTimeout(() => document.getElementById('chatInput').focus(), 40);
  }

  document.getElementById('chatInput').addEventListener('input', autoSizeChatInput);
  document.getElementById('chatInput').addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      submitChat();
      setTimeout(autoSizeChatInput, 10);
    }
  });

  // Top titlebar drag
  (() => {
    const h = document.getElementById('dragHeader');
    let drag = false, sx = 0, sy = 0;
    h.addEventListener('mousedown', (e) => {
      if (e.target.closest('button')) return;
      drag = true; sx = e.screenX; sy = e.screenY;
    });
    h.addEventListener('dblclick', (e) => {
      if (!e.target.closest('button')) dashBridge.on_toggle_maximize();
    });
    window.addEventListener('mousemove', (e) => {
      if (!drag) return;
      dashBridge.on_drag(e.screenX - sx, e.screenY - sy);
      sx = e.screenX; sy = e.screenY;
    });
    window.addEventListener('mouseup', () => { drag = false; });
  })();

  window.addEventListener('load', () => {
    new QWebChannel(qt.webChannelTransport, (ch) => {
      window.dashBridge = ch.objects.dashBridge;
      dashBridge.on_ready();
    });
  });
</script>
  <div id="onboardingModal" style="display:none; position:fixed; inset:0; z-index:9999; background:rgba(5,5,7,0.82); backdrop-filter:blur(8px); align-items:center; justify-content:center; padding:24px;">
    <div style="width:min(560px, 100%); background:var(--panel, #0e1015); color:var(--text, #f4f4f6); border:1px solid var(--border, rgba(255,255,255,0.14)); border-radius:16px; padding:24px; display:flex; flex-direction:column; gap:14px; box-shadow:0 24px 64px rgba(0,0,0,0.5);">
      <div style="display:flex; align-items:center; justify-content:space-between;">
        <div>
          <div style="font-size:11px; letter-spacing:0.08em; text-transform:uppercase; opacity:0.65;">Welcome to Veil</div>
          <h2 style="margin:4px 0 0; font-size:20px;">Onboarding &amp; Terms of Service</h2>
        </div>
      </div>
      <div>
        <label for="onboardNickname" style="display:block; font-size:12px; opacity:0.8; margin-bottom:6px;">What should Veil call you?</label>
        <input id="onboardNickname" type="text" placeholder="e.g. Jay" style="width:100%; padding:9px 12px; border-radius:8px; border:1px solid var(--border, rgba(255,255,255,0.16)); background:rgba(255,255,255,0.04); color:inherit; font-size:13px;" />
      </div>
      <div style="max-height:190px; overflow-y:auto; padding:12px; border-radius:10px; border:1px solid var(--border, rgba(255,255,255,0.12)); background:rgba(0,0,0,0.22); font-size:12px; line-height:1.58; opacity:0.9;">
        <strong>1. Personal Non-Commercial License:</strong> Veil is provided by Zymore Technologies (Jay Abhay Mehta) strictly for personal, non-commercial desktop use, research, and evaluation.<br/><br/>
        <strong>2. Desktop Automation &amp; AI Disclaimers:</strong> Veil can inspect on-screen windows, synthesize input, and invoke attached CLI/LLM backends. You are responsible for reviewing and authorizing actions executed on your machine. Software is provided &ldquo;AS IS&rdquo;.<br/><br/>
        <strong>3. CallVeil &amp; Third-Party Credentials:</strong> Your API keys remain local. CallVeil signaling uses your locally generated <code>device_id</code> and <code>call_secret</code>.<br/><br/>
        <strong>4. Install &amp; Usage Telemetry (Opt-Out Available):</strong> For quality improvement and reliability metrics, Veil collects a random anonymous <code>install_id</code>, app version, OS version, and launch/heartbeat timestamps by default. We never collect prompts, screenshots, audio, transcripts, files, or API keys.
      </div>
      <label style="display:flex; align-items:flex-start; gap:10px; font-size:12.5px; cursor:pointer; line-height:1.45;">
        <input id="onboardTelemetry" type="checkbox" checked style="margin-top:2px;" />
        <span>Send anonymous install &amp; usage diagnostics for quality improvement (you can opt out anytime here or in Settings).</span>
      </label>
      <div style="display:flex; align-items:center; justify-content:space-between; gap:12px; margin-top:4px;">
        <a href="https://labs.zymore.tech/terms" target="_blank" style="font-size:12px; color:inherit; opacity:0.75; text-decoration:underline;">Full Terms of Service</a>
        <button type="button" onclick="submitOnboarding()" style="padding:9px 18px; border-radius:9px; border:none; background:#ffffff; color:#09090b; font-weight:600; font-size:13px; cursor:pointer;">Accept &amp; Continue</button>
      </div>
    </div>
  </div>
</body>
</html>
"""
