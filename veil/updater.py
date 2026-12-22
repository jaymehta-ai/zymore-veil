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
    """Extract numeric (major, minor, patch) version tuple from strings like 'v1.2.3-beta' -> (1, 2, 3)."""
    s = (ver or "").strip().lstrip("vV")
    m = re.match(r"^(\d+(?:\.\d+)*)", s)
    nums = [int(n) for n in re.findall(r"\d+", m.group(1) if m else s)[:3]]
    if not nums:
        return (0,)
    while len(nums) < 3:
        nums.append(0)
    return tuple(nums)


def _version_sort_key(ver: str) -> tuple[int, int, int, int, int]:
    """Sort key where pre-releases (e.g. '0.2.25-rc1') rank strictly below stable ('0.2.25')."""
    s = (ver or "").strip().lstrip("vV")
    core = parse_version(s)
    padded = (core[0] if len(core) > 0 else 0, core[1] if len(core) > 1 else 0, core[2] if len(core) > 2 else 0)
    pre_m = re.search(r"(?:alpha|beta|rc|pre|dev)[-_.]?(\d*)", s, flags=re.IGNORECASE)
    is_pre = pre_m is not None
    pre_num = int(pre_m.group(1)) if (pre_m and pre_m.group(1).isdigit()) else 0
    return (padded[0], padded[1], padded[2], 0 if is_pre else 1, pre_num)


def _validate_download_url(url: str) -> str:
    """Require HTTPS for remote update downloads (allowing 127.0.0.1/localhost for local tests)."""
    clean = (url or "").strip()
    low = clean.lower()
    if low.startswith("https://") or low.startswith(("http://127.0.0.1", "http://localhost")):
        return clean
    raise ValueError(f"Refused insecure update download URL (HTTPS required): {clean!r}")


def _extract_sha256_from_notes(notes: str, asset_hint: str = "") -> str:
    """Extract an optional 64-hex SHA-256 digest from GitHub release notes when provided."""
    if not notes:
        return ""
    if asset_hint:
        m = re.search(rf"{re.escape(asset_hint)}[^\n]*?\b([0-9a-fA-F]{{64}})\b", notes, flags=re.IGNORECASE)
        if m:
            return m.group(1).lower()
    m = re.search(r"\bsha[-_]?256\s*[:=]\s*([0-9a-fA-F]{64})\b", notes, flags=re.IGNORECASE)
    return m.group(1).lower() if m else ""


def is_newer_version(remote_version: str, current_version: str = __version__) -> bool:
    return _version_sort_key(remote_version) > _version_sort_key(current_version)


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
        notes = str(data.get("body") or "").strip()
        return UpdateInfo(
            version=remote_ver,
            download_url=chosen_url,
            notes=notes,
            sha256=_extract_sha256_from_notes(notes, "setup"),
            mandatory=False,
            patch_url=patch_url,
            patch_sha256=_extract_sha256_from_notes(notes, "patch"),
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
    is_local = url.lower().startswith(("http://127.0.0.1", "http://localhost"))
    with httpx.Client(timeout=timeout, follow_redirects=True, trust_env=not is_local) as client:
        resp = client.get(url, headers=headers)
        resp.raise_for_status()
        data = resp.json()
    return parse_update_payload(data, current_version=current_version)


def _stream_download(
    url: str,
    target: Path,
    expected_sha256: str = "",
    progress_cb: Callable[[int, int], None] | None = None,
    timeout: float = 300.0,
    chunk_size: int = 1024 * 256,
    label: str = "Update",
) -> Path:
    """Shared streaming downloader with HTTPS enforcement and optional SHA-256 verification."""
    safe_url = _validate_download_url(url)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".tmp")

    hasher = hashlib.sha256()
    downloaded = 0
    stream_timeout = httpx.Timeout(connect=20.0, read=timeout, write=30.0, pool=30.0)
    is_local = safe_url.lower().startswith(("http://127.0.0.1", "http://localhost"))
    with httpx.Client(
        timeout=stream_timeout,
        follow_redirects=True,
        trust_env=not is_local,
        headers={"User-Agent": f"Veil/{__version__}"},
    ) as client:
        with client.stream("GET", safe_url) as resp:
            resp.raise_for_status()
            total = int(resp.headers.get("content-length") or 0)
            with open(tmp, "wb") as f:
                for chunk in resp.iter_bytes(chunk_size=chunk_size):
                    if not chunk:
                        continue
                    f.write(chunk)
                    hasher.update(chunk)
                    downloaded += len(chunk)
                    if progress_cb is not None:
                        progress_cb(downloaded, total)

    if expected_sha256:
        actual = hasher.hexdigest().lower()
        if actual != expected_sha256.lower():
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
            raise RuntimeError(f"{label} checksum mismatch (expected {expected_sha256}, got {actual}).")

    tmp.replace(target)
    return target


def download_installer(
    update: UpdateInfo,
    progress_cb: Callable[[int, int], None] | None = None,
    timeout: float = 300.0,
) -> Path:
    """Stream installer to %TEMP%/VeilUpdates and verify SHA-256 checksum if provided."""
    if not update.download_url:
        raise ValueError("No full installer URL is available for this release.")
    dl_dir = Path(tempfile.gettempdir()) / "VeilUpdates"
    safe_ver = re.sub(r"[^0-9A-Za-z._-]", "_", update.version)
    return _stream_download(
        update.download_url,
        dl_dir / f"VeilSetup-{safe_ver}.exe",
        expected_sha256=update.sha256,
        progress_cb=progress_cb,
        timeout=timeout,
        chunk_size=1024 * 256,
        label="Update",
    )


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
    safe_ver = re.sub(r"[^0-9A-Za-z._-]", "_", update.version)
    return _stream_download(
        update.patch_url,
        dl_dir / f"VeilPatch-{safe_ver}.zip",
        expected_sha256=update.patch_sha256,
        progress_cb=progress_cb,
        timeout=timeout,
        chunk_size=1024 * 128,
        label="Patch",
    )


def _ps_quote(value: str) -> str:
    """Safely single-quote a string for PowerShell (prevents $, `, and wildcard expansion)."""
    return "'" + str(value).replace("'", "''") + "'"


def _safe_extract_zip(zf, dest_dir: Path) -> None:
    """Extract a zip archive while blocking Zip-Slip ('..' or absolute path) traversal."""
    root = dest_dir.resolve()
    for info in zf.infolist():
        target = (root / info.filename).resolve()
        if target != root and root not in target.parents:
            raise RuntimeError(f"Blocked unsafe zip entry path: {info.filename!r}")
    zf.extractall(root)


def launch_patch_updater_detached(
    patch_zip: Path,
    install_dir: Path | None = None,
    exe_name: str = "Veil.exe",
    current_pid: int | None = None,
) -> Path:
    """Extract patch zip safely and spawn a detached PowerShell swapper to replace app files and relaunch."""
    import shutil
    import sys
    import zipfile

    target_dir = install_dir or Path(sys.executable).resolve().parent
    stage_dir = patch_zip.parent / f"stage_{patch_zip.stem}"
    if stage_dir.exists():
        shutil.rmtree(stage_dir, ignore_errors=True)
    stage_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(patch_zip, "r") as zf:
        _safe_extract_zip(zf, stage_dir)

    pid = int(current_pid or os.getpid())
    ps_script = patch_zip.parent / f"apply_{patch_zip.stem}.ps1"
    exe_path = target_dir / exe_name
    ps_stage = _ps_quote(str(stage_dir))
    ps_target = _ps_quote(str(target_dir))
    ps_zip = _ps_quote(str(patch_zip))
    ps_exe = _ps_quote(str(exe_path))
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
# Only stop Veil processes (never kill unrelated apps' QtWebEngineProcess instances).
Get-Process -Name 'Veil' -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Milliseconds 300
$copied = $false
for ($try = 0; $try -lt 6; $try++) {{
    try {{
        Get-ChildItem -LiteralPath {ps_stage} -Force | ForEach-Object {{
            Copy-Item -LiteralPath $_.FullName -Destination {ps_target} -Recurse -Force -ErrorAction Stop
        }}
        $copied = $true
        break
    }} catch {{
        Start-Sleep -Milliseconds 500
    }}
}}
if ($copied) {{
    Remove-Item -LiteralPath {ps_stage} -Recurse -Force
    Remove-Item -LiteralPath {ps_zip} -Force
    Start-Process -FilePath {ps_exe}
    Remove-Item -LiteralPath $PSCommandPath -Force
}}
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
