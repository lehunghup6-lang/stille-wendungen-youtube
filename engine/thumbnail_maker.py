"""Stage 4B — Editorial Thumbnail Engine v7.1 (16:9 1280x720, < 2MB, 4 Rotating Prestige Styles + A/B/C Test Variants).

Synthesizes all proven high-CTR principles from `youtube-channel-factory` + `stickmind-facts` Editorial v7:
  1. 4 deterministic modern styles rotated by episode_index % 4 (zero consecutive repeats!):
       - `cinema_gradient`: Netflix/Veritasium (Anton condensed, vertical metallic silver + thematic gradient + sleek curved arrow)
       - `vox_highlight`:   Vox/Johnny Harris (Barlow Condensed, clean white lead + tilted editorial highlight tape, zero arrow)
       - `magazine_left`:   NatGeo/Atlantic (BeVietnamPro ExtraBold, vertical accent eyebrow bar + single climax gradient)
       - `clean_duo`:       Cleo Abram/Magnates (Bebas Neue tall documentary, top accent bar + clean curved white arrow)
  2. Per-line dynamic sizing + <= 1.48x scale harmony so short German punchlines pop HUGE even at 120px mobile width!
  3. Max-2-hue luxury Pillar palettes (Zero traffic-light WordArt, zero chunky 9px black outlines, zero frames).
  4. Cinematic micro-pop (Contrast 1.12, Color 1.10, Sharpness 1.14) + smooth left-column power-1.48 scrim (`X in [62..520]`)
     keeping the dramatic character expression on the right 100% unobstructed.
  5. Also generates 2 contrasting A/B/C Test & Compare variants (`thumb_B_*.jpg`, `thumb_C_*.jpg`) at $0 extra neurons!
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

from config.settings import PILLAR_CONFIG, THUMBNAIL_STYLES, find_font_path


def _split_balanced_lines(text: str, max_line_chars: int = 16, max_lines: int = 3) -> list[str]:
    """Split a German storytelling hook into 2-3 dramatic balanced stacked lines.

    Guarantees >=2 lines whenever >=2 words exist so 2-tone contrast (crisp White setup +
    vivid Accent climax line) ALWAYS fires, while preferring natural clause breaks (. ! ? — :).
    """
    raw = (text or "").strip().upper()
    if "|" in raw:
        explicit = [p.strip() for p in raw.split("|") if p.strip()]
        if explicit:
            return explicit[:max_lines]

    words = [w for w in raw.split() if w]
    if not words:
        return ["ER LACHTE.", "BIS DIE WAHRHEIT KAM."]
    if len(words) == 1:
        return [words[0]]
    if len(words) == 2:
        return [words[0], words[1]]

    n = len(words)
    total_chars = len(" ".join(words))
    # Choose ideal line count: 2 stacked giant lines for 3-4 short words; 3 stacked drama lines for 4-8 words
    target_k = 3 if (n >= 5 or total_chars > max_line_chars + 4) else 2
    target_k = min(max_lines, n, max(2, target_k))

    def _score_partition(parts: list[str]) -> float:
        lens = [len(p) for p in parts]
        avg = sum(lens) / len(lens)
        # Penalize overflowing max_line_chars + width imbalance
        overflow = sum(max(0, L - max_line_chars) ** 2 * 4.0 for L in lens)
        imbalance = sum((L - avg) ** 2 for L in lens) * 0.55
        # Reward ending non-final lines on sentence/clause punctuation (. ! ? : —)
        clause_bonus = 0.0
        for p in parts[:-1]:
            if p.endswith((".", "!", "?", ":", "—", "–", "“", '"')):
                clause_bonus -= 28.0
        # Slight penalty if the climax last line is a lonely tiny 2-3 char word (like "ER")
        tiny_last = 26.0 if len(parts[-1]) <= 4 else 0.0
        return overflow + imbalance + tiny_last + clause_bonus

    best_parts: list[str] | None = None
    best_cost = 1e18

    # Exhaustive search over 2-line and 3-line splits (instant for <=10 words!)
    if target_k == 2:
        for i in range(1, n):
            parts = [" ".join(words[:i]), " ".join(words[i:])]
            c = _score_partition(parts)
            if c < best_cost:
                best_cost, best_parts = c, parts
    else:
        for i in range(1, n - 1):
            for j in range(i + 1, n):
                parts = [" ".join(words[:i]), " ".join(words[i:j]), " ".join(words[j:])]
                c = _score_partition(parts)
                if c < best_cost:
                    best_cost, best_parts = c, parts

    return best_parts or [" ".join(words)]


def _fit_line_font(
    font_file: str,
    text: str,
    max_width: int,
    max_font: int,
    min_font: int = 44,
    stroke_w: int = 2,
) -> tuple[ImageFont.FreeTypeFont, tuple[int, int, int, int], int]:
    dummy = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    for sz in range(max_font, min_font - 1, -2):
        f = ImageFont.truetype(str(find_font_path(font_file)), sz)
        bb = dummy.textbbox((0, 0), text, font=f, stroke_width=stroke_w)
        if (bb[2] - bb[0]) <= max_width:
            return f, bb, sz
    f = ImageFont.truetype(str(find_font_path(font_file)), min_font)
    return f, dummy.textbbox((0, 0), text, font=f, stroke_width=stroke_w), min_font


def _render_gradient_text(
    text: str,
    font: ImageFont.FreeTypeFont,
    grad_top: tuple[int, int, int],
    grad_bot: tuple[int, int, int],
    stroke_w: int = 2,
    bloom_alpha: int = 0,
) -> Image.Image:
    pad = 28
    td = ImageDraw.Draw(Image.new("RGBA", (8, 8), (0, 0, 0, 0)))
    bb = td.textbbox((0, 0), text, font=font, stroke_width=stroke_w)
    tw, th = max(4, bb[2] - bb[0]), max(4, bb[3] - bb[1])
    w, h = tw + pad * 2, th + pad * 2

    mask = Image.new("L", (w, h), 0)
    ox, oy = pad - bb[0], pad - bb[1]
    ImageDraw.Draw(mask).text((ox, oy), text, font=font, fill=255)

    y_grad = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
    grad_rgb = np.zeros((h, w, 3), dtype=np.uint8)
    for c in range(3):
        grad_rgb[:, :, c] = np.clip(grad_top[c] * (1.0 - y_grad) + grad_bot[c] * y_grad, 0, 255).astype(np.uint8)
    fill_im = Image.fromarray(grad_rgb).convert("RGBA")
    fill_im.putalpha(mask)

    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))

    # Deep soft cinema drop shadow
    shad_mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(shad_mask).text((ox + 4, oy + 9), text, font=font, fill=225)
    shad_mask = shad_mask.filter(ImageFilter.GaussianBlur(radius=16))
    shad = Image.new("RGBA", (w, h), (4, 6, 12, 0))
    shad.putalpha(shad_mask)
    canvas = Image.alpha_composite(canvas, shad)

    # Subtle accent bloom only on punchline
    if bloom_alpha > 0:
        bm = mask.filter(ImageFilter.GaussianBlur(radius=18))
        bm_arr = (np.asarray(bm, dtype=np.float32) * (bloom_alpha / 255.0)).astype(np.uint8)
        bloom_im = Image.new("RGBA", (w, h), (grad_bot[0], grad_bot[1], grad_bot[2], 0))
        bloom_im.putalpha(Image.fromarray(bm_arr))
        canvas = Image.alpha_composite(canvas, bloom_im)

    # Crisp hairline stroke (<=2px — refined editorial look)
    if stroke_w > 0:
        st_im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        ImageDraw.Draw(st_im).text(
            (ox, oy), text, font=font, fill=(0, 0, 0, 0), stroke_width=stroke_w, stroke_fill=(6, 8, 14, 210)
        )
        canvas = Image.alpha_composite(canvas, st_im)

    return Image.alpha_composite(canvas, fill_im)


def _render_vox_tape_line(
    text: str,
    font: ImageFont.FreeTypeFont,
    tape_bg: tuple[int, int, int],
    tape_fg: tuple[int, int, int],
    angle_deg: float = -1.8,
) -> Image.Image:
    td = ImageDraw.Draw(Image.new("RGBA", (8, 8), (0, 0, 0, 0)))
    bb = td.textbbox((0, 0), text, font=font)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    px, py = max(24, int(th * 0.28)), max(14, int(th * 0.16))
    bw, bh = tw + px * 2, th + py * 2
    margin = 24
    tape = Image.new("RGBA", (bw + margin * 2, bh + margin * 2), (0, 0, 0, 0))
    rad = max(10, min(16, int(bh * 0.14)))
    ImageDraw.Draw(tape).rounded_rectangle([margin, margin, margin + bw, margin + bh], radius=rad, fill=(*tape_bg, 255))
    ImageDraw.Draw(tape).text((margin + px - bb[0], margin + py - bb[1]), text, font=font, fill=(*tape_fg, 255))
    tape = tape.rotate(angle_deg, resample=Image.Resampling.BICUBIC, expand=True)
    bbox = tape.getbbox()
    if bbox:
        tape = tape.crop(bbox)

    sh_pad = 22
    out = Image.new("RGBA", (tape.width + sh_pad * 2, tape.height + sh_pad * 2), (0, 0, 0, 0))
    tsh = Image.new("RGBA", out.size, (0, 0, 0, 0))
    tsh.paste((0, 0, 0, 185), (sh_pad, sh_pad + 10), tape.split()[3])
    tsh = tsh.filter(ImageFilter.GaussianBlur(radius=14))
    out = Image.alpha_composite(out, tsh)
    out.alpha_composite(tape, (sh_pad, sh_pad))
    return out


def _draw_curved_editorial_arrow(
    canvas: Image.Image,
    p0: tuple[float, float],
    p1: tuple[float, float],
    p2: tuple[float, float],
    color: tuple[int, int, int],
    width: int = 8,
) -> Image.Image:
    """Sleek thin hand-drawn quadratic Bezier arrow guiding viewer gaze toward protagonist expression."""
    pts = []
    for i in range(25):
        s = i / 24.0
        inv = 1.0 - s
        pts.append(
            (
                inv * inv * p0[0] + 2.0 * inv * s * p1[0] + s * s * p2[0],
                inv * inv * p0[1] + 2.0 * inv * s * p1[1] + s * s * p2[1],
            )
        )

    sh = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).line([(x + 4, y + 6) for x, y in pts], fill=(0, 0, 0, 185), width=width + 5, joint="curve")
    sh = sh.filter(ImageFilter.GaussianBlur(radius=6))

    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    ld.line(pts, fill=(*color, 240), width=width, joint="curve")
    tip, prev = pts[-1], pts[-3]
    ang = math.atan2(tip[1] - prev[1], tip[0] - prev[0])
    hl = max(24, width * 3.4)
    a1 = (tip[0] - hl * math.cos(ang - 0.52), tip[1] - hl * math.sin(ang - 0.52))
    a2 = (tip[0] - hl * math.cos(ang + 0.52), tip[1] - hl * math.sin(ang + 0.52))
    ld.line([a1, tip, a2], fill=(*color, 248), width=width, joint="curve")

    out = Image.alpha_composite(canvas, sh)
    return Image.alpha_composite(out, layer)


def build_editorial_thumbnail_16x9(
    raw_bg_path: Path,
    hook_text: str,
    pillar: str,
    style_name: str,
    out_jpg: Path,
    *,
    generate_ab_variants: bool = True,
) -> Path:
    """Compose primary 1280x720 Editorial v7.1 Thumbnail + optional A/B/C Test & Compare variants ($0 extra)."""
    W, H = 1280, 720
    pcfg = PILLAR_CONFIG.get(pillar, PILLAR_CONFIG["arbeitsplatz"])
    lead_grad = pcfg["lead_grad"]
    accent_grad = pcfg["accent_grad"]
    tape_bg = pcfg["tape_bg"]
    tape_fg = pcfg["tape_fg"]
    tint = pcfg["tint"]
    eyebrow = str(pcfg["eyebrow_de"])

    raw = Image.open(raw_bg_path).convert("RGB")
    # Trim 3% outer margin to eliminate any accidental bright edge/frame artifacts
    mx, my = max(6, int(raw.width * 0.03)), max(6, int(raw.height * 0.03))
    if raw.width > 400 and raw.height > 240:
        raw = raw.crop((mx, my, raw.width - mx, raw.height - my))

    # Smart Face-First Left-vs-Right Positioning: use OpenCV face detection FIRST so a bright sky/window
    # on the right can NEVER trick saliency into leaving the protagonist's face on the left behind text!
    mirrored = False
    try:
        import cv2

        cv2.setNumThreads(1)
        gray = cv2.cvtColor(np.asarray(raw), cv2.COLOR_RGB2GRAY)
        casc_path = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
        det = cv2.CascadeClassifier(casc_path)
        faces = det.detectMultiScale(gray, scaleFactor=1.12, minNeighbors=4, minSize=(int(raw.width * 0.08), int(raw.height * 0.12)))
        if len(faces) == 0:
            alt_path = cv2.data.haarcascades + "haarcascade_frontalface_alt2.xml"
            faces = cv2.CascadeClassifier(alt_path).detectMultiScale(gray, scaleFactor=1.1, minNeighbors=3, minSize=(int(raw.width * 0.08), int(raw.height * 0.12)))
        if len(faces) > 0:
            # Pick the largest face; if its center is on the left half (<52% width), mirror cleanly to the right!
            fx, fy, fw, fh = max(faces, key=lambda b: int(b[2]) * int(b[3]))
            face_cx = (fx + fw * 0.5) / max(1, raw.width)
            if face_cx < 0.52:
                raw = ImageOps.mirror(raw)
                mirrored = True
        else:
            # Fallback to high-frequency edge density (ignoring smooth bright sky luminance!)
            probe = np.asarray(raw.resize((160, 90)), dtype=np.float32) / 255.0
            lum = 0.299 * probe[:, :, 0] + 0.587 * probe[:, :, 1] + 0.114 * probe[:, :, 2]
            grad = np.abs(np.diff(lum, axis=1, prepend=lum[:, :1])) + np.abs(np.diff(lum, axis=0, prepend=lum[:1, :]))
            if float(grad[10:80, 8:72].mean()) > float(grad[10:80, 88:152].mean()) * 1.10:
                raw = ImageOps.mirror(raw)
                mirrored = True
    except Exception:
        pass
    _ = mirrored

    # Editorial pop so eyes, lighting & expression grab attention even at 120px mobile preview!
    raw = ImageEnhance.Contrast(raw).enhance(1.12)
    raw = ImageEnhance.Color(raw).enhance(1.10)
    raw = ImageEnhance.Sharpness(raw).enhance(1.14)
    bg = ImageOps.fit(raw, (W, H), method=Image.Resampling.LANCZOS, centering=(0.46, 0.38))

    # Silky exponential left-side scrim (power 1.48 tinted cleanly — preserves right half 100% crisp!)
    xx = np.linspace(0.0, 1.0, W, dtype=np.float32)[None, :]
    scrim_mask = np.clip((0.64 - xx) / 0.64, 0.0, 1.0) ** 1.48
    bg_arr = np.asarray(bg, dtype=np.float32)
    tint_arr = np.array(tint, dtype=np.float32)[None, None, :]
    alpha = scrim_mask[:, :, None] * 0.90
    comp = bg_arr * (1.0 - alpha) + tint_arr * alpha
    canvas = Image.fromarray(np.clip(comp, 0, 255).astype(np.uint8)).convert("RGBA")

    # Style font & size budgets (tuned for crisp 2-3 stacked high-CTR German storytelling lines!)
    style_specs = {
        "cinema_gradient": ("Anton-Regular.ttf", 104, 122, 16),
        "vox_highlight": ("BarlowCondensed-ExtraBold.ttf", 96, 108, 16),
        "magazine_left": ("BeVietnamPro-ExtraBold.ttf", 82, 94, 15),
        "clean_duo": ("BebasNeue-Regular.ttf", 112, 128, 17),
    }
    font_file, lead_max, climax_max, max_ch = style_specs.get(style_name, style_specs["cinema_gradient"])

    lines = _split_balanced_lines(hook_text, max_line_chars=max_ch, max_lines=3)
    left_x = 56
    max_col_w = 504  # Hard clamp X in [56..560] -> crisp 4-7 word 3-line stack with 0% face overlap on right half!

    # Pass 1: per-line dynamic fit (short punchlines become larger & more dramatic!)
    fitted = []
    for li, ln in enumerate(lines):
        is_punch = (li == len(lines) - 1)
        avail = int(max_col_w * 0.88) if (style_name == "vox_highlight" and is_punch) else max_col_w
        cap = climax_max if is_punch else lead_max
        f, bb, sz = _fit_line_font(font_file, ln, avail, cap, min_font=42, stroke_w=2)
        fitted.append((ln, f, bb, sz, is_punch))

    # Pass 2: harmonize visual scale across lines (<= 1.38x ratio so 3-line stacks look cohesive)
    min_sz = min(x[3] for x in fitted)
    max_allowed = max(46, int(min_sz * 1.38))
    blocks: list[tuple[Image.Image, bool]] = []
    for ln, f, _bb, sz, is_punch in fitted:
        if sz > max_allowed:
            f = ImageFont.truetype(str(find_font_path(font_file)), max_allowed)
        if is_punch and style_name == "vox_highlight":
            blk = _render_vox_tape_line(ln, f, tape_bg, tape_fg, angle_deg=-1.8)
        elif is_punch:
            blk = _render_gradient_text(ln, f, accent_grad[0], accent_grad[1], stroke_w=2, bloom_alpha=72)
        else:
            blk = _render_gradient_text(ln, f, lead_grad[0], lead_grad[1], stroke_w=2 if style_name != "vox_highlight" else 1, bloom_alpha=0)
        blocks.append((blk, is_punch))

    gap = -22 if style_name != "magazine_left" else -16
    total_h = sum(b.height for b, _ in blocks) + gap * max(0, len(blocks) - 1)
    y_cursor = max(112, (H - total_h) // 2 + (4 if style_name in ("cinema_gradient", "clean_duo") else 14))

    dr = ImageDraw.Draw(canvas)
    if style_name == "magazine_left":
        dr.rounded_rectangle([left_x, y_cursor - 54, left_x + 9, y_cursor - 20], radius=3, fill=(*tape_bg, 255))
        f_eye = ImageFont.truetype(str(find_font_path("JetBrainsMono-Bold.ttf")), 23)
        dr.text((left_x + 22, y_cursor - 50), eyebrow, font=f_eye, fill=(*accent_grad[0], 245))
    else:
        dr.rounded_rectangle([left_x, y_cursor - 26, left_x + 88, y_cursor - 19], radius=3, fill=(*tape_bg, 255))

    last_bottom_y = y_cursor
    for blk, is_punch in blocks:
        offset_x = 22 if (is_punch and style_name == "vox_highlight") else 28
        px = max(32, left_x - offset_x)
        canvas.alpha_composite(blk, (px, int(y_cursor)))
        y_cursor += blk.height + gap
        last_bottom_y = int(y_cursor)

    # Sleek thin curved editorial arrow ONLY on Style A & Style D (pointing directly toward subject expression!)
    if style_name in ("cinema_gradient", "clean_duo"):
        arr_y = min(615, max(445, last_bottom_y + 26))
        arr_col = tape_bg if style_name == "cinema_gradient" else (248, 250, 252)
        canvas = _draw_curved_editorial_arrow(
            canvas,
            p0=(left_x + 48, arr_y + 22),
            p1=(left_x + 265, arr_y + 52),
            p2=(568, arr_y - 38),
            color=arr_col,
            width=8,
        )

    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(str(out_jpg), "JPEG", quality=93, optimize=True)

    # Auto-export 2 contrasting A/B/C Test & Compare variants ($0 extra AI neurons!)
    if generate_ab_variants:
        other_styles = [s for s in THUMBNAIL_STYLES if s != style_name][:2]
        for tag, alt_st in zip(("B", "C"), other_styles):
            alt_out = out_jpg.parent / f"thumbnail_{tag}_{alt_st}.jpg"
            build_editorial_thumbnail_16x9(
                raw_bg_path,
                hook_text,
                pillar,
                alt_st,
                alt_out,
                generate_ab_variants=False,
            )

    return out_jpg
