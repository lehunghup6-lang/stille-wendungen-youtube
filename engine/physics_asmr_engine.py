"""Stage 4B — TRUE NATIVE 1080p (1920x1080 @ 30fps) OpenCV C++ HDR-Bloom ASMR Physics & Arcade Engine.

Zero upscaling blur! Zero muddy colors! Zero static AI slideshows!
Uses compiled C++ OpenCV (`cv2.LINE_AA`) + real-time quarter-res HDR Gaussian Neon Bloom across
6 ultra-vibrant, studio-grade 1080p worlds (inspired by PulseBeat Physics — adapted to widescreen 16:9):

  1. `neon_territory_clash`   — Vivid jewel-tone 4-Faction Territory War (Electric Cyan/Gold/Hot Rose/Emerald,
                                 glossy tile bevels, 3D black-rimmed striker orbs, expanding shockwaves & live % bar)
  2. `crystal_brick_breaker`  — Synthwave Twilight Horizon + glossy 3D beveled Crystal Brick monuments
                                 (Diamond/Crown/Heart/Fortress) + HDR bloom energy orbs & crystal shatter debris
  3. `ivory_marble_cascade`   — Bright Apple-Minimalist Pearl-Ivory Light Studio (#F7F5F0) + glossy 3D marbles
                                 with soft drop shadows, glowing peg ripples & crisp bottom meter columns!
  4. `neon_ring_colosseum`    — Pure Pitch-Black OLED Colosseum + HDR-blooming concentric neon rotating arcs +
                                 expressive PulseBeat-style 3D character orbs with dynamic eyes & ring shatter fireworks!
  5. `cyber_pendulum_harmony` — Vivid Twilight Cyberpunk Skyline (sunset horizon, twilight sun, twinkling stars,
                                 illuminated towers) + 28 glowing 3D rainbow crystal spheres + harmonic laser ribbon!
  6. `polygon_laser_spiro`    — Pitch-Black OLED Morphing Neon Polygon Chamber + 3 bouncing laser orbs weaving
                                 luminous neon geometric spirograph webs with HDR bloom!
"""
from __future__ import annotations

import math
import subprocess
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from config.settings import PILLAR_CONFIG, VIDEO_HEIGHT, VIDEO_WIDTH, find_font_path

W = VIDEO_WIDTH    # 1920 native Full HD!
H = VIDEO_HEIGHT   # 1080 native Full HD!
SIM_FPS = 30

# Quarter-res bloom dimensions for blazing-fast real-time HDR Gaussian glow (~0.4ms/frame!)
BLOOM_W = W // 4
BLOOM_H = H // 4

PHYSICS_WORLDS: list[dict[str, str]] = [
    {"id": "neon_territory_clash", "name": "Electric Territory Clash", "theme": "dark"},
    {"id": "crystal_brick_breaker", "name": "Synthwave Crystal Breaker", "theme": "dark"},
    {"id": "ivory_marble_cascade", "name": "Ivory Studio Marble Cascade", "theme": "light"},
    {"id": "neon_ring_colosseum", "name": "OLED Neon Ring Colosseum", "theme": "dark"},
    {"id": "cyber_pendulum_harmony", "name": "Cyber Skyline Pendulum Wave", "theme": "dark"},
    {"id": "polygon_laser_spiro", "name": "OLED Polygon Laser Spirograph", "theme": "dark"},
]

# Vivid high-saturation jewel / neon studio palettes (RGB tuples — ZERO muddy brown!)
VIVID_PALETTES: dict[str, dict[str, Any]] = {
    "arbeitsplatz": {
        "accent": (0, 212, 255),
        "colors": [
            (0, 216, 255),    # Electric Cyan
            (255, 196, 0),    # Radiant Gold
            (255, 56, 132),   # Hot Coral-Pink
            (0, 235, 155),    # Laser Emerald
            (168, 85, 255),   # Vivid Violet
        ],
    },
    "familie_erbe": {
        "accent": (255, 200, 0),
        "colors": [
            (255, 196, 0),    # Pure Sunburst Gold
            (255, 88, 56),    # Electric Tangerine
            (0, 206, 255),    # Crystal Sky Blue
            (255, 52, 148),   # Jewel Magenta
            (16, 232, 160),   # Mint Jade
        ],
    },
    "ehe_verrat": {
        "accent": (255, 46, 118),
        "colors": [
            (255, 46, 118),   # Neon Crimson Rose
            (255, 204, 0),    # Royal Gold
            (0, 224, 255),    # Aqua Laser
            (182, 84, 255),   # Electric Amethyst
            (0, 240, 168),    # Emerald Spark
        ],
    },
    "nachbarschaft_alltag": {
        "accent": (0, 235, 155),
        "colors": [
            (0, 232, 152),    # Vivid Emerald
            (0, 196, 255),    # Sapphire Cyan
            (255, 190, 0),    # Bright Amber
            (255, 62, 122),   # Berry Coral
            (156, 98, 255),   # Iris Purple
        ],
    },
}


# ==============================================================================
# SHARED C++ OPENCV STUDIO BACKGROUNDS & HDR BLOOM HELPERS (NATIVE 1920x1080!)
# ==============================================================================

def _build_bg_oled_colosseum() -> np.ndarray:
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    cx, cy = W * 0.5, H * 0.5
    d = np.clip(np.sqrt(((xx - cx) / (W * 0.62)) ** 2 + ((yy - cy) / (H * 0.62)) ** 2), 0.0, 1.0)
    bg = np.zeros((H, W, 3), dtype=np.uint8)
    c_in = (24, 18, 44)
    c_out = (5, 6, 14)
    for c in range(3):
        bg[:, :, c] = np.clip(c_in[c] * (1.0 - d) + c_out[c] * d, 0, 255).astype(np.uint8)
    # Crisp subtle colosseum reticle
    cv2.circle(bg, (int(cx), int(cy)), 360, (38, 30, 68), 2, cv2.LINE_AA)
    cv2.circle(bg, (int(cx), int(cy)), 210, (32, 26, 56), 1, cv2.LINE_AA)
    cv2.line(bg, (120, int(cy)), (W - 120, int(cy)), (28, 24, 48), 1, cv2.LINE_AA)
    cv2.line(bg, (int(cx), 95), (int(cx), H - 115), (28, 24, 48), 1, cv2.LINE_AA)
    return bg


def _build_bg_synthwave() -> np.ndarray:
    yy = np.linspace(0.0, 1.0, H, dtype=np.float32)[:, None]
    bg = np.zeros((H, W, 3), dtype=np.uint8)
    c_top = (10, 10, 32)
    c_mid = (30, 16, 62)
    c_bot = (12, 8, 26)
    for c in range(3):
        g = np.where(
            yy < 0.72,
            c_top[c] * (1.0 - yy / 0.72) + c_mid[c] * (yy / 0.72),
            c_mid[c] * (1.0 - (yy - 0.72) / 0.28) + c_bot[c] * ((yy - 0.72) / 0.28),
        )
        bg[:, :, c] = np.broadcast_to(g, (H, W)).astype(np.uint8)
    # Crisp twinkling stars in top half
    rng = np.random.default_rng(707)
    for _ in range(95):
        sx, sy = int(rng.integers(30, W - 30)), int(rng.integers(90, 680))
        br = int(rng.integers(90, 210))
        cv2.circle(bg, (sx, sy), 1 if br < 150 else 2, (br, br, min(255, br + 35)), -1, cv2.LINE_AA)
    # Retro neon perspective floor grid
    hy = 790
    cx = W // 2
    for i in range(-12, 13):
        cv2.line(bg, (cx + i * 70, hy), (cx + i * 320, H), (64, 34, 112), 1, cv2.LINE_AA)
    for k in range(1, 9):
        yk = hy + int((H - hy) * ((k / 9.0) ** 1.65))
        cv2.line(bg, (0, yk), (W, yk), (64, 34, 112), 1, cv2.LINE_AA)
    return bg


def _build_bg_light_ivory() -> np.ndarray:
    """Bright Apple-Minimalist Pearl Ivory Studio (high contrast scroll-stopper!)."""
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    d = np.clip(np.sqrt(((xx - W * 0.5) / (W * 0.78)) ** 2 + ((yy - H * 0.45) / (H * 0.68)) ** 2), 0.0, 1.0)
    bg = np.zeros((H, W, 3), dtype=np.uint8)
    c_in = (252, 250, 245)
    c_out = (228, 234, 244)
    for c in range(3):
        bg[:, :, c] = np.clip(c_in[c] * (1.0 - d) + c_out[c] * d, 0, 255).astype(np.uint8)
    for gx in range(120, W, 120):
        cv2.line(bg, (gx, 0), (gx, H), (222, 228, 239), 1)
    for gy in range(120, H, 120):
        cv2.line(bg, (0, gy), (W, gy), (222, 228, 239), 1)
    return bg


def _build_bg_cyber_skyline() -> np.ndarray:
    """Vivid Twilight Sunset-to-Indigo Cyberpunk Skyline (adapted from PulseBeat v9 to 1920x1080!)."""
    yy = np.linspace(0.0, 1.0, H, dtype=np.float32)[:, None]
    bg = np.zeros((H, W, 3), dtype=np.uint8)
    c_top = (12, 18, 52)
    c_mid = (42, 26, 86)
    c_hor = (120, 44, 96)
    c_bot = (12, 14, 34)
    for c in range(3):
        g1 = c_top[c] * (1 - yy / 0.48) + c_mid[c] * (yy / 0.48)
        g2 = c_mid[c] * (1 - (yy - 0.48) / 0.28) + c_hor[c] * ((yy - 0.48) / 0.28)
        g3 = c_hor[c] * (1 - (yy - 0.76) / 0.24) + c_bot[c] * ((yy - 0.76) / 0.24)
        col = np.where(yy < 0.48, g1, np.where(yy < 0.76, g2, g3))
        bg[:, :, c] = np.broadcast_to(col, (H, W)).astype(np.uint8)
    # Glowing twilight sun disk with retro horizontal cutouts
    cx = W // 2
    cv2.circle(bg, (cx, 740), 210, (165, 64, 118), -1, cv2.LINE_AA)
    cv2.circle(bg, (cx, 740), 165, (238, 108, 124), -1, cv2.LINE_AA)
    cv2.circle(bg, (cx, 740), 115, (255, 178, 110), -1, cv2.LINE_AA)
    # Twinkling sky stars
    rng = np.random.default_rng(909)
    for _ in range(110):
        sx, sy = int(rng.integers(30, W - 30)), int(rng.integers(30, 560))
        br = int(rng.integers(120, 230))
        cv2.circle(bg, (sx, sy), 1 if br < 175 else 2, (br, br, min(255, br + 25)), -1, cv2.LINE_AA)
    # Crisp distant city skyline silhouette towers along lower third
    bx = 0
    while bx < W:
        bw = int(rng.integers(68, 142))
        bh = int(rng.integers(190, 390))
        top_y = H - bh
        cv2.rectangle(bg, (bx, top_y), (bx + bw - 8, H), (14, 16, 36), -1)
        for wy in range(top_y + 20, H - 120, 24):
            for wx in range(bx + 12, bx + bw - 20, 18):
                if rng.random() < 0.36:
                    wc = (90, 215, 255) if rng.random() < 0.58 else (255, 208, 92)
                    cv2.rectangle(bg, (wx, wy), (wx + 6, wy + 10), wc, -1)
        bx += bw
    return bg


def _apply_hdr_bloom(frame: np.ndarray, glow_small: np.ndarray, strength: float = 0.85) -> np.ndarray:
    """Ultra-fast real-time HDR Gaussian neon bloom (~0.5ms — scales tiny 480x270 BEFORE upscaling!)."""
    blurred = cv2.GaussianBlur(glow_small, (0, 0), sigmaX=6.5, sigmaY=6.5)
    if strength < 0.99:
        blurred = cv2.convertScaleAbs(blurred, alpha=strength)
    up = cv2.resize(blurred, (W, H), interpolation=cv2.INTER_LINEAR)
    return cv2.add(frame, up)


def _draw_glossy_orb(
    frame: np.ndarray,
    glow_small: np.ndarray | None,
    x: float,
    y: float,
    r: float,
    col: tuple[int, int, int],
    *,
    dark_rim: bool = False,
    with_eyes: bool = False,
    vx: float = 0.0,
    vy: float = 0.0,
    drop_shadow: bool = False,
) -> None:
    """Draw a razor-sharp 3D-shaded glossy orb at native 1080p with specular highlight & optional eyes."""
    ix, iy, ir = int(round(x)), int(round(y)), max(4, int(round(r)))
    if drop_shadow:
        cv2.circle(frame, (ix + 5, iy + 7), ir, (185, 192, 206), -1, cv2.LINE_AA)
    if dark_rim:
        cv2.circle(frame, (ix, iy), ir + 3, (10, 14, 24), -1, cv2.LINE_AA)
    # Rich outer body + brighter inner body
    outer_c = tuple(max(0, int(c * 0.78)) for c in col)
    cv2.circle(frame, (ix, iy), ir, outer_c, -1, cv2.LINE_AA)
    cv2.circle(frame, (ix - ir // 8, iy - ir // 8), int(ir * 0.80), col, -1, cv2.LINE_AA)
    # Glossy white-tinted top-left specular crescent
    spec_c = tuple(min(255, int(c * 0.45 + 145)) for c in col)
    cv2.circle(frame, (ix - int(ir * 0.30), iy - int(ir * 0.30)), max(2, int(ir * 0.32)), spec_c, -1, cv2.LINE_AA)
    cv2.circle(frame, (ix - int(ir * 0.34), iy - int(ir * 0.34)), max(1, int(ir * 0.14)), (255, 255, 255), -1, cv2.LINE_AA)

    if with_eyes and ir >= 14:
        spd = max(1.0, math.hypot(vx, vy))
        lx, ly = int(round((vx / spd) * ir * 0.16)), int(round((vy / spd) * ir * 0.16))
        eo = int(ir * 0.32)
        er = max(3, int(ir * 0.22))
        pr = max(2, int(ir * 0.11))
        for side in (-1, 1):
            ex, ey = ix + side * eo + lx // 2, iy - int(ir * 0.08) + ly // 2
            cv2.circle(frame, (ex, ey), er, (255, 255, 255), -1, cv2.LINE_AA)
            cv2.circle(frame, (ex + lx // 2, ey + ly // 2), pr, (14, 18, 30), -1, cv2.LINE_AA)

    if glow_small is not None:
        cv2.circle(glow_small, (ix // 4, iy // 4), max(2, int(ir * 0.42)), col, -1, cv2.LINE_AA)


def _update_and_draw_sparks(
    frame: np.ndarray,
    glow_small: np.ndarray | None,
    sparks: list[list[float]],
    dt: float,
    gravity: float = 420.0,
) -> None:
    alive: list[list[float]] = []
    for sp in sparks:
        sp[0] += sp[2] * dt
        sp[1] += sp[3] * dt
        sp[3] += gravity * dt
        sp[4] -= dt
        if sp[4] <= 0:
            continue
        ix, iy = int(sp[0]), int(sp[1])
        if 4 <= ix < W - 4 and 4 <= iy < H - 4:
            a = sp[4] / sp[5]
            col = (
                min(255, int(sp[6] * 0.55 + 115 * a)),
                min(255, int(sp[7] * 0.55 + 115 * a)),
                min(255, int(sp[8] * 0.55 + 115 * a)),
            )
            rad = max(1, int(5.0 * a))
            if a > 0.25:
                cv2.circle(frame, (ix, iy), rad, col, -1, cv2.LINE_AA)
            if glow_small is not None:
                gcol = (int(sp[6] * a), int(sp[7] * a), int(sp[8] * a))
                cv2.circle(glow_small, (ix // 4, iy // 4), max(1, rad // 2), gcol, -1, cv2.LINE_AA)
        alive.append(sp)
    sparks[:] = alive[:220]


def _spawn_sparks(sparks: list[list[float]], rng: np.random.Generator, x: float, y: float, col: tuple[int, int, int], n: int = 10) -> None:
    for _ in range(n):
        ang = float(rng.uniform(0, 2 * math.pi))
        spd = float(rng.uniform(140, 520))
        life = float(rng.uniform(0.28, 0.72))
        sparks.append([x, y, math.cos(ang) * spd, math.sin(ang) * spd, life, life, float(col[0]), float(col[1]), float(col[2])])


# ==============================================================================
# WORLD 1: ELECTRIC JEWEL TERRITORY CLASH (VIVID HIGH-SATURATION 1080p!)
# ==============================================================================

def _gen_neon_territory_clash(n_frames: int, pal: dict[str, Any], seed: int, audio_env: np.ndarray):
    rng = np.random.default_rng(seed)
    bg_base = _build_bg_oled_colosseum()
    # Ultra-vivid jewel faction colors (78-96% rich brightness — NEVER muddy brown!)
    fac_cols = np.array(pal["colors"][:4], dtype=np.float32)
    base_u8 = np.clip(fac_cols * 0.84 + 14.0, 0, 255).astype(np.uint8)
    hi_u8 = np.clip(fac_cols * 0.42 + 150.0, 0, 255).astype(np.uint8)  # Specular top-edge & capture flash
    sh_u8 = np.clip(fac_cols * 0.52, 0, 255).astype(np.uint8)          # 3D bottom-edge bevel

    pad_x, pad_t, pad_b = 112, 118, 166
    gw, gh = 42, 20
    cw = (W - 2 * pad_x) // gw
    ch = (H - pad_t - pad_b) // gh
    aw, ah = gw * cw, gh * ch
    ox = (W - aw) // 2
    oy = pad_t + ((H - pad_t - pad_b) - ah) // 2

    grid = np.zeros((gh, gw), dtype=np.int32)
    grid[: gh // 2, : gw // 2] = 0
    grid[: gh // 2, gw // 2 :] = 1
    grid[gh // 2 :, : gw // 2] = 2
    grid[gh // 2 :, gw // 2 :] = 3

    # Persistent 1080p arena buffer — ONLY redraws captured/flashing cells (~0.1ms/frame vs 180ms np.repeat!)
    arena_buf = np.full((ah, aw, 3), (10, 14, 24), dtype=np.uint8)

    def _paint_cell(gy: int, gx: int, fac: int, boost: float = 0.0) -> None:
        x0, y0 = gx * cw + 2, gy * ch + 2
        x1, y1 = (gx + 1) * cw - 3, (gy + 1) * ch - 3
        if boost > 0.05:
            c_main = tuple(int(base_u8[fac][k] * (1.0 - boost * 0.65) + hi_u8[fac][k] * (boost * 0.65)) for k in range(3))
        else:
            c_main = (int(base_u8[fac][0]), int(base_u8[fac][1]), int(base_u8[fac][2]))
        c_top = (int(hi_u8[fac][0]), int(hi_u8[fac][1]), int(hi_u8[fac][2]))
        c_bot = (int(sh_u8[fac][0]), int(sh_u8[fac][1]), int(sh_u8[fac][2]))
        cv2.rectangle(arena_buf, (x0, y0), (x1, y1), c_main, -1)
        cv2.rectangle(arena_buf, (x0, y0), (x1, y0 + 2), c_top, -1)
        cv2.rectangle(arena_buf, (x0, y1 - 2), (x1, y1), c_bot, -1)

    def _paint_full_arena() -> None:
        arena_buf[:] = (10, 14, 24)
        for gy in range(gh):
            for gx in range(gw):
                _paint_cell(gy, gx, int(grid[gy, gx]), 0.0)

    _paint_full_arena()
    active_flashes: dict[tuple[int, int], float] = {}

    orbs = []
    starts = [
        (0.22, 0.24, 0), (0.36, 0.34, 0),
        (0.78, 0.24, 1), (0.64, 0.34, 1),
        (0.22, 0.76, 2), (0.36, 0.66, 2),
        (0.78, 0.76, 3), (0.64, 0.66, 3),
    ]
    for fx, fy, fac in starts:
        ang = float(rng.uniform(0.35, 1.25)) + fac * 1.57
        spd = float(rng.uniform(440, 560))
        orbs.append({"x": ox + fx * aw, "y": oy + fy * ah, "vx": math.cos(ang) * spd, "vy": math.sin(ang) * spd, "fac": fac, "trail": []})

    shockwaves: list[list[float]] = []  # [x, y, r, max_r, alpha, cr, cg, cb]
    sparks: list[list[float]] = []
    dt = 1.0 / SIM_FPS

    for f in range(n_frames):
        pulse = float(audio_env[f]) if f < len(audio_env) else 0.3
        if f > 0 and f % 120 == 0:
            if np.bincount(grid.ravel(), minlength=4).max() > grid.size * 0.86:
                yy, xx = np.mgrid[0:gh, 0:gw]
                grid = ((xx * 2 // gw) + 2 * (yy * 2 // gh) + (f // 120)) % 4
                active_flashes.clear()
                _paint_full_arena()

        # Decay only currently flashing cells (usually 2-12 cells!)
        next_fl: dict[tuple[int, int], float] = {}
        for (gy, gx), fv in active_flashes.items():
            nfv = fv * 0.80
            if nfv > 0.06:
                _paint_cell(gy, gx, int(grid[gy, gx]), nfv)
                next_fl[(gy, gx)] = nfv
            else:
                _paint_cell(gy, gx, int(grid[gy, gx]), 0.0)
        active_flashes = next_fl

        for o in orbs:
            for _ in range(2):
                nx = o["x"] + o["vx"] * (dt * 0.5)
                ny = o["y"] + o["vy"] * (dt * 0.5)
                if nx < ox + 16 or nx > ox + aw - 16:
                    o["vx"] *= -1
                    nx = max(ox + 16, min(ox + aw - 16, nx))
                if ny < oy + 16 or ny > oy + ah - 16:
                    o["vy"] *= -1
                    ny = max(oy + 16, min(oy + ah - 16, ny))
                gx = max(0, min(gw - 1, int((nx - ox) / cw)))
                gy = max(0, min(gh - 1, int((ny - oy) / ch)))
                if grid[gy, gx] != o["fac"]:
                    pgx = max(0, min(gw - 1, int((o["x"] - ox) / cw)))
                    grid[gy, gx] = o["fac"]
                    active_flashes[(gy, gx)] = 1.0
                    _paint_cell(gy, gx, o["fac"], 1.0)
                    if pgx != gx:
                        o["vx"] *= -1
                    else:
                        o["vy"] *= -1
                    ang = math.atan2(o["vy"], o["vx"]) + float(rng.uniform(-0.15, 0.15))
                    spd = math.hypot(o["vx"], o["vy"])
                    o["vx"], o["vy"] = math.cos(ang) * spd, math.sin(ang) * spd
                    fc = tuple(int(c) for c in fac_cols[o["fac"]])
                    _spawn_sparks(sparks, rng, nx, ny, fc, n=6)
                    if len(shockwaves) < 18:
                        shockwaves.append([nx, ny, 14.0, 74.0, 1.0, float(fc[0]), float(fc[1]), float(fc[2])])
                else:
                    o["x"], o["y"] = nx, ny
            o["trail"].append((o["x"], o["y"]))
            if len(o["trail"]) > 10:
                o["trail"].pop(0)

        frame = bg_base.copy()
        glow = np.zeros((BLOOM_H, BLOOM_W, 3), dtype=np.uint8)
        frame[oy : oy + ah, ox : ox + aw] = arena_buf

        # Crisp neon arena frame
        cv2.rectangle(frame, (ox - 4, oy - 4), (ox + aw + 4, oy + ah + 4), pal["accent"], 3, cv2.LINE_AA)
        cv2.rectangle(glow, ((ox - 4) // 4, (oy - 4) // 4), ((ox + aw + 4) // 4, (oy + ah + 4) // 4), pal["accent"], 2, cv2.LINE_AA)

        # Live faction dominance bar neatly below top-right HUD
        counts = np.bincount(grid.ravel(), minlength=4)
        bar_w, bar_h = 420, 12
        bx, by = ox + aw - bar_w, oy - 24
        cur_x = bx
        for fac in range(4):
            sw = int(round(bar_w * counts[fac] / max(1, grid.size)))
            if sw > 0:
                cv2.rectangle(frame, (cur_x, by), (min(bx + bar_w, cur_x + sw), by + bar_h), tuple(int(c) for c in fac_cols[fac]), -1)
                cur_x += sw

        # Expanding luminous shockwave rings (pure additive HDR bloom + bright white core — NEVER dark!)
        next_sw = []
        for s in shockwaves:
            s[2] += 210.0 * dt
            s[4] *= 0.84
            if s[4] > 0.12 and s[2] < s[3]:
                gx, gy, gr = int(s[0]) // 4, int(s[1]) // 4, max(2, int(s[2]) // 4)
                gc = (int(s[5] * s[4]), int(s[6] * s[4]), int(s[7] * s[4]))
                cv2.circle(glow, (gx, gy), gr, gc, 2, cv2.LINE_AA)
                if s[4] > 0.32:
                    wc = (
                        min(255, int(s[5] * 0.45 + 140)),
                        min(255, int(s[6] * 0.45 + 140)),
                        min(255, int(s[7] * 0.45 + 140)),
                    )
                    cv2.circle(frame, (int(s[0]), int(s[1])), int(s[2]), wc, 2, cv2.LINE_AA)
                next_sw.append(s)
        shockwaves = next_sw

        _update_and_draw_sparks(frame, glow, sparks, dt)
        for o in orbs:
            fc = tuple(int(c) for c in fac_cols[o["fac"]])
            # Dark-rimmed striker orb so it pops sharply on bright jewel tiles!
            for ti, (tx, ty) in enumerate(o["trail"]):
                frac = (ti + 1) / max(1, len(o["trail"]))
                cv2.circle(frame, (int(tx), int(ty)), max(3, int(9 * frac)), (255, 255, 255), -1, cv2.LINE_AA)
            _draw_glossy_orb(frame, glow, o["x"], o["y"], 16.0 + pulse * 3.0, fc, dark_rim=True, with_eyes=True, vx=o["vx"], vy=o["vy"])

        yield _apply_hdr_bloom(frame, glow, strength=0.62)


# ==============================================================================
# WORLD 2: SYNTHWAVE CRYSTAL BRICK BREAKER (VIVID 3D BEVELED BRICKS — 1080p!)
# ==============================================================================

def _gen_crystal_brick_breaker(n_frames: int, pal: dict[str, Any], seed: int, audio_env: np.ndarray):
    rng = np.random.default_rng(seed)
    bg_base = _build_bg_synthwave()
    cols = pal["colors"]
    cols_arr = np.array(cols, dtype=np.float32)

    ax0, ay0, ax1, ay1 = 128, 118, W - 128, H - 158
    aw, ah = ax1 - ax0, ay1 - ay0
    bc, br = 16, 8
    bw = aw // bc
    bh = int((ah * 0.56) // br)
    b_ox = ax0 + (aw - bc * bw) // 2
    b_oy = ay0 + 26
    b_aw, b_ah = bc * bw, br * bh

    def _make_wave(wi: int) -> tuple[np.ndarray, np.ndarray]:
        hp = np.zeros((br, bc), dtype=np.int32)
        ci = np.zeros((br, bc), dtype=np.int32)
        pat = wi % 4
        for r in range(br):
            for c in range(bc):
                ci[r, c] = (r + c // 2 + wi) % len(cols)
                if pat == 0:  # Radiant Diamond Crystal
                    if abs(r - 3.5) + abs(c - 7.5) * 0.55 <= 6.2:
                        hp[r, c] = 2 if (r + c) % 2 == 0 else 1
                elif pat == 1:  # Royal Crown
                    if r >= 2 or c in (0, 1, 7, 8, 14, 15):
                        hp[r, c] = 2 if r < 4 else 1
                elif pat == 2:  # Twin Neon Towers
                    if not (6 <= c <= 9 and r >= 3):
                        hp[r, c] = 2 if (r % 2 == 0) else 1
                else:  # Full Stained Glass Cathedral
                    hp[r, c] = 2 if r < 4 else 1
        return hp, ci

    wave = 0
    b_hp, b_col = _make_wave(wave)

    # Persistent 1080p brick canvas (only updates on brick hit/break -> 8x faster!)
    brick_bg_patch = bg_base[b_oy : b_oy + b_ah, b_ox : b_ox + b_aw].copy()
    brick_buf = brick_bg_patch.copy()
    brick_glow_buf = np.zeros((b_ah // 4, b_aw // 4, 3), dtype=np.uint8)

    def _paint_brick(r: int, c: int, flash_v: float = 0.0) -> None:
        x0, y0 = c * bw, r * bh
        x1, y1 = x0 + bw, y0 + bh
        gx0, gy0, gx1, gy1 = x0 // 4, y0 // 4, x1 // 4, y1 // 4
        if b_hp[r, c] <= 0:
            brick_buf[y0:y1, x0:x1] = brick_bg_patch[y0:y1, x0:x1]
            brick_glow_buf[gy0:gy1, gx0:gx1] = 0
            return
        base_c = cols[b_col[r, c]]
        sv = 0.98 if b_hp[r, c] >= 2 else 0.72
        c_core = tuple(min(255, int(v * sv + flash_v * 120)) for v in base_c)
        c_top = tuple(min(255, int(v * 0.45 + 150)) for v in base_c)
        c_bot = tuple(int(v * 0.48) for v in base_c)
        brick_buf[y0:y1, x0:x1] = brick_bg_patch[y0:y1, x0:x1]
        cv2.rectangle(brick_buf, (x0 + 3, y0 + 3), (x1 - 4, y1 - 4), c_core, -1)
        cv2.rectangle(brick_buf, (x0 + 3, y0 + 3), (x1 - 4, y0 + 6), c_top, -1)
        cv2.rectangle(brick_buf, (x0 + 3, y1 - 6), (x1 - 4, y1 - 4), c_bot, -1)
        cv2.rectangle(brick_glow_buf, (gx0, gy0), (gx1 - 1, gy1 - 1), tuple(int(v * 0.45) for v in c_core), -1)

    def _paint_all_bricks() -> None:
        brick_buf[:] = brick_bg_patch
        brick_glow_buf[:] = 0
        for r in range(br):
            for c in range(bc):
                if b_hp[r, c] > 0:
                    _paint_brick(r, c, 0.0)

    _paint_all_bricks()
    b_active_fl: dict[tuple[int, int], float] = {}

    balls = []
    for bi in range(3):
        ang = -math.pi * (0.28 + bi * 0.22)
        spd = 680.0 + bi * 55.0
        balls.append({"x": W * 0.5 + (bi - 1) * 180, "y": ay1 - 90.0, "vx": math.cos(ang) * spd, "vy": math.sin(ang) * spd, "col": cols[bi % len(cols)], "trail": []})

    paddle_x, paddle_w, paddle_y = W * 0.5, 290.0, ay1 - 32.0
    sparks: list[list[float]] = []
    dt = 1.0 / SIM_FPS

    for f in range(n_frames):
        pulse = float(audio_env[f]) if f < len(audio_env) else 0.3
        if int((b_hp > 0).sum()) <= 6:
            wave += 1
            b_hp, b_col = _make_wave(wave)
            b_active_fl.clear()
            _paint_all_bricks()

        nxt_bfl: dict[tuple[int, int], float] = {}
        for (r, c), fv in b_active_fl.items():
            nfv = fv * 0.78
            if nfv > 0.06 and b_hp[r, c] > 0:
                _paint_brick(r, c, nfv)
                nxt_bfl[(r, c)] = nfv
            else:
                _paint_brick(r, c, 0.0)
        b_active_fl = nxt_bfl

        down = [b for b in balls if b["vy"] > 0]
        tgt = max(down, key=lambda b: b["y"]) if down else balls[0]
        paddle_x += (tgt["x"] - paddle_x) * 0.17
        paddle_x = max(ax0 + paddle_w * 0.5 + 10, min(ax1 - paddle_w * 0.5 - 10, paddle_x))

        for b in balls:
            for _ in range(2):
                b["x"] += b["vx"] * (dt * 0.5)
                b["y"] += b["vy"] * (dt * 0.5)
                if b["x"] < ax0 + 16 or b["x"] > ax1 - 16:
                    b["vx"] *= -1
                    b["x"] = max(ax0 + 16, min(ax1 - 16, b["x"]))
                if b["y"] < ay0 + 16:
                    b["vy"] = abs(b["vy"])
                    b["y"] = ay0 + 16
                if b["vy"] > 0 and paddle_y - 20 <= b["y"] <= paddle_y + 20 and abs(b["x"] - paddle_x) <= paddle_w * 0.55:
                    rel = (b["x"] - paddle_x) / (paddle_w * 0.5)
                    ang = -math.pi * 0.5 + rel * 1.05
                    spd = math.hypot(b["vx"], b["vy"])
                    b["vx"], b["vy"] = math.cos(ang) * spd, math.sin(ang) * spd
                    b["y"] = paddle_y - 22
                    _spawn_sparks(sparks, rng, b["x"], paddle_y, pal["accent"], n=8)
                elif b["y"] > ay1 - 10:
                    b["vy"] = -abs(b["vy"])
                    b["y"] = ay1 - 12

                if b_ox <= b["x"] < b_ox + b_aw and b_oy <= b["y"] < b_oy + b_ah:
                    c = int((b["x"] - b_ox) // bw)
                    r = int((b["y"] - b_oy) // bh)
                    if 0 <= r < br and 0 <= c < bc and b_hp[r, c] > 0:
                        b_hp[r, c] -= 1
                        if b_hp[r, c] > 0:
                            b_active_fl[(r, c)] = 1.0
                            _paint_brick(r, c, 1.0)
                        else:
                            _paint_brick(r, c, 0.0)
                        cx_b = b_ox + (c + 0.5) * bw
                        cy_b = b_oy + (r + 0.5) * bh
                        if abs(b["x"] - cx_b) / bw > abs(b["y"] - cy_b) / bh:
                            b["vx"] *= -1
                        else:
                            b["vy"] *= -1
                        _spawn_sparks(sparks, rng, b["x"], b["y"], cols[b_col[r, c]], n=12)

            b["trail"].append((b["x"], b["y"]))
            if len(b["trail"]) > 14:
                b["trail"].pop(0)

        frame = bg_base.copy()
        glow = np.zeros((BLOOM_H, BLOOM_W, 3), dtype=np.uint8)
        frame[b_oy : b_oy + b_ah, b_ox : b_ox + b_aw] = brick_buf
        glow[b_oy // 4 : b_oy // 4 + brick_glow_buf.shape[0], b_ox // 4 : b_ox // 4 + brick_glow_buf.shape[1]] = brick_glow_buf

        # Neon arena rails
        cv2.line(frame, (ax0, ay0), (ax1, ay0), pal["accent"], 3, cv2.LINE_AA)
        cv2.line(frame, (ax0, ay0), (ax0, ay1), pal["accent"], 3, cv2.LINE_AA)
        cv2.line(frame, (ax1, ay0), (ax1, ay1), pal["accent"], 3, cv2.LINE_AA)

        # Glossy energy paddle
        px0, px1, py0 = int(paddle_x - paddle_w * 0.5), int(paddle_x + paddle_w * 0.5), int(paddle_y - 10)
        cv2.rectangle(frame, (px0, py0), (px1, py0 + 20), pal["accent"], -1)
        cv2.rectangle(frame, (px0 + 12, py0 + 4), (px1 - 12, py0 + 12), (255, 255, 255), -1)
        cv2.rectangle(glow, (px0 // 4, py0 // 4), (px1 // 4, (py0 + 20) // 4), pal["accent"], -1)

        _update_and_draw_sparks(frame, glow, sparks, dt)
        for b in balls:
            for ti in range(1, len(b["trail"])):
                frac = ti / len(b["trail"])
                p1 = (int(b["trail"][ti - 1][0]), int(b["trail"][ti - 1][1]))
                p2 = (int(b["trail"][ti][0]), int(b["trail"][ti][1]))
                tc = tuple(int(c * frac) for c in b["col"])
                cv2.line(frame, p1, p2, tc, max(2, int(12 * frac)), cv2.LINE_AA)
                cv2.line(glow, (p1[0] // 4, p1[1] // 4), (p2[0] // 4, p2[1] // 4), tc, max(1, int(4 * frac)), cv2.LINE_AA)
            _draw_glossy_orb(frame, glow, b["x"], b["y"], 16.0 + pulse * 3.0, b["col"])

        yield _apply_hdr_bloom(frame, glow, strength=0.85)


# ==============================================================================
# WORLD 3: BRIGHT APPLE-MINIMALIST IVORY LIGHT STUDIO MARBLE CASCADE (1080p!)
# ==============================================================================

def _gen_ivory_marble_cascade(n_frames: int, pal: dict[str, Any], seed: int, audio_env: np.ndarray):
    rng = np.random.default_rng(seed)
    bg_base = _build_bg_light_ivory()
    # High-contrast jewel colors designed specifically to POP on bright pearl-ivory!
    jewel_cols = [
        (14, 116, 238),   # Royal Sapphire
        (235, 52, 86),    # Crimson Coral
        (245, 158, 11),   # Rich Amber Gold
        (16, 168, 122),   # Deep Emerald
        (124, 58, 237),   # Vivid Indigo
    ]
    dt = 1.0 / SIM_FPS

    # Precision staggered peg board across 1920x1080
    pegs: list[list[float]] = []  # [x, y, glow, col_idx]
    for r in range(7):
        y = 205.0 + r * 98.0
        nc = 15 if r % 2 == 0 else 14
        span = 1520.0
        x0 = (W - span) * 0.5 + (0.0 if r % 2 == 0 else span / (2 * 14))
        step = span / 14.0
        for c in range(nc):
            pegs.append([x0 + c * step, y, 0.0, (r + c) % len(jewel_cols)])

    marbles: list[dict[str, Any]] = []
    ripples: list[list[float]] = []  # [x, y, r, alpha, cr, cg, cb]
    bins = np.zeros(14, dtype=np.float32)

    for f in range(n_frames):
        pulse = float(audio_env[f]) if f < len(audio_env) else 0.3
        if f % 4 == 0 and len(marbles) < 42:
            ex = W * 0.5 + math.sin(f * 0.036) * 560.0 + float(rng.uniform(-40, 40))
            marbles.append({
                "x": ex, "y": 110.0,
                "vx": float(rng.uniform(-80, 80)),
                "vy": float(rng.uniform(60, 140)),
                "col": jewel_cols[(f // 4) % len(jewel_cols)],
                "trail": [],
            })

        for pg in pegs:
            pg[2] *= 0.86
        bins *= 0.965

        alive = []
        for m in marbles:
            m["vy"] += 880.0 * dt
            m["x"] += m["vx"] * dt
            m["y"] += m["vy"] * dt
            if m["x"] < 140 or m["x"] > W - 140:
                m["vx"] *= -0.82
                m["x"] = max(140, min(W - 140, m["x"]))

            for pg in pegs:
                dx, dy = m["x"] - pg[0], m["y"] - pg[1]
                if abs(dx) < 32 and abs(dy) < 32:
                    d = math.hypot(dx, dy)
                    if 0.1 < d < 28.5:
                        nx, ny = dx / d, dy / d
                        m["x"], m["y"] = pg[0] + nx * 29.2, pg[1] + ny * 29.2
                        dot = m["vx"] * nx + m["vy"] * ny
                        m["vx"] = (m["vx"] - 1.72 * dot * nx) + float(rng.uniform(-55, 55))
                        m["vy"] = (m["vy"] - 1.72 * dot * ny) * 0.85
                        pg[2] = 1.0
                        pc = jewel_cols[int(pg[3])]
                        if len(ripples) < 28:
                            ripples.append([pg[0], pg[1], 14.0, 1.0, float(pc[0]), float(pc[1]), float(pc[2])])

            m["trail"].append((m["x"], m["y"]))
            if len(m["trail"]) > 7:
                m["trail"].pop(0)

            if m["y"] < H - 150:
                alive.append(m)
            else:
                bi = max(0, min(13, int((m["x"] - 150) / ((W - 300) / 14.0))))
                bins[bi] = min(1.0, bins[bi] + 0.36)
        marbles = alive

        frame = bg_base.copy()
        # Clean rounded bottom collector bars
        bw = (W - 300) // 14
        for bi in range(14):
            bh = int(14 + bins[bi] * 68)
            bx = 150 + bi * bw + 10
            by = H - 146 - bh
            col = jewel_cols[bi % len(jewel_cols)]
            cv2.rectangle(frame, (bx, by), (bx + bw - 20, H - 146), col, -1)
            cv2.rectangle(frame, (bx, by), (bx + bw - 20, by + 5), (255, 255, 255), -1)

        # Expanding crisp peg hit rings
        next_rp = []
        for rp in ripples:
            rp[2] += 135.0 * dt
            rp[3] *= 0.86
            if rp[3] > 0.08:
                mix = rp[3]
                rc = (int(242 * (1 - mix) + rp[4] * mix), int(244 * (1 - mix) + rp[5] * mix), int(248 * (1 - mix) + rp[6] * mix))
                cv2.circle(frame, (int(rp[0]), int(rp[1])), int(rp[2]), rc, 3, cv2.LINE_AA)
                next_rp.append(rp)
        ripples = next_rp

        # Sculpted metallic/jewel pegs with drop shadows
        for pg in pegs:
            px, py = int(pg[0]), int(pg[1])
            cv2.circle(frame, (px + 3, py + 4), 10, (200, 206, 218), -1, cv2.LINE_AA)
            pc = jewel_cols[int(pg[3])]
            if pg[2] > 0.15:
                cv2.circle(frame, (px, py), int(11 + pg[2] * 5), pc, -1, cv2.LINE_AA)
                cv2.circle(frame, (px - 3, py - 3), 4, (255, 255, 255), -1, cv2.LINE_AA)
            else:
                cv2.circle(frame, (px, py), 10, (54, 65, 86), -1, cv2.LINE_AA)
                cv2.circle(frame, (px - 2, py - 2), 4, (148, 163, 184), -1, cv2.LINE_AA)

        # Glossy 3D jewel marbles with soft shadows
        for m in marbles:
            for ti in range(1, len(m["trail"])):
                p1 = (int(m["trail"][ti - 1][0]), int(m["trail"][ti - 1][1]))
                p2 = (int(m["trail"][ti][0]), int(m["trail"][ti][1]))
                cv2.line(frame, p1, p2, m["col"], max(2, ti), cv2.LINE_AA)
            _draw_glossy_orb(frame, None, m["x"], m["y"], 15.5 + pulse * 2.5, m["col"], drop_shadow=True)

        yield frame


# ==============================================================================
# WORLD 4: OLED NEON RING COLOSSEUM (PULSEBEAT SIGNATURE 1080p + EYES + BLOOM!)
# ==============================================================================

def _gen_neon_ring_colosseum(n_frames: int, pal: dict[str, Any], seed: int, audio_env: np.ndarray):
    rng = np.random.default_rng(seed)
    bg_base = _build_bg_oled_colosseum()
    cols = pal["colors"]
    cx, cy = W * 0.5, H * 0.49
    dt = 1.0 / SIM_FPS

    def _spawn(wi: int) -> list[dict[str, Any]]:
        out = []
        for i in range(8):
            out.append({
                "r": 96.0 + i * 41.0,
                "angle": float(rng.uniform(0, 2 * math.pi)),
                "omega": (0.85 + i * 0.14) * (1 if (i + wi) % 2 == 0 else -1),
                "gap": 0.64 - i * 0.025,
                "col": cols[(i + wi) % len(cols)],
                "alive": True,
                "flash": 0.0,
            })
        return out

    wave = 0
    rings = _spawn(wave)
    orbs = [
        {"x": cx - 26, "y": cy - 18, "vx": 360.0, "vy": -240.0, "col": cols[0], "trail": []},
        {"x": cx + 28, "y": cy + 18, "vx": -340.0, "vy": 260.0, "col": cols[1], "trail": []},
    ]
    sparks: list[list[float]] = []

    for f in range(n_frames):
        pulse = float(audio_env[f]) if f < len(audio_env) else 0.3
        if sum(1 for rg in rings if rg["alive"]) <= 1:
            wave += 1
            rings = _spawn(wave)
            for idx, o in enumerate(orbs):
                o["x"], o["y"] = cx + (idx * 50 - 25), cy - 16
                ang = float(rng.uniform(0, 2 * math.pi))
                o["vx"], o["vy"] = math.cos(ang) * 410.0, math.sin(ang) * 410.0

        for rg in rings:
            rg["angle"] = (rg["angle"] + rg["omega"] * dt) % (2 * math.pi)
            rg["flash"] *= 0.84

        outer_lim = 408.0
        for o in orbs:
            o["vy"] += 580.0 * dt
            o["x"] += o["vx"] * dt
            o["y"] += o["vy"] * dt
            dx, dy = o["x"] - cx, o["y"] - cy
            dist = math.hypot(dx, dy)
            ang = math.atan2(dy, dx) % (2 * math.pi)
            for rg in rings:
                if not rg["alive"]:
                    continue
                if abs(dist - rg["r"]) < 22.0:
                    diff = abs((ang - rg["angle"] + math.pi) % (2 * math.pi) - math.pi)
                    if diff < rg["gap"] * 0.56:
                        rg["alive"] = False
                        for k in range(24):
                            sa = k * (2 * math.pi / 24)
                            _spawn_sparks(sparks, rng, cx + math.cos(sa) * rg["r"], cy + math.sin(sa) * rg["r"], rg["col"], n=1)
                        break
                    elif dist > rg["r"] - 22.0 and (o["vx"] * dx + o["vy"] * dy) > 0:
                        nx, ny = dx / max(1e-4, dist), dy / max(1e-4, dist)
                        dot = o["vx"] * nx + o["vy"] * ny
                        o["vx"] -= 2.0 * dot * nx
                        o["vy"] -= 2.0 * dot * ny
                        spd = min(690.0, max(380.0, math.hypot(o["vx"], o["vy"]) * 1.02))
                        cur = math.hypot(o["vx"], o["vy"])
                        o["vx"], o["vy"] = o["vx"] / max(1e-4, cur) * spd, o["vy"] / max(1e-4, cur) * spd
                        o["x"], o["y"] = cx + nx * (rg["r"] - 23.0), cy + ny * (rg["r"] - 23.0)
                        rg["flash"] = 1.0
                        _spawn_sparks(sparks, rng, o["x"], o["y"], rg["col"], n=9)
                        break
            if dist > outer_lim:
                nx, ny = dx / dist, dy / dist
                o["x"], o["y"] = cx + nx * (outer_lim - 12), cy + ny * (outer_lim - 12)
                dot = o["vx"] * nx + o["vy"] * ny
                o["vx"] -= 2.0 * dot * nx
                o["vy"] -= 2.0 * dot * ny
            o["trail"].append((o["x"], o["y"]))
            if len(o["trail"]) > 20:
                o["trail"].pop(0)

        frame = bg_base.copy()
        glow = np.zeros((BLOOM_H, BLOOM_W, 3), dtype=np.uint8)
        for rg in rings:
            if not rg["alive"]:
                continue
            r = int(round(rg["r"] + pulse * 6.0))
            gd = math.degrees(rg["gap"])
            s_deg = math.degrees(rg["angle"]) + gd * 0.5
            e_deg = math.degrees(rg["angle"]) + 360.0 - gd * 0.5
            col = tuple(min(255, int(c * (0.90 + rg["flash"] * 0.35))) for c in rg["col"])
            cv2.ellipse(frame, (int(cx), int(cy)), (r, r), 0, s_deg, e_deg, col, 9, cv2.LINE_AA)
            cv2.ellipse(frame, (int(cx), int(cy)), (r, r), 0, s_deg, e_deg, (255, 255, 255), 2, cv2.LINE_AA)
            cv2.ellipse(glow, (int(cx) // 4, int(cy) // 4), (r // 4, r // 4), 0, s_deg, e_deg, col, 4, cv2.LINE_AA)

        _update_and_draw_sparks(frame, glow, sparks, dt)
        for o in orbs:
            for ti in range(1, len(o["trail"])):
                frac = ti / len(o["trail"])
                p1 = (int(o["trail"][ti - 1][0]), int(o["trail"][ti - 1][1]))
                p2 = (int(o["trail"][ti][0]), int(o["trail"][ti][1]))
                tc = tuple(int(c * frac) for c in o["col"])
                cv2.line(frame, p1, p2, tc, max(2, int(14 * frac)), cv2.LINE_AA)
                cv2.line(glow, (p1[0] // 4, p1[1] // 4), (p2[0] // 4, p2[1] // 4), tc, max(1, int(5 * frac)), cv2.LINE_AA)
            _draw_glossy_orb(frame, glow, o["x"], o["y"], 22.0 + pulse * 4.0, o["col"], with_eyes=True, vx=o["vx"], vy=o["vy"])

        yield _apply_hdr_bloom(frame, glow, strength=0.90)


# ==============================================================================
# WORLD 5: CYBER SKYLINE HARMONIC PENDULUM WAVE (VIVID SUNSET SKYLINE 1080p!)
# ==============================================================================

def _gen_cyber_pendulum_harmony(n_frames: int, pal: dict[str, Any], seed: int, audio_env: np.ndarray):
    bg_base = _build_bg_cyber_skyline()
    cols = pal["colors"]
    n_p = 26
    pivot_y = 112.0
    xs = np.linspace(180.0, W - 180.0, n_p)
    freqs = np.array([0.46 + i * 0.032 for i in range(n_p)], dtype=np.float32)
    lengths = np.linspace(300.0, 640.0, n_p)
    trails: list[list[tuple[int, int]]] = [[] for _ in range(n_p)]
    dt = 1.0 / SIM_FPS

    for f in range(n_frames):
        t = f * dt + (seed % 17) * 1.3
        pulse = float(audio_env[f]) if f < len(audio_env) else 0.3
        frame = bg_base.copy()
        glow = np.zeros((BLOOM_H, BLOOM_W, 3), dtype=np.uint8)

        # Sleek metallic top beam
        cv2.line(frame, (148, int(pivot_y)), (W - 148, int(pivot_y)), (140, 165, 210), 4, cv2.LINE_AA)

        pts: list[tuple[int, int, tuple[int, int, int]]] = []
        for i in range(n_p):
            ang = 0.62 * math.sin(2.0 * math.pi * freqs[i] * t)
            bx = int(round(xs[i] + math.sin(ang) * 130.0))
            by = int(round(pivot_y + lengths[i] * (0.86 + 0.14 * math.cos(ang))))
            col = cols[i % len(cols)]
            cv2.line(frame, (int(xs[i]), int(pivot_y)), (bx, by), (96, 112, 152), 2, cv2.LINE_AA)
            trails[i].append((bx, by))
            if len(trails[i]) > 12:
                trails[i].pop(0)
            pts.append((bx, by, col))

        # Luminous harmonic spline ribbon connecting adjacent spheres
        for i in range(n_p - 1):
            p1, p2 = (pts[i][0], pts[i][1]), (pts[i + 1][0], pts[i + 1][1])
            cv2.line(frame, p1, p2, (210, 230, 255), 4, cv2.LINE_AA)
            cv2.line(glow, (p1[0] // 4, p1[1] // 4), (p2[0] // 4, p2[1] // 4), pts[i][2], 3, cv2.LINE_AA)

        for i, (bx, by, col) in enumerate(pts):
            for ti in range(1, len(trails[i])):
                frac = ti / len(trails[i])
                tc = tuple(int(c * frac * 0.8) for c in col)
                cv2.line(frame, trails[i][ti - 1], trails[i][ti], tc, max(1, int(6 * frac)), cv2.LINE_AA)
            _draw_glossy_orb(frame, glow, bx, by, 21.0 + pulse * 4.5, col)

        yield _apply_hdr_bloom(frame, glow, strength=0.88)


# ==============================================================================
# WORLD 6: OLED POLYGON LASER SPIROGRAPH (MORPHING NEON GEOMETRY 1080p!)
# ==============================================================================

def _gen_polygon_laser_spiro(n_frames: int, pal: dict[str, Any], seed: int, audio_env: np.ndarray):
    rng = np.random.default_rng(seed)
    bg_base = np.full((H, W, 3), (5, 7, 15), dtype=np.uint8)
    cols = pal["colors"]
    cx, cy = W * 0.5, H * 0.49
    poly_r = 395.0
    dt = 1.0 / SIM_FPS

    orbs = []
    for i in range(3):
        ang = i * (2 * math.pi / 3) + 0.4
        orbs.append({"x": cx + math.cos(ang) * 90, "y": cy + math.sin(ang) * 90, "vx": math.cos(ang + 1.1) * 480.0, "vy": math.sin(ang + 1.1) * 480.0, "col": cols[i % len(cols)]})

    web_canvas = np.zeros((H, W, 3), dtype=np.uint8)
    sparks: list[list[float]] = []

    for f in range(n_frames):
        t = f * dt
        pulse = float(audio_env[f]) if f < len(audio_env) else 0.3
        # Smoothly morph sides every 12 seconds (Hexagon -> Pentagon -> Octagon -> Diamond)
        sides_cycle = [6, 5, 8, 4]
        n_sides = sides_cycle[(f // 360 + seed) % len(sides_cycle)]
        rot = t * 0.38

        verts = [
            (cx + math.cos(rot + k * 2 * math.pi / n_sides) * poly_r, cy + math.sin(rot + k * 2 * math.pi / n_sides) * poly_r)
            for k in range(n_sides)
        ]

        # Ultra-fast uint8 C++ decay every 2nd frame (~0.4ms vs 45ms float32!)
        if f % 2 == 0:
            web_canvas = cv2.subtract(web_canvas, (2, 2, 2, 0))

        for o in orbs:
            px0, py0 = o["x"], o["y"]
            o["x"] += o["vx"] * dt
            o["y"] += o["vy"] * dt
            # Check polygon edge collisions
            for k in range(n_sides):
                x1, y1 = verts[k]
                x2, y2 = verts[(k + 1) % n_sides]
                ex, ey = x2 - x1, y2 - y1
                elen = max(1e-4, math.hypot(ex, ey))
                # Inward normal
                nx, ny = -ey / elen, ex / elen
                if nx * (cx - x1) + ny * (cy - y1) < 0:
                    nx, ny = -nx, -ny
                signed_d = (o["x"] - x1) * nx + (o["y"] - y1) * ny
                if signed_d < 18.0:
                    o["x"] += nx * (18.5 - signed_d)
                    o["y"] += ny * (18.5 - signed_d)
                    dot = o["vx"] * nx + o["vy"] * ny
                    if dot < 0:
                        o["vx"] -= 2.0 * dot * nx
                        o["vy"] -= 2.0 * dot * ny
                        _spawn_sparks(sparks, rng, o["x"], o["y"], o["col"], n=7)
            # Draw glowing laser web segment onto persistent uint8 web_canvas
            cv2.line(web_canvas, (int(px0), int(py0)), (int(o["x"]), int(o["y"])), tuple(int(c * 0.88) for c in o["col"]), 3, cv2.LINE_AA)

        frame = cv2.add(bg_base, web_canvas)
        glow = np.zeros((BLOOM_H, BLOOM_W, 3), dtype=np.uint8)

        # Draw crisp glowing outer polygon
        pts_np = np.array([[int(vx), int(vy)] for vx, vy in verts], dtype=np.int32)
        pcol = cols[(f // 360) % len(cols)]
        cv2.polylines(frame, [pts_np], True, pcol, 8, cv2.LINE_AA)
        cv2.polylines(frame, [pts_np], True, (255, 255, 255), 2, cv2.LINE_AA)
        cv2.polylines(glow, [(pts_np // 4)], True, pcol, 4, cv2.LINE_AA)

        # Dynamic live laser triangle connecting the 3 orbs
        for i in range(3):
            p1 = (int(orbs[i]["x"]), int(orbs[i]["y"]))
            p2 = (int(orbs[(i + 1) % 3]["x"]), int(orbs[(i + 1) % 3]["y"]))
            cv2.line(frame, p1, p2, (230, 245, 255), 3, cv2.LINE_AA)
            cv2.line(glow, (p1[0] // 4, p1[1] // 4), (p2[0] // 4, p2[1] // 4), orbs[i]["col"], 2, cv2.LINE_AA)

        _update_and_draw_sparks(frame, glow, sparks, dt, gravity=0.0)
        for o in orbs:
            _draw_glossy_orb(frame, glow, o["x"], o["y"], 18.0 + pulse * 4.0, o["col"])

        yield _apply_hdr_bloom(frame, glow, strength=0.92)


WORLD_GENERATORS = {
    "neon_territory_clash": _gen_neon_territory_clash,
    "crystal_brick_breaker": _gen_crystal_brick_breaker,
    "ivory_marble_cascade": _gen_ivory_marble_cascade,
    "neon_ring_colosseum": _gen_neon_ring_colosseum,
    "cyber_pendulum_harmony": _gen_cyber_pendulum_harmony,
    "polygon_laser_spiro": _gen_polygon_laser_spiro,
}

LIGHT_WORLDS = {w["id"] for w in PHYSICS_WORLDS if w.get("theme") == "light"}


def build_chapter_hud_png(
    chapter_idx: int,
    total_chapters: int,
    chapter_title: str,
    pillar: str,
    world_name: str,
    out_png: Path,
    *,
    is_light_world: bool = False,
) -> Path:
    """Create razor-sharp native 1920x1080 transparent top-bar Story HUD overlay (auto dark/light theme!)."""
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dr = ImageDraw.Draw(im)
    pcfg = PILLAR_CONFIG.get(pillar, PILLAR_CONFIG["arbeitsplatz"])
    accent = pcfg["tape_bg"]
    eyebrow = str(pcfg["eyebrow_de"])

    sc = H / 720.0
    f_small = ImageFont.truetype(str(find_font_path("JetBrainsMono-Bold.ttf")), int(round(16 * sc)))
    f_title = ImageFont.truetype(str(find_font_path("BeVietnamPro-Bold.ttf")), int(round(19 * sc)))

    if is_light_world:
        pill_bg = (255, 255, 255, 228)
        pill_out = (148, 163, 184, 150)
        title_fg = (15, 23, 42, 250)
        brand_fg = (30, 41, 59, 235)
        accent_txt = (14, 116, 238, 255)
    else:
        pill_bg = (8, 12, 24, 215)
        pill_out = (*accent, 145)
        title_fg = (255, 255, 255, 252)
        brand_fg = (226, 232, 240, 235)
        accent_txt = (*accent, 255)

    chap_lbl = f"KAPITEL {chapter_idx + 1}/{total_chapters}"
    title_clean = chapter_title.strip()[:48]
    bb1 = dr.textbbox((0, 0), chap_lbl, font=f_small)
    bb2 = dr.textbbox((0, 0), title_clean, font=f_title)
    m = int(round(28 * sc))
    top_y = int(round(20 * sc))
    pill_h = int(round(42 * sc))
    pill_w = min(int(W * 0.56), int(round(56 * sc)) + (bb1[2] - bb1[0]) + int(round(26 * sc)) + (bb2[2] - bb2[0]) + int(round(28 * sc)))

    dr.rounded_rectangle([m, top_y, m + pill_w, top_y + pill_h], radius=int(round(11 * sc)), fill=pill_bg, outline=pill_out, width=2)
    dot_r = int(round(6 * sc))
    dot_cx = m + int(round(22 * sc))
    dot_cy = top_y + pill_h // 2
    dr.ellipse([dot_cx - dot_r, dot_cy - dot_r, dot_cx + dot_r, dot_cy + dot_r], fill=accent_txt)
    tx1 = dot_cx + dot_r + int(round(12 * sc))
    dr.text((tx1, top_y + int(round(10 * sc))), chap_lbl, font=f_small, fill=accent_txt)
    sep_x = tx1 + (bb1[2] - bb1[0]) + int(round(12 * sc))
    dr.text((sep_x, top_y + int(round(8 * sc))), "•", font=f_title, fill=(148, 163, 184, 200))
    dr.text((sep_x + int(round(20 * sc)), top_y + int(round(8 * sc))), title_clean, font=f_title, fill=title_fg)

    tag_txt = f"STILLE WENDUNGEN  |  {eyebrow}"
    bb3 = dr.textbbox((0, 0), tag_txt, font=f_small)
    tw = (bb3[2] - bb3[0]) + int(round(36 * sc))
    dr.rounded_rectangle([W - m - tw, top_y + 2, W - m, top_y + pill_h - 2], radius=int(round(9 * sc)), fill=pill_bg, outline=pill_out, width=1)
    dr.text((W - m - tw + int(round(18 * sc)), top_y + int(round(10 * sc))), tag_txt, font=f_small, fill=brand_fg)

    out_png.parent.mkdir(parents=True, exist_ok=True)
    im.save(str(out_png), optimize=True)
    return out_png


def render_physics_act_clip(
    world_id: str,
    pillar: str,
    dur_sec: float,
    seed: int,
    out_mp4: Path,
    audio_env: list[float] | None = None,
    hud_png: Path | None = None,
) -> Path:
    """Render 1 continuous TRUE NATIVE 1920x1080 @ 30fps OpenCV HDR-Bloom Physics Act via FFmpeg pipe."""
    cv2.setNumThreads(1)
    n_frames = max(SIM_FPS, int(round(dur_sec * SIM_FPS)))
    pal = VIVID_PALETTES.get(pillar, VIVID_PALETTES["familie_erbe"])
    gen_fn = WORLD_GENERATORS.get(world_id, _gen_neon_territory_clash)

    if audio_env and len(audio_env) >= 2:
        env_arr = np.interp(
            np.linspace(0, len(audio_env) - 1, n_frames),
            np.arange(len(audio_env)),
            np.asarray(audio_env, dtype=np.float32),
        )
    else:
        env_arr = np.full(n_frames, 0.35, dtype=np.float32)

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    fade_out_st = max(0.2, dur_sec - 0.45)

    # Zero upscaling! Native 1920x1080 RGB24 straight into libx264!
    if hud_png and hud_png.exists():
        fc = (
            f"[0:v]fade=t=in:st=0:d=0.45,fade=t=out:st={fade_out_st:.3f}:d=0.45[bg];"
            f"[bg][1:v]overlay=0:0,format=yuv420p[vout]"
        )
        cmd = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "rawvideo", "-pix_fmt", "rgb24",
            "-s", f"{W}x{H}", "-r", str(SIM_FPS),
            "-i", "-",
            "-i", str(hud_png),
            "-filter_complex", fc,
            "-map", "[vout]",
            "-t", f"{dur_sec:.3f}",
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18", "-threads", "1",
            "-pix_fmt", "yuv420p", "-color_range", "tv", "-an",
            str(out_mp4),
        ]
    else:
        vf = f"fade=t=in:st=0:d=0.45,fade=t=out:st={fade_out_st:.3f}:d=0.45,format=yuv420p"
        cmd = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "rawvideo", "-pix_fmt", "rgb24",
            "-s", f"{W}x{H}", "-r", str(SIM_FPS),
            "-i", "-",
            "-vf", vf,
            "-t", f"{dur_sec:.3f}",
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18", "-threads", "1",
            "-pix_fmt", "yuv420p", "-color_range", "tv", "-an",
            str(out_mp4),
        ]

    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    assert proc.stdin is not None
    try:
        for frame in gen_fn(n_frames, pal, seed, env_arr):
            proc.stdin.write(frame.tobytes())
        proc.stdin.close()
        err = proc.stderr.read() if proc.stderr else b""
        rc = proc.wait()
        if rc != 0:
            raise RuntimeError(f"1080p Physics FFmpeg pipe failed ({world_id}, rc={rc}): {err.decode('utf-8', errors='ignore')[-500:]}")
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass
        raise
    return out_mp4
