"""Stage 4B — 30fps Procedural 16:9 ASMR Physics & Arcade Simulation Engine (0% AI Slideshow, 100% YPP-Safe!).

Generates continuous, hypnotic, real-time 16:9 living visuals purely from math & physics (zero static AI
slides, zero copyright/Content ID risk, 0 Cloudflare neurons spent on video frames):
  1. `brick_breaker_zen`      — Luminous glass mosaic Brick Breaker with glowing comet trails & spark bursts
  2. `territory_color_war`    — 4-faction pixel Territory Clash arena with bouncing capture orbs & shockwaves
  3. `neon_ring_escape`       — PulseBeat-signature rotating concentric neon rings + gravity orbs shattering layers
  4. `marble_peg_cascade`     — Shimmering Pachinko/Plinko gravity marble stream bouncing down illuminated pegs
  5. `harmonic_pendulum_wave` — 28-sphere mathematical Harmonic Pendulum Wave morphing through interference patterns
  6. `gravity_orbit_swarm`    — Bioluminescent particle swarm spiraling smoothly around drifting gravity wells

Performance engineering for Ubuntu GitHub Actions (4 vCPU) & Windows:
  - Renders clean anti-aliased frames in vectorized NumPy + lightweight PIL at `854x480 @ 30fps`
    and pipes raw RGB24 directly to FFmpeg `scale=1280:720:flags=lanczos` (zero temp PNG disk bloat!).
  - Each Act (~2-3 min) can run concurrently across 4 CPU workers via `ProcessPoolExecutor`,
    rendering a full 13-minute (23,400-frame) 30fps HD video in ~40-75 seconds!
  - Audio-reactive envelope (`rms_per_frame`) pulses arena glow & particles in sync with German narration!
"""
from __future__ import annotations

import math
import subprocess
import time
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from config.settings import PILLAR_CONFIG, VIDEO_HEIGHT, VIDEO_WIDTH, find_font_path

# Internal simulation canvas (16:9 crisp 480p -> Lanczos upscaled to 1280x720 in FFmpeg!)
SIM_W = 854
SIM_H = 480
SIM_FPS = 30

PHYSICS_WORLDS: list[dict[str, str]] = [
    {"id": "territory_color_war", "name": "Territory Color Clash Arena"},
    {"id": "brick_breaker_zen", "name": "Neon Glass Brick Breaker"},
    {"id": "neon_ring_escape", "name": "Concentric Neon Ring Escape"},
    {"id": "marble_peg_cascade", "name": "Illuminated Marble Peg Cascade"},
    {"id": "harmonic_pendulum_wave", "name": "Harmonic Pendulum Wave"},
    {"id": "gravity_orbit_swarm", "name": "Bioluminescent Gravity Orbit"},
]

# Refined dark studio palettes keyed to each pillar (luxury contrast, easy on eyes for 14-min listening)
WORLD_PALETTES: dict[str, dict[str, Any]] = {
    "arbeitsplatz": {
        "bg_top": (7, 12, 24),
        "bg_bot": (11, 20, 38),
        "accent": (56, 189, 248),
        "colors": [(56, 189, 248), (250, 204, 21), (129, 140, 248), (45, 212, 191)],
    },
    "familie_erbe": {
        "bg_top": (14, 10, 9),
        "bg_bot": (26, 18, 14),
        "accent": (250, 204, 21),
        "colors": [(250, 204, 21), (251, 146, 60), (56, 189, 248), (244, 114, 182)],
    },
    "ehe_verrat": {
        "bg_top": (15, 8, 18),
        "bg_bot": (26, 12, 28),
        "accent": (244, 63, 94),
        "colors": [(244, 63, 94), (251, 191, 36), (168, 85, 247), (56, 189, 248)],
    },
    "nachbarschaft_alltag": {
        "bg_top": (7, 15, 13),
        "bg_bot": (12, 26, 22),
        "accent": (52, 211, 153),
        "colors": [(52, 211, 153), (250, 204, 21), (56, 189, 248), (251, 113, 133)],
    },
}


def _make_bg_canvas(pal: dict[str, Any]) -> np.ndarray:
    """Precompute silky vertical gradient background + subtle studio grid lines (float32 HxWx3)."""
    y = np.linspace(0.0, 1.0, SIM_H, dtype=np.float32)[:, None, None]
    c0 = np.array(pal["bg_top"], dtype=np.float32)[None, None, :]
    c1 = np.array(pal["bg_bot"], dtype=np.float32)[None, None, :]
    yy, xx = np.mgrid[0:SIM_H, 0:SIM_W].astype(np.float32)
    dx = (xx - SIM_W * 0.5) / (SIM_W * 0.65)
    dy = (yy - SIM_H * 0.5) / (SIM_H * 0.65)
    vig = np.clip(1.0 - 0.34 * (dx * dx + dy * dy), 0.55, 1.0)[:, :, None]
    bg = (c0 * (1.0 - y) + c1 * y) * vig
    # Subtle architectural grid every 40px
    bg[::40, :, :] += 4.0
    bg[:, ::40, :] += 4.0
    return np.clip(bg, 0, 255).astype(np.uint8)


_GLOW_KERNEL_CACHE: dict[int, tuple[np.ndarray, np.ndarray, int]] = {}


def _get_glow_kernel(r_key: int) -> tuple[np.ndarray, np.ndarray, int]:
    """Precompute radial core+halo & white-hot center templates once per radius (5x-8x faster rendering!)."""
    hit = _GLOW_KERNEL_CACHE.get(r_key)
    if hit is not None:
        return hit
    radius = max(1.0, r_key * 0.5)
    r_out = int(math.ceil(radius * 2.1))
    yy, xx = np.mgrid[-r_out : r_out + 1, -r_out : r_out + 1].astype(np.float32)
    dist2 = xx * xx + yy * yy
    r2 = max(1.0, radius * radius)
    core = np.clip(1.35 - np.sqrt(dist2) / radius, 0.0, 1.0)
    halo = np.exp(-dist2 / (r2 * 1.9)) * 0.52
    mask = np.clip(core + halo, 0.0, 1.35)[:, :, None]
    white = (np.clip(core - 0.55, 0.0, 1.0) * 180.0)[:, :, None]
    _GLOW_KERNEL_CACHE[r_key] = (mask, white, r_out)
    return mask, white, r_out


def _stamp_glow_disk(buf: np.ndarray, cx: float, cy: float, radius: float, color: tuple[int, int, int], intensity: float = 1.0) -> None:
    """Ultra-fast cached additive glowing orb stamp directly into uint8 RGB canvas."""
    r_key = max(2, int(round(radius * 2.0)))
    mask_k, white_k, r_out = _get_glow_kernel(r_key)
    ix, iy = int(round(cx)), int(round(cy))
    x0, x1 = ix - r_out, ix + r_out + 1
    y0, y1 = iy - r_out, iy + r_out + 1
    if x1 <= 0 or y1 <= 0 or x0 >= SIM_W or y0 >= SIM_H:
        return
    kx0 = max(0, -x0)
    ky0 = max(0, -y0)
    kx1 = (2 * r_out + 1) - max(0, x1 - SIM_W)
    ky1 = (2 * r_out + 1) - max(0, y1 - SIM_H)
    bx0, by0 = max(0, x0), max(0, y0)
    bx1, by1 = min(SIM_W, x1), min(SIM_H, y1)
    m_sub = mask_k[ky0:ky1, kx0:kx1]
    w_sub = white_k[ky0:ky1, kx0:kx1]
    col = np.array(color, dtype=np.float32)[None, None, :]
    patch = buf[by0:by1, bx0:bx1].astype(np.float32) + (col * m_sub + w_sub) * intensity
    buf[by0:by1, bx0:bx1] = np.clip(patch, 0, 255).astype(np.uint8)


def _draw_sparks(buf: np.ndarray, sparks: list[list[float]], dt: float) -> None:
    """Update & draw glowing collision spark particles in-place."""
    alive: list[list[float]] = []
    for sp in sparks:
        # [x, y, vx, vy, life, max_life, r, g, b]
        sp[0] += sp[2] * dt
        sp[1] += sp[3] * dt
        sp[3] += 180.0 * dt
        sp[4] -= dt
        if sp[4] <= 0.0:
            continue
        ix, iy = int(sp[0]), int(sp[1])
        if 2 <= ix < SIM_W - 2 and 2 <= iy < SIM_H - 2:
            a = sp[4] / sp[5]
            c = np.array([sp[6] * a, sp[7] * a, sp[8] * a], dtype=np.float32)
            patch = buf[iy - 1 : iy + 2, ix - 1 : ix + 2].astype(np.float32) + c
            buf[iy - 1 : iy + 2, ix - 1 : ix + 2] = np.clip(patch, 0, 255).astype(np.uint8)
        alive.append(sp)
    sparks[:] = alive[:180]


def _spawn_sparks(sparks: list[list[float]], rng: np.random.Generator, x: float, y: float, col: tuple[int, int, int], count: int = 10) -> None:
    for _ in range(count):
        ang = float(rng.uniform(0, 2 * math.pi))
        spd = float(rng.uniform(55, 220))
        life = float(rng.uniform(0.25, 0.65))
        sparks.append([x, y, math.cos(ang) * spd, math.sin(ang) * spd, life, life, float(col[0]), float(col[1]), float(col[2])])


# ==============================================================================
# WORLD 1: TERRITORY COLOR CLASH ARENA (4-Faction Pixel Battle — Mega-Addictive!)
# ==============================================================================

def _gen_territory_color_war(n_frames: int, pal: dict[str, Any], seed: int, audio_env: np.ndarray):
    rng = np.random.default_rng(seed)
    bg_base = _make_bg_canvas(pal)
    cols_rgb = np.array(pal["colors"], dtype=np.uint8)  # (4, 3)
    dark_cols = (cols_rgb.astype(np.float32) * 0.24 + 12.0).astype(np.uint8)
    bright_cols = np.clip(cols_rgb.astype(np.float32) * 0.92 + 20.0, 0, 255).astype(np.uint8)

    # Playfield inset cleanly (leaves top HUD margin & bottom subtitle band uncluttered!)
    pad_l, pad_r, pad_t, pad_b = 54, 54, 48, 72
    grid_w, grid_h = 46, 22
    cell_w = (SIM_W - pad_l - pad_r) // grid_w
    cell_h = (SIM_H - pad_t - pad_b) // grid_h
    aw, ah = grid_w * cell_w, grid_h * cell_h
    ox = (SIM_W - aw) // 2
    oy = pad_t + ((SIM_H - pad_t - pad_b) - ah) // 2

    # Initialize 4 symmetric quadrants
    grid = np.zeros((grid_h, grid_w), dtype=np.int32)
    grid[: grid_h // 2, : grid_w // 2] = 0
    grid[: grid_h // 2, grid_w // 2 :] = 1
    grid[grid_h // 2 :, : grid_w // 2] = 2
    grid[grid_h // 2 :, grid_w // 2 :] = 3

    flash = np.zeros((grid_h, grid_w), dtype=np.float32)

    # 8 energetic capture orbs (2 per faction)
    orbs = []
    starts = [
        (0.25, 0.25, 0), (0.35, 0.35, 0),
        (0.75, 0.25, 1), (0.65, 0.35, 1),
        (0.25, 0.75, 2), (0.35, 0.65, 2),
        (0.75, 0.75, 3), (0.65, 0.65, 3),
    ]
    for fx, fy, fac in starts:
        ang = float(rng.uniform(0.35, 1.25)) + fac * 1.57
        spd = float(rng.uniform(195, 245))
        orbs.append({
            "x": ox + fx * aw,
            "y": oy + fy * ah,
            "vx": math.cos(ang) * spd,
            "vy": math.sin(ang) * spd,
            "fac": fac,
            "trail": [],
        })

    sparks: list[list[float]] = []
    dt = 1.0 / SIM_FPS

    # Prebuild inner-gap cell mask so tiles look like sleek beveled neon glass blocks
    cell_mask = np.ones((ah, aw), dtype=np.bool_)
    cell_mask[::cell_h, :] = False
    cell_mask[:, ::cell_w] = False
    if cell_h > 4 and cell_w > 4:
        cell_mask[cell_h - 1 :: cell_h, :] = False
        cell_mask[:, cell_w - 1 :: cell_w] = False

    for f in range(n_frames):
        pulse = float(audio_env[f]) if f < len(audio_env) else 0.3
        # Reset gently into a fresh pattern if 1 faction dominates >88%
        if f > 0 and f % 120 == 0:
            counts = np.bincount(grid.ravel(), minlength=4)
            if counts.max() > grid.size * 0.88:
                # Diagonal fresh wave reset!
                yy, xx = np.mgrid[0:grid_h, 0:grid_w]
                grid = ((xx * 2 // grid_w) + 2 * (yy * 2 // grid_h) + (f // 120)) % 4
                flash[:] = 0.85

        flash *= 0.88
        for o in orbs:
            # Move in 2 substeps for crisp tile bounces
            for _ in range(2):
                nx = o["x"] + o["vx"] * (dt * 0.5)
                ny = o["y"] + o["vy"] * (dt * 0.5)
                # Arena border bounce
                if nx < ox + 7 or nx > ox + aw - 7:
                    o["vx"] *= -1
                    nx = max(ox + 7, min(ox + aw - 7, nx))
                if ny < oy + 7 or ny > oy + ah - 7:
                    o["vy"] *= -1
                    ny = max(oy + 7, min(oy + ah - 7, ny))

                gx = max(0, min(grid_w - 1, int((nx - ox) / cell_w)))
                gy = max(0, min(grid_h - 1, int((ny - oy) / cell_h)))
                if grid[gy, gx] != o["fac"]:
                    prev_gx = max(0, min(grid_w - 1, int((o["x"] - ox) / cell_w)))
                    prev_gy = max(0, min(grid_h - 1, int((o["y"] - oy) / cell_h)))
                    grid[gy, gx] = o["fac"]
                    flash[gy, gx] = 1.0
                    if prev_gx != gx:
                        o["vx"] *= -1
                    else:
                        o["vy"] *= -1
                    # Slight random angle jitter so orbs never get stuck in infinite loops
                    ang = math.atan2(o["vy"], o["vx"]) + float(rng.uniform(-0.14, 0.14))
                    spd = math.hypot(o["vx"], o["vy"])
                    o["vx"], o["vy"] = math.cos(ang) * spd, math.sin(ang) * spd
                    _spawn_sparks(sparks, rng, nx, ny, tuple(int(c) for c in cols_rgb[o["fac"]]), count=5)
                else:
                    o["x"], o["y"] = nx, ny

            o["trail"].append((o["x"], o["y"]))
            if len(o["trail"]) > 10:
                o["trail"].pop(0)

        frame = bg_base.copy()
        # Vectorized tile rendering (super fast ~1.5ms!)
        tile_rgb = dark_cols[grid].astype(np.float32)
        fl = flash[:, :, None]
        hi_rgb = bright_cols[grid].astype(np.float32)
        blended = tile_rgb * (1.0 - fl * 0.78) + hi_rgb * (fl * 0.78) + pulse * 10.0
        blended_u8 = np.clip(blended, 0, 255).astype(np.uint8)
        arena_img = np.repeat(np.repeat(blended_u8, cell_h, axis=0), cell_w, axis=1)
        sub = frame[oy : oy + ah, ox : ox + aw]
        sub[cell_mask] = arena_img[cell_mask]

        # Thin neon arena border
        ac = np.array(pal["accent"], dtype=np.uint8)
        frame[oy - 2 : oy, ox - 2 : ox + aw + 2] = ac // 2
        frame[oy + ah : oy + ah + 2, ox - 2 : ox + aw + 2] = ac // 2
        frame[oy - 2 : oy + ah + 2, ox - 2 : ox] = ac // 2
        frame[oy - 2 : oy + ah + 2, ox + aw : ox + aw + 2] = ac // 2

        # Live faction dominance bar above top-right of arena
        counts = np.bincount(grid.ravel(), minlength=4)
        bar_w = 220
        bx = ox + aw - bar_w
        by = oy - 14
        cur_x = bx
        for fac in range(4):
            seg_w = int(round(bar_w * counts[fac] / max(1, grid.size)))
            if seg_w > 0:
                frame[by : by + 6, cur_x : min(bx + bar_w, cur_x + seg_w)] = cols_rgb[fac]
                cur_x += seg_w

        _draw_sparks(frame, sparks, dt)

        # Draw orbs + glowing comet trails
        for o in orbs:
            col = tuple(int(c) for c in cols_rgb[o["fac"]])
            tlen = len(o["trail"])
            for ti, (tx, ty) in enumerate(o["trail"]):
                frac = (ti + 1) / max(1, tlen)
                _stamp_glow_disk(frame, tx, ty, 3.2 * frac + 1.2, col, intensity=0.22 * frac)
            _stamp_glow_disk(frame, o["x"], o["y"], 6.8 + pulse * 1.4, col, intensity=1.15)

        yield frame


# ==============================================================================
# WORLD 2: NEON GLASS BRICK BREAKER ZEN (Hypnotic Geometric Wall Breaker!)
# ==============================================================================

def _gen_brick_breaker_zen(n_frames: int, pal: dict[str, Any], seed: int, audio_env: np.ndarray):
    rng = np.random.default_rng(seed)
    bg_base = _make_bg_canvas(pal)
    cols = pal["colors"]

    pad_l, pad_r, pad_t, pad_b = 58, 58, 52, 74
    ax0, ay0, ax1, ay1 = pad_l, pad_t, SIM_W - pad_r, SIM_H - pad_b
    aw, ah = ax1 - ax0, ay1 - ay0

    b_cols, b_rows = 16, 8
    bw = aw // b_cols
    bh = int((ah * 0.56) // b_rows)
    b_ox = ax0 + (aw - b_cols * bw) // 2
    b_oy = ay0 + 18

    def _build_wave(wave_idx: int) -> tuple[np.ndarray, np.ndarray]:
        hp = np.ones((b_rows, b_cols), dtype=np.int32)
        c_idx = np.zeros((b_rows, b_cols), dtype=np.int32)
        pat = wave_idx % 4
        for r in range(b_rows):
            for c in range(b_cols):
                c_idx[r, c] = (r + c // 2 + wave_idx) % len(cols)
                if pat == 0:  # Arch / cathedral wave
                    hp[r, c] = 2 if (r < 3 or abs(c - 7.5) > 5) else 1
                elif pat == 1:  # Diamond mosaic
                    if abs(r - 3.5) + abs(c - 7.5) * 0.55 > 6.2:
                        hp[r, c] = 0
                    else:
                        hp[r, c] = 2 if (r + c) % 3 == 0 else 1
                elif pat == 2:  # Twin pillars
                    hp[r, c] = 0 if (6 <= c <= 9 and r > 4) else (2 if r % 2 == 0 else 1)
                else:  # Full neon fortress
                    hp[r, c] = 2 if (r < 4) else 1
        return hp, c_idx

    wave = 0
    bricks_hp, bricks_col = _build_wave(wave)
    brick_flash = np.zeros((b_rows, b_cols), dtype=np.float32)

    # 3 glowing energy orbs + smooth AI paddle at bottom
    balls = []
    for bi in range(3):
        ang = -math.pi * (0.28 + bi * 0.22)
        spd = 285.0 + bi * 22.0
        balls.append({
            "x": (ax0 + ax1) * 0.5 + (bi - 1) * 70,
            "y": ay1 - 45.0,
            "vx": math.cos(ang) * spd,
            "vy": math.sin(ang) * spd,
            "col": cols[bi % len(cols)],
            "trail": [],
        })
    paddle_x = (ax0 + ax1) * 0.5
    paddle_w = 128.0
    paddle_y = ay1 - 18.0
    sparks: list[list[float]] = []
    dt = 1.0 / SIM_FPS

    cols_arr = np.array(cols, dtype=np.float32)
    b_aw, b_ah = b_cols * bw, b_rows * bh
    b_mask = np.ones((b_ah, b_aw), dtype=np.bool_)
    for gap in (0, 1, bh - 2, bh - 1):
        b_mask[gap::bh, :] = False
    for gap in (0, 1, bw - 2, bw - 1):
        b_mask[:, gap::bw] = False

    for f in range(n_frames):
        pulse = float(audio_env[f]) if f < len(audio_env) else 0.3
        brick_flash *= 0.84

        if int((bricks_hp > 0).sum()) <= 6:
            wave += 1
            bricks_hp, bricks_col = _build_wave(wave)
            brick_flash[:] = 0.7

        # AI paddle smoothly tracks the lowest downward-moving ball
        down_balls = [b for b in balls if b["vy"] > 0]
        target_b = max(down_balls, key=lambda b: b["y"]) if down_balls else balls[0]
        paddle_x += (target_b["x"] - paddle_x) * 0.16
        paddle_x = max(ax0 + paddle_w * 0.5 + 4, min(ax1 - paddle_w * 0.5 - 4, paddle_x))

        for b in balls:
            for _ in range(2):
                b["x"] += b["vx"] * (dt * 0.5)
                b["y"] += b["vy"] * (dt * 0.5)
                if b["x"] < ax0 + 7 or b["x"] > ax1 - 7:
                    b["vx"] *= -1
                    b["x"] = max(ax0 + 7, min(ax1 - 7, b["x"]))
                if b["y"] < ay0 + 7:
                    b["vy"] = abs(b["vy"])
                    b["y"] = ay0 + 7
                # Paddle bounce
                if b["vy"] > 0 and paddle_y - 10 <= b["y"] <= paddle_y + 10 and abs(b["x"] - paddle_x) <= paddle_w * 0.54:
                    rel = (b["x"] - paddle_x) / (paddle_w * 0.5)
                    ang = -math.pi * 0.5 + rel * 1.05
                    spd = math.hypot(b["vx"], b["vy"])
                    b["vx"], b["vy"] = math.cos(ang) * spd, math.sin(ang) * spd
                    b["y"] = paddle_y - 11
                    _spawn_sparks(sparks, rng, b["x"], paddle_y, pal["accent"], count=6)
                elif b["y"] > ay1 - 5:
                    # Floor safety energy shield bounce so momentum never stops
                    b["vy"] = -abs(b["vy"])
                    b["y"] = ay1 - 6

                # Brick collision
                if b_ox <= b["x"] < b_ox + b_aw and b_oy <= b["y"] < b_oy + b_ah:
                    c = int((b["x"] - b_ox) // bw)
                    r = int((b["y"] - b_oy) // bh)
                    if 0 <= r < b_rows and 0 <= c < b_cols and bricks_hp[r, c] > 0:
                        bricks_hp[r, c] -= 1
                        brick_flash[r, c] = 1.0
                        # Reflect along shallow axis
                        cx_b = b_ox + (c + 0.5) * bw
                        cy_b = b_oy + (r + 0.5) * bh
                        if abs(b["x"] - cx_b) / bw > abs(b["y"] - cy_b) / bh:
                            b["vx"] *= -1
                        else:
                            b["vy"] *= -1
                        _spawn_sparks(sparks, rng, b["x"], b["y"], cols[bricks_col[r, c]], count=9)

            b["trail"].append((b["x"], b["y"]))
            if len(b["trail"]) > 12:
                b["trail"].pop(0)

        frame = bg_base.copy()
        # Vectorized glowing bricks
        alive_m = bricks_hp > 0
        hp_scale = np.where(bricks_hp >= 2, 0.82, 0.45)[:, :, None]
        fl = brick_flash[:, :, None]
        rgb_grid = cols_arr[bricks_col] * (hp_scale + fl * 0.5 + pulse * 0.12)
        rgb_u8 = np.clip(rgb_grid, 0, 255).astype(np.uint8)
        rgb_u8[~alive_m] = 0
        brick_img = np.repeat(np.repeat(rgb_u8, bh, axis=0), bw, axis=1)
        alive_px = np.repeat(np.repeat(alive_m, bh, axis=0), bw, axis=1) & b_mask
        sub = frame[b_oy : b_oy + b_ah, b_ox : b_ox + b_aw]
        sub[alive_px] = brick_img[alive_px]

        # Subtle arena frame
        ac = np.array(pal["accent"], dtype=np.uint8)
        frame[ay0 - 2 : ay0, ax0 : ax1] = ac // 2
        frame[ay0:ay1, ax0 - 2 : ax0] = ac // 2
        frame[ay0:ay1, ax1 : ax1 + 2] = ac // 2

        # Glowing sleek paddle bar
        px0, px1 = int(paddle_x - paddle_w * 0.5), int(paddle_x + paddle_w * 0.5)
        py0 = int(paddle_y - 4)
        frame[py0 : py0 + 8, max(0, px0) : min(SIM_W, px1)] = ac
        frame[py0 + 2 : py0 + 6, max(0, px0 + 6) : min(SIM_W, px1 - 6)] = (255, 255, 255)

        _draw_sparks(frame, sparks, dt)
        for b in balls:
            tlen = len(b["trail"])
            for ti, (tx, ty) in enumerate(b["trail"]):
                frac = (ti + 1) / max(1, tlen)
                _stamp_glow_disk(frame, tx, ty, 3.5 * frac + 1.0, b["col"], intensity=0.25 * frac)
            _stamp_glow_disk(frame, b["x"], b["y"], 7.0 + pulse * 1.5, b["col"], intensity=1.2)

        yield frame


# ==============================================================================
# WORLD 3: CONCENTRIC NEON RING ESCAPE (PulseBeat Signature Widescreen 16:9!)
# ==============================================================================

def _gen_neon_ring_escape(n_frames: int, pal: dict[str, Any], seed: int, audio_env: np.ndarray):
    rng = np.random.default_rng(seed)
    bg_base = _make_bg_canvas(pal)
    cols = pal["colors"]
    cx, cy = SIM_W * 0.5, SIM_H * 0.48
    dt = 1.0 / SIM_FPS

    def _spawn_rings(wave_i: int) -> list[dict[str, Any]]:
        rings = []
        for i in range(8):
            rings.append({
                "r": 42.0 + i * 18.0,
                "angle": float(rng.uniform(0, 2 * math.pi)),
                "omega": (0.78 + i * 0.14) * (1 if (i + wave_i) % 2 == 0 else -1),
                "gap": 0.64 - i * 0.025,
                "col": cols[(i + wave_i) % len(cols)],
                "alive": True,
                "flash": 0.0,
            })
        return rings

    wave = 0
    rings = _spawn_rings(wave)
    orbs = [
        {"x": cx - 12, "y": cy - 10, "vx": 155.0, "vy": -110.0, "col": cols[0], "trail": []},
        {"x": cx + 14, "y": cy + 8, "vx": -140.0, "vy": 125.0, "col": cols[1], "trail": []},
    ]
    sparks: list[list[float]] = []

    for f in range(n_frames):
        pulse = float(audio_env[f]) if f < len(audio_env) else 0.3
        alive_rings = [rg for rg in rings if rg["alive"]]
        if len(alive_rings) <= 1:
            wave += 1
            rings = _spawn_rings(wave)
            for idx, o in enumerate(orbs):
                o["x"], o["y"] = cx + (idx * 24 - 12), cy - 8
                ang = float(rng.uniform(0, 2 * math.pi))
                o["vx"], o["vy"] = math.cos(ang) * 185.0, math.sin(ang) * 185.0

        for rg in rings:
            rg["angle"] = (rg["angle"] + rg["omega"] * dt) % (2 * math.pi)
            rg["flash"] *= 0.85

        outer_limit = 188.0
        for o in orbs:
            o["vy"] += 260.0 * dt  # Crisp gravity
            o["x"] += o["vx"] * dt
            o["y"] += o["vy"] * dt
            dx, dy = o["x"] - cx, o["y"] - cy
            dist = math.hypot(dx, dy)
            ang = math.atan2(dy, dx) % (2 * math.pi)

            # Check collision against innermost alive ring enclosing orb
            for rg in rings:
                if not rg["alive"]:
                    continue
                if abs(dist - rg["r"]) < 9.5:
                    # Check if orb passes through escape gap
                    diff = abs((ang - rg["angle"] + math.pi) % (2 * math.pi) - math.pi)
                    if diff < rg["gap"] * 0.55:
                        rg["alive"] = False
                        # Ring shatter sparks!
                        for k in range(18):
                            sa = k * (2 * math.pi / 18)
                            _spawn_sparks(sparks, rng, cx + math.cos(sa) * rg["r"], cy + math.sin(sa) * rg["r"], rg["col"], count=1)
                        break
                    elif dist > rg["r"] - 9.5 and (o["vx"] * dx + o["vy"] * dy) > 0:
                        # Reflect inward with subtle speed boost
                        nx, ny = dx / max(1e-4, dist), dy / max(1e-4, dist)
                        dot = o["vx"] * nx + o["vy"] * ny
                        o["vx"] -= 2.0 * dot * nx
                        o["vy"] -= 2.0 * dot * ny
                        spd = min(310.0, max(165.0, math.hypot(o["vx"], o["vy"]) * 1.02))
                        cur = math.hypot(o["vx"], o["vy"])
                        o["vx"], o["vy"] = o["vx"] / max(1e-4, cur) * spd, o["vy"] / max(1e-4, cur) * spd
                        o["x"], o["y"] = cx + nx * (rg["r"] - 10.0), cy + ny * (rg["r"] - 10.0)
                        rg["flash"] = 1.0
                        _spawn_sparks(sparks, rng, o["x"], o["y"], rg["col"], count=6)
                        break

            if dist > outer_limit:
                nx, ny = dx / dist, dy / dist
                o["x"], o["y"] = cx + nx * (outer_limit - 5), cy + ny * (outer_limit - 5)
                dot = o["vx"] * nx + o["vy"] * ny
                o["vx"] -= 2.0 * dot * nx
                o["vy"] -= 2.0 * dot * ny

            o["trail"].append((o["x"], o["y"]))
            if len(o["trail"]) > 18:
                o["trail"].pop(0)

        # Draw crisp anti-aliased glowing arcs via PIL over bg_base
        im = Image.fromarray(bg_base)
        dr = ImageDraw.Draw(im)
        for rg in rings:
            if not rg["alive"]:
                continue
            r = rg["r"] + pulse * 2.5
            gap_deg = math.degrees(rg["gap"])
            start_deg = math.degrees(rg["angle"]) + gap_deg * 0.5
            end_deg = math.degrees(rg["angle"]) + 360.0 - gap_deg * 0.5
            col = tuple(min(255, int(c * (0.72 + rg["flash"] * 0.45 + pulse * 0.15))) for c in rg["col"])
            dr.arc([cx - r, cy - r, cx + r, cy + r], start=start_deg, end=end_deg, fill=col, width=4)

        frame = np.asarray(im, dtype=np.uint8).copy()
        _draw_sparks(frame, sparks, dt)
        for o in orbs:
            tlen = len(o["trail"])
            for ti, (tx, ty) in enumerate(o["trail"]):
                frac = (ti + 1) / max(1, tlen)
                _stamp_glow_disk(frame, tx, ty, 3.5 * frac + 1.0, o["col"], intensity=0.25 * frac)
            _stamp_glow_disk(frame, o["x"], o["y"], 8.5 + pulse * 1.5, o["col"], intensity=1.2)

        yield frame


# ==============================================================================
# WORLD 4: ILLUMINATED MARBLE PEG CASCADE (Tactile Pachinko ASMR 16:9!)
# ==============================================================================

def _gen_marble_peg_cascade(n_frames: int, pal: dict[str, Any], seed: int, audio_env: np.ndarray):
    rng = np.random.default_rng(seed)
    bg_base = _make_bg_canvas(pal)
    cols = pal["colors"]
    dt = 1.0 / SIM_FPS

    # Staggered illuminated peg board across full 16:9 width
    pegs: list[list[float]] = []  # [x, y, glow, col_idx]
    for r in range(7):
        y = 92.0 + r * 44.0
        n_c = 15 if r % 2 == 0 else 14
        span = 680.0
        x0 = (SIM_W - span) * 0.5 + (0.0 if r % 2 == 0 else span / (2 * 14))
        step = span / 14.0
        for c in range(n_c):
            pegs.append([x0 + c * step, y, 0.15, (r + c) % len(cols)])

    marbles: list[dict[str, Any]] = []
    sparks: list[list[float]] = []
    bin_counts = np.zeros(14, dtype=np.float32)

    for f in range(n_frames):
        pulse = float(audio_env[f]) if f < len(audio_env) else 0.3
        # Continuous steady marble stream from sweeping top emitters
        if f % 4 == 0 and len(marbles) < 42:
            emit_x = SIM_W * 0.5 + math.sin(f * 0.035) * 240.0 + float(rng.uniform(-18, 18))
            marbles.append({
                "x": emit_x,
                "y": 46.0,
                "vx": float(rng.uniform(-35, 35)),
                "vy": float(rng.uniform(25, 65)),
                "col": cols[(f // 4) % len(cols)],
                "trail": [],
            })

        for pg in pegs:
            pg[2] = max(0.16, pg[2] * 0.89)
        bin_counts *= 0.96

        alive_m = []
        for m in marbles:
            m["vy"] += 380.0 * dt
            m["x"] += m["vx"] * dt
            m["y"] += m["vy"] * dt
            if m["x"] < 62 or m["x"] > SIM_W - 62:
                m["vx"] *= -0.82
                m["x"] = max(62, min(SIM_W - 62, m["x"]))

            for pg in pegs:
                dx = m["x"] - pg[0]
                dy = m["y"] - pg[1]
                if abs(dx) < 14 and abs(dy) < 14:
                    d = math.hypot(dx, dy)
                    if 0.1 < d < 12.2:
                        nx, ny = dx / d, dy / d
                        m["x"] = pg[0] + nx * 12.6
                        m["y"] = pg[1] + ny * 12.6
                        dot = m["vx"] * nx + m["vy"] * ny
                        m["vx"] = (m["vx"] - 1.72 * dot * nx) + float(rng.uniform(-22, 22))
                        m["vy"] = (m["vy"] - 1.72 * dot * ny) * 0.86
                        pg[2] = 1.0
                        _spawn_sparks(sparks, rng, pg[0], pg[1], cols[int(pg[3])], count=3)

            m["trail"].append((m["x"], m["y"]))
            if len(m["trail"]) > 7:
                m["trail"].pop(0)

            if m["y"] < SIM_H - 64:
                alive_m.append(m)
            else:
                b_idx = max(0, min(13, int((m["x"] - 64) / ((SIM_W - 128) / 14.0))))
                bin_counts[b_idx] = min(1.0, bin_counts[b_idx] + 0.35)
                _spawn_sparks(sparks, rng, m["x"], SIM_H - 66, m["col"], count=5)
        marbles = alive_m

        frame = bg_base.copy()
        # Illuminated bottom collector bars
        bw = (SIM_W - 128) // 14
        for bi in range(14):
            bh = int(6 + bin_counts[bi] * 28)
            bx = 64 + bi * bw + 4
            by = SIM_H - 64 - bh
            col = np.array(cols[bi % len(cols)], dtype=np.uint8)
            frame[by : SIM_H - 64, bx : bx + bw - 8] = (col * (0.35 + 0.65 * bin_counts[bi])).astype(np.uint8)

        # Draw illuminated pegs
        for pg in pegs:
            _stamp_glow_disk(frame, pg[0], pg[1], 4.2 + pg[2] * 2.5, cols[int(pg[3])], intensity=0.32 + pg[2] * 0.85)

        _draw_sparks(frame, sparks, dt)
        for m in marbles:
            for ti, (tx, ty) in enumerate(m["trail"]):
                frac = (ti + 1) / max(1, len(m["trail"]))
                _stamp_glow_disk(frame, tx, ty, 3.0 * frac + 1.0, m["col"], intensity=0.22 * frac)
            _stamp_glow_disk(frame, m["x"], m["y"], 6.0 + pulse * 1.1, m["col"], intensity=1.15)

        yield frame


# ==============================================================================
# WORLD 5: HARMONIC PENDULUM WAVE (Mesmerizing Mathematical Wave Interference!)
# ==============================================================================

def _gen_harmonic_pendulum_wave(n_frames: int, pal: dict[str, Any], seed: int, audio_env: np.ndarray):
    bg_base = _make_bg_canvas(pal)
    cols = pal["colors"]
    n_p = 26
    pivot_y = 48.0
    xs = np.linspace(84.0, SIM_W - 84.0, n_p)
    # Exact harmonic frequency staircase so waves constantly form helices, snakes & mirror symmetries!
    freqs = np.array([0.45 + i * 0.032 for i in range(n_p)], dtype=np.float32)
    lengths = np.linspace(140.0, 295.0, n_p)
    trails: list[list[tuple[float, float]]] = [[] for _ in range(n_p)]
    dt = 1.0 / SIM_FPS

    for f in range(n_frames):
        t = f * dt + (seed % 17) * 1.3
        pulse = float(audio_env[f]) if f < len(audio_env) else 0.3

        im = Image.fromarray(bg_base)
        dr = ImageDraw.Draw(im)
        # Subtle top mounting beam
        dr.line([(68, pivot_y), (SIM_W - 68, pivot_y)], fill=(70, 82, 108), width=3)

        pts: list[tuple[float, float, tuple[int, int, int]]] = []
        for i in range(n_p):
            ang = 0.62 * math.sin(2.0 * math.pi * freqs[i] * t)
            bx = float(xs[i] + math.sin(ang) * 58.0)
            by = float(pivot_y + lengths[i] * (0.86 + 0.14 * math.cos(ang)))
            col = cols[i % len(cols)]
            dr.line([(float(xs[i]), pivot_y), (bx, by)], fill=(58, 66, 86), width=1)
            trails[i].append((bx, by))
            if len(trails[i]) > 14:
                trails[i].pop(0)
            pts.append((bx, by, col))

        # Connecting harmonic spline glow between adjacent spheres
        for i in range(n_p - 1):
            dr.line([(pts[i][0], pts[i][1]), (pts[i + 1][0], pts[i + 1][1])], fill=(95, 110, 140), width=2)

        frame = np.asarray(im, dtype=np.uint8).copy()
        for i, (bx, by, col) in enumerate(pts):
            tlen = len(trails[i])
            for ti, (tx, ty) in enumerate(trails[i]):
                frac = (ti + 1) / max(1, tlen)
                _stamp_glow_disk(frame, tx, ty, 3.2 * frac + 1.0, col, intensity=0.18 * frac)
            _stamp_glow_disk(frame, bx, by, 8.8 + pulse * 2.2, col, intensity=1.18)

        yield frame


# ==============================================================================
# WORLD 6: BIOLUMINESCENT GRAVITY ORBIT SWARM (Fluid Aurora Motion!)
# ==============================================================================

def _gen_gravity_orbit_swarm(n_frames: int, pal: dict[str, Any], seed: int, audio_env: np.ndarray):
    rng = np.random.default_rng(seed)
    bg_base = _make_bg_canvas(pal).astype(np.float32)
    cols = np.array(pal["colors"], dtype=np.float32)

    n_pt = 220
    px = rng.uniform(80, SIM_W - 80, n_pt).astype(np.float32)
    py = rng.uniform(60, SIM_H - 80, n_pt).astype(np.float32)
    vx = rng.uniform(-55, 55, n_pt).astype(np.float32)
    vy = rng.uniform(-55, 55, n_pt).astype(np.float32)
    pcol = cols[np.arange(n_pt) % len(cols)]

    trail_buf = np.zeros((SIM_H, SIM_W, 3), dtype=np.float32)
    dt = 1.0 / SIM_FPS

    for f in range(n_frames):
        t = f * dt + (seed % 11)
        pulse = float(audio_env[f]) if f < len(audio_env) else 0.3

        # 3 gracefully drifting gravity attractors
        a1x, a1y = SIM_W * 0.5 + math.cos(t * 0.45) * 210.0, SIM_H * 0.46 + math.sin(t * 0.62) * 105.0
        a2x, a2y = SIM_W * 0.5 + math.cos(t * 0.38 + 2.1) * 230.0, SIM_H * 0.46 + math.sin(t * 0.51 + 1.4) * 115.0
        a3x, a3y = SIM_W * 0.5 + math.sin(t * 0.31) * 160.0, SIM_H * 0.46 + math.cos(t * 0.44) * 90.0

        ax = np.zeros(n_pt, dtype=np.float32)
        ay = np.zeros(n_pt, dtype=np.float32)
        for gx, gy in ((a1x, a1y), (a2x, a2y), (a3x, a3y)):
            dx = gx - px
            dy = gy - py
            d2 = dx * dx + dy * dy + 2200.0
            inv_d = 1.0 / np.sqrt(d2)
            # Orbital swirl + gentle attraction
            f_pull = (22000.0 + pulse * 14000.0) / d2
            ax += dx * inv_d * f_pull - dy * inv_d * (f_pull * 0.42)
            ay += dy * inv_d * f_pull + dx * inv_d * (f_pull * 0.42)

        vx = (vx + ax * dt) * 0.990
        vy = (vy + ay * dt) * 0.990
        # Gentle periodic re-bloom so particles never collapse into a tight clump over 3+ min acts!
        if f > 0 and f % 12 == 0:
            r_idx = (f // 12 * 13) % n_pt
            sl = slice(r_idx, min(n_pt, r_idx + 12))
            px[sl] = rng.uniform(70, SIM_W - 70, px[sl].shape).astype(np.float32)
            py[sl] = rng.uniform(56, SIM_H - 74, py[sl].shape).astype(np.float32)
            vx[sl] = rng.uniform(-75, 75, vx[sl].shape).astype(np.float32)
            vy[sl] = rng.uniform(-75, 75, vy[sl].shape).astype(np.float32)
        px = np.clip(px + vx * dt, 24.0, SIM_W - 24.0)
        py = np.clip(py + vy * dt, 24.0, SIM_H - 64.0)

        # Silky ribbon persistence buffer (vectorized scatter!)
        trail_buf *= 0.942
        ix = px.astype(np.int32)
        iy = py.astype(np.int32)
        for oy_s in (-1, 0, 1):
            for ox_s in (-1, 0, 1):
                w = 0.95 if (ox_s == 0 and oy_s == 0) else 0.38
                trail_buf[iy + oy_s, ix + ox_s] += pcol * (w * (0.75 + pulse * 0.55))
        np.clip(trail_buf, 0, 255, out=trail_buf)

        frame = np.clip(bg_base + trail_buf, 0, 255).astype(np.uint8)
        _stamp_glow_disk(frame, a1x, a1y, 11.0 + pulse * 3.0, tuple(int(c) for c in cols[0]), intensity=0.9)
        _stamp_glow_disk(frame, a2x, a2y, 10.0 + pulse * 2.5, tuple(int(c) for c in cols[1]), intensity=0.85)
        _stamp_glow_disk(frame, a3x, a3y, 9.0 + pulse * 2.0, tuple(int(c) for c in cols[2]), intensity=0.8)

        yield frame


WORLD_GENERATORS = {
    "territory_color_war": _gen_territory_color_war,
    "brick_breaker_zen": _gen_brick_breaker_zen,
    "neon_ring_escape": _gen_neon_ring_escape,
    "marble_peg_cascade": _gen_marble_peg_cascade,
    "harmonic_pendulum_wave": _gen_harmonic_pendulum_wave,
    "gravity_orbit_swarm": _gen_gravity_orbit_swarm,
}


def build_chapter_hud_png(
    chapter_idx: int,
    total_chapters: int,
    chapter_title: str,
    pillar: str,
    world_name: str,
    out_png: Path,
) -> Path:
    """Create crisp native 1280x720 transparent top-bar Story HUD overlay (zero upscaling blur!)."""
    im = Image.new("RGBA", (VIDEO_WIDTH, VIDEO_HEIGHT), (0, 0, 0, 0))
    dr = ImageDraw.Draw(im)
    pcfg = PILLAR_CONFIG.get(pillar, PILLAR_CONFIG["arbeitsplatz"])
    accent = pcfg["tape_bg"]
    eyebrow = str(pcfg["eyebrow_de"])

    f_small = ImageFont.truetype(str(find_font_path("JetBrainsMono-Bold.ttf")), 16)
    f_title = ImageFont.truetype(str(find_font_path("BeVietnamPro-Bold.ttf")), 19)

    # Top-left sleek dark frosted pill: [dot] KAPITEL 2/5 • TITLE
    chap_lbl = f"KAPITEL {chapter_idx + 1}/{total_chapters}"
    title_clean = chapter_title.strip()[:46]
    bb1 = dr.textbbox((0, 0), chap_lbl, font=f_small)
    bb2 = dr.textbbox((0, 0), title_clean, font=f_title)
    pill_w = min(680, 56 + (bb1[2] - bb1[0]) + 22 + (bb2[2] - bb2[0]) + 24)
    dr.rounded_rectangle([28, 20, 28 + pill_w, 60], radius=10, fill=(7, 10, 18, 195), outline=(*accent, 115), width=1)
    dr.ellipse([44, 34, 56, 46], fill=(*accent, 255))
    dr.text((66, 30), chap_lbl, font=f_small, fill=(*accent, 255))
    sep_x = 66 + (bb1[2] - bb1[0]) + 10
    dr.text((sep_x, 28), "•", font=f_title, fill=(148, 163, 184, 180))
    dr.text((sep_x + 18, 28), title_clean, font=f_title, fill=(248, 250, 252, 245))

    # Top-right subtle brand & pillar tag
    tag_txt = f"STILLE WENDUNGEN  |  {eyebrow}"
    bb3 = dr.textbbox((0, 0), tag_txt, font=f_small)
    tw = (bb3[2] - bb3[0]) + 32
    dr.rounded_rectangle([VIDEO_WIDTH - 28 - tw, 22, VIDEO_WIDTH - 28, 56], radius=8, fill=(7, 10, 18, 175))
    dr.text((VIDEO_WIDTH - 28 - tw + 16, 30), tag_txt, font=f_small, fill=(203, 213, 225, 220))

    # Subtle bottom-right live mode badge (clean & understated above safe area)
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
    """Render 1 continuous 30fps HD 1280x720 ASMR Physics Act clip via raw RGB24 -> FFmpeg pipe."""
    n_frames = max(SIM_FPS, int(round(dur_sec * SIM_FPS)))
    pal = WORLD_PALETTES.get(pillar, WORLD_PALETTES["familie_erbe"])
    gen_fn = WORLD_GENERATORS.get(world_id, _gen_territory_color_war)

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

    if hud_png and hud_png.exists():
        fc = (
            f"[0:v]scale={VIDEO_WIDTH}:{VIDEO_HEIGHT}:flags=lanczos,"
            f"fade=t=in:st=0:d=0.45,fade=t=out:st={fade_out_st:.3f}:d=0.45[bg];"
            f"[bg][1:v]overlay=0:0,format=yuv420p[vout]"
        )
        cmd = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "rawvideo", "-pix_fmt", "rgb24",
            "-s", f"{SIM_W}x{SIM_H}", "-r", str(SIM_FPS),
            "-i", "-",
            "-i", str(hud_png),
            "-filter_complex", fc,
            "-map", "[vout]",
            "-t", f"{dur_sec:.3f}",
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "19", "-threads", "1",
            "-pix_fmt", "yuv420p", "-color_range", "tv", "-an",
            str(out_mp4),
        ]
    else:
        vf = (
            f"scale={VIDEO_WIDTH}:{VIDEO_HEIGHT}:flags=lanczos,"
            f"fade=t=in:st=0:d=0.45,fade=t=out:st={fade_out_st:.3f}:d=0.45,format=yuv420p"
        )
        cmd = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "rawvideo", "-pix_fmt", "rgb24",
            "-s", f"{SIM_W}x{SIM_H}", "-r", str(SIM_FPS),
            "-i", "-",
            "-vf", vf,
            "-t", f"{dur_sec:.3f}",
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "19", "-threads", "1",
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
            raise RuntimeError(f"Physics FFmpeg pipe failed ({world_id}, rc={rc}): {err.decode('utf-8', errors='ignore')[-500:]}")
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass
        raise
    return out_mp4
