"""Stage 1 — Zero-Quota Story Idea Harvester & Multi-Year Conflict Bank (VN Audio RSS + Reddit + Seed Bank).

Combines:
  1. 24 battle-tested DACH high-converting conflict motifs pre-seeded across all 4 Pillars (ready Day 1!).
  2. Zero-Quota YouTube Atom RSS Outlier Scanner monitoring Vietnamese storytelling channels (e.g. Phù Thuỷ Audio)
     to mine proven plot conflict hooks (NEVER copying scripts — only distilling abstract conflict motifs!).
  3. Zero-Quota Reddit storytelling feeds (r/ProRevenge, r/BestofRedditorUpdates, r/AITAH).
  4. Perpetual Gemini Auto-Refill whenever any Pillar drops below 4 unused ideas, filtered by 3-Layer Dedup!
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

from config.settings import PILLAR_ORDER, REGISTRY_VIDEOS_JSON, STORY_BANK_JSON, VN_WATCHLIST_JSON
from engine.dedup_store import is_duplicate
from engine.gemini_client import call_gemini_json

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

UA = "StilleWendungenIdeaRadar/1.0 (https://github.com/lehunghup6-lang)"

INITIAL_SEEDS: list[dict[str, Any]] = [
    # Pillar 1: arbeitsplatz (Büro, Karriere & Stille Gerechtigkeit)
    {"id": "seed_arb_01", "pillar": "arbeitsplatz", "source": "vn_audio_motif", "conflict_motif": "Eine neidische Kollegin schreddert absichtlich meine Beförderungsakte vor dem Vorstandsgespräch – doch sie ahnt nicht, dass eine digitale Prüfspur existiert und der neue Geschäftsführer mich seit Jahren kennt."},
    {"id": "seed_arb_02", "pillar": "arbeitsplatz", "source": "vn_audio_motif", "conflict_motif": "Mein Abteilungsleiter präsentiert meinen sechs Monate lang ausgearbeiteten Jahresbericht als seine eigene Idee vor dem Kunden – während ich still die Live-Daten im Anhang korrigiere, die nur ich erklären kann."},
    {"id": "seed_arb_03", "pillar": "arbeitsplatz", "source": "vn_audio_motif", "conflict_motif": "Nach acht Jahren Überstunden werde ich wegen der Nichte des Chefs ohne Abfindung vor die Tür gesetzt – drei Wochen später ruft mich der größte Stammkunde an, der nur meinetwegen geblieben war."},
    {"id": "seed_arb_04", "pillar": "arbeitsplatz", "source": "vn_audio_motif", "conflict_motif": "Die Personalchefin demütigt mich beim Vorstellungsgespräch wegen meines schlichten Mantels und meiner Herkunft – bis am nächsten Morgen der neue Hauptinvestor der Firma im Konferenzraum erscheint."},
    {"id": "seed_arb_05", "pillar": "arbeitsplatz", "source": "vn_audio_motif", "conflict_motif": "Mein Teamleiter verweigert mir den Urlaub zur Hochzeit meiner Schwester und droht mit Abmahnung – ich befolge jede Klausel meines Arbeitsvertrags wortwörtlich und bringe das gesamte Quartalsprojekt zum Stillstand."},
    {"id": "seed_arb_06", "pillar": "arbeitsplatz", "source": "vn_audio_motif", "conflict_motif": "Ein Praktikant wird monatelang für die Fehler der Lieblingstochter des Filialleiters verantwortlich gemacht – bis eine unerwartete interne Revision durch den Betriebsrat jede einzelne E-Mail aufdeckt."},

    # Pillar 2: familie_erbe (Familie, Erbe & Verborgene Wahrheiten — Highest DACH RPM!)
    {"id": "seed_fam_01", "pillar": "familie_erbe", "source": "vn_audio_motif", "conflict_motif": "Meine ältere Schwester drängt mich jahrelang allein zur Pflege unseres kranken Vaters, erscheint erst beim Notartermin mit einem neuen Anwalt – und erfährt dort, wem das Haus schon seit fünf Jahren rechtmäßig gehört."},
    {"id": "seed_fam_02", "pillar": "familie_erbe", "source": "vn_audio_motif", "conflict_motif": "Beim 70. Geburtstag unserer Mutter verspotten meine wohlhabenden Brüder mein bescheidenes Geschenk vor vierzig Gästen – bis meine Mutter den Umschlag öffnet, der den wahren Kaufvertrag ihres Hauses enthält."},
    {"id": "seed_fam_03", "pillar": "familie_erbe", "source": "vn_audio_motif", "conflict_motif": "Mein Onkel tauscht heimlich den Schlüssel zum Ferienhaus am Bodensee aus und behauptet, mein Anteil sei wertlos – ohne zu wissen, dass ich das Grundbuchamt längst eingeschaltet habe."},
    {"id": "seed_fam_04", "pillar": "familie_erbe", "source": "vn_audio_motif", "conflict_motif": "Zehn Jahre lang finanziere ich still die Ausbildung meines jüngeren Bruders, bis seine Verlobte mich von der Hochzeitsfeier auslädt, weil ich 'nicht ins elegante Bild passe'."},
    {"id": "seed_fam_05", "pillar": "familie_erbe", "source": "vn_audio_motif", "conflict_motif": "Mein Vater überschreibt die Familienbäckerei meinem Bruder und hinterlässt mir angeblich nur einen alten Werkzeugkoffer – darin liegt ein Dokument, das die ganze Familie sprachlos macht."},
    {"id": "seed_fam_06", "pillar": "familie_erbe", "source": "vn_audio_motif", "conflict_motif": "Bei der Testamentseröffnung grinst mein Cousin siegessicher über seinen riesigen Erbanteil – bis der Notar den letzten Absatz über die geheimen Schulden und die Bedingungsklausel vorliest."},

    # Pillar 3: ehe_verrat (Liebe, Verrat & Der Moment Der Wahrheit)
    {"id": "seed_ehe_01", "pillar": "ehe_verrat", "source": "vn_audio_motif", "conflict_motif": "Meine Schwiegermutter verlangt, dass ich meine Wohnung verkaufe, um die Schulden ihres Sohnes zu begleichen – doch beim Termin bei der Bank stellt sich heraus, auf wessen Namen das geheime Sparkonto wirklich läuft."},
    {"id": "seed_ehe_02", "pillar": "ehe_verrat", "source": "vn_audio_motif", "conflict_motif": "Mein Mann reicht kurz nach dem Verkauf unserer gemeinsamen Firma die Scheidung ein und behauptet vor Gericht, ich hätte nie zum Erfolg beigetragen – bis mein Anwalt die Original-Patente vorlegt."},
    {"id": "seed_ehe_03", "pillar": "ehe_verrat", "source": "vn_audio_motif", "conflict_motif": "Am Abend vor unserem zehnten Hochzeitstag höre ich zufällig über die Babyphone-App, wie mein Partner und seine beste Freundin über meinen bevorstehenden Auszug lachen – ich packe nicht, sondern rufe meine Anwältin an."},
    {"id": "seed_ehe_04", "pillar": "ehe_verrat", "source": "vn_audio_motif", "conflict_motif": "Die Familie meines Verlobten schickt mir vor der Hochzeit einen demütigenden Ehevertrag – sie ahnen nicht, dass ich selbst die stille Teilhaberin des Unternehmens bin, das ihnen ihren Kredit gewährt hat."},
    {"id": "seed_ehe_05", "pillar": "ehe_verrat", "source": "vn_audio_motif", "conflict_motif": "Fünf Jahre lang bezahle ich still alle Rechnungen, während mein Mann behauptet, er sei kurz vor der Insolvenz – ein versehentlich geöffneter Reisebeleg aus Zürich enthüllt sein Doppelleben."},
    {"id": "seed_ehe_06", "pillar": "ehe_verrat", "source": "vn_audio_motif", "conflict_motif": "Meine Schwiegermutter räumt während meines Urlaubs mein Arbeitszimmer leer und verschenkt das Erbstück meiner Großmutter – mein ruhiger Besuch bei der Polizei und Versicherung ändert alles."},

    # Pillar 4: nachbarschaft_alltag (Alltag, Nachbarn & Unerwartetes Karma)
    {"id": "seed_nac_01", "pillar": "nachbarschaft_alltag", "source": "vn_audio_motif", "conflict_motif": "Unser arroganter neuer Nachbar reißt ohne Genehmigung unsere 40 Jahre alte Gartenhecke heraus, um seine Luxusgarage zu erweitern – eine Vermessung des Katasteramts kostet ihn ein Vermögen."},
    {"id": "seed_nac_02", "pillar": "nachbarschaft_alltag", "source": "vn_audio_motif", "conflict_motif": "Der wohlhabende Stammgast im Restaurant behandelt die ältere Kellnerin vor allen wie Luft und weigert sich zu zahlen – bis der Restaurantbesitzer aus der Küche kommt und eine alte Wahrheit enthüllt."},
    {"id": "seed_nac_03", "pillar": "nachbarschaft_alltag", "source": "vn_audio_motif", "conflict_motif": "Mein Vermieter kündigt mir wegen angeblichen Eigenbedarfs, um die Altbauwohnung für das Doppelte an einen Bekannten zu vermieten – ein halbes Jahr später liefert eine einfache Meldeauskunft den klaren Beweis."},
    {"id": "seed_nac_04", "pillar": "nachbarschaft_alltag", "source": "vn_audio_motif", "conflict_motif": "Im Zug erster Klasse beschwert sich ein Geschäftsmann lautstark über einen schlicht gekleideten Rentner neben sich und lässt ihn umsetzen – zwei Stunden später sitzt genau dieser Rentner als Vorsitzender im Aufsichtsrat."},
    {"id": "seed_nac_05", "pillar": "nachbarschaft_alltag", "source": "vn_audio_motif", "conflict_motif": "Die Nachbarin parkt wochenlang absichtlich unsere Hofeinfahrt zu und lacht über unsere höflichen Zettel – bis der Lieferdienst einer Baufirma und das Ordnungsamt gleichzeitig vor der Tür stehen."},
    {"id": "seed_nac_06", "pillar": "nachbarschaft_alltag", "source": "vn_audio_motif", "conflict_motif": "Ein Autohändler versucht, einer älteren Witwe einen versteckten Unfallwagen zum Neupreis anzudrehen – er bemerkt zu spät, dass ihr stiller Begleiter ein vereidigter Kfz-Gutachter ist."},
]

DEFAULT_VN_WATCHLIST: dict[str, Any] = {
    "vn_audio_channels": [
        # Add any Vietnamese storytelling YouTube channel IDs here (0 API Quota via public Atom RSS!)
        {"name": "Phu Thuy Audio (Sample Reference)", "handle": "@phuthuyaudioso", "channel_id": ""},
    ],
    "reddit_feeds": [
        "https://www.reddit.com/r/ProRevenge/top.json?t=week&limit=12",
        "https://www.reddit.com/r/BestofRedditorUpdates/top.json?t=week&limit=12",
        "https://www.reddit.com/r/AITAH/top.json?t=week&limit=12",
    ],
}


def load_story_bank() -> list[dict[str, Any]]:
    if STORY_BANK_JSON.exists():
        try:
            data = json.loads(STORY_BANK_JSON.read_text(encoding="utf-8-sig"))
            if isinstance(data, list) and data:
                return data
        except Exception:
            pass
    # First-run bootstrap with 24 proven seeds
    now_iso = datetime.now(timezone.utc).isoformat()
    seeded = [{**row, "status": "new", "added_at": now_iso} for row in INITIAL_SEEDS]
    save_story_bank(seeded)
    return seeded


def save_story_bank(bank: list[dict[str, Any]]) -> None:
    STORY_BANK_JSON.parent.mkdir(parents=True, exist_ok=True)
    STORY_BANK_JSON.write_text(json.dumps(bank, ensure_ascii=False, indent=2), encoding="utf-8")


def _all_known_texts(bank: list[dict[str, Any]]) -> list[str]:
    texts = [str(x.get("conflict_motif", "")) for x in bank]
    if REGISTRY_VIDEOS_JSON.exists():
        try:
            reg = json.loads(REGISTRY_VIDEOS_JSON.read_text(encoding="utf-8"))
            for v in reg.get("videos", []):
                texts.append(str(v.get("title_de", "")))
                texts.append(str(v.get("source_motif", "")))
        except Exception:
            pass
    return [t for t in texts if t.strip()]


def _scan_vn_rss_outliers(watchlist: dict[str, Any]) -> list[str]:
    """Zero-quota RSS outlier mining from VN audio storytelling channels."""
    ns = {
        "atom": "http://www.w3.org/2005/Atom",
        "media": "http://search.yahoo.com/mrss/",
    }
    raw_hits: list[str] = []
    for ch in watchlist.get("vn_audio_channels", []):
        cid = str(ch.get("channel_id") or "").strip()
        if not cid:
            continue
        try:
            r = requests.get(f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}", headers={"User-Agent": UA}, timeout=15)
            if r.status_code != 200:
                continue
            root = ET.fromstring(r.text)
            entries = []
            for ent in root.findall("atom:entry", ns):
                title = (ent.findtext("atom:title", "", ns) or "").strip()
                stat = ent.find("media:group/media:community/media:statistics", ns)
                views = int(stat.attrib.get("views", "0")) if stat is not None else 0
                if title:
                    entries.append((title, views))
            if not entries:
                continue
            med = statistics.median([v for _, v in entries]) if entries else 1500
            for title, views in entries:
                ratio = views / max(med, 1500)
                if ratio >= 1.8:
                    raw_hits.append(f"[VN Audio Outlier {ratio:.1f}x] {title}")
        except Exception:
            continue
    return raw_hits[:12]


def _scan_reddit_conflicts(watchlist: dict[str, Any]) -> list[str]:
    hits: list[str] = []
    for url in watchlist.get("reddit_feeds", []):
        try:
            r = requests.get(url, headers={"User-Agent": UA}, timeout=15)
            if r.status_code != 200:
                continue
            children = ((r.json().get("data") or {}).get("children") or [])
            for item in children[:6]:
                d = item.get("data") or {}
                if d.get("over_18"):
                    continue
                t = str(d.get("title") or "").strip()
                sc = int(d.get("score") or 0)
                if t and sc >= 400 and len(t) >= 24:
                    hits.append(f"[Reddit {sc}↑] {t[:160]}")
        except Exception:
            continue
    return hits[:15]


def harvest_and_refill(min_per_pillar: int = 5) -> int:
    """Harvest fresh VN/Reddit conflict motifs + auto-refill low pillars via Gemini (3-Layer Dedup)."""
    if not VN_WATCHLIST_JSON.exists():
        VN_WATCHLIST_JSON.write_text(json.dumps(DEFAULT_VN_WATCHLIST, ensure_ascii=False, indent=2), encoding="utf-8")
    watchlist = json.loads(VN_WATCHLIST_JSON.read_text(encoding="utf-8-sig"))
    bank = load_story_bank()
    known = _all_known_texts(bank)

    # Check which pillars need fresh seeds
    counts = {p: sum(1 for x in bank if x.get("pillar") == p and x.get("status") == "new") for p in PILLAR_ORDER}
    low_pillars = [p for p, c in counts.items() if c < min_per_pillar]

    vn_hits = _scan_vn_rss_outliers(watchlist)
    rd_hits = _scan_reddit_conflicts(watchlist)
    raw_inspirations = vn_hits + rd_hits

    if not low_pillars and not raw_inspirations:
        print(f"  [Harvest] Bank healthy: {counts}. No refill needed.", flush=True)
        return 0

    target_pillars = low_pillars or PILLAR_ORDER
    insp_block = "\n".join(f"- {x}" for x in raw_inspirations[:16]) if raw_inspirations else "- Erfinde realistische neue Alltagskonflikte aus Deutschland/Österreich/Schweiz."
    avoid_block = "\n".join(f"- {x[:110]}" for x in known[-30:])

    prompt = f"""
Du bist Chefredakteur für den deutschen Hörgeschichten-Kanal "Stille Wendungen" (DACH-Markt: 35–65 Jahre).
Erstelle 8 komplett neue, werbefreundliche Konflikt-Motive (je 1 prägnanter Satz auf Deutsch) verteilt auf diese Kategorien: {target_pillars}.

INSPIRATIONEN (NICHT kopieren oder wörtlich übersetzen — nur das abstrakte Spannungsprinzip in realistische deutsche Situationen übertragen):
{insp_block}

BEREITS VORHANDENE MOTIVE (STRICTLY VERMEIDEN):
{avoid_block}

REGELN:
- Jedes Motiv hat klare Ungerechtigkeit + eine überraschende, kluge, legale Wendung (Notar, Betriebsrat, Vertrag, Beweis, ruhiges Karma).
- Keine Gewalt, kein Blut, keine Politik, keine Kinderthemen.

Gib EXAKT dieses JSON zurück:
{{
  "ideas": [
    {{"pillar": "arbeitsplatz", "conflict_motif": "..."}}
  ]
}}
"""
    added = 0
    try:
        res = call_gemini_json(prompt, temperature=0.85, max_output_tokens=2048)
        ideas = res.get("ideas") if isinstance(res, dict) else []
        now_iso = datetime.now(timezone.utc).isoformat()
        for row in ideas:
            pil = str(row.get("pillar") or "arbeitsplatz").strip()
            motif = re.sub(r"\s+", " ", str(row.get("conflict_motif") or "").strip())
            if pil not in PILLAR_ORDER or len(motif) < 40:
                continue
            dup, _reason = is_duplicate(motif, known, threshold=0.74)
            if dup:
                continue
            bank.append(
                {
                    "id": f"radar_{int(datetime.now(timezone.utc).timestamp())}_{added}",
                    "pillar": pil,
                    "source": "weekly_radar_transcreated",
                    "conflict_motif": motif,
                    "status": "new",
                    "added_at": now_iso,
                }
            )
            known.append(motif)
            added += 1
        if added > 0:
            save_story_bank(bank)
        print(f"  [Harvest] Added {added} fresh deduplicated DACH conflict motifs (bank={len(bank)}).", flush=True)
    except Exception as exc:
        print(f"  [Harvest] Non-fatal refill skip: {exc}", flush=True)
    return added


def pick_next_seed(pillar: str) -> dict[str, Any]:
    bank = load_story_bank()
    avail = [x for x in bank if x.get("pillar") == pillar and x.get("status") == "new"]
    if not avail:
        harvest_and_refill(min_per_pillar=4)
        bank = load_story_bank()
        avail = [x for x in bank if x.get("pillar") == pillar and x.get("status") == "new"]
    if not avail:
        avail = [x for x in bank if x.get("status") == "new"]
    if not avail:
        raise RuntimeError("Story bank depleted even after refill!")
    # Prioritize highest AI Viral Gate score (Bot #1 scouted outlier blueprints first!)
    avail.sort(key=lambda x: (int(x.get("viral_score") or 80), int(x.get("source_views") or 0)), reverse=True)
    return avail[0]


def mark_seed_used(seed_id: str, video_id: str = "") -> None:
    bank = load_story_bank()
    for row in bank:
        if row.get("id") == seed_id:
            row["status"] = "published" if video_id else "rendered_dry_run"
            row["used_at"] = datetime.now(timezone.utc).isoformat()
            if video_id:
                row["video_id"] = video_id
            break
    save_story_bank(bank)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--harvest", action="store_true", help="Run weekly VN/Reddit outlier harvest & refill")
    args = ap.parse_args()
    if args.harvest:
        harvest_and_refill(min_per_pillar=6)
    else:
        b = load_story_bank()
        print(f"Story bank ready: {len(b)} entries.")
