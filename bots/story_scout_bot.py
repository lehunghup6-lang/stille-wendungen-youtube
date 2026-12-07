"""BOT #1 — Autonomous Multi-Channel High-View Audio Outlier Scout & Cultural Transcreation Bot.

Zero YouTube Data API v3 quota! Strictly complies with `youtube-channel-factory` Weekly Outlier Radar v2:
  1. Layer 1A (Watchlist RSS + Deep Top-View Catalog Mining):
     - Scans 33-48 verified high-view storytelling channels (DE Hörgeschichten + VN Audio Drama + EN Karma Stories)
       via public Atom RSS (`0` quota) + rotating deep `yt-dlp --flat-playlist` top-view scans.
     - Measures `Outlier Ratio = views / max(channel_median, 1500)` & filters for real narrative winners.
  2. Layer 1B (Weekly Auto-Discovery of New Breakout Channels):
     - Rotates search queries weekly (`0` quota), verifies live Atom RSS, promotes up to 5 new channels/week
       (capped at <= 48 channels so watchlist stays fresh & high-signal).
  3. Layer 2 (Pre-YouTube Reddit Radar):
     - Monitors DE & EN conflict subreddits (r/ProRevenge, r/BestofRedditorUpdates, r/AITAH,
       r/MaliciousCompliance, r/Beichtstuhl, r/luftablassen).
  4. Anti-Copy Structural Mining + AI Viral Gate (>= 82/100) + 3-Layer Dedup:
     - Extracts public description & auto-caption plot skeleton (when available) on top outliers,
       DISCARDS all source prose (NEVER copies or verbatim-translates — 0% Reused Content / Copyright risk!),
       and distills a 100% original German DACH 5-Act Story Blueprint grounded in German institutions
       (Notar, Betriebsrat, Grundbuchamt, Amtsgericht, Hausverwaltung).
     - Only admits blueprints scoring `viral_score >= 82/100` that pass Safety/COPPA + 3-Layer Dedup!

Usage:
  python -m bots.story_scout_bot --scout --discover-channels --max-new 10
"""
from __future__ import annotations

import argparse
import json
import math
import re
import statistics
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus

import requests

from config.settings import (
    AD_UNSAFE_TERMS,
    CHANNEL_WATCHLIST_JSON,
    HOOK_ARCHETYPES,
    PILLAR_ORDER,
    REGISTRY_VIDEOS_JSON,
    SCOUT_REPORT_JSON,
    STORY_BANK_JSON,
)
from engine.dedup_store import is_duplicate
from engine.gemini_client import call_gemini_json
from scripts.harvest_ideas import load_story_bank, save_story_bank

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"

NEWS_CHANNEL_RX = re.compile(
    r"(?:\bard\b|\bzdf\b|\bwdr\b|\bndr\b|\bmdr\b|\bswr\b|\bbr24\b|tagesschau|hessenschau|marktcheck|"
    r"\bvtv\b|\bhtv\b|\bbbc\b|\bcnn\b|\bnews\b|nachrichten|aktuelle stunde|spiegel tv|stern tv)",
    re.IGNORECASE,
)

# Filter out supernatural/horror/fantasy/sleep-history/clickbait topics that break our realistic DACH drama brand
OFF_NICHE_RX = re.compile(
    r"(?:trùng sinh|xuyên không|tu tiên|linh dị|ma quỷ|cương thi|tổng tài ác ma|hệ thống|dị năng|"
    r"mittelalter|wikinger|pharao|hypnose|schlafmusik|einschlafmusik|regen geräusche|asmr|"
    r"horror|ghost|demon|vampire|zombie|murder|serial killer|true crime|bloodbath|#shorts|compilation|"
    r"3 hours|5 hours|10 hours|marathon|mới nghe|cười bể bụng|tiên hiệp|huyền huyễn|mạt thế)",
    re.IGNORECASE,
)

# Positive signal keywords indicating realistic high-RPM family/workplace/inheritance/karma human drama
STORY_SIGNAL_RX = re.compile(
    r"(?:erbe|testament|notar|chef|kündigung|beförderung|kolleg|firma|büro|schwiegermutter|ehe|scheidung|"
    r"wohnung|haus|vermieter|nachbar|konto|schulden|anwalt|gericht|familie|bruder|schwester|vater|mutter|"
    r"karma|rache|hochzeit|million|euro|bank|vertrag|geheimnis|lüge|verrat|demütig|"
    r"mẹ chồng|nàng dâu|thừa kế|tài sản|ly hôn|ngoại tình|công sở|sếp|sa thải|chủ tịch|báo thù|trả đũa|"
    r"gia đình|em dâu|chị gái|tiền|vàng|nhà đất|hàng xóm|phản bội|nhân quả|chuyện đời|"
    r"boss|fired|hr|promotion|inheritance|will|estate|notary|lawyer|mother-in-law|husband|wife|divorce|"
    r"neighbor|landlord|property|credit|debt|revenge|karma|wedding|family|company|client|account)",
    re.IGNORECASE,
)


def load_watchlist() -> dict[str, Any]:
    if CHANNEL_WATCHLIST_JSON.exists():
        return json.loads(CHANNEL_WATCHLIST_JSON.read_text(encoding="utf-8-sig"))
    return {"max_channels": 48, "channels": [], "reddit_feeds": [], "discovery_queries": []}


def save_watchlist(wl: dict[str, Any]) -> None:
    wl["updated_at"] = datetime.now(timezone.utc).isoformat()
    CHANNEL_WATCHLIST_JSON.parent.mkdir(parents=True, exist_ok=True)
    CHANNEL_WATCHLIST_JSON.write_text(json.dumps(wl, ensure_ascii=False, indent=2), encoding="utf-8")


def _all_known_texts(bank: list[dict[str, Any]]) -> tuple[list[str], set[str]]:
    texts = [str(x.get("conflict_motif", "")) for x in bank]
    seen_vids = {str(x.get("source_video_id", "")).strip() for x in bank if x.get("source_video_id")}
    if REGISTRY_VIDEOS_JSON.exists():
        try:
            reg = json.loads(REGISTRY_VIDEOS_JSON.read_text(encoding="utf-8-sig"))
            for v in reg.get("videos", []):
                texts.append(str(v.get("title_de", "")))
                texts.append(str(v.get("source_motif", "")))
        except Exception:
            pass
    return [t for t in texts if t.strip()], seen_vids


def _is_relevant_story_title(title: str) -> bool:
    t = (title or "").strip()
    if len(t) < 22 or OFF_NICHE_RX.search(t):
        return False
    return bool(STORY_SIGNAL_RX.search(t))


def scan_channel_rss_outliers(ch: dict[str, Any]) -> list[dict[str, Any]]:
    """Zero-quota Atom RSS scan returning high-view outlier candidates for 1 channel."""
    cid = str(ch.get("channel_id") or "").strip()
    if not cid or not ch.get("active", True):
        return []
    ns = {"atom": "http://www.w3.org/2005/Atom", "media": "http://search.yahoo.com/mrss/"}
    try:
        r = requests.get(
            f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}",
            headers={"User-Agent": UA},
            timeout=12,
        )
        if r.status_code != 200:
            return []
        root = ET.fromstring(r.text)
        entries: list[dict[str, Any]] = []
        for ent in root.findall("atom:entry", ns):
            title = (ent.findtext("atom:title", "", ns) or "").strip()
            vid = (ent.findtext("{http://www.youtube.com/xml/schemas/2015}videoId", "") or "").strip()
            pub = (ent.findtext("atom:published", "", ns) or "").strip()
            desc = (ent.findtext("media:group/media:description", "", ns) or "").strip()
            stat = ent.find("media:group/media:community/media:statistics", ns)
            views = int(stat.attrib.get("views", "0")) if stat is not None else 0
            if title and vid:
                entries.append(
                    {
                        "video_id": vid,
                        "title": title,
                        "description": desc[:900],
                        "views": views,
                        "published": pub,
                        "channel_id": cid,
                        "channel_name": ch.get("name", cid),
                        "group": ch.get("group", "de_story"),
                    }
                )
        if not entries:
            return []
        med = statistics.median([e["views"] for e in entries]) if entries else 1500
        hits: list[dict[str, Any]] = []
        for e in entries:
            if not _is_relevant_story_title(e["title"]):
                continue
            ratio = e["views"] / max(med, 1500)
            # Keep true outliers (>= 1.45x channel median) OR proven high-view winners (>= 20,000 views)
            if (ratio >= 1.45 and e["views"] >= 5000) or e["views"] >= 20000:
                e["channel_median"] = int(med)
                e["outlier_ratio"] = round(ratio, 2)
                e["rank_score"] = round(ratio * math.log10(max(100, e["views"])), 2)
                hits.append(e)
        return hits
    except Exception:
        return []


def scan_channel_deep_ytdlp(ch: dict[str, Any], limit: int = 35) -> list[dict[str, Any]]:
    """Deep 0-quota MOST-POPULAR + top-view catalog scan via `yt-dlp --flat-playlist`."""
    cid = str(ch.get("channel_id") or "").strip()
    if not cid or not ch.get("active", True):
        return []
    # Scan Popular videos first (all-time highest-view viral story scripts!), fallback to recent videos tab
    urls_to_try = [
        f"https://www.youtube.com/channel/{cid}/videos?view=0&sort=p",
        f"https://www.youtube.com/channel/{cid}/videos",
    ]
    entries: list[dict[str, Any]] = []
    for url in urls_to_try:
        try:
            res = subprocess.run(
                [
                    "yt-dlp",
                    "--flat-playlist",
                    "--dump-single-json",
                    "--playlist-end",
                    str(limit),
                    "--no-warnings",
                    "--quiet",
                    url,
                ],
                capture_output=True,
                text=True,
                timeout=32,
            )
            if res.returncode == 0 and res.stdout.strip():
                data = json.loads(res.stdout)
                got = data.get("entries") or []
                if got:
                    entries = got
                    break
        except Exception:
            continue
    if not entries:
        return []
    try:
        views_all = [int(x.get("view_count") or 0) for x in entries if x.get("view_count")]
        med = statistics.median(views_all) if views_all else 5000
        hits: list[dict[str, Any]] = []
        for x in entries:
            title = str(x.get("title") or "").strip()
            vid = str(x.get("id") or "").strip()
            views = int(x.get("view_count") or 0)
            dur = float(x.get("duration") or 0)
            if not (title and vid) or views < 18000:
                continue
            if dur and (dur < 300 or dur > 5400):  # Focus on 5-90 min storytelling episodes
                continue
            if not _is_relevant_story_title(title):
                continue
            ratio = views / max(med, 1500)
            if ratio >= 1.25 or views >= 40000:
                hits.append(
                    {
                        "video_id": vid,
                        "title": title,
                        "description": str(x.get("description") or "")[:900],
                        "views": views,
                        "channel_median": int(med),
                        "outlier_ratio": round(ratio, 2),
                        "rank_score": round(max(1.2, ratio) * math.log10(max(100, views)), 2),
                        "channel_id": cid,
                        "channel_name": ch.get("name", cid),
                        "group": ch.get("group", "de_story"),
                    }
                )
        hits.sort(key=lambda h: (h["views"], h["rank_score"]), reverse=True)
        return hits[:5]
    except Exception:
        return []


def fetch_public_caption_outline(video_id: str, group: str) -> str:
    """Optional best-effort public subtitle fetch via yt-dlp to understand the plot twist structure.

    NOTE: Excerpt is used ONLY in memory to extract abstract 5-Act dramatic structure and is
    IMMEDIATELY discarded — NEVER saved, quoted, or translated verbatim!
    """
    lang_pref = "de,de-DE,en" if group == "de_story" else ("vi,en" if group == "vn_audio" else "en,de")
    with tempfile.TemporaryDirectory() as td:
        out_tpl = str(Path(td) / "%(id)s.%(ext)s")
        try:
            subprocess.run(
                [
                    "yt-dlp",
                    "--skip-download",
                    "--write-auto-subs",
                    "--write-subs",
                    "--sub-langs",
                    lang_pref,
                    "--sub-format",
                    "vtt",
                    "--no-warnings",
                    "--quiet",
                    "-o",
                    out_tpl,
                    f"https://www.youtube.com/watch?v={video_id}",
                ],
                capture_output=True,
                timeout=18,
            )
            vtts = sorted(Path(td).glob("*.vtt"))
            if not vtts:
                return ""
            raw = vtts[0].read_text(encoding="utf-8", errors="ignore")
            # Strip VTT timestamps & inline tags, deduplicate rolling captions
            lines: list[str] = []
            seen_ln: set[str] = set()
            for ln in raw.splitlines():
                s = re.sub(r"<[^>]+>", "", ln).strip()
                if not s or s.startswith(("WEBVTT", "Kind:", "Language:")) or "-->" in s or s.isdigit():
                    continue
                if s not in seen_ln:
                    seen_ln.add(s)
                    lines.append(s)
            full_txt = " ".join(lines)
            if len(full_txt) <= 3400:
                return full_txt
            # Capture rich 4-point dramatic arc (Setup + Escalation + Climax + Payoff) from real high-view scripts!
            q1 = len(full_txt) // 3
            q2 = (len(full_txt) * 2) // 3
            return (
                f"[SETUP] {full_txt[:950]} ... "
                f"[ESCALATION] {full_txt[q1 - 380 : q1 + 380]} ... "
                f"[CLIMAX] {full_txt[q2 - 380 : q2 + 380]} ... "
                f"[PAYOFF] {full_txt[-950:]}"
            )
        except Exception:
            return ""


def scan_reddit_high_signal(feeds: list[str]) -> list[dict[str, Any]]:
    hits: list[dict[str, Any]] = []
    for url in feeds:
        try:
            r = requests.get(url, headers={"User-Agent": "StilleWendungenScout/2.0"}, timeout=12)
            if r.status_code != 200:
                continue
            children = ((r.json().get("data") or {}).get("children") or [])
            for item in children[:6]:
                d = item.get("data") or {}
                if d.get("over_18"):
                    continue
                title = str(d.get("title") or "").strip()
                score = int(d.get("score") or 0)
                body = str(d.get("selftext") or "").strip()
                if score < 350 or len(title) < 24 or OFF_NICHE_RX.search(title):
                    continue
                sub = str(d.get("subreddit") or "reddit")
                hits.append(
                    {
                        "video_id": f"reddit_{d.get('id', '')}",
                        "title": title[:180],
                        "description": body[:1200],
                        "views": score * 25,
                        "outlier_ratio": round(min(6.0, score / 400.0), 2),
                        "rank_score": round(math.log10(max(100, score * 25)) * 1.8, 2),
                        "channel_name": f"r/{sub}",
                        "group": "reddit",
                    }
                )
        except Exception:
            continue
    return hits


def discover_new_channels(wl: dict[str, Any], max_promote: int = 5) -> list[dict[str, Any]]:
    """Weekly Layer 1B discovery: rotate 4 search queries (0 API quota) & promote breakout channels."""
    queries = wl.get("discovery_queries") or []
    if not queries:
        return []
    existing_ids = {c["channel_id"] for c in wl.get("channels", [])}
    max_cap = int(wl.get("max_channels", 48))
    if len(existing_ids) >= max_cap:
        print(f"  [Scout Discover] Watchlist already at cap ({len(existing_ids)}/{max_cap}).", flush=True)
        return []

    week_num = datetime.now(timezone.utc).isocalendar().week
    batch = [queries[(week_num * 4 + i) % len(queries)] for i in range(min(4, len(queries)))]
    candidates: dict[str, dict[str, Any]] = {}
    for row in batch:
        grp, q = row["group"], row["q"]
        try:
            r = requests.get(
                f"https://www.youtube.com/results?search_query={quote_plus(q)}",
                headers={"User-Agent": UA, "Accept-Language": "de-DE,de;q=0.9,en;q=0.8"},
                timeout=15,
            )
            m = re.search(r"var ytInitialData = (\{.*?\});</script>", r.text, re.S)
            if not m:
                continue
            for vm in re.finditer(
                r'"videoRenderer":\{.*?"ownerText":\{"runs":\[\{"text":"([^"]+)","navigationEndpoint":\{.*?"browseId":"(UC[a-zA-Z0-9_-]{22})"',
                m.group(1),
            ):
                cname, cid = vm.group(1), vm.group(2)
                if NEWS_CHANNEL_RX.search(cname):
                    continue
                if cid not in existing_ids and cid not in candidates:
                    candidates[cid] = {"channel_id": cid, "name": cname, "group": grp, "active": True}
        except Exception:
            continue

    promoted: list[dict[str, Any]] = []
    ns = {"atom": "http://www.w3.org/2005/Atom", "media": "http://search.yahoo.com/mrss/"}
    for cid, meta in candidates.items():
        if len(promoted) >= max_promote or len(existing_ids) + len(promoted) >= max_cap:
            break
        try:
            rr = requests.get(f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}", headers={"User-Agent": UA}, timeout=10)
            if rr.status_code != 200:
                continue
            root = ET.fromstring(rr.text)
            relevant_views = []
            for ent in root.findall("atom:entry", ns):
                title = (ent.findtext("atom:title", "", ns) or "").strip()
                stat = ent.find("media:group/media:community/media:statistics", ns)
                v = int(stat.attrib.get("views", "0")) if stat is not None else 0
                if _is_relevant_story_title(title):
                    relevant_views.append(v)
            if len(relevant_views) >= 3 and max(relevant_views) >= 25000:
                meta["verified_top_views"] = max(relevant_views)
                meta["discovered_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%d")
                wl.setdefault("channels", []).append(meta)
                promoted.append(meta)
                print(f"  [Scout Discover] +Promoted [{meta['group']}] {meta['name']} ({cid}, top={meta['verified_top_views']:,} views)", flush=True)
        except Exception:
            continue

    if promoted:
        save_watchlist(wl)
    return promoted


def _transcreate_outliers_to_blueprints(
    outliers: list[dict[str, Any]],
    known_texts: list[str],
    *,
    max_new: int = 10,
) -> list[dict[str, Any]]:
    """Transform high-view outlier plot engines into 100% original German DACH Story Blueprints (>= 82 Viral Gate)."""
    if not outliers:
        return []

    hook_ids = [h["id"] for h in HOOK_ARCHETYPES]
    avoid_block = "\n".join(f"- {t[:115]}" for t in known_texts[-35:])

    items_block = []
    for idx, o in enumerate(outliers[:12]):
        outline = (o.get("caption_outline") or o.get("description") or "").strip()[:1600]
        items_block.append(
            f"[{idx}] Source={o['channel_name']} ({o['group']}) | Views={o['views']:,} ({o['outlier_ratio']}x) | ID={o['video_id']}\n"
            f"    Title: {o['title']}\n"
            f"    Story Arc Clues: {outline if outline else '(title only)'}"
        )

    prompt = f"""
Du bist Chef-Dramaturg und YouTube-Wachstumsstratege für den deutschsprachigen Hörgeschichten-Kanal "Stille Wendungen" (Zielgruppe: Deutschland, Österreich, Schweiz, 35–65 Jahre — Stil emotionaler Alltags-, Familien- und Lebensgeschichten wie die erfolgreichsten Hörbuch- und Erzählkanäle).

AUFGABE:
Unten findest du bewiesene High-View-Outlier-Videos (oft 50.000 bis 1.000.000+ Aufrufe) samt ihrer echten Handlungsbögen.
STRENGE URHEBERRECHTS- & ANTI-AI-REGEL (YPP-KONFORM):
- NIEMALS Texte kopieren oder wörtlich übersetzen!
- Übernimm aber den BEWIESENEN EMOTIONALEN KONFLIKT-MOTOR & ÜBERRASCHUNGS-TWIST der erfolgreichsten Geschichten (z. B. unterschätzte alte Mutter, herablassende Schwiegermutter, heimlich vermögender bescheidener Mensch, verratene Ehefrau, treuer Angestellter der still den wahren Beweis in der Hand hält) und verwandle ihn in ein ZU 100 % EIGENSTÄNDIGES deutsches Alltagsdrama (München, Hamburg, Wien, Zürich, Köln, Dresden, Graz) für die ICH-ERZÄHLUNG!
- Wende die "4-Achsen-Transformation" an (neue Figuren, neuer Ort, lebensnahe deutsche Details, eigenständige Formulierung).
- STRENG VERBOTEN: Trockener IT-/Software-/Technik-Jargon (KEIN SAP, ERP, CAN-Bus, Server-Log, Konzernrevision!). Die Konflikte müssen HERZ, FAMILIE, EHRE, VERTRAUEN UND ECHTE MENSCHLICHE EMOTIONEN treffen!

BEWIESENE OUTLIER-INSPIRATIONEN:
{chr(10).join(items_block)}

BEREITS VORHANDENE MOTIVE (STRICTLY VERMEIDEN — KEINE DUPLIKATE):
{avoid_block}

BEWERTUNG (AI VIRAL GATE 0–100):
Bewerte jedes neue deutsche Konzept ehrlich von 0 bis 100 nach:
- Hook-Spannung in den ersten 15 Sekunden (0-25)
- DACH-Lebensnähe & juristische Plausibilität (0-25)
- Unerwartete, befriedigende & 100 % legale Wendung (0-25)
- Werbefreundlichkeit (keine Gewalt, kein Blut, keine Politik, kein Fantasy/Horror, kein Kinderthema) (0-25)

VERWENDE NUR DIESE PILLARS: {PILLAR_ORDER}
VERWENDE NUR DIESE HOOK_ARCHETYPES: {hook_ids}

Gib EXAKT dieses JSON zurück:
{{
  "blueprints": [
    {{
      "source_index": 0,
      "pillar": "familie_erbe",
      "hook_archetype": "the_hidden_document",
      "viral_score": 89,
      "ad_safe": true,
      "conflict_motif": "Ein prägnanter, zu 100 % neu geschriebener deutscher Konflikt-Satz (60-180 Zeichen) mit klarer Ungerechtigkeit und legaler Wendung.",
      "twist_mechanism": "Konkreter legaler Wendepunkt (z. B. Grundbuch-Eintragung / Betriebsrat-Protokoll / Original-Kaufvertrag).",
      "plot_beats_5act": [
        "Akt 1: Ausgangslage & konkrete Demütigung (Cold Open)",
        "Akt 2: Eskalation & Arroganz der Gegenseite",
        "Akt 3: Ruhige Recherche & das verborgene Beweisstück",
        "Akt 4: Der entscheidende Termin & die kluge, legale Wendung",
        "Akt 5: Nachspiel, Konsequenzen & persönliche Einordnung des Erzählers"
      ]
    }}
  ]
}}
"""
    res = call_gemini_json(prompt, temperature=0.78, max_output_tokens=6144)
    rows = res.get("blueprints") if isinstance(res, dict) else []
    if not isinstance(rows, list):
        return []

    accepted: list[dict[str, Any]] = []
    now_iso = datetime.now(timezone.utc).isoformat()
    for row in rows:
        if len(accepted) >= max_new:
            break
        try:
            vscore = int(row.get("viral_score") or 0)
        except Exception:
            vscore = 0
        if vscore < 82 or not row.get("ad_safe", True):
            continue
        pillar = str(row.get("pillar") or "").strip()
        motif = re.sub(r"\s+", " ", str(row.get("conflict_motif") or "").strip())
        if pillar not in PILLAR_ORDER or len(motif) < 45:
            continue
        low_m = motif.lower()
        if any(bad in low_m for bad in AD_UNSAFE_TERMS) or OFF_NICHE_RX.search(motif):
            continue
        dup, _reason = is_duplicate(motif, known_texts, threshold=0.72)
        if dup:
            continue

        s_idx = int(row.get("source_index") or 0)
        src = outliers[s_idx] if 0 <= s_idx < len(outliers) else outliers[0]
        hook_arch = str(row.get("hook_archetype") or hook_ids[0]).strip()
        if hook_arch not in hook_ids:
            hook_arch = hook_ids[len(accepted) % len(hook_ids)]
        beats = [str(b).strip() for b in (row.get("plot_beats_5act") or []) if str(b).strip()][:5]

        entry = {
            "id": f"scout_{int(datetime.now(timezone.utc).timestamp())}_{len(accepted)}",
            "pillar": pillar,
            "source": f"scout_outlier:{src['group']}",
            "source_channel": src["channel_name"],
            "source_video_id": src["video_id"],
            "source_views": src["views"],
            "outlier_ratio": src["outlier_ratio"],
            "viral_score": vscore,
            "hook_archetype": hook_arch,
            "twist_mechanism": str(row.get("twist_mechanism") or "").strip()[:220],
            "plot_beats_5act": beats,
            "conflict_motif": motif,
            "status": "new",
            "added_at": now_iso,
        }
        accepted.append(entry)
        known_texts.append(motif)

    return accepted


def run_story_scout(
    *,
    discover: bool = False,
    deep_channels: int = 4,
    fetch_captions: bool = True,
    max_new: int = 10,
) -> dict[str, Any]:
    wl = load_watchlist()
    promoted: list[dict[str, Any]] = []
    if discover:
        print("=== [BOT 1: STORY SCOUT] Running weekly breakout channel discovery (0 YT API quota)... ===", flush=True)
        promoted = discover_new_channels(wl, max_promote=5)

    channels = [c for c in wl.get("channels", []) if c.get("active", True)]
    print(f"=== [BOT 1: STORY SCOUT] Scanning {len(channels)} verified audio channels (Atom RSS, 0 quota)... ===", flush=True)
    bank = load_story_bank()
    known_texts, seen_vids = _all_known_texts(bank)

    all_hits: list[dict[str, Any]] = []
    rss_ok_channels = 0
    for ch in channels:
        hits = scan_channel_rss_outliers(ch)
        if hits:
            rss_ok_channels += 1
            all_hits.extend(hits)

    # Rotating deep catalog scrape via yt-dlp on subset of channels for evergreen high-view winners
    if deep_channels > 0 and channels:
        week_offset = datetime.now(timezone.utc).timetuple().tm_yday
        deep_subset = [channels[(week_offset + i * 5) % len(channels)] for i in range(min(deep_channels, len(channels)))]
        print(f"  [Scout] Deep-scanning top videos on {len(deep_subset)} rotating channels via yt-dlp...", flush=True)
        for ch in deep_subset:
            all_hits.extend(scan_channel_deep_ytdlp(ch, limit=25))

    # Layer 2: Reddit DE + EN conflict feeds
    reddit_hits = scan_reddit_high_signal(wl.get("reddit_feeds") or [])
    all_hits.extend(reddit_hits)

    # Deduplicate candidate videos by video_id & exclude already-mined source videos
    uniq_hits: dict[str, dict[str, Any]] = {}
    for h in all_hits:
        vid = str(h.get("video_id") or "")
        if not vid or vid in seen_vids:
            continue
        if vid not in uniq_hits or h["rank_score"] > uniq_hits[vid]["rank_score"]:
            uniq_hits[vid] = h

    # Balance across groups (de_story, vn_audio, en_story, reddit) so we mine the best of all worlds
    ranked = sorted(uniq_hits.values(), key=lambda x: x["rank_score"], reverse=True)
    selected_outliers: list[dict[str, Any]] = []
    per_group: dict[str, int] = {}
    for h in ranked:
        g = h["group"]
        if per_group.get(g, 0) >= 4:
            continue
        per_group[g] = per_group.get(g, 0) + 1
        selected_outliers.append(h)
        if len(selected_outliers) >= 12:
            break

    print(
        f"  [Scout] Found {len(uniq_hits)} fresh outlier videos across {rss_ok_channels} active channels + Reddit. "
        f"Selected top {len(selected_outliers)} for structural plot mining.",
        flush=True,
    )

    # Fetch public caption structure excerpts on top 6 YouTube outliers (in-memory only, never stored!)
    captions_fetched = 0
    if fetch_captions:
        for o in selected_outliers:
            if captions_fetched >= 6:
                break
            if o["group"] == "reddit" or str(o["video_id"]).startswith("reddit_"):
                continue
            cap = fetch_public_caption_outline(o["video_id"], o["group"])
            if cap:
                o["caption_outline"] = cap
                captions_fetched += 1
        print(f"  [Scout] Extracted in-memory plot beat captions from {captions_fetched} top YouTube outliers.", flush=True)

    # Transform into 100% original German DACH Story Blueprints passing Viral Gate (>= 82/100) + 3-Layer Dedup
    new_blueprints = _transcreate_outliers_to_blueprints(selected_outliers, known_texts, max_new=max_new)
    if new_blueprints:
        bank.extend(new_blueprints)
        # Keep unused seeds prioritized by viral_score descending so best stories publish first!
        save_story_bank(bank)

    pillar_counts = {p: sum(1 for x in bank if x.get("pillar") == p and x.get("status") == "new") for p in PILLAR_ORDER}
    report = {
        "run_at_utc": datetime.now(timezone.utc).isoformat(),
        "watchlist_channels": len(channels),
        "new_channels_promoted": [c["name"] for c in promoted],
        "unique_outliers_found": len(uniq_hits),
        "captions_mined": captions_fetched,
        "new_blueprints_added": len(new_blueprints),
        "total_bank_size": len(bank),
        "unused_by_pillar": pillar_counts,
        "top_added_samples": [
            {
                "id": b["id"],
                "pillar": b["pillar"],
                "viral_score": b["viral_score"],
                "source_channel": b["source_channel"],
                "source_views": b["source_views"],
                "conflict_motif": b["conflict_motif"],
            }
            for b in new_blueprints[:6]
        ],
    }
    SCOUT_REPORT_JSON.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"=== [BOT 1: STORY SCOUT DONE] Added {len(new_blueprints)} high-score DACH blueprints (>=82 Viral Gate) | "
        f"Unused bank: {pillar_counts} ===",
        flush=True,
    )
    return report


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Stille Wendungen — Multi-Channel High-View Audio Outlier Scout Bot")
    ap.add_argument("--scout", action="store_true", help="Scan watchlist + Reddit and add high-score DACH blueprints")
    ap.add_argument("--discover-channels", action="store_true", help="Discover and promote new breakout storytelling channels")
    ap.add_argument("--deep-channels", type=int, default=4, help="Number of rotating channels for deep yt-dlp scan")
    ap.add_argument("--no-captions", action="store_true", help="Skip yt-dlp public caption structural mining")
    ap.add_argument("--max-new", type=int, default=10, help="Max new blueprints to add per run")
    args = ap.parse_args()

    if args.scout or args.discover_channels:
        run_story_scout(
            discover=args.discover_channels,
            deep_channels=args.deep_channels,
            fetch_captions=not args.no_captions,
            max_new=args.max_new,
        )
    else:
        wl = load_watchlist()
        print(f"Watchlist loaded: {len(wl.get('channels', []))} channels across DE/VN/EN.")
