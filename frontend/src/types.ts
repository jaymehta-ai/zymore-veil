export type VoiceStatus = "idle" | "connecting" | "listening" | "speaking" | "dictating";
export type PermissionMode = "auto" | "review" | "bypass";
export type DisplayMode = "hybrid" | "off";

export interface ConversationSummary {
  id: string;
  title: string;
  created_at?: string;
  updated_at?: string;
  workspace_path?: string;
  provider?: string;
  model?: string;
  message_count?: number;
  pinned?: boolean;
}

export interface ToolStep {
  step_id: string;
  kind?: string;
  type?: string;
  label: string;
  detail?: string;
  status: "running" | "done" | "error";
  duration_ms?: number;
}

export interface FileChange {
  path: string;
  added: number;
  removed: number;
  status?: string;
}

export interface ChatMessage {
  id?: string;
  ts?: string;
  role: "user" | "assistant" | "system";
  text?: string;
  content?: string;
  provider?: string;
  model?: string;
  thinking_text?: string;
  thinking_ms?: number;
  thinking_tokens?: number;
  steps?: ToolStep[];
  file_changes?: FileChange[];
  duration_ms?: number;
  error?: string;
  live?: boolean;
  is_thinking?: boolean;
  turn_id?: string;
}

export interface ModelEntry {
  provider: string;
  model: string;
  family?: string;
  title?: string;
  sub?: string;
  available?: boolean;
  supports_effort?: boolean;
  supported_efforts?: string[];
}

export interface PluginEntry {
  id: string;
  name: string;
  command?: string;
  args?: string[];
  url?: string;
  enabled?: boolean;
  source?: string;
}

export interface VoicePreset {
  id: string;
  label: string;
}

export interface DisplayInfo {
  index: number;
  name: string;
  is_primary?: boolean;
}

export interface PairingInfo {
  server_url: string;
  device_id: string;
  secret: string;
  pair_url: string;
}

export interface VeilSettings {
  ui_style: string;
  bar_style: string;
  conversation_steps_mode: "default" | "verbose";
  auto_start_voice: boolean;
  wake_word_enabled: boolean;
  wake_word: string;
  local_voice_enabled: boolean;
  voice_backend: string;
  tts_enabled?: boolean;
  tts_engine?: string;
  tts_preset?: string;
  tts_voice?: string;
  kokoro_voice?: string;
  tts_natural_breathing?: boolean;
  tts_stream_live?: boolean;
  speech_mode?: string;
  barge_in_enabled?: boolean;
  vad_engine?: string;
  stt_engine?: string;
  cli_voice: string;
  show_subtitles: boolean;
  sound_enabled: boolean;
  vad_silence_ms: number;
  whisper_model: string;
  whisper_device: string;
  meet_audio_device: string;
  tts_output_device?: string;
  target_monitor: number;
  hotkey: string;
  stealth_capture: boolean;
  callveil_enabled: boolean;
  callveil_url: string;
  away_phone_alerts: boolean;
  callveil_notify_mode: string;
  profile_first_name: string;
  profile_last_name: string;
  profile_email: string;
  profile_phone: string;
  personal_context: string;
  user_nickname: string;
}

export interface WakeTrainingState {
  active: boolean;
  count: number;
  target: number;
  status: string;
  trained: boolean;
  samples: number;
  effective_word: string;
}

export interface VoiceState {
  status: VoiceStatus;
  mic_active: boolean;
  dictating: boolean;
  pty_live: boolean;
  sound_enabled: boolean;
  cli_voice: string;
  meet_active: boolean;
}

export interface VoiceProfileStatus {
  id: string;
  label: string;
  stt_engine?: string;
  tts_engine?: string;
  download_mb?: number;
  installed: boolean;
}

export interface VoiceInstallState {
  installing: boolean;
  status: string;
  profiles: Record<string, VoiceProfileStatus>;
}

export interface AppState {
  conversations: ConversationSummary[];
  active_conversation_id: string;
  active_conversation: {
    id: string;
    meta?: Record<string, unknown>;
    messages: ChatMessage[];
  } | null;
  provider: string;
  model: string;
  effort: string;
  permission_mode: PermissionMode;
  display_mode: DisplayMode;
  display_access_enabled: boolean;
  stealth: boolean;
  agent_name: string;
  user_name: string;
  workspace_dir: string;
  recent_workspaces: string[];
  git_branch: string;
  busy: boolean;
  models: ModelEntry[];
  plugins: PluginEntry[];
  browser_pane_visible: boolean;
  cli_preview: string;
  cli_voice_presets: VoicePreset[];
  displays: DisplayInfo[];
  meet_audio_devices: string[];
  output_devices?: string[];
  cached_whisper_models?: string[];
  update_status: string;
  update_available: boolean;
  version: string;
  settings: VeilSettings;
  voice_state: VoiceState;
  voice_install?: VoiceInstallState;
  wake_training?: WakeTrainingState;
  pairing_info: PairingInfo;
}

export interface PermissionPrompt {
  id: string;
  description: string;
}

export interface TurnEvent {
  event:
    | "turn_start"
    | "thinking_delta"
    | "thinking_done"
    | "step_start"
    | "step_update"
    | "step_done"
    | "text_delta"
    | "file_changes"
    | "turn_done";
  turn_id: string;
  text?: string;
  user_text?: string;
  full_text?: string;
  thinking_text?: string;
  thinking_ms?: number;
  duration_ms?: number;
  tokens?: number;
  step_id?: string;
  kind?: string;
  label?: string;
  detail?: string;
  status?: "running" | "done" | "error";
  steps?: ToolStep[];
  files?: FileChange[];
  file_changes?: FileChange[];
  error?: string;
  aborted?: boolean;
  ts?: string;
  provider?: string;
  model?: string;
}
