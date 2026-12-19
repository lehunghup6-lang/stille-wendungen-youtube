"""Stage 5 — Ultra-Fast 30fps Living Physics/Arcade ASMR + Story HUD Master Renderer (0% Static Slideshow!).

Engineering architecture built for both Windows & Ubuntu GitHub Actions (4 vCPU, 16 GB RAM):
  1. Computes exact 30fps Audio RMS envelope from `audio_master.wav` so all Physics Worlds pulse
     organically in sync with German multi-voice narration & procedural piano score!
  2. Renders each Act (Kapitel 1..5) in parallel across 4 CPU processes via `ProcessPoolExecutor`
     using 3 escalating 30fps Physics/Arcade ASMR Worlds (Rising Tension -> Climax Twist -> Calm Outro)
     with native 1280x720 frosted-glass Story HUD headers.
  3. Interleaves 2.4s Prestige Chapter Cards between Acts as natural Pattern Interrupts & Mid-roll cues.
  4. Final master composite pass adds:
       - Subtle bottom-left live audio-reactive glowing waveform (`showwaves`)
       - Animated champagne-gold story progress bar along bottom edge
       - High-contrast 1-line German `.ass` subtitles (`Be Vietnam Pro`, size 35)
       - Strict broadcast output: 1280x720 @ 30fps CFR, `yuv420p` TV range, AAC 192k 48kHz stereo,
         `+faststart`, `-map_metadata -1` (strips render tool metadata).
"""
from __future__ import annotations

import multiprocessing
import os
import subprocess
import threading
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np
from scipy.io import wavfile

from config.settings import FONTS_DIR, VIDEO_FPS, VIDEO_HEIGHT, VIDEO_WIDTH
from engine.ambient_cinema_engine import render_ambient_act_clip
from engine.pexels_cinema_engine import render_pexels_scene_clip
from engine.physics_asmr_engine import render_physics_act_clip

_LOG_LOCK = threading.Lock()


def _run_ffmpeg(cmd: list[str], log_path: Path) -> None:
    res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    with _LOG_LOCK:
        with open(log_path, "ab") as lf:
            lf.write(("\n>>> " + " ".join(cmd) + "\n").encode("utf-8", errors="ignore"))
            if res.stderr:
                lf.write(res.stderr)
    if res.returncode != 0:
        tail = (res.stderr or b"").decode("utf-8", errors="ignore")[-1200:]
        raise RuntimeError(f"FFmpeg failed (code {res.returncode}). Log tail:\n{tail}")


def _escape_ffmpeg_path(p: Path) -> str:
    s = str(p.resolve()).replace("\\", "/")
    s = s.replace(":", "\\:")
    s = s.replace("'", "\\'")
    return s


def _extract_audio_envelope(wav_path: Path, fps: int = VIDEO_FPS) -> np.ndarray:
    """Compute normalized [0..1] per-frame audio RMS envelope for reactive physics pulsing."""
    sr, data = wavfile.read(str(wav_path))
    arr = data.astype(np.float32) / 32768.0
    if arr.ndim == 2:
        arr = arr.mean(axis=1)
    hop = max(1, int(round(sr / float(fps))))
    n_frames = max(1, arr.size // hop)
    blocks = arr[: n_frames * hop].reshape(n_frames, hop)
    rms = np.sqrt(np.mean(blocks * blocks, axis=1) + 1e-10)
    p95 = float(np.percentile(rms, 95)) if rms.size else 0.1
    env = np.clip(rms / max(0.02, p95), 0.0, 1.0)
    # Smooth envelope slightly so pulse feels silky rather than jittery
    kernel = np.array([0.15, 0.25, 0.30, 0.20, 0.10], dtype=np.float32)
    return np.convolve(env, kernel, mode="same").astype(np.float32)


def _render_chapter_card_clip(card_png: Path, dur_sec: float, out_mp4: Path, log_path: Path) -> Path:
    fade_out_st = max(0.2, dur_sec - 0.40)
    vf = (
        f"scale={VIDEO_WIDTH}:{VIDEO_HEIGHT},"
        f"fade=t=in:st=0:d=0.40,fade=t=out:st={fade_out_st:.3f}:d=0.40,format=yuv420p"
    )
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "warning",
        "-loop", "1", "-framerate", str(VIDEO_FPS), "-i", str(card_png),
        "-t", f"{dur_sec:.3f}",
        "-vf", vf,
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "19", "-threads", "1",
        "-pix_fmt", "yuv420p", "-color_range", "tv", "-an",
        str(out_mp4),
    ]
    _run_ffmpeg(cmd, log_path)
    return out_mp4


def _ambient_worker_task(args: tuple[str, str, float, int, str, list[float], str | None]) -> str:
    """Top-level picklable worker for 1080p Living Atmospheric European Cinema acts (spawn-safe)."""
    t0 = time.time()
    photo_str, pillar, dur_sec, seed, out_mp4_str, env_slice, hud_str = args
    render_ambient_act_clip(
        photo_path=Path(photo_str),
        pillar=pillar,
        dur_sec=dur_sec,
        seed=seed,
        out_mp4=Path(out_mp4_str),
        audio_env=env_slice,
        hud_png=Path(hud_str) if hud_str else None,
    )
    print(f"    [Render/Ambient] Done {Path(out_mp4_str).name} ({pillar}, {dur_sec:.0f}s) in {time.time() - t0:.1f}s", flush=True)
    return out_mp4_str


def _physics_worker_task(args: tuple[str, str, float, int, str, list[float], str | None]) -> str:
    """Top-level picklable worker for ProcessPoolExecutor (spawn-safe on Linux & Windows)."""
    t0 = time.time()
    world_id, pillar, dur_sec, seed, out_mp4_str, env_slice, hud_str = args
    render_physics_act_clip(
        world_id=world_id,
        pillar=pillar,
        dur_sec=dur_sec,
        seed=seed,
        out_mp4=Path(out_mp4_str),
        audio_env=env_slice,
        hud_png=Path(hud_str) if hud_str else None,
    )
    print(f"    [Render/Act] Done {Path(out_mp4_str).name} ({world_id}, {dur_sec:.0f}s) in {time.time() - t0:.1f}s", flush=True)
    return out_mp4_str


def render_story_video_16x9(
    script: dict[str, Any],
    timeline: dict[str, Any],
    visuals: dict[str, Any],
    job_dir: Path,
) -> Path:
    """Build final broadcast-ready 16:9 30fps Living Physics ASMR + Story HUD MP4 synced to Audio Master Clock."""
    t_start = time.time()
    clips_dir = job_dir / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)
    log_path = job_dir / "ffmpeg_render.log"
    if log_path.exists():
        log_path.unlink()

    total_dur = float(timeline["duration_sec"])
    master_wav = Path(timeline["master_wav"])
    ass_path = Path(timeline["ass_path"])
    pillar = str(script.get("pillar", "familie_erbe"))
    ep_idx = int(script.get("episode_index", 0))

    full_env = _extract_audio_envelope(master_wav, fps=VIDEO_FPS)
    vis_mode = str(visuals.get("visual_mode") or "physics_asmr_hud")
    chapters = timeline.get("chapters") or []
    scene_spans = timeline.get("scene_spans") or []
    chapter_cards = visuals.get("chapter_cards") or {}
    chapter_worlds = visuals.get("chapter_worlds") or {}
    chapter_photos = visuals.get("chapter_photos") or {}
    pexels_scenes = visuals.get("pexels_scenes") or {}
    chapter_huds = visuals.get("chapter_huds") or {}

    # Build exact ordered timeline of Prestige Chapter Cards + 30fps Living Acts / Multi-Scene Pexels Clips
    ordered_pieces: list[dict[str, Any]] = []
    if vis_mode == "pexels_cinema_hud" and pexels_scenes and scene_spans:
        # Interleave Chapter Cards with exact story-beat Pexels 1080p real video clips!
        fallback_clip = next(iter(pexels_scenes.values()))["path"]
        for i, ch in enumerate(chapters):
            cidx = int(ch["chapter_idx"])
            ch_start = float(ch["start_sec"])
            ch_end = float(chapters[i + 1]["start_sec"]) if (i + 1 < len(chapters)) else total_dur
            c_card_s = ch.get("card_start_sec")
            c_card_e = ch.get("card_end_sec")
            body_start = ch_start
            if c_card_s is not None and c_card_e is not None and float(c_card_e) > float(c_card_s) + 0.2:
                ordered_pieces.append(
                    {"kind": "card", "chapter_idx": cidx, "start_sec": float(c_card_s), "dur": float(c_card_e) - float(c_card_s)}
                )
                body_start = float(c_card_e)

            # Find all scene_spans falling inside this chapter's body window
            ch_spans = [
                sp for sp in scene_spans
                if float(sp["end_sec"]) > body_start + 0.2 and float(sp["start_sec"]) < ch_end - 0.2
            ]
            if not ch_spans:
                ch_spans = [{"scene_idx": cidx, "start_sec": body_start, "end_sec": ch_end}]
            for k, sp in enumerate(ch_spans):
                s0 = body_start if k == 0 else max(body_start, float(sp["start_sec"]))
                s1 = ch_end if k == len(ch_spans) - 1 else min(ch_end, float(sp["end_sec"]))
                sdur = max(1.0, s1 - s0)
                s_idx = int(sp.get("scene_idx", cidx))
                p_meta = pexels_scenes.get(str(s_idx)) or pexels_scenes.get(s_idx)
                ordered_pieces.append(
                    {
                        "kind": "pexels",
                        "chapter_idx": cidx,
                        "scene_idx": s_idx,
                        "raw_mp4": str((p_meta or {}).get("path") or fallback_clip),
                        "hud_png": chapter_huds.get(str(cidx)) or chapter_huds.get(cidx),
                        "start_sec": s0,
                        "dur": sdur,
                    }
                )
    else:
        for i, ch in enumerate(chapters):
            cidx = int(ch["chapter_idx"])
            ch_start = float(ch["start_sec"])
            ch_end = float(chapters[i + 1]["start_sec"]) if (i + 1 < len(chapters)) else total_dur

            c_card_s = ch.get("card_start_sec")
            c_card_e = ch.get("card_end_sec")
            body_start = ch_start
            if c_card_s is not None and c_card_e is not None and float(c_card_e) > float(c_card_s) + 0.2:
                ordered_pieces.append(
                    {
                        "kind": "card",
                        "chapter_idx": cidx,
                        "start_sec": float(c_card_s),
                        "dur": float(c_card_e) - float(c_card_s),
                    }
                )
                body_start = float(c_card_e)

            body_dur = max(1.0, ch_end - body_start)
            if vis_mode == "ambient_cinema_hud":
                ordered_pieces.append(
                    {
                        "kind": "ambient",
                        "chapter_idx": cidx,
                        "photo_path": str(chapter_photos.get(str(cidx)) or chapter_photos.get(cidx) or ""),
                        "hud_png": chapter_huds.get(str(cidx)) or chapter_huds.get(cidx),
                        "start_sec": body_start,
                        "dur": body_dur,
                        "seed": 2000 + ep_idx * 97 + cidx * 17,
                    }
                )
            else:
                w_meta = chapter_worlds.get(str(cidx)) or chapter_worlds.get(cidx) or {"id": "neon_territory_clash"}
                ordered_pieces.append(
                    {
                        "kind": "physics",
                        "chapter_idx": cidx,
                        "world_id": str(w_meta.get("id", "neon_territory_clash")),
                        "hud_png": chapter_huds.get(str(cidx)) or chapter_huds.get(cidx),
                        "start_sec": body_start,
                        "dur": body_dur,
                        "seed": 1000 + ep_idx * 97 + cidx * 17,
                    }
                )

    # Reconcile exact total length with master audio duration
    sum_dur = sum(p["dur"] for p in ordered_pieces)
    if ordered_pieces and abs(sum_dur - total_dur) > 0.05:
        ordered_pieces[-1]["dur"] = max(1.0, ordered_pieces[-1]["dur"] + (total_dur - sum_dur))

    # Render Chapter Cards & Pexels Scenes via threads (native C FFmpeg!), or Living Acts via spawn processes!
    physics_jobs: list[tuple[int, tuple[str, str, float, int, str, list[float], str | None]]] = []
    ambient_jobs: list[tuple[int, tuple[str, str, float, int, str, list[float], str | None]]] = []
    pexels_jobs: list[tuple[int, Path, float, Path, Path | None]] = []
    card_jobs: list[tuple[int, Path, float, Path]] = []
    part_paths: dict[int, Path] = {}

    for idx, piece in enumerate(ordered_pieces):
        clip_p = clips_dir / f"part_{idx:03d}.mp4"
        part_paths[idx] = clip_p
        if piece["kind"] == "card":
            cidx = int(piece["chapter_idx"])
            c_img = Path(chapter_cards.get(str(cidx)) or chapter_cards.get(cidx) or "")
            if c_img.exists():
                card_jobs.append((idx, c_img, float(piece["dur"]), clip_p))
            else:
                f0 = max(0, int(piece["start_sec"] * VIDEO_FPS))
                f1 = max(f0 + 2, min(len(full_env), int((piece["start_sec"] + piece["dur"]) * VIDEO_FPS)))
                ambient_jobs.append((idx, ("", pillar, float(piece["dur"]), 777 + idx, str(clip_p), full_env[f0:f1].tolist(), None)))
        elif piece["kind"] == "pexels":
            hud_p = Path(piece["hud_png"]) if piece.get("hud_png") else None
            pexels_jobs.append((idx, Path(piece["raw_mp4"]), float(piece["dur"]), clip_p, hud_p))
        elif piece["kind"] == "ambient":
            f0 = max(0, int(piece["start_sec"] * VIDEO_FPS))
            f1 = max(f0 + 2, min(len(full_env), int((piece["start_sec"] + piece["dur"]) * VIDEO_FPS)))
            ambient_jobs.append(
                (
                    idx,
                    (
                        str(piece.get("photo_path") or ""),
                        pillar,
                        float(piece["dur"]),
                        int(piece["seed"]),
                        str(clip_p),
                        full_env[f0:f1].tolist(),
                        str(piece["hud_png"]) if piece.get("hud_png") else None,
                    ),
                )
            )
        else:
            f0 = max(0, int(piece["start_sec"] * VIDEO_FPS))
            f1 = max(f0 + 2, min(len(full_env), int((piece["start_sec"] + piece["dur"]) * VIDEO_FPS)))
            physics_jobs.append(
                (
                    idx,
                    (
                        piece["world_id"],
                        pillar,
                        float(piece["dur"]),
                        int(piece["seed"]),
                        str(clip_p),
                        full_env[f0:f1].tolist(),
                        str(piece["hud_png"]) if piece.get("hud_png") else None,
                    ),
                )
            )

    if card_jobs:
        with ThreadPoolExecutor(max_workers=min(4, len(card_jobs))) as tpool:
            list(tpool.map(lambda j: _render_chapter_card_clip(j[1], j[2], j[3], log_path), card_jobs))

    if pexels_jobs:
        print(
            f"  [Render] Rendering {len(pexels_jobs)} story-matched 1080p Pexels real video scenes in parallel ({total_dur / 60:.2f} min total)...",
            flush=True,
        )
        t_px = time.time()
        with ThreadPoolExecutor(max_workers=min(3, len(pexels_jobs))) as tpool:
            list(tpool.map(lambda j: render_pexels_scene_clip(j[1], j[2], j[3], hud_png=j[4]), pexels_jobs))
        print(f"  [Render] All {len(pexels_jobs)} Pexels 1080p scenes encoded in {time.time() - t_px:.1f}s!", flush=True)

    active_jobs = ambient_jobs if ambient_jobs else physics_jobs
    if active_jobs:
        worker_fn = _ambient_worker_task if ambient_jobs else _physics_worker_task
        label_str = "Living 1080p Atmospheric Cinema Acts" if ambient_jobs else "Living 30fps Physics Acts"

        max_procs = max(1, min(4, os.cpu_count() or 2, len(active_jobs)))
        print(
            f"  [Render] Simulating {len(active_jobs)} {label_str} in parallel "
            f"({max_procs} CPU processes, {total_dur / 60:.2f} min total)...",
            flush=True,
        )
        t_sim = time.time()
        if max_procs > 1:
            mp_ctx = multiprocessing.get_context("spawn")
            with ProcessPoolExecutor(max_workers=max_procs, mp_context=mp_ctx) as ppool:
                list(ppool.map(worker_fn, [j[1] for j in active_jobs]))
        else:
            for _idx, arg_t in active_jobs:
                worker_fn(arg_t)
        print(f"  [Render] Living 1080p acts encoded in {time.time() - t_sim:.1f}s!", flush=True)

    # Stream-copy concat all ordered clips
    concat_lines = []
    for idx in range(len(ordered_pieces)):
        safe_clip = str(part_paths[idx].resolve()).replace("\\", "/").replace("'", "'\\''")
        concat_lines.append(f"file '{safe_clip}'")
    concat_txt = clips_dir / "concat_list.txt"
    concat_txt.write_text("\n".join(concat_lines) + "\n", encoding="utf-8")

    base_video = clips_dir / "base_concat.mp4"
    _run_ffmpeg(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "warning",
            "-f", "concat", "-safe", "0", "-i", str(concat_txt),
            "-c", "copy", str(base_video),
        ],
        log_path,
    )

    # Final Master Composite Pass: Audio-Reactive Waveform + Champagne Gold Progress Bar + High-Contrast German ASS Subtitles
    out_mp4 = job_dir / f"{job_dir.name}.mp4"
    ass_esc = _escape_ffmpeg_path(ass_path)
    fonts_esc = _escape_ffmpeg_path(FONTS_DIR)

    # Scale HUD waveform & gold progress bar proportionally for 1080p / 720p
    sc = VIDEO_HEIGHT / 720.0
    ww, wh = int(round(190 * sc)), int(round(30 * sc))
    wx, wy = int(round(32 * sc)), VIDEO_HEIGHT - int(round(48 * sc))
    pbar_h = max(4, int(round(4.5 * sc)))

    filter_complex = (
        f"[1:a]showwaves=s={ww}x{wh}:mode=cline:rate={VIDEO_FPS}:colors=0xFFD740@0.92:scale=sqrt[wave];"
        f"[0:v][wave]overlay=x={wx}:y={wy}:shortest=1[v_wave];"
        f"color=c=0xFFD740@0.96:s={VIDEO_WIDTH}x{pbar_h}:r={VIDEO_FPS}:d={total_dur:.3f}[pbar];"
        f"[v_wave][pbar]overlay=x='-W+(W*t/{total_dur:.3f})':y={VIDEO_HEIGHT - pbar_h}:shortest=1[v_prog];"
        f"[v_prog]ass=filename='{ass_esc}':fontsdir='{fonts_esc}',scale=out_range=tv,format=yuv420p[v_out]"
    )

    cmd_master = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "warning",
        "-i", str(base_video),
        "-i", str(master_wav),
        "-filter_complex", filter_complex,
        "-map", "[v_out]", "-map", "1:a",
        "-t", f"{total_dur:.3f}",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-r", str(VIDEO_FPS), "-pix_fmt", "yuv420p", "-color_range", "tv",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
        "-movflags", "+faststart",
        "-map_metadata", "-1",
        str(out_mp4),
    ]
    print("  [Render] Running final master composite (30fps waveform + German subtitles + gold progress bar)...", flush=True)
    _run_ffmpeg(cmd_master, log_path)

    mb = out_mp4.stat().st_size / (1024 * 1024)
    print(f"  [Render] Finished {out_mp4.name} ({mb:.1f} MB) in {time.time() - t_start:.1f}s!", flush=True)
    return out_mp4
