import React, { useEffect, useRef, useState } from "react";
import { Check, Copy, Terminal, X } from "lucide-react";
import type { AppState, PermissionMode, VeilSettings } from "../types";

type SectionId = "general" | "appearance" | "voice" | "models" | "permissions" | "callveil" | "context" | "system";

interface SettingsModalProps {
  open: boolean;
  initialSection?: SectionId;
  state: AppState;
  onClose: () => void;
  onUpdateSettings: (patch: Partial<VeilSettings> & { agent_name?: string; permission_mode?: PermissionMode; execution_mode?: string }) => void;
  onSetProvider?: (provider: string, model: string, effort: string) => void;
  onRefreshModels?: () => void;
  onInstallVoiceProfile?: (profileId: string) => void;
  onOpenDebugTerminal: () => void;
  onCheckUpdates: () => void;
  onTestCallveil: () => void;
  onToggleStealth: () => void;
  onTrainWake: () => void;
  onClearWake: () => void;
}

const CopyButton: React.FC<{ value: string; label?: string }> = ({ value, label = "Copy" }) => {
  const [ok, setOk] = useState(false);
  return (
    <button
      type="button"
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(value);
          setOk(true);
          window.setTimeout(() => setOk(false), 1400);
        } catch {
          // ignore
        }
      }}
      className="inline-flex items-center gap-1 rounded-lg bg-[var(--pill)] px-2.5 py-1 text-[11.5px] text-ink2 hover:bg-[var(--pill-hover)] hover:text-ink"
    >
      {ok ? <Check className="h-3 w-3 text-emerald-400" /> : <Copy className="h-3 w-3" />}
      <span>{ok ? "Copied" : label}</span>
    </button>
  );
};

const Toggle: React.FC<{ checked: boolean; onChange: (v: boolean) => void }> = ({ checked, onChange }) => (
  <button
    type="button"
    onClick={() => onChange(!checked)}
    className={`relative h-6 w-11 rounded-full transition ${checked ? "bg-blue-500" : "bg-zinc-600"}`}
  >
    <span
      className={`absolute top-0.5 h-5 w-5 rounded-full bg-white transition ${checked ? "left-[22px]" : "left-0.5"}`}
    />
  </button>
);

const Row: React.FC<{ title: string; desc?: string; children: React.ReactNode }> = ({ title, desc, children }) => (
  <div className="flex items-center justify-between gap-4 border-b border-line py-3.5 last:border-b-0">
    <div className="min-w-0">
      <div className="text-[13.5px] font-medium text-ink">{title}</div>
      {desc ? <div className="text-[12px] text-muted">{desc}</div> : null}
    </div>
    <div className="shrink-0">{children}</div>
  </div>
);

export const SettingsModal: React.FC<SettingsModalProps> = ({
  open,
  initialSection = "appearance",
  state,
  onClose,
  onUpdateSettings,
  onSetProvider,
  onRefreshModels,
  onInstallVoiceProfile,
  onOpenDebugTerminal,
  onCheckUpdates,
  onTestCallveil,
  onToggleStealth,
  onTrainWake,
  onClearWake,
}) => {
  const [sec, setSec] = useState<SectionId>(initialSection);
  const [agentName, setAgentName] = useState(state.agent_name || "Veil");
  const [wakeWord, setWakeWord] = useState(state.settings.wake_word || "");
  const [nickname, setNickname] = useState(state.settings.user_nickname || "");
  const [personalCtx, setPersonalCtx] = useState(state.settings.personal_context || "");
  const [savedKey, setSavedKey] = useState<string>("");
  const savedTimerRef = useRef<number | null>(null);

  useEffect(() => {
    if (open) {
      setSec(initialSection);
      setAgentName(state.agent_name || "Veil");
      setWakeWord(state.settings.wake_word || "");
      setNickname(state.settings.user_nickname || "");
      setPersonalCtx(state.settings.personal_context || "");
      setSavedKey("");
    }
    // Intentionally sync only when modal opens so background WS updates never clobber typing.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, initialSection]);

  useEffect(() => {
    if (open && sec === "models") {
      const hasForProv = (state.models || []).some(
        (m) => state.provider === "auto" || m.provider === state.provider
      );
      if (!hasForProv) {
        onRefreshModels?.();
      }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, sec]);

  useEffect(() => {
    return () => {
      if (savedTimerRef.current !== null) window.clearTimeout(savedTimerRef.current);
    };
  }, []);

  const flashSaved = (key: string) => {
    setSavedKey(key);
    if (savedTimerRef.current !== null) window.clearTimeout(savedTimerRef.current);
    savedTimerRef.current = window.setTimeout(() => setSavedKey(""), 1800);
  };

  if (!open) return null;

  const s = state.settings;
  const groups: { heading: string; items: { id: SectionId; label: string }[] }[] = [
    {
      heading: "PREFERENCES",
      items: [
        { id: "general", label: "General" },
        { id: "appearance", label: "Appearance" },
        { id: "voice", label: "Voice & Subtitles" },
        { id: "context", label: "Personal Context" },
      ],
    },
    {
      heading: "AGENT",
      items: [
        { id: "models", label: "Models & CLI" },
        { id: "permissions", label: "Permissions" },
        { id: "callveil", label: "CallVeil Phone" },
      ],
    },
    {
      heading: "SYSTEM",
      items: [{ id: "system", label: "System & Updates" }],
    },
  ];

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
      <div className="fixed inset-0 bg-black/70" onClick={onClose} />
      <div className="relative z-10 flex h-[600px] max-h-[88vh] w-full max-w-[820px] overflow-hidden rounded-2xl border border-line-strong bg-[var(--shell)] shadow-2xl">
        {/* Left rail */}
        <div className="hidden w-52 shrink-0 flex-col border-r border-line bg-[var(--surface)]/60 p-3 sm:flex">
          <div className="mb-3 px-2 text-[14px] font-semibold text-ink">Settings</div>
          <div className="space-y-4 overflow-y-auto">
            {groups.map((g) => (
              <div key={g.heading}>
                <div className="mb-1 px-2 text-[10.5px] font-semibold tracking-wider text-muted">{g.heading}</div>
                <div className="space-y-0.5">
                  {g.items.map((it) => (
                    <button
                      key={it.id}
                      type="button"
                      onClick={() => setSec(it.id)}
                      className={`w-full rounded-lg px-2.5 py-1.5 text-left text-[13px] transition ${
                        sec === it.id ? "bg-[var(--pill-hover)] text-ink font-medium" : "text-ink2 hover:bg-[var(--pill)]"
                      }`}
                    >
                      {it.label}
                    </button>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Main content */}
        <div className="flex min-w-0 flex-1 flex-col">
          <div className="flex items-center justify-between border-b border-line px-5 py-3.5">
            <h2 className="text-[15px] font-semibold text-ink capitalize">
              {groups.flatMap((g) => g.items).find((i) => i.id === sec)?.label || sec}
            </h2>
            <button
              type="button"
              onClick={onClose}
              className="inline-flex h-7 w-7 items-center justify-center rounded-lg text-muted hover:bg-[var(--pill)] hover:text-ink"
            >
              <X className="h-4 w-4" />
            </button>
          </div>

          <div className="flex-1 overflow-y-auto px-5 py-3">
            {sec === "general" ? (
              <div className="rounded-xl border border-line bg-[var(--card)] px-4">
                <Row title="Assistant Name" desc="Shown across Workspace, companion pill, and Meet HUD">
                  <div className="flex gap-2">
                    <input
                      value={agentName}
                      onChange={(e) => setAgentName(e.target.value)}
                      className="w-36 rounded-lg border border-line bg-[var(--surface)] px-2.5 py-1.5 text-[13px] text-ink"
                    />
                    <button
                      type="button"
                      onClick={() => {
                        const nextName = agentName.trim() || "Veil";
                        setAgentName(nextName);
                        setWakeWord("");
                        onUpdateSettings({ agent_name: nextName });
                        flashSaved("agent");
                      }}
                      className="inline-flex items-center gap-1 rounded-lg bg-[var(--accent)] px-3 py-1.5 text-[12px] font-medium text-[var(--accent-ink)]"
                    >
                      {savedKey === "agent" ? (
                        <>
                          <Check className="h-3.5 w-3.5" /> Saved
                        </>
                      ) : (
                        "Save"
                      )}
                    </button>
                  </div>
                </Row>
                <Row title="Meeting Stealth (WDA_EXCLUDEFROMCAPTURE)" desc="Hide Veil windows from screen shares & recordings">
                  <Toggle checked={state.stealth} onChange={onToggleStealth} />
                </Row>
                <Row title="Global Hotkey" desc="Recovers companion orb to primary monitor">
                  <span className="rounded-lg bg-[var(--pill)] px-2.5 py-1 font-mono text-[12px] text-ink2">
                    {s.hotkey || "Ctrl+Space"}
                  </span>
                </Row>
              </div>
            ) : null}

            {sec === "appearance" ? (
              <div className="rounded-xl border border-line bg-[var(--card)] px-4">
                <Row title="Theme" desc="Onyx Dark or crisp Light workspace">
                  <div className="inline-flex rounded-lg bg-[var(--surface)] p-0.5 border border-line">
                    {[
                      { id: "obsidian", label: "Dark" },
                      { id: "paper", label: "Light" },
                    ].map((t) => (
                      <button
                        key={t.id}
                        type="button"
                        onClick={() => onUpdateSettings({ ui_style: t.id })}
                        className={`rounded-md px-3 py-1 text-[12px] ${
                          (t.id === "paper" ? s.ui_style === "paper" : s.ui_style !== "paper")
                            ? "bg-[var(--pill-hover)] text-ink font-medium"
                            : "text-muted hover:text-ink"
                        }`}
                      >
                        {t.label}
                      </button>
                    ))}
                  </div>
                </Row>
                <Row title="Conversation steps" desc="Choose how much detail is shown during a conversation">
                  <div className="inline-flex rounded-lg bg-[var(--surface)] p-0.5 border border-line">
                    {(["default", "verbose"] as const).map((m) => (
                      <button
                        key={m}
                        type="button"
                        onClick={() => onUpdateSettings({ conversation_steps_mode: m })}
                        className={`rounded-md px-3 py-1 text-[12px] capitalize ${
                          s.conversation_steps_mode === m
                            ? "bg-[var(--pill-hover)] text-ink font-medium"
                            : "text-muted hover:text-ink"
                        }`}
                      >
                        {m}
                      </button>
                    ))}
                  </div>
                </Row>
              </div>
            ) : null}

            {sec === "voice" ? (
              <div className="rounded-xl border border-line bg-[var(--card)] px-4">
                <Row title="Auto-start voice on launch" desc="Start listening automatically without a scripted greeting">
                  <Toggle checked={s.auto_start_voice} onChange={(v) => onUpdateSettings({ auto_start_voice: v })} />
                </Row>
                <Row title="Wake word standby" desc={`Listen silently while idle (e.g., "Hey ${state.wake_training?.effective_word || state.agent_name || "Veil"}", "Hi ${state.wake_training?.effective_word || state.agent_name || "Veil"}")`}>
                  <Toggle checked={Boolean(s.wake_word_enabled)} onChange={(v) => onUpdateSettings({ wake_word_enabled: v })} />
                </Row>
                <Row title="Wake phrase" desc="Automatically follows your Agent Name unless overridden">
                  <div className="flex gap-2">
                    <input
                      type="text"
                      value={wakeWord}
                      placeholder={state.agent_name || "Veil"}
                      onChange={(e) => setWakeWord(e.target.value)}
                      className="w-[150px] rounded-lg border border-line bg-[var(--surface)] px-2.5 py-1.5 text-[12.5px] text-ink placeholder:text-muted"
                    />
                    <button
                      type="button"
                      onClick={() => {
                        onUpdateSettings({ wake_word: wakeWord.trim() });
                        flashSaved("wake");
                      }}
                      className="inline-flex items-center gap-1 rounded-lg bg-[var(--pill)] px-3 py-1.5 text-[12px] font-medium text-ink hover:bg-[var(--pill-hover)]"
                    >
                      {savedKey === "wake" ? (
                        <>
                          <Check className="h-3.5 w-3.5 text-emerald-400" /> Saved
                        </>
                      ) : (
                        "Save"
                      )}
                    </button>
                  </div>
                </Row>
                <Row
                  title="Train wake word audio (5 samples)"
                  desc={
                    state.wake_training?.status
                      ? state.wake_training.status
                      : state.wake_training?.trained
                        ? `Trained (${state.wake_training.samples} samples) for "${state.wake_training.effective_word}"`
                        : `Say "Hey ${state.wake_training?.effective_word || state.agent_name || "Veil"}" 5 times so local audio matching recognizes your voice`
                  }
                >
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      onClick={onTrainWake}
                      disabled={Boolean(state.wake_training?.active)}
                      className="rounded-lg bg-[var(--pill)] px-3 py-1.5 text-[12px] font-medium text-ink hover:bg-[var(--pill-hover)] disabled:opacity-60"
                    >
                      {state.wake_training?.active
                        ? `Listening ${state.wake_training.count}/${state.wake_training.target}`
                        : "Train (5×)"}
                    </button>
                    {state.wake_training?.trained ? (
                      <button
                        type="button"
                        onClick={onClearWake}
                        className="rounded-lg border border-line px-2.5 py-1.5 text-[12px] text-muted hover:bg-[var(--pill)] hover:text-ink"
                      >
                        Clear
                      </button>
                    ) : null}
                  </div>
                </Row>
                <Row title="CLI Voice Preset" desc="Available voice preset for the active CLI">
                  <select
                    value={s.cli_voice}
                    onChange={(e) => onUpdateSettings({ cli_voice: e.target.value })}
                    className="rounded-lg border border-line bg-[var(--surface)] px-2.5 py-1.5 text-[12.5px] text-ink"
                  >
                    {(state.cli_voice_presets || []).map((v) => (
                      <option key={v.id} value={v.id}>
                        {v.label}
                      </option>
                    ))}
                  </select>
                </Row>
                <Row title="Show subtitles above companion" desc="Optional caption bar when speaking or one-way mode">
                  <Toggle checked={s.show_subtitles} onChange={(v) => onUpdateSettings({ show_subtitles: v })} />
                </Row>
                <Row title="Meeting Audio Device" desc="WASAPI loopback output device for Meet Mode">
                  <select
                    value={s.meet_audio_device || "auto"}
                    onChange={(e) => onUpdateSettings({ meet_audio_device: e.target.value })}
                    className="max-w-[220px] rounded-lg border border-line bg-[var(--surface)] px-2.5 py-1.5 text-[12.5px] text-ink"
                  >
                    <option value="auto">Auto (default output)</option>
                    {(state.meet_audio_devices || []).map((d) => (
                      <option key={d} value={d}>
                        {d}
                      </option>
                    ))}
                  </select>
                </Row>
                <Row title="Local Whisper Model" desc="Used lazily for Dictate, one-way mode, and Meet Mode">
                  <select
                    value={s.whisper_model || "base"}
                    onChange={(e) => onUpdateSettings({ whisper_model: e.target.value })}
                    className="rounded-lg border border-line bg-[var(--surface)] px-2.5 py-1.5 text-[12.5px] text-ink"
                  >
                    {["tiny", "base", "small", "medium"].map((m) => (
                      <option key={m} value={m}>
                        {m}
                      </option>
                    ))}
                  </select>
                </Row>
                <Row
                  title="Voice Backend & Local Fallback"
                  desc="Auto uses native CLI voice when available and shifts to local models if unavailable on your plan"
                >
                  <div className="flex items-center gap-3">
                    <select
                      value={s.voice_backend || "auto"}
                      onChange={(e) => onUpdateSettings({ voice_backend: e.target.value })}
                      className="rounded-lg border border-line bg-[var(--surface)] px-2.5 py-1.5 text-[12.5px] text-ink"
                    >
                      <option value="auto">Auto (CLI + Local Fallback)</option>
                      <option value="cli_native">CLI Native Only</option>
                      <option value="veil_local">Veil Local Models</option>
                    </select>
                    <Toggle checked={Boolean(s.local_voice_enabled)} onChange={(v) => onUpdateSettings({ local_voice_enabled: v })} />
                  </div>
                </Row>
                <div className="py-3.5">
                  <div className="mb-2 flex items-center justify-between">
                    <div>
                      <div className="text-[13.5px] font-medium text-ink">Local Voice Models (Parakeet / Whisper / Kokoro)</div>
                      <div className="text-[12px] text-muted">
                        {state.voice_install?.status || "Install local speech models directly for offline or fallback voice"}
                      </div>
                    </div>
                  </div>
                  <div className="space-y-2">
                    {(["parakeet", "lightweight", "normal"] as const).map((pid) => {
                      const prof = state.voice_install?.profiles?.[pid];
                      const label =
                        prof?.label ||
                        (pid === "parakeet"
                          ? "NVIDIA Parakeet TDT 0.6B (~650 MB · sherpa-onnx)"
                          : pid === "normal"
                          ? "Veil Normal (~1.15 GB · large-v3-turbo + Kokoro v1.0)"
                          : "Veil Lightweight (~140 MB · base.en + Edge)");
                      const installed = Boolean(prof?.installed);
                      const busy = Boolean(state.voice_install?.installing);
                      return (
                        <div
                          key={pid}
                          className="flex items-center justify-between gap-3 rounded-lg border border-line bg-[var(--surface)] px-3 py-2"
                        >
                          <div className="min-w-0">
                            <div className="truncate text-[12.5px] font-medium text-ink">{label}</div>
                          </div>
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => onInstallVoiceProfile?.(pid)}
                            className={`shrink-0 rounded-lg px-3 py-1 text-[12px] font-medium transition ${
                              installed
                                ? "bg-emerald-500/15 text-emerald-300 hover:bg-emerald-500/25"
                                : "bg-[var(--accent)] text-[var(--accent-ink)] hover:opacity-90"
                            } disabled:opacity-50`}
                          >
                            {busy ? "Installing…" : installed ? "Installed (Activate)" : "Install"}
                          </button>
                        </div>
                      );
                    })}
                  </div>
                </div>
              </div>
            ) : null}

            {sec === "models" ? (
              <div className="rounded-xl border border-line bg-[var(--card)] px-4">
                <Row title="Provider" desc="Select Google Antigravity, Codex, OpenCode, Claude, or Auto">
                  <div className="flex items-center gap-2">
                    <select
                      value={state.provider || "antigravity"}
                      onChange={(e) => {
                        const nextProv = e.target.value;
                        const firstModel = (state.models || []).find((m) => m.provider === nextProv);
                        const nextModel = firstModel?.model || "";
                        const nextEff = firstModel?.supported_efforts?.[0] || state.effort || "low";
                        onSetProvider?.(nextProv, nextModel, nextEff);
                        onRefreshModels?.();
                      }}
                      className="rounded-lg border border-line bg-[var(--surface)] px-2.5 py-1.5 text-[12.5px] text-ink"
                    >
                      <option value="auto">Auto (Default)</option>
                      <option value="antigravity">Google Antigravity (agy)</option>
                      <option value="codex">Codex CLI</option>
                      <option value="claude_cli">Claude Code CLI</option>
                      <option value="opencode_cli">OpenCode CLI</option>
                      <option value="gemini">Gemini API</option>
                      <option value="openai">OpenAI API</option>
                      <option value="openrouter">OpenRouter</option>
                      <option value="ollama">Ollama (Local)</option>
                    </select>
                    <button
                      type="button"
                      onClick={() => onRefreshModels?.()}
                      className="rounded-lg bg-[var(--pill)] px-2.5 py-1.5 text-[12px] text-ink2 hover:bg-[var(--pill-hover)]"
                    >
                      Refresh
                    </button>
                  </div>
                </Row>
                <Row
                  title="Model"
                  desc={`${(state.models || []).filter((m) => state.provider === "auto" || m.provider === state.provider).length} models available for ${state.provider}`}
                >
                  <select
                    value={state.model || ""}
                    onChange={(e) => {
                      const nextModel = e.target.value;
                      const mObj = (state.models || []).find(
                        (m) => m.provider === state.provider && (m.model === nextModel || m.family === nextModel)
                      );
                      const nextEff = mObj?.supported_efforts?.includes(state.effort)
                        ? state.effort
                        : mObj?.supported_efforts?.[0] || state.effort || "low";
                      onSetProvider?.(state.provider, nextModel, nextEff);
                    }}
                    className="max-w-[260px] rounded-lg border border-line bg-[var(--surface)] px-2.5 py-1.5 text-[12.5px] text-ink"
                  >
                    {(state.models || [])
                      .filter((m) => state.provider === "auto" || m.provider === state.provider)
                      .map((m) => (
                        <option key={`${m.provider}::${m.model}`} value={m.model}>
                          {m.title || m.model}
                        </option>
                      ))}
                  </select>
                </Row>
                <Row title="Effort Level" desc="Supported reasoning effort levels for the active model">
                  <select
                    value={state.effort || "low"}
                    onChange={(e) => onSetProvider?.(state.provider, state.model, e.target.value)}
                    className="rounded-lg border border-line bg-[var(--surface)] px-2.5 py-1.5 text-[12.5px] text-ink capitalize"
                  >
                    {(
                      (state.models || []).find(
                        (m) => m.provider === state.provider && (m.model === state.model || m.family === state.model)
                      )?.supported_efforts || ["low", "medium", "high", "xhigh"]
                    ).map((eff) => (
                      <option key={eff} value={eff} className="capitalize">
                        {eff}
                      </option>
                    ))}
                  </select>
                </Row>
                <Row title="Resolved CLI command" desc="Exact flags used by warm sessions and hidden ConPTY voice">
                  <code className="max-w-[300px] truncate rounded-lg bg-[var(--code-bg)] px-2.5 py-1 font-mono text-[11.5px] text-sky-300">
                    {state.cli_preview}
                  </code>
                </Row>
                <Row title="Target Monitor" desc="Default monitor for screenshots & annotations">
                  <select
                    value={s.target_monitor || 1}
                    onChange={(e) => onUpdateSettings({ target_monitor: Number(e.target.value) })}
                    className="rounded-lg border border-line bg-[var(--surface)] px-2.5 py-1.5 text-[12.5px] text-ink"
                  >
                    {(state.displays || [{ index: 1, name: "Display 1" }]).map((d) => (
                      <option key={d.index} value={d.index}>
                        {d.name}
                      </option>
                    ))}
                  </select>
                </Row>
              </div>
            ) : null}

            {sec === "permissions" ? (
              <div className="rounded-xl border border-line bg-[var(--card)] px-4">
                <Row title="Action Permission Mode" desc="Turbo runs all actions; Auto runs standard UI actions; Review always prompts">
                  <div className="inline-flex rounded-lg bg-[var(--surface)] p-0.5 border border-line">
                    {([
                      { id: "review", label: "Review" },
                      { id: "auto", label: "Auto" },
                      { id: "bypass", label: "Turbo" },
                    ] as const).map((p) => (
                      <button
                        key={p.id}
                        type="button"
                        onClick={() => onUpdateSettings({ permission_mode: p.id })}
                        className={`rounded-md px-3 py-1 text-[12px] ${
                          state.permission_mode === p.id
                            ? "bg-[var(--pill-hover)] text-ink font-medium"
                            : "text-muted hover:text-ink"
                        }`}
                      >
                        {p.label}
                      </button>
                    ))}
                  </div>
                </Row>
                <Row title="CLI Flags Preview">
                  <code className="rounded-lg bg-[var(--code-bg)] px-2.5 py-1 font-mono text-[11.5px] text-sky-300">
                    {state.cli_preview}
                  </code>
                </Row>
              </div>
            ) : null}

            {sec === "callveil" ? (
              <div className="space-y-3">
                <div className="rounded-xl border border-line bg-[var(--card)] px-4">
                  <Row title="Enable CallVeil Remote" desc="Sync calls, approvals, and push alerts with your phone PWA">
                    <Toggle checked={s.callveil_enabled} onChange={(v) => onUpdateSettings({ callveil_enabled: v })} />
                  </Row>
                  <Row title="Pairing Link" desc="Open on your phone browser to pair">
                    <CopyButton value={state.pairing_info.pair_url} label="Copy Link" />
                  </Row>
                  <Row title="Pairing ID" desc={state.pairing_info.device_id}>
                    <CopyButton value={state.pairing_info.device_id} label="Copy ID" />
                  </Row>
                  <Row title="Pair Key" desc="••••••••••••••••">
                    <CopyButton value={state.pairing_info.secret} label="Copy Key" />
                  </Row>
                </div>
                <button
                  type="button"
                  onClick={onTestCallveil}
                  className="rounded-xl bg-[var(--accent)] px-4 py-2 text-[13px] font-medium text-[var(--accent-ink)]"
                >
                  Send Test Ring / Alert
                </button>
              </div>
            ) : null}

            {sec === "context" ? (
              <div className="space-y-3">
                <div>
                  <label className="mb-1 block text-[12px] text-muted">How should I address you?</label>
                  <input
                    value={nickname}
                    onChange={(e) => setNickname(e.target.value)}
                    placeholder="e.g., Mr. Mehta or Jay"
                    className="w-full rounded-xl border border-line bg-[var(--card)] px-3 py-2 text-[13.5px] text-ink"
                  />
                </div>
                <div>
                  <label className="mb-1 block text-[12px] text-muted">Personal Context (%APPDATA%\Veil\profile.md)</label>
                  <textarea
                    value={personalCtx}
                    onChange={(e) => setPersonalCtx(e.target.value)}
                    rows={9}
                    placeholder="Your role, preferences, and background..."
                    className="w-full rounded-xl border border-line bg-[var(--card)] px-3 py-2.5 text-[13px] text-ink font-mono leading-relaxed focus:outline-none focus:border-line-strong"
                  />
                </div>
                <button
                  type="button"
                  onClick={() => {
                    onUpdateSettings({
                      user_nickname: nickname.trim(),
                      personal_context: personalCtx,
                    });
                    flashSaved("context");
                  }}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-[var(--accent)] px-4 py-2 text-[13px] font-medium text-[var(--accent-ink)]"
                >
                  {savedKey === "context" ? (
                    <>
                      <Check className="h-4 w-4" /> Saved
                    </>
                  ) : (
                    "Save Personal Context"
                  )}
                </button>
              </div>
            ) : null}

            {sec === "system" ? (
              <div className="rounded-xl border border-line bg-[var(--card)] px-4">
                <Row title="Veil Version" desc={state.update_status || `v${state.version}`}>
                  <button
                    type="button"
                    onClick={onCheckUpdates}
                    className="rounded-lg bg-[var(--pill)] px-3 py-1.5 text-[12px] text-ink2 hover:bg-[var(--pill-hover)]"
                  >
                    Check Updates
                  </button>
                </Row>
                <Row title="CLI Debug Terminal" desc="Normal voice & agent runs stay hidden in ConPTY">
                  <button
                    type="button"
                    onClick={onOpenDebugTerminal}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-[var(--pill)] px-3 py-1.5 text-[12px] text-ink2 hover:bg-[var(--pill-hover)]"
                  >
                    <Terminal className="h-3.5 w-3.5" /> Open Debug Terminal
                  </button>
                </Row>
              </div>
            ) : null}
          </div>
        </div>
      </div>
    </div>
  );
};
