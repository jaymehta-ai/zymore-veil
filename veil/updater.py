"""Auto-updater supporting custom JSON manifests and GitHub Releases + silent Inno Setup upgrades."""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import httpx

from . import __version__

DEFAULT_UPDATE_MANIFEST_URL = "https://api.github.com/repos/jaymehta-ai/zymore-veil/releases/latest"
RUNTIME_VERSION = "cuda12-qt6-py312-1"


@dataclass(frozen=True)
class UpdateInfo:
    version: str
    download_url: str
    notes: str = ""
    sha256: str = ""
    mandatory: bool = False
    patch_url: str = ""
    patch_sha256: str = ""
    runtime_version: str = ""


def parse_version(ver: str) -> tuple[int, ...]:
    """Extract numeric version tuple from strings like 'v1.2.3-beta' -> (1, 2, 3)."""
    nums = re.findall(r"\d+", (ver or "").strip())
    if not nums:
        return (0,)
    parts = [int(n) for n in nums[:4]]
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts)


def is_newer_version(remote_version: str, current_version: str = __version__) -> bool:
    return parse_version(remote_version) > parse_version(current_version)


def parse_update_payload(data: dict, current_version: str = __version__) -> UpdateInfo | None:
    """Parse either a custom Veil update.json manifest or a GitHub Releases API JSON response."""
    if not isinstance(data, dict):
        return None

    # 1. Custom manifest format: {"version": "0.2.0", "download_url": "https://.../VeilSetup.exe", ...}
    if "version" in data and ("download_url" in data or "url" in data):
        remote_ver = str(data.get("version") or "").strip().lstrip("vV")
        url = str(data.get("download_url") or data.get("url") or "").strip()
        if not remote_ver or not url or not is_newer_version(remote_ver, current_version):
            return None
        return UpdateInfo(
            version=remote_ver,
            download_url=url,
            notes=str(data.get("notes") or data.get("changelog") or "").strip(),
            sha256=str(data.get("sha256") or "").strip().lower(),
            mandatory=bool(data.get("mandatory", False)),
            patch_url=str(data.get("patch_url") or "").strip(),
            patch_sha256=str(data.get("patch_sha256") or "").strip().lower(),
            runtime_version=str(data.get("runtime_version") or "").strip(),
        )

    # 2. GitHub Releases latest API format: {"tag_name": "v0.2.0", "assets": [...]}
    if "tag_name" in data:
        remote_ver = str(data.get("tag_name") or "").strip().lstrip("vV")
        if not remote_ver or not is_newer_version(remote_ver, current_version):
            return None
        assets = data.get("assets") or []
        chosen_url = ""
        patch_url = ""
        for asset in assets:
            if not isinstance(asset, dict):
                continue
            name = str(asset.get("name") or "").lower()
            dl = str(asset.get("browser_download_url") or "").strip()
            if not dl:
                continue
            if name.endswith(".exe"):
                if not chosen_url or "setup" in name or "installer" in name:
                    chosen_url = dl
            elif name.endswith(".zip") and "patch" in name:
                patch_url = dl
        if not chosen_url and not patch_url:
            return None
        return UpdateInfo(
            version=remote_ver,
            download_url=chosen_url or patch_url,
            notes=str(data.get("body") or "").strip(),
            sha256="",
            mandatory=False,
            patch_url=patch_url,
        )
    return None


def check_for_update(
    manifest_url: str = "",
    current_version: str = __version__,
    timeout: float = 12.0,
) -> UpdateInfo | None:
    """Query update manifest or GitHub Releases API; returns UpdateInfo only if newer version exists."""
    url = (manifest_url or DEFAULT_UPDATE_MANIFEST_URL).strip()
    if not url:
        return None
    headers = {"Accept": "application/json", "User-Agent": f"Veil/{current_version}"}
    with httpx.Client(timeout=timeout, follow_redirects=True) as client:
        resp = client.get(url, headers=headers)
        resp.raise_for_status()
        data = resp.json()
    return parse_update_payload(data, current_version=current_version)


def download_installer(
    update: UpdateInfo,
    progress_cb: Callable[[int, int], None] | None = None,
    timeout: float = 300.0,
) -> Path:
    """Stream installer to %TEMP%/VeilUpdates and verify SHA-256 checksum if provided."""
    dl_dir = Path(tempfile.gettempdir()) / "VeilUpdates"
    dl_dir.mkdir(parents=True, exist_ok=True)
    safe_ver = re.sub(r"[^0-9A-Za-z._-]", "_", update.version)
    target = dl_dir / f"VeilSetup-{safe_ver}.exe"
    tmp = target.with_suffix(".exe.tmp")

    hasher = hashlib.sha256()
    downloaded = 0
    stream_timeout = httpx.Timeout(connect=20.0, read=timeout, write=30.0, pool=30.0)
    with httpx.Client(
        timeout=stream_timeout,
        follow_redirects=True,
        headers={"User-Agent": f"Veil/{__version__}"},
    ) as client:
        with client.stream("GET", update.download_url) as resp:
            resp.raise_for_status()
            total = int(resp.headers.get("content-length") or 0)
            with open(tmp, "wb") as f:
                for chunk in resp.iter_bytes(chunk_size=1024 * 256):
                    if not chunk:
                        continue
                    f.write(chunk)
                    hasher.update(chunk)
                    downloaded += len(chunk)
                    if progress_cb is not None:
                        progress_cb(downloaded, total)

    if update.sha256:
        actual = hasher.hexdigest().lower()
        if actual != update.sha256.lower():
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
            raise RuntimeError(f"Update checksum mismatch (expected {update.sha256}, got {actual}).")

    tmp.replace(target)
    return target


def launch_installer_detached(installer_path: Path, silent: bool = True) -> None:
    """Launch the downloaded Windows Setup executable detached so Veil can exit for upgrade."""
    import os

    args = [str(installer_path)]
    if silent:
        args.extend(["/SP-", "/SILENT", "/NORESTART", "/CLOSEAPPLICATIONS", "/RESTARTAPPLICATIONS"])
    flags = (
        getattr(subprocess, "DETACHED_PROCESS", 0)
        | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    )
    try:
        subprocess.Popen(args, creationflags=flags, close_fds=True)
    except OSError:
        startfile = getattr(os, "startfile", None)
        if callable(startfile):
            startfile(str(installer_path))
        else:
            raise


def can_use_patch(update: UpdateInfo, *, is_frozen: bool | None = None) -> bool:
    """True when a tiny app-only patch zip can update the installed frozen app in place."""
    import sys

    frozen = bool(getattr(sys, "frozen", False)) if is_frozen is None else bool(is_frozen)
    if not frozen or not update.patch_url:
        return False
    return (not update.runtime_version) or (update.runtime_version == RUNTIME_VERSION)


def download_patch(
    update: UpdateInfo,
    progress_cb: Callable[[int, int], None] | None = None,
    timeout: float = 180.0,
) -> Path:
    """Stream the lightweight app-only patch zip (~15 MB) to %TEMP%/VeilUpdates and verify SHA-256."""
    dl_dir = Path(tempfile.gettempdir()) / "VeilUpdates"
    dl_dir.mkdir(parents=True, exist_ok=True)
    safe_ver = re.sub(r"[^0-9A-Za-z._-]", "_", update.version)
    target = dl_dir / f"VeilPatch-{safe_ver}.zip"
    tmp = target.with_suffix(".zip.tmp")

    hasher = hashlib.sha256()
    downloaded = 0
    stream_timeout = httpx.Timeout(connect=20.0, read=timeout, write=30.0, pool=30.0)
    with httpx.Client(
        timeout=stream_timeout,
        follow_redirects=True,
        headers={"User-Agent": f"Veil/{__version__}"},
    ) as client:
        with client.stream("GET", update.patch_url) as resp:
            resp.raise_for_status()
            total = int(resp.headers.get("content-length") or 0)
            with open(tmp, "wb") as f:
                for chunk in resp.iter_bytes(chunk_size=1024 * 128):
                    if not chunk:
                        continue
                    f.write(chunk)
                    hasher.update(chunk)
                    downloaded += len(chunk)
                    if progress_cb is not None:
                        progress_cb(downloaded, total)

    if update.patch_sha256:
        actual = hasher.hexdigest().lower()
        if actual != update.patch_sha256.lower():
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
            raise RuntimeError(f"Patch checksum mismatch (expected {update.patch_sha256}, got {actual}).")

    tmp.replace(target)
    return target


def launch_patch_updater_detached(
    patch_zip: Path,
    install_dir: Path | None = None,
    exe_name: str = "Veil.exe",
    current_pid: int | None = None,
) -> Path:
    """Extract patch zip and spawn a silent detached PowerShell swapper to replace app files and relaunch."""
    import shutil
    import sys
    import zipfile

    target_dir = install_dir or Path(sys.executable).resolve().parent
    stage_dir = patch_zip.parent / f"stage_{patch_zip.stem}"
    if stage_dir.exists():
        shutil.rmtree(stage_dir, ignore_errors=True)
    stage_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(patch_zip, "r") as zf:
        zf.extractall(stage_dir)

    pid = int(current_pid or os.getpid())
    ps_script = patch_zip.parent / f"apply_{patch_zip.stem}.ps1"
    exe_path = target_dir / exe_name
    script_text = f"""$ErrorActionPreference = 'SilentlyContinue'
$pidToWait = {pid}
for ($i = 0; $i -lt 50; $i++) {{
    if (-not (Get-Process -Id $pidToWait -ErrorAction SilentlyContinue)) {{ break }}
    Start-Sleep -Milliseconds 300
}}
if (Get-Process -Id $pidToWait -ErrorAction SilentlyContinue) {{
    Stop-Process -Id $pidToWait -Force -ErrorAction SilentlyContinue
    Start-Sleep -Milliseconds 400
}}
Get-Process -Name "Veil","QtWebEngineProcess" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Milliseconds 300
for ($try = 0; $try -lt 6; $try++) {{
    try {{
        Copy-Item -Path "{stage_dir}\\*" -Destination "{target_dir}" -Recurse -Force -ErrorAction Stop
        break
    }} catch {{
        Start-Sleep -Milliseconds 500
    }}
}}
Remove-Item -Path "{stage_dir}" -Recurse -Force
Remove-Item -Path "{patch_zip}" -Force
Start-Process -FilePath "{exe_path}"
Remove-Item -Path $PSCommandPath -Force
"""
    ps_script.write_text(script_text, encoding="utf-8")
    flags = (
        getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        | getattr(subprocess, "CREATE_NO_WINDOW", 0)
    )
    subprocess.Popen(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps_script)],
        creationflags=flags,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
    )
    return ps_script
