"""CLI / python -m veil entry point."""

from __future__ import annotations

import multiprocessing
import sys

_INSTANCE_MUTEX_HANDLE = None


def _acquire_single_instance_mutex() -> bool:
    """Return True if this is the primary Veil GUI instance on Windows."""
    global _INSTANCE_MUTEX_HANDLE
    if sys.platform != "win32":
        return True
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.CreateMutexW(None, False, "Local\\Zymore.Veil.SingleInstance")
        if not handle:
            return True
        if kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
            kernel32.CloseHandle(handle)
            return False
        _INSTANCE_MUTEX_HANDLE = handle
    except Exception:
        pass
    return True


def main() -> int:
    import os

    multiprocessing.freeze_support()
    if "--mcp" in sys.argv[1:]:
        from veil.mcp_server import run_mcp_stdio

        return run_mcp_stdio()

    if not _acquire_single_instance_mutex():
        return 0

    # Prevent Qt WebEngine from stalling on Windows WPAD / system proxy auto-detection for 127.0.0.1
    cur_flags = os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "").strip()
    if "--no-proxy-server" not in cur_flags:
        os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = f"{cur_flags} --no-proxy-server".strip()

    # Log any future native crash stack trace to %APPDATA%\Veil\crash.log (zero runtime overhead)
    try:
        import faulthandler
        from pathlib import Path

        appdata = os.environ.get("APPDATA")
        log_dir = (Path(appdata) if appdata else Path.home() / ".config") / "Veil"
        log_dir.mkdir(parents=True, exist_ok=True)
        _crash_fp = open(log_dir / "crash.log", "a", encoding="utf-8")
        faulthandler.enable(file=_crash_fp, all_threads=True)
    except Exception:
        pass

    from veil.win32.dpi import ensure_dpi_aware
    from veil.ui.app import VeilApplication

    ensure_dpi_aware()
    app = VeilApplication(sys.argv)
    return app.run()


if __name__ == "__main__":
    multiprocessing.freeze_support()
    raise SystemExit(main())
