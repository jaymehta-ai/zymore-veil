import React, { useEffect, useState } from "react";
import { Check, Code2, Copy, FileCode, Play, RefreshCw, Save, X } from "lucide-react";
import { writeClipboardText } from "../lib/clipboard";

interface IdeDrawerProps {
  open: boolean;
  workspaceDir: string;
  initialCode?: string;
  initialLang?: string;
  onClose: () => void;
  onRequest: <T = Record<string, unknown>>(action: string, payload?: Record<string, unknown>) => Promise<T>;
}

export const IdeDrawer: React.FC<IdeDrawerProps> = ({
  open,
  workspaceDir,
  initialCode = "",
  initialLang = "python",
  onClose,
  onRequest,
}) => {
  const [files, setFiles] = useState<string[]>([]);
  const [activePath, setActivePath] = useState<string>("");
  const [code, setCode] = useState<string>(initialCode);
  const [lang, setLang] = useState<string>(initialLang || "python");
  const [output, setOutput] = useState<string>("");
  const [status, setStatus] = useState<string>("");
  const [copied, setCopied] = useState(false);
  const [running, setRunning] = useState(false);

  const loadFiles = async () => {
    try {
      const res = await onRequest<{ files?: string[] }>("list_workspace_files");
      setFiles(Array.isArray(res.files) ? res.files : []);
    } catch {
      setFiles([]);
    }
  };

  useEffect(() => {
    if (open) {
      loadFiles();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, workspaceDir]);

  useEffect(() => {
    if (initialCode) {
      setActivePath("");
      setCode(initialCode);
      setLang(initialLang || "python");
      setOutput("");
      setStatus("Loaded snippet from chat");
    }
  }, [initialCode, initialLang]);

  if (!open) return null;

  const openFile = async (rel: string) => {
    try {
      const res = await onRequest<{ content?: string }>("read_workspace_file", { path: rel });
      setActivePath(rel);
      setCode(res.content || "");
      const ext = rel.split(".").pop()?.toLowerCase() || "";
      if (ext === "py") setLang("python");
      else if (ext === "js" || ext === "mjs" || ext === "ts" || ext === "tsx") setLang("javascript");
      else if (ext === "ps1") setLang("powershell");
      setStatus(`Opened ${rel}`);
    } catch (e) {
      setStatus(String(e));
    }
  };

  const saveFile = async () => {
    const target = activePath || window.prompt("Save as workspace file (e.g. scratch.py):", "scratch.py")?.trim() || "";
    if (!target) return;
    try {
      await onRequest("write_workspace_file", { path: target, content: code });
      setActivePath(target);
      setStatus(`Saved ${target}`);
      loadFiles();
    } catch (e) {
      setStatus(String(e));
    }
  };

  const runCode = async () => {
    setRunning(true);
    setOutput("");
    try {
      const res = await onRequest<{ returncode?: number; stdout?: string; stderr?: string }>("run_workspace_code", {
        lang,
        code,
        path: activePath || "",
      });
      const out = [res.stdout, res.stderr].filter(Boolean).join("\n");
      setOutput(out || `(exited with code ${res.returncode ?? 0})`);
      setStatus(`Exit code ${res.returncode ?? 0}`);
    } catch (e) {
      setOutput(String(e));
      setStatus("Run failed");
    } finally {
      setRunning(false);
    }
  };

  const lineCount = Math.max(1, code.split("\n").length);

  return (
    <aside className="flex h-full w-full max-w-[520px] shrink-0 flex-col border-l border-line bg-[var(--surface)]">
      <div className="flex items-center justify-between border-b border-line px-3 py-2.5">
        <div className="flex items-center gap-2 min-w-0">
          <Code2 className="h-4 w-4 text-sky-400 shrink-0" />
          <span className="truncate text-[13px] font-semibold text-ink">
            {activePath ? activePath : "Workspace IDE"}
          </span>
          {status ? <span className="truncate text-[11px] text-muted">· {status}</span> : null}
        </div>
        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={loadFiles}
            title="Refresh workspace files"
            className="inline-flex h-7 w-7 items-center justify-center rounded-lg text-muted hover:bg-[var(--pill)] hover:text-ink"
          >
            <RefreshCw className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={async () => {
              await writeClipboardText(code);
              setCopied(true);
              window.setTimeout(() => setCopied(false), 1400);
            }}
            className="inline-flex items-center gap-1 rounded-lg bg-[var(--pill)] px-2 py-1 text-[11.5px] text-ink2 hover:bg-[var(--pill-hover)]"
          >
            {copied ? <Check className="h-3 w-3 text-emerald-400" /> : <Copy className="h-3 w-3" />}
            <span>{copied ? "Copied" : "Copy"}</span>
          </button>
          <button
            type="button"
            onClick={saveFile}
            className="inline-flex items-center gap-1 rounded-lg bg-[var(--pill)] px-2 py-1 text-[11.5px] text-ink2 hover:bg-[var(--pill-hover)]"
          >
            <Save className="h-3 w-3" />
            <span>Save</span>
          </button>
          <button
            type="button"
            onClick={runCode}
            disabled={running}
            className="inline-flex items-center gap-1 rounded-lg bg-emerald-500/20 px-2.5 py-1 text-[11.5px] font-medium text-emerald-300 hover:bg-emerald-500/30 disabled:opacity-50"
          >
            <Play className="h-3 w-3" />
            <span>{running ? "Running…" : "Run"}</span>
          </button>
          <button
            type="button"
            onClick={onClose}
            className="inline-flex h-7 w-7 items-center justify-center rounded-lg text-muted hover:bg-[var(--pill)] hover:text-ink"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      </div>

      {/* File strip */}
      <div className="flex items-center gap-1.5 overflow-x-auto border-b border-line bg-[var(--shell)] px-3 py-1.5">
        <select
          value={lang}
          onChange={(e) => setLang(e.target.value)}
          className="rounded-md border border-line bg-[var(--surface)] px-2 py-0.5 text-[11.5px] text-ink"
        >
          <option value="python">Python</option>
          <option value="javascript">Node / JS</option>
          <option value="powershell">PowerShell</option>
        </select>
        {files.slice(0, 24).map((f) => (
          <button
            key={f}
            type="button"
            onClick={() => openFile(f)}
            className={`inline-flex shrink-0 items-center gap-1 rounded-md px-2 py-0.5 text-[11.5px] transition ${
              activePath === f ? "bg-[var(--pill-hover)] text-ink font-medium" : "text-muted hover:bg-[var(--pill)] hover:text-ink"
            }`}
          >
            <FileCode className="h-3 w-3" />
            <span>{f}</span>
          </button>
        ))}
      </div>

      {/* Line-numbered monospace editor preserving exact spacing */}
      <div className="flex min-h-0 flex-1 overflow-auto bg-[var(--code-bg)] font-mono text-[12.5px] leading-relaxed">
        <div className="select-none border-r border-line px-2.5 py-3 text-right text-muted/60">
          {Array.from({ length: lineCount }, (_, i) => (
            <div key={i}>{i + 1}</div>
          ))}
        </div>
        <textarea
          value={code}
          onChange={(e) => setCode(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Tab") {
              e.preventDefault();
              const el = e.currentTarget;
              const start = el.selectionStart;
              const end = el.selectionEnd;
              const next = `${code.slice(0, start)}  ${code.slice(end)}`;
              setCode(next);
              window.requestAnimationFrame(() => {
                el.selectionStart = el.selectionEnd = start + 2;
              });
            }
          }}
          spellCheck={false}
          wrap="off"
          placeholder="// Paste, inspect, or write code here (exact spacing preserved)..."
          className="h-full min-h-full flex-1 resize-none bg-transparent p-3 font-mono text-[12.5px] leading-relaxed text-ink whitespace-pre focus:outline-none [tab-size:2]"
        />
      </div>

      {/* Output pane */}
      {output ? (
        <div className="max-h-40 overflow-auto border-t border-line bg-[var(--shell)] p-3 font-mono text-[12px] text-ink2 whitespace-pre-wrap">
          {output}
        </div>
      ) : null}
    </aside>
  );
};
