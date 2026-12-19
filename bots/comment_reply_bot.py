"""BOT #3 — Autonomous German Community Reply & Viewer Feedback Sentinel for Stille Wendungen.

Legitimate Creator Community Management (100% YouTube Community Guidelines compliant):
  - Scans all recent genuine viewer comments across the channel (`allThreadsRelatedToChannelId`, 1 YT API unit).
  - Never posts fake/multi-account comments or spam — ONLY replies as the channel owner to real viewers.
  - Uses Sticky-Key Gemini (with Cloudflare Llama-3.3-70B fallback) + exact episode context from
    `state/registry_videos.json` to craft warm, concise, human-sounding German replies.
  - Tracks persistent `state/replied_comments.json` (zero double-replies!) and `state/viewer_feedback.json`
    (categorizing positive_story / plot_question / complaint_visual / complaint_audio / spam).
  - Quota-safe: 1 unit to scan + 50 units per reply, capped at `--max-replies 8` per run.

Usage:
  Preview replies without posting:
      python -m bots.comment_reply_bot --dry-run
  Post live replies to unreplied genuine viewer comments:
      python -m bots.comment_reply_bot --max-replies 8
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from config.settings import (
    CHANNEL_ID,
    CHANNEL_NAME,
    REGISTRY_VIDEOS_JSON,
    REPLIED_COMMENTS_JSON,
    VIEWER_FEEDBACK_JSON,
)
from engine.gemini_client import call_gemini_json
from scripts.publish_youtube import _load_youtube_client

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

SPAM_URL_RX = re.compile(r"(https?://|www\.|t\.me/|whatsapp|telegram|crypto|forex|bitcoin|invest\s+now)", re.IGNORECASE)


def _load_json(path: Path, default: Any) -> Any:
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8-sig"))
        except Exception:
            pass
    return default


def _save_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _load_video_context_map() -> dict[str, dict[str, str]]:
    reg = _load_json(REGISTRY_VIDEOS_JSON, {"videos": []})
    out: dict[str, dict[str, str]] = {}
    for v in reg.get("videos", []):
        vid = str(v.get("video_id") or "").strip()
        if vid:
            out[vid] = {
                "title_de": str(v.get("title_de") or ""),
                "pillar": str(v.get("pillar") or ""),
                "source_motif": str(v.get("source_motif") or ""),
            }
    return out


def _draft_german_reply(
    *,
    video_title: str,
    story_motif: str,
    author_name: str,
    comment_text: str,
) -> dict[str, Any]:
    """Use Sticky-Key Gemini / CF Llama to classify feedback and draft a warm, human German host reply."""
    prompt = f"""
Du bist der herzliche, authentische Kanalbetreiber des deutschen Hörgeschichten-Kanals "{CHANNEL_NAME}".
Ein echter Zuschauer hat unter deinem Video kommentiert.

KONTEXT DER FOLGE:
- Videotitel: "{video_title}"
- Handlungs-Kern: "{story_motif[:260]}"
- Zuschauername: "{author_name}"
- Kommentar: "{comment_text[:600]}"

AUFGABE:
1. Klassifiziere den Kommentar ehrlich in genau EINE Kategorie (`category`):
   - `"positive_story"` (Lob, emotionale Reaktion auf Figuren/Handlung)
   - `"plot_question"` (Verständnisfrage zur Handlung)
   - `"complaint_visual"` (Kritik am Hintergrund / Video-Optik / KI-Optik)
   - `"complaint_audio"` (Kritik an Stimme / Tempo / Ton / Untertiteln)
   - `"complaint_story"` (Kritik an Logik / Handlung / Titel)
   - `"spam_or_troll"` (reiner Spam, Links, Beleidigungen ohne Inhalt)
2. Entscheide `should_reply` (true bei allen echten Zuschauern — AUCH bei ehrlicher Kritik! Nur false bei reinem Spam/Links/Hass).
3. Verfasse eine kurze, 100 % menschliche, warme Antwort auf Deutsch (`reply_de`, 140–280 Zeichen, 2–3 natürliche Sätze):
   - Bei `"positive_story"`: Greife das konkrete Detail aus dem Kommentar auf, bedanke dich herzlich und stelle optional eine leichte Rückfrage.
   - Bei `"plot_question"`: Beantworte die Frage klar, freundlich und genau passend zur Geschichte.
   - Bei `"complaint_visual"` / `"complaint_audio"` / `"complaint_story"`: Bleibe 100 % ruhig, höflich und wertschätzend — bedanke dich für das ehrliche Feedback und sage offen, dass wir das sehr ernst nehmen und daran arbeiten, die Optik/Umsetzung ruhiger und noch passender zur Geschichte zu gestalten (KEIN Streiten, KEINE Rechtfertigung!).
   - VERBOTEN: Roboterhafte Floskeln ("Vielen Dank für Ihren wertvollen Kommentar!"), Hashtags, Links, Markdown.

Gib EXAKT dieses JSON zurück:
{{
  "category": "positive_story",
  "should_reply": true,
  "reply_de": "..."
}}
"""
    res = call_gemini_json(prompt, temperature=0.55, max_output_tokens=512)
    if not isinstance(res, dict):
        raise ValueError("Invalid JSON response from LLM for comment reply")
    cat = str(res.get("category") or "positive_story").strip().lower()
    should = bool(res.get("should_reply", True))
    reply = re.sub(r"\s+", " ", str(res.get("reply_de") or "").strip())
    reply = reply.replace("**", "").replace("__", "").strip('"')
    if len(reply) < 15 or len(reply) > 450:
        should = False
    return {"category": cat, "should_reply": should, "reply_de": reply}


def run_comment_reply_bot(*, max_replies: int = 8, dry_run: bool = False) -> dict[str, Any]:
    yt = _load_youtube_client()
    replied_store = _load_json(REPLIED_COMMENTS_JSON, {"replied_ids": {}, "updated_at": ""})
    replied_ids: dict[str, Any] = replied_store.get("replied_ids") or {}
    vid_ctx_map = _load_video_context_map()

    # 1 YT API unit to fetch up to 100 recent threads across the entire channel
    res = yt.commentThreads().list(
        part="snippet,replies",
        allThreadsRelatedToChannelId=CHANNEL_ID,
        maxResults=100,
        order="time",
    ).execute()
    threads = res.get("items", [])

    candidates: list[dict[str, Any]] = []
    for th in threads:
        tid = str(th.get("id") or "")
        vid = str((th.get("snippet") or {}).get("videoId") or "")
        top_cmt = (th.get("snippet") or {}).get("topLevelComment") or {}
        top_snip = top_cmt.get("snippet") or {}
        top_author_cid = str((top_snip.get("authorChannelId") or {}).get("value") or "")
        replies = (th.get("replies") or {}).get("comments", [])

        # Skip if our channel already replied in this thread
        own_replied = any(
            str(((r.get("snippet") or {}).get("authorChannelId") or {}).get("value") or "") == CHANNEL_ID
            for r in replies
        )

        # Case A: Genuine viewer top-level comment
        if top_author_cid and top_author_cid != CHANNEL_ID:
            if not own_replied and tid not in replied_ids:
                txt = str(top_snip.get("textOriginal") or "").strip()
                if txt and not SPAM_URL_RX.search(txt):
                    candidates.append(
                        {
                            "thread_id": tid,
                            "comment_id": str(top_cmt.get("id") or tid),
                            "video_id": vid,
                            "author": str(top_snip.get("authorDisplayName") or "Zuschauer"),
                            "text": txt,
                            "published_at": str(top_snip.get("publishedAt") or ""),
                        }
                    )
        # Case B: Viewer replied under our own pinned prompt thread
        elif top_author_cid == CHANNEL_ID and replies:
            last_rep = replies[-1]
            rep_id = str(last_rep.get("id") or "")
            rep_snip = last_rep.get("snippet") or {}
            rep_author_cid = str((rep_snip.get("authorChannelId") or {}).get("value") or "")
            if rep_author_cid and rep_author_cid != CHANNEL_ID and rep_id not in replied_ids:
                txt = str(rep_snip.get("textOriginal") or "").strip()
                if txt and not SPAM_URL_RX.search(txt):
                    candidates.append(
                        {
                            "thread_id": tid,
                            "comment_id": rep_id,
                            "video_id": vid,
                            "author": str(rep_snip.get("authorDisplayName") or "Zuschauer"),
                            "text": txt,
                            "published_at": str(rep_snip.get("publishedAt") or ""),
                        }
                    )

    print(
        f"=== [BOT 3: COMMENT REPLY] Scanned {len(threads)} threads | Unreplied viewer comments: {len(candidates)} "
        f"(max_replies={max_replies}, dry_run={dry_run}) ===",
        flush=True,
    )

    # Fetch missing video titles in 1 cheap batch call if needed
    missing_vids = sorted({c["video_id"] for c in candidates if c["video_id"] and c["video_id"] not in vid_ctx_map})
    if missing_vids:
        try:
            vr = yt.videos().list(part="snippet", id=",".join(missing_vids[:50])).execute()
            for v in vr.get("items", []):
                vid_ctx_map[v["id"]] = {
                    "title_de": str((v.get("snippet") or {}).get("title") or ""),
                    "pillar": "",
                    "source_motif": "",
                }
        except Exception:
            pass

    feedback_log = _load_json(VIEWER_FEEDBACK_JSON, {"items": [], "counts": {}, "updated_at": ""})
    existing_fb_ids = {str(x.get("comment_id")) for x in feedback_log.get("items", [])}

    posted = 0
    drafts: list[dict[str, Any]] = []
    now_iso = datetime.now(timezone.utc).isoformat()

    for cand in candidates[:max_replies]:
        ctx = vid_ctx_map.get(cand["video_id"], {})
        vtitle = ctx.get("title_de") or cand["video_id"]
        motif = ctx.get("source_motif") or ""
        try:
            res_llm = _draft_german_reply(
                video_title=vtitle,
                story_motif=motif,
                author_name=cand["author"],
                comment_text=cand["text"],
            )
        except Exception as exc:
            print(f"  [Comment Bot] Skip {cand['author']} (LLM err): {exc}", flush=True)
            continue

        cat = res_llm["category"]
        should = res_llm["should_reply"]
        reply_de = res_llm["reply_de"]

        if cand["comment_id"] not in existing_fb_ids:
            feedback_log.setdefault("items", []).append(
                {
                    "comment_id": cand["comment_id"],
                    "video_id": cand["video_id"],
                    "video_title": vtitle,
                    "author": cand["author"],
                    "category": cat,
                    "text": cand["text"][:400],
                    "published_at": cand["published_at"],
                }
            )
            counts = feedback_log.setdefault("counts", {})
            counts[cat] = int(counts.get(cat, 0)) + 1
            existing_fb_ids.add(cand["comment_id"])

        draft_row = {**cand, "video_title": vtitle, "category": cat, "should_reply": should, "reply_de": reply_de}
        drafts.append(draft_row)

        if not should or not reply_de:
            print(f"  [Comment Bot] Skipped ({cat}) {cand['author']}: {cand['text'][:70]}", flush=True)
            if not dry_run:
                replied_ids[cand["comment_id"]] = {"status": f"skipped_{cat}", "at": now_iso}
            continue

        if dry_run:
            print(f"\n  [DRY-RUN | {cat}] {cand['author']} on '{vtitle[:48]}'", flush=True)
            print(f"    Viewer : {cand['text']}", flush=True)
            print(f"    Reply  : {reply_de}", flush=True)
        else:
            try:
                yt.comments().insert(
                    part="snippet",
                    body={
                        "snippet": {
                            "parentId": cand["thread_id"],
                            "textOriginal": reply_de,
                        }
                    },
                ).execute()
                posted += 1
                replied_ids[cand["comment_id"]] = {
                    "thread_id": cand["thread_id"],
                    "video_id": cand["video_id"],
                    "author": cand["author"],
                    "category": cat,
                    "reply_de": reply_de,
                    "at": now_iso,
                }
                print(f"  [Comment Bot] Replied ({cat}) to {cand['author']}: {reply_de[:95]}", flush=True)
                time.sleep(1.2)
            except Exception as exc:
                print(f"  [Comment Bot] Non-fatal post error for {cand['author']}: {exc}", flush=True)

    if not dry_run:
        replied_store["replied_ids"] = replied_ids
        replied_store["updated_at"] = now_iso
        _save_json(REPLIED_COMMENTS_JSON, replied_store)
        feedback_log["updated_at"] = now_iso
        feedback_log["items"] = feedback_log.get("items", [])[-200:]
        _save_json(VIEWER_FEEDBACK_JSON, feedback_log)

    summary = {
        "scanned_threads": len(threads),
        "unreplied_found": len(candidates),
        "posted": posted,
        "dry_run": dry_run,
        "drafts": drafts,
    }
    print(f"=== [BOT 3: DONE] Posted={posted} | Drafted={len(drafts)} | DryRun={dry_run} ===", flush=True)
    return summary


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-replies", type=int, default=8, help="Max viewer replies per run (50 YT units each)")
    ap.add_argument("--dry-run", action="store_true", help="Preview drafted German replies without posting")
    args = ap.parse_args()
    run_comment_reply_bot(max_replies=args.max_replies, dry_run=args.dry_run)
