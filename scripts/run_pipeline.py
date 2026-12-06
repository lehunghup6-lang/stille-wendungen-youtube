"""Master End-to-End Pipeline Orchestrator for Stille Wendungen (German DACH 16:9 Audio-Cinema).

Runs all stages cleanly on Windows & Ubuntu GitHub Actions:
  1. Warmup Guard (warmup1=1/day -> warmup2=2/day -> warmup3=3/day -> full=4 Long/day = 8,600/10,000 units)
  2. Pick Pillar & deduplicated Conflict Seed (`scripts/01_harvest_ideas.py`)
  3. Generate 2-Stage Native German 5-Act Script + SEO/AEO 5 Layers (`engine/story_generator.py`)
  4. Produce Chunked Multi-Voice Edge-TTS + Procedural Piano Score + -14 LUFS + SRT/ASS (`engine/audio_engine.py`)
  5. Produce Hybrid 16:9 Visuals (5 Flux + CC0 European Photos + Chapter Cards + Particles) + Editorial v7 Thumbnail
  6. Render 16:9 24fps Cinema Master via Native FFmpeg (`engine/video_renderer.py`)
  7. Run 100-Point Broadcast & YPP Anti-AI QC Gate (`scripts/02_qc_gate.py`)
  8. Publish via YouTube Data API v3 (`notifySubscribers=False` during pivot!) + Telegram Report

Usage:
  Quick local dry-run test (~1.2 min):
      python -m scripts.run_pipeline --slot 1 --backend dry-run --test-short --ignore-warmup
  Production 12-14 min Long-form run:
      python -m scripts.run_pipeline --slot 3 --backend api --publish-mode public
"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from config.settings import (
    DAILY_SLOTS_4,
    JOBS_DIR,
    TARGET_MINUTES_DEFAULT,
    resolve_effective_warmup_stage,
)
from bots.quality_critic_bot import (
    audit_and_heal_script,
    audit_and_heal_thumbnail,
    audit_final_video,
)
from engine.audio_engine import produce_master_audio
from engine.story_generator import format_seo_aeo_description, generate_german_story
from engine.thumbnail_maker import build_editorial_thumbnail_16x9
from engine.video_renderer import render_story_video_16x9
from engine.visual_engine import generate_cloudflare_flux, prepare_all_visuals
from scripts.harvest_ideas import pick_next_seed
from scripts.qc_gate import run_qc_audit
from scripts.publish_youtube import load_registry, publish_episode

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description="Stille Wendungen — Automated German Storytelling Pipeline")
    ap.add_argument("--slot", type=int, default=3, choices=[1, 2, 3, 4], help="Daily slot 1..4 (each maps to a unique Pillar)")
    ap.add_argument("--backend", default="dry-run", choices=["dry-run", "api"])
    ap.add_argument("--publish-mode", default="public", choices=["public", "unlisted"])
    ap.add_argument("--target-minutes", type=float, default=TARGET_MINUTES_DEFAULT)
    ap.add_argument("--test-short", action="store_true", help="Fast ~1.2 min 2-chapter end-to-end verification mode")
    ap.add_argument("--ignore-warmup", action="store_true", help="Bypass STORY_WARMUP_STAGE slot guard")
    args = ap.parse_args()

    warmup_stage = os.environ.get("STORY_WARMUP_STAGE", "auto").strip().lower()
    start_date_utc = os.environ.get("STORY_START_DATE_UTC", "").strip()
    today_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    if not args.ignore_warmup and args.backend == "api" and start_date_utc and today_utc < start_date_utc:
        print(
            f"[Launch Date Guard] Today={today_utc} UTC < STORY_START_DATE_UTC={start_date_utc}. "
            f"Skipping Slot {args.slot} gracefully until launch date (0 quota used).",
            flush=True,
        )
        return

    effective_stage, active_slots = resolve_effective_warmup_stage(warmup_stage, start_date_utc, today_utc)
    if not args.ignore_warmup and args.slot not in active_slots:
        print(
            f"[Warmup Guard] Stage='{effective_stage}' (env='{warmup_stage}', launch='{start_date_utc}') "
            f"active slots={active_slots}. Skipping Slot {args.slot} gracefully (0 quota used).",
            flush=True,
        )
        return
    print(f"  [Warmup] Effective stage: {effective_stage} | Active slots today: {active_slots}", flush=True)

    slot_cfg = next(s for s in DAILY_SLOTS_4 if s["slot"] == args.slot)
    pillar = slot_cfg["pillar"]
    target_min = 1.2 if args.test_short else float(args.target_minutes)

    reg = load_registry()
    ep_idx = int(reg.get("episode_counter", 0)) + (args.slot - 1)
    recent_titles = [str(v.get("title_de", "")) for v in reg.get("videos", [])]

    ts_tag = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    job_id = f"story_{ts_tag}_s{args.slot}_{pillar}"
    job_dir = JOBS_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)

    print(f"=== STILLE WENDUNGEN PIPELINE | Job={job_id} | Slot={args.slot} ({pillar}) | Target={target_min:.1f}m ===", flush=True)

    # 1. Pick fresh deduplicated conflict motif
    seed = pick_next_seed(pillar)
    print(f"  [Seed] Selected {seed['id']} ({seed['pillar']}): {seed['conflict_motif'][:90]}...", flush=True)

    # 2. Generate 2-stage native German script + SEO/AEO metadata
    script = generate_german_story(
        seed,
        job_dir,
        episode_index=ep_idx,
        target_minutes=target_min,
        recent_titles=recent_titles,
    )

    # 2B. BOT #2 — Pre-Production Script, Packaging & 7-Layer Anti-AI Critic (+ Auto-Heal!)
    script, script_critic = audit_and_heal_script(script, reg.get("videos", []), job_dir)
    if not script_critic["passed"]:
        raise RuntimeError(
            f"Quality Critic Bot BLOCKED script before render! Score={script_critic['score']} | "
            f"Blockers={script_critic['deterministic']['blockers']}"
        )

    # 3. Synthesize chunked multi-voice audio + procedural piano bed + -14 LUFS + SRT/ASS + Chapters
    timeline = produce_master_audio(script, job_dir)
    description = format_seo_aeo_description(script, timeline["chapters"])
    (job_dir / "description.txt").write_text(description, encoding="utf-8")

    # 4. Prepare hybrid visuals (<=8 Flux + CC0 real European photos + Chapter Cards + Particles)
    visuals = prepare_all_visuals(script, timeline, job_dir)

    # 5. Compose Editorial v7.2 16:9 Thumbnail + BOT #2 Multimodal Vision Critic (+ Auto-Heal!)
    thumb_out = job_dir / "thumbnail_1280x720.jpg"
    thumb_path = build_editorial_thumbnail_16x9(
        Path(visuals["thumbnail_raw"]),
        script["thumbnail_hook_de"],
        script["pillar"],
        script["thumbnail_style"],
        thumb_out,
    )
    print(f"  [Thumb] Built Editorial v7.2 ({script['thumbnail_style']}): {thumb_path.name}", flush=True)

    def _rebuild_thumb_hero() -> Path:
        retry_raw = job_dir / "visuals" / "thumbnail_raw_retry.jpg"
        retry_prompt = (
            f"{script.get('thumbnail_prompt_en', '')}, "
            "ultra-clean single close-up human face on the far right third of a wide 16:9 cinema still, "
            "deep dark softly blurred interior background filling the left half, high contrast dramatic lighting, "
            "full-bleed edge-to-edge frame, strictly zero text, no letters, no watermark, no white border, no split screen"
        )
        if generate_cloudflare_flux(retry_prompt, retry_raw, steps=4):
            return build_editorial_thumbnail_16x9(
                retry_raw,
                script["thumbnail_hook_de"],
                script["pillar"],
                script["thumbnail_style"],
                thumb_out,
                generate_ab_variants=False,
            )
        return thumb_out

    thumb_path, thumb_critic = audit_and_heal_thumbnail(thumb_path, script, rebuild_fn=_rebuild_thumb_hero)

    # 6. Render 16:9 24fps Cinema Master MP4 natively via FFmpeg
    mp4_path = render_story_video_16x9(script, timeline, visuals, job_dir)

    # 7. Run 100-Point Broadcast & YPP Anti-AI Compliance QC Gate
    qc = run_qc_audit(
        script,
        timeline,
        description,
        mp4_path,
        thumb_path,
        job_dir,
        is_test_short=args.test_short,
    )

    # 7B. BOT #2 — Final Video 3x3 Contact Sheet Multimodal Vision Audit & Publish Approval Gate
    critic_report = audit_final_video(
        qc,
        job_dir / "qc_sheet_3x3.jpg",
        script,
        script_critic,
        thumb_critic,
        job_dir,
    )
    if not critic_report["publish_approved"]:
        qc["passed"] = False
        qc["blockers"] = list(qc.get("blockers") or []) + list(critic_report.get("hard_blockers") or ["Quality Critic Bot rejected video"])

    # 8. Publish (or dry-run report)
    res = publish_episode(
        job_dir,
        script,
        timeline,
        description,
        mp4_path,
        thumb_path,
        qc,
        backend=args.backend,
        publish_mode=args.publish_mode,
    )
    print(f"=== DONE | Status={res['status']} | QC={qc['score']}/100 | MP4={mp4_path} ===", flush=True)


if __name__ == "__main__":
    main()
