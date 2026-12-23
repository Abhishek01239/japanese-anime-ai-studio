"""Cartoon sound effects and a light music bed, synthesized (no downloads)."""
from __future__ import annotations

import numpy as np

RATE = 44100


def _t(sec):
    return np.arange(int(sec * RATE)) / RATE


def _noise(n, rng, smooth=1):
    x = rng.normal(size=n)
    if smooth > 1:
        x = np.convolve(x, np.ones(smooth) / smooth, mode="same")
    return x / (np.abs(x).max() + 1e-9)


def _sweep(f0, f1, sec):
    t = _t(sec)
    f = f0 + (f1 - f0) * t / sec
    return np.sin(2 * np.pi * np.cumsum(f) / RATE)


def make(name: str, rng: np.random.Generator) -> np.ndarray:
    if name == "boing":
        t = _t(0.7)
        f = 150 + 450 * t / 0.7 + 60 * np.sin(2 * np.pi * 14 * t)
        return 0.5 * np.sin(2 * np.pi * np.cumsum(f) / RATE) * np.exp(-t * 3)
    if name == "whoosh":
        t = _t(0.5)
        return 0.9 * _noise(len(t), rng, 40) * np.sin(np.pi * t / 0.5) ** 2
    if name == "pop":
        t = _t(0.12)
        return 0.6 * _sweep(900, 300, 0.12) * np.exp(-t * 35)
    if name == "thud":
        t = _t(0.3)
        return 0.8 * np.sin(2 * np.pi * 70 * t) * np.exp(-t * 18) + 0.2 * _noise(len(t), rng, 8) * np.exp(-t * 30)
    if name == "slurp":
        t = _t(0.9)
        return 0.25 * _noise(len(t), rng, 3) * np.sin(np.pi * t / 0.9) * (0.5 + 0.5 * np.sin(2 * np.pi * 8 * t))
    if name == "ding":
        t = _t(1.0)
        return 0.35 * (np.sin(2 * np.pi * 1320 * t) + 0.5 * np.sin(2 * np.pi * 2640 * t)) * np.exp(-t * 4)
    if name == "footsteps":
        out = np.zeros(int(2.0 * RATE))
        for k in range(4):
            t = _t(0.08)
            i = int(k * 0.5 * RATE)
            out[i:i + len(t)] += 0.3 * np.sin(2 * np.pi * 95 * t) * np.exp(-t * 45)
        return out
    if name == "crash":
        t = _t(0.8)
        return 0.6 * _noise(len(t), rng, 2) * np.exp(-t * 5)
    if name == "snore":
        out = []
        for _ in range(2):
            t = _t(0.9)
            out.append(0.3 * _noise(len(t), rng, 60) * np.sin(np.pi * t / 0.9) *
                       (0.6 + 0.4 * np.sin(2 * np.pi * 30 * t)))
            out.append(np.zeros(int(0.4 * RATE)))
        return np.concatenate(out)
    if name == "gasp":
        t = _t(0.35)
        return 0.35 * _noise(len(t), rng, 4) * np.sin(np.pi * t / 0.35)
    if name == "laugh":
        out = np.zeros(int(1.2 * RATE))
        for k in range(5):
            t = _t(0.15)
            i = int(k * 0.22 * RATE)
            out[i:i + len(t)] += 0.3 * np.sin(2 * np.pi * (320 - k * 15) * t) * np.sin(np.pi * t / 0.15)
        return out
    if name == "sad_trombone":
        out = []
        for k, f in enumerate((392, 370, 349, 330)):
            sec = 0.45 if k < 3 else 1.1
            t = _t(sec)
            vib = 6 * np.sin(2 * np.pi * 5 * t) if k == 3 else 0
            tone = sum(np.sin(2 * np.pi * (f + vib) * m * t) / m for m in (1, 2, 3))
            out.append(0.18 * tone * np.minimum(1, t * 20) * np.exp(-t * (0.8 if k == 3 else 2)))
        return np.concatenate(out)
    if name == "drumroll":
        t = _t(1.6)
        return 0.3 * _noise(len(t), rng, 2) * (0.6 + 0.4 * np.sin(2 * np.pi * 22 * t)) * np.minimum(1, t * 2)
    if name == "click":
        t = _t(0.05)
        return 0.4 * _noise(len(t), rng, 1) * np.exp(-t * 120)
    return np.zeros(1)


def music(duration: float, seed: int = 0, mood: str = "funny") -> np.ndarray:
    """A bouncy loop: bass, plucked chords and a soft shaker."""
    rng = np.random.default_rng(seed)
    bpm = 118 if mood == "funny" else 96
    beat = 60 / bpm
    n = int(duration * RATE) + RATE
    out = np.zeros(n)
    progs = [[0, 5, 7, 5], [0, 9, 5, 7], [0, 7, 9, 5]]
    prog = progs[seed % len(progs)]
    root = 196.0 * 2 ** (rng.integers(0, 5) / 12)
    steps = int(duration / beat) + 1
    for k in range(steps):
        chord = prog[(k // 4) % len(prog)]
        i = int(k * beat * RATE)
        f = root * 2 ** (chord / 12)
        t = _t(beat * 0.9)
        bass = 0.16 * np.sin(2 * np.pi * f / 2 * t) * np.exp(-t * 5)
        out[i:i + len(t)] += bass[:max(0, n - i)]
        for off in (0.5,) if k % 2 else (0.0, 0.5):           # off-beat plucks
            j = int((k + off) * beat * RATE)
            tt = _t(0.22)
            note = f * 2 ** (rng.choice([0, 4, 7, 12]) / 12) * 2
            pl = 0.07 * np.sin(2 * np.pi * note * tt) * np.exp(-tt * 16)
            out[j:j + len(tt)] += pl[:max(0, n - j)]
        tt = _t(0.05)                                          # shaker
        j = int((k + 0.5) * beat * RATE)
        sh = 0.03 * _noise(len(tt), rng, 1) * np.exp(-tt * 60)
        out[j:j + len(tt)] += sh[:max(0, n - j)]
    return out[:int(duration * RATE)]
