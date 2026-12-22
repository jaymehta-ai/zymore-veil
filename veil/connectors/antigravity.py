"""Google Antigravity integration: ConversationService, Python SDK, and agy CLI."""

from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import queue
import re
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable

import httpx

from ..win32.screen import ScreenShot
from ..win32.subprocess_util import no_window_kwargs
from .base import SYSTEM_PROMPT, AgentTurn, ProviderStatus, build_meet_prompt, build_system_prompt, parse_agent_turn

_AGY_MODELS_CACHE: tuple[float, list[dict[str, Any]]] = (0.0, [])
_EFFORT_SUFFIX_RE = re.compile(r"-(?:none|low|medium|high|xhigh|max)$", flags=re.IGNORECASE)


def list_agy_models(force_refresh: bool = False, timeout: float = 8.0) -> list[dict[str, Any]]:
    """Query `agy models` directly so Veil never invents unsupported Antigravity model IDs."""
    global _AGY_MODELS_CACHE
    now = time.monotonic()
    if not force_refresh and _AGY_MODELS_CACHE[1] and (now - _AGY_MODELS_CACHE[0]) < 60.0:
        return list(_AGY_MODELS_CACHE[1])

    cli = find_agy_cli()
    if not cli:
        return []
    try:
        proc = subprocess.run(
            [cli, "models"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            **no_window_kwargs(),
        )
        raw = (proc.stdout or "") + "\n" + (proc.stderr or "")
    except Exception:
        return list(_AGY_MODELS_CACHE[1])

    found: list[dict[str, Any]] = []
    seen: set[str] = set()
    for line in raw.splitlines():
        s = line.strip()
        if not s or "\t" not in s:
            continue
        model_id, label = s.split("\t", 1)
        model_id = model_id.strip()
        label = label.strip()
        if not model_id or model_id in seen or "fetching" in model_id.lower():
            continue
        seen.add(model_id)
        has_baked_effort = bool(_EFFORT_SUFFIX_RE.search(model_id))
        found.append(
            {
                "provider": "antigravity",
                "model": model_id,
                "title": label or model_id,
                "sub": "agy CLI (effort built into model)" if has_baked_effort else "agy CLI",
                "available": True,
                "supports_effort": not has_baked_effort,
            }
        )
    if found:
        _AGY_MODELS_CACHE = (now, found)
    return found


def find_antigravity_app() -> str | None:
    local_app = Path(os.environ.get("LOCALAPPDATA", ""))
    cand = local_app / "Programs" / "antigravity" / "Antigravity.exe"
    return str(cand) if cand.is_file() else None


def find_agy_cli() -> str | None:
    for name in ("agy", "agy.exe", "agy.cmd"):
        found = shutil.which(name)
        if found:
            return found
    local_app = Path(os.environ.get("LOCALAPPDATA", ""))
    for cand in [
        local_app / "agy" / "bin" / "agy.exe",
        local_app / "agy" / "bin" / "agy.cmd",
        local_app / "Programs" / "antigravity" / "agy.exe",
        Path.home() / ".local" / "bin" / "agy.exe",
    ]:
        if cand.is_file():
            return str(cand)
    return None


def has_antigravity_sdk() -> bool:
    try:
        return importlib.util.find_spec("google.antigravity") is not None
    except (ImportError, ModuleNotFoundError, ValueError):
        return False


def has_conversation_service() -> tuple[str, str] | None:
    addr = os.environ.get("ANTIGRAVITY_LS_ADDRESS", "").strip()
    token = os.environ.get("ANTIGRAVITY_CSRF_TOKEN", "").strip()
    if addr and token:
        return addr, token
    return None


class AntigravityConnector:
    """Connects Veil directly to Google Antigravity when installed or active on the system."""

    id = "antigravity"
    name = "Google Antigravity"

    def __init__(
        self,
        mode: str = "auto",
        model: str = "",
        api_key: str = "",
        low_token: bool = True,
        permission_mode: str = "auto",
        agent_name: str = "Veil",
        effort: str = "medium",
        speech_mode: str = "all",
        extra_env: dict[str, str] | None = None,
    ) -> None:
        self.mode = mode  # auto | agy_cli | sdk | conversation_service
        self.model = model
        self.api_key = api_key
        self.low_token = low_token
        self.permission_mode = permission_mode
        self.agent_name = agent_name
        self.effort = (effort or "medium").lower().strip()
        self.speech_mode = speech_mode
        self.extra_env = dict(extra_env or {})
        self._http: httpx.Client | None = None
        self._stream_session: _PersistentAgySession | None = None
        self.on_progress: Callable[[str], None] | None = None
        self.on_stream: Callable[[str], None] | None = None
        self.mcp_native: bool = False
        self.last_backend: str = ""
        self.last_model: str = ""
        self.last_flags: list[str] = []
        self.last_first_event_ms: float | None = None
        self.last_stream_error: str = ""

    def reset_session(self) -> None:
        """Reset conversation context for a new task while keeping connector state clean."""
        if self._stream_session is not None:
            self._stream_session.close()
            self._stream_session = None

    def close(self) -> None:
        self.reset_session()
        if self._http is not None and not self._http.is_closed:
            try:
                self._http.close()
            except Exception:
                pass

    def _client(self) -> httpx.Client:
        if self._http is None or self._http.is_closed:
            self._http = httpx.Client(timeout=30.0)
        return self._http

    def status(self) -> ProviderStatus:
        cs = has_conversation_service()
        sdk = has_antigravity_sdk()
        cli = find_agy_cli()
        app_exe = find_antigravity_app()
        detected: list[str] = []
        if cs:
            detected.append(f"ConversationService ({cs[0]})")
        if sdk:
            detected.append("google-antigravity SDK")
        if cli:
            detected.append(f"agy CLI ({cli})")
        if app_exe:
            detected.append("Antigravity App installed")

        # ConversationService / SDK / agy CLI can execute turns directly.
        if cs or sdk or cli:
            return ProviderStatus(
                id=self.id,
                name=self.name,
                available=True,
                detail="Detected: " + ", ".join(detected),
            )
        if app_exe:
            return ProviderStatus(
                id=self.id,
                name=self.name,
                available=False,
                detail="Antigravity Desktop found; install `agy` CLI or `google-antigravity` SDK (or set GEMINI_API_KEY) for headless turns.",
            )
        return ProviderStatus(
            id=self.id,
            name=self.name,
            available=False,
            detail="Antigravity CLI (`agy`), Python SDK, or active LS not detected.",
        )

    def _choose_backend(self) -> str:
        if self.mode != "auto":
            return self.mode
        if find_agy_cli():
            return "agy_cli"
        if has_antigravity_sdk():
            return "sdk"
        if has_conversation_service():
            return "conversation_service"
        raise RuntimeError(
            "Antigravity is not detected on this system. Install `agy` CLI or `pip install google-antigravity`."
        )

    def answer_meet(self, transcript: str, recent_notes: list[str] | None = None) -> str:
        """Fast text-only Meet / Mock Interview answer using MEET_AGENT.md."""
        backend = self._choose_backend()
        sys_text = build_meet_prompt(self.agent_name)
        notes_ctx = "\n".join(f"- {n}" for n in (recent_notes or [])[-5:])
        prompt_text = (
            f"{sys_text}\n\n"
            + (f"Recent meeting audio:\n{notes_ctx}\n\n" if notes_ctx else "")
            + f"Latest speaker prompt:\n{transcript}\n\nRespond quickly using **Answer:**, **Explanation:**, and **Key Tip:**."
        )
        if backend == "conversation_service":
            return self._run_conversation_service(prompt_text).reply
        if backend == "sdk":
            return self._run_sdk(prompt_text, ScreenShot(1920, 1080, 0, 0, b"", b"")).reply
        return self._run_agy_cli(prompt_text, None).reply

    def plan_step(
        self,
        prompt: str,
        screenshot: ScreenShot,
        controls_text: str,
        history: list[dict[str, str]],
    ) -> AgentTurn:
        """Plan the next desktop/CLI step via Antigravity (skipping redundant system prompt on warm stream turns)."""
        backend = self._choose_backend()
        if self.mcp_native and backend == "agy_cli":
            # Native MCP mode: let agy call veil_* MCP tools & shell directly (6s native speed),
            # returning plain text instead of forcing legacy JSON-action-per-turn wrapping.
            who = (self.agent_name or "Veil").strip()
            quiet_note = (
                " Quiet Mode: reply 'Done.' unless a question is needed."
                if (self.speech_mode or "all").strip().lower() in {"questions_only", "silent"}
                else ""
            )
            sys_text = (
                f"Your name is {who}. You are connected directly to Veil's MCP server (`veil_screenshot`, "
                f"`veil_ui_controls`, `veil_desktop_act`, `veil_cdp_eval`, `veil_call_user`, `veil_notify`, "
                f"`veil_ask_user`, `veil_get_profile`, `veil_memory_*`) plus any other connected MCPs. "
                f"Execute the task directly using your MCP tools and shell in one turn, verify the result, "
                f"and reply concisely in plain text.{quiet_note}"
            )
        else:
            sys_text = build_system_prompt(compact=self.low_token, agent_name=self.agent_name, speech_mode=self.speech_mode)
        hist_slice = history[-12:] if self.low_token else history[-24:]
        hist_text = "\n".join(f"{m['role']}: {m['content']}" for m in hist_slice)
        screen_line = (
            f"Screen: {screenshot.width}x{screenshot.height}\n"
            if screenshot is not None and screenshot.width > 0 and screenshot.height > 0
            else ""
        )
        full_prompt = (
            f"{sys_text}\n\n"
            + (f"Recent context:\n{hist_text}\n\n" if hist_text else "")
            + f"{controls_text}\n"
            + screen_line
            + f"User request: {prompt}"
        )
        # Compact delta prompt used when the persistent agy stream-json session already received sys_text.
        delta_prompt = f"{controls_text}\n{screen_line}User request: {prompt}"

        if backend == "conversation_service":
            self.last_backend = "conversation_service"
            self.last_model = self.model or "flash"
            self.last_flags = []
            return self._run_conversation_service(full_prompt)
        if backend == "sdk":
            self.last_backend = "sdk"
            self.last_model = self.model or ""
            self.last_flags = []
            return self._run_sdk(full_prompt, screenshot)
        if backend == "agy_cli":
            return self._run_agy_cli(full_prompt, screenshot, delta_prompt=delta_prompt)
        raise RuntimeError(f"Unknown Antigravity backend mode: {backend}")

    def warmup(self) -> None:
        """Pre-start the persistent agy stream-json process so the first user turn is fast."""
        if self._choose_backend() != "agy_cli":
            return
        cli = find_agy_cli()
        if not cli:
            return
        try:
            extra_flags = self._build_agy_flags()
            ws_dir = (getattr(self, "workspace_dir", "") or "").strip()
            sig = (cli, tuple(extra_flags), tuple(sorted(self.extra_env.items())), ws_dir)
            if self._stream_session is None or self._stream_session.signature != sig:
                if self._stream_session is not None:
                    self._stream_session.close()
                self._stream_session = _PersistentAgySession(
                    cli, extra_flags, extra_env=self.extra_env, workspace_dir=ws_dir
                )
            self._stream_session._ensure_started()
        except Exception:
            pass

    def interrupt(self) -> None:
        """Cancel an in-flight Antigravity turn immediately."""
        if self._stream_session is not None:
            self._stream_session.interrupt()

    def _run_conversation_service(self, prompt_text: str) -> AgentTurn:
        conn = has_conversation_service()
        if not conn:
            raise RuntimeError("ANTIGRAVITY_LS_ADDRESS / ANTIGRAVITY_CSRF_TOKEN not set.")
        addr, csrf = conn
        headers = {
            "Content-Type": "application/json",
            "Connect-Protocol-Version": "1",
            "x-antigravity-csrf-token": csrf,
        }
        base = f"http://{addr}/product.v1.ConversationService"
        body: dict[str, Any] = {
            "title": "Veil desktop command",
            "model": self.model or "flash",
            "tags": ["veil"],
            "prompt": [{"text": prompt_text}],
        }
        proj_id = os.environ.get("ANTIGRAVITY_PROJECT_ID", "").strip()
        if proj_id:
            body["projectId"] = proj_id

        client = self._client()
        created = client.post(f"{base}/CreateConversation", headers=headers, json=body)
        created.raise_for_status()
        conv = created.json().get("conversation") or {}
        conv_id = conv.get("id")
        if not conv_id:
            raise RuntimeError("Antigravity ConversationService did not return a conversation id.")

        deadline = time.monotonic() + 45.0
        while time.monotonic() < deadline:
            poll = client.post(
                f"{base}/GetConversation",
                headers=headers,
                json={"conversationId": conv_id},
            )
            poll.raise_for_status()
            state = (poll.json().get("conversation") or {}).get("state") or {}
            run_state = state.get("runState", "")
            if run_state == "RUN_STATE_IDLE":
                summary = str(state.get("summary") or "Sent task to Antigravity.")
                return parse_agent_turn(summary)
            time.sleep(0.35)

        return AgentTurn(reply="Antigravity is working on your request in the active workspace.", done=True)

    def _run_sdk(self, prompt_text: str, screenshot: ScreenShot) -> AgentTurn:
        from google.antigravity import Agent, LocalAgentConfig

        key = self.api_key or os.environ.get("GEMINI_API_KEY", "").strip()
        sys_prompt = build_system_prompt(compact=self.low_token, agent_name=self.agent_name)
        kwargs: dict[str, Any] = {"system_instructions": sys_prompt}
        if key:
            kwargs["api_key"] = key
        if self.model:
            kwargs["model"] = self.model

        async def _ask() -> str:
            cfg = LocalAgentConfig(**kwargs)
            async with Agent(cfg) as agent:
                resp = await agent.chat(prompt_text)
                chunks: list[str] = []
                async for tok in resp:
                    chunks.append(str(tok))
                return "".join(chunks)

        raw = asyncio.run(_ask())
        return parse_agent_turn(raw)

    def _build_agy_flags(self) -> list[str]:
        flags: list[str] = []
        model_arg = (self.model or "").strip()
        # Validate against live `agy models` so legacy aliases ("flash"/"pro") never crash agy CLI.
        if model_arg:
            discovered = list_agy_models(force_refresh=False)
            if discovered and all(m["model"] != model_arg for m in discovered):
                want_low = model_arg.lower()
                eff_low = (self.effort or "medium").lower().replace("extra_high", "xhigh")
                matched = next(
                    (
                        m["model"]
                        for m in discovered
                        if want_low in m["model"].lower() and m["model"].lower().endswith(f"-{eff_low}")
                    ),
                    None,
                ) or next(
                    (m["model"] for m in discovered if want_low in m["model"].lower()),
                    None,
                )
                model_arg = matched or ""

        effort_map = {"low": "low", "medium": "medium", "high": "high", "extra_high": "xhigh", "xhigh": "xhigh"}
        if self.low_token and self.effort == "medium":
            cli_effort = "low"
        else:
            cli_effort = effort_map.get(self.effort, "low" if self.low_token else "medium")
        if model_arg:
            flags.extend(["--model", model_arg])
            # CRITICAL: agy rejects --effort when the chosen model ID already encodes effort (e.g. -high/-medium/-low/-xhigh).
            if not _EFFORT_SUFFIX_RE.search(model_arg):
                flags.extend(["--effort", cli_effort])
        else:
            flags.extend(["--effort", cli_effort])

        if self.permission_mode == "request_review":
            flags.extend(["--mode", "plan"])
        else:
            # Headless stream-json cannot answer interactive CLI approval prompts (which caused 300s hangs).
            # Veil's MCP bridge still enforces Veil's risky-action confirmation dialog in Auto mode.
            flags.extend(["--mode", "accept-edits", "--dangerously-skip-permissions"])
        return flags

    def _run_agy_cli(
        self,
        prompt_text: str,
        screenshot: ScreenShot | None = None,
        *,
        delta_prompt: str = "",
    ) -> AgentTurn:
        cli = find_agy_cli()
        if not cli:
            raise RuntimeError("agy CLI is not installed on PATH.")
        tmp_img: str | None = None
        img_note = ""
        if screenshot is not None and screenshot.jpeg_bytes:
            try:
                fd, tmp_img = tempfile.mkstemp(prefix="veil_screen_", suffix=".jpg")
                with os.fdopen(fd, "wb") as f:
                    f.write(screenshot.jpeg_bytes)
                img_note = f"\n[Current screenshot image file for inspection: {tmp_img}]"
            except OSError:
                tmp_img = None

        full_prompt = f"{prompt_text}{img_note}"
        warm_prompt = f"{delta_prompt or prompt_text}{img_note}"

        extra_flags = self._build_agy_flags()
        self.last_flags = list(extra_flags)
        self.last_model = (
            extra_flags[extra_flags.index("--model") + 1]
            if "--model" in extra_flags and extra_flags.index("--model") + 1 < len(extra_flags)
            else ""
        )
        self.last_first_event_ms = None
        self.last_stream_error = ""
        ws_dir = (getattr(self, "workspace_dir", "") or "").strip()
        try:
            # Prefer persistent stream-json session so agy keeps full conversation context across turns.
            sig = (cli, tuple(extra_flags), tuple(sorted(self.extra_env.items())), ws_dir)
            if self._stream_session is None or self._stream_session.signature != sig:
                if self._stream_session is not None:
                    self._stream_session.close()
                self._stream_session = _PersistentAgySession(
                    cli, extra_flags, extra_env=self.extra_env, workspace_dir=ws_dir
                )
            try:
                # Only send the full system prompt + history on the first turn of a session.
                turn_payload = warm_prompt if self._stream_session.primed else full_prompt
                raw_reply, first_ev_ms = self._stream_session.send_turn(
                    turn_payload,
                    timeout=300.0,
                    on_event=self.on_progress,
                    on_stream=self.on_stream,
                )
                self.last_first_event_ms = first_ev_ms
                if raw_reply.strip():
                    self._stream_session.primed = True
                    self.last_backend = "agy_cli_stream"
                    return parse_agent_turn(raw_reply)
                self.last_stream_error = "Persistent agy stream-json returned an empty response."
            except Exception as exc:
                self.last_stream_error = str(exc)
                if self.on_progress:
                    self.on_progress(f"Antigravity stream fallback ({type(exc).__name__}): {str(exc)[:100]}")
                if self._stream_session is not None:
                    self._stream_session.close()
                    self._stream_session = None

            self.last_backend = "agy_cli_oneshot"
            t0 = time.monotonic()
            args = [cli, "-p", full_prompt, "--disable-slash-commands", "--output-format", "text", *extra_flags]
            cwd_arg = ws_dir if (ws_dir and os.path.isdir(ws_dir)) else None
            proc = subprocess.run(
                args,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=300,
                cwd=cwd_arg,
                env=({**os.environ, **self.extra_env} if self.extra_env else None),
                **no_window_kwargs(),
            )
            self.last_first_event_ms = round((time.monotonic() - t0) * 1000.0, 1)
            if proc.returncode != 0:
                err = (proc.stderr or proc.stdout or "").strip()
                raise RuntimeError(f"agy CLI returned {proc.returncode}: {err[:240]}")
            return parse_agent_turn(proc.stdout)
        finally:
            if tmp_img and os.path.exists(tmp_img):
                try:
                    os.remove(tmp_img)
                except OSError:
                    pass


class _PersistentAgySession:
    """Long-lived `agy --input-format stream-json --output-format stream-json` process."""

    def __init__(
        self,
        cli_path: str,
        extra_flags: list[str],
        extra_env: dict[str, str] | None = None,
        workspace_dir: str = "",
    ) -> None:
        self.cli_path = cli_path
        self.extra_flags = list(extra_flags)
        self.extra_env = dict(extra_env or {})
        self.workspace_dir = (workspace_dir or "").strip()
        self.signature = (cli_path, tuple(extra_flags), tuple(sorted(self.extra_env.items())), self.workspace_dir)
        self.primed = False
        self._aborted = False
        self._proc: subprocess.Popen[str] | None = None
        self._lines: queue.Queue[str | None] = queue.Queue()
        self._lock = threading.Lock()
        self._reader_thread: threading.Thread | None = None

    def _ensure_started(self) -> subprocess.Popen[str]:
        if self._proc is not None and self._proc.poll() is None:
            return self._proc
        self._lines = queue.Queue()
        self.primed = False
        self._aborted = False
        cmd = [
            self.cli_path,
            "-p",
            "",
            "--disable-slash-commands",
            "--input-format",
            "stream-json",
            "--output-format",
            "stream-json",
            *self.extra_flags,
        ]
        cwd_arg = self.workspace_dir if (self.workspace_dir and os.path.isdir(self.workspace_dir)) else None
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
        proc = self._proc

        def _read_stdout() -> None:
            try:
                assert proc.stdout is not None
                for line in proc.stdout:
                    self._lines.put(line)
            finally:
                self._lines.put(None)

        def _drain_stderr() -> None:
            # Always drain stderr so the 4 KB Windows pipe buffer never fills and deadlocks agy.
            try:
                if proc.stderr is not None:
                    for _ in proc.stderr:
                        pass
            except Exception:
                pass

        self._reader_thread = threading.Thread(target=_read_stdout, daemon=True)
        self._reader_thread.start()
        threading.Thread(target=_drain_stderr, daemon=True).start()
        return self._proc

    def interrupt(self) -> None:
        """Abort the active stream turn immediately by terminating the running agy process."""
        self._aborted = True
        self._lines.put(None)
        self.close()

    @staticmethod
    def _extract_assistant_text(event: dict[str, Any]) -> str:
        msg = event.get("message")
        if isinstance(msg, dict):
            content = msg.get("content")
            if isinstance(content, list):
                parts: list[str] = []
                for item in content:
                    if isinstance(item, dict) and item.get("type") == "text" and item.get("text"):
                        parts.append(str(item["text"]))
                if parts:
                    return "\n".join(parts)
            elif isinstance(content, str) and content.strip():
                return content
        if isinstance(event.get("result"), str):
            return str(event["result"])
        return ""

    def send_turn(
        self,
        prompt_text: str,
        timeout: float = 300.0,
        on_event: Callable[[str], None] | None = None,
        on_stream: Callable[[str], None] | None = None,
    ) -> tuple[str, float | None]:
        with self._lock:
            proc = self._ensure_started()
            assert proc.stdin is not None
            t0 = time.monotonic()
            first_event_ms: float | None = None
            payload = json.dumps({"type": "user", "message": {"role": "user", "content": prompt_text}})
            proc.stdin.write(payload + "\n")
            proc.stdin.flush()

            deadline = time.monotonic() + timeout
            chunks: list[str] = []
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("Timed out waiting for persistent agy stream-json turn.")
                try:
                    raw_line = self._lines.get(timeout=min(remaining, 1.0))
                except queue.Empty:
                    if proc.poll() is not None:
                        break
                    continue
                if raw_line is None:
                    break
                s = raw_line.strip()
                if not s:
                    continue
                if first_event_ms is None:
                    first_event_ms = round((time.monotonic() - t0) * 1000.0, 1)
                try:
                    ev = json.loads(s)
                except json.JSONDecodeError:
                    chunks.append(s)
                    if on_stream:
                        try:
                            on_stream(s + "\n")
                        except Exception:
                            pass
                    continue
                if not isinstance(ev, dict):
                    continue
                ev_type = str(ev.get("type") or "").lower()
                if ev_type == "error":
                    raise RuntimeError(str(ev.get("error") or ev.get("message") or "agy stream-json error"))
                if ev_type == "assistant":
                    txt = self._extract_assistant_text(ev)
                    if txt:
                        chunks.append(txt)
                        if on_stream:
                            try:
                                on_stream(txt)
                            except Exception:
                                pass
                        if on_event:
                            try:
                                on_event(f"Antigravity: {txt.splitlines()[0][:96]}")
                            except Exception:
                                pass
                elif ev_type == "result":
                    if ev.get("is_error"):
                        raise RuntimeError(str(ev.get("result") or "agy stream-json result error"))
                    res_txt = self._extract_assistant_text(ev)
                    if res_txt:
                        return res_txt, first_event_ms
                    return "\n".join(chunks), first_event_ms
            return "\n".join(chunks), first_event_ms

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
