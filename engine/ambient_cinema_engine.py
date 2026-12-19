"""Stage 4C — TRUE NATIVE 1080p (1920x1080 @ 30fps) Living Atmospheric European Cinema Engine.

Designed specifically for 35-65 German Audiobook / Hörgeschichten listeners (Stille Wendungen):
  - Zero neon arcade games, zero distracting visuals, zero static AI slideshows!
  - Uses real high-resolution European CC0 photography (Wikimedia Commons / Openverse) or
    warm moody atmospheric backdrops paired with TRUE 30fps C++ OpenCV (`cv2`) living motion:
      1. Silky sub-pixel 30fps cinema camera drift (`cv2.warpAffine` — slow Ken Burns zoom/pan)
      2. Pillar-matched living 30fps weather & light layers:
           - `arbeitsplatz`         -> `rain_glass`      (diagonal evening rain streaks + glass light bokeh)
           - `familie_erbe`         -> `fireplace_ember` (warm hearth light flicker + rising golden embers & dust)
           - `ehe_verrat`           -> `midnight_bokeh`  (drifting warm/cool twilight bokeh + gentle rain drizzle)
           - `nachbarschaft_alltag` -> `autumn_drift`    (soft drifting golden mist / snow motes + warm twilight)
      3. Audio-reactive subtle warm light breathing synced to narrator voice RMS envelope
      4. Razor-sharp native 1920x1080 frosted-glass Story Chapter HUD + crisp German subtitles
"""
from __future__ import annotations

import math
import subprocess
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageEnhance, ImageOps

from config.settings import VIDEO_HEIGHT, VIDEO_WIDTH

W = VIDEO_WIDTH    # 1920
H = VIDEO_HEIGHT   # 1080
SIM_FPS = 30

PILLAR_ATMOSPHERE: dict[str, dict[str, Any]] = {
    "arbeitsplatz": {
        "mode": "rain_glass",
        "name": "Abendregen am Fenster",
        "tint": (12, 22, 38),
        "tint_strength": 0.24,
        "accent": (110, 195, 255),
    },
    "familie_erbe": {
        "mode": "fireplace_ember",
        "name": "Warmes Kaminlicht",
        "tint": (32, 18, 10),
        "tint_strength": 0.22,
        "accent": (255, 196, 92),
    },
    "ehe_verrat": {
        "mode": "midnight_bokeh",
        "name": "Nachtlichter im Regen",
        "tint": (24, 14, 28),
        "tint_strength": 0.25,
        "accent": (255, 138, 168),
    },
    "nachbarschaft_alltag": {
        "mode": "autumn_drift",
        "name": "Abenddämmerung",
        "tint": (14, 24, 22),
        "tint_strength": 0.20,
        "accent": (132, 232, 196),
    },
}


def _prepare_overscan_photo(photo_path: Path, tint: tuple[int, int, int], tint_strength: float) -> np.ndarray:
    """Load real European CC0 photo into 1.12x overscan RGB uint8 canvas with prestige cinema color grading."""
    ow, oh = int(W * 1.12), int(H * 1.12)
    if photo_path.exists():
        im = Image.open(photo_path).convert("RGB")
        im = ImageOps.fit(im, (ow, oh), method=Image.Resampling.LANCZOS, centering=(0.5, 0.45))
        im = ImageEnhance.Contrast(im).enhance(1.08)
        im = ImageEnhance.Color(im).enhance(0.92)  # Refined filmic saturation (never garish!)
        im = ImageEnhance.Brightness(im).enhance(0.84)  # Calm evening luminance so subtitles pop effortlessly
        arr = np.asarray(im, dtype=np.float32)
    else:
        # Moody architectural twilight gradient fallback
        yy = np.linspace(0.0, 1.0, oh, dtype=np.float32)[:, None]
        arr = np.zeros((oh, ow, 3), dtype=np.float32)
        for c in range(3):
            arr[:, :, c] = np.clip(tint[c] * (1.8 - 1.1 * yy) + 12.0, 0, 255)

    # Subtle cohesive evening color wash
    tint_arr = np.array(tint, dtype=np.float32)[None, None, :]
    arr = arr * (1.0 - tint_strength) + tint_arr * tint_strength
    return np.clip(arr, 0, 255).astype(np.uint8)


def _build_vignette_mask_u8() -> np.ndarray:
    """Precompute smooth cinematic edge vignette + bottom subtitle scrim as HxWx3 uint8 for C++ SIMD cv2.multiply."""
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    dx = (xx - W * 0.5) / (W * 0.60)
    dy = (yy - H * 0.46) / (H * 0.62)
    dist = np.clip(np.sqrt(dx * dx + dy * dy), 0.0, 1.4)
    vig = np.clip(1.0 - 0.36 * (np.maximum(0.0, dist - 0.48) ** 1.55), 0.54, 1.0)
    # Extra silky dark gradient on bottom 22% so white/gold German subtitles are 100% effortless to read
    bot = np.clip((yy - H * 0.74) / (H * 0.26), 0.0, 1.0) ** 1.45
    vig *= (1.0 - 0.52 * bot)
    # Subtle top 10% darkening for frosted Chapter HUD
    top = np.clip((H * 0.11 - yy) / (H * 0.11), 0.0, 1.0) ** 1.5
    vig *= (1.0 - 0.28 * top)
    v_u8 = np.clip(vig * 255.0, 0, 255).astype(np.uint8)
    return np.repeat(v_u8[:, :, None], 3, axis=2)


def _gen_ambient_frames(
    photo_path: Path,
    pillar: str,
    n_frames: int,
    seed: int,
    audio_env: np.ndarray,
):
    """Yield native 1920x1080 RGB24 frames with silky 30fps camera drift + living weather particles."""
    rng = np.random.default_rng(seed)
    atm = PILLAR_ATMOSPHERE.get(pillar, PILLAR_ATMOSPHERE["familie_erbe"])
    mode = str(atm["mode"])
    base = _prepare_overscan_photo(photo_path, atm["tint"], float(atm["tint_strength"]))
    oh, ow = base.shape[:2]
    vig_u8 = _build_vignette_mask_u8()

    # Smooth randomized cinema drift direction (alternates zoom-in / zoom-out + gentle horizontal pan)
    zoom_in = (seed % 2 == 0)
    pan_dir = 1.0 if ((seed // 2) % 2 == 0) else -1.0
    max_pan_x = (ow - W) * 0.38
    max_pan_y = (oh - H) * 0.24

    # Initialize living 30fps particle pools
    if mode == "rain_glass":
        n_rain = 150
        rx = rng.uniform(0, W, n_rain).astype(np.float32)
        ry = rng.uniform(0, H, n_rain).astype(np.float32)
        rlen = rng.uniform(22, 54, n_rain).astype(np.float32)
        rspd = rng.uniform(520, 920, n_rain).astype(np.float32)
        ralpha = rng.uniform(0.25, 0.60, n_rain).astype(np.float32)
        # Soft window bokeh lights
        n_bok = 18
        bx = rng.uniform(80, W - 80, n_bok).astype(np.float32)
        by = rng.uniform(110, H - 180, n_bok).astype(np.float32)
        br = rng.uniform(14, 42, n_bok).astype(np.float32)
        bph = rng.uniform(0, 6.28, n_bok).astype(np.float32)
        bcol = [(255, 205, 130) if i % 2 == 0 else (130, 195, 255) for i in range(n_bok)]
    elif mode == "fireplace_ember":
        n_emb = 85
        ex = rng.uniform(0, W, n_emb).astype(np.float32)
        ey = rng.uniform(0, H, n_emb).astype(np.float32)
        espd = rng.uniform(22, 72, n_emb).astype(np.float32)
        er = rng.uniform(2.0, 5.5, n_emb).astype(np.float32)
        eph = rng.uniform(0, 6.28, n_emb).astype(np.float32)
    elif mode == "midnight_bokeh":
        n_bok = 28
        bx = rng.uniform(40, W - 40, n_bok).astype(np.float32)
        by = rng.uniform(80, H - 140, n_bok).astype(np.float32)
        bvx = rng.uniform(-14, 14, n_bok).astype(np.float32)
        bvy = rng.uniform(-10, 10, n_bok).astype(np.float32)
        br = rng.uniform(18, 56, n_bok).astype(np.float32)
        bph = rng.uniform(0, 6.28, n_bok).astype(np.float32)
        bcol = [(255, 190, 120) if i % 3 == 0 else ((255, 128, 162) if i % 3 == 1 else (120, 185, 255)) for i in range(n_bok)]
        n_rain = 75
        rx = rng.uniform(0, W, n_rain).astype(np.float32)
        ry = rng.uniform(0, H, n_rain).astype(np.float32)
        rlen = rng.uniform(18, 38, n_rain).astype(np.float32)
        rspd = rng.uniform(420, 700, n_rain).astype(np.float32)
    else:  # autumn_drift
        n_mote = 95
        mx = rng.uniform(0, W, n_mote).astype(np.float32)
        my = rng.uniform(0, H, n_mote).astype(np.float32)
        mvx = rng.uniform(16, 48, n_mote).astype(np.float32)
        mvy = rng.uniform(18, 52, n_mote).astype(np.float32)
        mr = rng.uniform(2.2, 6.0, n_mote).astype(np.float32)
        mph = rng.uniform(0, 6.28, n_mote).astype(np.float32)

    dt = 1.0 / SIM_FPS
    # Quarter-res glow buffer for soft cinematic bokeh/ember bloom (blazing fast ~0.4ms!)
    gw, gh = W // 4, H // 4

    for fi in range(n_frames):
        t = fi * dt
        frac = fi / max(1, n_frames - 1)
        # Smooth sinusoidal ease-in-out camera motion (zero abrupt start/stop!)
        ease = 0.5 - 0.5 * math.cos(math.pi * frac)
        scale = (1.00 + 0.08 * ease) if zoom_in else (1.08 - 0.08 * ease)
        cx_src = ow * 0.5 + pan_dir * (ease - 0.5) * max_pan_x
        cy_src = oh * 0.5 + math.sin(t * 0.14) * max_pan_y * 0.35

        # Sub-pixel affine crop from overscan photo -> native 1920x1080
        tx = W * 0.5 - cx_src * scale
        ty = H * 0.5 - cy_src * scale
        M = np.array([[scale, 0.0, tx], [0.0, scale, ty]], dtype=np.float32)
        frame = cv2.warpAffine(base, M, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT101)

        # Apply smooth vignette + subtle voice-synced warmth breathing via blazing-fast C++ SIMD cv2.multiply!
        pulse = float(audio_env[fi]) if fi < len(audio_env) else 0.3
        breath = 1.0 + 0.025 * pulse + (0.025 * math.sin(t * 4.2) if mode == "fireplace_ember" else 0.0)
        frame = cv2.multiply(frame, vig_u8, scale=breath / 255.0)

        glow = np.zeros((gh, gw, 3), dtype=np.uint8)

        if mode == "rain_glass":
            ry = (ry + rspd * dt) % H
            rx = (rx - rspd * 0.16 * dt) % W
            for i in range(n_rain):
                x0, y0 = int(rx[i]), int(ry[i])
                x1, y1 = int(rx[i] - rlen[i] * 0.16), int(ry[i] + rlen[i])
                c = int(175 * ralpha[i])
                cv2.line(frame, (x0, y0), (x1, y1), (c, c + 12, min(255, c + 28)), 1, cv2.LINE_AA)
            for i in range(n_bok):
                shimmer = 0.45 + 0.35 * math.sin(t * 1.1 + bph[i])
                col = tuple(int(v * shimmer * 0.55) for v in bcol[i])
                cv2.circle(glow, (int(bx[i]) // 4, int(by[i]) // 4), max(2, int(br[i]) // 4), col, -1, cv2.LINE_AA)

        elif mode == "fireplace_ember":
            ey = (ey - espd * dt) % H
            ex = (ex + np.sin(t * 1.5 + eph) * 22.0 * dt) % W
            for i in range(n_emb):
                fl = 0.55 + 0.45 * math.sin(t * 3.8 + eph[i])
                ix, iy = int(ex[i]), int(ey[i])
                rad = max(1, int(er[i] * (0.7 + 0.3 * fl)))
                col = (min(255, int(255 * fl)), int(185 * fl), int(75 * fl))
                cv2.circle(frame, (ix, iy), rad, col, -1, cv2.LINE_AA)
                cv2.circle(glow, (ix // 4, iy // 4), max(1, rad), col, -1, cv2.LINE_AA)
            # Warm bottom-right hearth glow
            cv2.circle(glow, (int(gw * 0.78), int(gh * 0.88)), int(gh * 0.28), (48, 22, 6), -1, cv2.LINE_AA)

        elif mode == "midnight_bokeh":
            bx = (bx + bvx * dt) % W
            by = (by + bvy * dt) % H
            for i in range(n_bok):
                shimmer = 0.45 + 0.35 * math.sin(t * 0.9 + bph[i])
                col = tuple(int(v * shimmer * 0.62) for v in bcol[i])
                cv2.circle(glow, (int(bx[i]) // 4, int(by[i]) // 4), max(3, int(br[i]) // 4), col, -1, cv2.LINE_AA)
            ry = (ry + rspd * dt) % H
            rx = (rx - rspd * 0.14 * dt) % W
            for i in range(n_rain):
                x0, y0 = int(rx[i]), int(ry[i])
                x1, y1 = int(rx[i] - rlen[i] * 0.14), int(ry[i] + rlen[i])
                cv2.line(frame, (x0, y0), (x1, y1), (95, 102, 125), 1, cv2.LINE_AA)

        else:  # autumn_drift
            my = (my + mvy * dt) % H
            mx = (mx + (mvx + np.sin(t * 1.2 + mph) * 18.0) * dt) % W
            for i in range(n_mote):
                fl = 0.45 + 0.40 * math.sin(t * 1.8 + mph[i])
                ix, iy = int(mx[i]), int(my[i])
                rad = max(1, int(mr[i] * 0.65))
                col = (int(225 * fl), int(218 * fl), int(185 * fl))
                cv2.circle(frame, (ix, iy), rad, col, -1, cv2.LINE_AA)
                cv2.circle(glow, (ix // 4, iy // 4), max(1, rad), (int(140 * fl), int(130 * fl), int(95 * fl)), -1, cv2.LINE_AA)

        # Blend soft quarter-res atmospheric bloom
        blurred = cv2.GaussianBlur(glow, (0, 0), sigmaX=7.0, sigmaY=7.0)
        up = cv2.resize(blurred, (W, H), interpolation=cv2.INTER_LINEAR)
        yield cv2.add(frame, up)


def render_ambient_act_clip(
    photo_path: Path,
    pillar: str,
    dur_sec: float,
    seed: int,
    out_mp4: Path,
    audio_env: list[float] | None = None,
    hud_png: Path | None = None,
) -> Path:
    """Render 1 continuous TRUE NATIVE 1920x1080 @ 30fps Living Atmospheric Cinema Act via FFmpeg pipe."""
    cv2.setNumThreads(1)
    n_frames = max(SIM_FPS, int(round(dur_sec * SIM_FPS)))

    if audio_env and len(audio_env) >= 2:
        env_arr = np.interp(
            np.linspace(0, len(audio_env) - 1, n_frames),
            np.arange(len(audio_env)),
            np.asarray(audio_env, dtype=np.float32),
        )
    else:
        env_arr = np.full(n_frames, 0.30, dtype=np.float32)

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    fade_out_st = max(0.2, dur_sec - 0.55)

    if hud_png and hud_png.exists():
        fc = (
            f"[0:v]fade=t=in:st=0:d=0.55,fade=t=out:st={fade_out_st:.3f}:d=0.55[bg];"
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
        vf = f"fade=t=in:st=0:d=0.55,fade=t=out:st={fade_out_st:.3f}:d=0.55,format=yuv420p"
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
        for frame in _gen_ambient_frames(photo_path, pillar, n_frames, seed, env_arr):
            proc.stdin.write(frame.tobytes())
        proc.stdin.close()
        err = proc.stderr.read() if proc.stderr else b""
        rc = proc.wait()
        if rc != 0:
            raise RuntimeError(f"1080p Ambient FFmpeg pipe failed ({pillar}, rc={rc}): {err.decode('utf-8', errors='ignore')[-500:]}")
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass
        raise
    return out_mp4
