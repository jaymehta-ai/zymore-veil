"""Generate Veil Windows icons (.ico, .png) and Inno Setup wizard bitmaps from the source logo."""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

DEFAULT_SRC = Path(__file__).resolve().parents[1] / "veil" / "assets" / "zymore_buddy.png"


def make_squircle_badge(mark: Image.Image, size: int = 512) -> Image.Image:
    bbox = mark.getbbox()
    trimmed = mark.crop(bbox) if bbox else mark
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))

    pad = int(size * 0.04)
    radius = int(size * 0.23)

    # Dark obsidian rounded-square icon background so white arrow pops on light & dark themes
    bg = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(bg)
    draw.rounded_rectangle([pad, pad, size - pad, size - pad], radius=radius, fill=(10, 10, 12, 255))
    draw.rounded_rectangle(
        [pad + 2, pad + 2, size - pad - 2, size - pad - 2],
        radius=radius - 2,
        outline=(255, 255, 255, 72),
        width=max(2, size // 128),
    )

    # Subtle monochrome warm inner glow behind the buddy
    glow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(glow)
    cx, cy = size // 2, size // 2
    gr = int(size * 0.28)
    gdraw.ellipse([cx - gr, cy - gr, cx + gr, cy + gr], fill=(250, 250, 250, 28))
    glow = glow.filter(ImageFilter.GaussianBlur(radius=size * 0.09))
    canvas = Image.alpha_composite(canvas, bg)
    canvas = Image.alpha_composite(canvas, glow)

    # Center trimmed mark cleanly inside badge
    max_inner = int(size * 0.72)
    tw, th = trimmed.size
    scale = min(max_inner / float(tw), max_inner / float(th))
    nw, nh = max(1, int(tw * scale)), max(1, int(th * scale))
    resized = trimmed.resize((nw, nh), Image.Resampling.LANCZOS)
    canvas.alpha_composite(resized, ((size - nw) // 2, (size - nh) // 2))
    return canvas


def build_all(src_path: Path = DEFAULT_SRC) -> None:
    repo_root = Path(__file__).resolve().parents[1]
    assets_dir = repo_root / "veil" / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)

    # Use the original zymore_buddy.png directly (no invented outer squircle border or glow).
    raw = Image.open(src_path).convert("RGBA")
    bbox = raw.getbbox()
    trimmed = raw.crop(bbox) if bbox else raw

    mark_512 = trimmed.resize((512, 512), Image.Resampling.LANCZOS)
    mark_512.save(assets_dir / "logo_mark.png", format="PNG")
    mark_512.save(assets_dir / "logo.png", format="PNG")

    # Multi-resolution Windows .ico built straight from the original icon asset
    ico_sizes = [(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (24, 24), (16, 16)]
    mark_512.save(assets_dir / "veil.ico", format="ICO", sizes=ico_sizes)

    # Inno Setup large sidebar banner (164x314 RGB BMP)
    large = Image.new("RGB", (164, 314), (9, 13, 24))
    ldraw = ImageDraw.Draw(large)
    for y in range(314):
        t = y / 313.0
        r = int(9 + (16 - 9) * t)
        g = int(13 + (24 - 13) * t)
        b = int(24 + (44 - 24) * t)
        ldraw.line([(0, y), (163, y)], fill=(r, g, b))
    icon_116 = mark_512.resize((116, 116), Image.Resampling.LANCZOS)
    large_rgba = large.convert("RGBA")
    large_rgba.alpha_composite(icon_116, (24, 48))
    large_rgba.convert("RGB").save(assets_dir / "wizard_large.bmp", format="BMP")

    # Inno Setup small corner bitmap (55x58 RGB BMP)
    small = Image.new("RGBA", (55, 58), (240, 244, 248, 255))
    icon_50 = mark_512.resize((50, 50), Image.Resampling.LANCZOS)
    small.alpha_composite(icon_50, (2, 4))
    small.convert("RGB").save(assets_dir / "wizard_small.bmp", format="BMP")
    print(f"Generated assets in {assets_dir}")


if __name__ == "__main__":
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_SRC
    build_all(src)
