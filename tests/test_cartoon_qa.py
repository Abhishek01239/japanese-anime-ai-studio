"""C7: the cartoon QA probes catch what they claim to catch (and pass clean input)."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from animation.cartoon.assets import load_character  # noqa: E402
from animation.cartoon.interfaces import DrawContext  # noqa: E402
from animation.cartoon.puppet import CartoonCharacter  # noqa: E402
from animation.rig2d.rig import Pose  # noqa: E402
from qa import cartoon_probes as P  # noqa: E402


@pytest.fixture(scope="module")
def ch():
    return CartoonCharacter(load_character(ROOT / "assets" / "cartoon" / "max"))


def clip_of(ch, pose_at, x_at=lambda t: 0.0, dur=1.0, history=True):
    ctx = (lambda t: DrawContext(t, 30, "max", pose_at, seed=1)) if history else None
    return P.Clip("t", ch, pose_at, x_at, dur, 30, ctx_at=ctx)


def test_max_parts_attached_and_far_arm_behind(ch):
    poses = [Pose(turn=t, l_arm=40, r_fore=60, lean=8) for t in (0.0, 0.5, 0.9, -0.9)]
    assert P.parts_attached(ch, poses).ok
    assert P.far_arm_behind(ch.package).ok


def test_joint_gaps_on_a_clean_figure(ch):
    c = clip_of(ch, lambda t: Pose(turn=0.8, l_arm=50, l_fore=70, r_arm=-30))
    assert P.joint_gaps(c, [0.0, 0.5]).ok


def test_foot_sliding_is_caught(ch):
    still = clip_of(ch, lambda t: Pose(turn=0.8), dur=1.0)
    assert P.foot_sliding(still, px_per_unit=1.0).ok
    sliding = clip_of(ch, lambda t: Pose(turn=0.8), x_at=lambda t: 60 * t, dur=1.0)
    r = P.foot_sliding(sliding, px_per_unit=1.0)
    assert not r.ok and r.value > 40


def test_view_flicker_is_caught(ch):
    calm = clip_of(ch, lambda t: Pose(turn=0.0 if t < 0.5 else 0.8))
    assert P.view_changes(calm).ok
    flick = clip_of(ch, lambda t: Pose(turn=0.8 if 0.4 <= t < 0.5 else 0.0), history=False)
    assert not P.view_changes(flick).ok


def test_picture_blips():
    base = [np.full((64, 64, 4), 120, np.uint8) for _ in range(10)]
    assert P.picture_blips(base).ok
    base[5] = np.full((64, 64, 4), 200, np.uint8)
    r = P.picture_blips(base)
    assert not r.ok and "frame 5" in r.detail[0]


def test_determinism_and_budget():
    assert P.determinism(lambda t: np.full((4, 4), int(t * 10), np.uint8), [0.1, 0.2]).ok
    calls = iter(range(100))
    assert not P.determinism(lambda t: np.full((4, 4), next(calls), np.uint8), [0.1, 0.2]).ok
    assert P.frame_budget(lambda t: None, [0.0, 0.1], limit_ms=50).ok


def test_in_frame():
    assert P.in_frame([(100, 100, 900, 1800)], 1080, 1920).ok
    assert not P.in_frame([(10, 100, 900, 1800)], 1080, 1920).ok


def test_alpha_bounds():
    img = np.zeros((10, 10, 4), np.uint8)
    assert P.alpha_bounds(img) is None
    img[2:5, 3:7, 3] = 255
    assert P.alpha_bounds(img) == (3.0, 2.0, 6.0, 4.0)
