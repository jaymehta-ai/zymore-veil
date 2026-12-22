"""Windows Per-Monitor V2 DPI awareness and physical <-> Qt logical coordinate helpers."""

from __future__ import annotations

import ctypes

_DPI_INITIALIZED = False


def ensure_dpi_aware() -> None:
    """Enable Per-Monitor V2 DPI awareness once before reading screen/window metrics."""
    global _DPI_INITIALIZED
    if _DPI_INITIALIZED:
        return
    _DPI_INITIALIZED = True
    windll = getattr(ctypes, "windll", None)
    if windll is None:
        return
    try:
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = (DPI_AWARENESS_CONTEXT)-4
        windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        return
    except Exception:
        pass
    try:
        # Fallback: PROCESS_PER_MONITOR_DPI_AWARE = 2
        windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass


def match_qt_screen(monitor_index: int, displays: list, screens: list):
    """Find the QScreen matching a physical DisplayInfo from mss (handles HiDPI scaling)."""
    disp = None
    for d in displays:
        if d.index == monitor_index:
            disp = d
            break
    if disp is None and displays:
        disp = displays[0]

    if disp is not None and screens:
        # Primary monitor in Windows starts at (0, 0) in both physical and Qt logical coords.
        for scr in screens:
            g = scr.geometry()
            dpr = float(scr.devicePixelRatio() or 1.0)
            if g.x() == disp.left and g.y() == disp.top:
                return scr, disp
            # Check center containment using approximate physical footprint or exact match
            phys_w = int(round(g.width() * dpr))
            phys_h = int(round(g.height() * dpr))
            cx = disp.left + disp.width // 2
            cy = disp.top + disp.height // 2
            if g.x() <= cx < g.x() + max(g.width(), phys_w) and g.y() <= cy < g.y() + max(g.height(), phys_h):
                return scr, disp
    if screens and 0 <= monitor_index - 1 < len(screens):
        return screens[monitor_index - 1], disp
    return (screens[0] if screens else None), disp


def physical_point_to_logical(px: int, py: int, origin_phys_x: int, origin_phys_y: int, dpr: float) -> tuple[int, int]:
    """Convert a physical screen pixel relative to a monitor's physical top-left into local widget DIPs."""
    scale = max(0.5, float(dpr or 1.0))
    return int(round((px - origin_phys_x) / scale)), int(round((py - origin_phys_y) / scale))


def get_monitor_dpi_scale(left: int, top: int, width: int, height: int) -> int:
    """Return effective DPI scaling percentage (e.g. 100, 125, 150) for a monitor rect on Windows."""
    windll = getattr(ctypes, "windll", None)
    if windll is None:
        return 100
    try:
        from ctypes import wintypes

        cx = int(left + max(1, width) // 2)
        cy = int(top + max(1, height) // 2)
        pt = wintypes.POINT(cx, cy)
        # Declare 64-bit HMONITOR argtypes/restype so handles > 0x7FFFFFFF are never truncated on x64.
        windll.user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
        windll.user32.MonitorFromPoint.restype = wintypes.HMONITOR
        windll.shcore.GetDpiForMonitor.argtypes = [
            wintypes.HMONITOR,
            ctypes.c_int,
            ctypes.POINTER(ctypes.c_uint),
            ctypes.POINTER(ctypes.c_uint),
        ]
        windll.shcore.GetDpiForMonitor.restype = ctypes.c_long
        hmon = windll.user32.MonitorFromPoint(pt, 2)  # MONITOR_DEFAULTTONEAREST
        if not hmon:
            return 100
        dpi_x = ctypes.c_uint(96)
        dpi_y = ctypes.c_uint(96)
        # MDT_EFFECTIVE_DPI = 0
        hr = windll.shcore.GetDpiForMonitor(hmon, 0, ctypes.byref(dpi_x), ctypes.byref(dpi_y))
        if hr == 0 and dpi_x.value >= 48:
            return max(100, int(round((dpi_x.value / 96.0) * 100)))
    except Exception:
        pass
    return 100
