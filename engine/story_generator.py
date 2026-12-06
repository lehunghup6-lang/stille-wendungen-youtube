"""Stage 2 — 2-Step Native German (DACH) Cultural Story Transcreation & 5-Layer SEO/AEO Generator.

Takes a core conflict seed (mined from VN Audio outliers or Reddit/Seed Bank) and transforms it into
a 100% original, culturally authentic German (Germany / Austria / Switzerland) 5-Act Hörgeschichte:
  Step A: Blueprint + DACH cultural adaptation + 12-16 coherent 16:9 scene prompts + Editorial packaging
  Step B: Chapter-by-chapter dialogue-rich narrative (Narrator + Male + Female voices) + Host Commentary
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from config.settings import (
    AD_UNSAFE_TERMS,
    ART_STYLES,
    CHANNEL_NAME,
    GERMAN_AI_CLICHES,
    HOOK_ARCHETYPES,
    PILLAR_CONFIG,
    THUMBNAIL_STYLES,
    VOICE_CASTS,
)
from engine.gemini_client import call_gemini_json

SYSTEM_GERMAN_AUTHOR = (
    "Du bist ein preisgekrönter deutschsprachiger Hörspiel- und Kurzgeschichten-Autor aus München. "
    "Du schreibst fesselnde, realistische Alltags-, Büro- und Familiendramen im gehobenen, natürlichen "
    "gesprochenen Deutsch (Deutschland, Österreich, Schweiz). "
    "Deine Geschichten haben echte psychologische Tiefe, glaubwürdige deutsche Institutionen "
    "(Notar, Betriebsrat, Grundbuchamt, Amtsgericht, Hausverwaltung, Personalabteilung), "
    "prägnante Dialoge, subtile Spannung und eine kluge, völlig legale, zutiefst befriedigende Wendung. "
    "VERBOTEN: Roboterhafte KI-Floskeln, Begrüßungen wie 'Hallo zusammen' oder 'Willkommen zurück', "
    "überzogene Seifenopern-Klischees, Gewalt, Blut oder werbeunfreundliche Begriffe. "
    "Du adaptierst niemals wortwörtlich aus anderen Sprachen, sondern erschaffst ein komplett eigenständiges deutsches Werk."
)


def _clean_text(text: str) -> str:
    s = re.sub(r"\s+", " ", (text or "").strip())
    # Strip any accidental markdown emphasis
    s = s.replace("**", "").replace("__", "").replace("`", "")
    return s


def _sanitize_for_safety(text: str) -> str:
    low = text.lower()
    for bad in AD_UNSAFE_TERMS:
        if bad in low:
            text = re.sub(re.escape(bad), "Vorfall", text, flags=re.IGNORECASE)
    return text


def _build_blueprint(
    seed: dict[str, Any],
    *,
    episode_index: int,
    target_minutes: float,
    recent_titles: list[str],
) -> dict[str, Any]:
    pillar = str(seed.get("pillar") or "arbeitsplatz")
    if pillar not in PILLAR_CONFIG:
        pillar = "arbeitsplatz"
    art_style = ART_STYLES[episode_index % len(ART_STYLES)]
    thumb_style = THUMBNAIL_STYLES[episode_index % len(THUMBNAIL_STYLES)]
    voice_cast = VOICE_CASTS[episode_index % len(VOICE_CASTS)]
    # Rotate Hook Archetype cleanly (respect scouted hook_archetype if valid, else rotate deterministically)
    hook_by_id = {h["id"]: h for h in HOOK_ARCHETYPES}
    seed_hook_id = str(seed.get("hook_archetype") or "").strip()
    hook_arch = hook_by_id.get(seed_hook_id) or HOOK_ARCHETYPES[episode_index % len(HOOK_ARCHETYPES)]

    # Decide number of chapters & visual scenes cleanly by target duration
    is_short_test = target_minutes <= 3.0
    n_chapters = 2 if is_short_test else 5
    n_scenes = 4 if is_short_test else max(10, min(16, int(round(target_minutes * 1.05))))

    avoid_str = "\n".join(f"- {t}" for t in recent_titles[-25:]) if recent_titles else "- (noch keine)"
    scout_beats = seed.get("plot_beats_5act") or []
    beats_hint = (
        "\nDRAMATURGISCHES SKELETT (als Inspiration für die 5 Akte frei & originell auf Deutsch ausgestalten):\n"
        + "\n".join(f"- {b}" for b in scout_beats[:5])
        if scout_beats
        else ""
    )
    twist_hint = f"\n- Legaler Wendepunkt-Hebel: {seed.get('twist_mechanism')}" if seed.get("twist_mechanism") else ""

    prompt = f"""
Erstelle ein komplettes, zu 100 % eigenständiges deutsches Hörgeschichten-Konzept (DACH-Markt: Deutschland/Österreich/Schweiz) inspiriert NUR vom abstrakten Konflikt-Motiv unten.

KONFLIKT-INSPIRATION (NICHT übersetzen — komplett neu in den deutschen Alltag verlegen):
- Motiv: {seed.get('conflict_motif', '')}{twist_hint}
- Kategorie-Pillar: {pillar} ({PILLAR_CONFIG[pillar]['eyebrow_de']})
- Hook-Formel dieser Folge: {hook_arch['name']} — {hook_arch['instruction_de']}
- Zieldauer: ca. {target_minutes:.0f} Minuten ({n_chapters} Kapitel, {n_scenes} 16:9-Szenenbilder)
- Bildstil dieser Folge: {art_style['name']}{beats_hint}

BEREITS VERWENDETE TITEL (NICHT wiederholen):
{avoid_str}

STRENGE REGELN FÜR PACKAGING & SEO/AEO:
1. `title_de`: 48–68 Zeichen, packender Konflikt + offene Neugier-Lücke (Curiosity Gap), KEINE Episodennummer am Anfang!
2. `thumbnail_hook_de`: 4 bis 7 extrem packende deutsche Großbuchstaben-Wörter (24 bis 44 Zeichen gesamt) als vollständiger Mini-Drama-Satz, direktes Zitat oder schockierende Wendung mit AKTIVEM VERB! Muss den Titel emotional ERGÄNZEN (NICHT wörtlich wiederholen) und sofort Neugier auslösen!
   - STARK (4–7 Wörter, 2–3 Zeilen, klares Drama + Twist): "ER FEUERTE MICH. DANN SAH ER DIE DATEI.", "SIE LACHTEN MICH AUS. BIS DER NOTAR KAM.", "„DU BIST RAUS!“ 4 MINUTEN SPÄTER SCHWIEG ER.", "ER LOG VOR ALLEN. DANN LIEF DAS TONBAND."
   - VERBOTEN (trockene 1–2-Wort-Substantive ohne Emotion/Verb): "SAP PROTOKOLL", "DAS TESTAMENT", "DER VERTRAG", "FALSCHE AKTE".
3. `thumbnail_prompt_en`: Eine einzige packende 16:9-Szene auf Englisch — Hauptfigur mit starker Mimik auf der RECHTEN Bildhälfte (45–55%), linke Bildhälfte atmosphärisch dunkler und frei für den Titel, starkes filmisches Warm-Kalt-Licht, KEIN Text im Bild.
4. `character_bible_en`: Kurze englische Beschreibung der 2 Hauptfiguren (Alter, Kleidung, Haare), damit alle {n_scenes} Szenenbilder visuell konsistent wirken.
5. `chapters`: Exakt {n_chapters} Kapitel mit prägnantem deutschem Kapiteltitel und detailliertem Plot-Beat (bei 5 Kapiteln: 1=Ausgangslage & Demütigung, 2=Eskalation, 3=Verborgener Beweis/Wendepunkt, 4=Die kluge, legale Abrechnung, 5=Nachspiel & persönliche Einordnung des Erzählers).
6. `scenes`: Exakt {n_scenes} Szenen (gleichmäßig über die {n_chapters} Kapitel verteilt). Jede Szene hat `chapter_idx` (0..{n_chapters-1}) und `prompt_en` (filmische englische Szenenbeschreibung ohne Text).
7. `seo_aeo`:
   - `direct_lead_de`: 2 präzise Sätze als direkter Einstieg für die YouTube-Beschreibung (enthält natürliche Suchbegriffe wie "Wahre Geschichte", "Hörgeschichte Deutsch", plus Themenbegriff).
   - `theme_summary_de`: 1 Satz Thema & moralischer Kern.
   - `faq_de`: 3 kurze, natürliche Frage-Antwort-Paare zur Handlung & den rechtlichen/menschlichen Fragen der Geschichte (für AEO / Google & YouTube Ask AI).
   - `pinned_comment_de`: 1 emotionale, respektvolle Diskussionsfrage auf Deutsch, die Zuschauer zum Kommentieren anregt.
   - `tags_de`: 14 relevante deutsche YouTube-Tags (ohne #).

Gib EXAKT dieses JSON-Objekt zurück:
{{
  "title_de": "...",
  "thumbnail_hook_de": "...",
  "thumbnail_prompt_en": "...",
  "setting_city": "z. B. München / Hamburg / Zürich / Wien",
  "character_bible_en": "...",
  "protagonist_name": "...",
  "protagonist_gender": "female oder male",
  "antagonist_name": "...",
  "chapters": [
    {{
      "chapter_idx": 0,
      "title_de": "...",
      "beat_summary_de": "...",
      "midroll_after": false
    }}
  ],
  "scenes": [
    {{
      "scene_idx": 0,
      "chapter_idx": 0,
      "prompt_en": "..."
    }}
  ],
  "seo_aeo": {{
    "direct_lead_de": "...",
    "theme_summary_de": "...",
    "faq_de": [
      {{"q": "...", "a": "..."}}
    ],
    "pinned_comment_de": "...",
    "tags_de": ["..."]
  }}
}}
"""
    bp = call_gemini_json(prompt, system_instruction=SYSTEM_GERMAN_AUTHOR, temperature=0.78, max_output_tokens=4096)
    if not isinstance(bp, dict) or not bp.get("chapters") or not bp.get("scenes"):
        raise RuntimeError("Invalid story blueprint returned by Gemini")

    bp["pillar"] = pillar
    bp["art_style"] = art_style
    bp["thumbnail_style"] = thumb_style
    bp["voice_cast"] = voice_cast
    bp["hook_archetype"] = hook_arch["id"]
    bp["seed_id"] = seed.get("id", "seed_custom")
    bp["source_motif"] = seed.get("conflict_motif", "")
    bp["title_de"] = _clean_text(str(bp.get("title_de", "")))[:92]
    bp["thumbnail_hook_de"] = _clean_text(str(bp.get("thumbnail_hook_de", ""))).upper()[:48]
    return bp


def _write_chapter_segments(
    bp: dict[str, Any],
    chapter: dict[str, Any],
    *,
    chapter_idx: int,
    total_chapters: int,
    target_words: int,
    prev_ending: str,
) -> list[dict[str, Any]]:
    ch_scenes = [s for s in bp["scenes"] if int(s.get("chapter_idx", 0)) == chapter_idx]
    if not ch_scenes:
        ch_scenes = [bp["scenes"][min(chapter_idx, len(bp["scenes"]) - 1)]]
    scene_indices = [int(s["scene_idx"]) for s in ch_scenes]

    is_first = chapter_idx == 0
    is_last = chapter_idx == total_chapters - 1

    special_rule = ""
    if is_first:
        special_rule = (
            "KRITISCH FÜR KAPITEL 1 (COLD OPEN): Beginne SOFORT mitten im dramatischsten Moment (In Medias Res) "
            "in den ersten 2 Sätzen — KEINE Begrüßung, KEIN 'Hallo', KEIN 'Willkommen', KEIN Kanalname! "
            "Ziehe den Hörer innerhalb von 15 Sekunden tief in das Unrecht hinein."
        )
    elif is_last:
        special_rule = (
            "KRITISCH FÜR DAS SCHLUSSKAPITEL: Löse die Geschichte befriedigend auf. "
            "Schließe danach mit einem klar abgesetzten 110–150 Wörter langen persönlichen Schlussgedanken des Erzählers ab "
            "(Ehrliche Einordnung, was uns diese Geschichte über Respekt/Grenzen lehrt, plus eine direkte Frage an die Zuhörer in den Kommentaren). "
            "KEINE künstliche Wiederholung des ersten Satzes!"
        )
    else:
        special_rule = (
            f"Schließe nahtlos an das Ende des vorherigen Kapitels an: \"{prev_ending[-220:]}\". "
            "Baue am Ende dieses Kapitels eine natürliche Spannungspause (Mini-Cliffhanger) für den Kapitelwechsel ein."
        )

    min_segs = 12 if target_words >= 250 else 5
    max_segs = 17 if target_words >= 250 else 9
    prompt = f"""
Schreibe jetzt KAPITEL {chapter_idx + 1} von {total_chapters} der deutschen Hörgeschichte "{bp['title_de']}".

RAHMEN:
- Schauplatz: {bp.get('setting_city', 'München')}
- Hauptfigur: {bp.get('protagonist_name')} ({bp.get('protagonist_gender', 'female')})
- Gegenspieler: {bp.get('antagonist_name')}
- Kapitel-Titel: {chapter.get('title_de')}
- Handlung dieses Kapitels: {chapter.get('beat_summary_de')}
- PFLICHTUMFANG dieses Kapitels: MINDESTENS {target_words} bis {int(target_words * 1.22)} Wörter (aufgeteilt in {min_segs} bis {max_segs} ausführliche Sprech-Abschnitte — NICHT zu kurz fassen!).
- Verfügbare Szenen-IDs für dieses Kapitel (gleichmäßig verwenden): {scene_indices}

{special_rule}

STILREGELN:
- Schreibe wie ein lebendiges, atmosphärisches deutsches Hörspiel/Hörbuch: ausführliche Szenenbilder, innere Gedanken, echte Spannung, konkrete Alltagsdetails (Kaffeetasse, Regengeräusch, Aktenstempel, Blickkontakt, Stille im Raum).
- Baue echte, mehrzeilige wörtliche Rede ein und markiere sie mit `speaker`:
  - `"narrator"` für Erzähltext
  - `"male"` für wörtliche Rede einer männlichen Figur (ohne Anführungszeichen vorlesen lassen, Text einfach natürlich sprechen)
  - `"female"` für wörtliche Rede einer weiblichen Figur
- Jeder Abschnitt (`text`) hat 26 bis 55 Wörter (2 bis 3 flüssige Sätze pro Abschnitt — perfekt für ruhiges Hörbuch-Timing!).
- `emotion`: `"calm"`, `"tense"`, `"reveal"` oder `"warm"`.
- VERBOTEN: {', '.join(GERMAN_AI_CLICHES[:6])}.

Gib EXAKT dieses JSON-Objekt zurück:
{{
  "segments": [
    {{
      "speaker": "narrator",
      "emotion": "tense",
      "scene_idx": {scene_indices[0]},
      "text": "..."
    }}
  ]
}}
"""
    out = call_gemini_json(prompt, system_instruction=SYSTEM_GERMAN_AUTHOR, temperature=0.76, max_output_tokens=6144)
    segs = out.get("segments") if isinstance(out, dict) else out
    if not isinstance(segs, list) or not segs:
        raise RuntimeError(f"Empty segments for chapter {chapter_idx + 1}")

    def _clean_batch(raw_list: list[dict[str, Any]]) -> list[dict[str, Any]]:
        res_list: list[dict[str, Any]] = []
        for seg in raw_list:
            txt = _sanitize_for_safety(_clean_text(str(seg.get("text", ""))))
            if len(txt) < 8:
                continue
            spk = str(seg.get("speaker", "narrator")).lower().strip()
            if spk not in ("narrator", "male", "female"):
                spk = "narrator"
            emo = str(seg.get("emotion", "calm")).lower().strip()
            if emo not in ("calm", "tense", "reveal", "warm"):
                emo = "calm"
            res_list.append(
                {
                    "chapter_idx": chapter_idx,
                    "chapter_title": str(chapter.get("title_de", f"Kapitel {chapter_idx + 1}")),
                    "speaker": spk,
                    "emotion": emo,
                    "scene_idx": scene_indices[0],
                    "text": txt,
                }
            )
        return res_list

    cleaned = _clean_batch(segs)
    ch_words = sum(len(s["text"].split()) for s in cleaned)

    # Deterministic mid-roll duration safeguard: expand briefly if LLM under-shot long-form chapter length
    if target_words >= 240 and ch_words < int(target_words * 0.78):
        deficit = max(140, target_words - ch_words + 60)
        tail_ctx = " ".join(s["text"] for s in cleaned[-3:])[-360:]
        extra_rule = (
            "Schließe danach mit einem 120–150 Wörter langen persönlichen Schlussgedanken des Erzählers und einer Frage an die Zuschauer ab."
            if is_last
            else "Baue am Ende eine leise, packende Spannungspause vor dem nächsten Kapitel auf."
        )
        cont_prompt = f"""
Setze KAPITEL {chapter_idx + 1} ("{chapter.get('title_de')}") der Geschichte "{bp['title_de']}" nahtlos fort.
Bisheriger letzter Absatz dieses Kapitels: "{tail_ctx}"

Schreibe jetzt noch 6 bis 9 ausführliche Sprech-Abschnitte (insgesamt MINDESTENS {deficit} Wörter) mit tieferem Dialog, konkreten Beobachtungen und emotionaler Spannung, die direkt an diesen Moment anschließen.
{extra_rule}
Verwende speaker ("narrator", "male", "female") und emotion ("calm", "tense", "reveal", "warm").
Gib EXAKT dieses JSON-Objekt zurück: {{"segments": [{{"speaker": "narrator", "emotion": "tense", "text": "..."}}]}}
"""
        try:
            extra_out = call_gemini_json(
                cont_prompt,
                system_instruction=SYSTEM_GERMAN_AUTHOR,
                temperature=0.76,
                max_output_tokens=4096,
            )
            extra_segs = extra_out.get("segments") if isinstance(extra_out, dict) else extra_out
            if isinstance(extra_segs, list) and extra_segs:
                cleaned.extend(_clean_batch(extra_segs))
        except Exception as exc:
            print(f"  [Story] Non-fatal chapter {chapter_idx + 1} expansion skip: {exc}", flush=True)

    # Enforce balanced visual scene pacing across each chapter so no single scene lingers too long
    for i, item in enumerate(cleaned):
        item["scene_idx"] = scene_indices[min((i * len(scene_indices)) // max(1, len(cleaned)), len(scene_indices) - 1)]
    return cleaned


def generate_german_story(
    seed: dict[str, Any],
    job_dir: Path,
    *,
    episode_index: int,
    target_minutes: float = 13.0,
    recent_titles: list[str] | None = None,
) -> dict[str, Any]:
    """Generate full 2-stage German story + SEO/AEO metadata and save to `job_dir/script.json`."""
    bp = _build_blueprint(
        seed,
        episode_index=episode_index,
        target_minutes=target_minutes,
        recent_titles=recent_titles or [],
    )
    chapters = bp["chapters"]
    # German narration at -3% rate speaks ~138-148 words/minute; target 160 wpm request so real audio hits 11-14 min reliably
    total_target_words = max(210, int(round(target_minutes * 160)))
    words_per_ch = max(95, total_target_words // max(1, len(chapters)))

    all_segments: list[dict[str, Any]] = []
    prev_ending = ""
    for ch_idx, ch in enumerate(chapters):
        print(f"  [Story] Writing Chapter {ch_idx + 1}/{len(chapters)}: {ch.get('title_de')} (~{words_per_ch} words)...", flush=True)
        segs = _write_chapter_segments(
            bp,
            ch,
            chapter_idx=ch_idx,
            total_chapters=len(chapters),
            target_words=words_per_ch,
            prev_ending=prev_ending,
        )
        all_segments.extend(segs)
        if segs:
            prev_ending = " ".join(s["text"] for s in segs[-2:])

    total_words = sum(len(s["text"].split()) for s in all_segments)

    script_payload: dict[str, Any] = {
        "channel_name": CHANNEL_NAME,
        "episode_index": episode_index,
        "seed_id": bp["seed_id"],
        "source_motif": bp["source_motif"],
        "pillar": bp["pillar"],
        "title_de": bp["title_de"],
        "thumbnail_hook_de": bp["thumbnail_hook_de"],
        "thumbnail_prompt_en": bp["thumbnail_prompt_en"],
        "setting_city": bp.get("setting_city", "München"),
        "character_bible_en": bp.get("character_bible_en", ""),
        "art_style": bp["art_style"],
        "thumbnail_style": bp["thumbnail_style"],
        "voice_cast": bp["voice_cast"],
        "chapters": chapters,
        "scenes": bp["scenes"],
        "seo_aeo": bp["seo_aeo"],
        "segments": all_segments,
        "word_count": total_words,
        "target_minutes": target_minutes,
    }

    job_dir.mkdir(parents=True, exist_ok=True)
    out_path = job_dir / "script.json"
    out_path.write_text(json.dumps(script_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"  [Story] Completed '{bp['title_de']}' ({total_words} words, {len(all_segments)} segments, {len(bp['scenes'])} scenes).", flush=True)
    return script_payload


def format_seo_aeo_description(script: dict[str, Any], chapters_timed: list[dict[str, Any]]) -> str:
    """Build 5-Layer German SEO + AEO YouTube Description (Direct Lead + Facts + Chapters + FAQ + Disclaimer)."""
    seo = script.get("seo_aeo", {})
    pillar_cfg = PILLAR_CONFIG.get(script["pillar"], PILLAR_CONFIG["arbeitsplatz"])

    def _fmt_ts(sec: float) -> str:
        s = max(0, int(round(sec)))
        m, r = divmod(s, 60)
        return f"{m:02d}:{r:02d}"

    lines: list[str] = []
    # Layer 1: Direct Answer / Premise Lead (above "...mehr" fold)
    lines.append(_clean_text(str(seo.get("direct_lead_de", ""))))
    lines.append("")

    # Layer 2: Structured Entity & Story Card
    lines.append("📌 ÜBER DIESE HÖRGESCHICHTE:")
    lines.append(f"• Kategorie: {pillar_cfg['playlist_title']}")
    lines.append(f"• Schauplatz: {script.get('setting_city', 'Deutschland')}")
    lines.append(f"• Kernthema: {_clean_text(str(seo.get('theme_summary_de', '')))}")
    lines.append("• Format: Deutsche Hörgeschichte mit mehrstimmiger Erzählung & filmischer Illustration")
    lines.append("")

    # Layer 3: Exact 00:00 YouTube Chapters (Google Key Moments!)
    lines.append("⏱️ KAPITEL:")
    for ch in chapters_timed:
        lines.append(f"{_fmt_ts(ch['start_sec'])} {ch['title_de']}")
    lines.append("")

    # Layer 4: 3 Quick FAQ / Discussion Questions (AEO & YouTube Ask AI)
    faqs = seo.get("faq_de") or []
    if faqs:
        lines.append("❓ HÄUFIGE FRAGEN ZUR GESCHICHTE:")
        for item in faqs[:3]:
            q = _clean_text(str(item.get("q", "")))
            a = _clean_text(str(item.get("a", "")))
            if q and a:
                lines.append(f"F: {q}")
                lines.append(f"A: {a}")
        lines.append("")

    # Discussion CTA + Transparent Fiction Notice (Anti-Misinformation / Brand Safety)
    pinned = _clean_text(str(seo.get("pinned_comment_de", "")))
    if pinned:
        lines.append(f"💬 DEINE MEINUNG: {pinned}")
        lines.append("")

    lines.append(
        "ℹ️ Hinweis: Diese Geschichte ist eine eigenständige literarische Bearbeitung, inspiriert von realen Alltagskonflikten. "
        "Alle Namen und Details wurden zum Schutz der Privatsphäre frei erfunden."
    )
    lines.append("")
    lines.append("#WahreGeschichten #Hörgeschichte #Familiendrama #Karma #HörbuchDeutsch #StilleWendungen")
    return "\n".join(lines).strip()
