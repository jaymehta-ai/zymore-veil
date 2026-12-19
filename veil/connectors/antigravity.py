"""Google Antigravity integration: ConversationService, Python SDK, and agy CLI."""

from __future__ import annotations

import asyncio
import importlib.util
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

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
    ) -> None:
        self.mode = mode  # auto | agy_cli | sdk | conversation_service
        self.model = model
        self.api_key = api_key
        self.low_token = low_token
        self.permission_mode = permission_mode
        self.agent_name = agent_name
        self.effort = (effort or "medium").lower().strip()
        self._http: httpx.Client | None = None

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
        backend = self._choose_backend()
        sys_text = build_system_prompt(compact=self.low_token, agent_name=self.agent_name)
        hist_slice = history[-12:] if self.low_token else history[-24:]
        hist_text = "\n".join(f"{m['role']}: {m['content']}" for m in hist_slice)
        screen_line = (
            f"Screen: {screenshot.width}x{screenshot.height}\n"
            if screenshot is not None and screenshot.width > 0 and screenshot.height > 0
            else ""
        )
        base_prompt = (
            f"{sys_text}\n\n"
            + (f"Recent context:\n{hist_text}\n\n" if hist_text else "")
            + f"{controls_text}\n"
            + screen_line
            + f"User request: {prompt}"
        )

        if backend == "conversation_service":
            return self._run_conversation_service(base_prompt)
        if backend == "sdk":
            return self._run_sdk(base_prompt, screenshot)
        if backend == "agy_cli":
            return self._run_agy_cli(base_prompt, screenshot)
        raise RuntimeError(f"Unknown Antigravity backend mode: {backend}")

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

    def _run_agy_cli(self, prompt_text: str, screenshot: ScreenShot | None = None) -> AgentTurn:
        cli = find_agy_cli()
        if not cli:
            raise RuntimeError("agy CLI is not installed on PATH.")
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        tmp_img: str | None = None
        full_prompt = prompt_text
        if screenshot is not None and screenshot.jpeg_bytes:
            try:
                fd, tmp_img = tempfile.mkstemp(prefix="veil_screen_", suffix=".jpg")
                with os.fdopen(fd, "wb") as f:
                    f.write(screenshot.jpeg_bytes)
                full_prompt = f"{prompt_text}\n[Current screenshot image file for inspection: {tmp_img}]"
            except OSError:
                tmp_img = None
        args = [cli, "-p", full_prompt, "--disable-slash-commands", "--output-format", "text"]
        model_arg = (self.model or "").strip()
        # Validate against live `agy models` so legacy aliases ("flash"/"pro") never crash agy CLI.
        if model_arg:
            discovered = list_agy_models(force_refresh=False)
            if discovered and all(m["model"] != model_arg for m in discovered):
                # Prefer matching family + requested effort if present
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

        if model_arg:
            args.extend(["--model", model_arg])
            # CRITICAL: agy rejects --effort when the chosen model ID already encodes effort (e.g. -high/-medium/-low/-xhigh).
            if not _EFFORT_SUFFIX_RE.search(model_arg):
                effort_map = {"low": "low", "medium": "medium", "high": "high", "extra_high": "xhigh", "xhigh": "xhigh"}
                cli_effort = effort_map.get(self.effort, "low" if self.low_token else "medium")
                args.extend(["--effort", cli_effort])
        else:
            effort_map = {"low": "low", "medium": "medium", "high": "high", "extra_high": "xhigh", "xhigh": "xhigh"}
            cli_effort = effort_map.get(self.effort, "low" if self.low_token else "medium")
            args.extend(["--effort", cli_effort])

        if self.permission_mode == "turbo":
            args.append("--dangerously-skip-permissions")
        elif self.permission_mode == "request_review":
            args.extend(["--mode", "plan"])
        else:
            args.extend(["--mode", "auto"])
        try:
            proc = subprocess.run(
                args,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=90,
                **no_window_kwargs(),
            )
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
