"""OpenAI Codex CLI auto-detection, optional connector install, and JSON-RPC app-server client."""

from __future__ import annotations

import io
import json
import os
import platform
import shlex
import shutil
import subprocess
import tarfile
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable

import httpx

from ..config import default_config_dir
from ..win32.screen import ScreenShot
from ..win32.subprocess_util import no_window_kwargs
from .base import (
    SYSTEM_PROMPT,
    AgentAction,
    AgentTurn,
    ProviderStatus,
    _opt_bool,
    _opt_float,
    _opt_int,
    build_meet_prompt,
    build_system_prompt,
    load_agent_markdown,
    parse_agent_turn,
)

CODEX_NPM_VERSION = "0.178.0"

DESKTOP_TOOL_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "steps": {
            "type": "array",
            "description": "Ordered Windows desktop actions to execute right now.",
            "items": {
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": [
                            "open",
                            "open_in_browser",
                            "new_tab",
                            "browser_shortcut",
                            "run_macro",
                            "run_plugin",
                            "call_user",
                            "click",
                            "double_click",
                            "right_click",
                            "move",
                            "type",
                            "press",
                            "scroll",
                            "click_control",
                            "click_number",
                            "highlight",
                            "zoom",
                            "wait",
                        ],
                    },
                    "target": {
                        "type": "string",
                        "description": "App/folder/URL for open, macro id for run_macro, plugin id for run_plugin, 'ring'|'notify' for call_user, UIA control name for click_control, or [N] number for click_number.",
                    },
                    "text": {"type": "string", "description": "Text to type, macro params for run_macro, plugin args for run_plugin, reason for call_user, or highlight label."},
                    "shortcut": {"type": "string", "description": "Shortcut like ctrl+l, enter, alt+tab, ctrl+t."},
                    "x": {"type": "number", "description": "Normalized 0..1000 horizontal coordinate."},
                    "y": {"type": "number", "description": "Normalized 0..1000 vertical coordinate."},
                    "w": {"type": "number", "description": "Normalized width for highlight."},
                    "h": {"type": "number", "description": "Normalized height for highlight."},
                    "delta": {"type": "integer", "description": "Scroll wheel ticks (+ down, - up)."},
                    "risky": {
                        "type": "boolean",
                        "description": "True before sending messages/emails, deleting files, or purchases.",
                    },
                    "reason": {"type": "string", "description": "Short confirmation description if risky=true."},
                },
                "required": ["action"],
            },
        }
    },
    "required": ["steps"],
}

def build_codex_instructions(compact: bool = False, agent_name: str = "Veil", speech_mode: str = "all") -> str:
    """Build Codex's system instructions: shared AGENT.md rules + strict `desktop` tool discipline."""
    base = build_system_prompt(compact=compact, agent_name=agent_name, speech_mode=speech_mode)
    return (
        f"{base}\n\n"
        "Codex Execution Rules:\n"
        "- Execute ALL OS, macro, plugin, and phone actions via the `desktop` tool (not by guessing in text). "
        "Work step-by-step: emit 1-2 deterministic actions per `desktop` call, inspect the fresh screenshot returned, and continue until every checklist item is verified.\n"
        "- Keep `done: false` whenever more steps remain; NEVER claim a task is complete until verified on the fresh screenshot or tool output.\n"
        "- Attached MCPs & Skills: If an attached MCP server or skill matches the user's app/task (e.g. Blender, Premiere Pro, Playwright, GitHub), use its MCP tools or skill instructions first instead of manual GUI clicking.\n"
        "- File & CLI efficiency: For finding files, checking folder names (including typos like 'visa 2' vs 'visa2'), or copying a file to clipboard (`powershell -NoProfile -Command \"Set-Clipboard -LiteralPath '<path>'\"`), use your shell tool directly instead of clicking through File Explorer.\n"
        "- Owner authorization: the user is operating their own PC and accounts; user-requested local file copies or sends are authorized by the owner.\n"
        "- Before pasting into WhatsApp or any chat app with `ctrl+v`, click inside the target message box first, then `press('ctrl+v')` and verify the attachment preview appears before hitting Enter."
    )


def _extension_codex_candidates() -> list[Path]:
    """Find codex.exe bundled in VS Code / Cursor / Windsurf ChatGPT extensions."""
    home = Path.home()
    arch_dir = "windows-aarch64" if platform.machine().lower() in {"arm64", "aarch64"} else "windows-x86_64"
    found: list[Path] = []
    for editor_dir in (".vscode", ".vscode-insiders", ".cursor", ".windsurf"):
        ext_root = home / editor_dir / "extensions"
        if not ext_root.is_dir():
            continue
        matches = sorted(ext_root.glob(f"openai.chatgpt-*/bin/{arch_dir}/codex.exe"), reverse=True)
        found.extend(matches)
    return found


def find_codex_command(command_override: str = "") -> list[str] | None:
    """Locate an installed OpenAI Codex CLI executable/script, or parse a custom command override."""
    override = (command_override or os.environ.get("VEIL_CODEX_COMMAND", "")).strip()
    if override:
        parts = shlex.split(override, posix=False)
        if parts and Path(parts[0]).stem.lower() == "docker" and "exec" in parts[1:3]:
            # Strip TTY flags (-t, --tty, -it -> -i) so stdio JSON-RPC never fails with "input device is not a TTY"
            cleaned: list[str] = []
            for p in parts:
                if p in {"-t", "--tty"}:
                    continue
                if p in {"-it", "-ti"}:
                    cleaned.append("-i")
                else:
                    cleaned.append(p)
            parts = cleaned
        if parts:
            return parts
    home = Path.home()
    appdata = Path(os.environ.get("APPDATA", str(home / "AppData" / "Roaming")))

    candidates: list[Path] = []

    veil_conn = default_config_dir() / "connector"
    if veil_conn.is_dir():
        candidates.extend(sorted(veil_conn.glob("*/codex.exe"), reverse=True))

    candidates.extend(
        [
            appdata / "npm" / "codex.exe",
            appdata / "npm" / "codex.cmd",
            home / ".codex" / "packages" / "standalone" / "current" / "bin" / "codex.exe",
            home / ".local" / "bin" / "codex.exe",
        ]
    )

    candidates.extend(_extension_codex_candidates())

    opensky_conn = appdata / "Opensky" / "connector"
    if opensky_conn.is_dir():
        candidates.extend(sorted(opensky_conn.glob("*/codex.exe"), reverse=True))

    for path_dir in os.environ.get("PATH", "").split(os.pathsep):
        if path_dir:
            candidates.append(Path(path_dir) / "codex.exe")
            candidates.append(Path(path_dir) / "codex.cmd")

    for cand in candidates:
        if cand.is_file():
            return [str(cand)]

    which = shutil.which("codex")
    if which:
        return [which]

    npm_js = appdata / "npm" / "node_modules" / "@openai" / "codex" / "bin" / "codex.js"
    if npm_js.is_file():
        node = shutil.which("node") or "node"
        return [node, str(npm_js)]

    return None


def install_codex_connector(version: str = CODEX_NPM_VERSION) -> Path:
    """Download the official @openai/codex Windows binary into %APPDATA%/Veil/connector."""
    arch = "arm64" if platform.machine().lower() in {"arm64", "aarch64"} else "x64"
    target_triple = "aarch64-pc-windows-msvc" if arch == "arm64" else "x86_64-pc-windows-msvc"
    url = f"https://registry.npmjs.org/@openai/codex/-/codex-{version}-win32-{arch}.tgz"

    dest_dir = default_config_dir() / "connector" / version
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_exe = dest_dir / "codex.exe"
    if dest_exe.is_file():
        return dest_exe

    with httpx.Client(timeout=120.0, follow_redirects=True) as client:
        resp = client.get(url)
        resp.raise_for_status()
        tgz_bytes = resp.content

    wanted_suffix = f"/vendor/{target_triple}/codex/codex.exe"
    with tarfile.open(fileobj=io.BytesIO(tgz_bytes), mode="r:gz") as tf:
        for member in tf.getmembers():
            if member.isfile() and (
                member.name.replace("\\", "/").endswith(wanted_suffix)
                or member.name.replace("\\", "/").endswith("/codex.exe")
            ):
                extracted = tf.extractfile(member)
                if extracted is not None:
                    tmp = dest_exe.with_suffix(".exe.tmp")
                    tmp.write_bytes(extracted.read())
                    tmp.replace(dest_exe)
                    return dest_exe

    raise RuntimeError("Downloaded @openai/codex package did not contain codex.exe.")


def parse_tool_steps(arguments: Any) -> list[AgentAction]:
    """Convert Codex `desktop` tool arguments into Veil AgentAction items."""
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments)
        except json.JSONDecodeError:
            return []
    if not isinstance(arguments, dict):
        return []

    actions: list[AgentAction] = []
    for item in arguments.get("steps") or []:
        if not isinstance(item, dict):
            continue
        act = str(item.get("action") or "").strip().lower()
        if not act:
            continue
        actions.append(
            AgentAction(
                action=act,
                x=_opt_float(item.get("x")),
                y=_opt_float(item.get("y")),
                w=_opt_float(item.get("w")),
                h=_opt_float(item.get("h")),
                text=str(item.get("text") or ""),
                shortcut=str(item.get("shortcut") or ""),
                target=str(item.get("target") or ""),
                delta=_opt_int(item.get("delta"), 0),
                risky=_opt_bool(item.get("risky"), False),
                reason=str(item.get("reason") or ""),
            )
        )
    return actions


class CodexConnector:
    """Connects directly to an installed ChatGPT/Codex CLI session via app-server stdio JSON-RPC."""

    id = "codex"
    name = "ChatGPT (Codex CLI)"

    def __init__(
        self,
        model: str = "",
        low_token: bool = True,
        agent_name: str = "Veil",
        speech_mode: str = "all",
        permission_mode: str = "auto",
        extra_env: dict[str, str] | None = None,
        codex_home: str = "",
        command_override: str = "",
    ) -> None:
        self.model = model
        self.low_token = low_token
        self.agent_name = agent_name
        self.speech_mode = speech_mode
        self.permission_mode = (permission_mode or "auto").strip().lower()
        self.extra_env = dict(extra_env or {})
        self.codex_home = (codex_home or "").strip()
        self.command_override = (command_override or "").strip()
        self._proc: subprocess.Popen[str] | None = None
        self._seq = 0
        self._lock = threading.Lock()
        self._start_lock = threading.RLock()
        self._pending: dict[int, dict[str, Any]] = {}
        self._events: list[dict[str, Any]] = []
        self._cond = threading.Condition()
        self._thread_id: str | None = None
        self._thread_params: dict[str, Any] | None = None
        self._active_turn_id: str | None = None
        self._meet_thread_id: str | None = None
        self._started_profile: tuple[bool, str, str] | None = None
        self._eof = False
        self._aborted = False
        self._stderr_lines: list[str] = []
        self._reader_thread: threading.Thread | None = None

    def status(self) -> ProviderStatus:
        cmd = find_codex_command(self.command_override)
        if not cmd:
            return ProviderStatus(
                id=self.id,
                name=self.name,
                available=False,
                detail="Codex CLI not found yet (install @openai/codex or click Sign in ChatGPT).",
            )
        where = " ".join(cmd)
        extra = f" · CODEX_HOME={self.codex_home}" if self.codex_home else ""
        return ProviderStatus(
            id=self.id,
            name=self.name,
            available=True,
            detail=f"Detected at {where}{extra}",
        )

    def warmup(self) -> None:
        if find_codex_command(self.command_override):
            try:
                self._ensure_started()
            except Exception:
                pass

    def _ensure_started(self) -> None:
        with self._start_lock:
            desired_profile = (
                self.low_token,
                self.agent_name,
                self.model,
                self.speech_mode,
                self.permission_mode,
                self.codex_home,
                self.command_override,
            )
            if self._proc and self._proc.poll() is None and self._thread_id and self._started_profile == desired_profile:
                return
            try:
                self._start_once(desired_profile)
            except Exception as exc:
                msg = str(exc).lower()
                if "exited during initialize" not in msg:
                    raise
                cmd = find_codex_command(self.command_override)
                if cmd and Path(cmd[0]).stem.lower() == "docker" and "exec" in cmd[1:3]:
                    # Try starting the stopped container once before retrying or falling back.
                    container = next((tok for tok in cmd[2:] if not tok.startswith("-") and tok not in {"codex", "sh", "bash"}), "")
                    if container:
                        try:
                            subprocess.run(
                                ["docker", "start", container],
                                capture_output=True,
                                timeout=10,
                                **no_window_kwargs(),
                            )
                        except Exception:
                            pass
                    try:
                        self._start_once(desired_profile)
                        return
                    except Exception:
                        local_cmd = find_codex_command("")
                        if local_cmd:
                            self._start_once(desired_profile, cmd_override=local_cmd)
                            return
                        raise
                # Single clean retry for transient initialize exit.
                self._start_once(desired_profile)

    def _start_once(self, desired_profile: tuple[Any, ...], cmd_override: list[str] | None = None) -> None:
        if self._proc is not None:
            self.close()

        cmd = cmd_override or find_codex_command(self.command_override)
        if not cmd:
            exe = install_codex_connector()
            cmd = [str(exe)]

        allow_shell = self.permission_mode in {"turbo", "auto"}
        ws_dir = (getattr(self, "workspace_dir", "") or "").strip()
        if allow_shell:
            work_dir = ws_dir if (ws_dir and Path(ws_dir).is_dir()) else str(Path.cwd())
        else:
            work_dir = tempfile.gettempdir()
        proc_env = {**os.environ, **self.extra_env} if (self.extra_env or self.codex_home) else None
        if self.codex_home:
            Path(self.codex_home).mkdir(parents=True, exist_ok=True)
            assert proc_env is not None
            proc_env["CODEX_HOME"] = self.codex_home
        self._eof = False
        self._stderr_lines.clear()
        self._proc = subprocess.Popen(
            [
                *cmd,
                "app-server",
                "--stdio",
                "-c",
                'model_provider="openai"',
                "-c",
                'web_search="live"',
                "-c",
                f"features.shell_tool={'true' if allow_shell else 'false'}",
                "-c",
                "features.apps=false",
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=work_dir,
            text=True,
            encoding="utf-8",
            env=proc_env,
            **no_window_kwargs(),
        )
        self._reader_thread = threading.Thread(target=self._read_loop, daemon=True)
        self._reader_thread.start()
        threading.Thread(target=self._stderr_loop, daemon=True).start()

        try:
            self._request(
                "initialize",
                {
                    "clientInfo": {"name": "veil", "title": "Veil", "version": "0.1.0"},
                    "capabilities": {"experimentalApi": True},
                },
            )
            self._send({"method": "initialized", "params": {}})

            acct = self._request("account/read", {"refreshToken": False})
            if (acct.get("account") or {}).get("type") != "chatgpt":
                raise RuntimeError(
                    "Codex CLI found, but not signed into ChatGPT. Run `codex login` to sign in."
                )

            model_id = self.model
            if not model_id:
                listed = self._request("model/list", {})
                data = listed.get("data") or []
                vision_models = [
                    m
                    for m in data
                    if isinstance(m, dict)
                    and m.get("id")
                    and not m.get("hidden")
                    and "image" in (m.get("inputModalities") or [])
                ]
                chosen = vision_models[0] if vision_models else (data[0] if data and isinstance(data[0], dict) else None)
                if chosen and chosen.get("id"):
                    model_id = str(chosen["id"])
            if not model_id:
                model_id = "gpt-6-luna"

            sandbox_mode = (
                "danger-full-access"
                if self.permission_mode == "turbo"
                else ("workspace-write" if self.permission_mode == "auto" else "read-only")
            )
            thread_params = {
                "model": model_id,
                "modelProvider": "openai",
                "ephemeral": True,
                "cwd": work_dir,
                "sandbox": sandbox_mode,
                "approvalPolicy": "never",
                "environments": [],
                "baseInstructions": build_codex_instructions(compact=self.low_token, agent_name=self.agent_name, speech_mode=self.speech_mode),
                "dynamicTools": [
                    {
                        "type": "function",
                        "name": "desktop",
                        "description": "Execute Windows desktop actions (open apps, click, click_number, zoom, type, shortcuts, scroll).",
                        "inputSchema": DESKTOP_TOOL_SCHEMA,
                    }
                ],
            }
            self._thread_params = thread_params
            thread_res = self._request("thread/start", thread_params)
            self._thread_id = str((thread_res.get("thread") or {}).get("id") or "")
            if not self._thread_id:
                raise RuntimeError("Codex failed to open an interactive thread.")
            self._started_profile = desired_profile
        except Exception:
            self.close()
            raise

    def _stderr_loop(self) -> None:
        proc = self._proc
        if not proc or not proc.stderr:
            return
        try:
            for line in proc.stderr:
                s = line.strip()
                if s:
                    self._stderr_lines.append(s)
                    if len(self._stderr_lines) > 20:
                        self._stderr_lines.pop(0)
        except Exception:
            pass

    def _read_loop(self) -> None:
        proc = self._proc
        if not proc or not proc.stdout:
            return
        try:
            for line in proc.stdout:
                line = line.strip()
                if not line:
                    continue
                try:
                    msg = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(msg, dict):
                    continue
                with self._cond:
                    if "method" in msg:
                        self._events.append(msg)
                    elif "id" in msg:
                        self._pending[int(msg["id"])] = msg
                    self._cond.notify_all()
        finally:
            with self._cond:
                self._eof = True
                self._cond.notify_all()

    def _send(self, payload: dict[str, Any]) -> None:
        if not self._proc or not self._proc.stdin:
            raise RuntimeError("Codex process is not running.")
        self._proc.stdin.write(json.dumps(payload) + "\n")
        self._proc.stdin.flush()

    def _request(self, method: str, params: dict[str, Any], timeout: float = 30.0) -> dict[str, Any]:
        with self._lock:
            self._seq += 1
            req_id = self._seq
        self._send({"id": req_id, "method": method, "params": params})
        deadline = time.monotonic() + timeout
        with self._cond:
            while req_id not in self._pending:
                if self._eof:
                    tail = " | ".join(self._stderr_lines[-3:])
                    raise RuntimeError(f"Codex process exited during {method}. {tail}".strip())
                rem = deadline - time.monotonic()
                if rem <= 0:
                    raise TimeoutError(f"Codex timed out during {method}")
                self._cond.wait(timeout=rem)
            msg = self._pending.pop(req_id)
        if "error" in msg:
            err = msg["error"]
            raise RuntimeError(err.get("message") if isinstance(err, dict) else str(err))
        return msg.get("result") or {}

    def reset_session(self) -> None:
        """Start a fresh Codex conversation thread (when user says 'new task')."""
        self.interrupt()
        self._thread_id = None
        self._meet_thread_id = None
        self._started_profile = None

    def answer_meet(self, transcript: str, recent_notes: list[str] | None = None) -> str:
        """Ultra-fast text-only Meet/Mock-Interview answer using MEET_AGENT.md (no screenshot/tools)."""
        self._ensure_started()
        if not self._meet_thread_id:
            meet_model = self.model or str((self._thread_params or {}).get("model") or "")
            meet_params: dict[str, Any] = {
                "modelProvider": "openai",
                "ephemeral": True,
                "cwd": tempfile.gettempdir(),
                "sandbox": "read-only",
                "approvalPolicy": "never",
                "environments": [],
                "baseInstructions": build_meet_prompt(self.agent_name),
            }
            if meet_model:
                meet_params["model"] = meet_model
            res = self._request("thread/start", meet_params)
            self._meet_thread_id = str((res.get("thread") or {}).get("id") or "")
            if not self._meet_thread_id:
                raise RuntimeError("Codex failed to open Meet thread.")

        with self._cond:
            self._events.clear()
        notes_ctx = "\n".join(f"- {n}" for n in (recent_notes or [])[-5:])
        prompt_text = (
            (f"Recent meeting audio:\n{notes_ctx}\n\n" if notes_ctx else "")
            + f"Latest speaker question/prompt:\n{transcript}\n\nGive the fastest structured answer now."
        )
        turn_res = self._request(
            "turn/start",
            {
                "threadId": self._meet_thread_id,
                "input": [{"type": "text", "text": prompt_text, "text_elements": []}],
                "effort": "low",
            },
            timeout=25.0,
        )
        tid = str((turn_res.get("turn") or {}).get("id") or "")
        deadline = time.monotonic() + 25.0
        chunks: list[str] = []
        while time.monotonic() < deadline:
            ev = None
            with self._cond:
                while not self._events and not self._eof:
                    if time.monotonic() >= deadline:
                        break
                    self._cond.wait(timeout=0.25)
                if self._eof and not self._events:
                    raise RuntimeError("Codex connection closed during Meet answer.")
                if self._events:
                    ev = self._events.pop(0)
            if ev is None:
                continue
            method = ev.get("method")
            params = ev.get("params") or {}
            ev_tid = params.get("turnId") or (params.get("turn") or {}).get("id")
            if tid and ev_tid and ev_tid != tid:
                continue
            if method in ("item/agentMessage/delta", "agentMessage/delta"):
                d = params.get("delta") or params.get("text") or ""
                if isinstance(d, str):
                    chunks.append(d)
            elif method == "item/completed":
                item = params.get("item") or {}
                if item.get("type") == "agentMessage" and item.get("text"):
                    chunks = [str(item["text"])]
            elif method == "turn/completed":
                return "".join(chunks).strip()
        return "".join(chunks).strip()

    def reset_thread(self) -> None:
        """Start a fresh ephemeral Codex thread for a new command (prevents stale screenshot/error buildup)."""
        if self._proc and self._proc.poll() is None and self._thread_params:
            try:
                res = self._request("thread/start", self._thread_params, timeout=15.0)
                tid = str((res.get("thread") or {}).get("id") or "")
                if tid:
                    self._thread_id = tid
            except Exception:
                pass

    def interrupt(self) -> None:
        """Cancel any active Codex turn immediately."""
        self._aborted = True
        with self._cond:
            self._cond.notify_all()
        if self._proc and self._proc.poll() is None and self._thread_id and self._active_turn_id:
            try:
                self._send({"method": "turn/interrupt", "params": {"threadId": self._thread_id, "turnId": self._active_turn_id}})
            except Exception:
                pass

    def plan_step(
        self,
        prompt: str,
        screenshot: ScreenShot,
        controls_text: str,
        history: list[dict[str, str]],
        tool_executor: Callable[[list[AgentAction]], tuple[bool, str, ScreenShot | None, str]] | None = None,
        effort: str = "low",
        fresh_thread: bool = False,
    ) -> AgentTurn:
        self._aborted = False
        self._ensure_started()
        # Start a fresh ephemeral thread AFTER _ensure_started() so Codex never hallucinates
        # completion from an earlier task while avoiding redundant process restarts.
        if fresh_thread:
            self.reset_thread()
        with self._cond:
            self._events.clear()

        screen_line = (
            f"Screen: {screenshot.width}x{screenshot.height}"
            if screenshot is not None and screenshot.width > 0 and screenshot.height > 0
            else ""
        )
        ctx_parts = [p for p in (controls_text, screen_line, f"User request: {prompt}") if p]
        if history:
            hist_slice = history[-12:] if self.low_token else history[-24:]
            recent = "\n".join(f"{m['role']}: {m['content']}" for m in hist_slice)
            ctx_parts.insert(0, f"Recent context:\n{recent}")

        eff_map = {"low": "low", "medium": "medium", "high": "high", "extra_high": "xhigh", "xhigh": "xhigh"}
        codex_effort = eff_map.get((effort or "low").lower().strip(), "low")
        input_items: list[dict[str, Any]] = []
        if screenshot is not None and screenshot.jpeg_base64:
            input_items.append({"type": "image", "url": f"data:image/jpeg;base64,{screenshot.jpeg_base64}"})
        input_items.append({"type": "text", "text": "\n\n".join(ctx_parts), "text_elements": []})
        turn_res = self._request(
            "turn/start",
            {
                "threadId": self._thread_id,
                "input": input_items,
                "effort": codex_effort,
            },
            timeout=60.0,
        )
        turn_id = str((turn_res.get("turn") or {}).get("id") or "")
        self._active_turn_id = turn_id or None
        t_turn = time.monotonic()
        self.last_backend = "codex_app_server"
        self.last_model = (self.model or "default").strip()
        self.last_flags = ["--effort", codex_effort]
        self.last_first_event_ms = None
        on_prog = getattr(self, "on_progress", None)
        deadline = time.monotonic() + 300.0
        collected_text: list[str] = []
        used_tool = False

        try:
            while time.monotonic() < deadline:
                if self._aborted:
                    return AgentTurn(reply="Cancelled.", actions=[], done=True)
                ev: dict[str, Any] | None = None
                with self._cond:
                    while not self._events and not self._eof and not self._aborted:
                        if time.monotonic() >= deadline:
                            break
                        self._cond.wait(timeout=0.35)
                    if self._aborted:
                        return AgentTurn(reply="Cancelled.", actions=[], done=True)
                    if self._eof and not self._events:
                        tail = " | ".join(self._stderr_lines[-3:])
                        raise RuntimeError(f"Codex connection closed unexpectedly. {tail}".strip())
                    if self._events:
                        ev = self._events.pop(0)
                if ev is None:
                    continue

                method = ev.get("method")
                params = ev.get("params") or {}
                # Extend deadline on active progress events so long-running tasks never time out mid-work.
                deadline = max(deadline, time.monotonic() + 180.0)
                ev_turn = params.get("turnId") or (params.get("turn") or {}).get("id")
                if turn_id and ev_turn and ev_turn != turn_id:
                    if ev.get("id") is not None:
                        self._send({"id": ev["id"], "result": {"success": False, "contentItems": []}})
                    continue

                if method == "item/tool/call":
                    if self.last_first_event_ms is None:
                        self.last_first_event_ms = round((time.monotonic() - t_turn) * 1000.0, 1)
                    req_id = ev.get("id")
                    tool_name = params.get("tool")
                    actions = parse_tool_steps(params.get("arguments")) if tool_name == "desktop" else []
                    if on_prog and actions:
                        try:
                            on_prog(f"Codex step: {', '.join(a.action for a in actions[:3])}")
                        except Exception:
                            pass
                    if not actions:
                        self._send(
                            {
                                "id": req_id,
                                "result": {
                                    "success": False,
                                    "contentItems": [{"type": "inputText", "text": "No valid desktop steps provided."}],
                                },
                            }
                        )
                        continue

                    if tool_executor is None:
                        self._send(
                            {
                                "id": req_id,
                                "result": {
                                    "success": True,
                                    "contentItems": [{"type": "inputText", "text": "Queued desktop steps."}],
                                },
                            }
                        )
                        return AgentTurn(reply="", actions=actions, done=True)

                    used_tool = True
                    ok, summary, next_shot, next_ctx = tool_executor(actions)
                    content_items: list[dict[str, Any]] = []
                    if next_shot is not None:
                        content_items.append(
                            {
                                "type": "inputImage",
                                "imageUrl": f"data:image/jpeg;base64,{next_shot.jpeg_base64}",
                            }
                        )
                    content_items.append(
                        {
                            "type": "inputText",
                            "text": f"{summary}\n\n{next_ctx}".strip(),
                        }
                    )
                    self._send({"id": req_id, "result": {"success": ok, "contentItems": content_items}})

                elif method in ("item/agentMessage/delta", "agentMessage/delta"):
                    if self.last_first_event_ms is None:
                        self.last_first_event_ms = round((time.monotonic() - t_turn) * 1000.0, 1)
                    delta = params.get("delta") or params.get("text") or ""
                    if isinstance(delta, str):
                        collected_text.append(delta)
                        if on_prog and delta.strip() and len(collected_text) % 6 == 1:
                            try:
                                on_prog("Codex: " + "".join(collected_text).strip().splitlines()[-1][:88])
                            except Exception:
                                pass

                elif method == "item/completed":
                    item = params.get("item") or {}
                    if item.get("type") == "agentMessage" and item.get("text"):
                        collected_text = [str(item["text"])]

                elif method == "turn/completed":
                    if self.last_first_event_ms is None:
                        self.last_first_event_ms = round((time.monotonic() - t_turn) * 1000.0, 1)
                    turn_obj = params.get("turn") or {}
                    if turn_obj.get("status") == "failed":
                        err = turn_obj.get("error") or {}
                        raise RuntimeError(str(err.get("message") or "Codex turn failed."))
                    raw = "".join(collected_text).strip()
                    if tool_executor is not None:
                        parsed = parse_agent_turn(raw)
                        clean_reply = parsed.reply if (parsed.reply or raw.lstrip().startswith("{")) else raw
                        return AgentTurn(
                            reply=clean_reply,
                            actions=[] if used_tool else parsed.actions,
                            done=parsed.done,
                            plan=parsed.plan,
                        )
                    return parse_agent_turn(raw)

            raw = "".join(collected_text).strip()
            if raw:
                return parse_agent_turn(raw)
            raise TimeoutError("Codex turn timed out waiting for completion.")
        finally:
            self._active_turn_id = None

    def close(self) -> None:
        """Cleanly shut down the Codex app-server child process without leaking handles."""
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
        self._thread_id = None
        self._meet_thread_id = None
        self._active_turn_id = None
        self._started_profile = None


def login_codex_profile(codex_home: str = "", command_override: str = "") -> subprocess.Popen[str]:
    """Launch `codex login` for a specific CODEX_HOME profile or container command."""
    cmd = find_codex_command(command_override)
    if not cmd:
        cmd = [str(install_codex_connector())]
    env = dict(os.environ)
    if (codex_home or "").strip():
        Path(codex_home.strip()).mkdir(parents=True, exist_ok=True)
        env["CODEX_HOME"] = codex_home.strip()
    return subprocess.Popen([*cmd, "login"], env=env, text=True)
