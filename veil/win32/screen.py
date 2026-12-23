"""Multi-monitor DPI-aware native-resolution screen capture and Set-of-Mark annotation using mss + Pillow."""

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

    def resolve_coords(self, x: float, y: float, coord_space: str = "pixel") -> tuple[int, int]:
        """Map (x, y) into absolute virtual-desktop physical pixels.

        Default 'pixel' treats (x, y) as 1:1 physical pixels on this monitor (or absolute virtual-desktop
        pixels when already offset by monitor origin). Only maps 0..1000 when coord_space=='norm'.
        """
        space = (coord_space or "pixel").strip().lower()
        if space == "norm":
            return self.norm_to_screen(x, y)
        fx, fy = float(x), float(y)
        if space == "absolute":
            return int(round(fx)), int(round(fy))
        # Monitor-relative physical pixels -> virtual-desktop physical pixels
        px = int(round(self.left + max(0.0, min(float(max(1, self.width - 1)), fx))))
        py = int(round(self.top + max(0.0, min(float(max(1, self.height - 1)), fy))))
        return px, py

    def norm_to_screen(self, nx: float, ny: float) -> tuple[int, int]:
        """Convert explicit normalized [0..1000] coordinates into absolute Windows physical pixels."""
        clamped_x = max(0.0, min(1000.0, float(nx)))
        clamped_y = max(0.0, min(1000.0, float(ny)))
        px = int(round(self.left + (clamped_x / 1000.0) * max(1, self.width - 1)))
        py = int(round(self.top + (clamped_y / 1000.0) * max(1, self.height - 1)))
        return px, py

    def with_som_badges(self, controls: list, max_items: int = 30, jpeg_quality: int = 84) -> "ScreenShot":
        """Render clean Set-of-Mark [N] numbered badges onto a copy of the native screenshot."""
        if not controls:
            return self
        img = self._pil_image.copy() if self._pil_image is not None else Image.open(io.BytesIO(self.jpeg_bytes)).convert("RGB")
        sw, sh = img.size
        sx = sw / float(max(1, self.width))
        sy = sh / float(max(1, self.height))
        draw = ImageDraw.Draw(img)
        font = ImageFont.load_default()

        for ctrl in controls[:max_items]:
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
        img.save(buf, format="JPEG", quality=max(55, min(95, jpeg_quality)), optimize=False)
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


def format_display_spec(shot: ScreenShot | None) -> str:
    """Emit exact monitor geometry & DPI metadata so pixel coordinates align 1:1 with the screenshot."""
    if shot is None:
        return ""
    return (
        f"[Display Spec] monitor={shot.monitor_index} | "
        f"physical={shot.width}x{shot.height} | origin=({shot.left},{shot.top}) | "
        f"dpi_scale={shot.dpi_scale_pct}% | coord_space=pixel (1:1 native image pixels)"
    )


class ScreenCapture:
    """Thread-safe native-resolution screen capturer using per-thread mss handles."""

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
        jpeg_quality: int = 85,
        include_png: bool = False,
    ) -> ScreenShot:
        """Capture native full-resolution monitor frame (no resizing) with origin & DPI metadata."""
        sct = self._get_sct()
        monitors = sct.monitors
        idx = monitor_index if 0 < monitor_index < len(monitors) else 1
        mon = monitors[idx]
        raw = sct.grab(mon)
        img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")

        orig_w, orig_h = img.size
        jpeg_buf = io.BytesIO()
        img.save(jpeg_buf, format="JPEG", quality=max(50, min(95, jpeg_quality)), optimize=False)
        png_bytes = b""
        if include_png:
            png_buf = io.BytesIO()
            img.save(png_buf, format="PNG")
            png_bytes = png_buf.getvalue()

        left = int(mon["left"])
        top = int(mon["top"])
        return ScreenShot(
            width=orig_w,
            height=orig_h,
            left=left,
            top=top,
            png_bytes=png_bytes,
            jpeg_bytes=jpeg_buf.getvalue(),
            image_width=orig_w,
            image_height=orig_h,
            monitor_index=idx,
            dpi_scale_pct=get_monitor_dpi_scale(left, top, orig_w, orig_h),
            _pil_image=img,
        )
