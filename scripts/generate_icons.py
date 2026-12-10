#!/usr/bin/env python3
"""Generate Swiss-minimalist PWA SVG and supersampled PNG icons for myHome."""

from __future__ import annotations

import math
from pathlib import Path
from PIL import Image, ImageDraw


ICONS_DIR = Path(__file__).resolve().parent.parent / "public" / "icons"

SVG_CONTENT = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" width="512" height="512" role="img" aria-label="myHome">
  <rect width="512" height="512" fill="#111111"/>
  <path d="M156 244 L256 156 L356 244 V356 H156 Z" fill="none" stroke="#FAFAFA" stroke-width="24" stroke-linejoin="miter" stroke-linecap="square"/>
  <circle cx="256" cy="278" r="22" fill="#2FA66A"/>
</svg>
"""


def draw_icon(size: int, maskable: bool = False) -> Image.Image:
    """Render the geometric monolith + signal dot at 4x supersampling for crisp edges."""
    scale = 4
    canvas_size = size * scale
    img = Image.new("RGB", (canvas_size, canvas_size), "#111111")
    draw = ImageDraw.Draw(img)

    # Coordinate mapping from 512x512 design space; maskable keeps extra breathing room
    factor = canvas_size / 512.0
    inset_scale = 0.88 if maskable else 1.0
    center = 256.0

    def pt(x: float, y: float) -> tuple[float, float]:
        sx = center + (x - center) * inset_scale
        sy = center + (y - center) * inset_scale
        return (sx * factor, sy * factor)

    # Outer and inner polygon for crisp sharp-miter stroke (stroke-width 24 in 512 space)
    half_stroke = 12.0 * inset_scale

    # House vertices: top apex (256, 156), right eave (356, 244), bottom-right (356, 356),
    # bottom-left (156, 356), left eave (156, 244)
    # Compute exact miter offsets for roof slope dx=100, dy=88
    dx, dy = 100.0, 88.0
    roof_len = math.hypot(dx, dy)
    # Unit outward normal of right roof (100, 88) -> (88, -100)/len
    # Apex y-shift along vertical axis: half_stroke / (dx / roof_len)
    apex_shift = half_stroke * roof_len / dx
    # Eave intersection of roof line with vertical wall x = 356 ± half_stroke:
    # Roof line y = 156 + (88/100)*(x - 256) shifted vertically by ∓ apex_shift
    eave_y_outer = 244.0 - apex_shift + (dy / dx) * half_stroke
    eave_y_inner = 244.0 + apex_shift - (dy / dx) * half_stroke

    outer = [
        pt(256.0, 156.0 - apex_shift),
        pt(356.0 + half_stroke, eave_y_outer),
        pt(356.0 + half_stroke, 356.0 + half_stroke),
        pt(156.0 - half_stroke, 356.0 + half_stroke),
        pt(156.0 - half_stroke, eave_y_outer),
    ]
    inner = [
        pt(256.0, 156.0 + apex_shift),
        pt(356.0 - half_stroke, eave_y_inner),
        pt(356.0 - half_stroke, 356.0 - half_stroke),
        pt(156.0 + half_stroke, 356.0 - half_stroke),
        pt(156.0 + half_stroke, eave_y_inner),
    ]

    draw.polygon(outer, fill="#FAFAFA")
    draw.polygon(inner, fill="#111111")

    # Single green signal dot at (256, 278), r=22
    cx, cy = pt(256.0, 278.0)
    r = 22.0 * inset_scale * factor
    draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill="#2FA66A")

    return img.resize((size, size), Image.Resampling.LANCZOS)


def main() -> None:
    ICONS_DIR.mkdir(parents=True, exist_ok=True)
    (ICONS_DIR / "icon.svg").write_text(SVG_CONTENT, encoding="utf-8")
    draw_icon(192, maskable=False).save(ICONS_DIR / "icon-192.png", format="PNG", optimize=True)
    draw_icon(512, maskable=False).save(ICONS_DIR / "icon-512.png", format="PNG", optimize=True)
    draw_icon(512, maskable=True).save(
        ICONS_DIR / "icon-512-maskable.png", format="PNG", optimize=True
    )
    print(f"Generated icons in {ICONS_DIR}")


if __name__ == "__main__":
    main()
