"""C3: Kokoro phoneme timings -> visemes -> mouth timeline."""
from __future__ import annotations

import json
import math
import sys
import wave
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from animation.cartoon import lipsync as L  # noqa: E402
from animation.cartoon.interfaces import VISEMES, LipSyncTrack, PhonemeTiming  # noqa: E402
from audio import phoneme_timing as PT  # noqa: E402

# Real Kokoro (kokoro-onnx 0.6.1, am_puck, speed 1.1) timings for
# "Wait, where did my cookie go? Maybe the cat took it!"
KOKORO = [("w", .033, .083), ("ˈ", .083, .133), ("e", .133, .183), ("ɪ", .183, .233), ("t", .233, .258),
          (",", .258, .283), (" ", .283, .308), ("w", .308, .333), ("ˌ", .333, .358), ("ɛ", .358, .383),
          ("ɹ", .383, .408), (" ", .408, .433), ("d", .433, .458), ("ˈ", .458, .483), ("ɪ", .483, .508),
          ("d", .508, .533), (" ", .533, .558), ("m", .558, .608), ("a", .608, .658), ("ɪ", .658, .708),
          (" ", .708, .758), ("k", .758, .783), ("ˈ", .783, .808), ("ʊ", .808, .858), ("k", .858, .933),
          ("i", .933, .983), (" ", .983, 1.033), ("ɡ", 1.033, 1.083), ("ˈ", 1.083, 1.158), ("o", 1.158, 1.233),
          ("ʊ", 1.233, 1.333), ("?", 1.333, 1.383), (" ", 1.383, 1.433), ("m", 1.433, 1.458), ("ˈ", 1.458, 1.483),
          ("e", 1.483, 1.508), ("ɪ", 1.508, 1.558), ("b", 1.558, 1.608), ("i", 1.608, 1.633), ("ː", 1.633, 1.658),
          (" ", 1.658, 1.683), ("ð", 1.683, 1.708), ("ə", 1.708, 1.733), (" ", 1.733, 1.783), ("k", 1.783, 1.833),
          ("ˈ", 1.833, 1.908), ("æ", 1.908, 1.958), ("t", 1.958, 1.983), (" ", 1.983, 2.033), ("t", 2.033, 2.058),
          ("ˈ", 2.058, 2.108), ("ʊ", 2.108, 2.158), ("k", 2.158, 2.208), (" ", 2.208, 2.283), ("ɪ", 2.283, 2.358),
          ("t", 2.358, 2.667), ("!", 2.667, 2.667)]
TIMINGS = tuple(PhonemeTiming(*x) for x in KOKORO)
KOKORO_MODEL = ROOT / "models" / "kokoro" / "kokoro-v1.0.onnx"


def track(timings=TIMINGS, start=1.0, who="max"):
    end = start + max(t.end for t in timings)
    return LipSyncTrack(who, start, end, tuple(timings))


# --------------------------------------------------------------------------- mapping
def test_eight_mouth_families():
    fam = {L.VISEME_FAMILY[L.viseme_of(p)] for p in "m b p i a o u w f v l θ s t ,".split()}
    assert fam == {"closed", "wide", "open", "round", "teeth_lip", "tongue", "teeth", "neutral"}
    assert set(L.PHONEME_VISEME.values()) <= set(VISEMES)


@pytest.mark.parametrize("ph,vis", [("m", "MBP"), ("b", "MBP"), ("p", "MBP"), ("i", "E"), ("ɪ", "E"),
                                    ("ɑ", "AI"), ("æ", "AI"), ("o", "O"), ("ɔ", "O"), ("u", "U"),
                                    ("ʊ", "U"), ("w", "WQ"), ("f", "FV"), ("v", "FV"), ("l", "L"),
                                    ("θ", "L"), ("s", "etc"), ("t", "etc"), ("ə", "etc"), (".", "rest"),
                                    ("?", "rest"), ("tʃ", "etc"), ("eɪ", "E"), ("aɪ", "AI")])
def test_phoneme_viseme(ph, vis):
    assert L.viseme_of(ph) == vis


@pytest.mark.parametrize("mark", [" ", "ˈ", "ˌ", "ː"])
def test_stress_length_and_spaces_do_not_change_the_mouth(mark):
    assert L.viseme_of(mark) is None


def test_every_kokoro_symbol_is_mapped():
    """Every phoneme Kokoro's English phonemizers emit maps to a mouth or "no change"."""
    ipa = "pbtdkɡgfvθðszʃʒhmnŋlɹrwjʧʤɾʔiɪeɛæaɑɒɔoʊuʌəɚɜᵻɐᵊAIOQWY"
    for ch in ipa:
        assert L.viseme_of(ch) in VISEMES, ch
    for ch in " ˈˌː.,!?;:—…":
        assert L.viseme_of(ch) in (None, "rest")


# --------------------------------------------------------------------------- segments
def test_segments_cover_the_line_without_gaps():
    segs = L.segments(TIMINGS)
    assert segs[0].start == 0.0
    for a, b in zip(segs, segs[1:]):
        assert b.start == pytest.approx(a.end)
        assert a.viseme != b.viseme                    # identical neighbours are merged
    assert segs[-1].end == pytest.approx(TIMINGS[-1].end)


def test_no_flicker_min_hold_and_closures_kept():
    segs = L.segments(TIMINGS)
    for s in segs[1:-1]:
        lim = L.CLOSE_MIN if s.viseme == "MBP" else L.MIN_HOLD
        assert s.dur >= lim - 1e-9, s
    # every m/b/p in the speech still closes the mouth
    for t in TIMINGS:
        if t.phoneme in "mbp":
            mid = (t.start + t.end) / 2
            near = [s for s in segs if s.viseme == "MBP" and s.start - 0.04 <= mid <= s.end + 0.04]
            assert near, t


def test_consecutive_similar_phonemes_merge():
    seq = [PhonemeTiming("e", 0.0, 0.05), PhonemeTiming("ɪ", 0.05, 0.1), PhonemeTiming("i", 0.1, 0.2)]
    assert [s.viseme for s in L.segments(seq)] == ["E"]
    seq = [PhonemeTiming("o", 0.0, 0.1), PhonemeTiming("ʊ", 0.1, 0.12), PhonemeTiming("u", 0.12, 0.3)]
    segs = L.segments(seq)
    assert len(segs) <= 2 and all(L.VISEME_FAMILY[s.viseme] == "round" for s in segs)


def test_a_brief_shape_between_two_like_shapes_is_absorbed():
    seq = [PhonemeTiming("a", 0.0, 0.2), PhonemeTiming("s", 0.2, 0.225), PhonemeTiming("a", 0.225, 0.4)]
    assert [s.viseme for s in L.segments(seq)] == ["AI"]


def test_a_quick_m_still_closes_for_a_frame():
    seq = [PhonemeTiming("a", 0.0, 0.2), PhonemeTiming("m", 0.2, 0.21), PhonemeTiming("a", 0.21, 0.4)]
    segs = L.segments(seq)
    mbp = [s for s in segs if s.viseme == "MBP"]
    assert len(mbp) == 1 and mbp[0].dur >= L.CLOSE_MIN - 1e-9


def test_pauses_and_punctuation():
    short = [PhonemeTiming("a", 0, .2), PhonemeTiming(",", .2, .225), PhonemeTiming("o", .225, .4)]
    assert "rest" not in [s.viseme for s in L.segments(short)]       # a comma flick merges away
    long_ = [PhonemeTiming("a", 0, .2), PhonemeTiming(".", .2, .6), PhonemeTiming("o", .6, .8)]
    assert [s.viseme for s in L.segments(long_)] == ["AI", "rest", "O"]
    gap = [PhonemeTiming("a", 0, .2), PhonemeTiming("o", .7, .9)]       # silence between timings
    assert [s.viseme for s in L.segments(gap)] == ["AI", "rest", "O"]


# --------------------------------------------------------------------------- timeline
def test_silence_outside_the_line():
    tr = track()
    assert L.viseme_at(tr, 0.5) == ("rest", 0.0)
    assert L.viseme_at(tr, tr.end + 0.2) == ("rest", 0.0)
    assert L.viseme_at(None, 3.0) == ("rest", 0.0)
    assert not L.mouth_at(tr, 0.5).speaking and L.mouth_at(tr, 1.5).speaking


def test_mouth_follows_the_real_timings():
    """Every vowel Kokoro reports shows an open (vowel) mouth at its middle on the
    video timeline, and every lip closure shows closed lips within a frame of it."""
    tr = track(start=2.0)
    vowels = {"wide", "open", "round"}
    hits = total = 0
    for t in TIMINGS:
        v = L.viseme_of(t.phoneme)
        mid = tr.start + (t.start + t.end) / 2
        if v is not None and L.VISEME_FAMILY[v] in vowels:
            total += 1
            hits += L.VISEME_FAMILY[L.viseme_at(tr, mid)[0]] in vowels
        if v == "MBP":
            near = [L.viseme_at(tr, mid + d)[0] for d in (-1 / 30, 0, 1 / 30)]
            assert "MBP" in near, t
    assert total >= 12 and hits / total >= 0.9


@pytest.mark.parametrize("fps", [24, 30, 60])
def test_frame_runs(fps):
    """Sampled per frame: no shape flashes for a single frame, except a closure."""
    tr = track(start=0.0)
    seq = [L.viseme_at(tr, i / fps)[0] for i in range(int(tr.end * fps) + 1)]
    runs, cur, n = [], seq[0], 0
    for v in seq:
        if v == cur:
            n += 1
        else:
            runs.append((cur, n))
            cur, n = v, 1
    runs.append((cur, n))
    for v, n in runs[1:-1]:
        if v != "MBP":
            assert n >= math.floor(L.MIN_HOLD * fps) - (1 if fps < 30 else 0), (v, n, runs)
    assert sum(1 for v, _ in runs if v == "MBP") >= 2      # "my", "maybe" (and its b) close


def test_transitions_settle():
    tr = track(start=0.0)
    segs = L.segments(TIMINGS)
    s = next(x for x in segs if x.viseme == "AI")
    at_start = L.mouth_at(tr, s.start + 0.001).scale_y
    later = L.mouth_at(tr, s.start + L.RAMP + 0.005).scale_y
    assert at_start < 1.0 and later == pytest.approx(1.0)


def test_brow_beats_on_stress_and_questions():
    tr = track(start=0.0)
    em = L.emphasis_times(tr)
    assert em and all(b - a >= 0.8 for a, b in zip(em, em[1:]))
    assert L.brow_beat(tr, em[0] + 0.07) > 0.5
    q = next(t for t in TIMINGS if t.phoneme == "?")
    assert L.brow_beat(tr, q.start - 0.05) >= 0.8
    assert L.brow_beat(tr, -1.0) == 0.0


def test_dialogue_tracks_per_character():
    a = track(start=0.0, who="max")
    b = track(start=3.5, who="mia")
    c = track(start=6.0, who="max")
    tracks = [a, b, c]
    assert L.speech_for(tracks, "max", 1.0) is a
    assert L.speech_for(tracks, "max", 4.0) is None
    assert L.speech_for(tracks, "mia", 4.0) is b
    assert L.speech_for(tracks, "max", 6.5) is c


# --------------------------------------------------------------------------- sidecars
def _wav(path, seconds, rate=48000, voiced=(0.2, 1.0)):
    x = np.zeros(int(seconds * rate), dtype=np.float32)
    a, b = (int(v * rate) for v in voiced)
    x[a:b] = 0.3 * np.sin(2 * np.pi * 180 * np.arange(b - a) / rate)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes((x * 32767).astype(np.int16).tobytes())


def test_sidecar_roundtrip_and_track(tmp_path):
    wav = tmp_path / "line.wav"
    _wav(wav, 3.0)
    PT.write_sidecar(wav, TIMINGS, {"voice": "am_puck", "speed": 1.1, "lang": "en-us", "text": "x"})
    doc = json.loads(PT.sidecar_path(wav).read_text())
    assert doc["schema"] == "kokoro-phonemes/1" and len(doc["timings"]) == len(TIMINGS)
    tr = L.load_track("max", 5.0, 7.7, wav, "x")
    assert tr.timings == PT.read_sidecar(wav) and tr.start == 5.0


def test_envelope_fallback_without_sidecar(tmp_path, capsys):
    wav = tmp_path / "old.wav"
    _wav(wav, 1.5, voiced=(0.3, 1.1))
    tr = L.load_track("max", 0.0, 1.5, wav, "hello mom")
    assert "envelope fallback" in capsys.readouterr().out
    assert tr.timings
    voiced = [t for t in tr.timings if t.phoneme.isalpha()]
    assert voiced[0].start == pytest.approx(0.3, abs=0.03)
    assert voiced[-1].end == pytest.approx(1.1, abs=0.08)
    assert L.viseme_at(tr, 0.1)[0] == "rest"


def test_align_offset(tmp_path):
    wav = tmp_path / "a.wav"
    _wav(wav, 2.0, voiced=(0.25, 1.5))
    t = (PhonemeTiming("h", 0.0, 0.05), PhonemeTiming("a", 0.05, 0.4))
    assert PT.align_offset(wav, t) == pytest.approx(0.25, abs=0.02)
    t2 = (PhonemeTiming("a", 0.24, 0.4),)
    assert PT.align_offset(wav, t2) == 0.0


@pytest.mark.skipif(not KOKORO_MODEL.exists(), reason="Kokoro model not downloaded")
def test_kokoro_line_writes_real_timings(tmp_path):
    from audio.tts_engine import TTSEngine, wav_duration
    eng = TTSEngine()
    if eng.backend != "kokoro":
        pytest.skip("Kokoro backend unavailable")
    wav = tmp_path / "k.wav"
    info = PT.synthesize_line(eng, "Maybe the cat took it!", wav,
                              {"kokoro_voice": "am_puck", "kokoro_lang": "en-us"})
    assert info["backend"] == "kokoro" and info["phonemes"]
    tm = PT.read_sidecar(wav)
    assert tm and all(a.start <= b.start for a, b in zip(tm, tm[1:]))
    assert tm[-1].end <= wav_duration(wav) + 0.05
    first = next(t.start for t in tm if t.phoneme not in PT.SILENT)
    assert abs(PT.wav_onset(wav) - first) < 0.08       # timings line up with the audio
    assert [s.viseme for s in L.segments(tm)].count("MBP") >= 1   # "Maybe"
