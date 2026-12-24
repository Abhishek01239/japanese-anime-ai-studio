"""Phoneme-driven lip-sync (C3).

Pipeline: Kokoro speaks a line and reports when each phoneme is said
(`audio/phoneme_timing.py`, a `<line>.phonemes.json` sidecar) -> every phoneme
maps to a mouth shape (`PHONEME_VISEME`) -> the shapes are cleaned into
segments a cartoon mouth can perform (`segments`) -> `mouth_at(track, t)` gives
the mouth for any video time.

Eight mouth families, drawn with the package's ten viseme files:

| family                     | visemes      | sounds                          |
|----------------------------|--------------|---------------------------------|
| closed lips                | MBP          | m b p                           |
| wide                       | E            | ee, i, e, ay, y                 |
| open                       | AI           | ah, a, æ, uh, eye, ow (start)   |
| rounded                    | O, U, WQ     | oh, aw / oo, ʊ / w              |
| teeth on lower lip         | FV           | f v                             |
| tongue visible             | L            | l, th                           |
| teeth slightly visible     | etc          | s z t d n k g ng sh ch j r h ə  |
| relaxed neutral            | rest         | silence, pauses, punctuation    |

Cleaning rules (all in seconds, so any frame rate works):
- stress and length marks and word spaces never change the mouth;
- consecutive identical shapes merge;
- a shape shorter than MIN_HOLD (2 frames at 30 fps) merges with its most
  similar neighbour, so the mouth does not flicker; the merged stretch shows
  the stronger of the two (`PRIORITY`: vowels beat weak consonants);
- M/B/P closures are never dropped: they last at least CLOSE_MIN (1 frame);
- punctuation is a pause (rest); a short pause inside speech merges away, a
  long one closes the mouth;
- each change starts with a short stretch (`scale_y`) that settles in RAMP
  seconds, which reads as a smooth transition between drawings.

With no sidecar (a non-Kokoro voice or an old cached WAV) `load_track` builds
the timings from the WAV's loudness and the text's letters, and logs it. Real
Kokoro timings are never replaced by a guess.
"""
from __future__ import annotations

import bisect
import functools
import math
import re
import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from animation.cartoon.interfaces import LipSyncTrack, PhonemeTiming

FPS_REF = 30
MIN_HOLD = 2.0 / FPS_REF          # shortest mouth shape (s)
CLOSE_MIN = 1.0 / FPS_REF         # shortest M/B/P closure (s)
LONG_PAUSE = 0.18                 # a pause at least this long closes the mouth
RAMP = 0.06                       # transition stretch settles in this time (s)

_GROUPS = {
    "MBP": "m b p ɱ",
    "FV": "f v",
    "L": "l ɫ ɬ θ ð",
    "E": "i ɪ e ɛ j ᵻ ɨ y ʏ ɘ A",
    "AI": "a ɑ æ ʌ ɐ ɶ I W",
    "O": "o ɔ ɒ ɵ ø O Q Y",
    "U": "u ʊ ʉ ɯ",
    "WQ": "w ʍ ɥ",
    "etc": "s z t d n k ɡ g ŋ ɾ ʔ x ç h ʃ ʒ ʧ ʤ ɹ r ɻ ʁ ə ɚ ɜ ɝ ᵊ ɲ ɳ c ɟ q",
}
PHONEME_VISEME: dict[str, str] = {ph: v for v, s in _GROUPS.items() for ph in s.split()}
NO_CHANGE = set(" ˈˌːˑʲʰ\u0303\u0329\u032f")       # stress, length, word spaces, diacritics
PAUSES = set(".,!?;:—–…\"()[]{}\n-")
for _p in PAUSES:
    PHONEME_VISEME[_p] = "rest"
VISEME_FAMILY = {"MBP": "closed", "E": "wide", "AI": "open", "O": "round", "U": "round",
                 "WQ": "round", "FV": "teeth_lip", "L": "tongue", "etc": "teeth", "rest": "neutral"}
OPENNESS = {"rest": 0.0, "MBP": 0.0, "FV": 0.25, "etc": 0.35, "WQ": 0.3, "U": 0.4, "L": 0.55,
            "E": 0.6, "O": 0.8, "AI": 1.0}


def viseme_of(phoneme: str) -> str | None:
    """Viseme for one phoneme; None means "no change" (stress, length, spaces)."""
    if phoneme in NO_CHANGE or phoneme == "":
        return None
    if phoneme in PHONEME_VISEME:
        return PHONEME_VISEME[phoneme]
    base = phoneme[0]
    if base in PHONEME_VISEME:          # e.g. "tʃ", "eɪ", "aɪ" written as one token
        return PHONEME_VISEME[base]
    return "etc"


@dataclass(frozen=True)
class Segment:
    start: float
    end: float
    viseme: str

    @property
    def dur(self) -> float:
        return self.end - self.start


@dataclass(frozen=True)
class MouthSample:
    viseme: str
    openness: float       # 0 closed .. 1 wide open
    scale_y: float        # transition stretch (1 = settled)
    seg_dur: float        # length of the current segment (s)
    speaking: bool


def _merge_equal(segs: list[Segment]) -> list[Segment]:
    out: list[Segment] = []
    for s in segs:
        if s.dur <= 0:
            continue
        if out and out[-1].viseme == s.viseme:
            out[-1] = Segment(out[-1].start, s.end, s.viseme)
        else:
            out.append(s)
    return out


# which shape survives when two merge: lip closures and teeth-on-lip read the
# strongest, then vowels from the most open; weak consonants give way to vowels
PRIORITY = {"MBP": 9, "FV": 8, "AI": 7, "O": 6, "E": 5, "U": 4, "WQ": 3, "L": 2, "etc": 1, "rest": 0}


def _similarity(a: str, b: str) -> float:
    if a == b:
        return 2.0
    if VISEME_FAMILY[a] == VISEME_FAMILY[b]:
        return 1.0
    return 0.5 - abs(OPENNESS[a] - OPENNESS[b]) * 0.4


def segments(timings) -> list[Segment]:
    """Phoneme timings (line-relative) -> clean mouth segments covering 0..end."""
    raw: list[Segment] = []
    for t in sorted(timings, key=lambda x: x.start):
        v = viseme_of(t.phoneme)
        s, e = float(t.start), max(float(t.end), float(t.start))
        if v is None:                                  # no change: extend the last shape
            if raw:
                raw[-1] = Segment(raw[-1].start, max(raw[-1].end, e), raw[-1].viseme)
            else:
                raw.append(Segment(s, e, "rest"))
            continue
        if raw and s > raw[-1].end:                    # a gap in the timings: silence
            raw.append(Segment(raw[-1].end, s, "rest"))
        if raw and s < raw[-1].end:                    # overlap: start where the last ended
            s = raw[-1].end
        raw.append(Segment(s, max(e, s), v))
    if not raw:
        return []
    if raw[0].start > 0:
        raw.insert(0, Segment(0.0, raw[0].start, "rest"))
    segs = _merge_equal(raw)
    for _ in range(200):
        changed = False
        # closures keep at least one frame, taken from the longer neighbour
        for i, s in enumerate(segs):
            if s.viseme == "MBP" and s.dur < CLOSE_MIN - 1e-9:
                need = CLOSE_MIN - s.dur
                nb = [k for k in (i - 1, i + 1) if 0 <= k < len(segs) and segs[k].dur - need >= MIN_HOLD]
                if nb:
                    k = max(nb, key=lambda k: segs[k].dur)
                    if k < i:
                        segs[k] = Segment(segs[k].start, segs[k].end - need, segs[k].viseme)
                        segs[i] = Segment(s.start - need, s.end, s.viseme)
                    else:
                        segs[k] = Segment(segs[k].start + need, segs[k].end, segs[k].viseme)
                        segs[i] = Segment(s.start, s.end + need, s.viseme)
                    changed = True
        # other short shapes (and short pauses) merge into the most similar neighbour
        cands = [(s.dur, i) for i, s in enumerate(segs)
                 if s.viseme != "MBP" and s.dur < (MIN_HOLD if s.viseme != "rest" else
                                                   min(MIN_HOLD * 2, LONG_PAUSE)) - 1e-9]
        if cands:
            _, i = min(cands)
            s = segs[i]
            nb = [k for k in (i - 1, i + 1) if 0 <= k < len(segs)]
            non_close = [k for k in nb if segs[k].viseme != "MBP"]
            pool = non_close or nb
            if pool:
                k = max(pool, key=lambda k: (_similarity(s.viseme, segs[k].viseme), segs[k].dur))
                n = segs[k]
                win = n.viseme
                if s.viseme != "rest" and n.viseme != "rest" and PRIORITY[s.viseme] > PRIORITY[n.viseme]:
                    win = s.viseme              # a quick vowel beats the weak consonant beside it
                segs[k] = Segment(min(n.start, s.start), max(n.end, s.end), win)
                del segs[i]
                changed = True
        segs = _merge_equal(segs)
        if not changed:
            break
    return segs


@functools.lru_cache(maxsize=256)
def _track_segments(track: LipSyncTrack) -> tuple[tuple[Segment, ...], tuple[float, ...]]:
    segs = tuple(segments(track.timings))
    return segs, tuple(s.start for s in segs)


def mouth_at(track: LipSyncTrack | None, t: float) -> MouthSample:
    """Mouth for video time t (rest outside the line)."""
    if track is None or not track.timings or t < track.start or t > track.end:
        return MouthSample("rest", 0.0, 1.0, 1.0, False)
    segs, starts = _track_segments(track)
    if not segs:
        return MouthSample("rest", 0.0, 1.0, 1.0, False)
    u = t - track.start
    i = max(0, bisect.bisect_right(starts, u) - 1)
    seg = segs[i]
    if u > segs[-1].end:
        return MouthSample("rest", 0.0, 1.0, 1.0, True)
    prev = segs[i - 1].viseme if i > 0 else "rest"
    cur = seg.viseme
    k = min(1.0, (u - seg.start) / RAMP)
    k = k * k * (3 - 2 * k)
    d_open = OPENNESS[cur] - OPENNESS[prev]
    # opening: start a little squashed and grow; closing: start a little tall and settle
    scale = 1.0 - 0.18 * d_open * (1.0 - k)
    return MouthSample(cur, OPENNESS[cur], scale, seg.dur, True)


def viseme_at(track: LipSyncTrack | None, t: float) -> tuple[str, float]:
    """(viseme, openness 0..1) at video time t (SHARED_INTERFACES §14.2)."""
    m = mouth_at(track, t)
    return m.viseme, m.openness


@functools.lru_cache(maxsize=256)
def emphasis_times(track: LipSyncTrack) -> tuple[float, ...]:
    """Line-relative times of stressed syllables used for eyebrow beats: primary
    stress marks at least 0.8 s apart (a brow on every word looks nervous)."""
    out: list[float] = []
    for t in track.timings:
        if t.phoneme == "ˈ" and (not out or t.start - out[-1] >= 0.8):
            out.append(t.start)
    return tuple(out)


def brow_beat(track: LipSyncTrack | None, t: float) -> float:
    """0..1 eyebrow lift: a quick rise on stressed syllables, and a raise that
    holds through the end of a question."""
    if track is None or not track.timings or t < track.start - 0.1 or t > track.end + 0.4:
        return 0.0
    u = t - track.start
    v = 0.0
    for e in emphasis_times(track):
        d = u - (e - 0.05)
        if 0 <= d < 0.45:
            v = max(v, math.sin(math.pi * min(1.0, d / 0.12) / 2) * (1 - max(0.0, d - 0.12) / 0.33))
    q = [x.start for x in track.timings if x.phoneme == "?"]
    for qs in q:                                          # question: brows up for its last word
        word = max((x.start for x in track.timings if x.phoneme == " " and x.start < qs), default=0.0)
        if word - 0.05 <= u <= qs + 0.35:
            v = max(v, 0.8)
    return min(1.0, v)


# ----------------------------------------------------------------------------- tracks
def envelope_timings(wav_path, text: str, hop: float = 0.01) -> tuple[PhonemeTiming, ...]:
    """Fallback timings when the voice gave none: the text's letters spread over
    the WAV's voiced stretches (loudness above a gate), pauses where it is quiet."""
    try:
        with wave.open(str(wav_path), "rb") as w:
            rate, ch, width = w.getframerate(), w.getnchannels(), w.getsampwidth()
            raw = w.readframes(w.getnframes())
    except (OSError, wave.Error, EOFError):
        return ()
    if width != 2:
        return ()
    x = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
    if ch > 1:
        x = x.reshape(-1, ch).mean(axis=1)
    n = int(len(x) // max(1, int(rate * hop)))
    if n == 0:
        return ()
    h = int(rate * hop)
    rms = np.sqrt(np.mean(x[:n * h].reshape(n, h) ** 2, axis=1))
    gate = max(rms.max() * 0.12, 1.0)
    voiced = rms > gate
    spans, i = [], 0
    while i < n:
        if voiced[i]:
            j = i
            while j < n and (voiced[j] or (j + 6 < n and voiced[j:j + 6].any())):
                j += 1
            spans.append((i * hop, j * hop))
            i = j
        else:
            i += 1
    letters = [c for c in re.sub(r"[^a-z]", "", text.lower())]
    total = sum(e - s for s, e in spans)
    if not spans or not letters or total <= 0:
        return ()
    out: list[PhonemeTiming] = []
    per = total / len(letters)
    li = 0
    for s, e in spans:
        k = max(1, round((e - s) / per))
        chunk = letters[li:li + k] or letters[-1:]
        li += k
        step = (e - s) / len(chunk)
        for m, c in enumerate(chunk):
            out.append(PhonemeTiming(c, s + m * step, s + (m + 1) * step))
        out.append(PhonemeTiming(",", e, e))
    return tuple(out)


def load_track(who: str, start: float, end: float, wav_path, text: str = "") -> LipSyncTrack:
    """A line's track: Kokoro's real timings from the sidecar, else the envelope guess."""
    from audio.phoneme_timing import read_sidecar
    timings = read_sidecar(wav_path) if wav_path else None
    if timings is None:
        print(f"[lipsync] no phoneme timings for {Path(str(wav_path)).name if wav_path else '?'}; "
              "envelope fallback")
        timings = envelope_timings(wav_path, text) if wav_path else ()
    return LipSyncTrack(who, float(start), float(end), tuple(timings))


def speech_for(tracks, who: str, t: float, pad: float = 0.05) -> LipSyncTrack | None:
    """The line `who` is speaking at t, from every character's tracks (dialogue)."""
    best = None
    for tr in tracks:
        if tr.who == who and tr.start - pad <= t <= tr.end + pad:
            if best is None or tr.start > best.start:
                best = tr
    return best
