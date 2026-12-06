"""Stage 7 — YouTube Data API v3 Publisher for Stille Wendungen (German DACH Long-Form).

Key safeguards built in:
  - `notifySubscribers=False` by default (`STORY_NOTIFY_SUBSCRIBERS=0`) so 171 old off-niche subscribers
    are NEVER spammed/notified during channel pivot (prevents early CTR drop!).
  - Strict QC Gate enforcement (blocks upload if score < 80 or blockers > 0).
  - Uploads 16:9 Custom Editorial Thumbnail (`50 units`), assigns Pillar Playlist (`50 units`, cached),
    uploads German `.srt` Captions (`400 units`, toggleable via `STORY_UPLOAD_SRT=1`), posts German
    discussion question comment (`50 units`, graceful catch), and sends Telegram report with Thumbnail photo.
  - Supports `--auth-api` for 1-time local OAuth login -> saves `state/yt_oauth_token.json` & `.b64`.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

from config.settings import (
    DEFAULT_LANGUAGE,
    MADE_FOR_KIDS,
    NOTIFY_SUBSCRIBERS,
    PILLAR_CONFIG,
    PLAYLIST_CACHE_JSON,
    REGISTRY_VIDEOS_JSON,
    STATE_DIR,
    YT_CATEGORY_ID,
)
from scripts.harvest_ideas import mark_seed_used

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube",
    "https://www.googleapis.com/auth/youtube.force-ssl",
]
TOKEN_JSON = STATE_DIR / "yt_oauth_token.json"
TOKEN_B64 = STATE_DIR / "yt_oauth_token.b64"
CLIENT_SECRETS = STATE_DIR / "client_secrets.json"


def _load_youtube_client():
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build

    creds = None
    b64_env = os.environ.get("YT_OAUTH_TOKEN_B64", "").strip()
    if b64_env:
        raw = base64.b64decode(b64_env).decode("utf-8")
        creds = Credentials.from_authorized_user_info(json.loads(raw), SCOPES)
    elif TOKEN_JSON.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_JSON), SCOPES)

    if not creds:
        raise RuntimeError("No YouTube OAuth token found. Run locally: python -m scripts.publish_youtube --auth-api")
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        if TOKEN_JSON.exists() and not b64_env:
            TOKEN_JSON.write_text(creds.to_json(), encoding="utf-8")
    return build("youtube", "v3", credentials=creds)


def run_oauth_login() -> None:
    from google_auth_oauthlib.flow import InstalledAppFlow

    if not CLIENT_SECRETS.exists():
        raise FileNotFoundError(f"Place Google Cloud OAuth client_secrets.json at: {CLIENT_SECRETS}")
    flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_SECRETS), SCOPES)
    creds = flow.run_local_server(port=0, prompt="consent")
    js = creds.to_json()
    TOKEN_JSON.write_text(js, encoding="utf-8")
    TOKEN_B64.write_text(base64.b64encode(js.encode("utf-8")).decode("ascii"), encoding="utf-8")
    print(f"Saved OAuth token: {TOKEN_JSON}")
    print(f"Copy into GitHub Secret YT_OAUTH_TOKEN_B64 from: {TOKEN_B64}")


def load_registry() -> dict[str, Any]:
    if REGISTRY_VIDEOS_JSON.exists():
        try:
            return json.loads(REGISTRY_VIDEOS_JSON.read_text(encoding="utf-8-sig"))
        except Exception:
            pass
    return {"episode_counter": 0, "videos": []}


def save_registry(reg: dict[str, Any]) -> None:
    REGISTRY_VIDEOS_JSON.parent.mkdir(parents=True, exist_ok=True)
    REGISTRY_VIDEOS_JSON.write_text(json.dumps(reg, ensure_ascii=False, indent=2), encoding="utf-8")


def _ensure_playlist(yt, pillar: str) -> str | None:
    pcfg = PILLAR_CONFIG.get(pillar, PILLAR_CONFIG["arbeitsplatz"])
    title = str(pcfg["playlist_title"])
    cache: dict[str, str] = {}
    if PLAYLIST_CACHE_JSON.exists():
        try:
            cache = json.loads(PLAYLIST_CACHE_JSON.read_text(encoding="utf-8-sig"))
        except Exception:
            cache = {}
    if title in cache:
        return cache[title]

    resp = yt.playlists().list(part="snippet", mine=True, maxResults=50).execute()
    for item in resp.get("items", []):
        if (item.get("snippet", {}).get("title") or "").strip().lower() == title.lower():
            cache[title] = item["id"]
            PLAYLIST_CACHE_JSON.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")
            return item["id"]

    created = yt.playlists().insert(
        part="snippet,status",
        body={
            "snippet": {
                "title": title,
                "description": str(pcfg["playlist_desc"]),
                "defaultLanguage": DEFAULT_LANGUAGE,
            },
            "status": {"privacyStatus": "public"},
        },
    ).execute()
    pid = created.get("id")
    if pid:
        cache[title] = pid
        PLAYLIST_CACHE_JSON.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")
    return pid


def notify_telegram(text: str, photo_path: Path | None = None) -> None:
    tok = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    cid = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not (tok and cid):
        return
    try:
        if photo_path and photo_path.exists():
            with open(photo_path, "rb") as fh:
                requests.post(
                    f"https://api.telegram.org/bot{tok}/sendPhoto",
                    data={"chat_id": cid, "caption": text[:1000]},
                    files={"photo": fh},
                    timeout=25,
                )
        else:
            requests.post(
                f"https://api.telegram.org/bot{tok}/sendMessage",
                json={"chat_id": cid, "text": text[:3900]},
                timeout=20,
            )
    except Exception as exc:
        print(f"  [Telegram] Non-fatal notify error: {exc}", flush=True)


def publish_episode(
    job_dir: Path,
    script: dict[str, Any],
    timeline: dict[str, Any],
    description: str,
    mp4_path: Path,
    thumb_path: Path,
    qc: dict[str, Any],
    *,
    backend: str = "dry-run",
    publish_mode: str = "public",
) -> dict[str, Any]:
    if not qc.get("passed"):
        raise RuntimeError(f"QC Gate BLOCKED publish! Score={qc.get('score')} | Blockers={qc.get('blockers')}")

    seo = script.get("seo_aeo") or {}
    tags = [str(t).strip() for t in (seo.get("tags_de") or []) if str(t).strip()][:15]
    pinned_comment = str(seo.get("pinned_comment_de") or "").strip()

    video_id = ""
    video_url = ""
    status = "ready_dry_run"

    if backend == "api":
        from googleapiclient.http import MediaFileUpload

        yt = _load_youtube_client()
        body: dict[str, Any] = {
            "snippet": {
                "title": script["title_de"],
                "description": description,
                "tags": tags,
                "categoryId": YT_CATEGORY_ID,
                "defaultLanguage": DEFAULT_LANGUAGE,
                "defaultAudioLanguage": DEFAULT_LANGUAGE,
            },
            "status": {
                "privacyStatus": "unlisted" if publish_mode == "unlisted" else "public",
                "selfDeclaredMadeForKids": MADE_FOR_KIDS,
                "containsSyntheticMedia": False,
            },
        }
        media = MediaFileUpload(str(mp4_path), mimetype="video/mp4", chunksize=4 * 1024 * 1024, resumable=True)
        # CRITICAL: notifySubscribers=False prevents notifying 171 old off-niche subscribers!
        req = yt.videos().insert(
            part="snippet,status",
            body=body,
            media_body=media,
            notifySubscribers=NOTIFY_SUBSCRIBERS,
        )
        resp = None
        retries = 0
        while resp is None:
            try:
                _st, resp = req.next_chunk()
            except Exception as exc:
                retries += 1
                if retries > 4:
                    raise
                time.sleep(2 ** retries)
                print(f"  [Publish] Upload chunk retry {retries}: {exc}", flush=True)

        video_id = str(resp.get("id", ""))
        video_url = f"https://www.youtube.com/watch?v={video_id}"
        status = f"published_{publish_mode}"
        print(f"  [Publish] Uploaded {video_url} (notifySubscribers={NOTIFY_SUBSCRIBERS})", flush=True)

        # 1. Set Custom 16:9 Editorial Thumbnail (50 units)
        try:
            yt.thumbnails().set(
                videoId=video_id,
                media_body=MediaFileUpload(str(thumb_path), mimetype="image/jpeg"),
            ).execute()
        except Exception as exc:
            print(f"  [Publish] Non-fatal thumbnail error: {exc}", flush=True)

        # 2. Assign Pillar Playlist (50 units)
        try:
            pid = _ensure_playlist(yt, script["pillar"])
            if pid:
                yt.playlistItems().insert(
                    part="snippet",
                    body={
                        "snippet": {
                            "playlistId": pid,
                            "resourceId": {"kind": "youtube#video", "videoId": video_id},
                        }
                    },
                ).execute()
        except Exception as exc:
            print(f"  [Publish] Non-fatal playlist error: {exc}", flush=True)

        # 3. Upload German .SRT Captions for SEO/AEO (400 units; enabled by default)
        if os.environ.get("STORY_UPLOAD_SRT", "1").strip() in ("1", "true", "yes"):
            srt_p = Path(timeline["srt_path"])
            if srt_p.exists():
                try:
                    yt.captions().insert(
                        part="snippet",
                        body={
                            "snippet": {
                                "videoId": video_id,
                                "language": DEFAULT_LANGUAGE,
                                "name": "Deutsch",
                                "isDraft": False,
                            }
                        },
                        media_body=MediaFileUpload(str(srt_p), mimetype="application/octet-stream"),
                    ).execute()
                except Exception as exc:
                    print(f"  [Publish] Non-fatal SRT caption error: {exc}", flush=True)

        # 4. Post German discussion prompt comment (50 units)
        if pinned_comment:
            try:
                yt.commentThreads().insert(
                    part="snippet",
                    body={
                        "snippet": {
                            "videoId": video_id,
                            "topLevelComment": {"snippet": {"textOriginal": f"💬 {pinned_comment}"}},
                        }
                    },
                ).execute()
            except Exception as exc:
                print(f"  [Publish] Non-fatal comment error: {exc}", flush=True)

        # Update persistent state registry
        reg = load_registry()
        reg["episode_counter"] = max(int(reg.get("episode_counter", 0)) + 1, int(script.get("episode_index", 0)) + 1)
        reg.setdefault("videos", []).append(
            {
                "video_id": video_id,
                "url": video_url,
                "published_at": datetime.now(timezone.utc).isoformat(),
                "pillar": script["pillar"],
                "title_de": script["title_de"],
                "thumbnail_hook_de": script["thumbnail_hook_de"],
                "art_style": (script.get("art_style") or {}).get("id"),
                "thumbnail_style": script.get("thumbnail_style"),
                "voice_cast": (script.get("voice_cast") or {}).get("id"),
                "source_motif": script.get("source_motif", ""),
                "duration_sec": qc.get("duration_sec"),
                "qc_score": qc.get("score"),
                "notify_subscribers": NOTIFY_SUBSCRIBERS,
            }
        )
        save_registry(reg)
        mark_seed_used(str(script.get("seed_id", "")), video_id=video_id)

    summary_msg = (
        f"🎙️ Stille Wendungen ({status})\n"
        f"📌 {script['title_de']}\n"
        f"🖼️ Hook: {script['thumbnail_hook_de']} | Style: {script['thumbnail_style']}\n"
        f"⏱️ {qc.get('duration_sec', 0) / 60:.1f} min | QC: {qc.get('score')}/100 | LUFS: {qc.get('lufs')}\n"
        f"🔕 Notify old subs: {NOTIFY_SUBSCRIBERS}\n"
        f"🔗 {video_url or str(mp4_path)}"
    )
    notify_telegram(summary_msg, photo_path=thumb_path)
    return {"status": status, "video_id": video_id, "video_url": video_url}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--auth-api", action="store_true", help="Run one-time local YouTube OAuth flow")
    args = ap.parse_args()
    if args.auth_api:
        run_oauth_login()
