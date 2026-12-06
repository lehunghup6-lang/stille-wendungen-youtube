"""Stage 8 — YouTube Analytics Self-Optimizer (1-2 API Units/Day).

Pulls views/likes/comments in batch (50 videos = 1 unit!) from published registry -> ranks winning
Pillars, Art Styles, Thumbnail Styles, and Voice Casts into `state/growth_insights.json`.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from typing import Any

from config.settings import GROWTH_INSIGHTS_JSON
from scripts.publish_youtube import _load_youtube_client, load_registry, save_registry

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


def sync_analytics() -> dict[str, Any]:
    yt = _load_youtube_client()
    ch_resp = yt.channels().list(part="snippet,statistics", mine=True).execute()
    ch_items = ch_resp.get("items", [])
    if ch_items:
        ch = ch_items[0]
        print(
            f"  [Analytics] YouTube OAuth OK -> {ch.get('id')} | "
            f"{ch.get('snippet', {}).get('title')} ({ch.get('snippet', {}).get('customUrl')}) | "
            f"subs={ch.get('statistics', {}).get('subscriberCount')}",
            flush=True,
        )

    reg = load_registry()
    videos = [v for v in reg.get("videos", []) if v.get("video_id")]
    if not videos:
        print("  [Analytics] No published videos yet (auth verified cleanly).", flush=True)
        return {}

    by_id = {v["video_id"]: v for v in videos}
    ids = list(by_id.keys())

    for i in range(0, len(ids), 50):
        batch = ids[i : i + 50]
        resp = yt.videos().list(part="statistics", id=",".join(batch)).execute()
        for item in resp.get("items", []):
            vid = item.get("id")
            st = item.get("statistics") or {}
            if vid in by_id:
                by_id[vid]["views"] = int(st.get("viewCount") or 0)
                by_id[vid]["likes"] = int(st.get("likeCount") or 0)
                by_id[vid]["comments"] = int(st.get("commentCount") or 0)

    save_registry(reg)

    def _rank(field: str) -> list[dict[str, Any]]:
        buckets: dict[str, list[float]] = {}
        for v in videos:
            k = str(v.get(field) or "unknown")
            score = v.get("views", 0) + 25 * v.get("likes", 0) + 60 * v.get("comments", 0) + 0.5 * v.get("qc_score", 0)
            buckets.setdefault(k, []).append(float(score))
        ranked = [
            {"key": k, "count": len(vals), "avg_composite": round(sum(vals) / len(vals), 1)}
            for k, vals in buckets.items()
        ]
        ranked.sort(key=lambda r: r["avg_composite"], reverse=True)
        return ranked

    insights = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "total_videos": len(videos),
        "total_views": sum(v.get("views", 0) for v in videos),
        "by_pillar": _rank("pillar"),
        "by_thumbnail_style": _rank("thumbnail_style"),
        "by_art_style": _rank("art_style"),
        "by_voice_cast": _rank("voice_cast"),
    }
    GROWTH_INSIGHTS_JSON.write_text(json.dumps(insights, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"  [Analytics] Synced {len(videos)} videos (total views={insights['total_views']}).", flush=True)
    return insights


if __name__ == "__main__":
    sync_analytics()
