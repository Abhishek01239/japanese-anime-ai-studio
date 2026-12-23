"""QA release checks (Agent 7): independent probes on the built Shorts, and the
FFprobe/FFmpeg validator on small synthetic files.

Known open defects are marked xfail(strict=True) with their QA id: when the
owning agent fixes one, the test starts passing, fails as XPASS, and the mark
must be removed (so a fix is noticed and the gate is re-run).
"""
from __future__ import annotations

import math
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from qa import probes  # noqa: E402
from scripts.qa import validate_render as vr  # noqa: E402

TEMPLATES = ["pizza_heist", "last_slice", "gift_swap"]


@pytest.fixture(scope="module")
def results():
    from scripts.qa.run_probes import run
    from shorts.stories import template
    res = run({t: template(t) for t in TEMPLATES})
    return {t: {r["name"]: r for r in rs} for t, rs in res.items()}


# ----------------------------------------------------------------------------- probes on the templates
PASSING = ["bone lengths constant", "no frozen characters", "planted feet do not slide", "feet on the floor",
           "blinking", "idle breathing", "z-index order", "held props stay in hand", "prop continuity",
           "characters do not overlap", "focus character in frame", "duration 55-60 s", "five narrative acts",
           "event timestamps and frames", "no missing references", "caption timing",
           "sound triggers inside beats"]


@pytest.mark.parametrize("probe", PASSING)
@pytest.mark.parametrize("tmpl", TEMPLATES)
def test_probe_passes(results, tmpl, probe):
    r = results[tmpl][probe]
    assert r["ok"], f"{tmpl}: {probe}: {r['detail']}"


def test_every_probe_reported(results):
    for t in TEMPLATES:
        assert set(PASSING) | {"no joint pops", "smooth camera"} == set(results[t])


@pytest.mark.xfail(strict=True, reason="Q01 (Agent 1): limbs snap in one frame when foot IK engages/releases "
                                       "or an elbow flips its bend side")
@pytest.mark.parametrize("tmpl", TEMPLATES)
def test_no_joint_pops(results, tmpl):
    assert results[tmpl]["no joint pops"]["ok"]


@pytest.mark.xfail(strict=True, reason="Q02/Q03 (Agent 3): camera jumps for 2 frames mid-shot (last_slice 35.87 s); "
                                       "smooth transitions move up to ~230 px per frame")
@pytest.mark.parametrize("tmpl", TEMPLATES)
def test_camera_smooth(results, tmpl):
    assert results[tmpl]["smooth camera"]["ok"]


# ----------------------------------------------------------------------------- the probes can fail
def _fake(steps):
    """A Sampler stand-in: one character whose wrist moves by `steps` px per frame."""
    keys = probes.LIMB_KEYS + ("pelvis",)
    x, world = 0.0, []
    for d in [0.0] + list(steps):
        x += d
        world.append({k: (x if k == "l_wrist" else 0.0, 0.0) for k in keys})
    perf = SimpleNamespace(beats=[SimpleNamespace(action="idle")], beat_at=lambda t: 0)
    return SimpleNamespace(names=["A"], world={"A": world}, times=[i / 30 for i in range(len(world))],
                           s=SimpleNamespace(performers={"A": perf}), fps=30, n=len(world),
                           action=lambda nm, t: "idle")


def test_joint_pop_probe_flags_a_spike_not_fast_motion():
    assert not probes.joint_steps(_fake([5] * 10 + [150] + [5] * 10)).ok        # a one-frame pop
    assert probes.joint_steps(_fake([100] * 10)).ok                              # steady fast motion


def test_story_probe_flags_a_short_video():
    tl = SimpleNamespace(acts={"hook": (0, 5), "escalation": (5, 20), "subplot": (20, 30),
                               "climax": (30, 40), "outro": (40, 45)})
    dur, acts = probes.story_structure(SimpleNamespace(duration=45.0, tl=tl))
    assert not dur.ok and acts.ok


# ----------------------------------------------------------------------------- the video validator
def _mp4(path, size="540x960", rate=15, secs=2, faststart=True):
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=size={size}:rate={rate}",
           "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000", "-t", str(secs),
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-ac", "2", "-ar", "48000"]
    cmd += (["-movflags", "+faststart"] if faststart else []) + [str(path)]
    subprocess.run(cmd, check=True)
    return path


def test_validator_passes_a_good_preview():
    with tempfile.TemporaryDirectory() as d:
        rep = vr.validate(_mp4(Path(d) / "a.mp4"), "preview", partial=True, frames=30)
        assert rep["ok"], rep["issues"]
        o = rep["observations"]
        assert o["video"]["size"] == "540x960" and o["video"]["frames"] == 30
        assert o["picture"]["black_frames"] == 0 and o["audio"]["clipped_samples"] == 0
        assert abs(o["timing"]["step_max"] - 1 / 15) < 1e-3


def test_validator_flags_wrong_size_rate_count_and_faststart():
    with tempfile.TemporaryDirectory() as d:
        rep = vr.validate(_mp4(Path(d) / "b.mp4", size="640x360", rate=25, faststart=False),
                          "preview", partial=True, frames=30)
        msgs = " ".join(i["message"] for i in rep["issues"])
        assert not rep["ok"]
        for word in ("size 640x360", "frame rate", "frames, expected 30", "fast start"):
            assert word in msgs, msgs


def test_validator_reports_a_missing_file():
    rep = vr.validate("/nonexistent/x.mp4", "production")
    assert not rep["ok"] and rep["issues"][0]["severity"] == "CRITICAL"


def test_blip_detector():
    g = np.zeros((10, 192, 108), np.int16)
    g[5] = 200                                    # one white frame, then back
    assert vr.blips(g) == [5]
    g2 = np.zeros((10, 192, 108), np.int16)
    g2[5:] = 200                                  # a cut that stays
    assert vr.blips(g2) == []


def test_sync_measures_a_late_sound():
    """Place a library sound 40 ms late in a quiet mix: the measured error is 40 ms (+-4)."""
    import wave
    from audio.sfx_library import SfxLibrary
    res = SfxLibrary().resolve("impact")
    with wave.open(str(res.file)) as w:
        y = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
        y = y.reshape(-1, w.getnchannels()).mean(axis=1)
        sr = w.getframerate()
    assert sr == 48000
    mix = np.random.default_rng(0).normal(0, 1e-4, 3 * sr).astype(np.float32)
    at = int((1.0 + res.entry.delay + 0.040) * sr)
    mix[at:at + len(y)] += y[: len(mix) - at]
    errs = vr.sync_errors(mix, [{"name": "impact", "t": 1.0}])
    assert errs and math.isclose(errs[0][2], 40.0, abs_tol=4.0), errs
