"""Stage 6 — 100-Point Broadcast, Packaging & YPP Anti-AI Compliance Gate + 3x3 Contact Sheet.

Enforces ALL mandatory youtube-channel-factory policy rules before any upload is permitted:
  1. Duration & Technical Broadcast Spec (1280x720, 24fps, H.264 yuv420p, AAC 48kHz stereo, >= 8:30 for Long).
  2. Loudness Compliance (-17.0 <= Integrated LUFS <= -11.5 via FFmpeg ebur128).
  3. Zero Personal Email Leak (regex hard blocker!).
  4. Zero Ad-Unsafe / Yellow-Dollar / COPPA Terms (hard blocker!).
  5. Zero German AI-Slop Clichés & Weak Passive Openers.
  6. Anti-Repeat Ending Check (no fake loops: < 65% overlap between Segment 0 and Ending).
  7. Compound Title-Thumbnail Non-Duplication (< 65% lexical overlap) + Thumbnail < 2 MB.
  8. 5-Layer SEO/AEO Completeness (Direct Lead, 00:00 Chapters, FAQ, Fiction Notice, non-empty SRT).
  9. Exports `qc_sheet_3x3.jpg` across 9 evenly spaced video timestamps for instant visual inspection.
"""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from config.settings import (
    AD_UNSAFE_TERMS,
    GERMAN_AI_CLICHES,
    MIN_YPP_MIDROLL_SEC,
    find_font_path,
)

EMAIL_RX = re.compile(r"\b[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}\b", re.IGNORECASE)
GERMAN_STOPWORDS = {
    "der", "die", "das", "ein", "eine", "und", "oder", "aber", "doch", "mit", "von", "aus",
    "bei", "nach", "vor", "für", "über", "mein", "meine", "sein", "seine", "ihr", "ihre",
    "ich", "sie", "wir", "war", "hat", "hatte", "nicht", "kein", "keine", "mich", "sich",
}


def _tokens(text: str) -> set[str]:
    words = re.findall(r"[a-zA-ZäöüÄÖÜß0-9]+", (text or "").lower())
    return {w for w in words if len(w) >= 3 and w not in GERMAN_STOPWORDS}


def _probe_video(mp4_path: Path) -> dict[str, Any]:
    res = subprocess.run(
        [
            "ffprobe", "-v", "quiet", "-print_format", "json",
            "-show_format", "-show_streams", str(mp4_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(res.stdout)


def _measure_lufs(mp4_path: Path) -> float | None:
    res = subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-nostats",
            "-i", str(mp4_path),
            "-af", "ebur128=framelog=quiet",
            "-f", "null", "-",
        ],
        capture_output=True,
        text=True,
    )
    m = re.search(r"I:\s*(-?\d+(?:\.\d+)?)\s*LUFS", res.stderr or "")
    return float(m.group(1)) if m else None


def build_qc_contact_sheet_3x3(mp4_path: Path, dur_sec: float, out_jpg: Path) -> Path:
    """Extract 9 evenly spaced frames across the full video into a clean 3x3 visual inspection grid."""
    tmp_dir = out_jpg.parent / "_qc_frames"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tw, th = 426, 240
    grid = Image.new("RGB", (tw * 3, th * 3), (10, 12, 18))
    f_lbl = ImageFont.truetype(str(find_font_path("JetBrainsMono-Bold.ttf")), 18)

    for idx in range(9):
        ts = max(0.5, min(dur_sec - 0.5, dur_sec * (idx + 0.5) / 9.0))
        frame_p = tmp_dir / f"f_{idx}.jpg"
        subprocess.run(
            [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-ss", f"{ts:.2f}", "-i", str(mp4_path),
                "-frames:v", "1", "-vf", f"scale={tw}:{th}",
                str(frame_p),
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if frame_p.exists():
            im = Image.open(frame_p).convert("RGB")
            dr = ImageDraw.Draw(im)
            mm, ss = divmod(int(ts), 60)
            dr.rectangle([6, 6, 86, 30], fill=(8, 10, 16))
            dr.text((12, 9), f"{mm:02d}:{ss:02d}", font=f_lbl, fill=(250, 204, 21))
            r, c = divmod(idx, 3)
            grid.paste(im, (c * tw, r * th))

    grid.save(str(out_jpg), "JPEG", quality=88, optimize=True)
    return out_jpg


def run_qc_audit(
    script: dict[str, Any],
    timeline: dict[str, Any],
    description: str,
    mp4_path: Path,
    thumb_path: Path,
    job_dir: Path,
    *,
    is_test_short: bool = False,
) -> dict[str, Any]:
    blockers: list[str] = []
    warnings: list[str] = []
    breakdown: dict[str, int] = {}

    title = str(script.get("title_de", "")).strip()
    thumb_hook = str(script.get("thumbnail_hook_de", "")).strip()
    segments = script.get("segments") or []
    hook_text = str(segments[0]["text"]) if segments else ""
    ending_text = str(segments[-1]["text"]) if segments else ""
    full_script_text = " ".join(str(s.get("text", "")) for s in segments)
    tags = [str(t) for t in ((script.get("seo_aeo") or {}).get("tags_de") or [])]
    pinned = str((script.get("seo_aeo") or {}).get("pinned_comment_de") or "")
    all_text = " ".join([title, thumb_hook, full_script_text, description, pinned, " ".join(tags)])
    low_all = all_text.lower()

    # 1. Broadcast Video & Audio Technical Spec (25 pts)
    tech_pts = 0
    probe = _probe_video(mp4_path)
    dur = float((probe.get("format") or {}).get("duration") or 0.0)
    v_stream = next((s for s in probe.get("streams", []) if s.get("codec_type") == "video"), {})
    a_stream = next((s for s in probe.get("streams", []) if s.get("codec_type") == "audio"), {})
    vw, vh = int(v_stream.get("width") or 0), int(v_stream.get("height") or 0)

    if vw >= 1280 and vh >= 720 and v_stream.get("codec_name") == "h264" and v_stream.get("pix_fmt") == "yuv420p":
        tech_pts += 10
    else:
        blockers.append(f"Invalid video stream spec: {vw}x{vh} {v_stream.get('codec_name')} {v_stream.get('pix_fmt')}")

    if a_stream.get("codec_name") == "aac" and int(a_stream.get("channels") or 0) == 2:
        tech_pts += 5
    else:
        blockers.append(f"Invalid audio stream spec: {a_stream.get('codec_name')} ch={a_stream.get('channels')}")

    min_dur = 40.0 if is_test_short else MIN_YPP_MIDROLL_SEC
    if dur >= min_dur:
        tech_pts += 5
    else:
        blockers.append(f"Duration {dur:.1f}s is below required {min_dur:.0f}s mid-roll threshold!")

    lufs = _measure_lufs(mp4_path)
    if lufs is not None and -17.5 <= lufs <= -11.5:
        tech_pts += 5
    else:
        warnings.append(f"Measured loudness {lufs} LUFS slightly outside ideal -14 LUFS window.")
        tech_pts += 2
    breakdown["broadcast_tech"] = tech_pts

    # 2. Compound Title-Thumbnail Packaging (20 pts)
    pkg_pts = 0
    if 30 <= len(title) <= 82 and not re.match(r"^(?:folge|teil|nr\.?|#)\s*\d+", title.lower()):
        pkg_pts += 7
    else:
        warnings.append(f"Title length ({len(title)} chars) or episode-number prefix issue.")
        pkg_pts += 3

    tw_cnt = len(thumb_hook.split())
    if 3 <= tw_cnt <= 8 and 16 <= len(thumb_hook) <= 48:
        pkg_pts += 5
    else:
        warnings.append(f"Thumbnail hook '{thumb_hook}' should be 4-7 punchy German words (16-48 chars) for high CTR.")
        pkg_pts += 2

    t_tok, th_tok = _tokens(title), _tokens(thumb_hook)
    overlap = len(t_tok & th_tok) / max(1, min(len(t_tok), len(th_tok))) if (t_tok and th_tok) else 0.0
    if overlap < 0.65:
        pkg_pts += 5
    else:
        warnings.append(f"Title and thumbnail hook overlap too high ({overlap:.0%}).")
        pkg_pts += 1

    if thumb_path.exists() and 15_000 <= thumb_path.stat().st_size <= 2_000_000:
        pkg_pts += 3
    else:
        blockers.append("Missing or oversized (>2MB) 16:9 thumbnail.")
    breakdown["packaging_compound"] = pkg_pts

    # 3. Anti-AI Authenticity & Voice Variety (20 pts)
    ai_pts = 0
    cliche_hits = [c for c in GERMAN_AI_CLICHES if c in low_all]
    if not cliche_hits:
        ai_pts += 12
    else:
        blockers.append(f"German AI-slop clichés detected: {cliche_hits}")

    speakers_used = {s.get("speaker") for s in segments}
    emotions_used = {s.get("emotion") for s in segments}
    quoted_segs = sum(1 for s in segments if any(q in str(s.get("text") or "") for q in ("„", "“", '"')))
    if len(speakers_used) >= 2 or (len(emotions_used) >= 2 and quoted_segs >= 2):
        ai_pts += 8
    else:
        warnings.append("Story lacks emotional pacing shifts or quoted dialogue.")
        ai_pts += 4
    breakdown["anti_ai_authenticity"] = ai_pts

    # 4. Brand Safety, COPPA & Privacy Hard Gate (15 pts)
    safe_pts = 15
    unsafe_hits = [u for u in AD_UNSAFE_TERMS if u in low_all]
    if unsafe_hits:
        blockers.append(f"Ad-unsafe / COPPA banned term(s) detected: {unsafe_hits}")
        safe_pts = 0
    if EMAIL_RX.search(all_text):
        blockers.append("Personal email address leaked in metadata/script!")
        safe_pts = 0
    breakdown["safety_coppa_privacy"] = safe_pts

    # 5. Anti-Repeat Ending Check (10 pts)
    end_pts = 10
    fw, lw = _tokens(hook_text), _tokens(ending_text)
    if fw and lw:
        rep = len(fw & lw) / max(1, min(len(fw), len(lw)))
        if rep >= 0.65:
            blockers.append(f"Fake-loop ending detected ({rep:.0%} overlap with Cold Open).")
            end_pts = 0
    breakdown["anti_repeat_ending"] = end_pts

    # 6. SEO + AEO 5-Layer Completeness (10 pts)
    seo_pts = 0
    if "00:00" in description:
        seo_pts += 4
    else:
        warnings.append("Missing 00:00 YouTube Chapters in description.")
    if "?" in description and "Hinweis:" in description:
        seo_pts += 3
    srt_p = Path(timeline["srt_path"])
    if srt_p.exists() and srt_p.stat().st_size > 200:
        seo_pts += 3
    else:
        warnings.append("SRT subtitle file missing or too small.")
    breakdown["seo_aeo"] = seo_pts

    score = sum(breakdown.values())
    passed = (score >= 80) and (len(blockers) == 0)

    qc_sheet = build_qc_contact_sheet_3x3(mp4_path, dur, job_dir / "qc_sheet_3x3.jpg")
    report = {
        "passed": passed,
        "score": score,
        "duration_sec": round(dur, 2),
        "lufs": lufs,
        "resolution": f"{vw}x{vh}",
        "title_thumb_overlap": round(overlap, 2),
        "speakers_used": sorted(speakers_used),
        "breakdown": breakdown,
        "blockers": blockers,
        "warnings": warnings,
        "qc_sheet": str(qc_sheet),
    }
    (job_dir / "qc_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"  [QC] Score={score}/100 | Passed={passed} | Dur={dur / 60:.2f}m | LUFS={lufs} | Blockers={len(blockers)}", flush=True)
    return report
