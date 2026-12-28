import React, { Suspense, lazy, useState } from "react";
import {
  Check,
  ChevronDown,
  ChevronRight,
  Copy,
  FileCode2,
  Globe,
  Loader2,
  Search,
  Sparkles,
  Terminal,
  Wrench,
  AlertCircle,
} from "lucide-react";
import type { ChatMessage, ToolStep } from "../types";
import { writeClipboardText } from "../lib/clipboard";

const LazyMarkdownBody = lazy(() =>
  import("./MarkdownBody").then((m) => ({ default: m.MarkdownBody }))
);

interface TurnCardProps {
  id: string;
  message: ChatMessage;
  verboseSteps: boolean;
}

function fmtMs(ms?: number): string {
  if (!ms || ms <= 0) return "";
  if (ms < 1000) return `${Math.round(ms)}ms`;
  return `${(ms / 1000).toFixed(ms < 10000 ? 1 : 0)}s`;
}

function stepIcon(kind?: string) {
  switch ((kind || "").toLowerCase()) {
    case "run":
      return <Terminal className="h-3.5 w-3.5 text-muted" />;
    case "edit":
    case "create":
      return <FileCode2 className="h-3.5 w-3.5 text-muted" />;
    case "browser":
      return <Globe className="h-3.5 w-3.5 text-muted" />;
    case "search":
    case "analyze":
      return <Search className="h-3.5 w-3.5 text-muted" />;
    default:
      return <Wrench className="h-3.5 w-3.5 text-muted" />;
  }
}

const StepRow: React.FC<{ step: ToolStep }> = ({ step }) => {
  const [open, setOpen] = useState(false);
  return (
    <div className="border-b border-line last:border-b-0">
      <button
        type="button"
        onClick={() => step.detail && setOpen((v) => !v)}
        className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-[12.5px] transition hover:bg-[var(--pill)]"
      >
        {step.status === "running" ? (
          <Loader2 className="h-3.5 w-3.5 animate-spin text-muted" />
        ) : step.status === "error" ? (
          <AlertCircle className="h-3.5 w-3.5 text-red-400" />
        ) : (
          stepIcon(step.kind || step.type)
        )}
        <span className="min-w-0 flex-1 truncate text-ink2">{step.label}</span>
        {step.duration_ms ? <span className="text-[11px] text-muted">{fmtMs(step.duration_ms)}</span> : null}
        {step.status === "done" ? <Check className="h-3 w-3 text-emerald-400" /> : null}
      </button>
      {open && step.detail ? (
        <div className="border-t border-line bg-[var(--code-bg)] px-3 py-2 font-mono text-[11.5px] text-muted whitespace-pre-wrap">
          {step.detail}
        </div>
      ) : null}
    </div>
  );
};

export const TurnCard: React.FC<TurnCardProps> = ({ id, message, verboseSteps }) => {
  const body = (message.text ?? message.content ?? "").toString();
  const [thinkOpen, setThinkOpen] = useState(verboseSteps || Boolean(message.is_thinking && verboseSteps));
  const [stepsOpen, setStepsOpen] = useState(verboseSteps || Boolean(message.live));
  const [filesOpen, setFilesOpen] = useState(false);
  const [copied, setCopied] = useState(false);

  if (message.role === "user") {
    return (
      <div id={id} className="flex justify-end py-2">
        <div className="max-w-[82%] whitespace-pre-wrap rounded-2xl bg-[var(--user-bubble)] px-4 py-2.5 text-[14px] leading-relaxed text-ink border border-line">
          {body}
        </div>
      </div>
    );
  }

  const steps = message.steps || [];
  const files = message.file_changes || [];
  const hasThinking = Boolean((message.thinking_text && message.thinking_text.trim()) || message.is_thinking);
  const totalAdded = files.reduce((s, f) => s + (f.added || 0), 0);
  const totalRemoved = files.reduce((s, f) => s + (f.removed || 0), 0);

  const handleCopy = async () => {
    try {
      await writeClipboardText(body);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      // clipboard unavailable
    }
  };

  return (
    <div id={id} className="py-3">
      {/* Stage A: Live Thinking Accordion */}
      {hasThinking ? (
        <div className="mb-2">
          <button
            type="button"
            onClick={() => setThinkOpen((v) => !v)}
            className="inline-flex items-center gap-1.5 rounded-lg px-2 py-1 text-[12.5px] text-muted transition hover:bg-[var(--pill)] hover:text-ink2"
          >
            {thinkOpen ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
            <Sparkles className={`h-3.5 w-3.5 ${message.is_thinking ? "animate-pulse text-sky-400" : ""}`} />
            <span>
              {message.is_thinking
                ? `Thinking${message.thinking_ms ? ` · ${fmtMs(message.thinking_ms)}` : "…"}`
                : `Thought${message.thinking_ms ? ` for ${fmtMs(message.thinking_ms)}` : ""}`}
            </span>
          </button>
          {thinkOpen && message.thinking_text ? (
            <div className="ml-2 mt-1 max-h-56 overflow-y-auto border-l border-line-strong pl-3 font-sans text-[12.5px] leading-relaxed text-muted whitespace-pre-wrap">
              {message.thinking_text}
            </div>
          ) : null}
        </div>
      ) : null}

      {/* Stage B: Collapsible Tool / Action Steps Accordion */}
      {steps.length > 0 ? (
        <div className="mb-3 overflow-hidden rounded-xl border border-line bg-[var(--card)]">
          <button
            type="button"
            onClick={() => setStepsOpen((v) => !v)}
            className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-[12.5px] text-muted transition hover:bg-[var(--pill)] hover:text-ink"
          >
            {stepsOpen ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
            <span>
              {message.live ? "Working" : `Worked${message.duration_ms ? ` for ${fmtMs(message.duration_ms)}` : ""}`} ·{" "}
              {steps.length} {steps.length === 1 ? "step" : "steps"}
            </span>
          </button>
          {stepsOpen ? (
            <div className="border-t border-line">
              {steps.map((s) => (
                <StepRow key={s.step_id} step={s} />
              ))}
            </div>
          ) : null}
        </div>
      ) : null}

      {/* Stage C: Single Live-Streaming Markdown Response (lazy-loaded) */}
      {body ? (
        <Suspense fallback={<div className="whitespace-pre-wrap text-[14px] text-ink2">{body}</div>}>
          <LazyMarkdownBody text={body} />
        </Suspense>
      ) : message.live ? (
        <div className="inline-flex items-center gap-2 text-[13px] text-muted">
          <Loader2 className="h-3.5 w-3.5 animate-spin" />
          <span>Thinking…</span>
        </div>
      ) : null}

      {/* Stage D: File Changes Summary Bar */}
      {files.length > 0 ? (
        <div className="mt-3 overflow-hidden rounded-xl border border-line bg-[var(--card)]">
          <button
            type="button"
            onClick={() => setFilesOpen((v) => !v)}
            className="flex w-full items-center justify-between px-3 py-2 text-[12.5px] transition hover:bg-[var(--pill)]"
          >
            <span className="flex items-center gap-2 text-ink2">
              <span className="font-medium">
                {files.length} {files.length === 1 ? "file" : "files"} changed
              </span>
              <span className="font-mono text-[12px] text-emerald-400">+{totalAdded}</span>
              <span className="font-mono text-[12px] text-red-400">-{totalRemoved}</span>
            </span>
            <span className="flex items-center gap-1 text-[12px] text-muted">
              Review
              {filesOpen ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
            </span>
          </button>
          {filesOpen ? (
            <div className="border-t border-line px-3 py-2 space-y-1">
              {files.map((f) => (
                <div key={f.path} className="flex items-center justify-between text-[12px] font-mono">
                  <span className="truncate text-ink2">{f.path}</span>
                  <span className="shrink-0 ml-3 flex gap-2">
                    <span className="text-emerald-400">+{f.added}</span>
                    <span className="text-red-400">-{f.removed}</span>
                  </span>
                </div>
              ))}
            </div>
          ) : null}
        </div>
      ) : null}

      {/* Stage E: Minimal Single Footer per Completed Assistant Turn */}
      {!message.live && body ? (
        <div className="mt-2 flex items-center gap-3 text-[11.5px] text-muted">
          <button
            type="button"
            onClick={handleCopy}
            className="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 transition hover:bg-[var(--pill)] hover:text-ink"
            title="Copy response"
          >
            {copied ? <Check className="h-3 w-3 text-emerald-400" /> : <Copy className="h-3 w-3" />}
            <span>{copied ? "Copied" : "Copy"}</span>
          </button>
          {message.duration_ms ? <span>{fmtMs(message.duration_ms)}</span> : null}
          {message.provider ? <span className="capitalize">{message.provider.replace("_cli", "")}</span> : null}
        </div>
      ) : null}
    </div>
  );
};
