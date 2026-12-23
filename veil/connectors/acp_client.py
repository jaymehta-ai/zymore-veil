"""Unified ACP v1 (Agent Client Protocol) JSON-RPC 2.0 stdio client & Veil 5-stage adapter.

Supports all 4 native CLI agents over one standard ACP v1 wire protocol:
- Antigravity: `agy acp`
- OpenCode: `opencode acp`
- Claude Code: `claude-agent-acp` (fallback `npx -y @agentclientprotocol/claude-agent-acp`)
- Codex: `codex-acp` (fallback `npx -y @agentclientprotocol/codex-acp`)
"""

from __future__ import annotations

import collections
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from typing import Any, Callable

from ..config import normalize_permission_mode
from ..win32.subprocess_util import no_window_kwargs
from .antigravity import find_agy_cli
from .base import ProviderStatus

ACP_AGENT_SPECS: dict[str, dict[str, Any]] = {
    "antigravity": {
        "name": "Antigravity (ACP)",
        "native_bins": ["agy"],
        "subcommand": ["acp"],
        "npx_pkg": "",
    },
    "opencode_cli": {
        "name": "OpenCode (ACP)",
        "native_bins": ["opencode"],
        "subcommand": ["acp"],
        "npx_pkg": "",
    },
    "claude_cli": {
        "name": "Claude Code (ACP)",
        "native_bins": ["claude-agent-acp"],
        "subcommand": [],
        "npx_pkg": "@agentclientprotocol/claude-agent-acp",
    },
    "codex": {
        "name": "Codex (ACP)",
        "native_bins": ["codex-acp"],
        "subcommand": [],
        "npx_pkg": "@agentclientprotocol/codex-acp",
    },
}


def _find_npx() -> str | None:
    for name in ("npx.cmd", "npx.exe", "npx") if os.name == "nt" else ("npx",):
        found = shutil.which(name)
        if found:
            return found
    return None


def resolve_acp_command(provider_id: str, *, allow_npx_fallback: bool = True) -> tuple[list[str], str]:
    """Resolve ACP argv and source kind ('native' | 'npx' | '') for `provider_id`."""
    pid = (provider_id or "").strip().lower()
    if pid == "opencode":
        pid = "opencode_cli"
    elif pid == "claude":
        pid = "claude_cli"

    spec = ACP_AGENT_SPECS.get(pid)
    if not spec:
        return [], ""

    if pid == "antigravity":
        agy_bin = find_agy_cli()
        if agy_bin:
            return [agy_bin, "acp"], "native"
        return [], ""

    for bin_name in spec["native_bins"]:
        candidates = (f"{bin_name}.exe", f"{bin_name}.cmd", bin_name) if os.name == "nt" else (bin_name,)
        for cand in candidates:
            found = shutil.which(cand)
            if found:
                return [found, *spec["subcommand"]], "native"

    npx_pkg = str(spec.get("npx_pkg") or "").strip()
    if allow_npx_fallback and npx_pkg:
        npx_bin = _find_npx()
        if npx_bin:
            return [npx_bin, "-y", npx_pkg], "npx"

    return [], ""


def detect_acp_agents(*, allow_npx_fallback: bool = True) -> dict[str, dict[str, Any]]:
    """Return ACP availability & resolved command for all 4 supported agents."""
    out: dict[str, dict[str, Any]] = {}
    for pid, spec in ACP_AGENT_SPECS.items():
        argv, kind = resolve_acp_command(pid, allow_npx_fallback=allow_npx_fallback)
        out[pid] = {
            "id": pid,
            "name": spec["name"],
            "available": bool(argv),
            "source": kind,
            "argv": argv,
        }
    return out


def build_veil_mcp_server_entry(extra_env: dict[str, str] | None = None) -> dict[str, Any]:
    """Build ACP `mcpServers` stdio entry pointing back to `Veil --mcp`."""
    is_frozen = bool(getattr(sys, "frozen", False))
    cmd = sys.executable
    args = ["--mcp"] if is_frozen else ["-m", "veil", "--mcp"]
    env_list = [{"name": k, "value": str(v)} for k, v in (extra_env or {}).items() if k]
    return {
        "name": "veil",
        "command": cmd,
        "args": args,
        "env": env_list,
    }


def classify_acp_tool_kind(raw_kind: str, title: str) -> str:
    """Map ACP toolCall kind/title to Veil's 5-stage step kind (`analyze|run|edit|create|mcp|browser|search`)."""
    k = (raw_kind or "").strip().lower()
    t = (title or "").strip().lower()
    if "veil_" in t or "mcp" in k or "mcp" in t:
        if "cdp" in t or "browser" in t:
            return "browser"
        return "mcp"
    if k in {"edit", "patch", "write"} or any(w in t for w in ("edit", "replace", "patch", "modify")):
        return "edit"
    if "create" in k or "create" in t:
        return "create"
    if k in {"execute", "bash", "shell", "command", "terminal"} or any(w in t for w in ("run", "command", "shell", "exec")):
        return "run"
    if k in {"search", "fetch"} or any(w in t for w in ("search", "grep", "find", "glob", "web")):
        return "search"
    if "browser" in k or "browser" in t:
        return "browser"
    return "analyze"


_RAW_MODE_STRINGS = frozenset({"accept-edits", "default", "auto", "plan"})


def _extract_chunk_text(update: dict[str, Any]) -> str:
    content = update.get("content")
    if isinstance(content, dict):
        return str(content.get("text") or "")
    if isinstance(content, list):
        parts = [str(it.get("text") or "") for it in content if isinstance(it, dict) and it.get("type") in {None, "text"}]
        return "".join(parts)
    if isinstance(content, str):
        return content
    return str(update.get("text") or "")


class ACPClient:
    """Multiplexed JSON-RPC 2.0 stdio client for ACP v1 (`initialize`, `session/*`, `request_permission`)."""

    def __init__(
        self,
        argv: list[str],
        *,
        cwd: str = "",
        extra_env: dict[str, str] | None = None,
        permission_mode: str = "auto",
        confirm_callback: Callable[[str], bool] | None = None,
        on_update: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self.argv = list(argv)
        self.cwd = (cwd or "").strip()
        self.extra_env = dict(extra_env or {})
        self.permission_mode = normalize_permission_mode(permission_mode)
        self.confirm_callback = confirm_callback
        self.on_update = on_update

        self._proc: subprocess.Popen[str] | None = None
        self._write_lock = threading.Lock()
        self._pending_lock = threading.Lock()
        self._pending: dict[int, tuple[threading.Event, dict[str, Any]]] = {}
        self._next_id = 0
        self._stderr_tail: collections.deque[str] = collections.deque(maxlen=40)
        self._closed = False

        self.initialized = False
        self.agent_capabilities: dict[str, Any] = {}
        self.agent_info: dict[str, Any] = {}
        self.spawn_ms: float = 0.0

    @property
    def is_alive(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def stderr_summary(self) -> str:
        return " | ".join(list(self._stderr_tail)[-6:])

    def start(self, timeout: float = 20.0) -> dict[str, Any]:
        """Spawn ACP subprocess (`CREATE_NO_WINDOW`) and complete ACP v1 `initialize`."""
        if self.is_alive and self.initialized:
            return {"agentCapabilities": self.agent_capabilities, "agentInfo": self.agent_info}

        self.close()
        self._closed = False
        t0 = time.monotonic()
        env = os.environ.copy()
        env.update(self.extra_env)
        work_dir = self.cwd if (self.cwd and os.path.isdir(self.cwd)) else os.getcwd()

        self._proc = subprocess.Popen(
            self.argv,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            env=env,
            cwd=work_dir,
            shell=False,
            **no_window_kwargs(),
        )
        threading.Thread(target=self._read_stdout, daemon=True, name="veil-acp-stdout").start()
        threading.Thread(target=self._read_stderr, daemon=True, name="veil-acp-stderr").start()

        res = self.request(
            "initialize",
            {
                "protocolVersion": 1,
                "clientCapabilities": {
                    "fs": {"readTextFile": False, "writeTextFile": False},
                    "terminal": False,
                },
                "clientInfo": {"name": "veil", "version": "0.4.0"},
            },
            timeout=timeout,
        )
        self.spawn_ms = round((time.monotonic() - t0) * 1000.0, 1)
        self.agent_capabilities = dict(res.get("agentCapabilities") or {})
        self.agent_info = dict(res.get("agentInfo") or {})
        self.initialized = True
        return res

    def _read_stderr(self) -> None:
        proc = self._proc
        if proc is None or proc.stderr is None:
            return
        try:
            for ln in proc.stderr:
                s = ln.strip()
                if s:
                    self._stderr_tail.append(s)
        except Exception:
            pass

    def _read_stdout(self) -> None:
        proc = self._proc
        if proc is None or proc.stdout is None:
            return
        try:
            for raw in proc.stdout:
                s = raw.strip()
                if not s:
                    continue
                try:
                    msg = json.loads(s)
                except json.JSONDecodeError:
                    continue
                if not isinstance(msg, dict):
                    continue

                has_id = "id" in msg and msg["id"] is not None
                method = msg.get("method")

                # 1. Response to a client->agent request
                if has_id and not method:
                    rid = msg["id"]
                    with self._pending_lock:
                        slot = self._pending.get(rid)
                    if slot is not None:
                        evt, box = slot
                        box["msg"] = msg
                        evt.set()
                    continue

                # 2. Agent->client request (e.g. session/request_permission)
                if has_id and method:
                    threading.Thread(
                        target=self._handle_agent_request,
                        args=(msg["id"], str(method), msg.get("params") or {}),
                        daemon=True,
                        name="veil-acp-perm",
                    ).start()
                    continue

                # 3. Agent->client notification (e.g. session/update)
                if method == "session/update" and self.on_update is not None:
                    params = msg.get("params") or {}
                    try:
                        self.on_update(params)
                    except Exception:
                        pass
        except Exception:
            pass
        finally:
            # Wake any pending requests immediately if subprocess exits
            with self._pending_lock:
                for evt, box in self._pending.values():
                    if "msg" not in box:
                        box["eof"] = True
                    evt.set()

    def _write_json(self, obj: dict[str, Any]) -> None:
        proc = self._proc
        if proc is None or proc.stdin is None or proc.poll() is not None:
            err = self.stderr_summary()
            raise RuntimeError("ACP process is not running" + (f" ({err})" if err else ""))
        line = json.dumps(obj, ensure_ascii=False) + "\n"
        with self._write_lock:
            proc.stdin.write(line)
            proc.stdin.flush()

    def notify(self, method: str, params: dict[str, Any]) -> None:
        self._write_json({"jsonrpc": "2.0", "method": method, "params": params})

    def request(self, method: str, params: dict[str, Any], *, timeout: float = 95.0) -> dict[str, Any]:
        with self._pending_lock:
            self._next_id += 1
            rid = self._next_id
            evt = threading.Event()
            box: dict[str, Any] = {}
            self._pending[rid] = (evt, box)
        try:
            self._write_json({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
            if not evt.wait(timeout=max(0.1, float(timeout))):
                err = self.stderr_summary()
                raise TimeoutError(f"ACP '{method}' timed out after {timeout:.1f}s" + (f" | stderr: {err}" if err else ""))
            if box.get("eof"):
                rc = self._proc.poll() if self._proc is not None else None
                err = self.stderr_summary()
                raise RuntimeError(f"ACP exited before responding to '{method}' (code={rc})" + (f" | stderr: {err}" if err else ""))
            resp = box.get("msg") or {}
            if "error" in resp and resp["error"]:
                err_obj = resp["error"]
                emsg = err_obj.get("message") if isinstance(err_obj, dict) else str(err_obj)
                raise RuntimeError(f"ACP {method} error: {emsg}")
            res = resp.get("result")
            return res if isinstance(res, dict) else {"value": res}
        finally:
            with self._pending_lock:
                self._pending.pop(rid, None)

    def _select_permission_option(self, params: dict[str, Any]) -> dict[str, Any]:
        options = params.get("options") if isinstance(params.get("options"), list) else []
        allow_always = next((o for o in options if isinstance(o, dict) and o.get("kind") == "allow_always"), None)
        allow_once = next((o for o in options if isinstance(o, dict) and o.get("kind") == "allow_once"), None)
        reject_once = next(
            (o for o in options if isinstance(o, dict) and str(o.get("kind") or "").startswith("reject")),
            None,
        )
        best_allow = allow_always or allow_once or (options[0] if options else None)
        perm = normalize_permission_mode(self.permission_mode)

        if perm == "bypass" and best_allow:
            return {"outcome": {"outcome": "selected", "optionId": best_allow.get("optionId")}}

        tool_call = params.get("toolCall") if isinstance(params.get("toolCall"), dict) else {}
        title = str(tool_call.get("title") or tool_call.get("toolCallId") or "Tool execution").strip()

        if perm == "auto":
            # Auto-approve Veil's own non-destructive display/profile tools or safe reads without blocking
            low_title = title.lower()
            is_safe_veil = any(
                t in low_title
                for t in ("veil_screenshot", "veil_ui_controls", "veil_get_profile", "veil_annotate")
            )
            if is_safe_veil or self.confirm_callback is None:
                pick = allow_once or best_allow
                if pick:
                    return {"outcome": {"outcome": "selected", "optionId": pick.get("optionId")}}

        approved = True
        if self.confirm_callback is not None:
            try:
                approved = bool(self.confirm_callback(f"Allow {title}?"))
            except Exception:
                approved = False
        elif perm == "review":
            approved = False

        if approved and (allow_once or best_allow):
            pick = allow_once or best_allow
            return {"outcome": {"outcome": "selected", "optionId": pick.get("optionId")}}
        if reject_once:
            return {"outcome": {"outcome": "selected", "optionId": reject_once.get("optionId")}}
        return {"outcome": {"outcome": "cancelled"}}

    def _handle_agent_request(self, req_id: Any, method: str, params: dict[str, Any]) -> None:
        try:
            if method == "session/request_permission":
                result = self._select_permission_option(params)
                self._write_json({"jsonrpc": "2.0", "id": req_id, "result": result})
            else:
                self._write_json(
                    {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "error": {"code": -32601, "message": f"Unsupported client method: {method}"},
                    }
                )
        except Exception:
            pass

    def session_new(self, cwd: str, mcp_servers: list[dict[str, Any]] | None = None, timeout: float = 25.0) -> dict[str, Any]:
        abs_cwd = os.path.abspath(cwd) if (cwd and os.path.isdir(cwd)) else os.getcwd()
        return self.request(
            "session/new",
            {"cwd": abs_cwd, "mcpServers": list(mcp_servers or [])},
            timeout=timeout,
        )

    def session_load(
        self,
        session_id: str,
        cwd: str,
        mcp_servers: list[dict[str, Any]] | None = None,
        timeout: float = 25.0,
    ) -> dict[str, Any]:
        abs_cwd = os.path.abspath(cwd) if (cwd and os.path.isdir(cwd)) else os.getcwd()
        return self.request(
            "session/load",
            {"sessionId": session_id, "cwd": abs_cwd, "mcpServers": list(mcp_servers or [])},
            timeout=timeout,
        )

    def session_set_mode(self, session_id: str, mode_id: str, timeout: float = 10.0) -> dict[str, Any]:
        return self.request("session/set_mode", {"sessionId": session_id, "modeId": mode_id}, timeout=timeout)

    def session_set_config_option(
        self, session_id: str, config_id: str, value: str, timeout: float = 10.0
    ) -> dict[str, Any]:
        return self.request(
            "session/set_config_option",
            {"sessionId": session_id, "configId": config_id, "value": value},
            timeout=timeout,
        )

    def session_prompt(self, session_id: str, prompt_text: str, timeout: float = 95.0) -> dict[str, Any]:
        return self.request(
            "session/prompt",
            {
                "sessionId": session_id,
                "prompt": [{"type": "text", "text": prompt_text}],
            },
            timeout=timeout,
        )

    def session_cancel(self, session_id: str) -> None:
        if session_id and self.is_alive:
            try:
                self.notify("session/cancel", {"sessionId": session_id})
            except Exception:
                pass

    def close(self) -> None:
        self._closed = True
        proc = self._proc
        self._proc = None
        self.initialized = False
        if proc is not None and proc.poll() is None:
            try:
                if proc.stdin:
                    proc.stdin.close()
            except Exception:
                pass
            try:
                proc.terminate()
                proc.wait(timeout=1.5)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass


class ACPConnector:
    """Unified ACP v1 connector implementing Veil's 5-stage turn streaming interface."""

    is_native_cli = True

    def __init__(
        self,
        provider_id: str,
        *,
        model: str = "",
        effort: str = "low",
        permission_mode: str = "auto",
        workspace_dir: str = "",
        extra_env: dict[str, str] | None = None,
        confirm_callback: Callable[[str], bool] | None = None,
        allow_npx_fallback: bool = False,
        timeout_sec: float = 95.0,
    ) -> None:
        self.id = provider_id
        self.name = ACP_AGENT_SPECS.get(provider_id, {}).get("name", f"{provider_id} (ACP)")
        self.model = model
        self.effort = (effort or "low").strip().lower()
        self.permission_mode = normalize_permission_mode(permission_mode)
        self.workspace_dir = workspace_dir
        self.extra_env = dict(extra_env or {})
        self.confirm_callback = confirm_callback
        self.allow_npx_fallback = allow_npx_fallback
        self.timeout_sec = timeout_sec

        self.on_progress: Callable[[str], None] | None = None
        self.on_turn_event: Callable[[dict[str, Any]], None] | None = None
        self._active_turn_id: str = ""

        self._client: ACPClient | None = None
        self._session_id: str = ""
        self._session_cwd: str = ""
        self._available_modes: set[str] = set()
        self._config_option_ids: set[str] = set()
        self._lock = threading.RLock()

        # Active turn accumulators
        self._turn_t0: float = 0.0
        self._first_token_ms: float | None = None
        self._thinking_t0: float | None = None
        self._thinking_ms: float = 0.0
        self._thinking_done_sent: bool = False
        self._thinking_chunks: list[str] = []
        self._message_chunks: list[str] = []
        self._steps_by_id: dict[str, dict[str, Any]] = {}
        self._step_started_at: dict[str, float] = {}
        self._steps_order: list[str] = []
        self._file_changes: dict[str, dict[str, Any]] = {}
        self._tool_call_ms: float = 0.0

        self.last_timing: dict[str, Any] = {}
        self.last_session_id: str = ""
        self.last_flags: list[str] = []
        self.last_notice: str = ""

    def status(self) -> ProviderStatus:
        argv, kind = resolve_acp_command(self.id, allow_npx_fallback=self.allow_npx_fallback)
        if not argv:
            return ProviderStatus(id=self.id, name=self.name, available=False, detail="ACP binary not installed")
        return ProviderStatus(id=self.id, name=self.name, available=True, detail=f"ACP ({kind}): {' '.join(argv)}")

    def is_primed(self) -> bool:
        return bool(self._client is not None and self._client.is_alive and self._session_id)

    def _emit_turn(self, payload: dict[str, Any]) -> None:
        cb = self.on_turn_event
        if cb is None:
            return
        if self._active_turn_id and not payload.get("turn_id"):
            payload = {**payload, "turn_id": self._active_turn_id}
        try:
            cb(payload)
        except Exception:
            pass

    def _close_thinking(self, thought_tokens: int = 0) -> None:
        if self._thinking_done_sent:
            return
        if self._thinking_t0 is None and not self._thinking_chunks:
            return
        if self._thinking_t0 is not None:
            self._thinking_ms = round((time.monotonic() - self._thinking_t0) * 1000.0, 1)
        self._thinking_done_sent = True
        full_thought = "".join(self._thinking_chunks).strip()
        toks = thought_tokens or (len(full_thought.split()) if full_thought else 0)
        self._emit_turn(
            {
                "event": "thinking_done",
                "duration_ms": self._thinking_ms,
                "tokens": toks,
            }
        )

    def _on_acp_update(self, params: dict[str, Any]) -> None:
        upd = params.get("update") if isinstance(params.get("update"), dict) else params
        if not isinstance(upd, dict):
            return
        kind = str(upd.get("sessionUpdate") or "").strip()

        if kind in {"current_mode_update", "mode_update", "config_option_update"}:
            mode_id = str(upd.get("currentModeId") or upd.get("modeId") or upd.get("mode") or "").strip().lower()
            if mode_id == "default":
                self.permission_mode = "review"
            elif mode_id in {"auto", "accept-edits"}:
                self.permission_mode = "auto"
            return

        if kind == "agent_thought_chunk":
            txt = _extract_chunk_text(upd)
            if txt:
                if self._thinking_t0 is None:
                    self._thinking_t0 = time.monotonic()
                if self._first_token_ms is None and self._turn_t0:
                    self._first_token_ms = round((time.monotonic() - self._turn_t0) * 1000.0, 1)
                self._thinking_chunks.append(txt)
                self._emit_turn({"event": "thinking_delta", "text": txt})
            return

        if kind == "agent_message_chunk":
            txt = _extract_chunk_text(upd)
            if txt:
                if not self._message_chunks and txt.strip().lower() in _RAW_MODE_STRINGS:
                    return
                self._close_thinking()
                if self._first_token_ms is None and self._turn_t0:
                    self._first_token_ms = round((time.monotonic() - self._turn_t0) * 1000.0, 1)
                self._message_chunks.append(txt)
                self._emit_turn({"event": "text_delta", "text": txt})
            return

        if kind in {"tool_call", "tool_call_update"}:
            self._close_thinking()
            tc_id = str(upd.get("toolCallId") or f"step-{len(self._steps_order) + 1}")
            raw_status = str(upd.get("status") or ("in_progress" if kind == "tool_call" else "completed")).lower()
            title = str(upd.get("title") or upd.get("name") or tc_id).strip()
            step_kind = classify_acp_tool_kind(str(upd.get("kind") or ""), title)

            is_new = tc_id not in self._steps_by_id
            if is_new:
                self._steps_order.append(tc_id)
                self._step_started_at[tc_id] = time.monotonic()
                self._steps_by_id[tc_id] = {
                    "step_id": tc_id,
                    "type": step_kind,
                    "kind": step_kind,
                    "label": title,
                    "detail": "",
                    "status": "running",
                    "duration_ms": 0.0,
                }
                if self.on_progress:
                    try:
                        self.on_progress(f"{self.name}: {title}")
                    except Exception:
                        pass
                self._emit_turn(
                    {
                        "event": "step_start",
                        "step_id": tc_id,
                        "kind": step_kind,
                        "label": title,
                        "detail": "",
                        "status": "running",
                        "duration_ms": 0.0,
                    }
                )

            step = self._steps_by_id[tc_id]
            if title and step["label"] == tc_id:
                step["label"] = title

            # Capture any file locations / diffs attached to tool call
            locs = upd.get("locations") if isinstance(upd.get("locations"), list) else []
            for loc in locs:
                if isinstance(loc, dict) and loc.get("path"):
                    p = str(loc["path"])
                    self._file_changes[p] = {
                        "path": p,
                        "added": int(loc.get("added") or 0),
                        "removed": int(loc.get("removed") or 0),
                        "status": "modified",
                    }
            contents = upd.get("content") if isinstance(upd.get("content"), list) else []
            for c_item in contents:
                if isinstance(c_item, dict) and c_item.get("type") == "diff" and c_item.get("path"):
                    p = str(c_item["path"])
                    old_txt = str(c_item.get("oldText") or "")
                    new_txt = str(c_item.get("newText") or "")
                    added = max(0, len(new_txt.splitlines()) - len(old_txt.splitlines()))
                    removed = max(0, len(old_txt.splitlines()) - len(new_txt.splitlines()))
                    self._file_changes[p] = {
                        "path": p,
                        "added": added,
                        "removed": removed,
                        "status": "created" if not old_txt else "modified",
                    }
            if self._file_changes:
                self._emit_turn({"event": "file_changes", "files": list(self._file_changes.values())})

            if raw_status in {"completed", "done", "failed", "error", "cancelled"}:
                t_start = self._step_started_at.get(tc_id)
                dur = round((time.monotonic() - t_start) * 1000.0, 1) if t_start else 0.0
                self._tool_call_ms += dur
                ui_status = "error" if raw_status in {"failed", "error"} else "done"
                step["status"] = ui_status
                step["duration_ms"] = dur
                self._emit_turn(
                    {
                        "event": "step_done",
                        "step_id": tc_id,
                        "kind": step["kind"],
                        "label": step["label"],
                        "detail": step["detail"],
                        "status": ui_status,
                        "duration_ms": dur,
                    }
                )
            elif not is_new:
                self._emit_turn(
                    {
                        "event": "step_update",
                        "step_id": tc_id,
                        "kind": step["kind"],
                        "label": step["label"],
                        "detail": step["detail"],
                        "status": "running",
                        "duration_ms": 0.0,
                    }
                )
            return

        if kind == "plan":
            entries = upd.get("entries") if isinstance(upd.get("entries"), list) else []
            if entries:
                summary = "; ".join(str(e.get("content") or "") for e in entries[:4] if isinstance(e, dict))[:140]
                self._emit_turn(
                    {
                        "event": "step_done",
                        "step_id": "acp-plan",
                        "kind": "analyze",
                        "label": f"Plan ({len(entries)} steps)",
                        "detail": summary,
                        "status": "done",
                        "duration_ms": 0.0,
                    }
                )

    def _ensure_session(self, resume_id: str = "") -> tuple[ACPClient, str]:
        argv, _ = resolve_acp_command(self.id, allow_npx_fallback=self.allow_npx_fallback)
        if not argv:
            raise RuntimeError(f"No ACP binary available for {self.id}.")
        self.last_flags = list(argv[1:])
        cwd = os.path.abspath(self.workspace_dir) if (self.workspace_dir and os.path.isdir(self.workspace_dir)) else os.getcwd()

        if self._client is None or not self._client.is_alive:
            self._client = ACPClient(
                argv,
                cwd=cwd,
                extra_env=self.extra_env,
                permission_mode=self.permission_mode,
                confirm_callback=self.confirm_callback,
                on_update=self._on_acp_update,
            )
            self._client.start()
            self._session_id = ""

        self._client.permission_mode = normalize_permission_mode(self.permission_mode)
        self._client.confirm_callback = self.confirm_callback

        mcp_servers = [build_veil_mcp_server_entry(self.extra_env)]
        want_resume = (resume_id or "").strip()

        if not self._session_id or self._session_cwd != cwd or (want_resume and want_resume != self._session_id):
            can_load = bool(
                self._client.agent_capabilities.get("loadSession")
                or self._client.agent_capabilities.get("load_session")
            )
            res: dict[str, Any] = {}
            if want_resume and can_load:
                try:
                    res = self._client.session_load(want_resume, cwd=cwd, mcp_servers=mcp_servers)
                    self._session_id = str(res.get("sessionId") or want_resume)
                except Exception:
                    res = {}
            if not res:
                res = self._client.session_new(cwd=cwd, mcp_servers=mcp_servers)
                self._session_id = str(res.get("sessionId") or "")
            self._session_cwd = cwd

            modes_info = res.get("modes") if isinstance(res.get("modes"), dict) else {}
            avail_modes = modes_info.get("availableModes") if isinstance(modes_info.get("availableModes"), list) else []
            self._available_modes = {str(m.get("id") or "") for m in avail_modes if isinstance(m, dict)}
            cfg_opts = res.get("configOptions") if isinstance(res.get("configOptions"), list) else []
            self._config_option_ids = {str(o.get("id") or "") for o in cfg_opts if isinstance(o, dict)}

        self._apply_session_preferences()
        return self._client, self._session_id

    def _apply_session_preferences(self) -> None:
        if self._client is None or not self._session_id:
            return
        perm = normalize_permission_mode(self.permission_mode)
        desired_mode = "default" if perm == "review" else "auto"
        if self._available_modes:
            if desired_mode not in self._available_modes:
                desired_mode = "accept-edits" if "accept-edits" in self._available_modes else next(iter(self._available_modes))
            try:
                self._client.session_set_mode(self._session_id, desired_mode, timeout=6.0)
            except Exception:
                if desired_mode == "auto" and "accept-edits" in self._available_modes:
                    try:
                        self._client.session_set_mode(self._session_id, "accept-edits", timeout=6.0)
                        self.last_notice = "ACP account rejected 'auto' mode; fell back to 'accept-edits'."
                    except Exception:
                        pass

        if self.model and "model" in self._config_option_ids:
            try:
                self._client.session_set_config_option(self._session_id, "model", self.model, timeout=6.0)
            except Exception:
                pass
        if self.effort and "thought_level" in self._config_option_ids:
            eff_val = "low" if self.effort == "none" else self.effort
            try:
                self._client.session_set_config_option(self._session_id, "thought_level", eff_val, timeout=6.0)
            except Exception:
                pass

    def warmup(self, resume_id: str = "") -> None:
        try:
            with self._lock:
                self._ensure_session(resume_id=resume_id)
        except Exception:
            pass

    def send_message(self, prompt: str, *, resume_id: str = "", timeout: float | None = None) -> str:
        with self._lock:
            client, sid = self._ensure_session(resume_id=resume_id)
            self._turn_t0 = time.monotonic()
            self._first_token_ms = None
            self._thinking_t0 = None
            self._thinking_ms = 0.0
            self._thinking_done_sent = False
            self._thinking_chunks = []
            self._message_chunks = []
            self._steps_by_id = {}
            self._step_started_at = {}
            self._steps_order = []
            self._file_changes = {}
            self._tool_call_ms = 0.0

            res = client.session_prompt(sid, prompt, timeout=float(timeout or self.timeout_sec))
            usage = res.get("usage") if isinstance(res.get("usage"), dict) else {}
            self._close_thinking(thought_tokens=int(usage.get("thoughtTokens") or 0))

            total_ms = round((time.monotonic() - self._turn_t0) * 1000.0, 1)
            reply = "".join(self._message_chunks).strip()
            steps = [self._steps_by_id[k] for k in self._steps_order if k in self._steps_by_id]
            self.last_session_id = sid
            self.last_timing = {
                "spawn_ms": client.spawn_ms,
                "first_token_ms": self._first_token_ms if self._first_token_ms is not None else total_ms,
                "tool_call_ms": round(self._tool_call_ms, 1),
                "total_ms": total_ms,
                "conversation_id": sid,
                "thinking_text": "".join(self._thinking_chunks).strip(),
                "thinking_ms": self._thinking_ms,
                "steps": steps,
                "file_changes": list(self._file_changes.values()),
            }
            return reply

    def interrupt(self) -> None:
        if self._client is not None and self._session_id:
            self._client.session_cancel(self._session_id)

    def reset_session(self) -> None:
        self._session_id = ""
        self.last_session_id = ""

    def close(self) -> None:
        self.reset_session()
        if self._client is not None:
            self._client.close()
            self._client = None
