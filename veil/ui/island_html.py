"""Sleek Dynamic-Island UI: Siri-glow inside the pill bar itself (no separate circle/black box) + floating subtitles."""

ISLAND_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<style>
  :root {
    --bg-obsidian: rgba(7, 9, 15, 0.94);
    --bg-card: linear-gradient(180deg, rgba(16, 19, 28, 0.94) 0%, rgba(8, 10, 16, 0.98) 100%);
    --rim: rgba(255, 255, 255, 0.14);
    --text-primary: #F8FAFC;
    --text-muted: #7C889E;
    --cyan: #38BDF8;
    --emerald: #34D399;
    --indigo: #818CF8;
  }

  * { box-sizing: border-box; user-select: none; -webkit-font-smoothing: antialiased; }

  html, body {
    margin: 0;
    padding: 0;
    width: 100%;
    height: 100%;
    background: transparent;
    overflow: hidden;
    font-family: "Segoe UI Variable", "Segoe UI", -apple-system, BlinkMacSystemFont, sans-serif;
    color: var(--text-primary);
  }

  .stage {
    width: 100%;
    display: flex;
    flex-direction: column;
    align-items: center;
    padding-top: 2px;
  }

  /* ── LIVE SUBTITLE PILL (FLOATS CLEANLY ABOVE THE BAR) ─────────────────── */
  .subtitle-slot {
    width: 100%;
    height: 34px;
    display: flex;
    align-items: flex-end;
    justify-content: center;
    margin-bottom: 5px;
    pointer-events: none;
  }

  .subtitle-pill {
    display: none;
    align-items: center;
    gap: 8px;
    max-width: 340px;
    padding: 5px 12px 5px 10px;
    border-radius: 999px;
    background: rgba(6, 9, 16, 0.94);
    border: 1px solid rgba(255, 255, 255, 0.16);
    box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.12);
    animation: fadeSlide 180ms cubic-bezier(0.22, 1.2, 0.36, 1);
  }

  @keyframes fadeSlide {
    0% { opacity: 0; transform: translateY(4px) scale(0.96); }
    100% { opacity: 1; transform: translateY(0) scale(1); }
  }

  .speak-bars {
    display: flex;
    align-items: center;
    gap: 2px;
    height: 12px;
    flex-shrink: 0;
  }
  .speak-bars span {
    width: 2px;
    border-radius: 2px;
    background: linear-gradient(180deg, #67E8F9, #A78BFA);
    animation: speakWave 0.65s ease-in-out infinite alternate;
  }
  .speak-bars span:nth-child(1) { height: 5px; animation-delay: 0s; }
  .speak-bars span:nth-child(2) { height: 11px; animation-delay: 0.12s; }
  .speak-bars span:nth-child(3) { height: 8px; animation-delay: 0.25s; }
  .speak-bars span:nth-child(4) { height: 12px; animation-delay: 0.38s; }

  @keyframes speakWave {
    0% { transform: scaleY(0.4); opacity: 0.65; }
    100% { transform: scaleY(1.0); opacity: 1.0; }
  }

  .subtitle-text {
    font-size: 11.5px;
    font-weight: 500;
    letter-spacing: -0.005em;
    color: #F1F5F9;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  /* ── UNIFIED DYNAMIC ISLAND PILL (IDLE & IN-BAR SIRI INTERACTIVE MODE) ─── */
  .island-row {
    display: flex;
    align-items: center;
    gap: 6px;
  }

  .island-pill {
    position: relative;
    height: 32px;
    min-width: 140px;
    max-width: 224px;
    padding: 0 11px 0 8px;
    border-radius: 999px;
    background: var(--bg-obsidian);
    border: 1px solid rgba(255, 255, 255, 0.18);
    box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.14);
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 9px;
    cursor: pointer;
    overflow: hidden;
    transition:
      min-width 220ms cubic-bezier(0.22, 1.25, 0.36, 1),
      height 200ms cubic-bezier(0.22, 1.25, 0.36, 1),
      transform 200ms cubic-bezier(0.22, 1.25, 0.36, 1),
      border-color 200ms ease;
  }

  .island-pill:hover {
    transform: scale(1.03);
    border-color: rgba(255, 255, 255, 0.34);
  }

  /* In-bar Siri interactive glow + fluid aurora wave inside the same pill (no outer square shadow!). */
  .island-pill.interactive {
    height: 36px;
    min-width: 204px;
  }

  /* Siri Circle & Cute Companion Pet modes */
  html[data-bar-style="orb"] .island-pill {
    min-width: 52px;
    max-width: 52px;
    width: 52px;
    height: 52px;
    padding: 0;
    justify-content: center;
    border-radius: 50%;
  }
  html[data-bar-style="orb"] .island-pill .island-title,
  html[data-bar-style="orb"] .island-pill .status-dots {
    display: none;
  }
  html[data-bar-style="orb"] .island-pill .mini-orb {
    width: 28px;
    height: 28px;
  }
  html[data-bar-style="pet"] .island-pill,
  html[data-bar-style="aqua"] .island-pill,
  html[data-bar-style="pikachu"] .island-pill,
  html[data-bar-style="jigglypuff"] .island-pill,
  html[data-bar-style="charizard"] .island-pill {
    min-width: 60px;
    max-width: 60px;
    width: 60px;
    height: 60px;
    padding: 0;
    justify-content: center;
    border-radius: 50%;
    background: #0A0A0A;
    border: 1.5px solid rgba(255, 255, 255, 0.28);
  }
  html[data-bar-style="pet"] .island-pill .island-left,
  html[data-bar-style="aqua"] .island-pill .island-left,
  html[data-bar-style="pikachu"] .island-pill .island-left,
  html[data-bar-style="jigglypuff"] .island-pill .island-left,
  html[data-bar-style="charizard"] .island-pill .island-left,
  html[data-bar-style="pet"] .island-pill .status-dots,
  html[data-bar-style="aqua"] .island-pill .status-dots,
  html[data-bar-style="pikachu"] .island-pill .status-dots,
  html[data-bar-style="jigglypuff"] .island-pill .status-dots,
  html[data-bar-style="charizard"] .island-pill .status-dots {
    display: none;
  }
  .pet-avatar {
    display: none;
    width: 52px;
    height: 52px;
    align-items: center;
    justify-content: center;
    animation: petFloat 3.2s ease-in-out infinite;
  }
  html[data-bar-style="pet"] .pet-avatar,
  html[data-bar-style="aqua"] .pet-avatar,
  html[data-bar-style="pikachu"] .pet-avatar,
  html[data-bar-style="jigglypuff"] .pet-avatar,
  html[data-bar-style="charizard"] .pet-avatar {
    display: inline-flex;
  }
  .island-pill.interactive .pet-avatar {
    transform: scale(1.06);
    filter: drop-shadow(0 0 8px rgba(250, 250, 250, 0.45));
  }
  @keyframes petFloat {
    0%, 100% { transform: translateY(0px); }
    50% { transform: translateY(-2px); }
  }
  @keyframes petBlink {
    0%, 92%, 100% { transform: scaleY(1); }
    96% { transform: scaleY(0.15); }
  }
  .pet-eye { transform-origin: center; transform-box: fill-box; animation: petBlink 4.2s infinite; }
    max-width: 244px;
    padding: 0 12px 0 9px;
    border-color: rgba(125, 211, 252, 0.72);
    box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.24);
  }
  .island-pill.interactive.warn {
    border-color: rgba(251, 191, 36, 0.88);
    box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.24);
  }

  #siriBarCanvas {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    display: none;
    pointer-events: none;
    border-radius: 999px;
    opacity: 0.94;
  }
  .island-pill.interactive #siriBarCanvas {
    display: block;
  }

  .island-left {
    position: relative;
    z-index: 1;
    display: flex;
    align-items: center;
    gap: 7px;
    min-width: 0;
  }

  .mini-orb {
    width: 14px;
    height: 14px;
    border-radius: 50%;
    background:
      radial-gradient(circle at 35% 30%, rgba(255,255,255,0.75) 0%, transparent 45%),
      conic-gradient(from 0deg, #38BDF8, #A855F7, #F472B6, #FBBF24, #38BDF8);
    box-shadow: 0 0 8px rgba(168, 85, 247, 0.55), inset 0 0 3px rgba(0,0,0,0.45);
    animation: spinSlow 6s linear infinite;
    flex-shrink: 0;
    transition: transform 200ms ease, box-shadow 200ms ease;
  }
  .island-pill.interactive .mini-orb {
    transform: scale(1.12);
    animation: spinSlow 1.8s linear infinite;
    box-shadow: 0 0 12px rgba(56, 189, 248, 0.95), 0 0 18px rgba(244, 114, 182, 0.6);
  }

  @keyframes spinSlow { to { transform: rotate(360deg); } }

  .island-title {
    font-size: 12px;
    font-weight: 600;
    letter-spacing: -0.01em;
    color: #F8FAFC;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    max-width: 96px;
    text-shadow: 0 1px 4px rgba(0, 0, 0, 0.65);
  }

  .status-dots {
    position: relative;
    z-index: 1;
    display: flex;
    align-items: center;
    gap: 4px;
    flex-shrink: 0;
  }

  .dot {
    width: 5px;
    height: 5px;
    border-radius: 50%;
    background: #334155;
    transition: background 180ms ease, box-shadow 180ms ease;
  }
  .dot.mic.on { background: #38BDF8; box-shadow: 0 0 7px rgba(56, 189, 248, 0.95); }
  .dot.mic.standby { background: #7DD3FC; opacity: 0.75; animation: pulseDot 1.8s ease-in-out infinite alternate; }
  .dot.stealth.on { background: var(--emerald); box-shadow: 0 0 6px rgba(52, 211, 153, 0.85); }
  .dot.meet.on { background: var(--indigo); box-shadow: 0 0 6px rgba(129, 140, 248, 0.9); }
  .dot.tts.on { background: var(--cyan); box-shadow: 0 0 6px rgba(56, 189, 248, 0.85); }

  .trigger-btn {
    width: 28px;
    height: 28px;
    border-radius: 50%;
    background: var(--bg-obsidian);
    border: 1px solid rgba(255, 255, 255, 0.18);
    box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.14);
    color: #CBD5E1;
    display: flex;
    align-items: center;
    justify-content: center;
    cursor: pointer;
    flex-shrink: 0;
    transition: transform 180ms cubic-bezier(0.22, 1.25, 0.36, 1), background 160ms ease, border-color 160ms ease;
  }
  .trigger-btn:hover {
    transform: scale(1.08);
    background: rgba(24, 29, 42, 0.96);
    border-color: rgba(255, 255, 255, 0.3);
    color: #FFFFFF;
  }

  /* ── COMPACT THINKING SPINNER PILL ───────────────────────────────────── */
  .thinking-row {
    display: none;
    align-items: center;
    gap: 6px;
  }

  .thinking-pill {
    display: flex;
    align-items: center;
    gap: 10px;
    min-width: 204px;
    max-width: 268px;
    height: 36px;
    padding: 0 14px 0 12px;
    border-radius: 999px;
    background: var(--bg-card);
    border: 1px solid rgba(255, 255, 255, 0.18);
    box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.18);
    animation: popIn 220ms cubic-bezier(0.22, 1.25, 0.36, 1);
  }

  @keyframes popIn {
    0% { opacity: 0; transform: scale(0.9) translateY(-4px); }
    100% { opacity: 1; transform: scale(1) translateY(0); }
  }

  .apple-spinner {
    position: relative;
    width: 15px;
    height: 15px;
    flex-shrink: 0;
  }
  .apple-spinner span {
    position: absolute;
    left: 6.6px;
    top: 1.5px;
    width: 1.8px;
    height: 4.2px;
    border-radius: 2px;
    background: #F8FAFC;
    transform-origin: 0.9px 6.0px;
    animation: spinnerFade 0.85s linear infinite;
  }
  .apple-spinner span:nth-child(1) { transform: rotate(0deg);   animation-delay: -0.743s; }
  .apple-spinner span:nth-child(2) { transform: rotate(45deg);  animation-delay: -0.637s; }
  .apple-spinner span:nth-child(3) { transform: rotate(90deg);  animation-delay: -0.531s; }
  .apple-spinner span:nth-child(4) { transform: rotate(135deg); animation-delay: -0.425s; }
  .apple-spinner span:nth-child(5) { transform: rotate(180deg); animation-delay: -0.318s; }
  .apple-spinner span:nth-child(6) { transform: rotate(225deg); animation-delay: -0.212s; }
  .apple-spinner span:nth-child(7) { transform: rotate(270deg); animation-delay: -0.106s; }
  .apple-spinner span:nth-child(8) { transform: rotate(315deg); animation-delay: 0s; }

  @keyframes spinnerFade {
    0% { opacity: 1; }
    100% { opacity: 0.16; }
  }

  .thinking-text {
    font-size: 12.5px;
    font-weight: 500;
    letter-spacing: -0.01em;
    color: #F1F5F9;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  /* ── SLEEK POPOVER & EXPANDED REPLY CARD ─────────────────────────────── */
  .glass-card {
    display: none;
    flex-direction: column;
    width: 356px;
    padding: 13px 15px 12px;
    border-radius: 22px;
    background: var(--bg-card);
    border: 1px solid rgba(255, 255, 255, 0.18);
    box-shadow:
      inset 0 1px 0 rgba(255, 255, 255, 0.2),
      inset 0 -1px 0 rgba(255, 255, 255, 0.05);
    gap: 10px;
    animation: cardIn 220ms cubic-bezier(0.22, 1.22, 0.36, 1);
  }

  @keyframes cardIn {
    0% { opacity: 0; transform: scale(0.94) translateY(-6px); }
    100% { opacity: 1; transform: scale(1) translateY(0); }
  }

  .card-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    cursor: grab;
  }
  .card-header:active { cursor: grabbing; }

  .card-brand { display: flex; align-items: center; gap: 7px; min-width: 0; }
  .card-brand-name { font-size: 12.5px; font-weight: 600; color: #E2E8F0; white-space: nowrap; }

  .card-status {
    display: none;
    align-items: center;
    gap: 5px;
    padding: 2px 8px;
    border-radius: 999px;
    background: rgba(56, 189, 248, 0.14);
    border: 1px solid rgba(56, 189, 248, 0.32);
    font-size: 11px;
    font-weight: 500;
    color: #BAE6FD;
    max-width: 145px;
    overflow: hidden;
  }
  .card-status span.card-status-text {
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .card-status-dot {
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: #38BDF8;
    box-shadow: 0 0 6px rgba(56, 189, 248, 0.9);
    flex-shrink: 0;
    animation: pulseDot 1.1s ease-in-out infinite alternate;
  }
  @keyframes pulseDot {
    0% { opacity: 0.45; transform: scale(0.85); }
    100% { opacity: 1.0; transform: scale(1.15); }
  }

  .header-actions { display: flex; align-items: center; gap: 5px; }

  .circle-btn {
    width: 26px;
    height: 26px;
    border-radius: 50%;
    border: 1px solid rgba(255, 255, 255, 0.12);
    background: rgba(255, 255, 255, 0.07);
    color: #CBD5E1;
    display: flex;
    align-items: center;
    justify-content: center;
    cursor: pointer;
    transition: background 140ms ease, transform 140ms ease;
  }
  .circle-btn:hover { background: rgba(255, 255, 255, 0.17); color: #fff; transform: scale(1.06); }
  .circle-btn.stop-btn { display: none; background: rgba(239, 68, 68, 0.22); border-color: rgba(248, 113, 113, 0.55); color: #FCA5A5; }
  .circle-btn.stop-btn:hover { background: rgba(239, 68, 68, 0.4); color: #fff; }
  .circle-btn.quit-btn:hover { background: rgba(239, 68, 68, 0.36); border-color: rgba(248, 113, 113, 0.65); color: #FECACA; }

  .meeting-badge {
    display: none;
    padding: 7px 10px;
    border-radius: 12px;
    background: rgba(99, 102, 241, 0.16);
    border: 1px solid rgba(129, 140, 248, 0.3);
    font-size: 12px;
    line-height: 1.35;
    color: #C7D2FE;
  }

  .reply-body {
    display: none;
    font-size: 14px;
    line-height: 1.42;
    font-weight: 400;
    color: #D1D9E6;
    letter-spacing: -0.01em;
    max-height: 185px;
    overflow-y: auto;
    user-select: text;
    padding-right: 2px;
  }
  .reply-body strong { color: #FFFFFF; font-weight: 600; }
  .reply-body::-webkit-scrollbar { width: 4px; }
  .reply-body::-webkit-scrollbar-thumb { background: rgba(255,255,255,0.18); border-radius: 4px; }

  /* ── Minimal Single-Row Apple Control Strip (All Icons Visible) ──────── */
  .controls-grid {
    display: flex;
    flex-direction: row;
    flex-wrap: nowrap;
    align-items: flex-start;
    justify-content: space-between;
    gap: 2px;
    padding: 4px 2px 2px;
    overflow: visible;
  }

  .pill-toggle {
    flex: 1 1 0;
    min-width: 0;
    height: auto;
    padding: 2px 0;
    border-radius: 0;
    border: none;
    background: transparent;
    box-shadow: none;
    color: #94A3B8;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 5px;
    cursor: pointer;
    font-size: 9.5px;
    font-weight: 500;
    letter-spacing: -0.01em;
    white-space: nowrap;
    transition: color 140ms ease, transform 110ms ease;
    position: relative;
  }
  .pill-toggle:hover {
    color: #F8FAFC;
    background: transparent;
    border-color: transparent;
  }
  .pill-toggle:active { transform: scale(0.92); }

  .tile-disc {
    width: 32px;
    height: 32px;
    border-radius: 50%;
    border: 1px solid rgba(255, 255, 255, 0.14);
    background: rgba(255, 255, 255, 0.08);
    color: #E2E8F0;
    display: flex;
    align-items: center;
    justify-content: center;
    transition: background 160ms ease, border-color 160ms ease, color 160ms ease, transform 130ms ease;
  }
  .pill-toggle:hover .tile-disc {
    background: rgba(255, 255, 255, 0.16);
    border-color: rgba(255, 255, 255, 0.28);
  }
  .pill-toggle.active-blue { background: transparent; border-color: transparent; color: #E0F2FE; }
  .pill-toggle.active-blue .tile-disc { background: #0EA5E9; border-color: rgba(125, 211, 252, 0.6); color: #FFFFFF; }
  .pill-toggle.active-indigo { background: transparent; border-color: transparent; color: #E0E7FF; }
  .pill-toggle.active-indigo .tile-disc { background: #6366F1; border-color: rgba(165, 180, 252, 0.6); color: #FFFFFF; }
  .pill-toggle.active-emerald { background: transparent; border-color: transparent; color: #D1FAE5; }
  .pill-toggle.active-emerald .tile-disc { background: #10B981; border-color: rgba(110, 231, 183, 0.6); color: #FFFFFF; }
  .pill-toggle.active-amber { background: transparent; border-color: transparent; color: #FEF3C7; }
  .pill-toggle.active-amber .tile-disc { background: #F59E0B; border-color: rgba(253, 224, 71, 0.6); color: #0B1020; }

  .ref-count-pill {
    position: absolute;
    top: -2px;
    right: 8px;
    min-width: 15px;
    height: 15px;
    padding: 0 3px;
    border-radius: 999px;
    background: #F59E0B;
    color: #090D18;
    font-size: 9px;
    font-weight: 800;
    border: 2px solid #0E1320;
    display: none;
    align-items: center;
    justify-content: center;
    z-index: 2;
  }
  .ref-count-pill.show { display: flex; }

  .input-wrap {
    display: flex;
    align-items: flex-end;
    gap: 6px;
    background: rgba(255, 255, 255, 0.065);
    border: 1px solid rgba(255, 255, 255, 0.14);
    border-radius: 14px;
    padding: 6px 6px 6px 12px;
  }
  .input-wrap:focus-within { border-color: rgba(56, 189, 248, 0.75); background: rgba(255, 255, 255, 0.1); }

  #cmdInput {
    flex: 1;
    border: none;
    outline: none;
    background: transparent;
    color: #F8FAFC;
    font-family: inherit;
    font-size: 13px;
    line-height: 1.42;
    min-height: 22px;
    max-height: 150px;
    resize: none;
    overflow-y: auto;
    padding: 2px 0;
  }
  #cmdInput::placeholder { color: var(--text-muted); }

  .send-btn {
    width: 26px;
    height: 26px;
    border-radius: 50%;
    border: none;
    background: #F8FAFC;
    color: #0B1020;
    display: flex;
    align-items: center;
    justify-content: center;
    cursor: pointer;
    font-weight: 700;
    font-size: 13px;
  }
  .send-btn:hover { transform: scale(1.07); background: #BAE6FD; }
</style>
</head>
<body>
<div class="stage" id="stage">
  <!-- Live Apple-style speaking subtitle floats cleanly ABOVE the Dynamic Island -->
  <div class="subtitle-slot" id="subtitleSlot">
    <div class="subtitle-pill" id="subtitlePill">
      <div class="speak-bars"><span></span><span></span><span></span><span></span></div>
      <div class="subtitle-text" id="subtitleText"></div>
    </div>
  </div>

  <!-- 1. Unified Compact Dynamic Island Pill (Idle & In-Bar Siri Interactive Animation) -->
  <div class="island-row" id="islandRow">
    <div class="island-pill" id="islandPill" title="Click to talk · Right side opens controls">
      <canvas id="siriBarCanvas" width="420" height="72"></canvas>
      <div class="island-left">
        <div class="mini-orb"></div>
        <span class="island-title" id="islandTitle">Veil</span>
      </div>
      <span class="pet-avatar" id="petAvatar" aria-hidden="true"></span>
      <div class="status-dots">
        <span class="dot mic" id="dotMic" title="Microphone / Wake Word"></span>
        <span class="dot stealth on" id="dotStealth" title="Meeting Stealth"></span>
        <span class="dot meet" id="dotMeet" title="Meeting Audio"></span>
        <span class="dot tts on" id="dotTts" title="Voice Replies"></span>
      </div>
    </div>
    <button class="trigger-btn" id="menuTrigger" title="Open controls &amp; text input">
      <svg width="13" height="13" viewBox="0 0 24 24" fill="currentColor">
        <circle cx="5" cy="12" r="2.2"/><circle cx="12" cy="12" r="2.2"/><circle cx="19" cy="12" r="2.2"/>
      </svg>
    </button>
  </div>

  <!-- 2. Compact Thinking Spinner Pill (+ Stop button) -->
  <div class="thinking-row" id="thinkingRow">
    <div class="thinking-pill" id="thinkingPill">
      <div class="apple-spinner">
        <span></span><span></span><span></span><span></span>
        <span></span><span></span><span></span><span></span>
      </div>
      <div class="thinking-text" id="thinkingText">Looking into it</div>
    </div>
    <button class="trigger-btn" id="btnCancelThinking" title="Stop current task">
      <svg width="11" height="11" viewBox="0 0 24 24" fill="currentColor">
        <rect x="6" y="6" width="12" height="12" rx="2"/>
      </svg>
    </button>
  </div>

  <!-- 3. Popover Controls & Explicit Reply Card -->
  <div class="glass-card" id="glassCard">
    <div class="card-header" id="dragHeader">
      <div class="card-brand">
        <div class="mini-orb"></div>
        <span class="card-brand-name" id="cardBrandName">Veil</span>
        <div class="card-status" id="cardStatus">
          <span class="card-status-dot"></span>
          <span class="card-status-text" id="cardStatusText">Listening…</span>
        </div>
      </div>
      <div class="header-actions">
        <button class="circle-btn stop-btn" id="btnCancelCard" title="Stop current task">
          <svg width="10" height="10" viewBox="0 0 24 24" fill="currentColor">
            <rect x="5" y="5" width="14" height="14" rx="2"/>
          </svg>
        </button>
        <button class="circle-btn" id="btnNewTask" title="New Task (forget previous session memory)">
          <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round">
            <polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/>
          </svg>
        </button>
        <button class="circle-btn" id="btnDashboard" title="Activity Dashboard (chats &amp; screenshots)">
          <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round">
            <rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>
          </svg>
        </button>
        <button class="circle-btn" id="btnSettings" title="Settings">
          <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round">
            <circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09a1.65 1.65 0 0 0-1-1.51 1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09a1.65 1.65 0 0 0 1.51-1 1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33h.08a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82v.08a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/>
          </svg>
        </button>
        <button class="circle-btn" id="btnHide" title="Minimize to tray">
          <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round">
            <line x1="5" y1="12" x2="19" y2="12"/>
          </svg>
        </button>
        <button class="circle-btn" id="btnCollapse" title="Collapse to Dynamic Island">
          <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round">
            <polyline points="15 18 9 12 15 6" transform="rotate(90 12 12)"/>
          </svg>
        </button>
        <button class="circle-btn quit-btn" id="btnQuit" title="Terminate Veil completely">
          <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round">
            <line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/>
          </svg>
        </button>
      </div>
    </div>

    <div class="meeting-badge" id="meetingBadge"></div>
    <div class="reply-body" id="replyBody"></div>

    <div class="controls-grid" id="controlsGrid">
      <button class="pill-toggle" id="btnDictate" title="Real-time live dictation at cursor">
        <span class="tile-disc">
          <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round">
            <path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z"/>
          </svg>
        </span>
        <span>Dictate</span>
      </button>
      <button class="pill-toggle" id="btnMeet" title="Hear Meeting / Interview Audio">
        <span class="tile-disc">
          <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round">
            <path d="M3 18v-6a9 9 0 0 1 18 0v6"/><path d="M21 19a2 2 0 0 1-2 2h-1a2 2 0 0 1-2-2v-3a2 2 0 0 1 2-2h3z"/><path d="M3 19a2 2 0 0 0 2 2h1a2 2 0 0 0 2-2v-3a2 2 0 0 0-2-2H3z"/>
          </svg>
        </span>
        <span>Meet</span>
      </button>
      <button class="pill-toggle active-emerald" id="btnStealth" title="Hide Veil from Discord, Zoom, Meet &amp; OBS">
        <span class="tile-disc">
          <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round">
            <path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94"/><path d="M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19"/><line x1="1" y1="1" x2="23" y2="23"/>
          </svg>
        </span>
        <span>Stealth</span>
      </button>
      <button class="pill-toggle" id="btnMic" title="Microphone / Wake Word">
        <span class="tile-disc">
          <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round">
            <path d="M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3z"/><path d="M19 10v2a7 7 0 0 1-14 0v-2"/><line x1="12" y1="19" x2="12" y2="23"/>
          </svg>
        </span>
        <span>Mic</span>
      </button>
      <button class="pill-toggle active-blue" id="btnTts" title="Natural Spoken Voice Replies">
        <span class="tile-disc">
          <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round">
            <polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><path d="M15.54 8.46a5 5 0 0 1 0 7.07"/><path d="M19.07 4.93a10 10 0 0 1 0 14.14"/>
          </svg>
        </span>
        <span>Voice</span>
      </button>
      <button class="pill-toggle" id="btnConvo" title="Continuous listening conversation mode (5-minute idle countdown)">
        <span class="tile-disc">
          <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round">
            <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>
          </svg>
        </span>
        <span>Convo</span>
      </button>
      <button class="pill-toggle" id="btnPinRef" title="Pin current screen silently as a design reference">
        <span class="ref-count-pill" id="refBadge">0</span>
        <span class="tile-disc">
          <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round">
            <rect x="3" y="3" width="18" height="18" rx="3"/><circle cx="8.5" cy="8.5" r="1.5"/><path d="m21 15-5-5L5 21"/>
          </svg>
        </span>
        <span>Pin Ref</span>
      </button>
      <button class="pill-toggle" id="btnAgentMode" title="Autonomous Agent Mode: keeps running until done">
        <span class="tile-disc">
          <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
            <polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/>
          </svg>
        </span>
        <span>Agent</span>
      </button>
    </div>

    <div class="input-wrap">
      <textarea id="cmdInput" rows="1" placeholder="Ask anything…"></textarea>
      <button class="send-btn" id="btnSend" title="Send">↑</button>
    </div>
  </div>
</div>

<script src="qrc:///qtwebchannel/qwebchannel.js"></script>
<script>
let bridge = null;
let currentMode = "island";
let state = {
  agent_name: "Veil",
  stealth: true,
  tts: true,
  meeting: false,
  dictation: false,
  conversation: true,
  agent_mode: false,
  ref_count: 0,
  idle_remaining_sec: null,
  idle_warning: false,
  listening: false,
  mic_on: false,
  thinking: false,
  speaking: false,
  level: 0.14
};

const islandRow = document.getElementById("islandRow");
const islandPill = document.getElementById("islandPill");
const islandTitle = document.getElementById("islandTitle");
const cardBrandName = document.getElementById("cardBrandName");
const thinkingRow = document.getElementById("thinkingRow");
const thinkingText = document.getElementById("thinkingText");
const glassCard = document.getElementById("glassCard");
const cardStatus = document.getElementById("cardStatus");
const cardStatusText = document.getElementById("cardStatusText");
const replyBody = document.getElementById("replyBody");
const meetingBadge = document.getElementById("meetingBadge");
const cmdInput = document.getElementById("cmdInput");
const btnCancelCard = document.getElementById("btnCancelCard");

function reportHeight() {
  if (!bridge) return;
  requestAnimationFrame(() => {
    const h = Math.ceil(document.getElementById("stage").getBoundingClientRect().height) + 6;
    bridge.on_content_height(h);
  });
}

function formatCountdown(sec) {
  const s = Math.max(0, Math.floor(sec));
  const m = Math.floor(s / 60);
  const r = s % 60;
  return `${m}:${String(r).padStart(2, "0")}`;
}

function liveTitleText(who) {
  if (state.conversation && state.idle_remaining_sec !== null && state.idle_remaining_sec > 0) {
    return `${who} · ${formatCountdown(state.idle_remaining_sec)}`;
  }
  return `${who} · Live`;
}

function setMode(mode, text) {
  currentMode = mode;
  const inPill = mode === "island" || mode === "listening";
  islandRow.style.display = inPill ? "flex" : "none";
  islandPill.classList.toggle("interactive", mode === "listening");
  islandPill.classList.toggle("warn", mode === "listening" && !!state.idle_warning);
  thinkingRow.style.display = mode === "thinking" ? "flex" : "none";
  glassCard.style.display = (mode === "popover" || mode === "reply") ? "flex" : "none";

  const who = (state.agent_name || "Veil").trim() || "Veil";
  islandTitle.textContent = mode === "listening" ? liveTitleText(who) : who;

  if (mode === "thinking" && text) {
    thinkingText.textContent = text;
  }
  if (mode === "listening") {
    startSiriBarLoop();
  } else {
    stopSiriBarLoop();
  }
  if (mode === "popover" || mode === "reply") {
    reportHeight();
    setTimeout(() => cmdInput.focus(), 60);
  }
}

function formatEditorialReply(text) {
  const esc = text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  return esc
    .replace(/“([^”]+)”|"([^"]+)"/g, (_, a, b) => `<strong>“${a || b}”</strong>`)
    .replace(/\b(\d{1,2}:\d{2}(?:\s?[AP]M)?)\b/gi, "<strong>$1</strong>");
}

function setReply(text, openCard) {
  const clean = (text || "").trim();
  if (!clean) {
    replyBody.style.display = "none";
    replyBody.innerHTML = "";
  } else {
    replyBody.innerHTML = formatEditorialReply(clean);
    replyBody.style.display = "block";
    if (openCard) {
      setMode("reply");
    }
  }
  reportHeight();
}

function setMeetingCaption(text) {
  const clean = (text || "").trim();
  if (!clean) {
    meetingBadge.style.display = "none";
    meetingBadge.textContent = "";
  } else {
    meetingBadge.textContent = "Meeting: “" + clean + "”";
    meetingBadge.style.display = "block";
  }
  reportHeight();
}

function setCardStatus(thinking, listening, text) {
  btnCancelCard.style.display = thinking ? "flex" : "none";
  if (thinking) {
    cardStatusText.textContent = (text || "").trim() || "Working…";
    cardStatus.style.display = "flex";
  } else if (listening) {
    cardStatusText.textContent = (state.conversation && state.idle_remaining_sec > 0)
      ? `Convo · ${formatCountdown(state.idle_remaining_sec)}`
      : "Interactive…";
    cardStatus.style.display = "flex";
  } else if (state.mic_on) {
    cardStatusText.textContent = "Wake Standby";
    cardStatus.style.display = "flex";
  } else {
    cardStatus.style.display = "none";
  }
}

function updateFlags(flags) {
  Object.assign(state, flags);
  const who = (state.agent_name || "Veil").trim() || "Veil";
  islandTitle.textContent = currentMode === "listening" ? liveTitleText(who) : who;
  islandPill.classList.toggle("warn", currentMode === "listening" && !!state.idle_warning);
  cardBrandName.textContent = who;
  cmdInput.placeholder = `Ask ${who} anything…`;

  const dotMic = document.getElementById("dotMic");
  dotMic.classList.toggle("on", !!state.listening);
  dotMic.classList.toggle("standby", !state.listening && !!state.mic_on);
  document.getElementById("dotStealth").classList.toggle("on", !!state.stealth);
  document.getElementById("dotMeet").classList.toggle("on", !!state.meeting);
  document.getElementById("dotTts").classList.toggle("on", !!state.tts);

  const btnMic = document.getElementById("btnMic");
  const micActive = !!(state.listening || state.mic_on);
  btnMic.classList.toggle("active-blue", micActive);
  btnMic.querySelector("span:last-child").textContent = state.listening ? "Live" : (state.mic_on ? "Standby" : "Mic");
  const btnConvo = document.getElementById("btnConvo");
  if (btnConvo) {
    btnConvo.classList.toggle("active-blue", !!state.conversation);
    btnConvo.querySelector("span:last-child").textContent =
      (state.conversation && state.listening && state.idle_remaining_sec > 0)
        ? `${formatCountdown(state.idle_remaining_sec)}`
        : (state.conversation ? "Convo" : "Convo Off");
  }
  const btnDictate = document.getElementById("btnDictate");
  if (btnDictate) {
    btnDictate.classList.toggle("active-blue", !!state.dictation);
    btnDictate.querySelector("span:last-child").textContent = state.dictation ? "Typing" : "Dictate";
  }
  document.getElementById("btnMeet").classList.toggle("active-indigo", !!state.meeting);
  document.getElementById("btnStealth").classList.toggle("active-emerald", !!state.stealth);
  document.getElementById("btnTts").classList.toggle("active-blue", !!state.tts);

  const btnPinRef = document.getElementById("btnPinRef");
  const refBadge = document.getElementById("refBadge");
  const rc = Number(state.ref_count || 0);
  if (btnPinRef) btnPinRef.classList.toggle("active-amber", rc > 0);
  if (refBadge) {
    refBadge.textContent = String(rc);
    refBadge.classList.toggle("show", rc > 0);
  }
  const btnAgentMode = document.getElementById("btnAgentMode");
  if (btnAgentMode) {
    btnAgentMode.classList.toggle("active-indigo", !!state.agent_mode);
    btnAgentMode.querySelector("span:last-child").textContent = state.agent_mode ? "Agent On" : "Agent";
  }

  if (!state.thinking) {
    setCardStatus(false, !!state.listening, "");
  }
}

function setSpeakingSubtitle(speaking, text) {
  const pill = document.getElementById("subtitlePill");
  const txt = document.getElementById("subtitleText");
  if (speaking && (text || "").trim()) {
    txt.textContent = text.trim();
    pill.style.display = "flex";
  } else {
    pill.style.display = "none";
    txt.textContent = "";
  }
  reportHeight();
}

function setAudioLevel(lvl) {
  state.level = Math.max(0.06, Math.min(1.0, lvl));
}

// ── 60fps In-Pill Siri Liquid-Glass Iridescent Wave Shader ───────────────
let rafId = null;
let phase = 0;
let smoothLevel = 0.14;
const canvas = document.getElementById("siriBarCanvas");
const ctx = canvas.getContext("2d");

function drawSiriBar() {
  phase += 0.065;
  smoothLevel += (state.level - smoothLevel) * 0.24;

  const W = canvas.width;
  const H = canvas.height;
  ctx.clearRect(0, 0, W, H);

  // Subtle translucent glass base wash inside the pill
  const baseGrad = ctx.createLinearGradient(0, 0, W, H);
  baseGrad.addColorStop(0, "rgba(15, 23, 42, 0.35)");
  baseGrad.addColorStop(0.5, "rgba(30, 27, 75, 0.28)");
  baseGrad.addColorStop(1, "rgba(15, 23, 42, 0.35)");
  ctx.fillStyle = baseGrad;
  ctx.fillRect(0, 0, W, H);

  // Glowing Siri aurora ribbons flowing horizontally inside the capsule pill
  ctx.save();
  ctx.globalCompositeOperation = "screen";
  ctx.filter = "blur(9px)";

  const ribbons = [
    { c1: "#38BDF8", c2: "#A855F7", speed: 1.15, amp: 11, yFrac: 0.52 },
    { c1: "#F472B6", c2: "#FB923C", speed: 1.5, amp: 10, yFrac: 0.58 },
    { c1: "#22D3EE", c2: "#818CF8", speed: 0.85, amp: 8, yFrac: 0.44 },
  ];

  for (const rb of ribbons) {
    const grad = ctx.createLinearGradient(0, 0, W, 0);
    grad.addColorStop(0.0, rb.c1);
    grad.addColorStop(0.45, "rgba(255,255,255,0.88)");
    grad.addColorStop(1.0, rb.c2);
    ctx.fillStyle = grad;
    ctx.beginPath();
    const cy = H * rb.yFrac;
    ctx.moveTo(0, H);
    for (let x = 0; x <= W; x += 10) {
      const env = Math.sin((x / W) * Math.PI); // taper neatly at pill ends
      const wave =
        Math.sin(x * 0.025 + phase * rb.speed) * rb.amp * (0.45 + smoothLevel * 1.15) * env +
        Math.cos(x * 0.045 - phase * 1.3) * (4 + smoothLevel * 8) * env;
      ctx.lineTo(x, cy + wave);
    }
    ctx.lineTo(W, H);
    ctx.closePath();
    ctx.fill();
  }
  ctx.restore();

  // Thin crisp iridescent inner rim shimmer along top/bottom of pill
  const rimGrad = ctx.createLinearGradient(0, 0, W, 0);
  rimGrad.addColorStop(0, "rgba(56, 189, 248, 0.55)");
  rimGrad.addColorStop(0.5, "rgba(244, 114, 182, 0.65)");
  rimGrad.addColorStop(1, "rgba(168, 85, 247, 0.55)");
  ctx.strokeStyle = rimGrad;
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.roundRect(1, 1, W - 2, H - 2, (H - 2) / 2);
  ctx.stroke();

  rafId = requestAnimationFrame(drawSiriBar);
}

function startSiriBarLoop() {
  if (rafId === null) rafId = requestAnimationFrame(drawSiriBar);
}
function stopSiriBarLoop() {
  if (rafId !== null) {
    cancelAnimationFrame(rafId);
    rafId = null;
  }
}

// ── Event Wiring ──────────────────────────────────────────────────────────
islandPill.addEventListener("click", () => bridge && bridge.on_toggle_voice());
document.getElementById("menuTrigger").addEventListener("click", () => {
  if (currentMode === "popover" || currentMode === "reply") {
    bridge && bridge.on_collapse ? bridge.on_collapse() : setMode("island");
  } else {
    setMode("popover");
    bridge && bridge.on_mode_changed("popover");
  }
});
document.getElementById("btnCancelThinking").addEventListener("click", () => bridge && bridge.on_cancel());
btnCancelCard.addEventListener("click", () => bridge && bridge.on_cancel());
document.getElementById("btnCollapse").addEventListener("click", () => {
  if (bridge && bridge.on_collapse) {
    bridge.on_collapse();
  } else {
    setMode("island");
    bridge && bridge.on_mode_changed("island");
  }
});
document.getElementById("btnNewTask").addEventListener("click", () => bridge && bridge.on_new_task());
document.getElementById("btnHide").addEventListener("click", () => bridge && bridge.on_hide());
document.getElementById("btnQuit").addEventListener("click", () => bridge && bridge.on_quit());
document.getElementById("btnDashboard").addEventListener("click", () => bridge && bridge.on_dashboard());
document.getElementById("btnSettings").addEventListener("click", () => bridge && bridge.on_settings());
document.getElementById("btnMic").addEventListener("click", () => bridge && bridge.on_toggle_voice());
document.getElementById("btnConvo").addEventListener("click", () => bridge && bridge.on_toggle_conversation());
document.getElementById("btnDictate").addEventListener("click", () => bridge && bridge.on_toggle_dictation());
document.getElementById("btnMeet").addEventListener("click", () => bridge && bridge.on_toggle_meeting());
document.getElementById("btnStealth").addEventListener("click", () => bridge && bridge.on_toggle_stealth());
document.getElementById("btnTts").addEventListener("click", () => bridge && bridge.on_toggle_tts());
document.getElementById("btnPinRef").addEventListener("click", () => bridge && bridge.on_pin_reference());
document.getElementById("btnAgentMode").addEventListener("click", () => bridge && bridge.on_toggle_agent());

// Smooth horizontal scroll using mouse wheel (up/down) OR trackpad (left/right & up/down)
document.getElementById("controlsGrid").addEventListener(
  "wheel",
  (e) => {
    const grid = e.currentTarget;
    const dominant = Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY;
    if (dominant !== 0) {
      e.preventDefault();
      grid.scrollLeft += dominant;
    }
  },
  { passive: false }
);

function autoSizeCmdInput() {
  cmdInput.style.height = "auto";
  cmdInput.style.height = Math.min(150, Math.max(22, cmdInput.scrollHeight)) + "px";
  reportHeight();
}
cmdInput.addEventListener("input", autoSizeCmdInput);

function submitInput() {
  const val = cmdInput.value.trim();
  if (!val || !bridge) return;
  cmdInput.value = "";
  autoSizeCmdInput();
  bridge.on_submit(val);
}
document.getElementById("btnSend").addEventListener("click", submitInput);
cmdInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    submitInput();
  }
  if (e.key === "Escape") {
    if (bridge && bridge.on_collapse) {
      bridge.on_collapse();
    } else {
      setMode("island");
      bridge && bridge.on_mode_changed("island");
    }
  }
});

let dragging = false;
let lastScreenX = 0, lastScreenY = 0;
document.getElementById("dragHeader").addEventListener("mousedown", (e) => {
  if (e.target.closest("button")) return;
  dragging = true;
  lastScreenX = e.screenX;
  lastScreenY = e.screenY;
});
window.addEventListener("mousemove", (e) => {
  if (!dragging || !bridge) return;
  const dx = e.screenX - lastScreenX;
  const dy = e.screenY - lastScreenY;
  lastScreenX = e.screenX;
  lastScreenY = e.screenY;
  if (dx || dy) bridge.on_drag(dx, dy);
});
window.addEventListener("mouseup", () => {
  if (dragging && bridge) bridge.on_drag_end();
  dragging = false;
});

const PET_SVGS = {
  pet: `<svg viewBox="0 0 64 64" width="48" height="48"><path d="M16 54 C14 34, 18 14, 32 14 C46 14, 50 34, 48 54 Z" fill="#F2E4D2"/><rect x="21" y="21" width="22" height="16" rx="8" fill="#FBE8D3"/><circle class="pet-eye" cx="27" cy="28" r="2.2" fill="#18181B"/><circle class="pet-eye" cx="37" cy="28" r="2.2" fill="#18181B"/><ellipse cx="24" cy="31" rx="2.5" ry="1.4" fill="#FDA4AF" opacity="0.65"/><ellipse cx="40" cy="31" rx="2.5" ry="1.4" fill="#FDA4AF" opacity="0.65"/><path d="M29 31.5 Q32 34 35 31.5" stroke="#18181B" stroke-width="1.6" fill="none" stroke-linecap="round"/></svg>`,
  aqua: `<svg viewBox="0 0 64 64" width="48" height="48"><path d="M32 16 Q32 9 35 7" stroke="#5EEAD4" stroke-width="2.5" fill="none" stroke-linecap="round"/><circle cx="35" cy="7" r="4" fill="#FACC15"/><circle cx="32" cy="37" r="19" fill="#6EE7B7"/><ellipse cx="32" cy="41" rx="13" ry="11" fill="#A7F3D0" opacity="0.55"/><circle class="pet-eye" cx="25.5" cy="34" r="3" fill="#0F172A"/><circle class="pet-eye" cx="38.5" cy="34" r="3" fill="#0F172A"/><circle cx="24.5" cy="33" r="1" fill="#FFF"/><circle cx="37.5" cy="33" r="1" fill="#FFF"/><ellipse cx="21" cy="39" rx="3" ry="1.6" fill="#FB7185" opacity="0.6"/><ellipse cx="43" cy="39" rx="3" ry="1.6" fill="#FB7185" opacity="0.6"/><path d="M29 39 Q32 42 35 39" stroke="#0F172A" stroke-width="1.8" fill="none" stroke-linecap="round"/></svg>`,
  pikachu: `<svg viewBox="0 0 64 64" width="48" height="48"><polygon points="15,24 10,8 24,18" fill="#FACC15"/><polygon points="12,13 10,8 16,12" fill="#18181B"/><polygon points="49,24 54,8 40,18" fill="#FACC15"/><polygon points="52,13 54,8 48,12" fill="#18181B"/><circle cx="32" cy="36" r="18" fill="#FACC15"/><circle class="pet-eye" cx="25" cy="33" r="2.7" fill="#18181B"/><circle class="pet-eye" cx="39" cy="33" r="2.7" fill="#18181B"/><circle cx="24.2" cy="32" r="0.9" fill="#FFF"/><circle cx="38.2" cy="32" r="0.9" fill="#FFF"/><circle cx="20" cy="39" r="3.4" fill="#EF4444"/><circle cx="44" cy="39" r="3.4" fill="#EF4444"/><path d="M29.5 38 Q32 40.5 34.5 38" stroke="#18181B" stroke-width="1.6" fill="none" stroke-linecap="round"/></svg>`,
  jigglypuff: `<svg viewBox="0 0 64 64" width="48" height="48"><polygon points="16,24 12,11 26,18" fill="#FBCFE8"/><polygon points="48,24 52,11 38,18" fill="#FBCFE8"/><circle cx="32" cy="36" r="19" fill="#F9A8D4"/><path d="M31 19 Q36 13 38 19 Q36 24 31 23" fill="#FBCFE8" stroke="#EC4899" stroke-width="1.2"/><circle class="pet-eye" cx="24.5" cy="34" r="4.2" fill="#FFF"/><circle class="pet-eye" cx="39.5" cy="34" r="4.2" fill="#FFF"/><circle cx="24.5" cy="34" r="2.7" fill="#06B6D4"/><circle cx="39.5" cy="34" r="2.7" fill="#06B6D4"/><circle cx="23.5" cy="32.8" r="1" fill="#FFF"/><circle cx="38.5" cy="32.8" r="1" fill="#FFF"/><path d="M29.5 41 Q32 43.5 34.5 41" stroke="#831843" stroke-width="1.6" fill="none" stroke-linecap="round"/></svg>`,
  charizard: `<svg viewBox="0 0 64 64" width="48" height="48"><polygon points="20,21 16,10 26,17" fill="#FB923C"/><polygon points="44,21 48,10 38,17" fill="#FB923C"/><circle cx="32" cy="36" r="18" fill="#FB923C"/><ellipse cx="32" cy="43" rx="12" ry="9" fill="#FDE68A"/><circle class="pet-eye" cx="25.5" cy="32" r="2.8" fill="#0F172A"/><circle class="pet-eye" cx="38.5" cy="32" r="2.8" fill="#0F172A"/><circle cx="24.7" cy="31" r="0.9" fill="#FFF"/><circle cx="37.7" cy="31" r="0.9" fill="#FFF"/><path d="M28 38.5 Q32 41 36 38.5" stroke="#7C2D12" stroke-width="1.7" fill="none" stroke-linecap="round"/><path d="M51 47 Q57 42 54 35 Q50 40 48 45 Z" fill="#F97316"/><circle cx="53" cy="38" r="2.5" fill="#FACC15"/></svg>`
};

function setBarStyle(style) {
  const valid = ["island", "orb", "pet", "aqua", "pikachu", "jigglypuff", "charizard"];
  const s = valid.includes(style) ? style : "island";
  document.documentElement.setAttribute("data-bar-style", s);
  const host = document.getElementById("petAvatar");
  if (host) host.innerHTML = PET_SVGS[s] || "";
}

new QWebChannel(qt.webChannelTransport, (channel) => {
  bridge = channel.objects.veilBridge;
  bridge.on_ready();
});
</script>
</body>
</html>
"""
