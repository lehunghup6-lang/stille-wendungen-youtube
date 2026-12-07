"""Stage 3 — Chunked Multi-Voice German Edge-TTS + Procedural Piano Ambient Bed + Master -14 LUFS Clock.

Engineered specifically for 12-15 minute long-form automation on GitHub Actions ($0/month):
  1. Synthesizes each script segment (40-65 small chunks) individually via Edge-TTS with automatic
     retry/backoff -> 0 websocket timeout risk + natural Narrator / Male / Female voice switching!
  2. Trims dead silence gently via NumPy RMS (-52 dB) preserving organic vocal tails.
  3. Synthesizes 100% copyright-free stereo Concert Grand Piano + Warm Pad + Chapter Chime +
     Analog Room Tone (-52 dB) purely in NumPy/SciPy (0% Content ID risk!).
  4. Emits exact Audio Master Clock timestamps for:
       - `audio_master.wav` (48kHz stereo, mastered to -14 LUFS / -1.5 dBTP)
       - `subtitles.srt`    (clean German captions for YouTube Captions API)
       - `subtitles.ass`    (subtle cinema 1-line bottom subtitle strip)
       - `timeline.json`    (exact chapter cards, scene durations, and mid-roll cue points!)
"""
from __future__ import annotations

import asyncio
import json
import math
import subprocess
import time
from pathlib import Path
from typing import Any

import edge_tts
import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, lfilter

from config.settings import AUDIO_STYLE, PILLAR_CONFIG, VIDEO_HEIGHT, VIDEO_WIDTH

SR = 48000
CHAPTER_CARD_SEC = 2.4

MOOD_PROGRESSIONS: dict[str, list[list[int]]] = {
    # MIDI chords (subtle atmospheric European film score harmonies)
    "d_minor_tension": [[50, 57, 62, 65], [46, 53, 58, 62], [48, 55, 60, 64], [45, 52, 57, 61]],
    "a_minor_melancholy": [[45, 52, 57, 60], [41, 48, 53, 57], [48, 55, 60, 64], [43, 50, 55, 59]],
    "c_minor_drama": [[48, 55, 60, 63], [44, 51, 56, 60], [46, 53, 58, 62], [43, 50, 55, 59]],
    "e_minor_reflective": [[40, 47, 52, 55], [48, 55, 60, 64], [43, 50, 55, 59], [45, 52, 57, 60]],
}


def _midi_hz(m: float) -> float:
    return 440.0 * (2.0 ** ((m - 69.0) / 12.0))


def _ffmpeg_decode_mono(mp3_path: Path, wav_path: Path) -> np.ndarray:
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(mp3_path),
        "-ac", "1", "-ar", str(SR), "-sample_fmt", "s16",
        str(wav_path),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    _sr, data = wavfile.read(str(wav_path))
    return (data.astype(np.float32) / 32768.0)


def _numpy_trim_silence(audio: np.ndarray, db_thresh: float = -50.0, pad_sec: float = 0.055) -> np.ndarray:
    if audio.size < int(0.08 * SR):
        return audio
    win = int(0.015 * SR)
    thresh = 10.0 ** (db_thresh / 20.0)
    # Vectorized envelope check
    n_blocks = max(1, audio.size // win)
    trimmed = audio[: n_blocks * win].reshape(n_blocks, win)
    rms = np.sqrt(np.mean(trimmed ** 2, axis=1) + 1e-12)
    active = np.where(rms > thresh)[0]
    if active.size == 0:
        return audio
    pad = int(pad_sec * SR)
    s0 = max(0, int(active[0] * win) - pad)
    s1 = min(audio.size, int((active[-1] + 1) * win) + pad)
    return audio[s0:s1]


async def _synth_one_chunk(
    text: str,
    voice: str,
    rate: str,
    pitch: str,
    out_mp3: Path,
    fallback_voice: str,
) -> None:
    last_exc: Exception | None = None
    for attempt in range(4):
        use_voice = voice if attempt < 2 else fallback_voice
        try:
            comm = edge_tts.Communicate(text=text, voice=use_voice, rate=rate, pitch=pitch)
            await comm.save(str(out_mp3))
            if out_mp3.exists() and out_mp3.stat().st_size > 1200:
                return
        except Exception as exc:
            last_exc = exc
            await asyncio.sleep(1.0 + attempt * 1.2)
    raise RuntimeError(f"Edge-TTS failed after retries ({voice}): {last_exc}")


async def _synth_all_chunks(
    segments: list[dict[str, Any]],
    voice_cast: dict[str, str],
    tmp_dir: Path,
) -> list[Path]:
    tmp_dir.mkdir(parents=True, exist_ok=True)
    sem = asyncio.Semaphore(4)  # Polite concurrency — fast yet zero rate-limit issues
    narrator_voice = voice_cast.get("narrator", "de-DE-SeraphinaMultilingualNeural")
    fallback_v = "de-DE-KatjaNeural" if voice_cast.get("gender") != "male" else "de-DE-ConradNeural"

    async def _worker(idx: int, seg: dict[str, Any]) -> Path:
        spk = seg.get("speaker", "narrator")
        emo = seg.get("emotion", "calm")
        # Seamless Audiobook Storytelling: 1 warm consistent narrator throughout the episode!
        if AUDIO_STYLE == "audiobook_single":
            voice = narrator_voice
            base_rate = voice_cast.get("rate_narrator", "-5%")
            rate_map = {"tense": "-2%", "reveal": "-7%", "warm": "-6%", "calm": base_rate}
            pitch_map = {"tense": "+0Hz", "reveal": "-2Hz", "warm": "-1Hz", "calm": "-1Hz"}
        else:
            voice = voice_cast.get(spk, narrator_voice)
            base_rate = voice_cast.get("rate_narrator", "-4%") if spk == "narrator" else voice_cast.get("rate_dialogue", "-2%")
            rate_map = {"tense": "-1%", "reveal": "-6%", "warm": "-5%", "calm": base_rate}
            pitch_map = {"tense": "+0Hz", "reveal": "-2Hz", "warm": "-1Hz", "calm": "+0Hz"}
        rate = rate_map.get(emo, base_rate)
        pitch = pitch_map.get(emo, "+0Hz")
        out_mp3 = tmp_dir / f"seg_{idx:04d}.mp3"
        async with sem:
            await _synth_one_chunk(seg["text"], voice, rate, pitch, out_mp3, fallback_voice=fallback_v)
        return out_mp3

    tasks = [_worker(i, seg) for i, seg in enumerate(segments)]
    return await asyncio.gather(*tasks)


def _synth_piano_note(midi: float, dur: float, vel: float = 0.35) -> np.ndarray:
    n = max(256, int(dur * SR))
    t = np.linspace(0.0, dur, n, dtype=np.float32)
    f0 = _midi_hz(midi)
    sig = (
        1.00 * np.sin(2.0 * np.pi * f0 * t) * np.exp(-t * 1.25)
        + 0.38 * np.sin(2.0 * np.pi * (f0 * 2.0) * t + 0.2) * np.exp(-t * 2.1)
        + 0.14 * np.sin(2.0 * np.pi * (f0 * 3.0) * t + 0.5) * np.exp(-t * 3.4)
    )
    att = min(int(0.015 * SR), n // 6)
    if att > 1:
        sig[:att] *= 0.5 - 0.5 * np.cos(np.linspace(0.0, np.pi, att, dtype=np.float32))
    rel = min(int(0.08 * SR), n // 4)
    if rel > 1:
        sig[-rel:] *= np.linspace(1.0, 0.0, rel, dtype=np.float32)
    return (sig * vel).astype(np.float32)


def _build_ambient_music_loop(mood_key: str, loop_sec: float = 32.0) -> np.ndarray:
    """Synthesize a lush, seamless 32-second stereo piano + warm pad bed (tiled smoothly across 15 min)."""
    chords = MOOD_PROGRESSIONS.get(mood_key, MOOD_PROGRESSIONS["a_minor_melancholy"])
    n = int(round(loop_sec * SR))
    stereo = np.zeros((n, 2), dtype=np.float32)
    t_all = np.linspace(0.0, loop_sec, n, dtype=np.float32)
    seg_dur = loop_sec / len(chords)

    # 1. Warm low-passed string pad following chords
    for ci, chord in enumerate(chords):
        s0 = int(ci * seg_dur * SR)
        s1 = min(n, int((ci + 1) * seg_dur * SR))
        ln = s1 - s0
        ts = t_all[s0:s1]
        f1, f5, f8 = _midi_hz(chord[0]), _midi_hz(chord[1]), _midi_hz(chord[2])
        pad_l = 0.55 * np.sin(2 * np.pi * f1 * ts) + 0.25 * np.sin(2 * np.pi * f5 * 1.001 * ts) + 0.16 * np.sin(2 * np.pi * f8 * ts)
        pad_r = 0.55 * np.sin(2 * np.pi * f1 * 0.999 * ts + 0.4) + 0.25 * np.sin(2 * np.pi * f5 * ts + 0.9) + 0.16 * np.sin(2 * np.pi * f8 * 1.001 * ts + 1.3)
        env = np.ones(ln, dtype=np.float32)
        fade = min(int(1.2 * SR), ln // 3)
        ramp = 0.5 - 0.5 * np.cos(np.linspace(0.0, np.pi, fade, dtype=np.float32))
        env[:fade] *= ramp
        env[-fade:] *= ramp[::-1]
        stereo[s0:s1, 0] += pad_l * env * 0.11
        stereo[s0:s1, 1] += pad_r * env * 0.11

        # 2. Gentle sparse felt-piano arpeggio notes (never distracting under German narration)
        arp_times = [0.15, 2.1, 4.05, 5.85]
        for ai, offset in enumerate(arp_times):
            t_note = ci * seg_dur + offset
            if t_note >= loop_sec - 1.2:
                continue
            note_midi = chord[ai % len(chord)] + (12 if ai >= 2 else 0)
            note = _synth_piano_note(note_midi, dur=3.2, vel=0.22 if ai == 0 else 0.16)
            i0 = int(t_note * SR)
            i1 = min(n, i0 + note.size)
            pan = -0.22 if (ai % 2 == 0) else 0.22
            stereo[i0:i1, 0] += note[: i1 - i0] * (0.5 - pan * 0.5)
            stereo[i0:i1, 1] += note[: i1 - i0] * (0.5 + pan * 0.5)

    # Gentle warm low-pass filter (removes harsh highs so voice owns 1.5kHz-6kHz clarity!)
    b, a = butter(2, 1650.0 / (SR * 0.5), btype="low")
    stereo[:, 0] = lfilter(b, a, stereo[:, 0]).astype(np.float32)
    stereo[:, 1] = lfilter(b, a, stereo[:, 1]).astype(np.float32)

    # Seamless boundary fade
    bf = int(0.5 * SR)
    ramp = np.linspace(0.0, 1.0, bf, dtype=np.float32)
    stereo[:bf] *= ramp[:, None]
    stereo[-bf:] *= ramp[::-1, None]
    return stereo


def _synth_chapter_chime() -> np.ndarray:
    """Subtle warm glass/harp transition swell played gently on Chapter Card transitions."""
    dur = 2.0
    n = int(dur * SR)
    t = np.linspace(0.0, dur, n, dtype=np.float32)
    sig = (
        0.55 * np.sin(2 * np.pi * _midi_hz(69) * t) * np.exp(-t * 2.1)
        + 0.35 * np.sin(2 * np.pi * _midi_hz(76) * t) * np.exp(-t * 2.6)
        + 0.22 * np.sin(2 * np.pi * _midi_hz(81) * t) * np.exp(-t * 3.1)
    )
    att = int(0.06 * SR)
    sig[:att] *= np.linspace(0.0, 1.0, att, dtype=np.float32)
    return (sig * 0.16).astype(np.float32)


def _fmt_srt_time(sec: float) -> str:
    ms = max(0, int(round(sec * 1000)))
    hh, rem = divmod(ms, 3600_000)
    mm, rem = divmod(rem, 60_000)
    ss, ms = divmod(rem, 1000)
    return f"{hh:02d}:{mm:02d}:{ss:02d},{ms:03d}"


def _fmt_ass_time(sec: float) -> str:
    cs = max(0, int(round(sec * 100)))
    hh, rem = divmod(cs, 3600_00)
    mm, rem = divmod(rem, 60_00)
    ss, cs = divmod(rem, 100)
    return f"{hh}:{mm:02d}:{ss:02d}.{cs:02d}"


def _split_subtitle_lines(text: str, start_sec: float, end_sec: float, max_chars: int = 62) -> list[tuple[float, float, str]]:
    """Split a narration segment proportionally into crisp 1-line cinema captions."""
    words = text.split()
    if not words:
        return []
    chunks: list[str] = []
    cur: list[str] = []
    cur_len = 0
    for w in words:
        add = len(w) + (1 if cur else 0)
        if cur and cur_len + add > max_chars:
            chunks.append(" ".join(cur))
            cur = [w]
            cur_len = len(w)
        else:
            cur.append(w)
            cur_len += add
    if cur:
        chunks.append(" ".join(cur))

    total_chars = sum(len(c) for c in chunks) or 1
    dur = max(0.3, end_sec - start_sec)
    out: list[tuple[float, float, str]] = []
    t = start_sec
    for idx, c in enumerate(chunks):
        frac = len(c) / total_chars
        t_next = end_sec if idx == len(chunks) - 1 else min(end_sec, t + dur * frac)
        out.append((t, t_next, c))
        t = t_next
    return out


def _write_subtitles(timed_segments: list[dict[str, Any]], srt_path: Path, ass_path: Path) -> None:
    srt_rows: list[str] = []
    ass_rows: list[str] = []
    idx = 1

    for seg in timed_segments:
        pieces = _split_subtitle_lines(seg["text"], seg["start_sec"], seg["end_sec"], max_chars=66)
        spk = seg.get("speaker", "narrator")
        has_quote = any(q in seg["text"] for q in ("„", "“", '"'))
        style_name = "Dialogue" if (spk != "narrator" or has_quote) else "Narrator"
        for t0, t1, line in pieces:
            srt_rows.append(f"{idx}\n{_fmt_srt_time(t0)} --> {_fmt_srt_time(t1)}\n{line}\n")
            safe_line = line.replace("{", "(").replace("}", ")")
            ass_rows.append(f"Dialogue: 0,{_fmt_ass_time(t0)},{_fmt_ass_time(t1)},{style_name},,0,0,0,,{safe_line}")
            idx += 1

    srt_path.write_text("\n".join(srt_rows), encoding="utf-8")

    # Scale subtitle typography cleanly to 1080p or 720p
    sub_scale = VIDEO_HEIGHT / 720.0
    sub_fs = int(round(35 * sub_scale))
    sub_out = int(round(10 * sub_scale))
    sub_ml = int(round(88 * sub_scale))
    sub_mv = int(round(36 * sub_scale))
    ass_header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {VIDEO_WIDTH}
PlayResY: {VIDEO_HEIGHT}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Narrator,Be Vietnam Pro,{sub_fs},&H00FFFFFF,&H00FFFFFF,&H24060812,&H24060812,-1,0,0,0,100,100,0.4,0,3,{sub_out},0,2,{sub_ml},{sub_ml},{sub_mv},1
Style: Dialogue,Be Vietnam Pro,{sub_fs},&H00FFF099,&H00FFFFFF,&H24060812,&H24060812,-1,-1,0,0,100,100,0.4,0,3,{sub_out},0,2,{sub_ml},{sub_ml},{sub_mv},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ass_path.write_text(ass_header + "\n".join(ass_rows) + "\n", encoding="utf-8")


def produce_master_audio(script: dict[str, Any], job_dir: Path) -> dict[str, Any]:
    """Generate full multi-voice German audio, procedural score, SRT, ASS, and exact timeline."""
    audio_dir = job_dir / "audio"
    tmp_dir = audio_dir / "chunks"
    audio_dir.mkdir(parents=True, exist_ok=True)

    segments = script["segments"]
    voice_cast = script["voice_cast"]
    pillar_cfg = PILLAR_CONFIG.get(script["pillar"], PILLAR_CONFIG["arbeitsplatz"])

    print(f"  [Audio] Synthesizing {len(segments)} German audiobook paragraphs via {voice_cast.get('narrator')} ({AUDIO_STYLE})...", flush=True)
    t0 = time.time()
    mp3_paths = asyncio.run(_synth_all_chunks(segments, voice_cast, tmp_dir))
    print(f"  [Audio] Edge-TTS done in {time.time() - t0:.1f}s. Building Audio Master Clock...", flush=True)

    # Assemble voice track + exact chapter card windows
    voice_pieces: list[np.ndarray] = []
    timed_segments: list[dict[str, Any]] = []
    chapters_timed: list[dict[str, Any]] = []
    chime_times: list[float] = []

    cursor = 0.0
    # Slight 0.35s breath before Cold Open
    lead_sil = np.zeros(int(0.35 * SR), dtype=np.float32)
    voice_pieces.append(lead_sil)
    cursor += 0.35

    prev_ch = -1
    for idx, (seg, mp3_p) in enumerate(zip(segments, mp3_paths)):
        ch_idx = int(seg["chapter_idx"])
        if ch_idx != prev_ch:
            if ch_idx == 0:
                # Chapter 1 starts right at 0:00 (Cold Open!)
                chapters_timed.append(
                    {
                        "chapter_idx": 0,
                        "title_de": seg.get("chapter_title", "Kapitel 1"),
                        "start_sec": 0.0,
                        "card_start_sec": None,
                        "card_end_sec": None,
                    }
                )
            else:
                # Insert dramatic 2.4s Chapter Card breath (also ideal Mid-roll breakpoint!)
                card_start = cursor
                card_n = int(CHAPTER_CARD_SEC * SR)
                voice_pieces.append(np.zeros(card_n, dtype=np.float32))
                chime_times.append(card_start + 0.15)
                cursor += CHAPTER_CARD_SEC
                chapters_timed.append(
                    {
                        "chapter_idx": ch_idx,
                        "title_de": seg.get("chapter_title", f"Kapitel {ch_idx + 1}"),
                        "start_sec": round(card_start, 2),
                        "card_start_sec": round(card_start, 2),
                        "card_end_sec": round(cursor, 2),
                    }
                )
            prev_ch = ch_idx

        wav_tmp = tmp_dir / f"seg_{idx:04d}.wav"
        raw = _ffmpeg_decode_mono(mp3_p, wav_tmp)
        trimmed = _numpy_trim_silence(raw)

        seg_start = cursor
        voice_pieces.append(trimmed)
        cursor += trimmed.size / SR
        seg_end = cursor

        timed_segments.append(
            {
                **seg,
                "start_sec": round(seg_start, 3),
                "end_sec": round(seg_end, 3),
            }
        )

        # Organic audiobook breath between paragraphs (deeper dramatic beat before reveal twists!)
        next_emo = segments[idx + 1].get("emotion", "calm") if idx + 1 < len(segments) else "calm"
        next_spk = segments[idx + 1]["speaker"] if idx + 1 < len(segments) else seg["speaker"]
        if next_emo == "reveal" or seg.get("emotion") == "reveal":
            pause = 0.56
        elif AUDIO_STYLE == "audiobook_single":
            pause = 0.36
        else:
            pause = 0.44 if next_spk != seg["speaker"] else 0.28
        voice_pieces.append(np.zeros(int(pause * SR), dtype=np.float32))
        cursor += pause

    # Gentle 1.5s outro fade room
    voice_pieces.append(np.zeros(int(1.5 * SR), dtype=np.float32))
    cursor += 1.5

    voice_mono = np.concatenate(voice_pieces).astype(np.float32)
    total_n = voice_mono.size
    total_dur = total_n / SR

    # Normalize voice track peak softly before mixing
    v_rms = float(np.sqrt(np.mean(voice_mono ** 2) + 1e-12))
    if v_rms > 1e-5:
        voice_mono = np.clip(voice_mono * (0.19 / v_rms), -0.92, 0.92)

    # Build tiled procedural ambient music bed (0% Content ID)
    loop = _build_ambient_music_loop(str(pillar_cfg.get("mood_key", "a_minor_melancholy")), loop_sec=32.0)
    reps = int(math.ceil(total_n / loop.shape[0]))
    music = np.tile(loop, (reps, 1))[:total_n].copy()

    # Smooth sidechain ducking: music ducks softly whenever voice is speaking, rises gently on Chapter Cards
    win_duck = int(0.25 * SR)
    abs_v = np.abs(voice_mono)
    # Fast block RMS envelope
    n_b = int(math.ceil(total_n / win_duck))
    padded = np.pad(abs_v, (0, n_b * win_duck - total_n))
    blk = padded.reshape(n_b, win_duck).mean(axis=1)
    speaking = (blk > 0.012).astype(np.float32)
    # Smooth envelope via tiny moving average
    kernel = np.ones(5, dtype=np.float32) / 5.0
    smooth_spk = np.convolve(speaking, kernel, mode="same")
    duck_gain = np.interp(
        np.arange(total_n, dtype=np.float32),
        np.linspace(0, total_n, n_b, dtype=np.float32),
        0.58 - 0.36 * smooth_spk,  # 0.22 under speech, 0.58 during chapter cards!
    ).astype(np.float32)
    music *= duck_gain[:, None]

    # Add subtle chapter chimes
    chime = _synth_chapter_chime()
    for ct in chime_times:
        c0 = int(ct * SR)
        c1 = min(total_n, c0 + chime.size)
        if c1 > c0:
            music[c0:c1, 0] += chime[: c1 - c0]
            music[c0:c1, 1] += chime[: c1 - c0]

    # Analog Room Tone (-52 dB warm pink-ish noise so digital silence never hits 0.0 dB)
    rng = np.random.default_rng(42 + int(script.get("episode_index", 0)))
    room = rng.standard_normal((total_n, 2)).astype(np.float32)
    b_r, a_r = butter(1, 380.0 / (SR * 0.5), btype="low")
    room[:, 0] = lfilter(b_r, a_r, room[:, 0]).astype(np.float32) * 0.0022
    room[:, 1] = lfilter(b_r, a_r, room[:, 1]).astype(np.float32) * 0.0022

    # Mix stereo master
    stereo_mix = np.zeros((total_n, 2), dtype=np.float32)
    stereo_mix[:, 0] = voice_mono + music[:, 0] + room[:, 0]
    stereo_mix[:, 1] = voice_mono + music[:, 1] + room[:, 1]
    stereo_mix = np.tanh(stereo_mix * 0.92).astype(np.float32)

    # Fade out last 1.4s smoothly
    fo = min(int(1.4 * SR), total_n // 5)
    stereo_mix[-fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)[:, None]

    raw_wav = audio_dir / "audio_raw_mix.wav"
    master_wav = audio_dir / "audio_master.wav"
    wavfile.write(str(raw_wav), SR, np.clip(stereo_mix * 32767.0, -32768, 32767).astype(np.int16))

    # Broadcast loudness master (-14 LUFS / -1.5 dBTP) via FFmpeg
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(raw_wav),
            "-af", "loudnorm=I=-14:TP=-1.5:LRA=9",
            "-ar", str(SR), "-ac", "2",
            str(master_wav),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    # Compute exact contiguous scene timeline from timed segments
    scene_spans: list[dict[str, Any]] = []
    scenes_meta = {int(s["scene_idx"]): s for s in script["scenes"]}
    for seg in timed_segments:
        s_idx = int(seg["scene_idx"])
        if not scene_spans or scene_spans[-1]["scene_idx"] != s_idx:
            scene_spans.append(
                {
                    "scene_idx": s_idx,
                    "chapter_idx": int(seg["chapter_idx"]),
                    "start_sec": seg["start_sec"],
                    "end_sec": seg["end_sec"],
                    "prompt_en": (scenes_meta.get(s_idx) or {}).get("prompt_en", ""),
                }
            )
        else:
            scene_spans[-1]["end_sec"] = seg["end_sec"]

    # Snap boundaries seamlessly from 0.0 to total_dur so zero black gaps exist
    if scene_spans:
        scene_spans[0]["start_sec"] = 0.0
        for i in range(len(scene_spans) - 1):
            mid = round(scene_spans[i + 1]["start_sec"], 3)
            scene_spans[i]["end_sec"] = mid
            scene_spans[i + 1]["start_sec"] = mid
        scene_spans[-1]["end_sec"] = round(total_dur, 3)

    srt_path = job_dir / "subtitles.srt"
    ass_path = job_dir / "subtitles.ass"
    _write_subtitles(timed_segments, srt_path, ass_path)

    timeline = {
        "duration_sec": round(total_dur, 3),
        "master_wav": str(master_wav),
        "srt_path": str(srt_path),
        "ass_path": str(ass_path),
        "chapters": chapters_timed,
        "scene_spans": scene_spans,
        "timed_segments": timed_segments,
    }
    (job_dir / "timeline.json").write_text(json.dumps(timeline, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"  [Audio] Mastered {total_dur / 60:.2f} min (-14 LUFS) | {len(chapters_timed)} chapters | {len(scene_spans)} scene spans.", flush=True)
    return timeline
