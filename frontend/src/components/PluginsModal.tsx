import React, { useState } from "react";
import { Plug, Plus, Trash2, X } from "lucide-react";
import type { PluginEntry } from "../types";

interface PluginsModalProps {
  open: boolean;
  plugins: PluginEntry[];
  onClose: () => void;
  onInstall: (spec: string) => void;
  onDelete: (id: string) => void;
}

export const PluginsModal: React.FC<PluginsModalProps> = ({ open, plugins, onClose, onInstall, onDelete }) => {
  const [spec, setSpec] = useState("");
  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
      <div className="fixed inset-0 bg-black/70" onClick={onClose} />
      <div className="relative z-10 w-full max-w-[560px] rounded-2xl border border-line-strong bg-[var(--shell)] p-5 shadow-2xl">
        <div className="mb-4 flex items-center justify-between">
          <div className="flex items-center gap-2 text-[15px] font-semibold text-ink">
            <Plug className="h-4 w-4" /> Plugins &amp; MCP Servers
          </div>
          <button
            type="button"
            onClick={onClose}
            className="inline-flex h-7 w-7 items-center justify-center rounded-lg text-muted hover:bg-[var(--pill)] hover:text-ink"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="mb-4 flex gap-2">
          <input
            value={spec}
            onChange={(e) => setSpec(e.target.value)}
            placeholder="GitHub URL, npm package, or HTTP MCP endpoint…"
            className="flex-1 rounded-xl border border-line bg-[var(--card)] px-3 py-2 text-[13px] text-ink placeholder:text-muted focus:outline-none focus:border-line-strong"
          />
          <button
            type="button"
            onClick={() => {
              if (!spec.trim()) return;
              onInstall(spec.trim());
              setSpec("");
            }}
            className="inline-flex items-center gap-1 rounded-xl bg-[var(--accent)] px-3.5 py-2 text-[13px] font-medium text-[var(--accent-ink)]"
          >
            <Plus className="h-4 w-4" /> Install
          </button>
        </div>

        <div className="max-h-72 overflow-y-auto space-y-2">
          {plugins.length ? (
            plugins.map((p) => (
              <div
                key={p.id}
                className="flex items-center justify-between rounded-xl border border-line bg-[var(--card)] px-3.5 py-2.5"
              >
                <div className="min-w-0">
                  <div className="truncate text-[13px] font-medium text-ink">{p.name}</div>
                  <div className="truncate font-mono text-[11px] text-muted">{p.url || p.command || p.source || ""}</div>
                </div>
                <button
                  type="button"
                  onClick={() => onDelete(p.id)}
                  title="Forget this Veil record. Provider-side installs are unchanged."
                  aria-label={`Forget ${p.name} from Veil`}
                  className="ml-3 rounded-lg p-1.5 text-muted hover:bg-red-500/15 hover:text-red-400"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            ))
          ) : (
            <div className="py-8 text-center text-[13px] text-muted">No third-party MCP servers installed.</div>
          )}
        </div>
      </div>
    </div>
  );
};
