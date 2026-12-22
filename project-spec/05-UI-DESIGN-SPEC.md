# Veil — UI Design & Layout Specification

Preserved from Veil v0.3.0 so the fresh rebuild keeps the exact visual polish and layout while stripping away all backend bloat.

## 1. Design System & Themes
- **Typography:** `"Segoe UI Variable", "Segoe UI", -apple-system, sans-serif` (antialiased).
- **4 Switchable Themes** (`html[data-style="obsidian|paper|midnight|contrast"]`):
  - **Obsidian (Default Dark B&W):** `--bg-app: #09090B`, `--bg-side: #0E0E12`, `--bg-elev: #141418`, `--composer-bg: #111115`, `--text: #FAFAFA`, `--muted: #A1A1AA`, `--line: rgba(255,255,255,0.10)`.
  - **Paper (Light B&W):** `--bg-app: #FAFAFA`, `--bg-side: #F4F4F5`, `--bg-elev: #FFFFFF`, `--text: #0A0A0A`, `--muted: #52525B`.
  - **Midnight (Slate Dark):** `--bg-app: #0C0F14`, `--bg-side: #11151C`, `--bg-elev: #171C26`, `--text: #F4F4F5`, `--muted: #94A3B8`.
  - **Contrast (OLED Black):** `--bg-app: #000000`, `--bg-side: #050505`, `--text: #FFFFFF`, `--line: rgba(255,255,255,0.18)`.
- **Status Accents:** Emerald `#34D399`, Amber `#FBBF24`, Red `#F87171`, Cyan `#38BDF8`, Indigo `#818CF8`.
- **Stealth:** All windows support `SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE)` so Veil stays invisible in screen shares/recordings when Stealth is on.

---

## 2. Main Workspace Window (`980×700` min, up to `1680×1080`, frameless + QSizeGrip)
- **Top Custom Titlebar:** Draggable bar with Veil orb/logo mark, agent name, theme switcher, Meet toggle, Minimize / Maximize / Close buttons.
- **Left Sidebar (~240px):**
  - `+ New Conversation` button
  - Navigation items: **Workspace** (Chat Terminal), **Plugins / MCPs**, **Personal Context**
  - Search conversations input
  - **Running** tasks section (with Stop `✕` button)
  - **Idle / Recent Threads** list (persisted in SurrealDB) + `Clear` button
  - Footer: `⚙ Settings` button + Zymore Technologies credit
- **Main Chat / CLI Terminal Area:**
  - Scrollable conversation list (`chatScroll` / `chatList`):
    - User prompt bubble (right-aligned or crisp pill)
    - Optional collapsible step/MCP tool accordion (`Provider · N actions`)
    - **Live millisecond streaming assistant message** (`#liveStreamMsg`) updating directly in the DOM as CLI tokens arrive
    - Direct `!cmd` / `$ cmd` terminal output rendered cleanly
  - **Bottom Composer Dock:**
    - **Harness Strip** directly above composer: `🖥 This Computer` · `📁 Workspace Folder` picker popover (`Browse…`, recent workspaces, `Global`)
    - **Composer Box:** Auto-expanding textarea (`Ask anything, run !cmd terminal command, /plugin, or click the mic…`)
    - **Bottom Control Bar:**
      - Left: `+` slash insert button, **Model & Connected CLIs** pill (`✦ Auto / agy / Codex / Claude / OpenCode / API ▾`) with nested Thinking Effort submenu (`Low / Medium / High / Extra High`)
      - Right: Speech mode pill (`🔊 Speak All / Ask Only / Mute`), Execution mode pill (`🔀 Hybrid / Streaming / Offline`), Safety permission pill (`🛡 Auto / ⚡ Turbo / 🔒 Review`), Mic button (`🎙`), Send circle button (`→`)

---

## 3. Separate Translucent Meet Copilot Overlay (`420×380`, frameless, always-on-top, stealth)
- **Glass Shell:** `border-radius: 20px`, `background: linear-gradient(180deg, rgba(14,19,32,0.80) 0%, rgba(7,10,18,0.86) 100%)`, `border: 1px solid rgba(129,140,248,0.30)`, `WA_TranslucentBackground`.
- **Header (Draggable):** Conic-gradient glowing orb dot, `{AgentName} · Meet Copilot`, live status pill (`Listening Audio` / `Running task natively…`), Hide & Quit buttons.
- **Speaker Output Box:** Shows live transcribed interviewer/speaker question.
- **Gist Body:** Renders formatted markdown (**Gist**, **Answer**, **Explanation**, fenced code blocks) sent by the CLI/agent.
- **Footer:** Quick follow-up text input + Send button (`↑`).

---

## 4. Floating Stealth Bar (Zymore Capsule / Zymore Buddy)
- Compact always-on-top translucent floating pill or animated buddy mascot (`zymore_buddy.png`) anchored to the chosen display (`Display 1 / Display 2`).
- Shows audio level / thinking pulse, live reply toast, and one-click buttons for Mic, Meet Copilot, Dashboard, Settings, and Stop.

---

## 5. Minimal Dark-Glass Settings Window (`560×680`, frameless, translucent)
- **Detected AI Connections** status card (live green/gray pills for `agy`, `codex`, `claude`, `opencode`, APIs)
- **Agent Identity & Personal Context:** Agent name (`Veil` / `Friday` / `Jarvis`), user name & how to address them
- **AI Brain:** Provider dropdown, Model override, optional API Key, Custom Codex command & profiles, Ollama URL/model
- **Display & Stealth:** Target Display (`Display 1`, `Display 2`, ...), Stealth capture exclusion toggle
- **Meet Mode & CallVeil:** Loopback audio toggle, CallVeil URL/device credentials + Test Call button
- **Voice Fallback (for API & Non-Voice CLIs):** CPU-only `faster-whisper` model (`base.en` / `base` / `tiny`), VAD pause slider, Edge Neural / SAPI TTS voice & preset
- **Updates:** GitHub Release auto-updater check & install button
