"""Unified Native CLI & API Runners: agy, Codex, Claude, OpenCode (with live ms streaming & native CLI voice launch)."""

from __future__ import annotations

import json
import os
import platform
import queue
import re
import shlex
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import httpx

from ..win32.subprocess_util import no_window_kwargs

_EFFORT_SUFFIX_RE = re.compile(r"-(?:none|low|medium|high|xhigh|max)$", flags=re.IGNORECASE)
_MODELS_CACHE: tuple[float, list[dict[str, Any]]] = (0.0, [])

# Native voice presets supported by CLI voice modes (Antigravity / Codex).
CLI_VOICE_PRESETS: dict[str, list[dict[str, str]]] = {
    "antigravity": [
        {"id": "default", "label": "Antigravity Native Voice (Interactive)"},
        {"id": "jarvis", "label": "Jarvis / Friday Persona"},
    ],
    "codex": [
        {"id": "default", "label": "Codex Native Voice (Interactive)"},
        {"id": "alloy", "label": "Alloy (Balanced)"},
        {"id": "ash", "label": "Ash (Crisp Male)"},
        {"id": "coral", "label": "Coral (Warm Female)"},
        {"id": "onyx", "label": "Onyx (Deep Jarvis)"},
    ],
}


@dataclass(frozen=True)
class CLIStatus:
    id: str
    name: str
    available: bool
    detail: str
    supports_native_voice: bool = False


def find_cli(names: tuple[str, ...], extra_paths: list[Path] | None = None) -> str | None:
    for name in names:
        hit = shutil.which(name)
        if hit:
            return hit
    for cand in (extra_paths or []):
        if cand.is_file():
            return str(cand)
    return None


def find_agy_cli() -> str | None:
    local_app = Path(os.environ.get("LOCALAPPDATA", ""))
    return find_cli(
        ("agy", "agy.exe", "agy.cmd"),
        [
            local_app / "agy" / "bin" / "agy.exe",
            local_app / "agy" / "bin" / "agy.cmd",
            local_app / "Programs" / "antigravity" / "agy.exe",
            Path.home() / ".local" / "bin" / "agy.exe",
        ],
    )


def find_codex_command(command_override: str = "") -> list[str] | None:
    if (command_override or "").strip():
        return shlex.split(command_override.strip(), posix=False)
    which = shutil.which("codex")
    if which:
        return [which]
    appdata = Path(os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming")))
    npm_js = appdata / "npm" / "node_modules" / "@openai" / "codex" / "bin" / "codex.js"
    if npm_js.is_file():
        return [shutil.which("node") or "node", str(npm_js)]
    arch_dir = "windows-aarch64" if platform.machine().lower() in {"arm64", "aarch64"} else "windows-x86_64"
    for editor_dir in (".vscode", ".vscode-insiders", ".cursor", ".windsurf"):
        ext_root = Path.home() / editor_dir / "extensions"
        if ext_root.is_dir():
            matches = sorted(ext_root.glob(f"openai.chatgpt-*/bin/{arch_dir}/codex.exe"), reverse=True)
            if matches:
                return [str(matches[0])]
    return None


def find_claude_cli() -> str | None:
    home = Path.home()
    appdata = Path(os.environ.get("APPDATA", str(home / "AppData" / "Roaming")))
    return find_cli(
        ("claude", "claude.exe", "claude.cmd"),
        [appdata / "npm" / "claude.cmd", home / ".local" / "bin" / "claude.exe"],
    )


def find_opencode_cli() -> str | None:
    home = Path.home()
    appdata = Path(os.environ.get("APPDATA", str(home / "AppData" / "Roaming")))
    return find_cli(
        ("opencode", "opencode.exe", "opencode.cmd"),
        [appdata / "npm" / "opencode.cmd", home / ".opencode" / "bin" / "opencode.exe"],
    )


def detect_providers(config: Any | None = None) -> list[CLIStatus]:
    """Detect all locally installed CLIs and optional configured API keys."""
    cmd_override = getattr(config, "codex_command_override", "") if config is not None else ""
    agy = find_agy_cli()
    codex = find_codex_command(cmd_override)
    claude = find_claude_cli()
    opencode = find_opencode_cli()

    def _has_key(prov: str) -> bool:
        if config is not None and hasattr(config, "resolve_api_key"):
            return bool(config.resolve_api_key(prov))
        return False

    return [
        CLIStatus("antigravity", "Antigravity (agy CLI)", bool(agy), agy or "Install agy CLI", supports_native_voice=True),
        CLIStatus("codex", "Codex CLI (ChatGPT)", bool(codex), " ".join(codex) if codex else "Install @openai/codex", supports_native_voice=True),
        CLIStatus("claude_cli", "Claude CLI", bool(claude), claude or "Install @anthropic-ai/claude-code"),
        CLIStatus("opencode_cli", "OpenCode CLI", bool(opencode), opencode or "Install opencode"),
        CLIStatus("gemini", "Gemini API", _has_key("gemini"), "API Key configured" if _has_key("gemini") else "Optional API key"),
        CLIStatus("openai", "OpenAI API", _has_key("openai"), "API Key configured" if _has_key("openai") else "Optional API key"),
        CLIStatus("openrouter", "OpenRouter API", _has_key("openrouter"), "API Key configured" if _has_key("openrouter") else "Optional API key"),
        CLIStatus("ollama", "Ollama (Local)", True, getattr(config, "ollama_url", "http://127.0.0.1:11434") if config else "http://127.0.0.1:11434"),
    ]


def list_all_models(force_refresh: bool = False) -> list[dict[str, Any]]:
    """Query live models from installed CLIs (`agy models`, `opencode models`) with a 60s cache."""
    global _MODELS_CACHE
    now = time.monotonic()
    if not force_refresh and _MODELS_CACHE[1] and (now - _MODELS_CACHE[0]) < 60.0:
        return list(_MODELS_CACHE[1])

    models: list[dict[str, Any]] = []
    agy = find_agy_cli()
    if agy:
        try:
            proc = subprocess.run([agy, "models"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=8, **no_window_kwargs())
            for line in ((proc.stdout or "") + "\n" + (proc.stderr or "")).splitlines():
                if "\t" not in line:
                    continue
                mid, title = (p.strip() for p in line.split("\t", 1))
                if mid and "fetching" not in mid.lower():
                    baked = bool(_EFFORT_SUFFIX_RE.search(mid))
                    models.append({"provider": "antigravity", "model": mid, "title": title or mid, "sub": "agy CLI", "supports_effort": not baked})
        except Exception:
            pass

    opencode = find_opencode_cli()
    if opencode:
        try:
            proc = subprocess.run([opencode, "models"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=8, **no_window_kwargs())
            for line in (proc.stdout or "").splitlines():
                tok = line.strip().split()[0] if line.strip() else ""
                if "/" in tok:
                    models.append({"provider": "opencode_cli", "model": tok, "title": tok, "sub": "OpenCode CLI", "supports_effort": False})
        except Exception:
            pass

    if models:
        _MODELS_CACHE = (now, list(models))
    return models


def launch_native_cli_voice(provider_id: str, workspace_dir: str = "", preset: str = "default", agent_name: str = "Veil") -> str:
    """Open the CLI's own native interactive voice/conversation session in a clean terminal attached to Veil MCP."""
    cwd = workspace_dir if (workspace_dir and os.path.isdir(workspace_dir)) else None
    pid = (provider_id or "antigravity").lower().strip()
    if pid in {"auto", "antigravity"}:
        agy = find_agy_cli()
        if agy:
            prompt = (
                f"You are {agent_name}, connected to Veil's MCP tools. "
                + (f"Use voice style: {preset}. " if preset and preset != "default" else "")
                + "Ready for live interactive voice conversation."
            )
            subprocess.Popen(
                ["cmd", "/c", "start", f"{agent_name} · Antigravity Voice", agy, "-i", prompt, "--mode", "accept-edits", "--dangerously-skip-permissions"],
                cwd=cwd,
            )
            return f"Launched native Antigravity CLI session ({preset})."
    if pid in {"auto", "codex"}:
        codex = find_codex_command()
        if codex:
            subprocess.Popen(["cmd", "/c", "start", f"{agent_name} · Codex Voice", *codex], cwd=cwd)
            return f"Launched native Codex CLI session ({preset})."
    return "No native voice CLI (agy or codex) detected on PATH."


class AgyRunner:
    """Persistent `agy --input-format stream-json --output-format stream-json` runner with live token streaming."""

    id = "antigravity"
    name = "Antigravity (agy CLI)"

    def __init__(self, model: str = "", effort: str = "low", permission_mode: str = "auto", workspace_dir: str = "", extra_env: dict[str, str] | None = None) -> None:
        self.model = model
        self.effort = effort or "low"
        self.permission_mode = permission_mode or "auto"
        self.workspace_dir = workspace_dir or ""
        self.extra_env = dict(extra_env or {})
        self._proc: subprocess.Popen[str] | None = None
        self._lines: queue.Queue[str | None] = queue.Queue()
        self._lock = threading.Lock()
        self._sig: tuple[Any, ...] | None = None
        self._primed = False
        self._aborted = False

    def _build_flags(self) -> list[str]:
        flags: list[str] = []
        if self.model:
            flags.extend(["--model", self.model])
            if not _EFFORT_SUFFIX_RE.search(self.model):
                flags.extend(["--effort", self.effort])
        else:
            flags.extend(["--effort", self.effort])
        if self.permission_mode == "request_review":
            flags.extend(["--mode", "plan"])
        else:
            flags.extend(["--mode", "accept-edits", "--dangerously-skip-permissions"])
        return flags

    def _ensure_started(self) -> subprocess.Popen[str]:
        cli = find_agy_cli()
        if not cli:
            raise RuntimeError("agy CLI is not installed on PATH.")
        flags = self._build_flags()
        sig = (cli, tuple(flags), self.workspace_dir, tuple(sorted(self.extra_env.items())))
        if self._proc is not None and self._proc.poll() is None and self._sig == sig:
            return self._proc
        self.close()
        self._sig = sig
        self._primed = False
        self._aborted = False
        self._lines = queue.Queue()
        cmd = [cli, "-p", "", "--input-format", "stream-json", "--output-format", "stream-json", *flags]
        cwd = self.workspace_dir if (self.workspace_dir and os.path.isdir(self.workspace_dir)) else None
        env = {**os.environ, **self.extra_env} if self.extra_env else None
        self._proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            cwd=cwd,
            env=env,
            **no_window_kwargs(),
        )
        proc = self._proc

        def _read_out() -> None:
            try:
                assert proc.stdout is not None
                for ln in proc.stdout:
                    self._lines.put(ln)
            finally:
                self._lines.put(None)

        def _drain_err() -> None:
            try:
                if proc.stderr is not None:
                    for _ in proc.stderr:
                        pass
            except Exception:
                pass

        threading.Thread(target=_read_out, daemon=True).start()
        threading.Thread(target=_drain_err, daemon=True).start()
        return self._proc

    @staticmethod
    def _extract_text(ev: dict[str, Any]) -> str:
        msg = ev.get("message")
        if isinstance(msg, dict):
            content = msg.get("content")
            if isinstance(content, list):
                parts = [str(i["text"]) for i in content if isinstance(i, dict) and i.get("type") == "text" and i.get("text")]
                if parts:
                    return "\n".join(parts)
            elif isinstance(content, str) and content.strip():
                return content
        return str(ev["result"]) if isinstance(ev.get("result"), str) else ""

    def run_turn(
        self,
        prompt: str,
        *,
        brief: str = "",
        on_stream: Callable[[str], None] | None = None,
        on_status: Callable[[str], None] | None = None,
        timeout: float = 300.0,
    ) -> str:
        with self._lock:
            proc = self._ensure_started()
            assert proc.stdin is not None
            payload_text = f"{brief}\n\n{prompt}".strip() if (brief and not self._primed) else prompt
            proc.stdin.write(json.dumps({"type": "user", "message": {"role": "user", "content": payload_text}}) + "\n")
            proc.stdin.flush()

            deadline = time.monotonic() + timeout
            chunks: list[str] = []
            while True:
                if self._aborted:
                    return "Stopped."
                rem = deadline - time.monotonic()
                if rem <= 0:
                    raise TimeoutError("Timed out waiting for agy CLI.")
                try:
                    raw = self._lines.get(timeout=min(rem, 0.5))
                except queue.Empty:
                    if proc.poll() is not None:
                        break
                    continue
                if raw is None:
                    break
                s = raw.strip()
                if not s:
                    continue
                try:
                    ev = json.loads(s)
                except json.JSONDecodeError:
                    chunks.append(s)
                    if on_stream:
                        on_stream(s + "\n")
                    continue
                if not isinstance(ev, dict):
                    continue
                et = str(ev.get("type") or "").lower()
                if et == "error":
                    raise RuntimeError(str(ev.get("error") or ev.get("message") or "agy error"))
                if et == "assistant":
                    txt = self._extract_text(ev)
                    if txt:
                        chunks.append(txt)
                        if on_stream:
                            on_stream(txt)
                        if on_status:
                            on_status(f"agy: {txt.splitlines()[0][:80]}")
                elif et == "result":
                    self._primed = True
                    if ev.get("is_error"):
                        raise RuntimeError(str(ev.get("result") or "agy result error"))
                    res = self._extract_text(ev)
                    return res or "\n".join(chunks)
            self._primed = True
            return "\n".join(chunks)

    def interrupt(self) -> None:
        self._aborted = True
        self._lines.put(None)
        self.close()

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
                proc.wait(timeout=1.5)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass


class CodexRunner:
    """Clean Codex CLI (`codex exec` / custom command) runner with live stdout streaming."""

    id = "codex"
    name = "Codex CLI (ChatGPT)"

    def __init__(self, model: str = "", command_override: str = "", codex_home: str = "", workspace_dir: str = "", extra_env: dict[str, str] | None = None) -> None:
        self.model = model
        self.command_override = command_override or ""
        self.codex_home = codex_home or ""
        self.workspace_dir = workspace_dir or ""
        self.extra_env = dict(extra_env or {})
        self._proc: subprocess.Popen[str] | None = None

    def run_turn(
        self,
        prompt: str,
        *,
        brief: str = "",
        on_stream: Callable[[str], None] | None = None,
        on_status: Callable[[str], None] | None = None,
        timeout: float = 300.0,
    ) -> str:
        base_cmd = find_codex_command(self.command_override)
        if not base_cmd:
            raise RuntimeError("Codex CLI not found. Install @openai/codex or set Custom Codex Command in Settings.")
        full_prompt = f"{brief}\n\n{prompt}".strip() if brief else prompt
        args = [*base_cmd, "exec", "--skip-git-repo-check"]
        if self.model:
            args.extend(["-m", self.model])
        args.append(full_prompt)
        cwd = self.workspace_dir if (self.workspace_dir and os.path.isdir(self.workspace_dir)) else None
        env = dict(os.environ)
        env.update(self.extra_env)
        if self.codex_home:
            env["CODEX_HOME"] = self.codex_home
        self._proc = subprocess.Popen(
            args,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            cwd=cwd,
            env=env,
            **no_window_kwargs(),
        )
        out_lines: list[str] = []
        assert self._proc.stdout is not None
        for line in self._proc.stdout:
            out_lines.append(line)
            if on_stream:
                on_stream(line)
            if on_status and line.strip():
                on_status(f"Codex: {line.strip()[:80]}")
        self._proc.wait(timeout=timeout)
        return "".join(out_lines).strip()

    def interrupt(self) -> None:
        if self._proc is not None and self._proc.poll() is None:
            try:
                self._proc.terminate()
            except Exception:
                pass

    def close(self) -> None:
        self.interrupt()


class GenericCLIRunner:
    """Streaming native runner for Claude CLI (`claude -p`) and OpenCode CLI (`opencode run`)."""

    def __init__(self, provider_id: str, model: str = "", workspace_dir: str = "", extra_env: dict[str, str] | None = None) -> None:
        self.id = provider_id
        self.name = "Claude CLI" if provider_id == "claude_cli" else "OpenCode CLI"
        self.model = model
        self.workspace_dir = workspace_dir or ""
        self.extra_env = dict(extra_env or {})
        self._proc: subprocess.Popen[str] | None = None

    def run_turn(
        self,
        prompt: str,
        *,
        brief: str = "",
        on_stream: Callable[[str], None] | None = None,
        on_status: Callable[[str], None] | None = None,
        timeout: float = 300.0,
    ) -> str:
        full_prompt = f"{brief}\n\n{prompt}".strip() if brief else prompt
        if self.id == "claude_cli":
            cli = find_claude_cli()
            if not cli:
                raise RuntimeError("Claude CLI not found on PATH.")
            args = [cli, "-p", full_prompt]
            if self.model:
                args.extend(["--model", self.model])
        else:
            cli = find_opencode_cli()
            if not cli:
                raise RuntimeError("OpenCode CLI not found on PATH.")
            args = [cli, "run"]
            if self.model:
                args.extend(["--model", self.model])
            args.append(full_prompt)

        cwd = self.workspace_dir if (self.workspace_dir and os.path.isdir(self.workspace_dir)) else None
        env = {**os.environ, **self.extra_env} if self.extra_env else None
        self._proc = subprocess.Popen(
            args,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            cwd=cwd,
            env=env,
            **no_window_kwargs(),
        )
        lines: list[str] = []
        assert self._proc.stdout is not None
        for line in self._proc.stdout:
            lines.append(line)
            if on_stream:
                on_stream(line)
            if on_status and line.strip():
                on_status(f"{self.name}: {line.strip()[:80]}")
        self._proc.wait(timeout=timeout)
        return "".join(lines).strip()

    def interrupt(self) -> None:
        if self._proc is not None and self._proc.poll() is None:
            try:
                self._proc.terminate()
            except Exception:
                pass

    def close(self) -> None:
        self.interrupt()


class APIRunner:
    """Optional API runner for Gemini, OpenAI, OpenRouter, and Ollama users without a local CLI."""

    def __init__(self, provider_id: str, api_key: str = "", model: str = "", ollama_url: str = "http://127.0.0.1:11434") -> None:
        self.id = provider_id
        self.name = f"{provider_id.title()} API"
        self.api_key = api_key
        self.model = model
        self.ollama_url = ollama_url.rstrip("/")

    def run_turn(
        self,
        prompt: str,
        *,
        brief: str = "",
        on_stream: Callable[[str], None] | None = None,
        on_status: Callable[[str], None] | None = None,
        timeout: float = 90.0,
    ) -> str:
        messages = []
        if brief:
            messages.append({"role": "system", "content": brief})
        messages.append({"role": "user", "content": prompt})

        if self.id == "ollama":
            url = f"{self.ollama_url}/v1/chat/completions"
            model = self.model or "qwen2.5vl:7b"
            headers = {"Content-Type": "application/json"}
            client_kw: dict[str, Any] = {"timeout": timeout, "trust_env": False}
        elif self.id == "gemini":
            url = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
            model = self.model or "gemini-2.5-flash"
            headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
            client_kw = {"timeout": timeout}
        elif self.id == "openrouter":
            url = "https://openrouter.ai/api/v1/chat/completions"
            model = self.model or "google/gemini-2.5-flash"
            headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
            client_kw = {"timeout": timeout}
        else:
            url = "https://api.openai.com/v1/chat/completions"
            model = self.model or "gpt-4o-mini"
            headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
            client_kw = {"timeout": timeout}

        with httpx.Client(**client_kw) as client:
            resp = client.post(url, headers=headers, json={"model": model, "messages": messages})
            resp.raise_for_status()
            data = resp.json()
            text = str((((data.get("choices") or [{}])[0].get("message") or {}).get("content")) or "").strip()
            if on_stream and text:
                on_stream(text)
            return text

    def interrupt(self) -> None:
        pass

    def close(self) -> None:
        pass
