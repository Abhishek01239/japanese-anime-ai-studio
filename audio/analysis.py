"""Measurements of a finished mix: levels, ducking depth, onsets, silence.

Used by the audio tests and the example report, so every claim about the mix
(music level, how far it ducks, whether a sound lands on its frame) is a
measured number.
"""
from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

SR = 48000


def read(path: str | Path) -> np.ndarray:
    """Mono float samples of a 16-bit WAV (channels averaged)."""
    with wave.open(str(path)) as w:
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float64) / 32768
        return x.reshape(-1, w.getnchannels()).mean(axis=1)


def rms_db(x: np.ndarray) -> float:
    return float(20 * np.log10(np.sqrt(np.mean(x ** 2)) + 1e-9)) if len(x) else -180.0


def window_db(x: np.ndarray, a: float, b: float, sr: int = SR) -> float:
    return rms_db(x[max(0, int(a * sr)):max(0, int(b * sr))])


def duck_depths(music: np.ndarray, times: list[float], sr: int = SR, before: float = 0.6,
                during: tuple[float, float] = (0.05, 0.3)) -> list[float]:
    """For each trigger time, how many dB the music stem dropped: the level just before
    the trigger minus the level shortly after it."""
    out = []
    for t in times:
        if t - before < 0 or (t + during[1]) * sr > len(music):
            continue
        out.append(window_db(music, t - before, t - 0.02, sr) - window_db(music, t + during[0],
                                                                          t + during[1], sr))
    return out


def onset(x: np.ndarray, near: float, sr: int = SR, search: float = 0.25, ratio_db: float = 12.0) -> float | None:
    """First time within ±`search` s of `near` where the 5 ms envelope rises `ratio_db` above
    the level before it (a sound starting)."""
    hop = int(0.005 * sr)
    a = max(0, int((near - search) * sr))
    b = min(len(x), int((near + search) * sr))
    seg = x[a:b]
    if len(seg) < hop * 4:
        return None
    env = np.sqrt(np.convolve(seg ** 2, np.ones(hop) / hop, mode="same")) + 1e-9
    floor = np.median(env[: max(1, len(env) // 4)])
    hit = np.nonzero(20 * np.log10(env / floor) > ratio_db)[0]
    return (a + int(hit[0])) / sr if len(hit) else None


def level_report(final: str | Path, music_stem: str | Path | None, master_gain_db: float) -> dict:
    """Integrated-style levels of the final mix and of the music inside it."""
    f = read(final)
    rep = {"final_rms_db": round(rms_db(f), 1)}
    if music_stem and Path(music_stem).exists():
        m = read(music_stem)
        rep["music_rms_db_premaster"] = round(rms_db(m), 1)
        rep["music_rms_db_in_final"] = round(rms_db(m) + master_gain_db, 1)
        rep["music_below_program_db"] = round(rms_db(f) - (rms_db(m) + master_gain_db), 1)
    return rep
