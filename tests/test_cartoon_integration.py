"""C6 integration: the director's cartoon style, its stick fallback and speech tracks.

The stick style must stay byte-for-byte what it was before C6: the golden hashes
below were recorded from the director at the commit before C6 (540x960, 15 fps,
no voices) and the same frames were hashed again after the change.
"""
from __future__ import annotations

import hashlib
import json
import wave
from pathlib import Path

import numpy as np
import pytest
import skia

from animation.rig2d.actions import Performer
from animation.rig2d.stick import StickFigure
from shorts.director import Short
from shorts.stories import template

ROOT = Path(__file__).resolve().parents[1]
GOLDEN_SKIA = "144.1"
GOLDEN = {"cookie_chase@0.5": "605c3b51f2af1e1b", "cookie_chase@15.0": "38a3118a743190bc",
          "cookie_chase@44.4": "c69e2853fff02936", "gift_swap@7.3": "e41579fb0a46dd4b",
          "gift_swap@31.2": "653c2a9361204670"}


def short(story, tmp_path, style="stick", w=270, h=480, **kw):
    logs = []
    s = Short(story, None, tmp_path / "work", width=w, height=h, fps=15, voices=kw.pop("voices", False),
              mode="preview", log=logs.append, style=style, **kw)
    s.logs = logs
    return s


def frame_bytes(s, t):
    surf = skia.Surface(s.W, s.H)
    s.frame(surf.getCanvas(), t)
    return surf.makeImageSnapshot().tobytes()


def tone(path: Path, seconds: float, rate: int = 24000):
    n = int(seconds * rate)
    tt = np.arange(n) / rate
    env = np.clip(np.minimum(tt, seconds - tt) / 0.03, 0, 1) * (0.6 + 0.4 * np.sin(tt * 2 * np.pi * 4))
    data = (env * 0.4 * np.sin(2 * np.pi * 220 * tt) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1), f.setsampwidth(2), f.setframerate(rate)
        f.writeframes(data.tobytes())


def fake_voices(monkeypatch, tmp_path, sidecar=True):
    """Short._voice_lines with tone WAVs (and phoneme sidecars) instead of a TTS."""
    from audio.phoneme_timing import write_sidecar
    from animation.cartoon.interfaces import PhonemeTiming

    def lines(self):
        out = {}
        for bi, beat in enumerate(self.skit["beats"]):
            for a in beat["actions"]:
                if a["say"]:
                    sec = min(beat["seconds"] - 0.6, 0.4 + 0.3 * len(a["say"].split()))
                    wav = tmp_path / f"line{bi}_{a['who']}.wav"
                    tone(wav, sec)
                    if sidecar:
                        n = 8
                        write_sidecar(wav, [PhonemeTiming(("m", "æ", "k", "s")[k % 4], sec * k / n,
                                                          sec * (k + 1) / n) for k in range(n)])
                    out[(bi, a["who"])] = {"wav": str(wav), "seconds": sec, "text": a["say"]}
        return out
    monkeypatch.setattr(Short, "_voice_lines", lines)


# -- cartoon style -------------------------------------------------------------------
def test_cartoon_style_renders_a_story(tmp_path):
    s = short(template("cookie_chase"), tmp_path, "cartoon")
    assert s.cartoon == {"Max"}                         # Max has a package, Zoe has none
    assert not isinstance(s.chars["Max"], StickFigure)
    assert isinstance(s.chars["Zoe"], StickFigure)
    assert type(s.performers["Max"]).__name__ == "ActingPerformer"
    assert type(s.performers["Zoe"]) is Performer
    stick = short(template("cookie_chase"), tmp_path, "stick")
    differs = 0
    for t in (0.5, 12.0, 30.0, 50.0):
        img = frame_bytes(s, t)
        assert len(set(img[::97])) > 20                 # a real picture, not a blank frame
        differs += img != frame_bytes(stick, t)
    assert differs == 4
    meta = s.metadata()
    assert meta["style"] == "cartoon" and meta["cartoon"] == ["Max"]


def test_unknown_style_is_refused(tmp_path):
    with pytest.raises(ValueError):
        short(template("cookie_chase"), tmp_path, "anime")


def test_missing_package_falls_back_to_a_stick_figure(tmp_path):
    story = template("cookie_chase")
    s = short(story, tmp_path, "cartoon")
    assert "[cartoon] no package for Zoe; stick figure" in s.logs
    assert not any("no package for Max" in x for x in s.logs)
    story = json.loads(json.dumps(story).replace('"Max"', '"Nobody"'))
    s = short(story, tmp_path, "cartoon")
    assert s.cartoon == set() and all(isinstance(c, StickFigure) for c in s.chars.values())
    assert "[cartoon] no package for Nobody; stick figure" in s.logs
    frame_bytes(s, 10.0)


def test_cartoon_props_sit_on_the_hand_art_grip(tmp_path):
    from animation.cartoon.props_bridge import grip_point
    s = short(template("cookie_chase"), tmp_path, "cartoon")
    held = [(p.id, t) for p in s.world for t in np.arange(0.5, s.duration, 0.5)
            if s.world.state(p.id, t, s.hand).owner == "Max" and s.world.state(p.id, t, s.hand).held]
    assert held, "Max holds the cookie at some point"
    _, t = held[0]
    pose, x = s.poses(t)["Max"]
    side = "l" if pose.turn >= 0 else "r"
    j = s.chars["Max"].solve(pose)
    g = grip_point(s.chars["Max"], j, side, pose, s.draw_context("Max", t))
    hx, hy, _ = s.hand("Max", side, t)
    assert (hx, hy) == pytest.approx(s.to_world("Max", x, t, g))


# -- stick style stays as it was -----------------------------------------------------
def test_stick_style_never_reaches_cartoon_code(tmp_path, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("cartoon code on the stick path")
    monkeypatch.setattr(Short, "draw_context", boom)
    monkeypatch.setattr(Short, "_cartoon_setup", boom)
    s = short(template("cookie_chase"), tmp_path)
    assert s.style == "stick" and s.cartoon == set() and s.speech == []
    assert all(type(p) is Performer for p in s.performers.values())
    for t in (1.0, 20.0, 40.0):
        frame_bytes(s, t)


@pytest.mark.skipif(skia.__version__ != GOLDEN_SKIA, reason="golden hashes are for skia " + GOLDEN_SKIA)
def test_stick_frames_are_unchanged(tmp_path):
    shorts = {}
    for key, want in GOLDEN.items():
        name, t = key.split("@")
        if name not in shorts:
            shorts[name] = short(template(name), tmp_path, w=540, h=960)
        got = hashlib.sha256(frame_bytes(shorts[name], float(t))).hexdigest()[:16]
        assert got == want, key


# -- speech ----------------------------------------------------------------------------
def test_speech_is_set_exactly_while_a_line_plays(tmp_path, monkeypatch):
    fake_voices(monkeypatch, tmp_path)
    s = short(template("cookie_chase"), tmp_path, "cartoon", voices=True)
    max_lines = [ln for ln in s.tl.lines if ln.who == "Max"]
    assert max_lines and all(ln.wav for ln in max_lines)
    assert len(s.speech) == len(max_lines)
    assert all(tr.who == "Max" and len(tr.timings) == 8 for tr in s.speech)   # the sidecar's timings
    assert "Zoe" not in {tr.who for tr in s.speech}     # stick figures get no track
    for i in range(s.frames):
        t = i / s.fps
        ctx = s.draw_context("Max", t)
        line = [ln for ln in max_lines if ln.start <= t < ln.end]
        if line:
            assert ctx.speech is not None, t
            assert (ctx.speech.start, ctx.speech.end) == (line[-1].start, line[-1].end)
        else:
            assert ctx.speech is None, t
        assert ctx.t == t and ctx.who == "Max" and ctx.fps == 15


def test_speech_drives_the_cartoon_mouth(tmp_path, monkeypatch):
    from animation.cartoon.face import face_state
    fake_voices(monkeypatch, tmp_path)
    s = short(template("cookie_chase"), tmp_path, "cartoon", voices=True)
    tr = s.speech[0]
    t = (tr.start + tr.end) / 2
    pose, _ = s.poses(t)["Max"]
    st = face_state(pose, s.draw_context("Max", t))
    assert st.speaking and st.mouth != "rest"


def test_envelope_fallback_without_a_sidecar(tmp_path, monkeypatch):
    fake_voices(monkeypatch, tmp_path, sidecar=False)
    s = short(template("cookie_chase"), tmp_path, "cartoon", voices=True)
    assert s.speech and all(tr.timings for tr in s.speech)          # guessed from the WAV


def test_cartoon_style_asks_the_tts_for_phoneme_timings(tmp_path, monkeypatch):
    import audio.phoneme_timing as PT
    import audio.tts_engine as TE
    calls = {"timed": 0, "plain": 0}

    class FakeTTS:
        backend = "silence"

        def __init__(self, *a, **k):
            pass

        def synthesize(self, text, out, voice, emotion="neutral"):
            calls["plain"] += 1
            tone(Path(out), 0.4 + 0.3 * len(text.split()))
            return {"path": str(out)}

    def timed(engine, text, out, voice, emotion="neutral"):
        calls["timed"] += 1
        return engine.synthesize(text, out, voice, emotion)
    monkeypatch.setattr(TE, "TTSEngine", FakeTTS)
    monkeypatch.setattr(PT, "synthesize_line", timed)

    class S:
        piper_voice_dir, tts_provider, kokoro_model_dir = "models/piper", "silence", "models/kokoro"
    story = template("cookie_chase")
    n = sum(1 for b in story["beats"] for a in b["actions"] if a.get("say"))
    Short(story, S(), tmp_path / "c", width=270, height=480, fps=15, mode="preview",
          log=lambda *a: None, style="cartoon")
    assert calls == {"timed": n, "plain": n}
    calls.update(timed=0, plain=0)
    Short(story, S(), tmp_path / "s", width=270, height=480, fps=15, mode="preview",
          log=lambda *a: None, style="stick")
    assert calls == {"timed": 0, "plain": n}


# -- run options -------------------------------------------------------------------------
def test_style_option_on_every_entry_point():
    for script in ("scripts/render_video.py", "scripts/run_agents.py", "scripts/ci/plan_render.py"):
        src = (ROOT / script).read_text()
        assert '"--style", choices=["stick", "cartoon"], default="stick"' in src, script
        assert "style=" in src
    wf = (ROOT / ".github/workflows/generate-video.yml").read_text()
    assert "      style:\n" in wf and "options: [stick, cartoon]" in wf
    assert "STYLE: ${{ inputs.style }}" in wf
    assert wf.count('--style "$STYLE"') == 4            # plan, partial preview, team render, shard


def test_render_video_passes_the_style(monkeypatch, tmp_path):
    import scripts.render_video as RV
    seen = {}

    class Stop(Exception):
        pass

    def fake_short(*a, **k):
        seen.update(k)
        raise Stop
    import shorts.director as D
    monkeypatch.setattr(D, "Short", fake_short)
    with pytest.raises(Stop):
        RV.main(["--template", "cookie_chase", "--style", "cartoon", "--out", str(tmp_path)])
    assert seen["style"] == "cartoon"
