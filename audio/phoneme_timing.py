"""Kokoro phoneme timings for lip-sync (C3).

Kokoro (kokoro-onnx >= 0.6) reports when every phoneme is spoken through
`Kokoro.create_timed`. This module keeps those real timings next to each voice
line as `<line>.phonemes.json` (schema `kokoro-phonemes/1`), so the mouth
follows the actual speech instead of a guess from loudness.

- `synthesize_timed(kokoro, text, voice, speed, lang)`: samples, rate, timings.
- `synthesize_line(engine, text, out_path, voice, emotion)`: the existing
  voice route (`audio.tts_engine.TTSEngine`: same Kokoro instance, voice,
  speed and ffmpeg clean-up chain) plus the sidecar. When Kokoro is not the
  backend (Piper, espeak-ng, silence) it calls `engine.synthesize` unchanged
  and writes no sidecar; lip-sync then falls back to the WAV envelope.
- `write_sidecar` / `read_sidecar`.

Times in a sidecar are seconds from the start of the final WAV. The ffmpeg
chain only resamples, filters and limits (no trimming), and `align_offset`
checks the first voiced phoneme against the WAV's measured onset anyway.
"""
from __future__ import annotations

import json
import wave
from pathlib import Path

import numpy as np

from animation.cartoon.interfaces import PHONEME_SCHEMA_ID, PhonemeTiming

SILENT = set(" ˈˌːˑ.,!?;:—–-…\"'()[]")


def sidecar_path(wav_path) -> Path:
    p = Path(wav_path)
    return p.with_name(p.stem + ".phonemes.json")


def synthesize_timed(kokoro, text: str, voice, speed: float = 1.0, lang: str = "en-us"):
    """(samples, rate, timings) from Kokoro; timings are PhonemeTiming tuples."""
    samples, rate, raw = kokoro.create_timed(text, voice=voice, speed=speed, lang=lang)
    timings = tuple(PhonemeTiming(str(t.phoneme), float(t.start), float(t.end)) for t in raw)
    return samples, int(rate), timings


def write_sidecar(wav_path, timings, meta: dict | None = None) -> Path:
    meta = dict(meta or {})
    doc = {"schema": PHONEME_SCHEMA_ID,
           "voice": meta.get("voice"), "speed": meta.get("speed"), "lang": meta.get("lang"),
           "text": meta.get("text", ""), "offset": float(meta.get("offset", 0.0)),
           "timings": [[t.phoneme, round(t.start, 4), round(t.end, 4)] for t in timings]}
    out = sidecar_path(wav_path)
    out.write_text(json.dumps(doc, ensure_ascii=False) + "\n", encoding="utf-8")
    return out


def read_sidecar(wav_path) -> tuple[PhonemeTiming, ...] | None:
    p = sidecar_path(wav_path)
    if not p.exists():
        return None
    try:
        doc = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if doc.get("schema") != PHONEME_SCHEMA_ID:
        return None
    return tuple(PhonemeTiming(str(ph), float(s), float(e)) for ph, s, e in doc.get("timings", []))


def wav_onset(wav_path, threshold_db: float = -38.0, win: float = 0.01) -> float | None:
    """Time (s) of the first 10 ms window louder than threshold_db (re full scale)."""
    try:
        with wave.open(str(wav_path), "rb") as w:
            rate, ch, width = w.getframerate(), w.getnchannels(), w.getsampwidth()
            raw = w.readframes(w.getnframes())
    except (OSError, wave.Error, EOFError):
        return None
    if width != 2:
        return None
    x = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if ch > 1:
        x = x.reshape(-1, ch).mean(axis=1)
    hop = max(1, int(rate * win))
    n = len(x) // hop
    if n == 0:
        return None
    rms = np.sqrt(np.mean(x[:n * hop].reshape(n, hop) ** 2, axis=1) + 1e-12)
    loud = np.nonzero(20 * np.log10(rms) > threshold_db)[0]
    return float(loud[0] * hop / rate) if len(loud) else None


def align_offset(wav_path, timings, tolerance: float = 0.03, limit: float = 0.4) -> float:
    """Shift (s) that lines the first voiced phoneme up with the WAV's onset.

    0 when they already agree within `tolerance` (the normal case: nothing in
    the voice chain trims or pads); never more than `limit`."""
    first = next((t.start for t in timings if t.phoneme not in SILENT), None)
    onset = wav_onset(wav_path)
    if first is None or onset is None:
        return 0.0
    d = onset - first
    if abs(d) <= tolerance or abs(d) > limit:
        return 0.0
    return d


def shifted(timings, offset: float):
    if not offset:
        return tuple(timings)
    return tuple(PhonemeTiming(t.phoneme, max(0.0, t.start + offset), max(0.0, t.end + offset))
                 for t in timings)


def synthesize_line(engine, text: str, out_path, voice: dict, emotion: str = "neutral") -> dict:
    """`engine.synthesize` with real phoneme timings when Kokoro speaks.

    Returns the same dict as `TTSEngine.synthesize`, plus `phonemes` (the
    sidecar path, or None when the backend gave no timings)."""
    out_path = Path(out_path)
    if engine.backend == "kokoro":
        try:
            import soundfile as sf
            from audio.tts_engine import kokoro_speed, wav_duration
            kokoro = engine._kokoro_instance()
            kv = str(voice.get("kokoro_voice") or "af_heart")
            lang = str(voice.get("kokoro_lang") or ("en-gb" if kv.startswith(("bf_", "bm_")) else "en-us"))
            speed = kokoro_speed(voice, emotion)
            samples, rate, timings = synthesize_timed(kokoro, text, kv, speed, lang)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            raw = out_path.with_suffix(".kokoro.wav")
            sf.write(str(raw), samples, rate)
            try:
                engine._ffmpeg_convert(raw, out_path, voice, emotion)
            finally:
                raw.unlink(missing_ok=True)
            off = align_offset(out_path, timings)
            side = write_sidecar(out_path, shifted(timings, off),
                                 {"voice": kv, "speed": speed, "lang": lang, "text": text, "offset": off})
            return {"path": str(out_path), "backend": "kokoro", "voice_role": voice.get("role"),
                    "kokoro_voice": kv, "duration_seconds": round(wav_duration(out_path), 3),
                    "fallback_errors": [], "phonemes": str(side)}
        except Exception as e:                 # any failure: the normal route, no timings
            info = engine.synthesize(text, out_path, voice, emotion)
            info["fallback_errors"] = [f"kokoro timed: {e}"] + list(info.get("fallback_errors", []))
            info["phonemes"] = None
            sidecar_path(out_path).unlink(missing_ok=True)
            return info
    info = engine.synthesize(text, out_path, voice, emotion)
    info["phonemes"] = None
    sidecar_path(out_path).unlink(missing_ok=True)
    return info
