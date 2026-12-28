import type { AppState, PermissionPrompt, TurnEvent, VoiceStatus } from "../types";

export type IncomingMessage =
  | { type: "state_snapshot"; state: AppState; request_id?: string }
  | ({ type: "turn_event" } & TurnEvent)
  | { type: "voice_state"; status: VoiceStatus }
  | { type: "dictation_text"; text: string; final: boolean }
  | { type: "permission_prompt"; id: string; description: string }
  | { type: "permission_resolved"; id: string; approved?: boolean }
  | { type: "incoming_call"; caller?: string; reason?: string; call_id?: string }
  | { type: "action_result"; action: string; request_id?: string; ok: boolean; error?: string }
  | { type: "pong" };

export function resolveWsUrl(): string {
  const params = new URLSearchParams(window.location.search);
  const explicit = params.get("ws");
  if (explicit) return explicit;
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  let host = window.location.host || "127.0.0.1:8765";
  // Force IPv4 loopback to avoid Windows IPv6 localhost resolution stalls
  if (host.startsWith("localhost:")) {
    host = "127.0.0.1:" + host.slice("localhost:".length);
  } else if (host === "localhost") {
    host = "127.0.0.1";
  }
  return `${proto}//${host}/ws`;
}

export class VeilWSClient {
  private ws: WebSocket | null = null;
  private reconnectTimer: number | null = null;
  private closed = false;
  private listeners = new Set<(msg: IncomingMessage) => void>();
  private statusListeners = new Set<(connected: boolean) => void>();
  private url: string;
  public connected = false;

  constructor(url?: string) {
    this.url = url || resolveWsUrl();
  }

  connect(): void {
    this.closed = false;
    if (this.ws && (this.ws.readyState === WebSocket.OPEN || this.ws.readyState === WebSocket.CONNECTING)) {
      return;
    }
    try {
      const ws = new WebSocket(this.url);
      this.ws = ws;
      ws.onopen = () => {
        this.connected = true;
        this.statusListeners.forEach((fn) => fn(true));
      };
      ws.onmessage = (ev) => {
        try {
          const parsed = JSON.parse(String(ev.data)) as IncomingMessage;
          this.listeners.forEach((fn) => fn(parsed));
        } catch {
          // ignore malformed frames
        }
      };
      ws.onclose = () => {
        this.connected = false;
        this.ws = null;
        this.statusListeners.forEach((fn) => fn(false));
        if (!this.closed) {
          this.reconnectTimer = window.setTimeout(() => this.connect(), 1500);
        }
      };
      ws.onerror = () => {
        ws.close();
      };
    } catch {
      if (!this.closed) {
        this.reconnectTimer = window.setTimeout(() => this.connect(), 2000);
      }
    }
  }

  disconnect(): void {
    this.closed = true;
    if (this.reconnectTimer !== null) {
      window.clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    if (this.ws) {
      this.ws.close();
      this.ws = null;
    }
  }

  onMessage(fn: (msg: IncomingMessage) => void): () => void {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  }

  onStatus(fn: (connected: boolean) => void): () => void {
    this.statusListeners.add(fn);
    fn(this.connected);
    return () => this.statusListeners.delete(fn);
  }

  send(action: string, payload: Record<string, unknown> = {}): boolean {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN) {
      return false;
    }
    const request_id = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
    this.ws.send(JSON.stringify({ action, request_id, ...payload }));
    return true;
  }

  request<T = Record<string, unknown>>(action: string, payload: Record<string, unknown> = {}, timeoutMs = 25000): Promise<T> {
    return new Promise((resolve, reject) => {
      if (!this.ws || this.ws.readyState !== WebSocket.OPEN) {
        reject(new Error("WebSocket is not connected."));
        return;
      }
      const request_id = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
      const timer = window.setTimeout(() => {
        off();
        reject(new Error(`Request timed out (${action}).`));
      }, timeoutMs);
      const off = this.onMessage((msg) => {
        if (msg.type === "action_result" && msg.request_id === request_id) {
          window.clearTimeout(timer);
          off();
          if (msg.ok) {
            resolve(msg as unknown as T);
          } else {
            reject(new Error(msg.error || `Action failed (${action}).`));
          }
        }
      });
      this.ws.send(JSON.stringify({ action, request_id, ...payload }));
    });
  }

  respondApproval(approvalId: string, approved: boolean): boolean {
    return this.send("approve_action", { approval_id: approvalId, approved });
  }
}

export type { PermissionPrompt };
