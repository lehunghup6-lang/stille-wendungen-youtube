"""Central configuration for Stille Wendungen — Automated German (DACH) 16:9 Audio-Cinema Studio.

Cross-platform deterministic settings (Windows local dev + Ubuntu GitHub Actions).
Target market: Germany, Austria, Switzerland (DACH — ~80M YouTube audience, Tier-1 RPM).
"""
from __future__ import annotations

import os
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT_DIR / "config"
ENGINE_DIR = ROOT_DIR / "engine"
SCRIPTS_DIR = ROOT_DIR / "scripts"
STATE_DIR = ROOT_DIR / "state"
JOBS_DIR = ROOT_DIR / "jobs"
ASSETS_DIR = ROOT_DIR / "assets"
BRAND_DIR = ASSETS_DIR / "brand"
FONTS_DIR = ASSETS_DIR / "fonts"

for _d in (CONFIG_DIR, ENGINE_DIR, SCRIPTS_DIR, STATE_DIR, JOBS_DIR, ASSETS_DIR, BRAND_DIR, FONTS_DIR):
    _d.mkdir(parents=True, exist_ok=True)

STORY_BANK_JSON = STATE_DIR / "story_bank.json"
VN_WATCHLIST_JSON = STATE_DIR / "vn_watchlist.json"
CHANNEL_WATCHLIST_JSON = STATE_DIR / "channel_watchlist.json"
SCOUT_REPORT_JSON = STATE_DIR / "scout_report.json"
CHANNEL_AUDIT_REPORT_JSON = STATE_DIR / "channel_audit_report.json"
REGISTRY_VIDEOS_JSON = STATE_DIR / "registry_videos.json"
PLAYLIST_CACHE_JSON = STATE_DIR / "playlist_cache.json"
GROWTH_INSIGHTS_JSON = STATE_DIR / "growth_insights.json"
REPLIED_COMMENTS_JSON = STATE_DIR / "replied_comments.json"
VIEWER_FEEDBACK_JSON = STATE_DIR / "viewer_feedback.json"

# Rotating Story Hook Archetypes (adapted from youtube-channel-factory 21 Hooks — never repeat back-to-back!)
HOOK_ARCHETYPES: list[dict[str, str]] = [
    {
        "id": "in_medias_res_humiliation",
        "name": "In Medias Res — Öffentliche Demütigung",
        "instruction_de": "Beginne mitten im exakten Moment der Demütigung oder Ungerechtigkeit mit einem direkten, scharfen Satz der Gegenseite — sofortige Gänsehaut in den ersten 10 Sekunden.",
    },
    {
        "id": "the_hidden_document",
        "name": "Das verborgene Dokument",
        "instruction_de": "Beginne mit einem einzelnen konkreten Gegenstand oder Satz auf einem Dokument (Grundbuchauszug, Aktennotiz, Kontoauszug, Vertragsklausel), dessen Bedeutung erst am Ende explodiert.",
    },
    {
        "id": "calm_contrast_number",
        "name": "Zahlen-Kontrast & Stille",
        "instruction_de": "Eröffne mit einem harten Zahlen-Kontrast (z. B. 11 Jahre Treue gegen 4 Minuten Kündigungsgespräch; 280.000 Euro gegen einen 12-Euro-Kaffee), ohne zu übertreiben.",
    },
    {
        "id": "overheard_truth",
        "name": "Zufällig mitgehörter Verrat",
        "instruction_de": "Beginne genau in der Sekunde, in der die Hauptfigur hinter einer halb offenen Tür oder über eine versehentliche Sprachnachricht die wahre Absicht der anderen hört.",
    },
    {
        "id": "unpopular_quiet_choice",
        "name": "Die ungewöhnliche, ruhige Reaktion",
        "instruction_de": "Beginne damit, dass alle im Raum Schreien oder Tränen erwarteten — doch die Hauptfigur lächelte nur, nahm ihren Mantel und tat etwas völlig Unerwartetes.",
    },
    {
        "id": "countdown_to_notary",
        "name": "Countdown vor dem entscheidenden Termin",
        "instruction_de": "Beginne 10 Minuten vor dem entscheidenden Termin (Notar, Betriebsrat, Bank, Gericht), während der Gegenspieler noch siegessicher grinst.",
    },
]

# Channel Identity (Pivoted Clean Brand Channel — UCkIJLb15aofJYJPBkdIvdWQ)
CHANNEL_NAME = os.environ.get("YT_CHANNEL_NAME", "Stille Wendungen")
CHANNEL_HANDLE = os.environ.get("YT_CHANNEL_HANDLE", "@StilleWendungen")
CHANNEL_ID = os.environ.get("YT_CHANNEL_ID", "UCkIJLb15aofJYJPBkdIvdWQ")
CHANNEL_TAGLINE_DE = "WAHRE WENDUNGEN  •  HÖRGESCHICHTEN & LEBENSDRAMEN"
YT_CATEGORY_ID = "24"  # Entertainment (Hörgeschichten / Drama Storytelling)
DEFAULT_LANGUAGE = "de"
MADE_FOR_KIDS = False

# Video & Audio Spec (TRUE NATIVE FULL HD 1920x1080 @ 30fps Physics ASMR + Seamless Audiobook Storytelling!)
VIDEO_WIDTH = int(os.environ.get("STORY_VIDEO_WIDTH", "1920"))
VIDEO_HEIGHT = int(os.environ.get("STORY_VIDEO_HEIGHT", "1080"))
VIDEO_FPS = int(os.environ.get("STORY_VIDEO_FPS", "30"))
VISUAL_MODE = os.environ.get("STORY_VISUAL_MODE", "pexels_cinema_hud").strip().lower()
AUDIO_STYLE = os.environ.get("STORY_AUDIO_STYLE", "audiobook_single").strip().lower()
TARGET_MINUTES_DEFAULT = float(os.environ.get("STORY_TARGET_MINUTES", "12.0"))
MIN_YPP_MIDROLL_SEC = 510.0  # 8:30 hard floor so mid-roll ads are ALWAYS unlocked (> 8:00)

# Pivot Protection: Do NOT notify old off-niche subscribers (171 AntiRap/puzzle subs) during channel pivot!
# Flip STORY_NOTIFY_SUBSCRIBERS=1 once channel reaches 1,000+ genuine German storytelling subscribers.
NOTIFY_SUBSCRIBERS = os.environ.get("STORY_NOTIFY_SUBSCRIBERS", "0").strip() in ("1", "true", "yes")

# Cloudflare Workers AI Dedicated Account #2 Free Tier Budget (10,000 neurons/day):
# 8 Flux scene illustrations + 1 Flux thumbnail = 9 Flux imgs/video x ~173 neurons = ~1,557 neurons/video.
# At 4 Long videos/day -> only ~6,228 / 10,000 neurons/day (~38% free daily headroom!).
# Remaining scenes per video use aesthetic-filtered real European CC0 photography (0 neurons!).
MAX_FLUX_SCENES_PER_VIDEO = int(os.environ.get("STORY_MAX_FLUX_SCENES", "8"))

# 4 Core German DACH Pillars -> 4 YouTube Playlists (High-RPM 35-65 Audience)
PILLAR_CONFIG: dict[str, dict[str, object]] = {
    "arbeitsplatz": {
        "playlist_title": "Büro, Karriere & Stille Gerechtigkeit",
        "playlist_desc": "Packende Hörgeschichten über Bürointrigen, unterschätzte Mitarbeiter, Karriere-Sabotage und kluge, legale Wendungen am Arbeitsplatz.",
        "eyebrow_de": "BÜRO & KARRIERE",
        "lead_grad": ((255, 255, 255), (206, 218, 234)),
        "accent_grad": ((186, 230, 253), (14, 165, 233)),
        "tape_bg": (56, 189, 248),
        "tape_fg": (7, 14, 26),
        "tint": (6, 12, 22),
        "mood_key": "d_minor_tension",
        "particle": "rain",
        "hashtags_de": "#Hörgeschichte #Bürodrama #Arbeitsplatz #WahreGeschichten #HörbuchDeutsch #StilleWendungen",
    },
    "familie_erbe": {
        "playlist_title": "Familie, Erbe & Verborgene Wahrheiten",
        "playlist_desc": "Emotionale Familiendramen rund um Testament, Notartermine, Familiengeheimnisse und späte Gerechtigkeit im deutschsprachigen Raum.",
        "eyebrow_de": "FAMILIE & ERBE",
        "lead_grad": ((255, 251, 235), (226, 214, 192)),
        "accent_grad": ((254, 243, 180), (245, 168, 28)),
        "tape_bg": (250, 204, 21),
        "tape_fg": (12, 10, 8),
        "tint": (14, 10, 8),
        "mood_key": "a_minor_melancholy",
        "particle": "dust",
        "hashtags_de": "#Hörgeschichte #Familiendrama #Erbe #WahreGeschichten #HörbuchDeutsch #StilleWendungen",
    },
    "ehe_verrat": {
        "playlist_title": "Liebe, Verrat & Der Moment Der Wahrheit",
        "playlist_desc": "Tiefgründige Lebensgeschichten über gebrochenes Vertrauen, Schwiegermutter-Konflikte, leisen Abschied und einen starken Neuanfang.",
        "eyebrow_de": "LIEBE & VERRAT",
        "lead_grad": ((255, 255, 255), (222, 218, 228)),
        "accent_grad": ((255, 130, 152), (225, 29, 72)),
        "tape_bg": (225, 29, 72),
        "tape_fg": (255, 255, 255),
        "tint": (13, 8, 15),
        "mood_key": "c_minor_drama",
        "particle": "bokeh",
        "hashtags_de": "#Hörgeschichte #Ehedrama #Verrat #WahreGeschichten #HörbuchDeutsch #StilleWendungen",
    },
    "nachbarschaft_alltag": {
        "playlist_title": "Alltag, Nachbarn & Unerwartetes Karma",
        "playlist_desc": "Geschichten mitten aus dem deutschen Alltag: arrogante Nachbarn, gierige Vermieter, leise Helden und unerwartetes Karma.",
        "eyebrow_de": "ALLTAG & KARMA",
        "lead_grad": ((255, 255, 255), (212, 228, 220)),
        "accent_grad": ((167, 243, 208), (16, 185, 129)),
        "tape_bg": (52, 211, 153),
        "tape_fg": (6, 18, 14),
        "tint": (6, 14, 12),
        "mood_key": "e_minor_reflective",
        "particle": "snow",
        "hashtags_de": "#Hörgeschichte #Alltagsdrama #Karma #WahreGeschichten #HörbuchDeutsch #StilleWendungen",
    },
}

PILLAR_ORDER = ["arbeitsplatz", "familie_erbe", "ehe_verrat", "nachbarschaft_alltag"]

# Verified Flagship German (DACH) Audiobook Narrators (1 warm seamless narrator per episode; rotated across episodes!)
VOICE_CASTS: list[dict[str, str]] = [
    {
        "id": "de_seraphina_warm",
        "gender": "female",
        "narrator": "de-DE-SeraphinaMultilingualNeural",
        "male": "de-DE-FlorianMultilingualNeural",
        "female": "de-DE-SeraphinaMultilingualNeural",
        "rate_narrator": "-5%",
        "rate_dialogue": "-3%",
    },
    {
        "id": "de_florian_deep",
        "gender": "male",
        "narrator": "de-DE-FlorianMultilingualNeural",
        "male": "de-DE-FlorianMultilingualNeural",
        "female": "de-DE-SeraphinaMultilingualNeural",
        "rate_narrator": "-4%",
        "rate_dialogue": "-2%",
    },
    {
        "id": "de_katja_intimate",
        "gender": "female",
        "narrator": "de-DE-KatjaNeural",
        "male": "de-DE-ConradNeural",
        "female": "de-DE-KatjaNeural",
        "rate_narrator": "-4%",
        "rate_dialogue": "-2%",
    },
    {
        "id": "de_conrad_story",
        "gender": "male",
        "narrator": "de-DE-ConradNeural",
        "male": "de-DE-ConradNeural",
        "female": "de-AT-IngridNeural",
        "rate_narrator": "-5%",
        "rate_dialogue": "-3%",
    },
]

# 4 Rotating European Visual Art Styles (Eliminates "Factory Template" Risk for YPP)
ART_STYLES: list[dict[str, str]] = [
    {
        "id": "oil_european",
        "name": "Warm European Oil Illustration",
        "prompt_suffix": (
            "expressive modern European editorial oil painting illustration, warm moody Rembrandt window lighting, "
            "rich painterly brushwork, atmospheric depth, subtle warm amber and deep slate shadows, wide 16:9 cinema composition, "
            "strictly zero text, no words, no letters, no numbers, no watermark, no speech bubbles"
        ),
    },
    {
        "id": "noir_cinema",
        "name": "Neo-Noir European Cinema",
        "prompt_suffix": (
            "cinematic neo-noir European drama film still, dramatic low-key lighting, cool slate blue shadows with warm practical lamp glow, "
            "shallow depth of field 50mm lens, refined realistic atmosphere, wide 16:9 cinema frame, "
            "strictly zero text, no words, no letters, no numbers, no watermark, no subtitles"
        ),
    },
    {
        "id": "watercolor_ink",
        "name": "Graphic Novel Watercolor & Ink",
        "prompt_suffix": (
            "sophisticated Franco-German graphic novel illustration, delicate ink linework with moody atmospheric watercolor washes, "
            "refined muted palette with dramatic golden light accents, wide 16:9 storytelling scene, "
            "strictly zero text, no words, no letters, no numbers, no watermark, no comic panels"
        ),
    },
    {
        "id": "film_35mm",
        "name": "35mm Prestige TV Drama",
        "prompt_suffix": (
            "prestige European television drama cinematography, authentic 35mm film grain, overcast natural northern European light, "
            "expressive candid body language, realistic German architectural interior or street, wide 16:9 frame, "
            "strictly zero text, no words, no letters, no numbers, no watermark, no logos"
        ),
    },
]

# 4 Editorial v7 Thumbnail Styles (Deterministic rotation by episode index % 4)
THUMBNAIL_STYLES = ["cinema_gradient", "vox_highlight", "magazine_left", "clean_duo"]

# 4-Slot Daily DACH Prime-Time Schedule (CET/CEST = UTC+1/+2)
# EVERY slot uses a DIFFERENT Pillar, Art Style, Thumbnail Style, Voice Cast, Music Key & Particle Atmosphere!
# Quota (4 Long/day): 4 x (1,600 upload + 50 thumb + 50 playlist + 50 comment + 400 SRT) = 8,600 / 10,000 units/day!
# Cloudflare AI Budget: 4 x 6 Flux images x ~173 neurons = ~4,152 / 10,000 free neurons/day!
DAILY_SLOTS_4 = [
    {
        "slot": 1,
        "time_utc": "06:30",
        "label_de": "07:30 CET / 08:30 CEST",
        "label_vn": "13:30 GMT+7",
        "pillar": "arbeitsplatz",
        "audience_wave": "DACH Morning Commute (Bahn / Auto)",
    },
    {
        "slot": 2,
        "time_utc": "11:00",
        "label_de": "12:00 CET / 13:00 CEST",
        "label_vn": "18:00 GMT+7",
        "pillar": "familie_erbe",
        "audience_wave": "DACH Lunch Break & Home Listening",
    },
    {
        "slot": 3,
        "time_utc": "16:00",
        "label_de": "17:00 CET / 18:00 CEST",
        "label_vn": "23:00 GMT+7",
        "pillar": "ehe_verrat",
        "audience_wave": "DACH Prime Evening Commute & Dinner (#1 Peak)",
    },
    {
        "slot": 4,
        "time_utc": "19:30",
        "label_de": "20:30 CET / 21:30 CEST",
        "label_vn": "02:30 GMT+7 (+1)",
        "pillar": "nachbarschaft_alltag",
        "audience_wave": "DACH Late-Evening Sofa & Bedtime Audio (#2 Peak)",
    },
]

# Steady 2-3 Videos/Day Auto Schedule for Aged Verified Channel (controlled via STORY_WARMUP_STAGE)
# Set STORY_WARMUP_STAGE=auto to start at 2/day (Days 1-2) and hold steady at 3/day (Day 3+) rotating all 4 pillars!
WARMUP_ACTIVE_SLOTS = {
    "paused": [],             # Manual hold -> skips gracefully (0 quota)
    "warmup1": [3],           # Manual 1 Long/day (Prime Evening 23:00 VN) -> 2,150 units/day
    "warmup2": [2, 3],        # Manual 2 Long/day (18:00, 23:00 VN)        -> 4,300 units/day
    "warmup3": [1, 3, 4],     # Manual 3 Long/day (13:30, 23:00, 02:30 VN) -> 6,450 units/day
    "full": [1, 2, 3, 4],     # Manual 4 Long/day (Full DACH Prime-Time)   -> 8,600 / 10,000 units/day!
}


def resolve_effective_warmup_stage(stage_env: str, start_date_utc: str, today_utc: str) -> tuple[str, list[int]]:
    """Resolve effective stage & active slots. 'auto' runs 2/day (Days 1-2) then steady 3/day rotating all 4 pillars."""
    st = (stage_env or "auto").strip().lower()
    if st != "auto":
        return st, list(WARMUP_ACTIVE_SLOTS.get(st, WARMUP_ACTIVE_SLOTS["warmup3"]))
    if not start_date_utc:
        return "warmup3", list(WARMUP_ACTIVE_SLOTS["warmup3"])
    from datetime import date

    d_start = date.fromisoformat(start_date_utc)
    d_today = date.fromisoformat(today_utc)
    delta = (d_today - d_start).days
    if delta < 0:
        return "pre_launch", []
    if delta == 0:
        return "auto->2/day (Day 1: Lunch+Evening)", [2, 3]
    if delta == 1:
        return "auto->2/day (Day 2: Morning+Bedtime)", [1, 4]
    # Steady 3/day forever from Day 3+: always hit #1 Evening Peak (Slot 3) & #2 Bedtime Peak (Slot 4) + rotate Slot 2/1
    if delta % 2 == 0:
        return "auto->3/day steady (Lunch+Evening+Bedtime)", [2, 3, 4]
    return "auto->3/day steady (Morning+Evening+Bedtime)", [1, 3, 4]

# Gemini Free Tier Verified Models (ordered by real 2026-12-10 AI Studio quotas: 500 RPD Lite first -> 20 RPD fallbacks)
GEMINI_MODELS = [
    "gemini-3.5-flash-lite",   # 15 RPM | 250K TPM | 500 RPD (Primary #1)
    "gemini-3.1-flash-lite",   # 15 RPM | 250K TPM | 500 RPD (Primary #2)
    "gemini-2.5-flash-lite",   # 10 RPM | 250K TPM |  20 RPD (Fast Fallback #1)
    "gemini-3-flash-preview",  #  5 RPM | 250K TPM |  20 RPD (Fallback #2)
    "gemini-3.6-flash",        #  5 RPM | 250K TPM |  20 RPD (Fallback #3)
    "gemini-3.8-flash",        #  5 RPM | 250K TPM |  20 RPD (Fallback #4)
    "gemini-4-hydrogen",       #  5 RPM | 250K TPM |  20 RPD (Fallback #5)
]
LOCAL_GEMINI_KEY_IDS = ["key_10", "key_11", "key_13", "key_09", "key_02"]

# Anti-AI Slop & Preachy Ending Guards (German + General)
GERMAN_AI_CLICHES = [
    "tauchen wir ein",
    "willkommen zurück auf meinem kanal",
    "hallo zusammen und herzlich willkommen",
    "vergiss nicht zu abonnieren",
    "in der heutigen geschichte werden wir",
    "wie ein leuchtfeuer der hoffnung",
    "ein zeugnis dafür",
    "ein faszinierendes kapitel",
    "schnall dich an",
    "zusammenfassend lässt sich sagen",
    "im reich der",
    "was lehrt uns diese geschichte",
    "diese geschichte zeigt uns",
    "sie zeigt uns unmissverständlich",
    "die moral dieser geschichte",
    "sterile panik",
]

AD_UNSAFE_TERMS = [
    "selbstmord",
    "suizid",
    "umbringen",
    "vergewaltigung",
    "mordwaffe",
    "blutbad",
    "folter",
    "drogendealer",
    "kokain",
    "heroin",
    "pornografie",
    "pädophil",
    "nazi",
    "hitler",
    "terroranschlag",
    "for kids",
    "made for kids",
    "speziell für kinder",
    "für kinder geeignet",
    "kinderlied",
]


def find_font_path(filename: str) -> Path:
    p = FONTS_DIR / filename
    if p.exists():
        return p
    fallback = FONTS_DIR / "BeVietnamPro-ExtraBold.ttf"
    if fallback.exists():
        return fallback
    raise FileNotFoundError(f"Font not found: {p}")
