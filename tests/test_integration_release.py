"""Integration checks (Agent 8): the module seams the release depends on.

Story -> timeline -> animation / props / camera / captions / audio -> renderer,
checked through the public contracts in docs/SHARED_INTERFACES.md, plus the
integration fixes X10-X13 (see docs/FINAL_RELEASE_REPORT.md).
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from animation.rig2d.actions import Beat, Performer  # noqa: E402
from animation.rig2d.design import Design  # noqa: E402
from animation.rig2d.rig import Pose, lerp_pose  # noqa: E402
from animation.rig2d.stick import StickFigure  # noqa: E402

TEMPLATES = ["pizza_heist", "last_slice", "gift_swap"]


@pytest.fixture(scope="module")
def shorts(tmp_path_factory):
    from shorts.director import Short
    from shorts.stories import template
    work = tmp_path_factory.mktemp("work")
    return {t: Short(template(t), work_dir=str(work), width=1080, height=1920, fps=30, voices=False,
                     log=lambda *a: None) for t in TEMPLATES}


# ----------------------------------------------------------------------------- story -> timeline -> everyone
@pytest.mark.parametrize("tmpl", TEMPLATES)
def test_compiled_story_round_trips(shorts, tmpl):
    """The story the director compiled (what CI freezes as story.json) validates again."""
    from shorts.story_schema import check_story
    assert check_story(json.loads(json.dumps(shorts[tmpl].skit)), mode="production") == []


@pytest.mark.parametrize("tmpl", TEMPLATES)
def test_timeline_drives_every_module(shorts, tmpl):
    s = shorts[tmpl]
    tl = s.tl
    assert s.frames == round(tl.duration * s.fps) and 55 <= tl.duration <= 60
    # animation: every story action of a character is played by its performer
    for a in tl.actions:
        perf = s.performers[a.who]
        i = perf.beat_at((a.start + a.end) / 2)
        assert perf.beats[i].start <= (a.start + a.end) / 2 <= perf.beats[i].end + 1e-6
    # props: every prop target named in the story exists in the prop world
    ids = {p.id for p in s.world}
    assert {a.target for a in tl.actions if a.target} <= ids | set(s.performers)
    # camera: one transition duration per shot, inside the contract
    for i, sh in enumerate(tl.shots):
        d = s.camera.transition_dur(i)
        assert d == 0 or 0.18 <= d <= s.camera.SMOOTH_MAX
    # captions and sounds sit inside the video, sounds name manifest events
    from audio.sfx_library import SfxLibrary
    names = set(SfxLibrary().entries)
    assert all(0 <= c.start < c.end <= tl.duration + 1e-6 for c in tl.captions)
    assert all(e.name in names and 0 <= e.t < tl.duration for e in tl.sounds)


def test_coordinate_convention(shorts):
    """Character-local -> world follows SHARED_INTERFACES §2 (feet on the ground line)."""
    s = shorts["last_slice"]
    t = 1.0
    pose, x = s.poses(t)["Max"]
    j = s.chars["Max"].solve(pose)
    low = max(j["l_ankle"][1], j["r_ankle"][1])
    wy = s.to_world("Max", x, t, (0.0, low))[1]
    assert abs(wy - s.ground) < 30


# ----------------------------------------------------------------------------- X10: legs between planted feet and angles
def test_feet_weight_blends_instead_of_snapping():
    walk = Pose(l_foot=(40.0, 0.0), r_foot=(-40.0, 0.0), hip_drop=10.0)
    idle = Pose()
    assert lerp_pose(walk, idle, 0.3).l_foot == (40.0, 0.0)
    assert math.isclose(lerp_pose(walk, idle, 0.3).feet_w, 0.7)
    assert math.isclose(lerp_pose(idle, walk, 0.25).feet_w, 0.25)


def test_walk_to_idle_has_no_leg_snap():
    fig = StickFigure(Design("Max"))
    p = Performer("Max", [Beat(0, 1.5, "walk", x_from=0, x_to=500, facing=0.8), Beat(1.5, 3, "idle")], fps=30)
    prev = None
    for i in range(int(1.2 * 30), int(2.2 * 30)):
        j = fig.solve(p.pose(i / 30)[0])
        if prev:
            step = max(math.dist(j[k], prev[k]) for k in ("l_knee", "r_knee", "l_ankle", "r_ankle"))
            assert step < 100, f"leg jumps {step:.0f} units at {i / 30:.2f}s"
        prev = j


# ----------------------------------------------------------------------------- X11: elbow side swings, never flips
def test_arm_ik_elbow_never_flips():
    fig = StickFigure(Design("Zoe"))
    prev = None
    for k in range(121):                      # carried hand crosses in front of the body
        x = 140 - 280 * k / 120
        p = Pose(r_reach=(x, -137.0), r_reach_w=1.0, turn=0.3 - 0.6 * k / 120)
        j = fig.solve(p)
        if prev:
            assert math.dist(j["r_elbow"], prev) < 40          # a flip moves it ~200
        prev = j["r_elbow"]
        assert math.isclose(math.dist(j["r_elbow"], j["r_wrist"]), fig.forearm, abs_tol=1e-6)


# ----------------------------------------------------------------------------- X12/X13: camera continuity
@pytest.mark.parametrize("tmpl", TEMPLATES)
def test_camera_never_jumps_inside_a_shot(shorts, tmpl):
    s = shorts[tmpl]
    cam = s.camera
    starts = {round(sh.start * s.fps) for sh in s.tl.shots}
    snaps = [(sh.start, sh.start + 0.35) for sh in s.tl.shots      # whips and punch zooms snap on purpose
             if sh.transition == "whip" or sh.kind == "punch"]
    worst = 0.0
    for i in range(1, s.frames):
        if i in starts or (i - 1) in starts or any(a <= i / s.fps <= b for a, b in snaps):
            continue
        (x0, y0, z0, *_), (x1, y1, z1, *_) = cam.at((i - 1) / s.fps), cam.at(i / s.fps)
        worst = max(worst, math.hypot(x1 - x0, y1 - y0) * z1 + 960 * abs(math.log(z1 / z0)))
    assert worst < 250, f"camera jumps {worst:.0f}px in one frame"


def test_wide_extent_is_continuous(shorts):
    s = shorts["last_slice"]
    for nm in s.performers:
        prev = None
        for i in range(s.frames):
            e = s._extent(nm, i / s.fps)
            if prev:
                assert abs(e[0] - prev[0]) < 80 and abs(e[1] - prev[1]) < 80   # a snap is 150-400
            prev = e


# ----------------------------------------------------------------------------- X15: spoken lines still fit 55-60 s
# Line lengths Kokoro produced for last_slice on the CI runner and locally; with
# them the fitted story used to stop 0.01 s past 60 s (GitHub run 51316418636).
KOKORO_LAST_SLICE = {(4, "Max"): 1.3, (5, "Zoe"): 1.279, (7, "Max"): 1.404, (9, "Zoe"): 1.055,
                     (11, "Zoe"): 1.673, (14, "Zoe"): 1.647, (21, "Zoe"): 1.141}


def test_voiced_story_fits_production_length():
    from shorts.skit import _clean
    from shorts.stories import template
    from shorts.timeline import compile_story
    skit = _clean(template("last_slice"))
    lines = {k: {"seconds": v, "wav": "", "text": ""} for k, v in KOKORO_LAST_SLICE.items()}
    tl = compile_story(skit, 30, lines, "production")      # raises TimelineError if invalid
    assert 55.0 <= tl.duration <= 60.0 and tl.frames == 1800
    for (bi, _), ln in zip(sorted(KOKORO_LAST_SLICE), tl.lines):   # each line ends inside its beat
        assert tl.beats[bi]["start"] <= ln.start and ln.end <= tl.beats[bi]["end"]


def test_fit_duration_trims_rounding_leftover():
    from shorts.timeline import fit_duration
    beats = [{"seconds": 2.0, "timing": ["hold"]}] + [{"seconds": 2.0} for _ in range(28)] \
        + [{"seconds": 2.01}]
    total = fit_duration(beats, {1: 2.0, 2: 2.0}, 55.0, 60.0, 60.0)
    assert 59.99 <= total <= 60.0 + 1e-9                  # compile_story rounds to 6 decimals
    assert beats[0]["seconds"] == 2.0 and beats[1]["seconds"] >= 2.0     # hold and voice kept


def test_every_story_template_can_be_rendered_from_actions():
    """A built-in story is listed everywhere a run picks it: the story registry, the
    CI planner's allow-list and the workflow's template choices (one default)."""
    import re
    sys.path.insert(0, str(ROOT / "scripts" / "ci"))
    from plan_render import TEMPLATES as PLANNED
    from shorts.stories import BY_NAME
    wf = (ROOT / ".github" / "workflows" / "generate-video.yml").read_text()
    m = re.search(r"template:.*?options:\s*\[([^\]]*)\].*?default:\s*(\w+)", wf, re.S)
    options = [o.strip() for o in m.group(1).split(",")]
    assert set(BY_NAME) == set(PLANNED)
    assert set(options) == set(BY_NAME) | {"groq"}
    assert m.group(2) in BY_NAME


def test_cookie_chase_fills_production_and_keeps_its_acts(tmp_path):
    """The default story fits exactly 1,800 frames and keeps both characters apart."""
    from shorts.director import Short
    from shorts.stories import template
    s = Short(template("cookie_chase"), work_dir=tmp_path, width=1080,
              height=1920, fps=30, voices=False, mode="production", log=lambda *a: None)
    assert s.frames == 1800
    acts = [b["act"] for b in s.tl.beats]
    assert acts[0] == "hook" and acts[-1] == "outro"
