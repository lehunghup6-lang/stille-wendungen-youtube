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
    """Call Gemini Multimodal Vision REST API with a local JPG/PNG image, returning parsed JSON."""
    global _KEY_CURSOR
    keys = load_gemini_keys()
    if not keys:
        raise RuntimeError("No Gemini API key found for Vision audit.")
    img_bytes = Path(image_path).read_bytes()
    mime = "image/png" if str(image_path).lower().endswith(".png") else "image/jpeg"
    b64_img = base64.b64encode(img_bytes).decode("ascii")

    last_err: Exception | None = None
    active_models = [m for m in GEMINI_MODELS if m not in _SKIPPED_MODELS] or list(GEMINI_MODELS)
    for model in active_models:
        consecutive_timeouts = 0
        for attempt in range(min(len(keys), 3)):
            key_idx = (_KEY_CURSOR + attempt) % len(keys)
            key = keys[key_idx]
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
                    _KEY_CURSOR = (key_idx + 1) % len(keys)
                    body = resp.json()
                    cand = (body.get("candidates") or [{}])[0]
                    parts = (cand.get("content") or {}).get("parts") or []
                    raw_text = "".join(str(p.get("text", "")) for p in parts)
                    if not raw_text.strip():
                        raise ValueError(f"Empty vision response from {model}")
                    return _extract_json_block(raw_text)
                if resp.status_code in (429, 503, 500):
                    last_err = RuntimeError(f"Vision HTTP {resp.status_code} ({model}): {resp.text[:180]}")
                    time.sleep(1.2 + attempt * 0.6)
                    continue
                if resp.status_code == 404:
                    _SKIPPED_MODELS.add(model)
                    break
                last_err = RuntimeError(f"Vision HTTP {resp.status_code} ({model}): {resp.text[:180]}")
            except requests.exceptions.Timeout as exc:
                last_err = exc
                consecutive_timeouts += 1
                if consecutive_timeouts >= 2:
                    _SKIPPED_MODELS.add(model)
                    break
            except Exception as exc:
                last_err = exc
                time.sleep(0.8)

    raise RuntimeError(f"All Gemini Vision keys/models failed. Last error: {last_err}")


def call_gemini_json(
    prompt: str,
    *,
    system_instruction: str = "",
    temperature: float = 0.72,
    max_output_tokens: int = 8192,
    timeout: int = 45,
) -> Any:
    """Call Gemini REST API expecting valid JSON, rotating cleanly across models & keys."""
    global _KEY_CURSOR
    keys = load_gemini_keys()
    if not keys:
        raise RuntimeError(
            "No Gemini API key found! Set GEMINI_API_KEYS secret or configure global gemini-api-keys."
        )

    last_err: Exception | None = None
    active_models = [m for m in GEMINI_MODELS if m not in _SKIPPED_MODELS] or list(GEMINI_MODELS)
    for model in active_models:
        consecutive_timeouts = 0
        for attempt in range(min(len(keys), 3)):
            key_idx = (_KEY_CURSOR + attempt) % len(keys)
            key = keys[key_idx]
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
                    headers={
                        "Content-Type": "application/json",
                        "x-goog-api-key": key,
                    },
                    json=payload,
                    timeout=timeout,
                )
                if resp.status_code == 200:
                    _KEY_CURSOR = (key_idx + 1) % len(keys)
                    body = resp.json()
                    cand = (body.get("candidates") or [{}])[0]
                    parts = (cand.get("content") or {}).get("parts") or []
                    raw_text = "".join(str(p.get("text", "")) for p in parts)
                    if not raw_text.strip():
                        raise ValueError(f"Empty response from {model}")
                    return _extract_json_block(raw_text)

                if resp.status_code in (429, 503, 500):
                    last_err = RuntimeError(f"HTTP {resp.status_code} ({model}): {resp.text[:220]}")
                    print(f"  [Gemini] {model} key#{key_idx} HTTP {resp.status_code}, rotating...", flush=True)
                    time.sleep(1.2 + attempt * 0.6)
                    continue
                if resp.status_code == 404:
                    last_err = RuntimeError(f"Model unavailable {model}: HTTP 404")
                    _SKIPPED_MODELS.add(model)
                    break
                last_err = RuntimeError(f"HTTP {resp.status_code} ({model}): {resp.text[:220]}")
                print(f"  [Gemini] {model} key#{key_idx} HTTP {resp.status_code}, rotating...", flush=True)
            except requests.exceptions.Timeout as exc:
                last_err = exc
                consecutive_timeouts += 1
                print(f"  [Gemini] {model} key#{key_idx} timeout ({timeout}s), rotating...", flush=True)
                if consecutive_timeouts >= 2:
                    _SKIPPED_MODELS.add(model)
                    print(f"  [Gemini] Circuit-breaker: skipping slow model '{model}' for rest of run.", flush=True)
                    break
            except Exception as exc:
                last_err = exc
                print(f"  [Gemini] {model} key#{key_idx} err ({type(exc).__name__}), rotating...", flush=True)
                time.sleep(0.8)

    raise RuntimeError(f"All Gemini keys/models failed. Last error: {last_err}")
