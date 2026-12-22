"""Direct Win32 SendInput mouse/keyboard injection and Windows app launching."""

from __future__ import annotations

import ctypes
import os
import re
import shutil
import subprocess
import time
from ctypes import wintypes
from pathlib import Path

from .dpi import ensure_dpi_aware

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1

MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_WHEEL = 0x0800
MOUSEEVENTF_VIRTUALDESK = 0x4000
MOUSEEVENTF_ABSOLUTE = 0x8000

KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004

SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79

EXTENDED_VKS = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E, 0x5B, 0x5C}

VK_MAP: dict[str, int] = {
    "backspace": 0x08,
    "tab": 0x09,
    "enter": 0x0D,
    "return": 0x0D,
    "shift": 0x10,
    "ctrl": 0x11,
    "control": 0x11,
    "primary": 0x11,
    "alt": 0x12,
    "pause": 0x13,
    "capslock": 0x14,
    "escape": 0x1B,
    "esc": 0x1B,
    "space": 0x20,
    "pageup": 0x21,
    "pagedown": 0x22,
    "end": 0x23,
    "home": 0x24,
    "left": 0x25,
    "up": 0x26,
    "right": 0x27,
    "down": 0x28,
    "printscreen": 0x2C,
    "insert": 0x2D,
    "delete": 0x2E,
    "del": 0x2E,
    "win": 0x5B,
    "meta": 0x5B,
    "super": 0x5B,
    ";": 0xBA,
    "=": 0xBB,
    ",": 0xBC,
    "-": 0xBD,
    ".": 0xBE,
    "/": 0xBF,
    "`": 0xC0,
    "[": 0xDB,
    "\\": 0xDC,
    "]": 0xDD,
    "'": 0xDE,
}
for _ch in range(ord("a"), ord("z") + 1):
    VK_MAP[chr(_ch)] = ord(chr(_ch).upper())
for _d in range(10):
    VK_MAP[str(_d)] = 0x30 + _d
for _fn in range(1, 13):
    VK_MAP[f"f{_fn}"] = 0x6F + _fn


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("_u",)
    _fields_ = [("type", wintypes.DWORD), ("_u", _INPUT_UNION)]


KNOWN_APPS: dict[str, str] = {
    "notepad": "notepad.exe",
    "notes": "notepad.exe",
    "calculator": "calc.exe",
    "calc": "calc.exe",
    "explorer": "explorer.exe",
    "files": "explorer.exe",
    "file explorer": "explorer.exe",
    "cmd": "cmd.exe",
    "terminal": "wt.exe",
    "powershell": "powershell.exe",
    "chrome": "chrome.exe",
    "google chrome": "chrome.exe",
    "edge": "msedge.exe",
    "microsoft edge": "msedge.exe",
    "browser": "https://www.google.com",
    "settings": "ms-settings:",
    "system settings": "ms-settings:",
    "task manager": "taskmgr.exe",
    "paint": "mspaint.exe",
    "snipping tool": "ms-screenclip:",
    "vscode": "code",
    "vs code": "code",
    "spotify": "spotify:",
    "discord": "discord:",
    "whatsapp": "whatsapp:",
    "mail": "mailto:",
}

KNOWN_FOLDERS: dict[str, Path] = {
    "desktop": Path.home() / "Desktop",
    "downloads": Path.home() / "Downloads",
    "documents": Path.home() / "Documents",
    "pictures": Path.home() / "Pictures",
    "videos": Path.home() / "Videos",
    "music": Path.home() / "Music",
    "home": Path.home(),
}


class Win32Input:
    """In-process Win32 SendInput controller with multi-monitor DPI-aware scaling."""

    def __init__(self) -> None:
        ensure_dpi_aware()
        self._user32 = getattr(ctypes, "windll", None)
        if self._user32 is not None:
            self._u32 = self._user32.user32
            self._k32 = self._user32.kernel32
            self._u32.GetForegroundWindow.restype = wintypes.HWND
            self._u32.SetForegroundWindow.argtypes = [wintypes.HWND]
            self._u32.SetForegroundWindow.restype = wintypes.BOOL
            self._u32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
            self._u32.ShowWindow.restype = wintypes.BOOL
            self._u32.IsIconic.argtypes = [wintypes.HWND]
            self._u32.IsIconic.restype = wintypes.BOOL
            self._u32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
            self._u32.GetWindowThreadProcessId.restype = wintypes.DWORD
            self._u32.GetClipboardData.argtypes = [wintypes.UINT]
            self._u32.GetClipboardData.restype = wintypes.HANDLE
            self._u32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
            self._u32.SetClipboardData.restype = wintypes.HANDLE
            self._k32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
            self._k32.GlobalAlloc.restype = wintypes.HGLOBAL
            self._k32.GlobalLock.argtypes = [wintypes.HGLOBAL]
            self._k32.GlobalLock.restype = ctypes.c_void_p
            self._k32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
            self._k32.GlobalUnlock.restype = wintypes.BOOL
            self._k32.GlobalFree.argtypes = [wintypes.HGLOBAL]
            self._k32.GlobalFree.restype = wintypes.HGLOBAL
        else:
            self._u32 = None
            self._k32 = None

    def _send(self, events: list[INPUT]) -> None:
        if self._u32 is None or not events:
            return
        arr = (INPUT * len(events))(*events)
        sent = self._u32.SendInput(len(events), arr, ctypes.sizeof(INPUT))
        if sent != len(events):
            raise PermissionError("Windows blocked synthetic input to the target window (UIPI).")

    def _to_absolute(self, x: int, y: int) -> tuple[int, int]:
        vx = self._u32.GetSystemMetrics(SM_XVIRTUALSCREEN)
        vy = self._u32.GetSystemMetrics(SM_YVIRTUALSCREEN)
        vw = max(1, self._u32.GetSystemMetrics(SM_CXVIRTUALSCREEN))
        vh = max(1, self._u32.GetSystemMetrics(SM_CYVIRTUALSCREEN))
        ax = int(((x - vx) * 65535) / max(1, vw - 1)) if vw > 1 else 0
        ay = int(((y - vy) * 65535) / max(1, vh - 1)) if vh > 1 else 0
        return max(0, min(65535, ax)), max(0, min(65535, ay))

    def move(self, x: int, y: int) -> None:
        if self._u32 is None:
            return
        ax, ay = self._to_absolute(x, y)
        evt = INPUT(
            type=INPUT_MOUSE,
            mi=MOUSEINPUT(
                dx=ax,
                dy=ay,
                mouseData=0,
                dwFlags=MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK,
                time=0,
                dwExtraInfo=0,
            ),
        )
        self._send([evt])

    def click(self, x: int, y: int, button: str = "left", clicks: int = 1) -> None:
        if self._u32 is None:
            return
        btn = button.lower().strip()
        if btn == "right":
            down_f, up_f = MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP
        elif btn == "middle":
            down_f, up_f = MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP
        else:
            down_f, up_f = MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP

        ax, ay = self._to_absolute(x, y)
        base = MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK
        events: list[INPUT] = []
        for _ in range(max(1, clicks)):
            events.append(INPUT(type=INPUT_MOUSE, mi=MOUSEINPUT(ax, ay, 0, base | down_f, 0, 0)))
            events.append(INPUT(type=INPUT_MOUSE, mi=MOUSEINPUT(ax, ay, 0, base | up_f, 0, 0)))
        self._send(events)

    def scroll(self, delta: int, x: int | None = None, y: int | None = None) -> None:
        if self._u32 is None:
            return
        if x is not None and y is not None:
            self.move(x, y)
        # Positive delta = scroll down visually => negative WHEEL_DELTA on Win32.
        wheel_amt = int(-delta * 120)
        evt = INPUT(
            type=INPUT_MOUSE,
            mi=MOUSEINPUT(0, 0, wintypes.DWORD(wheel_amt & 0xFFFFFFFF), MOUSEEVENTF_WHEEL, 0, 0),
        )
        self._send([evt])

    def type_text(self, text: str) -> None:
        if self._u32 is None or not text:
            return
        events: list[INPUT] = []
        for ch in text:
            if ch == "\n":
                events.append(INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(0x0D, 0, 0, 0, 0)))
                events.append(INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(0x0D, 0, KEYEVENTF_KEYUP, 0, 0)))
                continue
            code = ord(ch)
            events.append(INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(0, code, KEYEVENTF_UNICODE, 0, 0)))
            events.append(
                INPUT(
                    type=INPUT_KEYBOARD,
                    ki=KEYBDINPUT(0, code, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, 0, 0),
                )
            )
        # Send in chunks so large pastes don't fail or drop characters.
        for i in range(0, len(events), 64):
            self._send(events[i : i + 64])
            if i + 64 < len(events):
                time.sleep(0.005)

    def paste_text(self, text: str, restore_delay: float = 0.11) -> bool:
        """Save current clipboard text, paste new text via Ctrl+V, and restore prior clipboard cleanly."""
        if not text or self._u32 is None or self._k32 is None:
            return False
        CF_UNICODETEXT = 13
        GMEM_MOVEABLE = 0x0002
        old_text: str | None = None
        try:
            if self._u32.OpenClipboard(0):
                try:
                    h_old = self._u32.GetClipboardData(CF_UNICODETEXT)
                    if h_old:
                        ptr = self._k32.GlobalLock(h_old)
                        if ptr:
                            try:
                                old_text = ctypes.wstring_at(ptr)
                            finally:
                                self._k32.GlobalUnlock(h_old)
                    self._set_clipboard_locked(text, CF_UNICODETEXT, GMEM_MOVEABLE)
                finally:
                    self._u32.CloseClipboard()
            else:
                return False
            self.press_shortcut("ctrl+v")
            if old_text is not None:
                def _restore():
                    time.sleep(max(0.06, restore_delay))
                    try:
                        if self._u32.OpenClipboard(0):
                            try:
                                self._set_clipboard_locked(old_text, CF_UNICODETEXT, GMEM_MOVEABLE)
                            finally:
                                self._u32.CloseClipboard()
                    except Exception:
                        pass

                import threading

                threading.Thread(target=_restore, daemon=True).start()
            return True
        except Exception:
            return False

    def _set_clipboard_locked(self, value: str, fmt: int, flags: int) -> None:
        buf = ctypes.create_unicode_buffer(value)
        size = ctypes.sizeof(buf)
        h_mem = self._k32.GlobalAlloc(flags, size)
        if not h_mem:
            raise OSError("GlobalAlloc failed")
        ptr = self._k32.GlobalLock(h_mem)
        if not ptr:
            self._k32.GlobalFree(h_mem)
            raise OSError("GlobalLock failed")
        ctypes.memmove(ptr, buf, size)
        self._k32.GlobalUnlock(h_mem)
        self._u32.EmptyClipboard()
        self._u32.SetClipboardData(fmt, h_mem)

    def paste_or_type(self, text: str, use_clipboard: bool = True) -> None:
        """Fast clipboard save->paste->restore for longer strings; direct Unicode SendInput otherwise."""
        if use_clipboard and len(text) >= 24 and self.paste_text(text):
            return
        self.type_text(text)

    def copy_file_to_clipboard(self, path_hint: str, name_query: str = "") -> str:
        """Resolve a local file (tolerating spacing/case typos like 'D:\\visa 2' -> 'D:\\visa2') and copy it to the Windows clipboard."""
        resolved = resolve_local_file(path_hint, name_query=name_query)
        from .subprocess_util import no_window_kwargs

        env = dict(os.environ)
        env["VEIL_CLIP_PATH"] = str(resolved)
        proc = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "Set-Clipboard -LiteralPath $env:VEIL_CLIP_PATH",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=6.0,
            env=env,
            **no_window_kwargs(),
        )
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or "").strip()
            raise RuntimeError(f"Failed to copy file to clipboard: {err[:200]}")
        return (
            f"Copied file '{resolved}' to Windows clipboard. "
            f"Now open the target app, click its message box, and press ctrl+v (or use Attach with path '{resolved}')."
        )

    def press_shortcut(self, chord: str) -> None:
        parts = [p.strip().lower() for p in chord.split("+") if p.strip()]
        if not parts:
            raise ValueError("Empty shortcut.")
        vks: list[int] = []
        for part in parts:
            if part not in VK_MAP:
                raise ValueError(f"Unsupported key in shortcut: {part}")
            vks.append(VK_MAP[part])
        if self._u32 is None:
            return
        events: list[INPUT] = []
        for vk in vks:
            flags = KEYEVENTF_EXTENDEDKEY if vk in EXTENDED_VKS else 0
            events.append(INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(vk, 0, flags, 0, 0)))
        for vk in reversed(vks):
            flags = KEYEVENTF_KEYUP | (KEYEVENTF_EXTENDEDKEY if vk in EXTENDED_VKS else 0)
            events.append(INPUT(type=INPUT_KEYBOARD, ki=KEYBDINPUT(vk, 0, flags, 0, 0)))
        self._send(events)

    def focus_window(self, hwnd: int) -> bool:
        if self._u32 is None or not hwnd:
            return False
        fg = self._u32.GetForegroundWindow()
        if fg == hwnd:
            return True
        fg_tid = self._u32.GetWindowThreadProcessId(fg, None) if fg else 0
        cur_tid = self._k32.GetCurrentThreadId()
        attached = False
        if fg_tid and fg_tid != cur_tid:
            attached = bool(self._u32.AttachThreadInput(cur_tid, fg_tid, True))
        try:
            # Only SW_RESTORE if minimized so maximized windows stay maximized.
            if self._u32.IsIconic(hwnd):
                self._u32.ShowWindow(hwnd, 9)
            ok = bool(self._u32.SetForegroundWindow(hwnd))
            if ok and self._u32.GetForegroundWindow() != hwnd:
                time.sleep(0.025)
                ok = self._u32.GetForegroundWindow() == hwnd
            elif not ok:
                ok = self._u32.GetForegroundWindow() == hwnd
        finally:
            if attached:
                self._u32.AttachThreadInput(cur_tid, fg_tid, False)
        return ok

    def _resolve_windows_app(self, cmd: str) -> str | None:
        direct = shutil.which(cmd)
        if direct:
            return direct
        if os.path.isabs(cmd) and os.path.isfile(cmd):
            return cmd

        raw_low = cmd.strip().lower()
        exe_name = cmd if raw_low.endswith(".exe") else f"{cmd}.exe"
        # Check Windows App Paths registry keys + installed Uninstall & Start Menu index
        idx = _get_os_app_index()
        for probe in (raw_low, exe_name.lower(), raw_low.removesuffix(".exe")):
            if probe in idx:
                return idx[probe]

        pf = os.environ.get("ProgramFiles", r"C:\Program Files")
        pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
        local_app = os.environ.get("LOCALAPPDATA", "")
        common_map: dict[str, list[Path]] = {
            "chrome.exe": [
                Path(pf) / "Google" / "Chrome" / "Application" / "chrome.exe",
                Path(pf86) / "Google" / "Chrome" / "Application" / "chrome.exe",
                Path(local_app) / "Google" / "Chrome" / "Application" / "chrome.exe",
            ],
            "msedge.exe": [
                Path(pf86) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
                Path(pf) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
                Path(local_app) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
            ],
            "firefox.exe": [
                Path(pf) / "Mozilla Firefox" / "firefox.exe",
                Path(pf86) / "Mozilla Firefox" / "firefox.exe",
            ],
            "brave.exe": [
                Path(pf) / "BraveSoftware" / "Brave-Browser" / "Application" / "brave.exe",
                Path(local_app) / "BraveSoftware" / "Brave-Browser" / "Application" / "brave.exe",
            ],
            "code.exe": [
                Path(local_app) / "Programs" / "Microsoft VS Code" / "Code.exe",
                Path(pf) / "Microsoft VS Code" / "Code.exe",
            ],
        }
        for candidate in common_map.get(exe_name.lower(), ()):
            if candidate.is_file():
                return str(candidate)

        # Substring fuzzy match across OS registry index (display names & registered exes)
        best: tuple[int, str] | None = None
        q = raw_low.removesuffix(".exe").strip()
        if q:
            for name, path in idx.items():
                if q in name:
                    score = len(name) - len(q)
                    if best is None or score < best[0]:
                        best = (score, path)
        return best[1] if best else None

    def open_url_in_browser(self, browser: str, url: str) -> str:
        low = (browser or "").strip().lower()
        exe_key = "chrome.exe"
        label = "Chrome"
        if "edge" in low:
            exe_key, label = "msedge.exe", "Edge"
        elif "firefox" in low:
            exe_key, label = "firefox.exe", "Firefox"
        elif "brave" in low:
            exe_key, label = "brave.exe", "Brave"
        clean_url = (url or "").strip()
        low_url = clean_url.lower()
        # Reject CLI flag injection (e.g. '--gpu-launcher=...') or non-web schemes.
        if not clean_url or clean_url.startswith("-") or not low_url.startswith(("http://", "https://", "about:", "chrome://", "edge://")):
            raise ValueError(f"Refused to open unsafe browser URL: {clean_url!r}")
        exe = self._resolve_windows_app(exe_key)
        if exe:
            subprocess.Popen([exe, clean_url], shell=False)
            return f"Opened {clean_url} in {label}."
        os.startfile(clean_url)
        return f"Opened {clean_url}."

    def launch(self, target: str) -> str:
        raw = re.sub(r"^(?:the|a|an|my|our)\s+", "", target.strip(), flags=re.IGNORECASE).strip()
        raw = re.sub(r"\s+(?:app|application|program)$", "", raw, flags=re.IGNORECASE).strip() or target.strip()
        key = raw.lower()
        key_no_exe = key[:-4] if key.endswith(".exe") else key
        if key in KNOWN_FOLDERS:
            folder = KNOWN_FOLDERS[key]
            os.startfile(str(folder))
            return f"Opened {folder.name} folder."
        if key_no_exe in {"vscode", "vs code", "visual studio code", "code"}:
            code_exe = self._resolve_windows_app("code.exe")
            if code_exe:
                subprocess.Popen([code_exe], shell=False)
                return "Opened Visual Studio Code."
        if key_no_exe == "antigravity":
            local_agy = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "antigravity" / "Antigravity.exe"
            if local_agy.is_file():
                subprocess.Popen([str(local_agy)], shell=False)
                return "Opened Antigravity."
        lookup_key = key if key in KNOWN_APPS else key_no_exe
        if lookup_key in KNOWN_APPS:
            cmd = KNOWN_APPS[lookup_key]
            if ":" in cmd and not cmd.endswith(".exe"):
                os.startfile(cmd)
                return f"Opened {raw}."
            resolved = self._resolve_windows_app(cmd)
            if resolved:
                flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if resolved.lower().endswith((".cmd", ".bat")) else 0
                subprocess.Popen([resolved], shell=False, creationflags=flags)
                return f"Opened {raw}."
            shortcut = _find_start_menu_shortcut(key)
            if shortcut is not None:
                os.startfile(str(shortcut))
                return f"Opened {shortcut.stem}."
            try:
                os.startfile(cmd)
                return f"Opened {raw}."
            except OSError as exc:
                raise FileNotFoundError(f"Could not find {raw} installed on this PC.") from exc
        if key.startswith(("http://", "https://")):
            os.startfile(raw)
            return f"Opened {raw}."
        # Try exact/fuzzy match against the live cached Windows Start Menu + Store/UWP + Registry app dictionary
        matched_app = find_installed_app(key)
        if matched_app is not None:
            app_label, app_target = matched_app
            if app_target.startswith("shell:AppsFolder\\") or app_target.lower().endswith(".lnk"):
                os.startfile(app_target)
                return f"Opened {app_label}."
            if app_target.lower().endswith(".exe") and os.path.isfile(app_target):
                subprocess.Popen([app_target], shell=False)
                return f"Opened {app_label}."
        # Search Start Menu shortcuts for installed Windows apps
        shortcut = _find_start_menu_shortcut(key)
        if shortcut is not None:
            os.startfile(str(shortcut))
            return f"Opened {shortcut.stem}."
        resolved_any = self._resolve_windows_app(raw)
        if resolved_any:
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if resolved_any.lower().endswith((".cmd", ".bat")) else 0
            subprocess.Popen([resolved_any], shell=False, creationflags=flags)
            return f"Opened {raw}."
        # Guard final ShellExecute fallback against dangerous script extensions or risky URI schemes.
        blocked_ext = (".bat", ".cmd", ".ps1", ".vbs", ".vbe", ".js", ".jse", ".hta", ".msi", ".scr", ".reg")
        blocked_schemes = ("ms-msdt:", "search-ms:", "javascript:", "vbscript:", "file:")
        if key.endswith(blocked_ext) or key.startswith(blocked_schemes) or key.startswith("\\\\"):
            raise ValueError(f"Refused to launch unsafe target via ShellExecute: {raw!r}")
        os.startfile(raw)
        return f"Opened {raw}."


def _norm_fs_token(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (s or "").lower())


def _resolve_folder_fuzzy(folder_hint: str) -> Path | None:
    """Resolve a folder path, tolerating minor spacing/case differences (e.g. 'D:\\visa 2' -> 'D:\\visa2')."""
    raw = (folder_hint or "").strip().strip('"').strip("'")
    if not raw:
        return None
    low = raw.lower()
    if low in KNOWN_FOLDERS and KNOWN_FOLDERS[low].is_dir():
        return KNOWN_FOLDERS[low]
    p = Path(raw).expanduser()
    if p.is_dir():
        return p
    # Walk from the deepest existing ancestor and fuzzy-match remaining segments.
    parts = p.parts
    if not parts:
        return None
    cur = Path(parts[0])
    if not cur.exists():
        return None
    for seg in parts[1:]:
        direct = cur / seg
        if direct.exists():
            cur = direct
            continue
        want = _norm_fs_token(seg)
        match = None
        try:
            for child in cur.iterdir():
                if _norm_fs_token(child.name) == want:
                    match = child
                    break
            if match is None and want:
                for child in cur.iterdir():
                    if want in _norm_fs_token(child.name):
                        match = child
                        break
        except OSError:
            return None
        if match is None:
            return None
        cur = match
    return cur if cur.is_dir() else (cur.parent if cur.is_file() else None)


def resolve_local_file(path_hint: str, name_query: str = "") -> Path:
    """Find a local file from a file/folder hint + optional filename query (fuzzy on spaces/case)."""
    raw = (path_hint or "").strip().strip('"').strip("'")
    q = (name_query or "").strip()
    if raw:
        direct = Path(raw).expanduser()
        if direct.is_file():
            return direct
    folder = _resolve_folder_fuzzy(raw) if raw else KNOWN_FOLDERS.get("downloads")
    if folder is None and raw:
        # Maybe path_hint was '<folder>\<file>' where the folder had a spacing typo (e.g. D:\visa 2\passport.pdf).
        parent = _resolve_folder_fuzzy(str(Path(raw).parent))
        if parent is not None:
            folder = parent
            q = q or Path(raw).name
    if folder is None or not folder.is_dir():
        raise FileNotFoundError(f"Could not find folder or file '{path_hint}'.")

    # Search immediate folder first (and 1 level deep if needed).
    candidates: list[Path] = []
    try:
        for item in folder.iterdir():
            if item.is_file():
                candidates.append(item)
    except OSError as exc:
        raise FileNotFoundError(f"Cannot read folder '{folder}': {exc}") from exc
    if not candidates:
        raise FileNotFoundError(f"No files found inside '{folder}'.")
    if not q:
        candidates.sort(key=lambda f: f.stat().st_mtime, reverse=True)
        return candidates[0]

    q_norm = _norm_fs_token(q)
    q_tokens = [t for t in re.findall(r"[a-z0-9]+", q.lower()) if len(t) >= 2]

    def _score(f: Path) -> tuple[int, float]:
        stem_norm = _norm_fs_token(f.stem)
        full_norm = _norm_fs_token(f.name)
        name_low = f.name.lower()
        score = 0
        if q_norm and (q_norm == stem_norm or q_norm == full_norm):
            score += 100
        elif q_norm and (q_norm in stem_norm or q_norm in full_norm):
            score += 60
        for tok in q_tokens:
            if tok in name_low:
                score += 20
        try:
            mtime = f.stat().st_mtime
        except OSError:
            mtime = 0.0
        return (score, mtime)

    ranked = sorted(candidates, key=_score, reverse=True)
    best_score, _ = _score(ranked[0])
    if best_score <= 0:
        avail = ", ".join(f.name for f in ranked[:8])
        raise FileNotFoundError(f"No file matching '{q}' in '{folder}' (found: {avail}).")
    return ranked[0]


_SHORTCUT_CACHE: list[tuple[str, Path]] | None = None
_OS_APP_INDEX: dict[str, str] | None = None
_START_APPS_CACHE: dict[str, tuple[str, str]] | None = None


def _get_start_apps_index(force_refresh: bool = False) -> dict[str, tuple[str, str]]:
    """Query Windows Start Menu + Microsoft Store/UWP apps once (zero console flash) via Get-StartApps."""
    global _START_APPS_CACHE
    if _START_APPS_CACHE is not None and not force_refresh:
        return _START_APPS_CACHE
    apps: dict[str, tuple[str, str]] = {}
    if os.name == "nt":
        try:
            import json

            from .subprocess_util import no_window_kwargs

            proc = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-NonInteractive",
                    "-Command",
                    "Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=6.0,
                **no_window_kwargs(),
            )
            raw = (proc.stdout or "").strip()
            if raw:
                data = json.loads(raw)
                if isinstance(data, dict):
                    data = [data]
                for item in data:
                    name = str(item.get("Name") or "").strip()
                    app_id = str(item.get("AppID") or "").strip()
                    if name and app_id:
                        apps.setdefault(name.lower(), (name, f"shell:AppsFolder\\{app_id}"))
        except Exception:
            pass
    _START_APPS_CACHE = apps
    return apps


def list_installed_apps(force_refresh: bool = False) -> dict[str, str]:
    """Return a cached dictionary mapping lowercase app name -> launch target (shell:AppsFolder, .exe, or .lnk)."""
    global _OS_APP_INDEX, _SHORTCUT_CACHE
    if force_refresh:
        _OS_APP_INDEX = None
        _SHORTCUT_CACHE = None
    merged: dict[str, str] = {}
    for k, (_, target) in _get_start_apps_index(force_refresh=force_refresh).items():
        merged[k] = target
    for k, exe in _get_os_app_index().items():
        merged.setdefault(k, exe)
    if _SHORTCUT_CACHE is None:
        _find_start_menu_shortcut("")
    for stem, lnk in (_SHORTCUT_CACHE or []):
        merged.setdefault(stem, str(lnk))
    return merged


def find_installed_app(query: str, force_refresh: bool = False) -> tuple[str, str] | None:
    """Look up an installed Windows/UWP/Registry app by name (exact first, then best partial match)."""
    q = (query or "").strip().lower()
    if not q:
        return None
    start_apps = _get_start_apps_index(force_refresh=force_refresh)
    if q in start_apps:
        return start_apps[q]
    all_apps = list_installed_apps(force_refresh=False)
    if q in all_apps:
        return (query.strip(), all_apps[q])
    best: tuple[int, str, str] | None = None
    for name_low, target in all_apps.items():
        if q in name_low:
            score = (0 if name_low.startswith(q) else 100) + (len(name_low) - len(q))
            if best is None or score < best[0]:
                label = start_apps[name_low][0] if name_low in start_apps else name_low.title()
                best = (score, label, target)
    return (best[1], best[2]) if best else None


def _clean_reg_exe(raw_val: str) -> str | None:
    s = str(raw_val or "").strip()
    if not s:
        return None
    if s.startswith('"'):
        end = s.find('"', 1)
        if end > 1:
            s = s[1:end]
    else:
        idx = s.lower().find(".exe")
        if idx >= 0:
            s = s[: idx + 4]
    s = os.path.expandvars(s.strip().strip('"'))
    return s if s.lower().endswith(".exe") and os.path.isfile(s) else None


def _get_os_app_index() -> dict[str, str]:
    """Scan Windows Registry App Paths + Uninstall entries once for fast OS-level app launching."""
    global _OS_APP_INDEX
    if _OS_APP_INDEX is not None:
        return _OS_APP_INDEX
    index: dict[str, str] = {}
    if os.name == "nt":
        try:
            import winreg

            roots = (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE)
            app_paths_subkeys = (
                r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths",
                r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\App Paths",
            )
            for root in roots:
                for subkey in app_paths_subkeys:
                    try:
                        with winreg.OpenKey(root, subkey) as k:
                            i = 0
                            while True:
                                try:
                                    sub_name = winreg.EnumKey(k, i)
                                    i += 1
                                    with winreg.OpenKey(k, sub_name) as sk:
                                        val, _ = winreg.QueryValueEx(sk, None)
                                        exe = _clean_reg_exe(str(val))
                                        if exe:
                                            low = sub_name.lower()
                                            index.setdefault(low, exe)
                                            index.setdefault(low.removesuffix(".exe"), exe)
                                except OSError:
                                    if i > 1000:
                                        break
                                    break
                    except OSError:
                        continue

            uninstall_subkeys = (
                r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",
                r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall",
            )
            for root in roots:
                for subkey in uninstall_subkeys:
                    try:
                        with winreg.OpenKey(root, subkey) as k:
                            i = 0
                            while True:
                                try:
                                    entry_name = winreg.EnumKey(k, i)
                                    i += 1
                                except OSError:
                                    break
                                try:
                                    with winreg.OpenKey(k, entry_name) as sk:
                                        dname, _ = winreg.QueryValueEx(sk, "DisplayName")
                                        name_key = str(dname).strip().lower()
                                        if not name_key:
                                            continue
                                        exe = None
                                        try:
                                            icon_val, _ = winreg.QueryValueEx(sk, "DisplayIcon")
                                            cand = _clean_reg_exe(str(icon_val))
                                            if cand and not Path(cand).name.lower().startswith(("unins", "setup")):
                                                exe = cand
                                        except OSError:
                                            pass
                                        if exe:
                                            index.setdefault(name_key, exe)
                                except OSError:
                                    continue
                    except OSError:
                        continue
        except Exception:
            pass
    _OS_APP_INDEX = index
    return index


def _find_start_menu_shortcut(query: str) -> Path | None:
    global _SHORTCUT_CACHE
    if _SHORTCUT_CACHE is None:
        roots = [
            Path(os.environ.get("ProgramData", r"C:\ProgramData"))
            / "Microsoft"
            / "Windows"
            / "Start Menu"
            / "Programs",
            Path(os.environ.get("APPDATA", ""))
            / "Microsoft"
            / "Windows"
            / "Start Menu"
            / "Programs",
        ]
        entries: list[tuple[str, Path]] = []
        for root in roots:
            if not root.exists():
                continue
            for lnk in root.rglob("*.lnk"):
                entries.append((lnk.stem.lower(), lnk))
        _SHORTCUT_CACHE = entries

    best: tuple[int, Path] | None = None
    for stem, lnk in _SHORTCUT_CACHE:
        if stem == query:
            return lnk
        if query in stem:
            score = len(stem) - len(query)
            if best is None or score < best[0]:
                best = (score, lnk)
    return best[1] if best else None
