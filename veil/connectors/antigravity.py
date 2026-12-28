"""Google Antigravity (`agy`) direct pass-through connector with warm persistent stream-json session."""

from __future__ import annotations

import collections
import json
import os
import queue
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Callable

from ..config import normalize_permission_mode, resolve_cli_permission_flags
from ..win32.subprocess_util import no_window_kwargs
from .base import ProviderStatus
from .model_catalog import fetch_agy_catalog, resolve_agy_model_and_effort

_AGY_MODELS_CACHE: tuple[float, list[dict[str, Any]]] = (0.0, [])
_EFFORT_SUFFIX_RE = re.compile(r"-(?:none|low|medium|high|xhigh|max)$", flags=re.IGNORECASE)
_FOREIGN_EVENT_STREAM_RE = re.compile(
    r'"type"\s*:\s*"(?:thread\.(?:started|resumed)|item\.(?:started|updated|completed)|turn\.(?:started|completed|failed))"',
    flags=re.IGNORECASE,
)


def _is_foreign_event_stream(text: str) -> bool:
    """Detect serialized Codex protocol events accidentally surfaced as prose."""
    return bool(text and _FOREIGN_EVENT_STREAM_RE.search(text))

_THOUGHT_STEP_TOKENS = ("thought", "thinking", "reason")
_TOOL_STEP_TOKENS = (
    "tool",
    "mcp",
    "command",
    "shell",
    "exec",
    "run",
    "edit",
    "patch",
    "create",
    "write",
    "read",
    "view",
    "search",
    "grep",
    "find",
    "glob",
    "browser",
    "action",
    "file",
)


def _classify_step_kind(stype: str, label: str) -> str:
    """Map an agy step_type / tool_name to one of the 7 UI step kinds."""
    lbl = (label or "").lower()
    hay = f"{stype} {label}".lower()
    if any(k in hay for k in ("browser", "cdp", "navigate", "open_url")):
        return "browser"
    if any(k in lbl for k in ("create", "write_to_file", "write_file", "new_file")):
        return "create"
    if any(k in lbl for k in ("edit", "replace", "patch", "diff", "modify")):
        return "edit"
    if any(k in hay for k in ("mcp", "veil_")):
        return "mcp"
    if any(k in hay for k in ("search", "grep", "find", "glob", "web")):
        return "search"
    if any(k in hay for k in ("create", "write_to_file", "write_file", "new_file")):
        return "create"
    if any(k in hay for k in ("edit", "replace", "patch", "diff", "modify")):
        return "edit"
    if any(k in hay for k in ("run", "exec", "shell", "command", "terminal", "bash", "powershell")):
        return "run"
    return "analyze"


def _normalize_file_change(item: dict[str, Any], default_status: str = "modified") -> dict[str, Any] | None:
    path = str(item.get("path") or item.get("file_path") or item.get("target_file") or "").strip()
    if not path:
        return None
    status = str(item.get("status") or default_status).strip().lower() or default_status
    if status not in {"modified", "added", "deleted", "renamed"}:
        status = "added" if "create" in status or "new" in status else "deleted" if "del" in status or "rem" in status else "modified"
    return {
        "path": path,
        "added": int(item.get("added") or item.get("lines_added") or item.get("insertions") or 0),
        "removed": int(item.get("removed") or item.get("lines_removed") or item.get("deletions") or 0),
        "status": status,
    }


def find_agy_cli() -> str | None:
    for name in ("agy", "agy.exe", "agy.cmd"):
        found = shutil.which(name)
        if found:
            return found
    local_app = Path(os.environ.get("LOCALAPPDATA", ""))
    for cand in (
        local_app / "agy" / "bin" / "agy.exe",
        local_app / "agy" / "bin" / "agy.cmd",
        local_app / "Programs" / "antigravity" / "agy.exe",
        Path.home() / ".local" / "bin" / "agy.exe",
    ):
        if cand.is_file():
            return str(cand)
    return None


def list_agy_models(force_refresh: bool = False, timeout: float = 8.0) -> list[dict[str, Any]]:
    """Query `agy models` dynamically into grouped families with exact supported efforts."""
    return fetch_agy_catalog(find_agy_cli(), force_refresh=force_refresh, timeout=timeout)


class _PersistentAgySession:
    """Long-lived `agy --input-format stream-json --output-format stream-json` worker.

    Verified against `agy 1.6.2`:
    - Never mixes `-p` with `--input-format stream-json`.
    - Sends `{"event": "user", "message": {"role": "user", "content": "..."}}`.
    - Parses `{"event": "init" | "step_update" | "result"}`.
    - Captures live stderr so startup/MCP/permission errors fail loudly instead of hanging.
    """

    def __init__(
        self,
        cli_path: str,
        extra_flags: list[str],
        *,
        extra_env: dict[str, str] | None = None,
        workspace_dir: str = "",
        resume_id: str = "",
        print_timeout_sec: int = 90,
    ) -> None:
        self.cli_path = cli_path
        self.extra_flags = list(extra_flags)
        self.extra_env = dict(extra_env or {})
        self.workspace_dir = (workspace_dir or "").strip()
        self.resume_id = (resume_id or "").strip()
        self.print_timeout_sec = max(15, int(print_timeout_sec))
        self.signature = (
            cli_path,
            tuple(extra_flags),
            tuple(sorted(self.extra_env.items())),
            self.workspace_dir,
            self.resume_id,
        )
        self.primed = False
        self.conversation_id: str = self.resume_id
        self._proc: subprocess.Popen[str] | None = None
        self._lines: queue.Queue[str | None] = queue.Queue()
        self._stderr_tail: collections.deque[str] = collections.deque(maxlen=40)
        self._lock = threading.Lock()
        self.last_spawn_ms: float = 0.0

    def _ensure_started(self) -> tuple[subprocess.Popen[str], float]:
        if (
            self._proc is not None
            and self._proc.poll() is None
            and self._proc.stdin is not None
            and getattr(self._proc.stdin, "closed", False) is not True
        ):
            return self._proc, 0.0
        self.close()
        self._lines = queue.Queue()
        self._stderr_tail.clear()
        self.primed = False
        cmd = [
            self.cli_path,
            "--input-format",
            "stream-json",
            "--output-format",
            "stream-json",
            "--print-timeout",
            f"{self.print_timeout_sec}s",
            *self.extra_flags,
        ]
        if self.resume_id:
            cmd.extend(["--resume", self.resume_id])
        cwd_arg = self.workspace_dir if (self.workspace_dir and os.path.isdir(self.workspace_dir)) else None
        t0 = time.monotonic()
        self._proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            cwd=cwd_arg,
            env=({**os.environ, **self.extra_env} if self.extra_env else None),
            **no_window_kwargs(),
        )
        spawn_ms = round((time.monotonic() - t0) * 1000.0, 1)
        self.last_spawn_ms = spawn_ms
        self._spawn_t0 = t0
        self._got_init = False
        proc = self._proc

        def _read_stdout() -> None:
            try:
                assert proc.stdout is not None
                for line in proc.stdout:
                    self._lines.put(line)
            finally:
                self._lines.put(None)

        def _read_stderr() -> None:
            try:
                if proc.stderr is not None:
                    for line in proc.stderr:
                        s = line.strip()
                        if s:
                            self._stderr_tail.append(s)
            except Exception:
                pass

        threading.Thread(target=_read_stdout, daemon=True, name="agy-stdout").start()
        threading.Thread(target=_read_stderr, daemon=True, name="agy-stderr").start()
        return self._proc, spawn_ms

    def stderr_summary(self) -> str:
        return " | ".join(list(self._stderr_tail)[-6:])

    def send_turn(
        self,
        prompt_text: str,
        *,
        timeout: float = 95.0,
        on_event: Callable[[str], None] | None = None,
        on_turn_event: Callable[[dict[str, Any]], None] | None = None,
        turn_id: str = "",
    ) -> tuple[str, dict[str, Any]]:
        """Send one user turn over stdin and wait cleanly for its `result` event."""
        with self._lock:
            proc, spawn_ms = self._ensure_started()
            assert proc.stdin is not None
            t0 = time.monotonic()
            first_token_ms: float | None = None
            tool_call_ms = 0.0

            payload = json.dumps(
                {"event": "user", "message": {"role": "user", "content": prompt_text}},
                ensure_ascii=False,
            )
            try:
                proc.stdin.write(payload + "\n")
                proc.stdin.flush()
            except OSError as exc:
                err_tail = self.stderr_summary()
                self.close()
                raise RuntimeError(f"agy stdin write failed: {exc}" + (f" ({err_tail})" if err_tail else "")) from exc

            deadline = time.monotonic() + max(0.05, float(timeout))
            text_chunks: list[str] = []
            thinking_chunks: list[str] = []
            thinking_started_at: float | None = None
            thinking_ms = 0.0
            thinking_tokens = 0
            thinking_done_emitted = False

            tool_steps: list[dict[str, Any]] = []
            active_steps: dict[str, tuple[dict[str, Any], float]] = {}
            step_seq = 0
            file_changes_map: dict[str, dict[str, Any]] = {}

            def _emit_te(evt: dict[str, Any]) -> None:
                if on_turn_event is None:
                    return
                try:
                    on_turn_event(evt)
                except Exception:
                    pass

            def _close_thinking() -> None:
                nonlocal thinking_ms, thinking_done_emitted
                if thinking_started_at is not None and not thinking_done_emitted:
                    thinking_ms = round((time.monotonic() - thinking_started_at) * 1000.0, 1)
                    thinking_done_emitted = True
                    toks = thinking_tokens or len("".join(thinking_chunks).split())
                    _emit_te(
                        {
                            "event": "thinking_done",
                            "turn_id": turn_id,
                            "duration_ms": thinking_ms,
                            "tokens": int(toks),
                        }
                    )

            def _record_file_changes(raw_items: list[dict[str, Any]], default_status: str = "modified") -> None:
                changed = False
                for raw_item in raw_items:
                    if not isinstance(raw_item, dict):
                        continue
                    norm = _normalize_file_change(raw_item, default_status=default_status)
                    if norm is None:
                        continue
                    prev = file_changes_map.get(norm["path"])
                    if prev != norm:
                        file_changes_map[norm["path"]] = norm
                        changed = True
                if changed and file_changes_map:
                    _emit_te(
                        {
                            "event": "file_changes",
                            "turn_id": turn_id,
                            "files": list(file_changes_map.values()),
                        }
                    )

            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    err_tail = self.stderr_summary()
                    self.close()
                    raise TimeoutError(
                        f"agy turn timed out after {int(timeout)}s" + (f" | stderr: {err_tail}" if err_tail else "")
                    )
                try:
                    raw_line = self._lines.get(timeout=min(remaining, 0.5))
                except queue.Empty:
                    if proc.poll() is not None:
                        err_tail = self.stderr_summary()
                        self.close()
                        raise RuntimeError(
                            f"agy exited unexpectedly (code={proc.returncode})"
                            + (f" | stderr: {err_tail}" if err_tail else "")
                        )
                    continue

                if raw_line is None:
                    err_tail = self.stderr_summary()
                    rc = proc.poll()
                    self.close()
                    if text_chunks:
                        break
                    raise RuntimeError(
                        f"agy stream closed before result (code={rc})" + (f" | stderr: {err_tail}" if err_tail else "")
                    )

                s = raw_line.strip()
                if not s:
                    continue
                try:
                    ev = json.loads(s)
                except json.JSONDecodeError:
                    continue
                if not isinstance(ev, dict):
                    continue

                ev_name = str(ev.get("event") or "").lower()
                if ev_name == "init":
                    cid = str(ev.get("conversation_id") or "").strip()
                    if cid:
                        self.conversation_id = cid
                    if not getattr(self, "_got_init", False) and hasattr(self, "_spawn_t0"):
                        spawn_ms = round((time.monotonic() - self._spawn_t0) * 1000.0, 1)
                        self.last_spawn_ms = spawn_ms
                        self._got_init = True
                    continue

                if ev_name in {"thinking_delta", "thought_delta"}:
                    chunk = str(ev.get("text") or ev.get("thought_delta") or ev.get("delta") or "")
                    if chunk:
                        if thinking_started_at is None:
                            thinking_started_at = time.monotonic()
                        thinking_done_emitted = False
                        thinking_chunks.append(chunk)
                        _emit_te({"event": "thinking_delta", "turn_id": turn_id, "text": chunk})
                    continue

                if ev_name == "file_changes":
                    raw_files = ev.get("files") or ev.get("file_changes") or []
                    if isinstance(raw_files, list):
                        _record_file_changes(raw_files)
                    continue

                if ev_name == "step_update":
                    upd = ev.get("step_update")
                    if not isinstance(upd, dict):
                        upd = ev
                    stype = str(upd.get("step_type") or ev.get("step_type") or "").lower()
                    state = str(upd.get("state") or ev.get("state") or "").upper()
                    thought_delta = str(
                        upd.get("thought_delta") or upd.get("thinking_delta") or ev.get("thought_delta") or ""
                    )
                    delta = str(upd.get("text_delta") or "")
                    is_thought = any(tok in stype for tok in _THOUGHT_STEP_TOKENS)
                    is_tool = any(tok in stype for tok in _TOOL_STEP_TOKENS)

                    # 1. Thought / reasoning blocks -> strictly thinking_delta / thinking_done
                    if thought_delta or is_thought:
                        chunk = thought_delta or delta
                        if chunk:
                            if thinking_started_at is None:
                                thinking_started_at = time.monotonic()
                            thinking_done_emitted = False
                            thinking_chunks.append(chunk)
                            _emit_te({"event": "thinking_delta", "turn_id": turn_id, "text": chunk})
                        usage_obj = upd.get("usage") if isinstance(upd.get("usage"), dict) else {}
                        tok_val = upd.get("tokens") or upd.get("thinking_tokens") or usage_obj.get("thinking_tokens")
                        if tok_val:
                            try:
                                thinking_tokens = int(tok_val or 0)
                            except (TypeError, ValueError):
                                pass
                        if state in {"DONE", "COMPLETED", "FINISHED"} and thinking_started_at is not None:
                            _close_thinking()
                        if is_thought:
                            continue

                    # 2. Tool / MCP / file action steps -> strictly step_start / step_update / step_done
                    if is_tool:
                        _close_thinking()
                        raw_sid = str(upd.get("step_id") or upd.get("id") or upd.get("call_id") or "").strip()
                        if not raw_sid and upd.get("step_index") is not None:
                            raw_sid = f"step-{upd.get('step_index')}"
                        t_info = upd.get("tool_info") if isinstance(upd.get("tool_info"), dict) else {}
                        t_params = t_info.get("parameters") if isinstance(t_info.get("parameters"), dict) else {}
                        t_label = str(upd.get("tool_name") or upd.get("name") or upd.get("label") or stype).strip()
                        if t_label == "call_mcp_tool" and t_params.get("ToolName"):
                            t_label = str(t_params.get("ToolName")).strip()
                        kind = _classify_step_kind(stype, t_label)
                        mcp_args = t_params.get("Arguments") if isinstance(t_params.get("Arguments"), dict) else None
                        detail = str(
                            upd.get("detail")
                            or upd.get("command")
                            or upd.get("path")
                            or upd.get("file_path")
                            or upd.get("summary")
                            or (json.dumps(mcp_args, ensure_ascii=False) if mcp_args else "")
                            or delta
                            or ""
                        ).strip()[:300]

                        if state in {"DONE", "COMPLETED", "ERROR", "FAILED"}:
                            sid = raw_sid
                            if not sid or sid not in active_steps:
                                sid = next(reversed(active_steps), "")
                            if sid and sid in active_steps:
                                rec, started_at = active_steps.pop(sid)
                                elapsed_step = round((time.monotonic() - started_at) * 1000.0, 1)
                            else:
                                step_seq += 1
                                sid = raw_sid or f"step-{step_seq}"
                                rec = {
                                    "step_id": sid,
                                    "type": stype,
                                    "kind": kind,
                                    "label": t_label,
                                    "detail": detail,
                                    "status": "running",
                                    "duration_ms": 0.0,
                                }
                                tool_steps.append(rec)
                                elapsed_step = 0.0
                            tool_call_ms += elapsed_step
                            status_val = "error" if state in {"ERROR", "FAILED"} else "done"
                            rec["status"] = status_val
                            rec["duration_ms"] = elapsed_step
                            if detail:
                                rec["detail"] = detail
                            _emit_te(
                                {
                                    "event": "step_done",
                                    "turn_id": turn_id,
                                    "step_id": rec["step_id"],
                                    "kind": rec["kind"],
                                    "label": rec["label"],
                                    "detail": rec["detail"],
                                    "status": status_val,
                                    "duration_ms": elapsed_step,
                                }
                            )
                            # Check for file change metadata on completed edit/create/file steps
                            if isinstance(upd.get("file_changes"), list):
                                _record_file_changes(upd["file_changes"])
                            elif (upd.get("path") or upd.get("file_path") or upd.get("target_file")) and (
                                kind in {"edit", "create"}
                                or any(k in upd for k in ("added", "removed", "lines_added", "lines_removed", "status"))
                            ):
                                _record_file_changes([upd], default_status="added" if kind == "create" else "modified")
                        else:
                            if raw_sid and raw_sid in active_steps:
                                rec, started_at = active_steps[raw_sid]
                                if detail:
                                    rec["detail"] = detail
                                elapsed_step = round((time.monotonic() - started_at) * 1000.0, 1)
                                _emit_te(
                                    {
                                        "event": "step_update",
                                        "turn_id": turn_id,
                                        "step_id": rec["step_id"],
                                        "kind": rec["kind"],
                                        "label": rec["label"],
                                        "detail": rec["detail"],
                                        "status": "running",
                                        "duration_ms": elapsed_step,
                                    }
                                )
                            else:
                                step_seq += 1
                                sid = raw_sid or f"step-{step_seq}"
                                rec = {
                                    "step_id": sid,
                                    "type": stype,
                                    "kind": kind,
                                    "label": t_label,
                                    "detail": detail,
                                    "status": "running",
                                    "duration_ms": 0.0,
                                }
                                active_steps[sid] = (rec, time.monotonic())
                                tool_steps.append(rec)
                                _emit_te(
                                    {
                                        "event": "step_start",
                                        "turn_id": turn_id,
                                        "step_id": sid,
                                        "kind": kind,
                                        "label": t_label,
                                        "detail": detail,
                                        "status": "running",
                                        "duration_ms": 0.0,
                                    }
                                )
                                if on_event:
                                    on_event(f"Antigravity: running {t_label}…")
                        continue

                    # 3. Assistant prose -> strictly text_delta
                    if delta and not _is_foreign_event_stream(delta):
                        _close_thinking()
                        if first_token_ms is None:
                            first_token_ms = round((time.monotonic() - t0) * 1000.0, 1)
                        text_chunks.append(delta)
                        _emit_te({"event": "text_delta", "turn_id": turn_id, "text": delta})
                        if on_event:
                            first_ln = delta.strip().splitlines()[0][:80] if delta.strip() else ""
                            if first_ln:
                                on_event(f"Antigravity: {first_ln}")
                    continue

                if ev_name == "result":
                    _close_thinking()
                    for sid, (rec, started_at) in list(active_steps.items()):
                        elapsed_step = round((time.monotonic() - started_at) * 1000.0, 1)
                        tool_call_ms += elapsed_step
                        rec["status"] = "done"
                        rec["duration_ms"] = elapsed_step
                        _emit_te(
                            {
                                "event": "step_done",
                                "turn_id": turn_id,
                                "step_id": rec["step_id"],
                                "kind": rec["kind"],
                                "label": rec["label"],
                                "detail": rec["detail"],
                                "status": "done",
                                "duration_ms": elapsed_step,
                            }
                        )
                    active_steps.clear()

                    res = ev.get("result") or {}
                    cid = str(res.get("conversation_id") or ev.get("conversation_id") or "").strip()
                    if cid:
                        self.conversation_id = cid
                    if isinstance(res.get("file_changes"), list):
                        _record_file_changes(res["file_changes"])
                    status = str(res.get("status") or "").upper()
                    if status == "ERROR" or res.get("error"):
                        err_msg = str(res.get("error") or "agy returned ERROR")
                        err_tail = self.stderr_summary()
                        raise RuntimeError(err_msg + (f" | stderr: {err_tail}" if err_tail else ""))
                    final_resp = str(res.get("response") or "").strip()
                    if _is_foreign_event_stream(final_resp):
                        final_resp = ""
                    accumulated = "".join(text_chunks).strip()
                    if not final_resp:
                        reply = accumulated
                    elif not accumulated:
                        reply = final_resp
                        _emit_te({"event": "text_delta", "turn_id": turn_id, "text": final_resp})
                    elif final_resp in accumulated and len(accumulated) > len(final_resp):
                        reply = accumulated
                    elif accumulated in final_resp:
                        suffix = final_resp[len(accumulated) :]
                        if suffix.strip():
                            _emit_te({"event": "text_delta", "turn_id": turn_id, "text": suffix})
                        reply = final_resp
                    else:
                        _emit_te({"event": "text_delta", "turn_id": turn_id, "text": f"\n\n{final_resp}"})
                        reply = f"{accumulated}\n\n{final_resp}"
                    total_ms = round((time.monotonic() - t0) * 1000.0, 1)
                    if first_token_ms is None:
                        first_token_ms = total_ms
                    self.primed = True
                    return reply, {
                        "spawn_ms": spawn_ms,
                        "first_token_ms": first_token_ms,
                        "tool_call_ms": round(tool_call_ms, 1),
                        "total_ms": total_ms,
                        "conversation_id": self.conversation_id,
                        "steps": tool_steps,
                        "thinking_text": "".join(thinking_chunks).strip(),
                        "thinking_ms": round(thinking_ms, 1),
                        "file_changes": list(file_changes_map.values()),
                    }

            _close_thinking()
            total_ms = round((time.monotonic() - t0) * 1000.0, 1)
            return "".join(text_chunks).strip(), {
                "spawn_ms": spawn_ms,
                "first_token_ms": first_token_ms or total_ms,
                "tool_call_ms": round(tool_call_ms, 1),
                "total_ms": total_ms,
                "conversation_id": self.conversation_id,
                "steps": tool_steps,
                "thinking_text": "".join(thinking_chunks).strip(),
                "thinking_ms": round(thinking_ms, 1),
                "file_changes": list(file_changes_map.values()),
            }

    def close(self) -> None:
        proc = self._proc
        self._proc = None
        if proc is not None and proc.poll() is None:
            try:
                if proc.stdin:
                    proc.stdin.close()
            except OSError:
                pass
            try:
                proc.terminate()
                proc.wait(timeout=2.0)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass


class AntigravityConnector:
    """Direct pass-through connector for Google Antigravity (`agy`) CLI."""

    id = "antigravity"
    name = "Google Antigravity"
    is_native_cli = True

    def __init__(
        self,
        model: str = "",
        permission_mode: str = "auto",
        effort: str = "low",
        workspace_dir: str = "",
        extra_env: dict[str, str] | None = None,
        timeout_sec: float = 95.0,
    ) -> None:
        self.model = model
        self.permission_mode = normalize_permission_mode(permission_mode)
        self.effort = (effort or "low").lower().strip()
        self.workspace_dir = (workspace_dir or "").strip()
        self.extra_env = dict(extra_env or {})
        self.timeout_sec = max(15.0, float(timeout_sec))
        self._stream_session: _PersistentAgySession | None = None
        self._auto_mode_rejected = False
        self.on_progress: Callable[[str], None] | None = None
        self.on_turn_event: Callable[[dict[str, Any]], None] | None = None
        self._active_turn_id: str = ""
        self.last_notice: str = ""
        self.last_flags: list[str] = []
        self.last_timing: dict[str, Any] = {}
        self.last_session_id: str = ""

    def status(self) -> ProviderStatus:
        cli = find_agy_cli()
        if cli:
            return ProviderStatus(id=self.id, name=self.name, available=True, detail=f"agy CLI ({cli})")
        return ProviderStatus(id=self.id, name=self.name, available=False, detail="agy CLI not found on PATH.")

    def _build_flags(self, *, force_accept_edits: bool = False) -> list[str]:
        flags: list[str] = []
        catalog = list_agy_models(force_refresh=False)
        resolved_model, resolved_eff = resolve_agy_model_and_effort(self.model, self.effort, catalog=catalog)
        if resolved_model:
            flags.extend(["--model", resolved_model])
        if resolved_eff:
            flags.extend(["--effort", resolved_eff])

        if force_accept_edits or (self.permission_mode == "auto" and self._auto_mode_rejected):
            flags.extend(["--mode", "accept-edits"])
        else:
            flags.extend(resolve_cli_permission_flags("antigravity", self.permission_mode))
        return flags

    def warmup(self, resume_id: str = "") -> None:
        cli = find_agy_cli()
        if not cli:
            return
        try:
            flags = self._build_flags()
            sig = (cli, tuple(flags), tuple(sorted(self.extra_env.items())), self.workspace_dir, resume_id)
            if self._stream_session is None or self._stream_session.signature != sig:
                if self._stream_session is not None:
                    self._stream_session.close()
                self._stream_session = _PersistentAgySession(
                    cli,
                    flags,
                    extra_env=self.extra_env,
                    workspace_dir=self.workspace_dir,
                    resume_id=resume_id,
                    print_timeout_sec=int(self.timeout_sec),
                )
            self._stream_session._ensure_started()
        except Exception:
            pass

    def send_message(
        self,
        prompt: str,
        *,
        resume_id: str = "",
        timeout: float | None = None,
        turn_id: str = "",
        on_turn_event: Callable[[dict[str, Any]], None] | None = None,
    ) -> str:
        """Transparent pass-through to the warm persistent `agy` stream-json session."""
        cli = find_agy_cli()
        if not cli:
            raise RuntimeError("agy CLI is not installed on PATH.")

        eff_timeout = float(timeout or self.timeout_sec)
        eff_turn_id = turn_id or self._active_turn_id
        eff_turn_cb = on_turn_event or self.on_turn_event
        for attempt in range(2):
            flags = self._build_flags(force_accept_edits=(attempt == 1))
            self.last_flags = list(flags)
            base_sig = (cli, tuple(flags), tuple(sorted(self.extra_env.items())), self.workspace_dir)
            reuse_existing = (
                self._stream_session is not None
                and self._stream_session._proc is not None
                and self._stream_session._proc.poll() is None
                and self._stream_session.signature[:4] == base_sig
                and (not resume_id or self._stream_session.conversation_id == resume_id)
            )
            if not reuse_existing:
                if self._stream_session is not None:
                    self._stream_session.close()
                self._stream_session = _PersistentAgySession(
                    cli,
                    flags,
                    extra_env=self.extra_env,
                    workspace_dir=self.workspace_dir,
                    resume_id=resume_id,
                    print_timeout_sec=int(eff_timeout),
                )
            try:
                reply, timing = self._stream_session.send_turn(
                    prompt,
                    timeout=eff_timeout,
                    on_event=self.on_progress,
                    on_turn_event=eff_turn_cb,
                    turn_id=eff_turn_id,
                )
                self.last_timing = timing
                self.last_session_id = str(timing.get("conversation_id") or self._stream_session.conversation_id)
                return reply
            except RuntimeError as exc:
                msg = str(exc).lower()
                # Graceful fallback if Workspace/Enterprise account rejects `--mode auto`
                if (
                    attempt == 0
                    and self.permission_mode == "auto"
                    and ("auto" in msg and ("workspace" in msg or "enterprise" in msg or "mode" in msg or "not supported" in msg))
                ):
                    self._auto_mode_rejected = True
                    self.last_notice = "Account rejected --mode auto; fell back to --mode accept-edits."
                    if self._stream_session is not None:
                        self._stream_session.close()
                        self._stream_session = None
                    continue
                raise
        raise RuntimeError("agy CLI failed to complete turn.")

    def is_primed(self) -> bool:
        return bool(self._stream_session is not None and self._stream_session.primed)

    def interrupt(self) -> None:
        if self._stream_session is not None:
            self._stream_session.close()
            self._stream_session = None

    def reset_session(self) -> None:
        self.interrupt()
        self.last_session_id = ""

    def close(self) -> None:
        self.reset_session()
