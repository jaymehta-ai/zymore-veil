"""OpenCode CLI (`opencode`) direct pass-through connector and model discovery."""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Callable

from ..config import normalize_permission_mode, resolve_cli_permission_flags
from ..win32.subprocess_util import no_window_kwargs
from .base import ProviderStatus

_OPENCODE_MODELS_CACHE: tuple[float, list[dict[str, Any]]] = (0.0, [])


def find_opencode_cli() -> str | None:
    for name in ("opencode", "opencode.exe", "opencode.cmd"):
        found = shutil.which(name)
        if found:
            return found
    home = Path.home()
    appdata = Path(os.environ.get("APPDATA", str(home / "AppData" / "Roaming")))
    local_app = Path(os.environ.get("LOCALAPPDATA", str(home / "AppData" / "Local")))
    for cand in (
        appdata / "npm" / "opencode.cmd",
        home / ".opencode" / "bin" / "opencode.exe",
        home / ".local" / "bin" / "opencode.exe",
        local_app / "Programs" / "opencode" / "opencode.exe",
    ):
        if cand.is_file():
            return str(cand)
    return None


def list_opencode_models(force_refresh: bool = False, timeout: float = 8.0) -> list[dict[str, Any]]:
    global _OPENCODE_MODELS_CACHE
    now = time.monotonic()
    if not force_refresh and _OPENCODE_MODELS_CACHE[1] and (now - _OPENCODE_MODELS_CACHE[0]) < 60.0:
        return list(_OPENCODE_MODELS_CACHE[1])

    cli = find_opencode_cli()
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
        raw = proc.stdout or ""
    except Exception:
        return list(_OPENCODE_MODELS_CACHE[1])

    found: list[dict[str, Any]] = []
    seen: set[str] = set()
    for line in raw.splitlines():
        tok = line.strip().split()[0] if line.strip() else ""
        if not tok or "/" not in tok or tok in seen:
            continue
        seen.add(tok)
        found.append(
            {
                "provider": "opencode_cli",
                "model": tok,
                "title": f"OpenCode · {tok}",
                "sub": "OpenCode CLI model",
                "available": True,
                "supports_effort": False,
            }
        )
    if found:
        _OPENCODE_MODELS_CACHE = (now, found)
    return found


class OpenCodeCLIConnector:
    """Direct pass-through connector for OpenCode CLI."""

    id = "opencode_cli"
    name = "OpenCode CLI"
    is_native_cli = True

    def __init__(
        self,
        model: str = "",
        permission_mode: str = "auto",
        workspace_dir: str = "",
        extra_env: dict[str, str] | None = None,
        timeout_sec: float = 120.0,
    ) -> None:
        self.model = model
        self.permission_mode = normalize_permission_mode(permission_mode)
        self.workspace_dir = (workspace_dir or "").strip()
        self.extra_env = dict(extra_env or {})
        self.timeout_sec = max(15.0, float(timeout_sec))
        self.on_progress: Callable[[str], None] | None = None
        self._proc: subprocess.Popen[str] | None = None
        self._primed = False
        self.last_session_id: str = ""
        self.last_flags: list[str] = []
        self.last_timing: dict[str, Any] = {}

    def status(self) -> ProviderStatus:
        cli = find_opencode_cli()
        if cli:
            return ProviderStatus(id=self.id, name=self.name, available=True, detail=f"OpenCode CLI ({Path(cli).name})")
        return ProviderStatus(id=self.id, name=self.name, available=False, detail="OpenCode CLI not found.")

    def is_primed(self) -> bool:
        return self._primed

    def send_message(self, prompt: str, *, resume_id: str = "", timeout: float | None = None) -> str:
        cli = find_opencode_cli()
        if not cli:
            raise RuntimeError("OpenCode CLI is not installed on PATH.")
        perm_flags = resolve_cli_permission_flags("opencode_cli", self.permission_mode)
        self.last_flags = list(perm_flags)
        args = [cli, "run", *perm_flags]
        if self.model:
            args.extend(["--model", self.model])
        sid = (resume_id or self.last_session_id).strip()
        if sid:
            args.extend(["--session", sid])
        args.append(prompt)

        cwd_arg = self.workspace_dir if (self.workspace_dir and os.path.isdir(self.workspace_dir)) else None
        t0 = time.monotonic()
        proc = subprocess.Popen(
            args,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            cwd=cwd_arg,
            env=({**os.environ, **self.extra_env} if self.extra_env else None),
            **no_window_kwargs(),
        )
        self._proc = proc
        spawn_ms = round((time.monotonic() - t0) * 1000.0, 1)
        try:
            out, err = proc.communicate(timeout=float(timeout or self.timeout_sec))
        except subprocess.TimeoutExpired as exc:
            proc.kill()
            proc.communicate()
            raise TimeoutError(f"OpenCode CLI timed out after {int(timeout or self.timeout_sec)}s") from exc
        finally:
            self._proc = None

        total_ms = round((time.monotonic() - t0) * 1000.0, 1)
        if proc.returncode != 0:
            raise RuntimeError(f"OpenCode CLI exited with {proc.returncode}: {(err or out).strip()[:300]}")

        self._primed = True
        self.last_timing = {
            "spawn_ms": spawn_ms,
            "first_token_ms": total_ms,
            "tool_call_ms": 0.0,
            "total_ms": total_ms,
            "conversation_id": self.last_session_id,
        }
        return (out or "").strip()

    def interrupt(self) -> None:
        p = self._proc
        if p is not None and p.poll() is None:
            try:
                p.terminate()
            except Exception:
                pass

    def reset_session(self) -> None:
        self.interrupt()
        self._primed = False
        self.last_session_id = ""

    def close(self) -> None:
        self.reset_session()
