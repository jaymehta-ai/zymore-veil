import type {
  AppState,
  ChatMessage,
  FileChange,
  PermissionMode,
  ToolStep,
  TurnEvent,
  VoiceStatus,
} from "../types";

const asStr = (v: unknown, fallback = ""): string => (typeof v === "string" ? v : v == null ? fallback : String(v));
const asArr = <T,>(v: unknown): T[] => (Array.isArray(v) ? (v as T[]) : []);
const asBool = (v: unknown, fallback = false): boolean => (typeof v === "boolean" ? v : fallback);
const asNum = (v: unknown, fallback = 0): number => (typeof v === "number" && Number.isFinite(v) ? v : fallback);

export function normalizeStep(raw: unknown, idx = 0): ToolStep {
  const s = (raw && typeof raw === "object" ? raw : {}) as Record<string, unknown>;
  const status = asStr(s.status, "done").toLowerCase();
  return {
    step_id: asStr(s.step_id, `step-${idx}`),
    kind: asStr(s.kind || s.type, "mcp"),
    type: asStr(s.type || s.kind, "mcp"),
    label: asStr(s.label, "Step"),
    detail: asStr(s.detail, ""),
    status: status === "running" || status === "error" ? status : "done",
    duration_ms: asNum(s.duration_ms, 0),
  };
}

export function normalizeFileChange(raw: unknown): FileChange {
  const f = (raw && typeof raw === "object" ? raw : {}) as Record<string, unknown>;
  return {
    path: asStr(f.path, ""),
    added: asNum(f.added, 0),
    removed: asNum(f.removed, 0),
    status: asStr(f.status, "modified"),
  };
}

export function normalizeMessage(raw: unknown): ChatMessage {
  const m = (raw && typeof raw === "object" ? raw : {}) as Record<string, unknown>;
  const roleRaw = asStr(m.role, "assistant").toLowerCase();
  const role: ChatMessage["role"] = roleRaw === "user" || roleRaw === "system" ? roleRaw : "assistant";
  return {
    id: asStr(m.id, "") || undefined,
    ts: asStr(m.ts, "") || undefined,
    role,
    text: asStr(m.text ?? m.content, ""),
    content: asStr(m.content ?? m.text, ""),
    provider: asStr(m.provider, ""),
    model: asStr(m.model, ""),
    thinking_text: asStr(m.thinking_text, ""),
    thinking_ms: asNum(m.thinking_ms, 0),
    thinking_tokens: asNum(m.thinking_tokens, 0),
    steps: asArr(m.steps).map((st, i) => normalizeStep(st, i)),
    file_changes: asArr(m.file_changes).map(normalizeFileChange),
    duration_ms: m.duration_ms !== undefined ? asNum(m.duration_ms, 0) : undefined,
    error: asStr(m.error, ""),
    live: asBool(m.live, false),
    is_thinking: asBool(m.is_thinking, false),
    turn_id: asStr(m.turn_id, "") || undefined,
  };
}

export function normalizeTurnEvent(raw: unknown): TurnEvent {
  const e = (raw && typeof raw === "object" ? raw : {}) as Record<string, unknown>;
  const statusRaw = asStr(e.status, "").toLowerCase();
  return {
    event: asStr(e.event, "text_delta") as TurnEvent["event"],
    turn_id: asStr(e.turn_id, "turn-unknown"),
    text: asStr(e.text, ""),
    user_text: asStr(e.user_text, ""),
    full_text: e.full_text !== undefined ? asStr(e.full_text, "") : undefined,
    thinking_text: e.thinking_text !== undefined ? asStr(e.thinking_text, "") : undefined,
    thinking_ms: e.thinking_ms !== undefined ? asNum(e.thinking_ms, 0) : undefined,
    duration_ms: e.duration_ms !== undefined ? asNum(e.duration_ms, 0) : undefined,
    tokens: e.tokens !== undefined ? asNum(e.tokens, 0) : undefined,
    step_id: asStr(e.step_id, "") || undefined,
    kind: asStr(e.kind, "") || undefined,
    label: asStr(e.label, "") || undefined,
    detail: asStr(e.detail, "") || undefined,
    status: statusRaw === "running" || statusRaw === "error" || statusRaw === "done" ? statusRaw : undefined,
    steps: Array.isArray(e.steps) ? e.steps.map((s, i) => normalizeStep(s, i)) : undefined,
    files: Array.isArray(e.files) ? e.files.map(normalizeFileChange) : undefined,
    file_changes: Array.isArray(e.file_changes) ? e.file_changes.map(normalizeFileChange) : undefined,
    error: asStr(e.error, ""),
    aborted: asBool(e.aborted, false),
    ts: asStr(e.ts, "") || undefined,
    provider: asStr(e.provider, "") || undefined,
    model: asStr(e.model, "") || undefined,
  };
}

export function normalizeAppState(raw: unknown, fallback: AppState): AppState {
  if (!raw || typeof raw !== "object") return fallback;
  const r = raw as Record<string, unknown>;
  const s = (r.settings && typeof r.settings === "object" ? r.settings : {}) as Record<string, unknown>;
  const vs = (r.voice_state && typeof r.voice_state === "object" ? r.voice_state : {}) as Record<string, unknown>;
  const pi = (r.pairing_info && typeof r.pairing_info === "object" ? r.pairing_info : {}) as Record<string, unknown>;
  const ac = r.active_conversation && typeof r.active_conversation === "object"
    ? (r.active_conversation as Record<string, unknown>)
    : null;

  const permRaw = asStr(r.permission_mode, fallback.permission_mode).toLowerCase();
  const permission_mode: PermissionMode =
    permRaw === "bypass" || permRaw === "turbo" ? "bypass" : permRaw === "review" ? "review" : "auto";

  const vStatusRaw = asStr(vs.status, fallback.voice_state.status).toLowerCase();
  const vStatus: VoiceStatus = (
    ["idle", "connecting", "listening", "speaking", "dictating"].includes(vStatusRaw) ? vStatusRaw : "idle"
  ) as VoiceStatus;

  return {
    ...fallback,
    conversations: asArr(r.conversations).map((c) => {
      const co = (c && typeof c === "object" ? c : {}) as Record<string, unknown>;
      return {
        id: asStr(co.id, ""),
        title: asStr(co.title, "New Conversation"),
        created_at: asStr(co.created_at, ""),
        updated_at: asStr(co.updated_at, ""),
        workspace_path: asStr(co.workspace_path, ""),
        provider: asStr(co.provider, ""),
        model: asStr(co.model, ""),
        message_count: asNum(co.message_count, 0),
        pinned: asBool(co.pinned, false),
      };
    }).filter((c) => Boolean(c.id)),
    active_conversation_id: asStr(r.active_conversation_id, ""),
    active_conversation: ac
      ? {
          id: asStr(ac.id, ""),
          meta: ac.meta && typeof ac.meta === "object" ? (ac.meta as Record<string, unknown>) : {},
          messages: asArr(ac.messages).map(normalizeMessage),
        }
      : null,
    provider: asStr(r.provider, fallback.provider || "antigravity"),
    model: asStr(r.model, ""),
    effort: asStr(r.effort, "low"),
    permission_mode,
    display_mode: asStr(r.display_mode, "hybrid") === "off" ? "off" : "hybrid",
    display_access_enabled: asBool(r.display_access_enabled, fallback.display_access_enabled),
    stealth: asBool(r.stealth, fallback.stealth),
    agent_name: asStr(r.agent_name, "Veil") || "Veil",
    user_name: asStr(r.user_name, ""),
    workspace_dir: asStr(r.workspace_dir, ""),
    recent_workspaces: asArr<string>(r.recent_workspaces).map((x) => asStr(x)).filter(Boolean),
    git_branch: asStr(r.git_branch, ""),
    busy: asBool(r.busy, false),
    models: asArr(r.models),
    plugins: asArr(r.plugins),
    browser_pane_visible: asBool(r.browser_pane_visible, false),
    cli_preview: asStr(r.cli_preview, fallback.cli_preview),
    cli_voice_presets: asArr(r.cli_voice_presets),
    displays: asArr(r.displays),
    meet_audio_devices: asArr<string>(r.meet_audio_devices).map((x) => asStr(x)).filter(Boolean),
    output_devices: asArr<string>(r.output_devices).map((x) => asStr(x)).filter(Boolean),
    update_status: asStr(r.update_status, ""),
    update_available: asBool(r.update_available, false),
    version: asStr(r.version, fallback.version),
    settings: {
      ...fallback.settings,
      ui_style: asStr(s.ui_style, fallback.settings.ui_style),
      bar_style: asStr(s.bar_style, fallback.settings.bar_style),
      conversation_steps_mode: asStr(s.conversation_steps_mode, "default") === "verbose" ? "verbose" : "default",
      auto_start_voice: asBool(s.auto_start_voice, fallback.settings.auto_start_voice),
      wake_word_enabled: asBool(s.wake_word_enabled, false),
      wake_word: asStr(s.wake_word, ""),
      local_voice_enabled: asBool(s.local_voice_enabled, false),
      voice_backend: asStr(s.voice_backend, "auto"),
      cli_voice: asStr(s.cli_voice, ""),
      show_subtitles: asBool(s.show_subtitles, false),
      sound_enabled: asBool(s.sound_enabled, true),
      vad_silence_ms: asNum(s.vad_silence_ms, 1000),
      whisper_model: asStr(s.whisper_model, "base"),
      whisper_device: asStr(s.whisper_device, "auto"),
      meet_audio_device: asStr(s.meet_audio_device, "auto"),
      tts_output_device: asStr(s.tts_output_device, "auto"),
      target_monitor: asNum(s.target_monitor, 1),
      hotkey: asStr(s.hotkey, "Ctrl+Space"),
      stealth_capture: asBool(s.stealth_capture, true),
      callveil_enabled: asBool(s.callveil_enabled, true),
      callveil_url: asStr(s.callveil_url, ""),
      away_phone_alerts: asBool(s.away_phone_alerts, false),
      callveil_notify_mode: asStr(s.callveil_notify_mode, "call"),
      profile_first_name: asStr(s.profile_first_name, ""),
      profile_last_name: asStr(s.profile_last_name, ""),
      profile_email: asStr(s.profile_email, ""),
      profile_phone: asStr(s.profile_phone, ""),
      personal_context: asStr(s.personal_context, ""),
      user_nickname: asStr(s.user_nickname, ""),
    },
    voice_state: {
      status: vStatus,
      mic_active: asBool(vs.mic_active, false),
      dictating: asBool(vs.dictating, false),
      pty_live: asBool(vs.pty_live, false),
      sound_enabled: asBool(vs.sound_enabled, true),
      cli_voice: asStr(vs.cli_voice, ""),
      meet_active: asBool(vs.meet_active, false),
    },
    voice_install: (() => {
      const vi = r.voice_install && typeof r.voice_install === "object" ? (r.voice_install as Record<string, unknown>) : {};
      const rawProfiles = vi.profiles && typeof vi.profiles === "object" ? (vi.profiles as Record<string, unknown>) : {};
      return {
        installing: asBool(vi.installing, false),
        status: asStr(vi.status, ""),
        profiles: rawProfiles as NonNullable<AppState["voice_install"]>["profiles"],
      };
    })(),
    wake_training: (() => {
      const wt = r.wake_training && typeof r.wake_training === "object" ? (r.wake_training as Record<string, unknown>) : {};
      return {
        active: asBool(wt.active, false),
        count: asNum(wt.count, 0),
        target: asNum(wt.target, 5),
        status: asStr(wt.status, ""),
        trained: asBool(wt.trained, false),
        samples: asNum(wt.samples, 0),
        effective_word: asStr(wt.effective_word, asStr(r.agent_name, "Veil") || "Veil"),
      };
    })(),
    pairing_info: {
      server_url: asStr(pi.server_url, ""),
      device_id: asStr(pi.device_id, ""),
      secret: asStr(pi.secret, ""),
      pair_url: asStr(pi.pair_url, ""),
    },
  };
}
