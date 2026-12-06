"""3-Layer Anti-Duplication Store for Multi-Year Storytelling Pipeline:
  Layer 1: Exact Canonical Slug (accent/umlaut normalized)
  Layer 2: Core Entity Fingerprint (top 5 conflict/subject tokens sorted)
  Layer 3: Fuzzy Title / Plot Similarity (difflib.SequenceMatcher >= 0.76)
"""
from __future__ import annotations

import difflib
import re
import unicodedata
from typing import Iterable

STOPWORDS = {
    # German
    "der", "die", "das", "ein", "eine", "einen", "einem", "einer", "und", "oder", "aber",
    "doch", "als", "wie", "mit", "von", "aus", "bei", "nach", "vor", "für", "fuer", "über",
    "ueber", "unter", "mein", "meine", "meinen", "meiner", "sein", "seine", "ihr", "ihre",
    "uns", "unser", "ich", "du", "er", "sie", "wir", "war", "hat", "hatte", "wurde", "wird",
    "nicht", "kein", "keine", "mich", "sich", "mir", "dir", "ihm", "den", "dem", "des",
    "wahre", "geschichte", "geschichten", "hoerbuch", "hörbuch", "deutsch", "drama", "karma",
    # Vietnamese
    "cua", "va", "la", "mot", "nhung", "cac", "nguoi", "khi", "cho", "voi", "trong", "nhu",
    "bi", "duoc", "khong", "da", "se", "dang", "truyen", "audio", "so", "tap", "full",
    # English
    "the", "and", "for", "that", "with", "this", "from", "they", "what", "when", "after",
    "before", "story", "stories", "revenge", "aita", "update",
}


def canonical_slug(text: str) -> str:
    s = (text or "").lower().strip()
    s = (
        s.replace("ä", "ae")
        .replace("ö", "oe")
        .replace("ü", "ue")
        .replace("ß", "ss")
        .replace("đ", "d")
    )
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s


def entity_fingerprint(text: str) -> str:
    slug = canonical_slug(text)
    toks = [t for t in slug.split("-") if len(t) >= 3 and t not in STOPWORDS]
    uniq = sorted(set(toks))
    return "|".join(uniq[:6])


def is_duplicate(candidate_text: str, existing_texts: Iterable[str], threshold: float = 0.76) -> tuple[bool, str]:
    c_slug = canonical_slug(candidate_text)
    c_fp = entity_fingerprint(candidate_text)
    if not c_slug:
        return True, "empty_slug"

    for old in existing_texts:
        o_slug = canonical_slug(old)
        if not o_slug:
            continue
        # Layer 1: Exact slug
        if c_slug == o_slug:
            return True, f"layer1_exact:{o_slug[:48]}"
        # Layer 2: Core entity fingerprint overlap
        o_fp = entity_fingerprint(old)
        if c_fp and o_fp and c_fp == o_fp:
            return True, f"layer2_entity:{c_fp[:48]}"
        c_set = set(c_fp.split("|")) if c_fp else set()
        o_set = set(o_fp.split("|")) if o_fp else set()
        if len(c_set) >= 4 and len(o_set) >= 4:
            jacc = len(c_set & o_set) / max(1, len(c_set | o_set))
            if jacc >= 0.72:
                return True, f"layer2_jaccard:{jacc:.2f}"
        # Layer 3: Fuzzy similarity
        ratio = difflib.SequenceMatcher(None, c_slug, o_slug).ratio()
        if ratio >= threshold:
            return True, f"layer3_fuzzy:{ratio:.2f}"

    return False, ""
