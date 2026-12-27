"""Multi-monitor DPI-aware native-resolution screen capture (`dxcam` primary with `winrt` -> `mss` fallback) + local settle detection."""

from __future__ import annotations

import base64
import io
import re
import sys
import threading
import time
from dataclasses import dataclass, field
from typing import Any

import mss
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .dpi import ensure_dpi_aware, get_monitor_dpi_scale

_OUTPUT_INFO_RE = re.compile(
    r"Device\[(\d+)\]\s+Output\[(\d+)\]:\s+Res:\((\d+),\s*(\d+)\).*?Primary:(True|False)",
    flags=re.IGNORECASE,
)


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
    backend: str = "mss"
    _pil_image: Image.Image | None = field(default=None, repr=False, compare=False)

    @property
    def jpeg_base64(self) -> str:
        return base64.b64encode(self.jpeg_bytes).decode("ascii")

    @property
    def png_base64(self) -> str:
        return base64.b64encode(self.png_bytes).decode("ascii")

    def resolve_coords(self, x: float, y: float, coord_space: str = "pixel") -> tuple[int, int]:
        """Map (x, y) into absolute virtual-desktop physical pixels."""
        space = (coord_space or "pixel").strip().lower()
        if space == "norm":
            return self.norm_to_screen(x, y)
        fx, fy = float(x), float(y)
        if space == "absolute":
            return int(round(fx)), int(round(fy))
        px = int(round(self.left + max(0.0, min(float(max(1, self.width - 1)), fx))))
        py = int(round(self.top + max(0.0, min(float(max(1, self.height - 1)), fy))))
        return px, py

    def norm_to_screen(self, nx: float, ny: float) -> tuple[int, int]:
        clamped_x = max(0.0, min(1000.0, float(nx)))
        clamped_y = max(0.0, min(1000.0, float(ny)))
        px = int(round(self.left + (clamped_x / 1000.0) * max(1, self.width - 1)))
        py = int(round(self.top + (clamped_y / 1000.0) * max(1, self.height - 1)))
        return px, py

    def crop_pixel_rect(self, rect: list[int] | tuple[int, int, int, int], pad: int = 48, jpeg_quality: int = 85) -> "ScreenShot":
        """Crop tightly around a monitor-relative physical pixel rect [x, y, w, h] with padding (no resizing)."""
        rx, ry, rw, rh = [int(v) for v in rect]
        img = self._pil_image if self._pil_image is not None else Image.open(io.BytesIO(self.jpeg_bytes)).convert("RGB")
        sw, sh = img.size
        x1 = max(0, rx - pad)
        y1 = max(0, ry - pad)
        x2 = min(sw, rx + rw + pad)
        y2 = min(sh, ry + rh + pad)
        if x2 - x1 < 16 or y2 - y1 < 16:
            return self
        crop = img.crop((x1, y1, x2, y2))
        cw, ch = crop.size
        buf = io.BytesIO()
        crop.save(buf, format="JPEG", quality=max(55, min(95, jpeg_quality)), optimize=False)
        return ScreenShot(
            width=cw,
            height=ch,
            left=self.left + x1,
            top=self.top + y1,
            png_bytes=b"",
            jpeg_bytes=buf.getvalue(),
            image_width=cw,
            image_height=ch,
            monitor_index=self.monitor_index,
            dpi_scale_pct=self.dpi_scale_pct,
            backend=self.backend,
            _pil_image=crop,
        )

    def with_som_badges(self, controls: list, max_items: int = 30, jpeg_quality: int = 84) -> "ScreenShot":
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
            backend=self.backend,
            _pil_image=img,
        )


def format_display_spec(shot: ScreenShot | None) -> str:
    if shot is None:
        return ""
    return (
        f"[Display Spec] monitor={shot.monitor_index} | "
        f"physical={shot.width}x{shot.height} | origin=({shot.left},{shot.top}) | "
        f"dpi_scale={shot.dpi_scale_pct}% | backend={shot.backend} | coord_space=pixel"
    )


def compute_changed_bbox(
    before: np.ndarray | None,
    after: np.ndarray | None,
    *,
    diff_threshold: float = 14.0,
    stride: int = 4,
    min_changed_samples: int = 4,
) -> list[int] | None:
    """Compute [x, y, w, h] pixel bounding box where two RGB frames differ, ignoring caret-sized noise."""
    if before is None or after is None or before.shape != after.shape or before.ndim < 2:
        return None
    step = max(1, int(stride))
    b_sub = before[::step, ::step].astype(np.int16)
    a_sub = after[::step, ::step].astype(np.int16)
    diff = np.max(np.abs(a_sub - b_sub), axis=-1) if b_sub.ndim == 3 else np.abs(a_sub - b_sub)
    ys, xs = np.where(diff >= float(diff_threshold))
    if xs.size < max(1, int(min_changed_samples)) or ys.size == 0:
        return None
    h, w = before.shape[:2]
    x1 = int(xs.min()) * step
    y1 = int(ys.min()) * step
    x2 = min(w, (int(xs.max()) + 1) * step)
    y2 = min(h, (int(ys.max()) + 1) * step)
    return [x1, y1, max(1, x2 - x1), max(1, y2 - y1)]


def _parse_dxcam_outputs(info_text: str) -> list[dict[str, Any]]:
    outs: list[dict[str, Any]] = []
    for m in _OUTPUT_INFO_RE.finditer(info_text or ""):
        outs.append(
            {
                "device_idx": int(m.group(1)),
                "output_idx": int(m.group(2)),
                "width": int(m.group(3)),
                "height": int(m.group(4)),
                "is_primary": m.group(5).lower() == "true",
            }
        )
    return outs


class ScreenCapture:
    """Native full-res capture using `dxcam` (dxgi -> winrt) with automatic `mss` fallback + local settle detection."""

    _tls = threading.local()

    def __init__(self, prefer_dxcam: bool = True) -> None:
        self._prefer_dxcam = prefer_dxcam
        self._dxcam_lock = threading.Lock()
        self._cameras: dict[int, tuple[Any, str]] = {}
        self._logged_backend: str = ""
        self.active_backend: str = "mss"

    def _log_backend_once(self, backend: str) -> None:
        if backend != self._logged_backend:
            self._logged_backend = backend
            self.active_backend = backend
            print(f"[veil-screen] capture backend={backend}", file=sys.stderr, flush=True)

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

    def _resolve_dxcam_indices(self, disp: DisplayInfo) -> tuple[int, int]:
        import dxcam

        outs = _parse_dxcam_outputs(dxcam.output_info())
        if not outs:
            return 0, max(0, disp.index - 1)
        # Match primary + exact resolution first, then resolution match, then index fallback
        for o in outs:
            if o["is_primary"] == disp.is_primary and o["width"] == disp.width and o["height"] == disp.height:
                return o["device_idx"], o["output_idx"]
        for o in outs:
            if o["width"] == disp.width and o["height"] == disp.height:
                return o["device_idx"], o["output_idx"]
        pick = outs[min(len(outs) - 1, max(0, disp.index - 1))]
        return pick["device_idx"], pick["output_idx"]

    def _get_dxcam_camera(self, disp: DisplayInfo) -> tuple[Any, str] | None:
        if not self._prefer_dxcam or sys.platform != "win32":
            return None
        with self._dxcam_lock:
            cached = self._cameras.get(disp.index)
            if cached is not None:
                return cached
            try:
                import dxcam

                dev_idx, out_idx = self._resolve_dxcam_indices(disp)
                for backend_name in ("dxgi", "winrt"):
                    try:
                        cam = dxcam.create(
                            device_idx=dev_idx,
                            output_idx=out_idx,
                            output_color="RGB",
                            backend=backend_name,
                            processor_backend="numpy",
                        )
                        if cam is not None:
                            tag = f"dxcam:{backend_name}"
                            self._cameras[disp.index] = (cam, tag)
                            self._log_backend_once(tag)
                            return cam, tag
                    except Exception:
                        continue
            except Exception:
                return None
        return None

    def _drop_dxcam_camera(self, monitor_index: int) -> None:
        with self._dxcam_lock:
            entry = self._cameras.pop(monitor_index, None)
            if entry is not None:
                try:
                    entry[0].release()
                except Exception:
                    pass

    def grab_array(
        self,
        monitor_index: int = 1,
        region: tuple[int, int, int, int] | None = None,
    ) -> tuple[np.ndarray, DisplayInfo, str]:
        """Grab a native-resolution RGB numpy array via dxcam (dxgi -> winrt) with automatic mss fallback."""
        disp = self.get_display(monitor_index) or DisplayInfo(1, "Display 1", 0, 0, 1920, 1080, True, 100)
        cam_entry = self._get_dxcam_camera(disp)
        if cam_entry is not None:
            cam, tag = cam_entry
            try:
                frame = cam.grab(region=region, new_frame_only=False)
                if frame is not None and getattr(frame, "size", 0) > 0:
                    return frame, disp, tag
            except Exception:
                self._drop_dxcam_camera(disp.index)

        # Fallback: mss
        self._log_backend_once("mss")
        sct = self._get_sct()
        monitors = sct.monitors
        idx = disp.index if 0 < disp.index < len(monitors) else 1
        mon = dict(monitors[idx])
        if region is not None:
            rx1, ry1, rx2, ry2 = region
            mon = {
                "left": int(mon["left"]) + int(rx1),
                "top": int(mon["top"]) + int(ry1),
                "width": max(1, int(rx2) - int(rx1)),
                "height": max(1, int(ry2) - int(ry1)),
            }
        raw = sct.grab(mon)
        img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
        return np.asarray(img, dtype=np.uint8), disp, "mss"

    def _array_to_shot(
        self,
        arr: np.ndarray,
        disp: DisplayInfo,
        backend: str,
        *,
        jpeg_quality: int = 85,
        include_png: bool = False,
    ) -> ScreenShot:
        img = Image.fromarray(arr, mode="RGB")
        orig_w, orig_h = img.size
        jpeg_buf = io.BytesIO()
        img.save(jpeg_buf, format="JPEG", quality=max(50, min(95, jpeg_quality)), optimize=False)
        png_bytes = b""
        if include_png:
            png_buf = io.BytesIO()
            img.save(png_buf, format="PNG")
            png_bytes = png_buf.getvalue()
        return ScreenShot(
            width=orig_w,
            height=orig_h,
            left=disp.left,
            top=disp.top,
            png_bytes=png_bytes,
            jpeg_bytes=jpeg_buf.getvalue(),
            image_width=orig_w,
            image_height=orig_h,
            monitor_index=disp.index,
            dpi_scale_pct=disp.dpi_scale_pct,
            backend=backend,
            _pil_image=img,
        )

    def capture(
        self,
        monitor_index: int = 1,
        jpeg_quality: int = 85,
        include_png: bool = False,
    ) -> ScreenShot:
        """Capture native full-resolution monitor frame (no resizing) with origin, DPI & backend metadata."""
        arr, disp, backend = self.grab_array(monitor_index=monitor_index)
        return self._array_to_shot(arr, disp, backend, jpeg_quality=jpeg_quality, include_png=include_png)

    def wait_for_settle(
        self,
        *,
        before_frame: np.ndarray | None = None,
        monitor_index: int = 1,
        region: tuple[int, int, int, int] | None = None,
        min_wait_ms: int = 50,
        stable_ms: int = 90,
        max_wait_ms: int = 700,
        diff_threshold: float = 14.0,
        jpeg_quality: int = 85,
    ) -> dict[str, Any]:
        """Briefly poll locally after an action until pixels settle (zero continuous background loop)."""
        t0 = time.monotonic()
        if min_wait_ms > 0:
            time.sleep(min_wait_ms / 1000.0)

        prev_arr, disp, backend = self.grab_array(monitor_index=monitor_index, region=region)
        stable_since = time.monotonic()
        settled = False

        while True:
            elapsed_ms = (time.monotonic() - t0) * 1000.0
            if elapsed_ms >= max_wait_ms:
                break
            time.sleep(0.03)
            cur_arr, disp, backend = self.grab_array(monitor_index=monitor_index, region=region)
            # Ignore caret-sized / clock-sized pixel blinks (<48 strided samples, ~0.04% of 1080p) when checking stability
            if compute_changed_bbox(prev_arr, cur_arr, diff_threshold=diff_threshold, min_changed_samples=48) is None:
                if (time.monotonic() - stable_since) * 1000.0 >= stable_ms:
                    settled = True
                    prev_arr = cur_arr
                    break
            else:
                prev_arr = cur_arr
                stable_since = time.monotonic()

        settle_ms = round((time.monotonic() - t0) * 1000.0, 1)
        changed_bbox = compute_changed_bbox(before_frame, prev_arr, diff_threshold=diff_threshold, min_changed_samples=4)
        shot = self._array_to_shot(prev_arr, disp, backend, jpeg_quality=jpeg_quality)
        return {
            "settled": settled,
            "settle_ms": settle_ms,
            "changed_bbox": changed_bbox,
            "shot": shot,
        }

    def close(self) -> None:
        with self._dxcam_lock:
            for cam, _ in self._cameras.values():
                try:
                    cam.release()
                except Exception:
                    pass
            self._cameras.clear()

    def locate_text_on_monitor(
        self,
        target_text: str,
        *,
        monitor_index: int = 1,
        uia: Any | None = None,
    ) -> dict[str, Any] | None:
        """Locate `target_text` on `monitor_index` via Windows OCR (`winocr` / `rapidocr`) with UIA fallback."""
        query = (target_text or "").strip()
        if not query:
            return None
        try:
            arr, disp, _ = self.grab_array(monitor_index=monitor_index)
            hit = find_text_bbox_in_image(arr, query, origin_x=disp.left, origin_y=disp.top)
            if hit is not None:
                return hit
        except Exception:
            pass

        if uia is not None and hasattr(uia, "find_control"):
            try:
                ctrl = uia.find_control(query)
                if ctrl is not None and getattr(ctrl, "width", 0) > 0 and getattr(ctrl, "height", 0) > 0:
                    x, y, w, h = int(ctrl.x), int(ctrl.y), int(ctrl.width), int(ctrl.height)
                    return {
                        "x": x,
                        "y": y,
                        "w": w,
                        "h": h,
                        "cx": round(x + w / 2.0, 1),
                        "cy": round(y + h / 2.0, 1),
                        "text": str(getattr(ctrl, "name", "") or query),
                        "source": "uia",
                    }
            except Exception:
                pass
        return None


def _norm_ocr_token(s: str) -> str:
    return (s or "").strip().strip(".,;:!?\"'()[]{}<>").lower()


def find_text_bbox_in_image(
    img_or_arr: Any,
    target_text: str,
    *,
    origin_x: int = 0,
    origin_y: int = 0,
) -> dict[str, Any] | None:
    """Run Windows OCR (`winocr` -> `rapidocr` fallback) on an RGB image/array and return physical pixel bbox."""
    query = " ".join((target_text or "").strip().split())
    if not query:
        return None

    if isinstance(img_or_arr, Image.Image):
        pil_img = img_or_arr.convert("RGB")
    else:
        pil_img = Image.fromarray(np.asarray(img_or_arr, dtype=np.uint8), mode="RGB")

    q_low = query.lower()
    q_tokens = [t for t in (_norm_ocr_token(w) for w in query.split()) if t]
    if not q_tokens:
        q_tokens = [q_low]

    best: tuple[int, dict[str, Any]] | None = None

    # 1. Primary: in-process Windows.Media.Ocr via winocr (~15ms, native word bounding rects)
    try:
        import winocr

        ocr_res = winocr.recognize_pil_sync(pil_img, "en")
        lines = ocr_res.get("lines") if isinstance(ocr_res, dict) else []
        for ln in lines or []:
            if not isinstance(ln, dict):
                continue
            words = [w for w in (ln.get("words") or []) if isinstance(w, dict) and isinstance(w.get("bounding_rect"), dict)]
            if not words:
                continue
            w_norms = [_norm_ocr_token(str(w.get("text") or "")) for w in words]
            n_q = len(q_tokens)

            # Check contiguous N-word spans first (exact phrase match = score 100, prefix/substring = score 70)
            for i in range(len(words)):
                for span_len in (n_q, 1) if n_q > 1 else (1,):
                    if i + span_len > len(words):
                        continue
                    span_words = words[i : i + span_len]
                    span_norms = w_norms[i : i + span_len]
                    joined_norm = " ".join(span_norms)
                    joined_raw = " ".join(str(sw.get("text") or "") for sw in span_words).strip()
                    score = 0
                    if span_len == n_q and span_norms == q_tokens:
                        score = 100
                    elif q_low == joined_raw.lower() or q_low == joined_norm:
                        score = 95
                    elif span_len == n_q and all(qt in sn for qt, sn in zip(q_tokens, span_norms)):
                        score = 80
                    elif n_q == 1 and q_tokens[0] in span_norms[0]:
                        score = 65
                    if score <= 0:
                        continue

                    x1 = min(float(sw["bounding_rect"].get("x", 0.0)) for sw in span_words)
                    y1 = min(float(sw["bounding_rect"].get("y", 0.0)) for sw in span_words)
                    x2 = max(
                        float(sw["bounding_rect"].get("x", 0.0)) + float(sw["bounding_rect"].get("width", 0.0))
                        for sw in span_words
                    )
                    y2 = max(
                        float(sw["bounding_rect"].get("y", 0.0)) + float(sw["bounding_rect"].get("height", 0.0))
                        for sw in span_words
                    )
                    px = origin_x + x1
                    py = origin_y + y1
                    pw = max(2.0, x2 - x1)
                    ph = max(2.0, y2 - y1)
                    cand = {
                        "x": round(px, 1),
                        "y": round(py, 1),
                        "w": round(pw, 1),
                        "h": round(ph, 1),
                        "cx": round(px + pw / 2.0, 1),
                        "cy": round(py + ph / 2.0, 1),
                        "text": joined_raw,
                        "source": "winocr",
                    }
                    if best is None or score > best[0]:
                        best = (score, cand)
                        if score == 100:
                            return cand
        if best is not None:
            return best[1]
    except Exception:
        pass

    # 2. Optional fallback: rapidocr_onnxruntime if installed
    try:
        from rapidocr_onnxruntime import RapidOCR  # type: ignore

        engine = RapidOCR()
        result, _ = engine(np.asarray(pil_img))
        for item in result or []:
            box, txt, _conf = item
            if q_low in str(txt or "").lower():
                xs = [float(pt[0]) for pt in box]
                ys = [float(pt[1]) for pt in box]
                x1, y1, x2, y2 = min(xs), min(ys), max(xs), max(ys)
                px, py = origin_x + x1, origin_y + y1
                pw, ph = max(2.0, x2 - x1), max(2.0, y2 - y1)
                return {
                    "x": round(px, 1),
                    "y": round(py, 1),
                    "w": round(pw, 1),
                    "h": round(ph, 1),
                    "cx": round(px + pw / 2.0, 1),
                    "cy": round(py + ph / 2.0, 1),
                    "text": str(txt),
                    "source": "rapidocr",
                }
    except Exception:
        pass

    return None
