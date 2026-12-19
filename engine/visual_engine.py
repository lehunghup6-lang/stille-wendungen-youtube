"""Stage 4A — Hybrid 16:9 Visual Engine (Cloudflare Flux-1-Schnell + Aesthetic CC0 Real Photos + Code Particles + Chapter Cards).

Designed specifically to sustain 4 Long Videos/day on $0 Free Tier:
  - Up to 5 key story scenes + 1 Thumbnail via Cloudflare Workers AI `@cf/black-forest-labs/flux-1-schnell`
    (~173 neurons/image -> ~1,038 neurons/video -> ~4,152 / 10,000 daily free neurons for 4 Long/day!).
  - Remaining story scenes fetched as crisp commercial CC0/CC-BY real European photography via
    Openverse / Wikimedia Commons with strict NumPy aesthetic & brand-safety filtering (0 neurons!).
  - Automatic fallback to Pollinations.ai (0 API key) + tasteful color-graded synthetic backdrop so
    no pipeline run ever fails.
  - Pre-renders ultra-fast 8-second looping procedural atmosphere overlays (rain / dust / bokeh / snow)
    and luxury German Chapter Cards (Kapitel 1..5).
"""
from __future__ import annotations

import base64
import io
import json
import math
import os
import re
import subprocess
import time
import urllib.parse
from pathlib import Path
from typing import Any

import numpy as np
import requests
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

from config.settings import (
    MAX_FLUX_SCENES_PER_VIDEO,
    PILLAR_CONFIG,
    STATE_DIR,
    VIDEO_FPS,
    VIDEO_HEIGHT,
    VIDEO_WIDTH,
    VISUAL_MODE,
    find_font_path,
)
from engine.physics_asmr_engine import PHYSICS_WORLDS, build_chapter_hud_png

USER_AGENT = "StilleWendungenVisualEngine/1.0 (https://github.com/lehunghup6-lang)"
FLUX_MODEL = "@cf/black-forest-labs/flux-1-schnell"
_CF_DISABLED_FOR_RUN = False

BAD_IMAGE_TOKENS = (
    ".svg", "logo", "icon", "map_", "diagram", "chart", "coat_of_arms", "flag_of_",
    "nazi", "swastika", "hitler", "corpse", "blood", "weapon", "nsfw", "nude",
    "cartoon", "meme", "screenshot", "qr_code", "barcode", "newspaper_scan",
    "ipod", "iphone", "brand", "flatlay", "packaging", "magazine", "advert",
    "sepia", "historic", "archive", "vintage", "monochrome", "black_and_white",
    "postcard", "engraving", "lithograph", "189", "190", "191", "192", "193", "194",
)

PILLAR_REAL_PHOTO_QUERIES: dict[str, list[str]] = {
    "arbeitsplatz": [
        "Frankfurt skyline night",
        "modern office interior",
        "conference room table",
        "office desk laptop",
        "glass office building",
        "Munich business district",
        "corporate hallway glass",
        "rainy city street evening",
    ],
    "familie_erbe": [
        "historic German villa",
        "classic living room lamp",
        "wooden library desk",
        "German old town dusk",
        "vintage dining room",
        "autumn park Germany",
        "fountain pen documents",
        "Zurich architecture evening",
    ],
    "ehe_verrat": [
        "European cafe window rain",
        "Hamburg canal night",
        "apartment balcony twilight",
        "coffee cup window rain",
        "train station evening Europe",
        "autumn bench mist",
        "Vienna street night",
        "quiet kitchen morning light",
    ],
    "nachbarschaft_alltag": [
        "German residential street",
        "European courtyard garden",
        "cozy bakery street Germany",
        "Vienna historic alley",
        "suburban garden gate",
        "European bookstore window",
        "first class train interior",
        "restaurant evening warm light",
    ],
}


def get_cf_credentials() -> tuple[str, str]:
    acct = (os.environ.get("CF_ACCOUNT_ID") or os.environ.get("CLOUDFLARE_ACCOUNT_ID") or "").strip()
    tok = (os.environ.get("CF_API_TOKEN") or os.environ.get("CLOUDFLARE_API_TOKEN") or "").strip()
    if acct and tok:
        return acct, tok
    for p in (
        STATE_DIR / "cloudflare.local.json",
        Path.home() / ".gemini" / "config" / "cloudflare" / "credentials.json",
    ):
        if p.exists():
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
                a = str(d.get("account_id") or d.get("CF_ACCOUNT_ID") or "").strip()
                t = str(d.get("api_token") or d.get("CF_API_TOKEN") or "").strip()
                if a and t:
                    return a, t
            except Exception:
                continue
    return "", ""


def _fit_16x9_cinematic(im: Image.Image, target_w: int = VIDEO_WIDTH, target_h: int = VIDEO_HEIGHT) -> Image.Image:
    im = ImageOps.fit(im.convert("RGB"), (target_w, target_h), method=Image.Resampling.LANCZOS, centering=(0.5, 0.45))
    # Subtle unified cinematic polish (slight contrast + rich shadow depth)
    im = ImageEnhance.Contrast(im).enhance(1.06)
    im = ImageEnhance.Color(im).enhance(1.04)
    # Soft vignette so bottom subtitles & chapter overlays always pop cleanly
    yy, xx = np.mgrid[0:target_h, 0:target_w].astype(np.float32)
    rx = target_w * 0.58
    ry = target_h * 0.62
    dist = np.clip(np.sqrt(((xx - target_w / 2.0) / rx) ** 2 + ((yy - target_h / 2.0) / ry) ** 2), 0.0, 1.35)
    vig = np.clip(1.0 - 0.34 * (np.maximum(0.0, dist - 0.55) ** 1.5), 0.58, 1.0)
    # Extra smooth dark gradient on bottom 22% for effortless subtitle legibility
    bot_frac = np.clip((yy - target_h * 0.72) / (target_h * 0.28), 0.0, 1.0) ** 1.5
    vig *= (1.0 - 0.48 * bot_frac)
    arr = np.asarray(im, dtype=np.float32) * vig[:, :, None]
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))


def _is_aesthetic_photo(im: Image.Image, url: str) -> bool:
    low = (url or "").lower()
    if any(tok in low for tok in BAD_IMAGE_TOKENS):
        return False
    w, h = im.size
    if w < 640 or h < 360:
        return False
    ar = w / max(1, h)
    if ar < 1.05 or ar > 2.45:
        return False
    arr = np.asarray(im.resize((128, 72)).convert("RGB"), dtype=np.float32) / 255.0
    lum = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
    mean_l, std_l = float(lum.mean()), float(lum.std())
    if mean_l < 0.11 or mean_l > 0.88 or std_l < 0.075:
        return False
    sat = (arr.max(axis=2) - arr.min(axis=2)).mean()
    # Reject monochrome & old sepia archive scans (sepia has low R-G/G-B color spread vs blue channel)
    rg_diff = np.abs(arr[:, :, 0] - arr[:, :, 1]).mean()
    gb_diff = np.abs(arr[:, :, 1] - arr[:, :, 2]).mean()
    if float(sat) < 0.085 or (float(rg_diff) < 0.03 and float(gb_diff) < 0.06):
        return False
    return True


def generate_cloudflare_flux(prompt: str, out_jpg: Path, *, steps: int = 4, timeout: int = 40) -> bool:
    """Generate 1 image via Cloudflare Workers AI Flux-1-Schnell (~173 neurons)."""
    global _CF_DISABLED_FOR_RUN
    if _CF_DISABLED_FOR_RUN:
        return False
    acct, tok = get_cf_credentials()
    if not acct or not tok:
        return False

    url = f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/run/{FLUX_MODEL}"
    try:
        resp = requests.post(
            url,
            headers={
                "Authorization": f"Bearer {tok}",
                "Content-Type": "application/json",
                "User-Agent": USER_AGENT,
            },
            json={"prompt": prompt[:950], "steps": max(2, min(6, int(steps)))},
            timeout=timeout,
        )
        if resp.status_code in (401, 403, 429):
            _CF_DISABLED_FOR_RUN = True
            print(f"  [Visual] Cloudflare AI paused (HTTP {resp.status_code}); switching to CC0/Pollinations fallback.", flush=True)
            return False
        if resp.status_code != 200:
            return False
        ct = (resp.headers.get("Content-Type") or "").lower()
        img_bytes: bytes | None = None
        if "json" in ct:
            b64 = ((resp.json().get("result") or {}).get("image"))
            if b64:
                img_bytes = base64.b64decode(b64)
        elif ct.startswith("image/") or len(resp.content) > 20_000:
            img_bytes = resp.content
        if not img_bytes or len(img_bytes) < 18_000:
            return False
        im = Image.open(io.BytesIO(img_bytes)).convert("RGB")
        if min(im.width, im.height) < 512:
            return False
        # Trim 4% outer margin so illustration/comic styles NEVER leave white paper borders on edges
        mx, my = max(8, int(im.width * 0.04)), max(8, int(im.height * 0.04))
        im = im.crop((mx, my, im.width - mx, im.height - my))
        im = _fit_16x9_cinematic(im)
        out_jpg.parent.mkdir(parents=True, exist_ok=True)
        im.save(str(out_jpg), "JPEG", quality=92, optimize=True)
        return True
    except Exception as exc:
        print(f"  [Visual] Flux error: {exc}", flush=True)
        return False


def fetch_openverse_cc0_photo(query: str, out_jpg: Path, used_urls: set[str], timeout: int = 16) -> str | None:
    """Fetch 1 high-res commercial-safe (CC0/PDM/CC-BY) real European photo via Openverse (0 neurons!)."""
    try:
        resp = requests.get(
            "https://api.openverse.org/v1/images/",
            params={
                "q": query,
                "license_type": "commercial",
                "aspect_ratio": "wide",
                "page_size": 12,
            },
            headers={"User-Agent": USER_AGENT},
            timeout=timeout,
        )
        if resp.status_code != 200:
            return None
        for item in (resp.json().get("results") or []):
            u = str(item.get("url") or "").strip()
            if not u or u in used_urls:
                continue
            if any(tok in u.lower() for tok in BAD_IMAGE_TOKENS):
                continue
            try:
                ir = requests.get(u, headers={"User-Agent": USER_AGENT}, timeout=12)
                if ir.status_code != 200 or len(ir.content) < 25_000:
                    continue
                im = Image.open(io.BytesIO(ir.content)).convert("RGB")
                if not _is_aesthetic_photo(im, u):
                    continue
                im = _fit_16x9_cinematic(im)
                out_jpg.parent.mkdir(parents=True, exist_ok=True)
                im.save(str(out_jpg), "JPEG", quality=92, optimize=True)
                used_urls.add(u)
                return u
            except Exception:
                continue
    except Exception:
        return None
    return None


def fetch_wikimedia_cc0_photo(query: str, out_jpg: Path, used_urls: set[str], timeout: int = 16) -> str | None:
    """Fetch 1 crisp 1280px+ commercial-safe European photograph via Wikimedia Commons API (0 key, 0 neurons!)."""
    try:
        resp = requests.get(
            "https://commons.wikimedia.org/w/api.php",
            params={
                "action": "query",
                "generator": "search",
                "gsrsearch": f"{query} filetype:bitmap",
                "gsrnamespace": "6",
                "gsrlimit": "12",
                "prop": "imageinfo",
                "iiprop": "url|size|mime",
                "iiurlwidth": "1280",
                "format": "json",
            },
            headers={"User-Agent": USER_AGENT},
            timeout=timeout,
        )
        if resp.status_code != 200:
            return None
        pages = ((resp.json().get("query") or {}).get("pages") or {}).values()
        for page in pages:
            ii = (page.get("imageinfo") or [{}])[0]
            mime = str(ii.get("mime") or "").lower()
            if mime not in ("image/jpeg", "image/png", "image/webp"):
                continue
            u = str(ii.get("thumburl") or ii.get("url") or "").strip()
            if not u or u in used_urls or any(tok in u.lower() for tok in BAD_IMAGE_TOKENS):
                continue
            try:
                ir = requests.get(u, headers={"User-Agent": USER_AGENT}, timeout=12)
                if ir.status_code != 200 or len(ir.content) < 25_000:
                    continue
                im = Image.open(io.BytesIO(ir.content)).convert("RGB")
                if not _is_aesthetic_photo(im, u):
                    continue
                im = _fit_16x9_cinematic(im)
                out_jpg.parent.mkdir(parents=True, exist_ok=True)
                im.save(str(out_jpg), "JPEG", quality=92, optimize=True)
                used_urls.add(u)
                return u
            except Exception:
                continue
    except Exception:
        return None
    return None


def fetch_pollinations_fallback(prompt: str, out_jpg: Path, seed: int = 42, timeout: int = 45) -> bool:
    """Zero-API-key fallback via Pollinations.ai Flux endpoint (crops bottom 9% cleanly to strip any badge)."""
    enc = urllib.parse.quote(prompt[:420], safe="")
    url = f"https://image.pollinations.ai/prompt/{enc}?width=1280&height=780&seed={seed}&nologo=true&model=flux"
    for attempt in range(2):
        try:
            if attempt > 0:
                time.sleep(3.0)
            resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=timeout)
            if resp.status_code == 200 and len(resp.content) > 25_000:
                im = Image.open(io.BytesIO(resp.content)).convert("RGB")
                if min(im.width, im.height) >= 480:
                    # Crop bottom 9% strictly so zero bottom-right watermark ever appears!
                    im = im.crop((0, 0, im.width, int(im.height * 0.91)))
                    im = _fit_16x9_cinematic(im)
                    out_jpg.parent.mkdir(parents=True, exist_ok=True)
                    im.save(str(out_jpg), "JPEG", quality=92, optimize=True)
                    time.sleep(2.2)  # Polite pacing
                    return True
        except Exception:
            continue
    return False


def _render_procedural_mood_backdrop(out_jpg: Path, tint: tuple[int, int, int], seed: int) -> None:
    """Guaranteed last-resort atmospheric gradient + soft light bokeh backdrop (never crashes CI)."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:VIDEO_HEIGHT, 0:VIDEO_WIDTH].astype(np.float32)
    cx = VIDEO_WIDTH * (0.35 + 0.3 * rng.random())
    cy = VIDEO_HEIGHT * (0.35 + 0.25 * rng.random())
    d = np.clip(np.sqrt(((xx - cx) / 760.0) ** 2 + ((yy - cy) / 480.0) ** 2), 0.0, 1.0)
    arr = np.zeros((VIDEO_HEIGHT, VIDEO_WIDTH, 3), dtype=np.float32)
    for c in range(3):
        arr[:, :, c] = (tint[c] * 3.4 + 24) * (1.0 - d) + tint[c] * 0.8 * d
    im = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
    dr = ImageDraw.Draw(im, "RGBA")
    for _ in range(18):
        bx, by = int(rng.integers(40, VIDEO_WIDTH - 40)), int(rng.integers(40, VIDEO_HEIGHT - 40))
        br = int(rng.integers(25, 110))
        dr.ellipse([bx - br, by - br, bx + br, by + br], fill=(245, 200, 120, int(rng.integers(10, 28))))
    im = im.filter(ImageFilter.GaussianBlur(radius=18))
    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    im.save(str(out_jpg), "JPEG", quality=90)


def build_chapter_card(
    chapter_num: int,
    chapter_title: str,
    pillar: str,
    out_png: Path,
) -> Path:
    """Render an ultra-clean prestige European Chapter Card (1280x720 PNG) for Pattern Interrupts."""
    pcfg = PILLAR_CONFIG.get(pillar, PILLAR_CONFIG["arbeitsplatz"])
    tint = pcfg["tint"]
    accent = pcfg["tape_bg"]

    sc = VIDEO_HEIGHT / 720.0
    yy, xx = np.mgrid[0:VIDEO_HEIGHT, 0:VIDEO_WIDTH].astype(np.float32)
    d = np.clip(np.sqrt(((xx - VIDEO_WIDTH / 2.0) / (740.0 * sc)) ** 2 + ((yy - VIDEO_HEIGHT / 2.0) / (460.0 * sc)) ** 2), 0.0, 1.0)
    arr = np.zeros((VIDEO_HEIGHT, VIDEO_WIDTH, 3), dtype=np.uint8)
    for c in range(3):
        arr[:, :, c] = np.clip((tint[c] * 2.5 + 14) * (1.0 - d) + max(4, tint[c] // 2) * d, 0, 255).astype(np.uint8)
    im = Image.fromarray(arr)
    dr = ImageDraw.Draw(im)

    # Subtle decorative top & bottom rule lines scaled for 1080p/720p
    cx = VIDEO_WIDTH // 2
    rw = int(round(64 * sc))
    dr.rectangle([cx - rw, int(round(244 * sc)), cx + rw, int(round(249 * sc))], fill=accent)
    dr.rectangle([cx - rw, int(round(488 * sc)), cx + rw, int(round(491 * sc))], fill=(120, 130, 150))

    f_kap = ImageFont.truetype(str(find_font_path("JetBrainsMono-Bold.ttf")), int(round(28 * sc)))
    f_title = ImageFont.truetype(str(find_font_path("BarlowCondensed-ExtraBold.ttf")), int(round(64 * sc)))

    kap_txt = f"KAPITEL {chapter_num:02d}"
    kb = dr.textbbox((0, 0), kap_txt, font=f_kap)
    dr.text((cx - (kb[2] - kb[0]) // 2, int(round(272 * sc))), kap_txt, font=f_kap, fill=accent)

    # Auto-fit chapter title cleanly
    title_clean = re.sub(r"\s+", " ", chapter_title).strip().upper()
    sz = int(round(64 * sc))
    min_sz = int(round(34 * sc))
    max_tw = int(round(1040 * sc))
    while sz >= min_sz:
        f_try = ImageFont.truetype(str(find_font_path("BarlowCondensed-ExtraBold.ttf")), sz)
        tb = dr.textbbox((0, 0), title_clean, font=f_try)
        if (tb[2] - tb[0]) <= max_tw:
            f_title = f_try
            break
        sz -= 4
    tb = dr.textbbox((0, 0), title_clean, font=f_title)
    tx = cx - (tb[2] - tb[0]) // 2
    ty = int(round(342 * sc))
    dr.text((tx + 3, ty + 5), title_clean, font=f_title, fill=(0, 0, 0))
    dr.text((tx, ty), title_clean, font=f_title, fill=(252, 248, 240))

    out_png.parent.mkdir(parents=True, exist_ok=True)
    im.save(str(out_png), optimize=True)
    return out_png


def build_particle_overlay_loop(particle_type: str, out_mp4: Path, duration_sec: float = 8.0) -> Path:
    """Pre-render a seamless 8-second dark-screen particle loop (rain/dust/bokeh/snow) in ~2s via NumPy+FFmpeg!

    Screen-blended over video scenes by FFmpeg (`-stream_loop -1`) -> living cinema atmosphere at 0 overhead!
    """
    n_frames = int(round(duration_sec * VIDEO_FPS))
    rng = np.random.default_rng(101 + sum(ord(c) for c in particle_type))

    # Render at half-res (640x360) for lightning speed (~1.5s) then smoothly upscale in FFmpeg
    pw, ph = VIDEO_WIDTH // 2, VIDEO_HEIGHT // 2
    n_p = 70 if particle_type == "rain" else (48 if particle_type == "snow" else 36)
    xs = rng.uniform(0, pw, n_p)
    ys = rng.uniform(0, ph, n_p)
    if particle_type == "rain":
        vx = np.full(n_p, -1.8)
        vy = rng.uniform(10.0, 15.0, n_p)
        rads = rng.uniform(1.0, 1.6, n_p)
    elif particle_type == "snow":
        vx = rng.uniform(-0.6, 0.6, n_p)
        vy = rng.uniform(1.2, 2.6, n_p)
        rads = rng.uniform(1.4, 3.0, n_p)
    elif particle_type == "bokeh":
        vx = rng.uniform(-0.45, 0.45, n_p)
        vy = rng.uniform(-0.85, -0.35, n_p)
        rads = rng.uniform(5.0, 14.0, n_p)
    else:  # dust
        vx = rng.uniform(-0.35, 0.55, n_p)
        vy = rng.uniform(-0.45, 0.25, n_p)
        rads = rng.uniform(1.3, 2.8, n_p)

    # Snap velocities to integer tile multiples over duration so loop seam is invisible!
    vx_loop = np.round(vx * n_frames / pw) * (pw / n_frames)
    vy_loop = np.round(vy * n_frames / ph) * (ph / n_frames)
    for i in range(n_p):
        if abs(vy_loop[i]) < 0.05 and particle_type in ("rain", "snow"):
            vy_loop[i] = ph / n_frames * (2 if particle_type == "rain" else 1)

    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{pw}x{ph}", "-r", str(VIDEO_FPS),
        "-i", "-",
        "-vf", f"scale={VIDEO_WIDTH}:{VIDEO_HEIGHT}:flags=bilinear",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "24", "-pix_fmt", "yuv420p",
        str(out_mp4),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    assert proc.stdin is not None

    for f in range(n_frames):
        im = Image.new("RGB", (pw, ph), (0, 0, 0))
        dr = ImageDraw.Draw(im)
        for i in range(n_p):
            x = (xs[i] + vx_loop[i] * f) % pw
            y = (ys[i] + vy_loop[i] * f) % ph
            r = rads[i]
            if particle_type == "rain":
                dr.line([(x, y), (x - 3, y + 14)], fill=(125, 148, 175), width=1)
            elif particle_type == "bokeh":
                col = (95, 76, 46) if (i % 2 == 0) else (48, 72, 95)
                dr.ellipse([x - r, y - r, x + r, y + r], fill=col)
            elif particle_type == "snow":
                dr.ellipse([x - r, y - r, x + r, y + r], fill=(145, 155, 170))
            else:
                alpha_v = int(68 + 42 * math.sin(2 * math.pi * f / n_frames + i))
                dr.ellipse([x - r, y - r, x + r, y + r], fill=(alpha_v, int(alpha_v * 0.85), int(alpha_v * 0.55)))
        if particle_type == "bokeh":
            im = im.filter(ImageFilter.GaussianBlur(radius=4))
        proc.stdin.write(im.tobytes())

    proc.stdin.close()
    proc.wait()
    return out_mp4


def prepare_all_visuals(script: dict[str, Any], timeline: dict[str, Any], job_dir: Path) -> dict[str, Any]:
    """Build hybrid scene illustrations (Flux key scenes + CC0 European photos), Chapter Cards & particle loop."""
    vis_dir = job_dir / "visuals"
    vis_dir.mkdir(parents=True, exist_ok=True)

    pillar = script["pillar"]
    pcfg = PILLAR_CONFIG.get(pillar, PILLAR_CONFIG["arbeitsplatz"])
    art_suffix = (script.get("art_style") or {}).get("prompt_suffix", "")
    char_bible = script.get("character_bible_en", "")
    scenes = script.get("scenes") or []
    ep_idx = int(script.get("episode_index", 0))

    # ZERO-SLIDESHOW LIVING MOTION MODE (Default): Native 1080p 30fps OpenCV HDR-Bloom Physics Worlds + Story HUD!
    # ==========================================================================
    # MODE 0 (DEFAULT): Multi-Scene Pexels 1080p Real Video + Story HUD!
    # Downloads 10-13 real-life 1080p landscape Pexels MP4 clips matching EVERY
    # story scene (`scenes[0..N]`), with automatic CC0 ambient fallback per scene!
    # Spends ONLY 1 Cloudflare Flux image per video (~173 neurons) on Thumbnail!
    # ==========================================================================
    if VISUAL_MODE == "pexels_cinema_hud":
        from engine.pexels_cinema_engine import (
            _load_history,
            _save_history,
            extract_scene_query,
            fetch_pexels_video_for_scene,
            get_pexels_api_key,
        )

        if get_pexels_api_key():
            chapters = timeline.get("chapters") or []
            total_ch = max(1, len(chapters))
            chapter_huds: dict[str, str] = {}
            chapter_cards: dict[int, str] = {}
            for ch in chapters:
                cidx = int(ch["chapter_idx"])
                hud_p = vis_dir / f"hud_ch_{cidx + 1:02d}.png"
                build_chapter_hud_png(
                    cidx,
                    total_ch,
                    str(ch.get("title_de", f"Kapitel {cidx + 1}")),
                    pillar,
                    "Pexels Cinema",
                    hud_p,
                    is_light_world=False,
                )
                chapter_huds[str(cidx)] = str(hud_p)
                if cidx > 0:
                    cp = vis_dir / f"chapter_{cidx + 1:02d}.png"
                    build_chapter_card(cidx + 1, str(ch["title_de"]), pillar, cp)
                    chapter_cards[cidx] = str(cp)

            history_ids = _load_history()
            used_in_ep: set[int] = set()
            pexels_scenes: dict[str, dict[str, Any]] = {}
            pexels_ok = 0
            print(f"  [Visual] Fetching {len(scenes)} story-matched 1080p Pexels real video clips...", flush=True)
            for sc in scenes:
                s_idx = int(sc["scene_idx"])
                q = extract_scene_query(str(sc.get("prompt_en") or ""), pillar, s_idx)
                raw_mp4 = vis_dir / f"pexels_scene_{s_idx:02d}.mp4"
                vid = fetch_pexels_video_for_scene(
                    q,
                    pillar,
                    s_idx,
                    raw_mp4,
                    used_in_ep=used_in_ep,
                    history_ids=history_ids,
                )
                if vid and raw_mp4.exists():
                    pexels_scenes[str(s_idx)] = {"scene_idx": s_idx, "pexels_id": vid, "query": q, "path": str(raw_mp4)}
                    pexels_ok += 1
            if pexels_ok > 0:
                _save_history(history_ids)

            # Build 1 crisp Flux hero image strictly for Editorial v7.2 Thumbnail (~173 neurons total!)
            thumb_raw = vis_dir / "thumbnail_raw.jpg"
            thumb_prompt = (
                f"{script.get('thumbnail_prompt_en', (scenes[0].get('prompt_en', '') if scenes else ''))}, "
                "single dramatic close-up portrait of one protagonist positioned strictly on the right third of a wide 16:9 frame, "
                "dark moody out-of-focus atmospheric background filling the entire left half, "
                "full-bleed edge-to-edge European prestige cinema photography, high-contrast warm and cool rim lighting, "
                "strictly NO split screen, NO second face, NO white border, NO frame, NO comic panel, strictly zero text, no letters, no watermark"
            )
            flux_used = 0
            thumb_src = "cloudflare_flux"
            if generate_cloudflare_flux(thumb_prompt, thumb_raw, steps=4):
                flux_used = 1
            elif fetch_pollinations_fallback(thumb_prompt, thumb_raw, seed=900 + ep_idx):
                thumb_src = "pollinations_flux"
            else:
                _render_procedural_mood_backdrop(thumb_raw, pcfg["tint"], seed=900 + ep_idx)
                thumb_src = "procedural_backdrop"

            manifest = {
                "visual_mode": "pexels_cinema_hud",
                "pexels_scenes": pexels_scenes,
                "chapter_huds": chapter_huds,
                "chapter_cards": chapter_cards,
                "flux_images_used": flux_used,
                "pexels_clips_used": pexels_ok,
                "estimated_cf_neurons": flux_used * 173,
                "thumbnail_raw": str(thumb_raw),
                "thumbnail_raw_source": thumb_src,
                "scenes": {},
            }
            (vis_dir / "visuals_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
            print(
                f"  [Visual] Ready (1080p Multi-Scene Pexels Real Video + Story HUD)! Pexels Clips={pexels_ok}/{len(scenes)} | "
                f"Flux={flux_used} (~{flux_used * 173} neurons, Thumbnail-only!).",
                flush=True,
            )
            return manifest
        print("  [Visual] PEXELS_API_KEY not found; falling back gracefully to ambient_cinema_hud.", flush=True)

    # ==========================================================================
    # MODE A (FALLBACK): 1080p 30fps Living Atmospheric European Cinema + Story HUD!
    # Uses 5 real European CC0 photographs (Wikimedia/Openverse, 0 Flux neurons)
    # animated with real-time 30fps camera drift + pillar weather (rain/hearth/bokeh).
    # Spends ONLY 1 Cloudflare Flux image per video (~173 neurons) strictly on Thumbnail!
    # ==========================================================================
    if VISUAL_MODE == "ambient_cinema_hud":
        chapters = timeline.get("chapters") or []
        total_ch = max(1, len(chapters))
        real_queries = PILLAR_REAL_PHOTO_QUERIES.get(pillar, PILLAR_REAL_PHOTO_QUERIES["familie_erbe"])
        used_cc0_urls: set[str] = set()
        chapter_photos: dict[str, str] = {}
        chapter_huds: dict[str, str] = {}
        chapter_cards: dict[int, str] = {}
        cc0_used = 0

        for ch in chapters:
            cidx = int(ch["chapter_idx"])
            photo_p = vis_dir / f"ambient_ch_{cidx + 1:02d}.jpg"
            src_url = ""
            for tries in range(3):
                q = real_queries[(ep_idx * 3 + cidx + tries * 2) % len(real_queries)]
                src_url = fetch_wikimedia_cc0_photo(q, photo_p, used_cc0_urls) or fetch_openverse_cc0_photo(q, photo_p, used_cc0_urls)
                if src_url and photo_p.exists():
                    cc0_used += 1
                    break
            if not photo_p.exists():
                _render_procedural_mood_backdrop(photo_p, pcfg["tint"], seed=700 + ep_idx * 13 + cidx)
            chapter_photos[str(cidx)] = str(photo_p)

            hud_p = vis_dir / f"hud_ch_{cidx + 1:02d}.png"
            build_chapter_hud_png(
                cidx,
                total_ch,
                str(ch.get("title_de", f"Kapitel {cidx + 1}")),
                pillar,
                "Atmospheric Cinema",
                hud_p,
                is_light_world=False,
            )
            chapter_huds[str(cidx)] = str(hud_p)
            if cidx > 0:
                cp = vis_dir / f"chapter_{cidx + 1:02d}.png"
                build_chapter_card(cidx + 1, str(ch["title_de"]), pillar, cp)
                chapter_cards[cidx] = str(cp)

        # Build 1 crisp Flux hero image strictly for Editorial v7.2 Thumbnail (~173 neurons total!)
        thumb_raw = vis_dir / "thumbnail_raw.jpg"
        thumb_prompt = (
            f"{script.get('thumbnail_prompt_en', (scenes[0].get('prompt_en', '') if scenes else ''))}, "
            "single dramatic close-up portrait of one protagonist positioned strictly on the right third of a wide 16:9 frame, "
            "dark moody out-of-focus atmospheric background filling the entire left half, "
            "full-bleed edge-to-edge European prestige cinema photography, high-contrast warm and cool rim lighting, "
            "strictly NO split screen, NO second face, NO white border, NO frame, NO comic panel, strictly zero text, no letters, no watermark"
        )
        flux_used = 0
        thumb_src = "cloudflare_flux"
        if generate_cloudflare_flux(thumb_prompt, thumb_raw, steps=4):
            flux_used = 1
        elif fetch_pollinations_fallback(thumb_prompt, thumb_raw, seed=900 + ep_idx):
            thumb_src = "pollinations_flux"
        else:
            _render_procedural_mood_backdrop(thumb_raw, pcfg["tint"], seed=900 + ep_idx)
            thumb_src = "procedural_backdrop"

        manifest = {
            "visual_mode": "ambient_cinema_hud",
            "chapter_photos": chapter_photos,
            "chapter_huds": chapter_huds,
            "chapter_cards": chapter_cards,
            "flux_images_used": flux_used,
            "cc0_photos_used": cc0_used,
            "estimated_cf_neurons": flux_used * 173,
            "thumbnail_raw": str(thumb_raw),
            "thumbnail_raw_source": thumb_src,
            "scenes": {},
        }
        (vis_dir / "visuals_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        print(
            f"  [Visual] Ready (1080p 30fps Living Atmospheric Cinema + Story HUD)! CC0 European Photos={cc0_used}/{total_ch} | "
            f"Flux={flux_used} (~{flux_used * 173} neurons, Thumbnail-only!).",
            flush=True,
        )
        return manifest

    # MODE B (OPTIONAL): 30fps Living Physics/Arcade ASMR + Frosted Story HUD!
    if VISUAL_MODE == "physics_asmr_hud":
        chapters = timeline.get("chapters") or []
        total_ch = max(1, len(chapters))
        w_primary = PHYSICS_WORLDS[ep_idx % len(PHYSICS_WORLDS)]
        w_climax = PHYSICS_WORLDS[(ep_idx + 2) % len(PHYSICS_WORLDS)]
        calm_pool = [w for w in PHYSICS_WORLDS if w["id"] in ("cyber_pendulum_harmony", "polygon_laser_spiro", "ivory_marble_cascade")]
        w_outro = calm_pool[ep_idx % len(calm_pool)]
        if w_outro["id"] in (w_primary["id"], w_climax["id"]):
            w_outro = calm_pool[(ep_idx + 1) % len(calm_pool)]

        chapter_worlds: dict[str, dict[str, str]] = {}
        chapter_huds: dict[str, str] = {}
        chapter_cards: dict[int, str] = {}

        for ch in chapters:
            cidx = int(ch["chapter_idx"])
            if total_ch <= 2:
                w = w_primary if cidx == 0 else w_climax
            else:
                if cidx <= 1:
                    w = w_primary
                elif cidx <= 3:
                    w = w_climax
                else:
                    w = w_outro
            chapter_worlds[str(cidx)] = w
            hud_p = vis_dir / f"hud_ch_{cidx + 1:02d}.png"
            build_chapter_hud_png(
                cidx,
                total_ch,
                str(ch.get("title_de", f"Kapitel {cidx + 1}")),
                pillar,
                w["name"],
                hud_p,
                is_light_world=(w.get("theme") == "light"),
            )
            chapter_huds[str(cidx)] = str(hud_p)
            if cidx > 0:
                cp = vis_dir / f"chapter_{cidx + 1:02d}.png"
                build_chapter_card(cidx + 1, str(ch["title_de"]), pillar, cp)
                chapter_cards[cidx] = str(cp)

        # Build 1 crisp Flux hero image strictly for Editorial v7.2 Thumbnail (~173 neurons total!)
        thumb_raw = vis_dir / "thumbnail_raw.jpg"
        thumb_prompt = (
            f"{script.get('thumbnail_prompt_en', (scenes[0].get('prompt_en', '') if scenes else ''))}, "
            "single dramatic close-up portrait of one protagonist positioned strictly on the right third of a wide 16:9 frame, "
            "dark moody out-of-focus atmospheric background filling the entire left half, "
            "full-bleed edge-to-edge European prestige cinema photography, high-contrast warm and cool rim lighting, "
            "strictly NO split screen, NO second face, NO white border, NO frame, NO comic panel, strictly zero text, no letters, no watermark"
        )
        flux_used = 0
        thumb_src = "cloudflare_flux"
        if generate_cloudflare_flux(thumb_prompt, thumb_raw, steps=4):
            flux_used = 1
        elif fetch_pollinations_fallback(thumb_prompt, thumb_raw, seed=900 + ep_idx):
            thumb_src = "pollinations_flux"
        else:
            _render_procedural_mood_backdrop(thumb_raw, pcfg["tint"], seed=900 + ep_idx)
            thumb_src = "procedural_backdrop"

        manifest = {
            "visual_mode": "physics_asmr_hud",
            "primary_world": w_primary["id"],
            "climax_world": w_climax["id"],
            "outro_world": w_outro["id"],
            "chapter_worlds": chapter_worlds,
            "chapter_huds": chapter_huds,
            "chapter_cards": chapter_cards,
            "flux_images_used": flux_used,
            "cc0_photos_used": 0,
            "estimated_cf_neurons": flux_used * 173,
            "thumbnail_raw": str(thumb_raw),
            "thumbnail_raw_source": thumb_src,
            "scenes": {},
        }
        (vis_dir / "visuals_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        print(
            f"  [Visual] Ready (30fps Physics ASMR + Story HUD)! Worlds={w_primary['id']} -> {w_climax['id']} -> {w_outro['id']} | "
            f"Flux={flux_used} (~{flux_used * 173} neurons, Thumbnail-only!).",
            flush=True,
        )
        return manifest

    # Pick evenly spaced key scene indices for Cloudflare Flux AI (strictly capped at MAX_FLUX_SCENES_PER_VIDEO!)
    n_scenes = len(scenes)
    flux_budget = min(MAX_FLUX_SCENES_PER_VIDEO, n_scenes)
    if flux_budget >= n_scenes:
        flux_indices = set(range(n_scenes))
    else:
        # Always include Scene 0 (Cold Open hook!) + evenly spaced climax beats across Acts
        flux_indices = {int(round(i * (n_scenes - 1) / max(1, flux_budget - 1))) for i in range(flux_budget)}

    used_cc0_urls: set[str] = set()
    real_queries = PILLAR_REAL_PHOTO_QUERIES.get(pillar, PILLAR_REAL_PHOTO_QUERIES["arbeitsplatz"])
    scene_files: dict[int, dict[str, Any]] = {}
    flux_used = 0
    cc0_used = 0

    print(f"  [Visual] Preparing {n_scenes} 16:9 scenes (Flux budget={len(flux_indices)}, CC0 European photos={n_scenes - len(flux_indices)})...", flush=True)
    for pos, sc in enumerate(scenes):
        s_idx = int(sc["scene_idx"])
        out_jpg = vis_dir / f"scene_{s_idx:02d}.jpg"
        prompt_en = str(sc.get("prompt_en") or "Quiet European apartment window at dusk")
        full_prompt = f"{prompt_en}, {char_bible}, {art_suffix}" if char_bible else f"{prompt_en}, {art_suffix}"

        source = ""
        if pos in flux_indices:
            if generate_cloudflare_flux(full_prompt, out_jpg, steps=4):
                source = "cloudflare_flux"
                flux_used += 1
        else:
            q = real_queries[(ep_idx + pos) % len(real_queries)]
            cc0_url = fetch_wikimedia_cc0_photo(q, out_jpg, used_cc0_urls) or fetch_openverse_cc0_photo(q, out_jpg, used_cc0_urls)
            if cc0_url:
                source = f"cc0_real:{cc0_url[:60]}"
                cc0_used += 1

        # Graceful fallbacks if primary path missed (NEVER drop to blank gradient unless internet offline!)
        if not source:
            if not (pos in flux_indices) and flux_used < MAX_FLUX_SCENES_PER_VIDEO and generate_cloudflare_flux(full_prompt, out_jpg, steps=4):
                source = "cloudflare_flux_backup"
                flux_used += 1
            elif pos == 0 and fetch_pollinations_fallback(full_prompt, out_jpg, seed=100 + ep_idx * 31 + s_idx):
                source = "pollinations_flux"
            else:
                q_fb = real_queries[(ep_idx + pos + 1) % len(real_queries)]
                cc0_url = fetch_wikimedia_cc0_photo(q_fb, out_jpg, used_cc0_urls) or fetch_openverse_cc0_photo(q_fb, out_jpg, used_cc0_urls)
                if cc0_url:
                    source = f"cc0_real_backup:{cc0_url[:55]}"
                    cc0_used += 1
                elif fetch_pollinations_fallback(full_prompt, out_jpg, seed=200 + ep_idx * 31 + s_idx):
                    source = "pollinations_flux_backup"
                else:
                    _render_procedural_mood_backdrop(out_jpg, pcfg["tint"], seed=500 + s_idx)
                    source = "procedural_backdrop"

        scene_files[s_idx] = {"scene_idx": s_idx, "path": str(out_jpg), "source": source}

    # Build raw 16:9 Thumbnail Hero Image (1 Flux image, strictly single-subject right-third composition!)
    thumb_raw = vis_dir / "thumbnail_raw.jpg"
    thumb_prompt = (
        f"{script.get('thumbnail_prompt_en', scenes[0].get('prompt_en', ''))}, "
        "single dramatic close-up portrait of one protagonist positioned strictly on the right third of a wide 16:9 frame, "
        "dark moody out-of-focus atmospheric background filling the entire left half, "
        "full-bleed edge-to-edge European prestige cinema photography, high-contrast warm and cool rim lighting, "
        "strictly NO split screen, NO second face, NO white border, NO frame, NO comic panel, strictly zero text, no letters, no watermark"
    )
    thumb_src = "cloudflare_flux"
    if not generate_cloudflare_flux(thumb_prompt, thumb_raw, steps=4):
        if fetch_pollinations_fallback(thumb_prompt, thumb_raw, seed=900 + ep_idx):
            thumb_src = "pollinations_flux"
        else:
            # Copy Scene 0 cleanly as guaranteed backup
            Image.open(scene_files[int(scenes[0]["scene_idx"])]["path"]).save(str(thumb_raw), "JPEG", quality=93)
            thumb_src = "scene_0_backup"
    else:
        flux_used += 1

    # Generate Chapter Cards (for Chapters 2..N)
    chapter_cards: dict[int, str] = {}
    for ch in timeline["chapters"]:
        cidx = int(ch["chapter_idx"])
        if cidx > 0:
            cp = vis_dir / f"chapter_{cidx + 1:02d}.png"
            build_chapter_card(cidx + 1, str(ch["title_de"]), pillar, cp)
            chapter_cards[cidx] = str(cp)

    # Pre-render 8s seamless procedural atmosphere overlay
    particle_type = str(pcfg.get("particle", "rain"))
    particle_mp4 = vis_dir / f"particles_{particle_type}.mp4"
    build_particle_overlay_loop(particle_type, particle_mp4, duration_sec=8.0)

    manifest = {
        "flux_images_used": flux_used,
        "cc0_photos_used": cc0_used,
        "estimated_cf_neurons": flux_used * 173,
        "particle_type": particle_type,
        "particle_mp4": str(particle_mp4),
        "thumbnail_raw": str(thumb_raw),
        "thumbnail_raw_source": thumb_src,
        "chapter_cards": chapter_cards,
        "scenes": scene_files,
    }
    (vis_dir / "visuals_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"  [Visual] Ready! Flux={flux_used} (~{flux_used * 173} neurons) | CC0 Real Photos={cc0_used} | Particles={particle_type}.",
        flush=True,
    )
    return manifest
