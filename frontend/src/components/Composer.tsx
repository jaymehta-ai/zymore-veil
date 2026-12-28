import React, { useEffect, useRef, useState } from "react";
import {
  ArrowUp,
  Camera,
  Check,
  ChevronDown,
  Folder,
  Gauge,
  GitBranch,
  Laptop,
  Mic,
  MicOff,
  Monitor,
  MonitorOff,
  Plus,
  RefreshCw,
  Shield,
  Sparkles,
  Square,
  Volume2,
  VolumeX,
  AudioLines,
} from "lucide-react";
import type { AppState, PermissionMode } from "../types";

interface ComposerProps {
  state: AppState;
  draft: string;
  onDraftChange: (v: string) => void;
  onSend: (text: string) => void;
  onStop: () => void;
  onSetProvider: (provider: string, model: string, effort: string) => void;
  onRefreshModels: () => void;
  onSetPermission: (mode: PermissionMode) => void;
  onToggleDisplay: () => void;
  onToggleDictate: () => void;
  onToggleMic: () => void;
  onToggleMeeting: () => void;
  onSnapSolve: () => void;
  onToggleSound: () => void;
  onPickWorkspace: () => void;
}

const PROVIDER_TABS: { id: string; label: string }[] = [
  { id: "antigravity", label: "Google Antigravity" },
  { id: "codex", label: "Codex" },
  { id: "opencode_cli", label: "OpenCode" },
  { id: "claude_cli", label: "Claude" },
  { id: "all", label: "All" },
];
const PERM_META: Record<PermissionMode, { label: string; desc: string }> = {
  review: { label: "Review", desc: "Always ask via foreground card & phone" },
  auto: { label: "Auto", desc: "Run normal clicks & typing automatically" },
  bypass: { label: "Turbo", desc: "Execute all actions with zero prompts" },
};

export const Composer: React.FC<ComposerProps> = ({
  state,
  draft,
  onDraftChange,
  onSend,
  onStop,
  onSetProvider,
  onRefreshModels,
  onSetPermission,
  onToggleDisplay,
  onToggleDictate,
  onToggleMic,
  onToggleMeeting,
  onSnapSolve,
  onToggleSound,
  onPickWorkspace,
}) => {
  const taRef = useRef<HTMLTextAreaElement | null>(null);
  const fileRef = useRef<HTMLInputElement | null>(null);
  const [openMenu, setOpenMenu] = useState<null | "model" | "effort" | "perm">(null);
  const [providerTab, setProviderTab] = useState<string>(state.provider || "antigravity");

  useEffect(() => {
    if (state.provider && state.provider !== "auto") {
      setProviderTab(state.provider);
    }
  }, [state.provider]);
  const menuWrapRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const ta = taRef.current;
    if (!ta) return;
    ta.style.height = "auto";
    ta.style.height = `${Math.min(180, Math.max(40, ta.scrollHeight))}px`;
  }, [draft]);

  useEffect(() => {
    const onDocClick = (e: MouseEvent) => {
      if (menuWrapRef.current && !menuWrapRef.current.contains(e.target as Node)) {
        setOpenMenu(null);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpenMenu(null);
    };
    document.addEventListener("mousedown", onDocClick);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDocClick);
      document.removeEventListener("keydown", onKey);
    };
  }, []);

  const submit = () => {
    const clean = draft.trim();
    if (!clean) return;
    onSend(clean);
    onDraftChange("");
  };

  const handleAttach = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      const txt = typeof reader.result === "string" ? reader.result.slice(0, 6000) : "";
      onDraftChange(`${draft}${draft ? "\n\n" : ""}[Attached: ${file.name}]\n\`\`\`\n${txt}\n\`\`\`\n`);
    };
    reader.readAsText(file);
    e.target.value = "";
  };

  const folderName = state.workspace_dir
    ? state.workspace_dir.split(/[\\/]/).filter(Boolean).pop() || state.workspace_dir
    : "No folder";
  const safeModels = Array.isArray(state.models) ? state.models : [];
  const safeProvider = state.provider || "antigravity";
  const curModelObj = safeModels.find(
    (m) => m.provider === safeProvider && (m.model === state.model || m.family === state.model)
  );
  const modelLabel = curModelObj?.title || state.model || (safeProvider === "antigravity" ? "Google Antigravity" : safeProvider.replace("_cli", ""));
  const supportsEffort = curModelObj ? curModelObj.supports_effort !== false : true;
  const efforts = curModelObj?.supported_efforts?.length
    ? curModelObj.supported_efforts
    : supportsEffort
    ? ["low", "medium", "high", "xhigh"]
    : [];
  const activeTab = providerTab || safeProvider || "antigravity";
  const filteredModels =
    activeTab === "all" ? safeModels : safeModels.filter((m) => m.provider === activeTab);
  const perm = (state.permission_mode === "bypass" ? "bypass" : state.permission_mode === "review" ? "review" : "auto") as PermissionMode;
  const vStatus = state.voice_state?.status || "idle";
  const isMicActive = Boolean(state.voice_state?.mic_active);
  const isDictating = Boolean(state.voice_state?.dictating);
  const soundOn = Boolean(state.voice_state?.sound_enabled);

  return (
    <div ref={menuWrapRef} className="relative mx-auto w-full max-w-[820px] px-3 pb-3 sm:px-6 sm:pb-4">
      {/* Top context strip */}
      <div className="mb-1.5 flex flex-wrap items-center gap-1.5 px-1 text-[11.5px] text-muted">
        <span className="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5">
          <Laptop className="h-3 w-3" /> This Computer
        </span>
        <span className="opacity-35">|</span>
        <button
          type="button"
          onClick={onPickWorkspace}
          className="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 transition hover:bg-[var(--pill)] hover:text-ink"
        >
          <Folder className="h-3 w-3" /> {folderName}
        </button>
        {state.git_branch ? (
          <>
            <span className="opacity-35">|</span>
            <span className="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5">
              <GitBranch className="h-3 w-3" /> {state.git_branch}
            </span>
          </>
        ) : null}
        <span className="opacity-35">|</span>
        <button
          type="button"
          onClick={onToggleDisplay}
          className={`inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 font-medium transition ${
            state.display_access_enabled
              ? "text-emerald-400 hover:bg-emerald-500/10"
              : "text-red-400 hover:bg-red-500/10"
          }`}
        >
          {state.display_access_enabled ? <Monitor className="h-3 w-3" /> : <MonitorOff className="h-3 w-3" />}
          {state.display_access_enabled ? "Display ON" : "Display OFF"}
        </button>
      </div>

      {/* Main rounded composer box */}
      <div className="rounded-2xl border border-line bg-[var(--composer)] shadow-lg shadow-black/20 transition focus-within:border-line-strong">
        <textarea
          ref={taRef}
          value={draft}
          onChange={(e) => onDraftChange(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              submit();
            }
          }}
          placeholder={
            isDictating
              ? "Listening for dictation… speak and text will appear here"
              : `Ask ${state.agent_name || "Veil"} anything…`
          }
          rows={1}
          className="w-full resize-none bg-transparent px-4 pt-3 pb-2 text-[14px] leading-relaxed text-ink placeholder:text-muted focus:outline-none"
        />

        {/* Toolbar row */}
        <div className="flex flex-wrap items-center justify-between gap-2 px-2.5 pb-2.5 pt-1">
          <div className="flex flex-wrap items-center gap-1">
            <input ref={fileRef} type="file" className="hidden" onChange={handleAttach} />
            <button
              type="button"
              onClick={() => fileRef.current?.click()}
              title="Attach file"
              className="inline-flex h-7 w-7 items-center justify-center rounded-full text-muted transition hover:bg-[var(--pill)] hover:text-ink"
            >
              <Plus className="h-4 w-4" />
            </button>

            {/* Provider / Model picker */}
            <div className="relative">
              <button
                type="button"
                onClick={() => {
                  const next = openMenu === "model" ? null : "model";
                  setOpenMenu(next);
                  if (next === "model") {
                    const targetTab = safeProvider === "auto" ? "antigravity" : safeProvider;
                    setProviderTab(targetTab);
                    if (!safeModels.some((m) => m.provider === "antigravity")) {
                      onRefreshModels();
                    }
                  }
                }}
                className="inline-flex h-7 items-center gap-1.5 rounded-full bg-[var(--pill)] px-2.5 text-[12px] text-ink2 transition hover:bg-[var(--pill-hover)] hover:text-ink"
              >
                <Sparkles className="h-3 w-3 text-muted" />
                <span className="max-w-[150px] truncate">{modelLabel}</span>
                <ChevronDown className="h-3 w-3 text-muted" />
              </button>

              {openMenu === "model" ? (
                <div className="absolute bottom-9 left-0 z-40 w-84 max-w-[88vw] overflow-hidden rounded-2xl border border-line-strong bg-[var(--shell)] p-2 shadow-2xl">
                  <div className="mb-1.5 flex items-center justify-between px-2 py-1 text-[11px] font-medium uppercase tracking-wider text-muted">
                    <span>Models</span>
                    <button
                      type="button"
                      onClick={onRefreshModels}
                      className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 normal-case text-ink2 hover:bg-[var(--pill)]"
                    >
                      <RefreshCw className="h-3 w-3" /> Refresh
                    </button>
                  </div>
                  <div className="mb-1.5 flex flex-wrap gap-1 px-1">
                    {PROVIDER_TABS.filter(
                      (t) =>
                        t.id === "all" ||
                        t.id === "antigravity" ||
                        t.id === safeProvider ||
                        safeModels.some((m) => m.provider === t.id)
                    ).map((tab) => (
                      <button
                        key={tab.id}
                        type="button"
                        onClick={() => {
                          setProviderTab(tab.id);
                          if (tab.id !== "all" && !safeModels.some((m) => m.provider === tab.id)) {
                            onRefreshModels();
                          }
                        }}
                        className={`rounded-lg px-2 py-1 text-[11px] font-medium transition ${
                          activeTab === tab.id
                            ? "bg-[var(--accent)] text-[var(--accent-ink)]"
                            : "bg-[var(--pill)] text-ink2 hover:bg-[var(--pill-hover)]"
                        }`}
                      >
                        {tab.label}
                      </button>
                    ))}
                  </div>
                  <div className="max-h-60 overflow-y-auto space-y-0.5">
                    {filteredModels.length ? (
                      filteredModels.map((m) => {
                        const selected = m.provider === state.provider && (m.model === state.model || m.family === state.model);
                        return (
                          <button
                            key={`${m.provider}::${m.model}`}
                            type="button"
                            onClick={() => {
                              const nextEff =
                                m.supported_efforts?.includes(state.effort)
                                  ? state.effort
                                  : m.supported_efforts?.[0] || "low";
                              onSetProvider(m.provider, m.model, nextEff);
                              setOpenMenu(null);
                            }}
                            className={`flex w-full items-center justify-between rounded-xl px-2.5 py-2 text-left text-[12.5px] transition ${
                              selected ? "bg-[var(--pill-hover)] text-ink" : "text-ink2 hover:bg-[var(--pill)]"
                            }`}
                          >
                            <div className="min-w-0">
                              <div className="truncate font-medium">{m.title || m.model || m.provider}</div>
                              <div className="truncate text-[11px] text-muted">{m.provider}</div>
                            </div>
                            {selected ? <Check className="h-3.5 w-3.5 shrink-0 text-emerald-400" /> : null}
                          </button>
                        );
                      })
                    ) : (
                      <div className="px-2.5 py-3 text-[12px] text-muted">
                        No models loaded for this provider yet. Click Refresh to fetch from device.
                      </div>
                    )}
                  </div>
                </div>
              ) : null}
            </div>

            {/* Effort Levels tab/pill */}
            <div className="relative">
              <button
                type="button"
                onClick={() => setOpenMenu((m) => (m === "effort" ? null : "effort"))}
                disabled={!efforts.length}
                title={efforts.length ? "Select reasoning effort level" : "Active model does not use effort levels"}
                className="inline-flex h-7 items-center gap-1.5 rounded-full bg-[var(--pill)] px-2.5 text-[12px] text-ink2 transition hover:bg-[var(--pill-hover)] hover:text-ink disabled:opacity-45"
              >
                <Gauge className="h-3 w-3 text-muted" />
                <span className="capitalize">{efforts.length ? state.effort || efforts[0] : "Standard"}</span>
                <ChevronDown className="h-3 w-3 text-muted" />
              </button>

              {openMenu === "effort" && efforts.length ? (
                <div className="absolute bottom-9 left-0 z-40 w-52 rounded-2xl border border-line-strong bg-[var(--shell)] p-1.5 shadow-2xl">
                  <div className="mb-1 px-2.5 py-1 text-[11px] font-medium uppercase tracking-wider text-muted">
                    Effort Level
                  </div>
                  {efforts.map((eff) => {
                    const active = (state.effort || "low").toLowerCase() === eff.toLowerCase();
                    return (
                      <button
                        key={eff}
                        type="button"
                        onClick={() => {
                          onSetProvider(safeProvider, state.model, eff);
                          setOpenMenu(null);
                        }}
                        className={`flex w-full items-center justify-between rounded-xl px-3 py-2 text-left text-[12.5px] capitalize transition ${
                          active ? "bg-[var(--pill-hover)] text-ink font-medium" : "text-ink2 hover:bg-[var(--pill)]"
                        }`}
                      >
                        <span>{eff}</span>
                        {active ? <Check className="h-3.5 w-3.5 text-emerald-400" /> : null}
                      </button>
                    );
                  })}
                </div>
              ) : null}
            </div>

            {/* Permission pill (Review / Auto / Turbo) */}
            <div className="relative">
              <button
                type="button"
                onClick={() => setOpenMenu((m) => (m === "perm" ? null : "perm"))}
                className={`inline-flex h-7 items-center gap-1 rounded-full px-2.5 text-[12px] transition ${
                  perm === "bypass"
                    ? "bg-amber-500/15 text-amber-300 hover:bg-amber-500/25"
                    : perm === "review"
                    ? "bg-sky-500/15 text-sky-300 hover:bg-sky-500/25"
                    : "bg-[var(--pill)] text-ink2 hover:bg-[var(--pill-hover)]"
                }`}
              >
                <Shield className="h-3 w-3" />
                <span>{PERM_META[perm].label}</span>
                <ChevronDown className="h-3 w-3 opacity-70" />
              </button>
              {openMenu === "perm" ? (
                <div className="absolute bottom-9 left-0 z-40 w-64 rounded-2xl border border-line-strong bg-[var(--shell)] p-1.5 shadow-2xl">
                  {(["review", "auto", "bypass"] as PermissionMode[]).map((mode) => (
                    <button
                      key={mode}
                      type="button"
                      onClick={() => {
                        onSetPermission(mode);
                        setOpenMenu(null);
                      }}
                      className={`w-full rounded-xl px-3 py-2 text-left transition ${
                        perm === mode ? "bg-[var(--pill-hover)] text-ink" : "text-ink2 hover:bg-[var(--pill)]"
                      }`}
                    >
                      <div className="text-[12.5px] font-medium">{PERM_META[mode].label}</div>
                      <div className="text-[11px] text-muted">{PERM_META[mode].desc}</div>
                    </button>
                  ))}
                </div>
              ) : null}
            </div>
          </div>

          {/* Right side: Dictate + Live Mic + Sound + Send/Stop */}
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={onSnapSolve}
              disabled={state.busy}
              title="Silent 1-click Screenshot & Solve (works even when everything is OFF)"
              className="inline-flex h-7 items-center gap-1 rounded-full bg-[var(--pill)] px-2.5 text-[12px] text-ink2 transition hover:bg-[var(--pill-hover)] hover:text-ink disabled:opacity-45"
            >
              <Camera className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">Snap</span>
            </button>

            <button
              type="button"
              onClick={onToggleMeeting}
              title={state.voice_state?.meet_active ? "Turn Meet Mode off" : "Turn Meet Mode on"}
              aria-pressed={Boolean(state.voice_state?.meet_active)}
              className={`inline-flex h-7 items-center gap-1 rounded-full px-2.5 text-[12px] transition ${
                state.voice_state?.meet_active
                  ? "bg-sky-500/20 text-sky-300 ring-1 ring-sky-400/40"
                  : "bg-[var(--pill)] text-ink2 hover:bg-[var(--pill-hover)] hover:text-ink"
              }`}
            >
              <AudioLines className={`h-3.5 w-3.5 ${state.voice_state?.meet_active ? "animate-pulse" : ""}`} />
              <span className="hidden sm:inline">Meet</span>
            </button>
            <button
              type="button"
              onClick={onToggleDictate}
              title="Dictate speech into composer (Whisper STT)"
              className={`inline-flex h-7 items-center gap-1 rounded-full px-2.5 text-[12px] transition ${
                isDictating
                  ? "bg-rose-500/20 text-rose-300 ring-1 ring-rose-400/40"
                  : "bg-[var(--pill)] text-ink2 hover:bg-[var(--pill-hover)] hover:text-ink"
              }`}
            >
              <Mic className={`h-3.5 w-3.5 ${isDictating ? "animate-pulse" : ""}`} />
              <span className="hidden sm:inline">{isDictating ? "Dictating" : "Dictate"}</span>
            </button>

            <button
              type="button"
              onClick={onToggleMic}
              title={`Live Voice (${vStatus})`}
              className={`inline-flex h-7 items-center gap-1 rounded-full px-2.5 text-[12px] transition ${
                isMicActive
                  ? "bg-emerald-500/20 text-emerald-300 ring-1 ring-emerald-400/40"
                  : "bg-[var(--pill)] text-ink2 hover:bg-[var(--pill-hover)] hover:text-ink"
              }`}
            >
              {isMicActive ? (
                <AudioLines className="h-3.5 w-3.5 animate-pulse" />
              ) : (
                <MicOff className="h-3.5 w-3.5 text-muted" />
              )}
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  vStatus === "listening" || vStatus === "speaking"
                    ? "bg-emerald-400"
                    : vStatus === "connecting"
                    ? "bg-amber-400 animate-pulse"
                    : "bg-zinc-500"
                }`}
              />
            </button>

            <button
              type="button"
              onClick={onToggleSound}
              title={soundOn ? "Sound ON (Two-Way Voice)" : "Sound OFF (Subtitles Only)"}
              className={`inline-flex h-7 w-7 items-center justify-center rounded-full transition ${
                soundOn
                  ? "bg-[var(--pill)] text-ink hover:bg-[var(--pill-hover)]"
                  : "bg-[var(--pill)] text-muted hover:text-ink"
              }`}
            >
              {soundOn ? <Volume2 className="h-3.5 w-3.5" /> : <VolumeX className="h-3.5 w-3.5" />}
            </button>

            {state.busy ? (
              <button
                type="button"
                onClick={onStop}
                title="Stop turn"
                className="inline-flex h-8 w-8 items-center justify-center rounded-full bg-[var(--accent)] text-[var(--accent-ink)] transition hover:opacity-90"
              >
                <Square className="h-3 w-3 fill-current" />
              </button>
            ) : (
              <button
                type="button"
                onClick={submit}
                disabled={!draft.trim()}
                title="Send message"
                className="inline-flex h-8 w-8 items-center justify-center rounded-full bg-[var(--accent)] text-[var(--accent-ink)] transition hover:opacity-90 disabled:opacity-35"
              >
                <ArrowUp className="h-4 w-4 stroke-[2.2]" />
              </button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
