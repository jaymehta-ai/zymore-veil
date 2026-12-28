import React, { Suspense, lazy, useEffect, useMemo, useRef, useState } from "react";
import {
  Bell,
  Check,
  Code2,
  Copy,
  Eye,
  EyeOff,
  Menu,
  PanelLeftOpen,
  PanelRight,
  PhoneCall,
  ShieldAlert,
  X,
} from "lucide-react";
import { VeilWSClient, type IncomingMessage } from "./lib/ws";
import { writeClipboardText } from "./lib/clipboard";
import { normalizeAppState, normalizeTurnEvent } from "./lib/normalize";
import type { AppState, ChatMessage, PermissionMode, PermissionPrompt, TurnEvent } from "./types";
import { Composer } from "./components/Composer";
import { Sidebar } from "./components/Sidebar";
import { TurnCard } from "./components/TurnCard";
import { VeilLogo } from "./components/VeilLogo";

const LazySettingsModal = lazy(() =>
  import("./components/SettingsModal").then((m) => ({ default: m.SettingsModal }))
);
const LazyPluginsModal = lazy(() =>
  import("./components/PluginsModal").then((m) => ({ default: m.PluginsModal }))
);
const LazyIdeDrawer = lazy(() =>
  import("./components/IdeDrawer").then((m) => ({ default: m.IdeDrawer }))
);

const EMPTY_STATE: AppState = {
  conversations: [],
  active_conversation_id: "",
  active_conversation: null,
  provider: "antigravity",
  model: "",
  effort: "low",
  permission_mode: "auto",
  display_mode: "hybrid",
  display_access_enabled: true,
  stealth: true,
  agent_name: "Veil",
  user_name: "",
  workspace_dir: "",
  recent_workspaces: [],
  git_branch: "",
  busy: false,
  models: [],
  plugins: [],
  browser_pane_visible: false,
  cli_preview: "agy --effort low --mode auto",
  cli_voice_presets: [],
  displays: [],
  meet_audio_devices: [],
  update_status: "",
  update_available: false,
  version: "0.4.0",
  settings: {
    ui_style: "obsidian",
    bar_style: "pet",
    conversation_steps_mode: "default",
    auto_start_voice: true,
    wake_word_enabled: false,
    wake_word: "",
    local_voice_enabled: true,
    voice_backend: "veil_local",
    tts_enabled: true,
    tts_engine: "kokoro",
    tts_preset: "male",
    tts_voice: "en-US-AndrewMultilingualNeural",
    kokoro_voice: "am_adam",
    tts_natural_breathing: true,
    tts_stream_live: true,
    speech_mode: "all",
    barge_in_enabled: true,
    vad_engine: "silero",
    stt_engine: "faster-whisper",
    cli_voice: "",
    show_subtitles: false,
    sound_enabled: true,
    vad_silence_ms: 1000,
    whisper_model: "base",
    whisper_device: "auto",
    meet_audio_device: "auto",
    target_monitor: 1,
    hotkey: "Ctrl+Space",
    stealth_capture: true,
    callveil_enabled: true,
    callveil_url: "https://callveil.zymore.tech",
    away_phone_alerts: false,
    callveil_notify_mode: "call",
    profile_first_name: "",
    profile_last_name: "",
    profile_email: "",
    profile_phone: "",
    personal_context: "",
    user_nickname: "",
  },
  voice_state: {
    status: "idle",
    mic_active: false,
    dictating: false,
    pty_live: false,
    sound_enabled: true,
    cli_voice: "",
    meet_active: false,
  },
  pairing_info: { server_url: "", device_id: "", secret: "", pair_url: "" },
};

export default function App() {
  const wsRef = useRef<VeilWSClient | null>(null);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const [state, setState] = useState<AppState>(EMPTY_STATE);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [connected, setConnected] = useState(false);
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [mobileDrawer, setMobileDrawer] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [settingsSection, setSettingsSection] = useState<"appearance" | "context">("appearance");
  const [pluginsOpen, setPluginsOpen] = useState(false);
  const [ideOpen, setIdeOpen] = useState(false);
  const [ideSnippet, setIdeSnippet] = useState<{ code: string; lang: string }>({ code: "", lang: "python" });
  const [copiedAll, setCopiedAll] = useState(false);
  const [approvals, setApprovals] = useState<PermissionPrompt[]>([]);
  const [incomingCall, setIncomingCall] = useState<{ caller: string; reason: string } | null>(null);
  const [showNotifyPrompt, setShowNotifyPrompt] = useState(
    () => typeof Notification !== "undefined" && Notification.permission === "default" && window.innerWidth < 768
  );

  useEffect(() => {
    const onOpenIde = (e: Event) => {
      const detail = (e as CustomEvent<{ code?: string; lang?: string }>).detail || {};
      setIdeSnippet({ code: detail.code || "", lang: detail.lang || "python" });
      setIdeOpen(true);
    };
    window.addEventListener("veil-open-ide", onOpenIde);
    return () => window.removeEventListener("veil-open-ide", onOpenIde);
  }, []);

  // Sync theme token to <html>
  useEffect(() => {
    const theme = state.settings?.ui_style === "paper" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", theme);
  }, [state.settings?.ui_style]);

  // Apply 5-stage live turn events into ONE unified assistant turn
  const applyTurnEvent = (evt: TurnEvent) => {
    setMessages((prev) => {
      const next = [...prev];
      const findLiveIdx = () => {
        for (let i = next.length - 1; i >= 0; i--) {
          if (next[i].turn_id === evt.turn_id && next[i].role === "assistant") return i;
        }
        return -1;
      };

      if (evt.event === "turn_start") {
        if (evt.user_text && !next.some((m) => m.role === "user" && m.turn_id === evt.turn_id)) {
          next.push({ role: "user", text: evt.user_text, turn_id: evt.turn_id, ts: evt.ts });
        }
        if (findLiveIdx() === -1) {
          next.push({
            role: "assistant",
            text: "",
            thinking_text: "",
            is_thinking: false,
            steps: [],
            file_changes: [],
            live: true,
            turn_id: evt.turn_id,
            provider: evt.provider,
            model: evt.model,
          });
        }
        return next;
      }

      let idx = findLiveIdx();
      if (idx === -1) {
        next.push({
          role: "assistant",
          text: "",
          thinking_text: "",
          is_thinking: false,
          steps: [],
          file_changes: [],
          live: true,
          turn_id: evt.turn_id,
        });
        idx = next.length - 1;
      }
      const cur = { ...next[idx] };

      if (evt.event === "thinking_delta") {
        cur.is_thinking = true;
        cur.thinking_text = (cur.thinking_text || "") + (evt.text || "");
      } else if (evt.event === "thinking_done") {
        cur.is_thinking = false;
        cur.thinking_ms = evt.duration_ms || cur.thinking_ms;
      } else if (evt.event === "step_start" || evt.event === "step_update" || evt.event === "step_done") {
        const steps = [...(cur.steps || [])];
        const sid = evt.step_id || `step-${steps.length}`;
        const si = steps.findIndex((s) => s.step_id === sid);
        const item = {
          step_id: sid,
          kind: evt.kind,
          label: evt.label || sid,
          detail: evt.detail,
          status: evt.status || (evt.event === "step_done" ? "done" : "running"),
          duration_ms: evt.duration_ms,
        };
        if (si >= 0) steps[si] = { ...steps[si], ...item };
        else steps.push(item);
        cur.steps = steps;
      } else if (evt.event === "file_changes") {
        cur.file_changes = evt.files || [];
      } else if (evt.event === "text_delta") {
        cur.is_thinking = false;
        cur.text = (cur.text || "") + (evt.text || "");
      } else if (evt.event === "turn_done") {
        cur.live = false;
        cur.is_thinking = false;
        if (evt.full_text !== undefined) cur.text = evt.full_text;
        if (evt.thinking_text !== undefined) cur.thinking_text = evt.thinking_text;
        if (evt.thinking_ms !== undefined) cur.thinking_ms = evt.thinking_ms;
        if (evt.steps) cur.steps = evt.steps;
        if (evt.file_changes) cur.file_changes = evt.file_changes;
        if (evt.duration_ms !== undefined) cur.duration_ms = evt.duration_ms;
      }

      next[idx] = cur;
      return next;
    });
  };

  useEffect(() => {
    const client = new VeilWSClient();
    wsRef.current = client;
    let firstSnapLogged = false;
    const tMount = performance.now();
    const offStatus = client.onStatus(setConnected);
    const offMsg = client.onMessage((msg: IncomingMessage) => {
      if (msg.type === "state_snapshot") {
        if (!firstSnapLogged) {
          firstSnapLogged = true;
          console.info(`[veil-perf] first_ws_snapshot_ms=${(performance.now() - tMount).toFixed(1)}`);
        }
        const nextState = normalizeAppState(msg.state, EMPTY_STATE);
        setState(nextState);
        if (!nextState.busy) {
          setMessages(nextState.active_conversation?.messages || []);
        }
      } else if (msg.type === "turn_event") {
        applyTurnEvent(normalizeTurnEvent(msg));
      } else if (msg.type === "voice_state") {
        setState((prev) => ({
          ...prev,
          voice_state: {
            ...prev.voice_state,
            status: msg.status,
            mic_active: msg.status === "connecting" || msg.status === "listening" || msg.status === "speaking",
            dictating: msg.status === "dictating",
          },
        }));
      } else if (msg.type === "dictation_text" && msg.text) {
        setDraft((d) => `${d}${d ? " " : ""}${msg.text}`);
      } else if (msg.type === "permission_prompt") {
        setApprovals((prev) =>
          prev.some((a) => a.id === msg.id) ? prev : [...prev, { id: msg.id, description: msg.description }]
        );
      } else if (msg.type === "permission_resolved") {
        setApprovals((prev) => prev.filter((a) => a.id !== msg.id));
      } else if (msg.type === "incoming_call") {
        setIncomingCall({ caller: msg.caller || "Veil", reason: msg.reason || "Needs your attention" });
      }
    });
    client.connect();

    const onSwMsg = (ev: MessageEvent) => {
      if (ev.data && ev.data.type === "incoming_call") {
        const d = ev.data.data || {};
        setIncomingCall({ caller: d.caller || "Veil", reason: d.body || d.reason || "Incoming call" });
      }
    };
    navigator.serviceWorker?.addEventListener("message", onSwMsg);

    return () => {
      offStatus();
      offMsg();
      navigator.serviceWorker?.removeEventListener("message", onSwMsg);
      client.disconnect();
    };
  }, []);

  useEffect(() => {
    const el = scrollRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages.length, state.busy]);

  const activeTitle = useMemo(() => {
    const convs = Array.isArray(state.conversations) ? state.conversations : [];
    const hit = convs.find((c) => c.id === state.active_conversation_id);
    return hit?.title || "New Conversation";
  }, [state.conversations, state.active_conversation_id]);

  const wsName = state.workspace_dir
    ? state.workspace_dir.split(/[\\/]/).filter(Boolean).pop() || "Workspace"
    : "Workspace";

  const copyAllChat = async () => {
    if (!messages.length) return;
    const text = messages
      .filter((m) => m.role === "user" || m.role === "assistant")
      .map((m) => `${m.role === "user" ? "User" : "Assistant"}:\n${(m.text ?? m.content ?? "").trim()}`)
      .join("\n\n");
    try {
      await writeClipboardText(text);
      setCopiedAll(true);
      window.setTimeout(() => setCopiedAll(false), 1500);
    } catch {
      // ignore
    }
  };

  const send = (act: string, payload: Record<string, unknown> = {}) => {
    wsRef.current?.send(act, payload);
  };

  const handleSendText = (text: string) => {
    send("send_message", { text });
  };

  const handleApproval = (id: string, approved: boolean) => {
    wsRef.current?.respondApproval(id, approved);
    setApprovals((prev) => prev.filter((a) => a.id !== id));
  };

  return (
    <div className="flex h-full w-full overflow-hidden bg-[var(--shell)] text-ink">
      {/* Left Sidebar (Desktop collapsible + Mobile drawer) */}
      <Sidebar
        agentName={state.agent_name}
        conversations={state.conversations}
        activeId={state.active_conversation_id}
        open={sidebarOpen}
        mobileOpen={mobileDrawer}
        onCloseMobile={() => setMobileDrawer(false)}
        onCollapseDesktop={() => setSidebarOpen(false)}
        onNewChat={() => send("new_chat")}
        onSelectChat={(id) => send("select_chat", { conversation_id: id })}
        onRenameChat={(id, title) => send("rename_chat", { conversation_id: id, title })}
        onPinChat={(id) => send("pin_chat", { conversation_id: id })}
        onDeleteChat={(id) => send("delete_chat", { conversation_id: id })}
        onOpenPlugins={() => setPluginsOpen(true)}
        onOpenContext={() => {
          setSettingsSection("context");
          setSettingsOpen(true);
        }}
        onOpenSettings={() => {
          setSettingsSection("appearance");
          setSettingsOpen(true);
        }}
      />

      {/* Elevated Inner Rounded Canvas */}
      <main className="relative flex min-w-0 flex-1 flex-col p-0 md:p-2 md:pl-0">
        <div className="relative flex min-h-0 flex-1 flex-col overflow-hidden bg-[var(--surface)] md:rounded-[14px] md:border md:border-line">
          {/* Top Canvas Header */}
          <header className="flex h-11 shrink-0 items-center justify-between gap-2 border-b border-line px-3">
            <div className="flex min-w-0 items-center gap-2">
              <button
                type="button"
                onClick={() => setMobileDrawer(true)}
                className="inline-flex h-7 w-7 items-center justify-center rounded-lg text-muted hover:bg-[var(--pill)] hover:text-ink md:hidden"
              >
                <Menu className="h-4 w-4" />
              </button>
              {!sidebarOpen ? (
                <button
                  type="button"
                  onClick={() => setSidebarOpen(true)}
                  className="hidden h-7 w-7 items-center justify-center rounded-lg text-muted hover:bg-[var(--pill)] hover:text-ink md:inline-flex"
                  title="Open sidebar"
                >
                  <PanelLeftOpen className="h-4 w-4" />
                </button>
              ) : null}
              <div className="flex min-w-0 items-center gap-1.5 text-[13px]">
                <span className="hidden truncate text-muted sm:inline" title={wsName}>
                  {state.agent_name || "Veil"}
                </span>
                <span className="hidden text-muted/50 sm:inline">/</span>
                <span className="truncate font-medium text-ink">{activeTitle}</span>
              </div>
            </div>

            <div className="flex shrink-0 items-center gap-1.5">
              {!connected ? (
                <span className="rounded-full bg-amber-500/15 px-2 py-0.5 text-[11px] text-amber-300">
                  Reconnecting…
                </span>
              ) : null}
              {messages.length > 0 ? (
                <button
                  type="button"
                  onClick={copyAllChat}
                  className="inline-flex h-7 items-center gap-1 rounded-lg px-2 text-[12px] text-muted transition hover:bg-[var(--pill)] hover:text-ink"
                >
                  {copiedAll ? <Check className="h-3.5 w-3.5 text-emerald-400" /> : <Copy className="h-3.5 w-3.5" />}
                  <span className="hidden sm:inline">{copiedAll ? "Copied" : "Copy All"}</span>
                </button>
              ) : null}
              <button
                type="button"
                onClick={() => send("toggle_stealth")}
                title={state.stealth ? "Stealth ON (hidden from screen shares)" : "Stealth OFF"}
                className={`inline-flex h-7 items-center gap-1 rounded-lg px-2 text-[12px] transition ${
                  state.stealth ? "text-emerald-400 hover:bg-emerald-500/10" : "text-muted hover:bg-[var(--pill)]"
                }`}
              >
                {state.stealth ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
              </button>
              <button
                type="button"
                onClick={() => setIdeOpen((v) => !v)}
                title="Toggle Workspace IDE"
                className={`inline-flex h-7 items-center gap-1 rounded-lg px-2 text-[11.5px] font-medium transition ${
                  ideOpen ? "bg-[var(--pill-hover)] text-ink" : "text-muted hover:bg-[var(--pill)] hover:text-ink"
                }`}
              >
                <Code2 className="h-3.5 w-3.5" />
                <span className="hidden sm:inline">IDE</span>
              </button>
              <button
                type="button"
                onClick={() => send("toggle_browser_pane")}
                title="Toggle Stealth Browser Pane"
                className={`hidden h-7 w-7 items-center justify-center rounded-lg transition md:inline-flex ${
                  state.browser_pane_visible
                    ? "bg-[var(--pill-hover)] text-ink"
                    : "text-muted hover:bg-[var(--pill)] hover:text-ink"
                }`}
              >
                <PanelRight className="h-4 w-4" />
              </button>
            </div>
          </header>

          {/* Optional Mobile Notification Permission Prompt */}
          {showNotifyPrompt ? (
            <div className="flex items-center justify-between gap-2 border-b border-line bg-[var(--card)] px-4 py-2 text-[12px]">
              <span className="flex items-center gap-2 text-ink2">
                <Bell className="h-3.5 w-3.5 text-sky-400" /> Enable push alerts for CallVeil calls
              </span>
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={async () => {
                    await Notification.requestPermission();
                    setShowNotifyPrompt(false);
                  }}
                  className="rounded-lg bg-[var(--accent)] px-2.5 py-1 text-[11.5px] font-medium text-[var(--accent-ink)]"
                >
                  Allow
                </button>
                <button type="button" onClick={() => setShowNotifyPrompt(false)} className="text-muted p-1">
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
          ) : null}

          {/* Left-edge Turn Dot Rail */}
          {messages.length > 0 ? (
            <div className="absolute left-2 top-1/2 z-20 hidden -translate-y-1/2 flex-col gap-1.5 lg:flex">
              {messages.map((m, i) => (
                <button
                  key={m.id || m.turn_id || i}
                  type="button"
                  title={(m.text || m.content || "").slice(0, 48)}
                  onClick={() => document.getElementById(`turn-${i}`)?.scrollIntoView({ behavior: "smooth", block: "center" })}
                  className={`h-1.5 w-1.5 rounded-full transition ${
                    i === messages.length - 1
                      ? "bg-ink scale-125"
                      : m.role === "user"
                      ? "bg-muted/60 hover:bg-ink"
                      : "bg-muted/30 hover:bg-ink"
                  }`}
                />
              ))}
            </div>
          ) : null}

          {/* Conversation Scroll Area */}
          <div ref={scrollRef} className="flex-1 overflow-y-auto px-4 py-4 sm:px-8">
            {!messages.length ? (
              <div className="flex h-full flex-col items-center justify-center text-center">
                <VeilLogo size={46} className="mb-4 text-ink/90" />
                <h1 className="text-[22px] font-medium tracking-tight text-ink">
                  Good to see you{state.user_name ? `, ${state.user_name}` : ""}. What&apos;s next?
                </h1>
                <p className="mt-1.5 text-[13px] text-muted">
                  {state.agent_name} is ready · {state.display_access_enabled ? "Display Hybrid" : "Display OFF"}
                </p>
              </div>
            ) : (
              <div className="mx-auto w-full max-w-[780px] space-y-1">
                {messages.map((m, i) => (
                  <TurnCard
                    key={m.id || `${m.turn_id || "m"}-${m.role}-${i}`}
                    id={`turn-${i}`}
                    message={m}
                    verboseSteps={state.settings?.conversation_steps_mode === "verbose"}
                  />
                ))}
              </div>
            )}
          </div>

          {/* Inline Permission Approval Card */}
          {approvals.length > 0 ? (
            <div className="mx-auto mb-2 w-full max-w-[820px] px-3 sm:px-6">
              {approvals.map((a) => (
                <div
                  key={a.id}
                  className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-amber-400/35 bg-amber-500/10 px-4 py-2.5"
                >
                  <div className="flex min-w-0 items-center gap-2 text-[13px] text-ink">
                    <ShieldAlert className="h-4 w-4 shrink-0 text-amber-400" />
                    <span className="truncate">{a.description}</span>
                  </div>
                  <div className="flex shrink-0 items-center gap-2">
                    <button
                      type="button"
                      onClick={() => handleApproval(a.id, false)}
                      className="rounded-lg border border-line-strong bg-[var(--card)] px-3 py-1 text-[12px] text-ink2 hover:text-ink"
                    >
                      Deny
                    </button>
                    <button
                      type="button"
                      onClick={() => handleApproval(a.id, true)}
                      className="rounded-lg bg-[var(--accent)] px-3 py-1 text-[12px] font-medium text-[var(--accent-ink)]"
                    >
                      Approve
                    </button>
                  </div>
                </div>
              ))}
            </div>
          ) : null}

          {/* Bottom Composer */}
          <Composer
            state={state}
            draft={draft}
            onDraftChange={setDraft}
            onSend={handleSendText}
            onStop={() => send("stop_turn")}
            onSetProvider={(provider, model, effort) => send("set_provider", { provider, model, effort })}
            onRefreshModels={() => send("refresh_models")}
            onSetPermission={(mode: PermissionMode) => send("set_permission", { permission_mode: mode })}
            onToggleDisplay={() =>
              send("set_display_mode", { display_mode: state.display_access_enabled ? "off" : "hybrid" })
            }
            onToggleDictate={() => send("toggle_dictate")}
            onToggleMic={() => send("toggle_mic")}
            onToggleMeeting={() => send("toggle_meeting")}
            onSnapSolve={() => send("snap_solve")}
            onToggleSound={() => send("toggle_sound")}
            onPickWorkspace={() => send("pick_workspace")}
          />
        </div>
      </main>

      {ideOpen ? (
        <Suspense fallback={null}>
          <LazyIdeDrawer
            open={ideOpen}
            workspaceDir={state.workspace_dir || ""}
            initialCode={ideSnippet.code}
            initialLang={ideSnippet.lang}
            onClose={() => setIdeOpen(false)}
            onRequest={(action, payload) =>
              wsRef.current
                ? wsRef.current.request(action, payload)
                : Promise.reject(new Error("Not connected"))
            }
          />
        </Suspense>
      ) : null}

      {/* Modals (lazy-loaded on demand to keep initial JS bundle tiny) */}
      {settingsOpen ? (
        <Suspense fallback={null}>
          <LazySettingsModal
            open={settingsOpen}
            initialSection={settingsSection}
            state={state}
            onClose={() => setSettingsOpen(false)}
            onUpdateSettings={(patch) => send("update_settings", { settings: patch })}
            onSetProvider={(provider, model, effort) => send("set_provider", { provider, model, effort })}
            onRefreshModels={() => send("refresh_models")}
            onPreviewVoice={(preset, engine, breathing) =>
              send("preview_voice", { tts_preset: preset, tts_engine: engine, tts_natural_breathing: breathing })
            }
            onInstallVoiceProfile={(profileId) => send("install_voice_profile", { profile_id: profileId })}
            onOpenDebugTerminal={() => send("open_debug_terminal")}
            onCheckUpdates={() => send("check_updates")}
            onTestCallveil={() => send("test_callveil")}
            onToggleStealth={() => send("toggle_stealth")}
            onTrainWake={() => send("train_wake_word")}
            onClearWake={() => send("clear_wake_training")}
          />
        </Suspense>
      ) : null}

      {pluginsOpen ? (
        <Suspense fallback={null}>
          <LazyPluginsModal
            open={pluginsOpen}
            plugins={state.plugins || []}
            onClose={() => setPluginsOpen(false)}
            onInstall={(spec) => send("install_plugin", { spec })}
            onDelete={(id) => send("delete_plugin", { plugin_id: id })}
          />
        </Suspense>
      ) : null}

      {/* Incoming Call Overlay (PWA / CallVeil) */}
      {incomingCall ? (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4">
          <div className="w-full max-w-sm rounded-3xl border border-line-strong bg-[var(--shell)] p-6 text-center shadow-2xl">
            <div className="mx-auto mb-3 flex h-14 w-14 items-center justify-center rounded-full bg-emerald-500/20 text-emerald-400">
              <PhoneCall className="h-6 w-6 animate-pulse" />
            </div>
            <h3 className="text-[18px] font-semibold text-ink">{incomingCall.caller} is calling</h3>
            <p className="mt-1 text-[13px] text-muted">{incomingCall.reason}</p>
            <div className="mt-5 flex justify-center gap-3">
              <button
                type="button"
                onClick={() => setIncomingCall(null)}
                className="rounded-full bg-red-500/20 px-5 py-2 text-[13px] font-medium text-red-300"
              >
                Dismiss
              </button>
              <button
                type="button"
                onClick={() => {
                  setIncomingCall(null);
                  send("toggle_mic");
                }}
                className="rounded-full bg-emerald-500 px-5 py-2 text-[13px] font-medium text-black"
              >
                Answer
              </button>
            </div>
          </div>
        </div>
      ) : null}
    </div>
  );
}
