"""Original synthesized music and sound effects (no copyrighted audio).

Everything here is generated from oscillators/noise at build time, so the
output is original and safe to publish.
"""
from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

SR = 22050


def _write(path, samples: np.ndarray):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = np.clip(samples, -1, 1)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((data * 32767).astype(np.int16).tobytes())
    return path


def _tone(freq, seconds, decay=3.0):
    t = np.linspace(0, seconds, int(SR * seconds), endpoint=False)
    env = np.exp(-decay * t)
    return (np.sin(2 * np.pi * freq * t) + 0.4 * np.sin(4 * np.pi * freq * t)) * env


def make_sfx(name: str, out_dir: str | Path) -> Path:
    out = Path(out_dir) / f"sfx_{name}.wav"
    if out.exists():
        return out
    rng = np.random.default_rng(42)
    if name == "chime":
        s = np.zeros(int(SR * 0.9))
        a = _tone(1318, 0.7)
        s[: len(a)] += a
        b = _tone(1760, 0.6)
        start = int(SR * 0.12)
        s[start:start + len(b)] += b[: len(s) - start]
        s = s * 0.5
    elif name == "whoosh":
        n = rng.standard_normal(int(SR * 0.6))
        sweep = np.convolve(n, np.ones(120) / 120, mode="same")
        env = np.sin(np.linspace(0, np.pi, len(sweep)))
        s = sweep * env * 2.2
    elif name == "pop":
        s = _tone(520, 0.18, decay=18) * 0.8
    elif name == "sparkle":
        s = np.zeros(int(SR * 0.8))
        for i, f in enumerate([1568, 2093, 2637]):
            seg = _tone(f, 0.4)
            start = int(SR * 0.1 * i)
            s[start:start + len(seg)] += seg[: len(s) - start] * 0.4
    elif name == "rain":
        n = rng.standard_normal(int(SR * 2.0))
        s = np.convolve(n, np.ones(8) / 8, mode="same") * 0.25
    else:
        s = _tone(880, 0.3) * 0.4
    return _write(out, s)


def make_music(out_dir: str | Path, seconds: float = 30.0, mood: str = "adventure") -> Path:
    out = Path(out_dir) / f"music_{mood}.wav"
    if out.exists():
        return out
    chords = {"adventure": [(220, 261.6, 329.6), (174.6, 220, 261.6),
                            (196, 246.9, 294), (164.8, 220, 329.6)],
              "calm": [(261.6, 329.6, 392), (220, 261.6, 329.6)],
              "mystery": [(196, 233.1, 293.7), (174.6, 220, 261.6)]}
    seq = chords.get(mood, chords["adventure"])
    total = np.zeros(int(SR * seconds))
    chord_len = 2.5
    t = np.linspace(0, chord_len, int(SR * chord_len), endpoint=False)
    env = np.minimum(1, np.minimum(t * 3, (chord_len - t) * 3))
    for i in range(int(seconds / chord_len) + 1):
        chord = seq[i % len(seq)]
        seg = sum(np.sin(2 * np.pi * f * t) for f in chord) / len(chord) * env * 0.22
        start = int(i * chord_len * SR)
        total[start:start + len(seg)] += seg[: max(0, len(total) - start)]
    return _write(out, total)
