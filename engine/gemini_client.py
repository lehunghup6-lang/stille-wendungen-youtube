"""Multi-key Free Tier Gemini API client with deterministic rotation and JSON parsing.

Loads keys dynamically from:
  1. ENV `GEMINI_API_KEYS` (comma/newline separated — GitHub Actions Secret)
  2. ENV `GEMINI_API_KEY` / `GOOGLE_API_KEY`
  3. Local global skill store `~/.gemini/config/gemini-api-keys/keys.json` (filtered by LOCAL_GEMINI_KEY_IDS)
Never hardcodes API keys in source code.
"""
from __future__ import annotations

import base64
import json
import os
import re
import time
from pathlib import Path
from typing import Any

import requests

from config.settings import GEMINI_MODELS, LOCAL_GEMINI_KEY_IDS, STATE_DIR

_KEY_CURSOR = 0
_SKIPPED_MODELS: set[str] = set()


def load_gemini_keys() -> list[str]:
    keys: list[str] = []
    seen: set[str] = set()

    def _add(val: str) -> None:
        v = (val or "").strip()
        if v and v not in seen and len(v) >= 20:
            seen.add(v)
            keys.append(v)

    raw_multi = os.environ.get("GEMINI_API_KEYS", "")
    for part in re.split(r"[\n,;]+", raw_multi):
        _add(part)

    for env_name in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        _add(os.environ.get(env_name, ""))

    local_override = STATE_DIR / "gemini.local.json"
    if local_override.exists():
        try:
            data = json.loads(local_override.read_text(encoding="utf-8"))
            for item in data.get("keys", []):
                _add(str(item))
        except Exception:
            pass

    global_store = Path.home() / ".gemini" / "config" / "gemini-api-keys" / "keys.json"
    if global_store.exists():
        try:
            data = json.loads(global_store.read_text(encoding="utf-8"))
            entries = data.get("keys", data) if isinstance(data, dict) else data
            by_id: dict[str, str] = {}
            if isinstance(entries, list):
                for row in entries:
                    if isinstance(row, dict) and row.get("status", "active") in ("active", "ok", ""):
                        kid = str(row.get("id", ""))
                        val = str(row.get("key") or row.get("api_key") or "")
                        if kid and val:
                            by_id[kid] = val
            elif isinstance(entries, dict):
                for kid, row in entries.items():
                    if isinstance(row, dict) and row.get("status", "active") in ("active", "ok", ""):
                        val = str(row.get("key") or row.get("api_key") or "")
                        if val:
                            by_id[str(kid)] = val
            for kid in LOCAL_GEMINI_KEY_IDS:
                if kid in by_id:
                    _add(by_id[kid])
            for kid, val in by_id.items():
                if kid not in LOCAL_GEMINI_KEY_IDS:
                    _add(val)
        except Exception:
            pass

    return keys


def _extract_json_block(text: str) -> Any:
    s = (text or "").strip()
    if s.startswith("```"):
        s = re.sub(r"^```(?:json)?\s*", "", s)
        s = re.sub(r"\s*```$", "", s)
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        m = re.search(r"(\{[\s\S]*\}|\[[\s\S]*\])", s)
        if m:
            return json.loads(m.group(1))
        raise


def call_gemini_vision_json(
    prompt: str,
    image_path: Path,
    *,
    system_instruction: str = "",
    temperature: float = 0.2,
    max_output_tokens: int = 2048,
    timeout: int = 45,
) -> Any:
    """Call Gemini Multimodal Vision REST API with a local JPG/PNG image (Sticky-Key, rotate models inside 1 key first!)."""
    global _KEY_CURSOR
    keys = load_gemini_keys()
    if not keys:
        raise RuntimeError("No Gemini API key found for Vision audit.")
    img_bytes = Path(image_path).read_bytes()
    mime = "image/png" if str(image_path).lower().endswith(".png") else "image/jpeg"
    b64_img = base64.b64encode(img_bytes).decode("ascii")

    last_err: Exception | None = None
    active_models = [m for m in GEMINI_MODELS if m not in _SKIPPED_MODELS] or list(GEMINI_MODELS)

    # Sticky-key loop: stay on 1 healthy key and rotate models INSIDE that key first!
    for key_step in range(min(len(keys), 2)):
        key_idx = (_KEY_CURSOR + key_step) % len(keys)
        key = keys[key_idx]
        count_503_on_key = 0
        for model in active_models:
            if model in _SKIPPED_MODELS:
                continue
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
            payload: dict[str, Any] = {
                "contents": [
                    {
                        "role": "user",
                        "parts": [
                            {"text": prompt},
                            {"inline_data": {"mime_type": mime, "data": b64_img}},
                        ],
                    }
                ],
                "generationConfig": {
                    "temperature": temperature,
                    "maxOutputTokens": max_output_tokens,
                    "responseMimeType": "application/json",
                },
            }
            if system_instruction.strip():
                payload["systemInstruction"] = {"parts": [{"text": system_instruction.strip()}]}
            try:
                resp = requests.post(
                    url,
                    headers={"Content-Type": "application/json", "x-goog-api-key": key},
                    json=payload,
                    timeout=timeout,
                )
                if resp.status_code == 200:
                    # Stick to this healthy key (do NOT hop keys after 200 OK!)
                    _KEY_CURSOR = key_idx
                    body = resp.json()
                    cand = (body.get("candidates") or [{}])[0]
                    parts = (cand.get("content") or {}).get("parts") or []
                    raw_text = "".join(str(p.get("text", "")) for p in parts)
                    if not raw_text.strip():
                        raise ValueError(f"Empty vision response from {model}")
                    return _extract_json_block(raw_text)
                if resp.status_code in (503, 500):
                    count_503_on_key += 1
                    last_err = RuntimeError(f"Vision HTTP {resp.status_code} ({model}): {resp.text[:180]}")
                    time.sleep(1.5)
                    continue
                if resp.status_code == 429:
                    last_err = RuntimeError(f"Vision HTTP 429 ({model}): {resp.text[:180]}")
                    time.sleep(1.0)
                    continue
                if resp.status_code in (401, 403):
                    last_err = RuntimeError(f"Vision key#{key_idx} HTTP {resp.status_code}: {resp.text[:180]}")
                    break  # Key-level auth error -> move to next backup key
                if resp.status_code == 404:
                    continue
                last_err = RuntimeError(f"Vision HTTP {resp.status_code} ({model}): {resp.text[:180]}")
            except requests.exceptions.Timeout as exc:
                last_err = exc
                _SKIPPED_MODELS.add(model)
            except Exception as exc:
                last_err = exc
                time.sleep(0.8)
        # If Google-wide 503 outage hit >=3 models on this key, do NOT spam backup keys!
        if count_503_on_key >= 3:
            break

    raise RuntimeError(f"All Gemini Vision models failed on sticky key. Last error: {last_err}")


def _get_cf_ai_creds() -> tuple[str, str]:
    acct = (os.environ.get("CF_ACCOUNT_ID") or os.environ.get("CLOUDFLARE_ACCOUNT_ID") or "").strip()
    tok = (os.environ.get("CF_API_TOKEN") or os.environ.get("CLOUDFLARE_API_TOKEN") or "").strip()
    if acct and tok:
        return acct, tok
    for p in (
        STATE_DIR / "cloudflare.local.json",
        Path.home() / ".gemini" / "config" / "cloudflare" / "credentials.json",
    ):
        if p.exists():
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
                a = str(d.get("account_id") or d.get("CF_ACCOUNT_ID") or "").strip()
                t = str(d.get("api_token") or d.get("CF_API_TOKEN") or "").strip()
                if a and t:
                    return a, t
            except Exception:
                continue
    return "", ""


def _call_cloudflare_llama_json(
    prompt: str,
    *,
    system_instruction: str = "",
    temperature: float = 0.65,
    max_output_tokens: int = 4096,
    timeout: int = 60,
) -> Any:
    """Emergency zero-downtime fallback via Cloudflare Workers AI Llama-3.3-70B when Google Gemini has 503 outage."""
    acct, tok = _get_cf_ai_creds()
    if not (acct and tok):
        raise RuntimeError("No Cloudflare Workers AI credentials available for emergency LLM fallback.")
    model = "@cf/meta/llama-3.3-70b-instruct-fp8-fast"
    url = f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/run/{model}"
    sys_msg = (system_instruction.strip() + "\n\n" if system_instruction.strip() else "") + (
        "CRITICAL: Return ONLY raw valid JSON matching the exact requested schema — zero markdown fences, zero commentary."
    )
    payload = {
        "messages": [
            {"role": "system", "content": sys_msg},
            {"role": "user", "content": prompt},
        ],
        "temperature": min(1.0, max(0.05, float(temperature))),
        "max_tokens": min(4096, int(max_output_tokens)),
    }
    resp = requests.post(
        url,
        headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json"},
        json=payload,
        timeout=timeout,
    )
    if resp.status_code != 200:
        raise RuntimeError(f"CF Llama HTTP {resp.status_code}: {resp.text[:220]}")
    body = resp.json()
    res = body.get("result") or {}
    raw_text = ""
    if isinstance(res, dict):
        if isinstance(res.get("response"), (dict, list)):
            return res["response"]
        if isinstance(res.get("response"), str) and res["response"].strip():
            raw_text = res["response"]
        elif isinstance(res.get("choices"), list) and res["choices"]:
            msg = (res["choices"][0] or {}).get("message") or {}
            raw_text = str(msg.get("content") or "")
    if not raw_text.strip():
        raise ValueError("Empty response from Cloudflare Llama-3.3-70B fallback")
    return _extract_json_block(raw_text)


def call_gemini_json(
    prompt: str,
    *,
    system_instruction: str = "",
    temperature: float = 0.72,
    max_output_tokens: int = 8192,
    timeout: int = 45,
) -> Any:
    """Call Gemini REST API with STICKY-KEY policy: rotate models INSIDE 1 key first; never spam backup keys!

    - Normal operation stays strictly on 1 healthy key (`_KEY_CURSOR`), rotating across its models
      (3.5-flash-lite -> 3.1-flash-lite -> 2.5-flash-lite -> 3-flash-preview -> 3.6-flash -> 3.8-flash -> 4-hydrogen).
    - Google-wide HTTP 503 outage: cools down 18s and retries the SAME key's Lite models once, then
      falls back cleanly to Cloudflare Workers AI Llama-3.3-70B without touching backup Gemini keys.
    - Backup key is ONLY promoted when the current key exhausts 429 across all models or hits 401/403.
    """
    global _KEY_CURSOR
    keys = load_gemini_keys()
    if not keys:
        raise RuntimeError(
            "No Gemini API key found! Set GEMINI_API_KEYS secret or configure global gemini-api-keys."
        )

    last_err: Exception | None = None
    active_models = [m for m in GEMINI_MODELS if m not in _SKIPPED_MODELS] or list(GEMINI_MODELS)

    def _try_models_on_key(key_idx: int, model_list: list[str]) -> tuple[Any | None, int, int, bool]:
        """Try models sequentially on ONE single key. Returns (result, count_503, count_429, key_dead)."""
        nonlocal last_err
        key = keys[key_idx]
        c503 = 0
        c429 = 0
        for model in model_list:
            if model in _SKIPPED_MODELS:
                continue
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
            payload: dict[str, Any] = {
                "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {
                    "temperature": temperature,
                    "maxOutputTokens": max_output_tokens,
                    "responseMimeType": "application/json",
                },
            }
            if system_instruction.strip():
                payload["systemInstruction"] = {"parts": [{"text": system_instruction.strip()}]}

            try:
                resp = requests.post(
                    url,
                    headers={"Content-Type": "application/json", "x-goog-api-key": key},
                    json=payload,
                    timeout=timeout,
                )
                if resp.status_code == 200:
                    body = resp.json()
                    cand = (body.get("candidates") or [{}])[0]
                    parts = (cand.get("content") or {}).get("parts") or []
                    raw_text = "".join(str(p.get("text", "")) for p in parts)
                    if not raw_text.strip():
                        raise ValueError(f"Empty response from {model}")
                    return _extract_json_block(raw_text), c503, c429, False

                if resp.status_code in (503, 500):
                    c503 += 1
                    last_err = RuntimeError(f"HTTP {resp.status_code} ({model}): {resp.text[:220]}")
                    print(f"  [Gemini] key#{key_idx} | {model} HTTP {resp.status_code}, switching model...", flush=True)
                    time.sleep(1.5)
                    continue
                if resp.status_code == 429:
                    c429 += 1
                    last_err = RuntimeError(f"HTTP 429 ({model}): {resp.text[:220]}")
                    print(f"  [Gemini] key#{key_idx} | {model} HTTP 429, switching model...", flush=True)
                    time.sleep(1.2)
                    continue
                if resp.status_code in (401, 403):
                    last_err = RuntimeError(f"Key#{key_idx} HTTP {resp.status_code}: {resp.text[:220]}")
                    print(f"  [Gemini] key#{key_idx} auth/permission error HTTP {resp.status_code}; switching to backup key.", flush=True)
                    return None, c503, c429, True
                if resp.status_code == 404:
                    last_err = RuntimeError(f"Model unavailable {model} on key#{key_idx}: HTTP 404")
                    continue
                last_err = RuntimeError(f"HTTP {resp.status_code} ({model}): {resp.text[:220]}")
                print(f"  [Gemini] key#{key_idx} | {model} HTTP {resp.status_code}, switching model...", flush=True)
            except requests.exceptions.Timeout as exc:
                last_err = exc
                print(f"  [Gemini] key#{key_idx} | {model} timeout ({timeout}s), skipping model for run...", flush=True)
                _SKIPPED_MODELS.add(model)
            except Exception as exc:
                last_err = exc
                print(f"  [Gemini] key#{key_idx} | {model} err ({type(exc).__name__}), switching model...", flush=True)
                time.sleep(0.8)
        return None, c503, c429, False

    # Step 1: Rotate all models INSIDE current sticky key first (never hop keys while current key is alive!)
    cur_idx = _KEY_CURSOR % len(keys)
    res, c503, c429, key_dead = _try_models_on_key(cur_idx, active_models)
    if res is not None:
        return res

    # Step 2: If Google server had a transient 503 overload (>=3 models returned 503 on same key),
    # cool down 18s and retry the SAME key's Lite models — do NOT hammer backup keys during Google outage!
    if c503 >= 3 and not key_dead:
        print(f"  [Gemini] Server-side 503 spike on key#{cur_idx}; cooling down 18s before retrying same key...", flush=True)
        time.sleep(18)
        lite_retry = [m for m in ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-2.5-flash-lite") if m not in _SKIPPED_MODELS]
        res2, _, _, _ = _try_models_on_key(cur_idx, lite_retry)
        if res2 is not None:
            return res2
    elif len(keys) > 1 and (key_dead or c429 >= 2):
        # Genuine key-level exhaustion (429 across models) or key auth failure -> calmly promote ONE backup key!
        next_idx = (cur_idx + 1) % len(keys)
        print(f"  [Gemini] key#{cur_idx} exhausted/blocked (429={c429}, dead={key_dead}); promoting backup key#{next_idx}...", flush=True)
        res_bk, _, _, _ = _try_models_on_key(next_idx, active_models)
        if res_bk is not None:
            _KEY_CURSOR = next_idx  # Stick to the newly promoted backup key!
            return res_bk

    # Step 3 Emergency Fallback: Cloudflare Workers AI Llama-3.3-70B (100% independent of Google!)
    try:
        print("  [Gemini -> CF Fallback] Google Gemini unavailable; switching seamlessly to Cloudflare Llama-3.3-70B...", flush=True)
        return _call_cloudflare_llama_json(
            prompt,
            system_instruction=system_instruction,
            temperature=temperature,
            max_output_tokens=max_output_tokens,
        )
    except Exception as cf_exc:
        print(f"  [CF Fallback] Failed: {cf_exc}", flush=True)

    raise RuntimeError(f"Sticky Gemini key + CF fallback failed. Last error: {last_err}")
