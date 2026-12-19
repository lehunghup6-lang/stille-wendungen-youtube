"""Stage 4D — Multi-Scene Pexels 1080p Real Video Engine (1920x1080 @ 30fps, 100% Real-Life Cinema).

Matches 10-13 real-life 1080p landscape Pexels video clips directly to every story beat (`scenes[0..N]`):
  - Extracts clean 2-3 word English visual queries from each scene's `prompt_en` (office meeting,
    signing documents, rain on window, evening European street, warm cafe, living room, lawyer desk...)
  - Enforces cross-episode anti-repetition (`state/pexels_history.json`) + brand-safety filtering
  - Downloads crisp 1080p MP4 clips and renders each scene with FFmpeg:
      * Exact 1920x1080 @ 30fps center-crop + refined warm/cool cinema color grade
      * Smooth bottom dark gradient scrim so German subtitles pop effortlessly
      * Native 1920x1080 frosted-glass Story Chapter HUD overlay
      * Smooth 0.5s fade-in / fade-out transitions between story scenes
"""
from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any

import requests

from config.settings import STATE_DIR, VIDEO_FPS, VIDEO_HEIGHT, VIDEO_WIDTH

W = VIDEO_WIDTH
H = VIDEO_HEIGHT
PEXELS_HISTORY_JSON = STATE_DIR / "pexels_history.json"

BAD_VIDEO_TOKENS = (
    "bikini", "lingerie", "sexy", "nude", "nsfw", "blood", "gore", "gun", "shooting",
    "cigarette", "smoking", "vape", "casino", "gambling", "green screen", "chroma key",
    "mockup", "logo", "subscribe", "tiktok", "vertical", "cartoon", "animation", "3d render",
)

# High-precision semantic rules: map German-story English scene prompts -> crisp Pexels landscape queries
SCENE_KEYWORD_RULES: list[tuple[str, str]] = [
    (r"\b(notary|lawyer|contract|document|will|testament|signing|envelope|folder|file|dossier)\b", "signing contract desk documents"),
    (r"\b(boardroom|conference|meeting|office|boss|manager|corporate|colleague|desk|laptop)\b", "business office meeting serious"),
    (r"\b(court|judge|hallway|courthouse|legal)\b", "courthouse building architecture"),
    (r"\b(rain|drizzle|storm|wet|umbrella)\b", "rain window night city"),
    (r"\b(cafe|coffee|tea|restaurant|dinner|banquet|champagne|table|dining)\b", "cozy cafe coffee evening"),
    (r"\b(villa|mansion|living room|fireplace|kitchen|apartment|home|sofa|family)\b", "warm living room evening"),
    (r"\b(train|station|railway|commute|car|driving|street|walk|walking|night|dusk|twilight)\b", "european city street evening"),
    (r"\b(phone|smartphone|message|screen|monitor|email|call)\b", "person holding phone evening"),
    (r"\b(garden|park|hedge|yard|neighbor|autumn|trees|bench)\b", "autumn park walk europe"),
    (r"\b(bank|money|vault|safe|key|keys)\b", "business finance office"),
    (r"\b(hospital|clinic|elderly|care|doctor)\b", "quiet window morning light"),
    (r"\b(morning|sunrise|sunset|peaceful|smile|balcony|window)\b", "peaceful morning sunlight window"),
]

PILLAR_FALLBACK_QUERIES: dict[str, list[str]] = {
    "arbeitsplatz": [
        "modern office evening",
        "business meeting desk",
        "city skyline twilight",
        "signing documents office",
        "person working laptop night",
        "rain city street night",
    ],
    "familie_erbe": [
        "warm living room fireplace",
        "signing contract desk",
        "classic european house",
        "family dinner table warm",
        "old books library desk",
        "peaceful sunrise window",
    ],
    "ehe_verrat": [
        "rain window night",
        "person looking out window",
        "cozy cafe coffee evening",
        "empty city street night",
        "writing letter desk warm",
        "morning light apartment",
    ],
    "nachbarschaft_alltag": [
        "european residential street",
        "autumn park walk",
        "cozy bakery cafe europe",
        "garden house sunlight",
        "train window europe",
        "evening street lamps",
    ],
}


def get_pexels_api_key() -> str:
    k = os.environ.get("PEXELS_API_KEY", "").strip()
    if k:
        return k
    for p in (
        STATE_DIR / "pexels.local.json",
        Path(r"d:\AT\Youtube\stickmind-facts\state\pexels.local.json"),
    ):
        if p.exists():
            try:
                d = json.loads(p.read_text(encoding="utf-8-sig"))
                val = str(d.get("api_key") or d.get("PEXELS_API_KEY") or "").strip()
                if val:
                    return val
            except Exception:
                continue
    return ""


def _load_history() -> set[int]:
    if PEXELS_HISTORY_JSON.exists():
        try:
            d = json.loads(PEXELS_HISTORY_JSON.read_text(encoding="utf-8-sig"))
            return {int(x) for x in (d.get("used_video_ids") or [])}
        except Exception:
            pass
    return set()


def _save_history(used: set[int]) -> None:
    PEXELS_HISTORY_JSON.parent.mkdir(parents=True, exist_ok=True)
    # Keep rolling 400 recent IDs so channel never feels repetitive
    trimmed = sorted(used)[-400:]
    PEXELS_HISTORY_JSON.write_text(json.dumps({"used_video_ids": trimmed}, indent=2), encoding="utf-8")


def extract_scene_query(prompt_en: str, pillar: str, scene_idx: int) -> str:
    low = (prompt_en or "").lower()
    for rx, q in SCENE_KEYWORD_RULES:
        if re.search(rx, low):
            return q
    pool = PILLAR_FALLBACK_QUERIES.get(pillar, PILLAR_FALLBACK_QUERIES["familie_erbe"])
    return pool[scene_idx % len(pool)]


def _pick_best_hd_file(video_files: list[dict[str, Any]]) -> str:
    """Pick cleanest landscape MP4 (prefer 1920x1080 or 1280x720, avoid huge 4K files)."""
    cands: list[tuple[int, str]] = []
    for vf in video_files or []:
        if str(vf.get("file_type") or "").lower() != "video/mp4":
            continue
        vw = int(vf.get("width") or 0)
        vh = int(vf.get("height") or 0)
        link = str(vf.get("link") or "").strip()
        if not link or vw < 1280 or vh < 720 or vw <= vh:
            continue
        # Score: 1920x1080 is ideal (score 100); 1280x720 is good (score 80); 4K penalized slightly for download speed
        if 1800 <= vw <= 2050:
            sc = 100
        elif 1280 <= vw < 1800:
            sc = 82
        else:
            sc = 65
        cands.append((sc, link))
    if not cands:
        return ""
    cands.sort(key=lambda x: x[0], reverse=True)
    return cands[0][1]


def fetch_pexels_video_for_scene(
    query: str,
    pillar: str,
    scene_idx: int,
    out_mp4: Path,
    *,
    used_in_ep: set[int],
    history_ids: set[int],
) -> int | None:
    """Search and download 1 landscape HD Pexels MP4 clip matching the story scene."""
    key = get_pexels_api_key()
    if not key:
        return None
    fallback_pool = PILLAR_FALLBACK_QUERIES.get(pillar, PILLAR_FALLBACK_QUERIES["familie_erbe"])
    queries = [query, fallback_pool[scene_idx % len(fallback_pool)], fallback_pool[(scene_idx + 2) % len(fallback_pool)]]

    for q in queries:
        try:
            r = requests.get(
                "https://api.pexels.com/videos/search",
                headers={"Authorization": key},
                params={"query": q, "orientation": "landscape", "per_page": 12},
                timeout=15,
            )
            if r.status_code != 200:
                continue
            videos = r.json().get("videos") or []
            # Pass 1: prefer clips not in global history; Pass 2: allow older history if not used in this episode
            for allow_hist in (False, True):
                for v in videos:
                    vid = int(v.get("id") or 0)
                    dur = int(v.get("duration") or 0)
                    url_slug = str(v.get("url") or "").lower()
                    if not vid or vid in used_in_ep or dur < 5:
                        continue
                    if not allow_hist and vid in history_ids:
                        continue
                    if any(bad in url_slug for bad in BAD_VIDEO_TOKENS):
                        continue
                    dl_url = _pick_best_hd_file(v.get("video_files") or [])
                    if not dl_url:
                        continue
                    out_mp4.parent.mkdir(parents=True, exist_ok=True)
                    with requests.get(dl_url, stream=True, timeout=35) as dr:
                        if dr.status_code != 200:
                            continue
                        with open(out_mp4, "wb") as fh:
                            for chunk in dr.iter_content(chunk_size=131072):
                                if chunk:
                                    fh.write(chunk)
                    if out_mp4.exists() and out_mp4.stat().st_size > 150_000:
                        used_in_ep.add(vid)
                        history_ids.add(vid)
                        return vid
        except Exception:
            continue
    return None


def render_pexels_scene_clip(
    raw_mp4: Path,
    dur_sec: float,
    out_mp4: Path,
    *,
    hud_png: Path | None = None,
) -> Path:
    """Normalize 1 real Pexels HD clip -> 1920x1080 @ 30fps cinema grade + subtitle scrim + Story HUD."""
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    fade_out_st = max(0.2, dur_sec - 0.50)

    # Refined calm European cinema grade + subtle bottom dark band for effortless German subtitle legibility
    base_vf = (
        f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps={VIDEO_FPS},"
        "eq=contrast=1.05:brightness=-0.06:saturation=0.92,"
        "vignette=PI/5,"
        f"drawbox=x=0:y={int(H * 0.78)}:w={W}:h={int(H * 0.22)}:color=black@0.42:t=fill,"
        f"fade=t=in:st=0:d=0.50,fade=t=out:st={fade_out_st:.3f}:d=0.50"
    )

    if hud_png and hud_png.exists():
        fc = f"[0:v]{base_vf}[bg];[bg][1:v]overlay=0:0,format=yuv420p[vout]"
        cmd = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-stream_loop", "-1", "-i", str(raw_mp4),
            "-i", str(hud_png),
            "-filter_complex", fc,
            "-map", "[vout]",
            "-t", f"{dur_sec:.3f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-threads", "2",
            "-pix_fmt", "yuv420p", "-color_range", "tv", "-an",
            str(out_mp4),
        ]
    else:
        cmd = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-stream_loop", "-1", "-i", str(raw_mp4),
            "-vf", f"{base_vf},format=yuv420p",
            "-t", f"{dur_sec:.3f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-threads", "2",
            "-pix_fmt", "yuv420p", "-color_range", "tv", "-an",
            str(out_mp4),
        ]

    res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    if res.returncode != 0:
        err = (res.stderr or b"").decode("utf-8", errors="ignore")[-500:]
        raise RuntimeError(f"Pexels scene FFmpeg render failed ({raw_mp4.name}, rc={res.returncode}): {err}")
    return out_mp4
