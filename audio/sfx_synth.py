"""Procedural cartoon sound effects and music loops (the last-resort fallback).

Every sound is synthesised with numpy from a name and a seed, so it is
licence-free and reproducible. `audio.sfx_library` uses these when no
recorded asset (local or approved download) is available.
"""
from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

RATE = 48000


def _t(sec: float) -> np.ndarray:
    return np.arange(int(sec * RATE)) / RATE


def _noise(n: int, rng, smooth: int = 1) -> np.ndarray:
    x = rng.normal(size=n)
    if smooth > 1:
        x = np.convolve(x, np.ones(smooth) / smooth, mode="same")
    return x / (np.abs(x).max() + 1e-9)


def _sweep(f0, f1, sec, curve=1.0):
    t = _t(sec)
    f = f0 + (f1 - f0) * (t / sec) ** curve
    return np.sin(2 * np.pi * np.cumsum(f) / RATE)


def _env(sec, attack=0.005, decay=8.0):
    t = _t(sec)
    return np.minimum(1, t / max(1e-4, attack)) * np.exp(-t * decay)


def _bandpass(x, lo, hi):
    """Cheap FFT band-pass."""
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / RATE)
    X[(f < lo) | (f > hi)] = 0
    return np.fft.irfft(X, len(x))


def _norm(x, peak=0.9):
    m = np.abs(x).max()
    return x * (peak / m) if m > 0 else x


def make(name: str, seed: int = 0) -> np.ndarray:
    """Mono float samples (−1..1) at 48 kHz for a sound event name."""
    rng = np.random.default_rng(seed)
    n = name
    if n == "whoosh":
        t = _t(0.55)
        x = _bandpass(_noise(len(t), rng), 300, 4000) * np.sin(np.pi * t / 0.55) ** 2
        return _norm(x, 0.8)
    if n == "transition":                       # whoosh + rising shimmer
        t = _t(0.7)
        x = _bandpass(_noise(len(t), rng), 600, 7000) * np.sin(np.pi * t / 0.7) ** 3
        x += 0.25 * _sweep(400, 1600, 0.7, 2) * np.sin(np.pi * t / 0.7) ** 2
        return _norm(x, 0.75)
    if n == "pop":
        t = _t(0.14)
        return _norm(_sweep(1100, 280, 0.14) * np.exp(-t * 32), 0.8)
    if n in ("step", "step_sneak"):             # one footfall (gait-synced footsteps)
        sec = 0.12
        t = _t(sec)
        f0 = 95 if n == "step" else 185
        tap = (np.sin(2 * np.pi * f0 * t) * np.exp(-t * (55 if n == "step" else 70))
               + (0.35 if n == "step" else 0.5) * _bandpass(_noise(len(t), rng), 1200, 5500)
               * np.exp(-t * 90))
        return _norm(tap, 0.8 if n == "step" else 0.6)
    if n in ("footstep_sneak", "footsteps"):
        steps, gap, sec = (4, 0.42, 1.8) if n == "footstep_sneak" else (4, 0.5, 2.1)
        out = np.zeros(int(sec * RATE))
        for k in range(steps):
            t = _t(0.09)
            tap = (np.sin(2 * np.pi * (180 if n == "footstep_sneak" else 95) * t) * np.exp(-t * 60)
                   + 0.4 * _bandpass(_noise(len(t), rng), 1500, 5000) * np.exp(-t * 80))
            i = int(k * gap * RATE)
            out[i:i + len(t)] += tap * (0.6 if n == "footstep_sneak" else 1.0)
        return _norm(out, 0.6 if n == "footstep_sneak" else 0.8)
    if n == "munch":                            # crunchy bites
        out = np.zeros(int(0.75 * RATE))
        for k in range(3):
            t = _t(0.12)
            crunch = _bandpass(_noise(len(t), rng), 900, 6000) * np.exp(-t * 28)
            crunch *= 0.6 + 0.4 * (rng.random(len(t)) > 0.6)
            i = int(k * 0.22 * RATE)
            out[i:i + len(t)] += crunch
        return _norm(out, 0.8)
    if n == "vine_boom":                        # deep, distorted sub hit with a pitch drop
        t = _t(1.4)
        f = 55 + 35 * np.exp(-t * 9)
        x = np.sin(2 * np.pi * np.cumsum(f) / RATE)
        x = np.tanh(3.0 * x) * np.exp(-t * 2.4)
        x += 0.35 * _bandpass(_noise(len(t), rng), 60, 900) * np.exp(-t * 14)
        return _norm(x, 0.95)
    if n == "record_scratch":
        t = _t(0.6)
        wob = np.sin(2 * np.pi * 7 * t) * np.exp(-t * 1.5)
        f = 500 + 900 * wob
        x = 0.6 * np.sign(np.sin(2 * np.pi * np.cumsum(f) / RATE)) * np.exp(-t * 3)
        x += 0.5 * _bandpass(_noise(len(t), rng), 1500, 8000) * np.abs(wob)
        return _norm(_bandpass(x, 200, 9000), 0.8)
    if n == "anger_steam":
        t = _t(1.3)
        x = _bandpass(_noise(len(t), rng), 2500, 9000) * np.minimum(1, t * 6) * np.exp(-t * 1.2)
        x += 0.2 * _sweep(600, 1800, 1.3) * np.minimum(1, t * 3) * np.exp(-t * 2)
        return _norm(x, 0.7)
    if n == "sad_trombone":
        out = []
        for k, f in enumerate((392, 370, 349, 330)):
            sec = 0.45 if k < 3 else 1.2
            t = _t(sec)
            vib = 6 * np.sin(2 * np.pi * 5 * t) if k == 3 else 0
            tone = sum(np.sin(2 * np.pi * (f + vib) * m * t) / m for m in (1, 2, 3, 4))
            out.append(tone * np.minimum(1, t * 20) * np.exp(-t * (0.8 if k == 3 else 2)))
        return _norm(np.concatenate(out), 0.7)
    if n in ("impact", "thud"):
        t = _t(0.45)
        x = np.sin(2 * np.pi * (70 + 50 * np.exp(-t * 30)) * t) * np.exp(-t * 12)
        x += 0.5 * _bandpass(_noise(len(t), rng), 200, 3000) * np.exp(-t * 35)
        return _norm(np.tanh(2 * x), 0.9)
    if n in ("jump", "boing"):
        t = _t(0.6)
        f = 160 + 520 * t / 0.6 + 70 * np.sin(2 * np.pi * 15 * t)
        return _norm(np.sin(2 * np.pi * np.cumsum(f) / RATE) * np.exp(-t * 3.5), 0.7)
    if n == "fall":                             # descending slide whistle
        t = _t(0.9)
        f = 1500 * (1 - 0.7 * t / 0.9) + 25 * np.sin(2 * np.pi * 6 * t)
        return _norm(np.sin(2 * np.pi * np.cumsum(f) / RATE) * np.minimum(1, t * 15) * (1 - t / 0.95), 0.6)
    if n in ("notification", "ding"):
        out = np.zeros(int(0.8 * RATE))
        for k, f in enumerate((1318.5, 1760.0)):
            t = _t(0.6)
            tone = (np.sin(2 * np.pi * f * t) + 0.4 * np.sin(2 * np.pi * 2 * f * t)) * np.exp(-t * 6)
            i = int(k * 0.13 * RATE)
            out[i:i + len(t)] += tone[:len(out) - i]
        return _norm(out, 0.6)
    if n in ("laughter", "laugh"):
        out = np.zeros(int(1.5 * RATE))
        for k in range(6):
            t = _t(0.16)
            f0 = 300 - k * 12 + rng.uniform(-10, 10)
            voice = sum(np.sin(2 * np.pi * f0 * m * t) / m ** 1.3 for m in range(1, 6))
            voice += 0.3 * _noise(len(t), rng, 4)
            i = int(k * 0.21 * RATE)
            out[i:i + len(t)] += voice * np.sin(np.pi * t / 0.16) ** 2
        return _norm(_bandpass(out, 150, 5000), 0.6)
    if n == "slurp":
        t = _t(0.9)
        return _norm(_noise(len(t), rng, 3) * np.sin(np.pi * t / 0.9) * (0.5 + 0.5 * np.sin(2 * np.pi * 8 * t)), 0.5)
    if n == "crash":
        t = _t(0.9)
        return _norm(_bandpass(_noise(len(t), rng), 300, 9000) * np.exp(-t * 5), 0.8)
    if n == "gasp":
        t = _t(0.38)
        return _norm(_bandpass(_noise(len(t), rng), 500, 4000) * np.sin(np.pi * t / 0.38), 0.6)
    if n == "drumroll":
        t = _t(1.6)
        return _norm(_noise(len(t), rng, 2) * (0.6 + 0.4 * np.sin(2 * np.pi * 22 * t)) * np.minimum(1, t * 2), 0.5)
    if n == "click":
        t = _t(0.05)
        return _norm(_noise(len(t), rng) * np.exp(-t * 120), 0.5)
    if n == "snore":
        out = []
        for _ in range(2):
            t = _t(0.9)
            out.append(_noise(len(t), rng, 60) * np.sin(np.pi * t / 0.9) * (0.6 + 0.4 * np.sin(2 * np.pi * 30 * t)))
            out.append(np.zeros(int(0.4 * RATE)))
        return _norm(np.concatenate(out), 0.5)
    if n == "suspense":                         # low pulsing drone with a heartbeat
        t = _t(4.0)
        x = 0.5 * np.sin(2 * np.pi * 55 * t) * (0.6 + 0.4 * np.sin(2 * np.pi * 0.5 * t))
        for k in range(5):
            tt = _t(0.18)
            beat = np.sin(2 * np.pi * 60 * tt) * np.exp(-tt * 25)
            for off in (0.0, 0.25):
                i = int((k * 0.8 + off) * RATE)
                x[i:i + len(tt)] += 0.8 * beat[:len(x) - i]
        return _norm(x * np.minimum(1, t * 2) * np.minimum(1, (4.0 - t) * 2), 0.6)
    return np.zeros(int(0.05 * RATE))


SYNTH_NAMES = ["whoosh", "transition", "pop", "footstep_sneak", "footsteps", "munch", "vine_boom",
               "record_scratch", "anger_steam", "sad_trombone", "impact", "thud", "jump", "boing",
               "fall", "notification", "ding", "laughter", "laugh", "slurp", "crash", "gasp",
               "drumroll", "click", "snore", "suspense"]


def _pluck(f, sec, bright=0.6):
    t = _t(sec)
    x = sum(np.sin(2 * np.pi * f * m * t) * (bright ** (m - 1)) * np.exp(-t * (6 + 3 * m))
            for m in range(1, 6))
    return x * np.minimum(1, t * 400)


def music_loop(mood: str = "funny", seed: int = 0, bars: int = 8) -> np.ndarray:
    """A seamless loop (exact whole number of bars) for `aloop`."""
    rng = np.random.default_rng(seed)
    bpm = {"funny": 120, "suspense": 92, "chill": 100}.get(mood, 120)
    beat = 60 / bpm
    n = int(round(bars * 4 * beat * RATE))
    out = np.zeros(n + RATE)
    minor = mood == "suspense"
    progs = [[0, 5, 7, 5], [0, 9, 5, 7], [0, 7, 9, 5]] if not minor else [[0, 8, 3, 7], [0, 5, 8, 7]]
    prog = progs[seed % len(progs)]
    root = (196.0 if not minor else 146.8) * 2 ** (int(rng.integers(0, 4)) / 12)
    scale = [0, 2, 4, 7, 9, 12] if not minor else [0, 3, 5, 7, 8, 12]

    def put(i, x, g=1.0):
        out[i:i + len(x)] += g * x[:max(0, len(out) - i)]
    for k in range(bars * 4):
        i = int(k * beat * RATE)
        chord = prog[(k // 4) % len(prog)]
        f = root * 2 ** (chord / 12)
        # drums: kick on 1 and 3, snare on 2 and 4, hats on 8ths
        if k % 2 == 0:
            tt = _t(0.25)
            put(i, np.sin(2 * np.pi * (50 + 80 * np.exp(-tt * 40)) * tt) * np.exp(-tt * 14), 0.5)
        elif not minor:
            tt = _t(0.18)
            put(i, _bandpass(_noise(len(tt), rng), 800, 6000) * np.exp(-tt * 22), 0.18)
        for h in (0.0, 0.5):
            tt = _t(0.05)
            put(int((k + h) * beat * RATE), _bandpass(_noise(len(tt), rng), 6000, 14000) * np.exp(-tt * 70),
                0.05 if not minor else 0.03)
        # bass
        tt = _t(beat * 0.9)
        put(i, np.sin(2 * np.pi * f / 2 * tt) * np.exp(-tt * 4) * np.minimum(1, tt * 200), 0.22)
        # off-beat plucked chord (ukulele-ish)
        if not minor or k % 2 == 1:
            for semis in (0, 4 if not minor else 3, 7):
                put(int((k + 0.5) * beat * RATE), _pluck(f * 2 * 2 ** (semis / 12), 0.3), 0.045)
        # a little melody every other beat
        if k % 2 == 0 and rng.random() < 0.8:
            note = root * 2 * 2 ** (scale[int(rng.integers(0, len(scale)))] / 12)
            put(i, _pluck(note * 2, beat * 0.9, 0.4), 0.06)
    loop = out[:n].copy()
    tail = out[n:]
    loop[:len(tail)] += tail                                 # wrap ringing tails into the start
    return _norm(loop, 0.8)


def write_wav(path: str | Path, x: np.ndarray, rate: int = RATE) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = (np.clip(x, -1, 1) * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm.tobytes())
    return path
