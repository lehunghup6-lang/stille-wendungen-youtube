"""Generate Premium European Audio-Cinema Brand Kit for Stille Wendungen:
  - Avatar:    800x800 PNG (ultra-legible gold monogram & acoustic turning-point emblem even at 40x40)
  - Banner:    2560x1440 PNG (all typography/logo strictly centered in 1546x423 Safe Area)
  - Watermark: 150x150 transparent PNG (clean subtle champagne-gold emblem)
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from config.settings import BRAND_DIR, CHANNEL_NAME, CHANNEL_TAGLINE_DE, find_font_path


def _font(name: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(find_font_path(name)), size)


def _radial_obsidian_bg(w: int, h: int, cx: float, cy: float, c_in=(26, 22, 30), c_out=(8, 8, 12)) -> Image.Image:
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    rx = max(1.0, w * 0.56)
    ry = max(1.0, h * 0.62)
    d = np.clip(np.sqrt(((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2), 0.0, 1.0) ** 1.25
    arr = np.zeros((h, w, 3), dtype=np.uint8)
    for i in range(3):
        arr[:, :, i] = np.clip(c_in[i] * (1.0 - d) + c_out[i] * d, 0, 255).astype(np.uint8)
    # Subtle warm gold vignette halo
    halo = np.exp(-(((xx - cx) / (w * 0.28)) ** 2 + ((yy - cy) / (h * 0.34)) ** 2)) * 22.0
    arr[:, :, 0] = np.clip(arr[:, :, 0].astype(np.float32) + halo * 1.05, 0, 255).astype(np.uint8)
    arr[:, :, 1] = np.clip(arr[:, :, 1].astype(np.float32) + halo * 0.78, 0, 255).astype(np.uint8)
    arr[:, :, 2] = np.clip(arr[:, :, 2].astype(np.float32) + halo * 0.32, 0, 255).astype(np.uint8)
    return Image.fromarray(arr, mode="RGB")


def _draw_emblem(base: Image.Image, cx: int, cy: int, radius: int) -> Image.Image:
    """Draw luxury champagne-gold turning-point emblem (broken arc + acoustic bars + subtle glow)."""
    glow_layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow_layer)

    gold_bright = (252, 224, 146, 255)
    gold_mid = (218, 165, 58, 255)
    gold_soft = (218, 165, 58, 145)

    # Outer broken golden arc (symbolizing a quiet turning point)
    r_out = radius
    bbox_out = [cx - r_out, cy - r_out, cx + r_out, cy + r_out]
    lw_out = max(5, radius // 22)
    gd.arc(bbox_out, start=210, end=520, fill=gold_mid, width=lw_out)
    gd.arc(bbox_out, start=235, end=490, fill=gold_bright, width=max(3, lw_out // 2))

    # Inner refined arc
    r_in = int(radius * 0.79)
    bbox_in = [cx - r_in, cy - r_in, cx + r_in, cy + r_in]
    gd.arc(bbox_in, start=30, end=305, fill=gold_soft, width=max(3, radius // 36))

    # Crisp turning arrow tip on outer arc (~160 deg)
    ang = math.radians(160)
    tx = cx + int(r_out * math.cos(ang))
    ty = cy + int(r_out * math.sin(ang))
    dot_r = max(5, radius // 18)
    gd.ellipse([tx - dot_r, ty - dot_r, tx + dot_r, ty + dot_r], fill=gold_bright)

    # Subtle 5 acoustic soundwave bars underneath monogram
    bar_w = max(4, radius // 28)
    bar_gap = int(bar_w * 2.15)
    heights = [0.16, 0.28, 0.40, 0.26, 0.15]
    y_base = cy + int(radius * 0.44)
    start_x = cx - ((len(heights) - 1) * bar_gap) // 2
    for idx, hf in enumerate(heights):
        bh = max(6, int(radius * 0.36 * hf))
        bx = start_x + idx * bar_gap
        gd.rounded_rectangle(
            [bx - bar_w // 2, y_base - bh, bx + bar_w // 2, y_base + bh],
            radius=bar_w // 2,
            fill=gold_mid,
        )

    # Soft bloom copy + sharp foreground copy
    bloom = glow_layer.filter(ImageFilter.GaussianBlur(radius=max(6, radius // 14)))
    out = base.convert("RGBA")
    out = Image.alpha_composite(out, bloom)
    out = Image.alpha_composite(out, glow_layer)

    # Crisp SW monogram centered slightly above soundbars
    dr = ImageDraw.Draw(out)
    f_mono = _font("Anton-Regular.ttf", int(radius * 0.72))
    txt = "SW"
    bb = dr.textbbox((0, 0), txt, font=f_mono)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    mx = cx - tw // 2 - bb[0]
    my = cy - int(radius * 0.14) - th // 2 - bb[1]
    # Subtle soft shadow
    dr.text((mx + 3, my + 5), txt, font=f_mono, fill=(0, 0, 0, 170))
    dr.text((mx, my), txt, font=f_mono, fill=(255, 248, 228, 255))

    return out


def build_brand_kit() -> dict[str, Path]:
    # 1. Avatar 800x800
    av = _radial_obsidian_bg(800, 800, 400, 390)
    av_rgba = _draw_emblem(av, 400, 400, 290)
    avatar_path = BRAND_DIR / "avatar_800x800.png"
    av_rgba.convert("RGB").save(str(avatar_path), optimize=True)

    # 2. Banner 2560x1440 (Exact Safe Area: X=[507..2053], Y=[508..931], size 1546x423)
    bw, bh = 2560, 1440
    bn = _radial_obsidian_bg(bw, bh, 1180, 720, c_in=(30, 24, 34), c_out=(7, 7, 11))
    bn_rgba = _draw_emblem(bn, 740, 720, 152)

    dr = ImageDraw.Draw(bn_rgba)
    # Fine horizontal luxury rule lines spanning right side of safe area
    gold_line = (224, 178, 78, 210)
    text_x = 955
    dr.rectangle([text_x, 566, text_x + 110, 572], fill=gold_line)

    f_title = _font("Anton-Regular.ttf", 118)
    f_sub = _font("BarlowCondensed-ExtraBold.ttf", 44)
    f_meta = _font("JetBrainsMono-Bold.ttf", 28)

    title_txt = CHANNEL_NAME.upper()
    dr.text((text_x + 3, 594 + 5), title_txt, font=f_title, fill=(0, 0, 0, 180))
    dr.text((text_x, 594), title_txt, font=f_title, fill=(255, 250, 238, 255))

    dr.text((text_x, 738), CHANNEL_TAGLINE_DE, font=f_sub, fill=(246, 206, 110, 255))
    dr.text((text_x, 804), "NEUE GESCHICHTEN JEDEN ABEND  •  18:00 UHR (MEZ)", font=f_meta, fill=(188, 198, 216, 230))

    banner_path = BRAND_DIR / "banner_2560x1440.png"
    bn_rgba.convert("RGB").save(str(banner_path), optimize=True)

    # 3. Transparent Watermark 150x150
    wm_canvas = Image.new("RGBA", (300, 300), (0, 0, 0, 0))
    # Add subtle dark translucent badge so gold monogram pops over bright video scenes
    wdr = ImageDraw.Draw(wm_canvas)
    wdr.ellipse([18, 18, 282, 282], fill=(10, 10, 15, 175))
    wm_rgba = _draw_emblem(wm_canvas, 150, 150, 120)
    watermark_path = BRAND_DIR / "watermark_150x150.png"
    wm_rgba.resize((150, 150), Image.Resampling.LANCZOS).save(str(watermark_path), optimize=True)

    return {"avatar": avatar_path, "banner": banner_path, "watermark": watermark_path}


if __name__ == "__main__":
    res = build_brand_kit()
    for k, v in res.items():
        print(f"Generated [{k}]: {v}")
