import React, { useMemo, useState } from "react";
import {
  Pencil,
  Pin,
  Plus,
  Plug,
  Search,
  Settings,
  Trash2,
  User,
  X,
  PanelLeftClose,
} from "lucide-react";
import type { ConversationSummary } from "../types";
import { VeilLogo } from "./VeilLogo";

interface SidebarProps {
  agentName: string;
  conversations: ConversationSummary[];
  activeId: string;
  open: boolean;
  mobileOpen: boolean;
  onCloseMobile: () => void;
  onCollapseDesktop: () => void;
  onNewChat: () => void;
  onSelectChat: (id: string) => void;
  onRenameChat: (id: string, title: string) => void;
  onPinChat: (id: string) => void;
  onDeleteChat: (id: string) => void;
  onOpenPlugins: () => void;
  onOpenContext: () => void;
  onOpenSettings: () => void;
}

export const Sidebar: React.FC<SidebarProps> = ({
  agentName,
  conversations,
  activeId,
  open,
  mobileOpen,
  onCloseMobile,
  onCollapseDesktop,
  onNewChat,
  onSelectChat,
  onRenameChat,
  onPinChat,
  onDeleteChat,
  onOpenPlugins,
  onOpenContext,
  onOpenSettings,
}) => {
  const [query, setQuery] = useState("");
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editTitle, setEditTitle] = useState("");

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    const list = q
      ? conversations.filter((c) => (c.title || "").toLowerCase().includes(q))
      : conversations;
    return [...list].sort((a, b) => Number(Boolean(b.pinned)) - Number(Boolean(a.pinned)));
  }, [conversations, query]);

  const startRename = (c: ConversationSummary) => {
    setEditingId(c.id);
    setEditTitle(c.title || "Untitled");
  };

  const commitRename = (id: string) => {
    const clean = editTitle.trim();
    if (clean) onRenameChat(id, clean);
    setEditingId(null);
  };

  const content = (
    <div className="flex h-full w-[260px] flex-col bg-[var(--shell)] text-ink select-none">
      {/* Top header */}
      <div className="flex items-center justify-between px-3 py-3">
        <div className="flex items-center gap-2">
          <VeilLogo size={22} className="text-ink" />
          <span className="text-[14px] font-semibold tracking-tight">{agentName || "Veil"}</span>
        </div>
        <button
          type="button"
          onClick={() => (mobileOpen ? onCloseMobile() : onCollapseDesktop())}
          className="inline-flex h-7 w-7 items-center justify-center rounded-lg text-muted transition hover:bg-[var(--pill)] hover:text-ink"
          title="Collapse sidebar"
        >
          {mobileOpen ? <X className="h-4 w-4" /> : <PanelLeftClose className="h-4 w-4" />}
        </button>
      </div>

      {/* Primary actions */}
      <div className="space-y-1 px-2.5">
        <button
          type="button"
          onClick={() => {
            onNewChat();
            onCloseMobile();
          }}
          className="flex w-full items-center gap-2 rounded-xl border border-line bg-[var(--card)] px-3 py-2 text-[13px] font-medium text-ink transition hover:bg-[var(--card-hover)]"
        >
          <Plus className="h-4 w-4" />
          <span>New Conversation</span>
        </button>
        <button
          type="button"
          onClick={() => {
            onOpenPlugins();
            onCloseMobile();
          }}
          className="flex w-full items-center gap-2 rounded-xl px-3 py-1.5 text-[13px] text-ink2 transition hover:bg-[var(--pill)] hover:text-ink"
        >
          <Plug className="h-3.5 w-3.5 text-muted" />
          <span>Plugins</span>
        </button>
        <button
          type="button"
          onClick={() => {
            onOpenContext();
            onCloseMobile();
          }}
          className="flex w-full items-center gap-2 rounded-xl px-3 py-1.5 text-[13px] text-ink2 transition hover:bg-[var(--pill)] hover:text-ink"
        >
          <User className="h-3.5 w-3.5 text-muted" />
          <span>Personal Context</span>
        </button>
      </div>

      {/* Search */}
      <div className="px-2.5 pt-3 pb-1.5">
        <div className="flex items-center gap-2 rounded-lg bg-[var(--pill)] px-2.5 py-1.5">
          <Search className="h-3.5 w-3.5 text-muted" />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search chats…"
            className="w-full bg-transparent text-[12.5px] text-ink placeholder:text-muted focus:outline-none"
          />
        </div>
      </div>

      {/* Thread list */}
      <div className="flex-1 overflow-y-auto px-2 py-1 space-y-0.5">
        {filtered.map((c) => {
          const active = c.id === activeId;
          return (
            <div
              key={c.id}
              className={`group flex items-center gap-1 rounded-xl px-2.5 py-2 text-[13px] transition ${
                active ? "bg-[var(--pill-hover)] text-ink font-medium" : "text-ink2 hover:bg-[var(--pill)]"
              }`}
            >
              {editingId === c.id ? (
                <input
                  autoFocus
                  value={editTitle}
                  onChange={(e) => setEditTitle(e.target.value)}
                  onBlur={() => commitRename(c.id)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") commitRename(c.id);
                    if (e.key === "Escape") setEditingId(null);
                  }}
                  className="w-full rounded bg-[var(--surface)] px-1.5 py-0.5 text-[12.5px] text-ink focus:outline-none"
                />
              ) : (
                <>
                  <button
                    type="button"
                    onClick={() => {
                      onSelectChat(c.id);
                      onCloseMobile();
                    }}
                    className="flex min-w-0 flex-1 items-center gap-1.5 text-left"
                  >
                    {c.pinned ? <Pin className="h-3 w-3 shrink-0 text-amber-400" /> : null}
                    <span className="truncate">{c.title || "New Conversation"}</span>
                  </button>
                  <div className="hidden shrink-0 items-center gap-0.5 group-hover:flex">
                    <button
                      type="button"
                      onClick={() => onPinChat(c.id)}
                      title="Pin / Unpin"
                      className="rounded p-1 text-muted hover:bg-[var(--card-hover)] hover:text-ink"
                    >
                      <Pin className="h-3 w-3" />
                    </button>
                    <button
                      type="button"
                      onClick={() => startRename(c)}
                      title="Rename"
                      className="rounded p-1 text-muted hover:bg-[var(--card-hover)] hover:text-ink"
                    >
                      <Pencil className="h-3 w-3" />
                    </button>
                    <button
                      type="button"
                      onClick={() => onDeleteChat(c.id)}
                      title="Delete"
                      className="rounded p-1 text-muted hover:bg-red-500/15 hover:text-red-400"
                    >
                      <Trash2 className="h-3 w-3" />
                    </button>
                  </div>
                </>
              )}
            </div>
          );
        })}
        {!filtered.length ? (
          <div className="px-3 py-6 text-center text-[12px] text-muted">No conversations yet</div>
        ) : null}
      </div>

      {/* Bottom footer */}
      <div className="border-t border-line p-2.5">
        <button
          type="button"
          onClick={() => {
            onOpenSettings();
            onCloseMobile();
          }}
          className="flex w-full items-center gap-2 rounded-xl px-3 py-2 text-[13px] text-ink2 transition hover:bg-[var(--pill)] hover:text-ink"
        >
          <Settings className="h-4 w-4 text-muted" />
          <span>Settings</span>
        </button>
      </div>
    </div>
  );

  return (
    <>
      {open ? <aside className="hidden h-full shrink-0 md:block">{content}</aside> : null}
      {mobileOpen ? (
        <div className="fixed inset-0 z-50 flex md:hidden">
          <div className="fixed inset-0 bg-black/60 backdrop-blur-sm" onClick={onCloseMobile} />
          <div className="relative z-10 h-full shadow-2xl border-r border-line">{content}</div>
        </div>
      ) : null}
    </>
  );
};
