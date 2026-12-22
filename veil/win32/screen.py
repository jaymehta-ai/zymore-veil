"""Fast multi-monitor screen capture, Set-of-Mark annotation, and zoom cropping using mss + Pillow."""

from __future__ import annotations

import base64
import io
import threading
from dataclasses import dataclass, field

import mss
from PIL import Image, ImageDraw, ImageFont

from .dpi import ensure_dpi_aware, get_monitor_dpi_scale


@dataclass(frozen=True)
class DisplayInfo:
    index: int
    name: str
    left: int
    top: int
    width: int
    height: int
    is_primary: bool
    dpi_scale_pct: int = 100


@dataclass(frozen=True)
class ScreenShot:
    width: int
    height: int
    left: int
    top: int
    png_bytes: bytes
    jpeg_bytes: bytes
    image_width: int = 0
    image_height: int = 0
    monitor_index: int = 1
    dpi_scale_pct: int = 100
    _pil_image: Image.Image | None = field(default=None, repr=False, compare=False)

    @property
    def jpeg_base64(self) -> str:
        return base64.b64encode(self.jpeg_bytes).decode("ascii")

    @property
    def png_base64(self) -> str:
        return base64.b64encode(self.png_bytes).decode("ascii")

    def norm_to_screen(self, nx: float, ny: float) -> tuple[int, int]:
        """Convert normalized [0..1000] coordinates into absolute Windows pixels."""
        clamped_x = max(0.0, min(1000.0, float(nx)))
        clamped_y = max(0.0, min(1000.0, float(ny)))
        px = int(round(self.left + (clamped_x / 1000.0) * max(1, self.width - 1)))
        py = int(round(self.top + (clamped_y / 1000.0) * max(1, self.height - 1)))
        return px, py

    def with_som_badges(self, controls: list, max_items: int = 30, jpeg_quality: int = 78) -> "ScreenShot":
        """Render clean Set-of-Mark [N] numbered badges onto a copy of the screenshot for accurate VLM clicking."""
        if not controls:
            return self
        img = self._pil_image.copy() if self._pil_image is not None else Image.open(io.BytesIO(self.jpeg_bytes)).convert("RGB")
        sw, sh = img.size
        sx = sw / float(max(1, self.width))
        sy = sh / float(max(1, self.height))
        draw = ImageDraw.Draw(img)
        font = ImageFont.load_default()

        for ctrl in controls[:max_items]:
            # Map physical UIA rect onto resized screenshot coordinates
            rx1 = int(round((ctrl.x - self.left) * sx))
            ry1 = int(round((ctrl.y - self.top) * sy))
            rx2 = int(round((ctrl.x + ctrl.width - self.left) * sx))
            ry2 = int(round((ctrl.y + ctrl.height - self.top) * sy))
            if rx2 <= 0 or ry2 <= 0 or rx1 >= sw or ry1 >= sh:
                continue
            rx1_c = max(0, min(sw - 2, rx1))
            ry1_c = max(0, min(sh - 2, ry1))
            rx2_c = max(rx1_c + 2, min(sw - 1, rx2))
            ry2_c = max(ry1_c + 2, min(sh - 1, ry2))
            draw.rectangle([rx1_c, ry1_c, rx2_c, ry2_c], outline=(56, 189, 248), width=2)
            label = str(ctrl.index)
            bx = max(0, min(sw - 22, rx1_c))
            by = max(0, min(sh - 15, ry1_c - 13 if ry1_c >= 14 else ry1_c))
            bw = 9 + len(label) * 6
            draw.rectangle([bx, by, bx + bw, by + 13], fill=(10, 14, 24), outline=(56, 189, 248), width=1)
            draw.text((bx + 4, by + 1), label, fill=(248, 250, 252), font=font)

        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=max(50, min(92, jpeg_quality)), optimize=False)
        return ScreenShot(
            width=self.width,
            height=self.height,
            left=self.left,
            top=self.top,
            png_bytes=self.png_bytes,
            jpeg_bytes=buf.getvalue(),
            image_width=sw,
            image_height=sh,
            monitor_index=self.monitor_index,
            dpi_scale_pct=self.dpi_scale_pct,
            _pil_image=img,
        )

    def crop_normalized(self, nx: float, ny: float, nw: float, nh: float, jpeg_quality: int = 86) -> "ScreenShot":
        """Crop a crisp zoomed-in sub-region while preserving accurate global norm_to_screen() mapping."""
        x0 = max(0.0, min(980.0, float(nx)))
        y0 = max(0.0, min(980.0, float(ny)))
        w_n = max(40.0, min(1000.0 - x0, float(nw or 260.0)))
        h_n = max(40.0, min(1000.0 - y0, float(nh or 220.0)))

        img = self._pil_image if self._pil_image is not None else Image.open(io.BytesIO(self.jpeg_bytes)).convert("RGB")
        sw, sh = img.size
        ix1 = int(round((x0 / 1000.0) * sw))
        iy1 = int(round((y0 / 1000.0) * sh))
        ix2 = max(ix1 + 16, int(round(((x0 + w_n) / 1000.0) * sw)))
        iy2 = max(iy1 + 16, int(round(((y0 + h_n) / 1000.0) * sh)))
        crop = img.crop((ix1, iy1, min(sw, ix2), min(sh, iy2)))

        phys_x = self.left + int(round((x0 / 1000.0) * self.width))
        phys_y = self.top + int(round((y0 / 1000.0) * self.height))
        phys_w = max(16, int(round((w_n / 1000.0) * self.width)))
        phys_h = max(16, int(round((h_n / 1000.0) * self.height)))

        buf = io.BytesIO()
        crop.save(buf, format="JPEG", quality=jpeg_quality, optimize=False)
        cw, ch = crop.size
        return ScreenShot(
            width=phys_w,
            height=phys_h,
            left=phys_x,
            top=phys_y,
            png_bytes=b"",
            jpeg_bytes=buf.getvalue(),
            image_width=cw,
            image_height=ch,
            monitor_index=self.monitor_index,
            dpi_scale_pct=self.dpi_scale_pct,
            _pil_image=crop,
        )


def format_display_spec(shot: ScreenShot | None, quality: str = "balanced") -> str:
    """Emit exact monitor geometry & scaling so vision models never guess coordinates from downscaled JPEGs."""
    if shot is None:
        return ""
    img_w = shot.image_width or shot.width
    img_h = shot.image_height or shot.height
    return (
        f"[Display Spec] monitor={shot.monitor_index} | "
        f"physical={shot.width}x{shot.height} | origin=({shot.left},{shot.top}) | "
        f"dpi_scale={shot.dpi_scale_pct}% | sent_image={img_w}x{img_h} ({quality}) | "
        "coord_system=normalized 0..1000 relative to physical monitor bounds"
    )


class ScreenCapture:
    """Thread-safe screen capturer using per-thread mss handles & LANCZOS resampling."""

    _tls = threading.local()

    @classmethod
    def _get_sct(cls):
        ensure_dpi_aware()
        sct = getattr(cls._tls, "sct", None)
        if sct is None:
            factory = getattr(mss, "MSS", mss.mss)
            sct = factory()
            cls._tls.sct = sct
        return sct

    @staticmethod
    def list_displays() -> list[DisplayInfo]:
        ensure_dpi_aware()
        factory = getattr(mss, "MSS", mss.mss)
        displays: list[DisplayInfo] = []
        with factory() as sct:
            for idx in range(1, len(sct.monitors)):
                mon = sct.monitors[idx]
                left = int(mon["left"])
                top = int(mon["top"])
                width = int(mon["width"])
                height = int(mon["height"])
                is_primary = left == 0 and top == 0
                scale_pct = get_monitor_dpi_scale(left, top, width, height)
                label = (
                    f"Display {idx}"
                    + (" (Primary)" if is_primary else "")
                    + f" — {width}×{height} @ {scale_pct}% at ({left}, {top})"
                )
                displays.append(
                    DisplayInfo(
                        index=idx,
                        name=label,
                        left=left,
                        top=top,
                        width=width,
                        height=height,
                        is_primary=is_primary,
                        dpi_scale_pct=scale_pct,
                    )
                )
        return displays

    @staticmethod
    def get_display(monitor_index: int = 1) -> DisplayInfo | None:
        displays = ScreenCapture.list_displays()
        for d in displays:
            if d.index == monitor_index:
                return d
        return displays[0] if displays else None

    def capture(
        self,
        monitor_index: int = 1,
        max_edge: int = 1280,
        jpeg_quality: int = 80,
        include_png: bool = False,
    ) -> ScreenShot:
        sct = self._get_sct()
        monitors = sct.monitors
        idx = monitor_index if 0 < monitor_index < len(monitors) else 1
        mon = monitors[idx]
        raw = sct.grab(mon)
        img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")

        orig_w, orig_h = img.size
        send_img = img
        if max(orig_w, orig_h) > max_edge:
            scale = max_edge / float(max(orig_w, orig_h))
            send_img = img.resize(
                (max(1, int(orig_w * scale)), max(1, int(orig_h * scale))),
                Image.Resampling.LANCZOS,
            )

        jpeg_buf = io.BytesIO()
        send_img.save(jpeg_buf, format="JPEG", quality=max(45, min(95, jpeg_quality)), optimize=False)
        png_bytes = b""
        if include_png:
            png_buf = io.BytesIO()
            send_img.save(png_buf, format="PNG")
            png_bytes = png_buf.getvalue()

        sw, sh = send_img.size
        left = int(mon["left"])
        top = int(mon["top"])
        return ScreenShot(
            width=orig_w,
            height=orig_h,
            left=left,
            top=top,
            png_bytes=png_bytes,
            jpeg_bytes=jpeg_buf.getvalue(),
            image_width=sw,
            image_height=sh,
            monitor_index=idx,
            dpi_scale_pct=get_monitor_dpi_scale(left, top, orig_w, orig_h),
            _pil_image=send_img,
        )


class FrameStreamBuffer:
    """Background ring buffer capturing 2-3 FPS so visual turns get an instant live frame."""

    def __init__(
        self,
        capturer: ScreenCapture | None = None,
        fps: float = 2.5,
        max_frames: int = 6,
    ) -> None:
        import collections
        import threading
        import time

        self._capturer = capturer or ScreenCapture()
        self._interval = 1.0 / max(0.2, min(5.0, float(fps)))
        self._buf: collections.deque[tuple[float, ScreenShot]] = collections.deque(maxlen=max(1, max_frames))
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._monitor_index = 1
        self._max_dim = 1280
        self._jpeg_quality = 72
        self._time = time

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def configure(self, monitor_index: int = 1, max_dim: int = 1280, jpeg_quality: int = 72) -> None:
        """Update capture settings (monitor, max image size, JPEG quality) safely while running."""
        with self._lock:
            self._monitor_index = max(1, int(monitor_index or 1))
            self._max_dim = max(640, int(max_dim or 1280))
            self._jpeg_quality = max(45, min(95, int(jpeg_quality or 72)))

    def start(self) -> None:
        """Start the background screenshot loop if it isn't already running."""
        import threading

        with self._lock:
            if self.running:
                return
            self._stop.clear()
            self._thread = threading.Thread(target=self._loop, name="VeilFrameStream", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        """Stop the background screenshot loop and free buffered images from memory."""
        self._stop.set()
        with self._lock:
            thread = self._thread
            self._thread = None
        if thread is not None and thread.is_alive():
            thread.join(timeout=1.5)
        with self._lock:
            self._buf.clear()

    def latest(self, max_age_sec: float = 1.5) -> ScreenShot | None:
        """Return the newest buffered screenshot if it is fresher than `max_age_sec`, else None."""
        with self._lock:
            if not self._buf:
                return None
            ts, shot = self._buf[-1]
        if (self._time.monotonic() - ts) <= max_age_sec:
            return shot
        return None

    def _loop(self) -> None:
        """Continuously grab frames at the target FPS and push them into the ring buffer."""
        while not self._stop.is_set():
            started = self._time.monotonic()
            with self._lock:
                mon = self._monitor_index
                max_edge = self._max_dim
                quality = self._jpeg_quality
            try:
                shot = self._capturer.capture(
                    max_edge=max_edge,
                    jpeg_quality=quality,
                    monitor_index=mon,
                )
                with self._lock:
                    self._buf.append((self._time.monotonic(), shot))
            except Exception:
                pass
            elapsed = self._time.monotonic() - started
            wait_s = max(0.05, self._interval - elapsed)
            self._stop.wait(wait_s)
