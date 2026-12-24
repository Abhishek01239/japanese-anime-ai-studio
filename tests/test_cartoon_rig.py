"""C2: cutout puppet rig: transforms, joints, views, overlap and new actions."""
from __future__ import annotations

import json
import math
import shutil
import sys
from pathlib import Path

import pytest
import skia

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from animation.cartoon import views as V  # noqa: E402
from animation.cartoon.assets import CartoonAssetError, load_character, validate  # noqa: E402
from animation.cartoon.interfaces import BONES, VIEW_EDGES, DrawContext  # noqa: E402
from animation.cartoon.motion import CartoonPerformer, overlap_angles, side_squat  # noqa: E402
from animation.cartoon.puppet import CartoonCharacter  # noqa: E402
from animation.rig2d.actions import Beat, Performer  # noqa: E402
from animation.rig2d.rig import Pose  # noqa: E402

MAX = ROOT / "assets" / "cartoon" / "max"
POSES = [
    Pose(),
    Pose(turn=0.45, r_arm=120, r_fore=40, l_arm=-30, l_fore=60, lean=8),
    Pose(turn=0.8, l_leg=-30, l_shin=40, r_leg=25, r_shin=10, lean=-6, head=10),
    Pose(turn=-0.8, l_arm=70, l_fore=-20, r_arm=10, r_fore=90, lean=12),
    Pose(turn=-0.4, squash=1.1, lift=60, l_arm=160, r_arm=160),
]


@pytest.fixture(scope="module")
def ch():
    return CartoonCharacter(MAX)


def ctx_for(pose_at, t, fps=30, **extras):
    return DrawContext(t, fps, "max", pose_at, extras=extras)


# --------------------------------------------------------------------------- package
def test_max_package_is_valid():
    assert validate(MAX) == []
    pkg = load_character(MAX)
    assert pkg.id == "max"
    art = pkg.art("side", "part", "l_thigh")
    assert art.bounds.width() > 0


def test_broken_package_lists_every_problem(tmp_path):
    bad = tmp_path / "max"
    shutil.copytree(MAX, bad)
    (bad / "views" / "front" / "head.svg").unlink()
    f = bad / "views" / "side" / "torso.svg"
    f.write_text(f.read_text().replace("#ffb427", "#123456", 1))
    m = json.loads((bad / "character.json").read_text())
    m["views"]["front"]["parts"]["neck"]["pivot"] = [9999, 0]
    (bad / "character.json").write_text(json.dumps(m))
    probs = validate(bad)
    assert any("head.svg" in p for p in probs)
    assert any("#123456" in p for p in probs)
    assert any("pivot" in p for p in probs)
    with pytest.raises(CartoonAssetError):
        load_character(bad)


def test_proportions_come_from_the_package(ch):
    p = json.loads((MAX / "character.json").read_text())["proportions"]
    assert (ch.thigh, ch.shin, ch.torso, ch.head_r) == (p["thigh"], p["shin"], p["torso"], p["head_r"])


# --------------------------------------------------------------------------- transforms
@pytest.mark.parametrize("pose", POSES)
def test_every_pivot_lands_on_its_joint(ch, pose):
    j = ch.solve(pose)
    for view in V.VIEWS:
        for flip in (False, True):
            for name, e in ch.package.manifest["views"][view]["parts"].items():
                m = ch.part_matrix(j, e["bone"], e, flip, extra=7.0)
                x, y = m.mapXY(*e["pivot"])
                jx, jy = j[BONES[e["bone"]][0]]
                assert math.dist((x, y), (jx, jy)) < 1e-3, (view, name)


@pytest.mark.parametrize("pose", POSES)
def test_limb_art_follows_its_bone(ch, pose):
    """The art's far end (drawn along +y at bone length) lands on the child joint:
    upper arm -> elbow, forearm -> wrist, thigh -> knee, shin -> ankle."""
    j = ch.solve(pose)
    ends = {"upper_arm": ("elbow", ch.upper_arm), "forearm": ("wrist", ch.forearm),
            "thigh": ("knee", ch.thigh), "shin": ("ankle", ch.shin)}
    for side in "lr":
        for part, (child, length) in ends.items():
            bone = f"{side}_{part}"
            for flip in (False, True):
                m = ch.part_matrix(j, bone, {"pivot": [0, 0]}, flip)
                assert math.dist(m.mapXY(0, length), j[f"{side}_{child}"]) < 1e-3


def test_hierarchy_children_follow_parents(ch):
    """Leaning the torso carries shoulders, arms, hands and head; bone lengths hold."""
    a, b = ch.solve(Pose(turn=0.8)), ch.solve(Pose(turn=0.8, lean=25))
    for k in ("l_shoulder", "l_elbow", "l_wrist", "head"):
        assert math.dist(a[k], b[k]) > 20
    for j in (a, b):
        assert math.dist(j["l_shoulder"], j["l_elbow"]) == pytest.approx(ch.upper_arm)
        assert math.dist(j["l_elbow"], j["l_wrist"]) == pytest.approx(ch.forearm)
    pa = ch.anchor("l_grip", a, Pose(turn=0.8))
    pb = ch.anchor("l_grip", b, Pose(turn=0.8, lean=25))
    assert math.dist(pa, pb) > 20


def test_torso_stretches_with_squash(ch):
    j = ch.solve(Pose(squash=1.1))
    assert ch._stretch(j, "torso") == pytest.approx(1.1, abs=0.02)
    assert ch._stretch(j, "l_thigh") == 1.0


def test_anchors(ch):
    p = Pose(turn=0.8, l_arm=40)
    j = ch.solve(p)
    assert math.dist(ch.anchor("l_grip", j, p), j["l_wrist"]) < 80
    mx, my = ch.anchor("mouth", j, p)
    assert math.dist((mx, my), j["head"]) < ch.head_r * 1.1
    assert mx > j["head"][0]                         # facing right: mouth on the right
    assert ch.anchor("head_top", j, p)[1] < j["head"][1] - ch.head_r
    assert ch.anchor("feet", j, p)[1] == pytest.approx(ch.thigh + ch.shin + 12, abs=2)


# --------------------------------------------------------------------------- views
def test_view_edges_and_mirroring():
    assert V.view_of(0.0) == "front"
    assert V.view_of(0.4) == "three_quarter"
    assert V.view_of(-0.9) == "side"
    assert V.is_mirrored("side", -0.8) and not V.is_mirrored("front", -0.1)
    e = VIEW_EDGES[0]
    # hysteresis: just past the edge, a turn on its way back keeps the turned view
    assert V.view_of(e + 0.01, e + 0.05) == "three_quarter"
    assert V.view_of(e + 0.01, e - 0.05) == "front"


def test_view_weights_are_continuous():
    prev = None
    for i in range(0, 1001):
        t = i / 1000
        ws = dict(V.view_weights(t))
        assert sum(ws.values()) == pytest.approx(1.0)
        vec = [ws.get(v, 0.0) for v in V.VIEWS]
        if prev is not None:
            assert max(abs(a - b) for a, b in zip(vec, prev)) < 0.05
        prev = vec


def _render(ch, pose, ctx=None, size=(500, 700)):
    s = skia.Surface(*size)
    c = s.getCanvas()
    c.clear(skia.ColorTRANSPARENT)
    c.translate(size[0] / 2, size[1] - 40)
    c.scale(0.5, 0.5)
    c.translate(0, -(ch.thigh + ch.shin + 12))
    ch.draw(c, pose, ctx)
    return s.makeImageSnapshot().toarray()[:, :, 3].astype(int)


def test_turn_has_no_visual_jump(ch):
    """Sweep front -> side at 30 fps: no frame changes the silhouette by much more
    than its neighbours (the view switches are dissolved)."""
    turn_at = lambda t: min(0.8, max(0.0, t / 0.6 * 0.8))      # noqa: E731
    pose_at = lambda t: Pose(turn=turn_at(t))                   # noqa: E731
    frames = [_render(ch, pose_at(i / 30), ctx_for(pose_at, i / 30)) for i in range(0, 20)]
    diffs = [abs(a - b).mean() for a, b in zip(frames, frames[1:])]
    assert max(diffs) < 3.0 * (sorted(diffs)[len(diffs) // 2] + 0.5), diffs


def test_held_pose_at_an_edge_shows_one_view(ch):
    e = VIEW_EDGES[0]
    pose_at = lambda t: Pose(turn=e)                              # noqa: E731
    a = _render(ch, Pose(turn=e), ctx_for(pose_at, 1.0))
    assert set(a.flatten().tolist()) <= set(range(256))
    # opaque body: no half-transparent double image in the middle of the torso
    assert a[400, 250] == 255


@pytest.mark.parametrize("turn", [0.0, 0.45, 0.8, -0.45, -0.8])
def test_draws_every_view_without_context(ch, turn):
    a = _render(ch, Pose(turn=turn))
    assert (a > 0).mean() > 0.05


# --------------------------------------------------------------------------- motion
def test_overlap_is_zero_at_rest_and_trails_a_head_turn(ch):
    still = lambda t: Pose(turn=0.8)                              # noqa: E731
    lag = overlap_angles(ch, ctx_for(still, 2.0))
    assert all(abs(v) < 1e-6 for v in lag.values())
    nod = lambda t: Pose(turn=0.8, head=25 if t > 1.9 else 0)    # noqa: E731
    lags = [overlap_angles(ch, ctx_for(nod, 1.9 + k / 30))["hair_back"] for k in range(1, 15)]
    assert max(abs(v) for v in lags) > 3.0      # trails, then swings past (follow-through)
    assert min(lags) < 0 < max(lags)
    assert max(abs(v) for v in lags) <= 14.0
    lag = overlap_angles(ch, ctx_for(nod, 2.0))
    assert lag == overlap_angles(ch, ctx_for(nod, 2.0))          # stateless, deterministic
    assert overlap_angles(ch, None) == {}


def test_hand_drags_behind_a_fast_swing(ch):
    swing = lambda t: Pose(turn=0.8, l_arm=8 + 150 * min(1.0, max(0.0, (t - 1.8) / 0.2)))  # noqa: E731
    assert abs(overlap_angles(ch, ctx_for(swing, 1.95))["l_hand"]) > 2.0


def _perf(action, facing=0.8, **kw):
    beats = [Beat(0.0, 1.0, "idle", facing=facing), Beat(1.0, 3.0, action, facing=facing, **kw)]
    return CartoonPerformer("max", beats, fps=30, scale=0.6, leg=335.0)


def test_sit_lowers_the_hips_onto_a_seat(ch):
    perf = _perf("sit")
    stand = ch.solve(perf.pose(0.5)[0])["pelvis"][1]
    seated = ch.solve(perf.pose(2.8)[0])["pelvis"][1]
    assert seated - stand > 0.4 * ch.thigh


def test_throw_winds_up_then_whips_over(ch):
    perf = _perf("throw")
    j = [ch.solve(perf.pose(1.0 + k / 30)[0]) for k in range(0, 40)]
    ang = [math.degrees(math.atan2(x["l_elbow"][0] - x["l_shoulder"][0],
                                   x["l_elbow"][1] - x["l_shoulder"][1])) for x in j]
    assert min(ang[:14]) < -20                 # anticipation: the arm goes back first
    assert max(abs(a) for a in ang[12:22]) > 100   # then up and over


def test_raise_lifts_the_hand_above_the_head(ch):
    perf = _perf("raise", facing=0.0, side="r")
    j = ch.solve(perf.pose(2.5)[0])
    assert j["r_wrist"][1] < j["head"][1]


def test_existing_actions_are_unchanged():
    beats = [Beat(0.0, 2.0, "walk", x_from=0, x_to=300, facing=0.8),
             Beat(2.0, 3.0, "point", facing=0.8)]
    a = CartoonPerformer("x", beats, fps=30, scale=0.6, leg=335.0)
    b = Performer("x", beats, fps=30, scale=0.6, leg=335.0)
    for t in (0.3, 1.1, 2.5):
        assert a.pose(t)[0] == b.pose(t)[0]


def test_side_squat_sends_both_knees_forward(ch):
    p = Pose(turn=0.8, l_leg=45, r_leg=45, l_shin=130, r_shin=130)
    side_squat(p)
    j = ch.solve(p)
    for s in "lr":
        assert j[f"{s}_knee"][0] > j[f"{s}_hip"][0] + 40
    front = Pose(turn=0.0, l_leg=45, r_leg=45, l_shin=130, r_shin=130)
    side_squat(front)
    assert front.l_leg == 45                    # the front crouch is left alone


def test_grip_shape_when_holding(ch):
    p = Pose(turn=0.8, l_hand="fist")
    assert ch.hand_shape(p, "l", ctx_for(lambda t: p, 1.0, grip={"l"})) == "grip"
    assert ch.hand_shape(Pose(), "l") == "relaxed"
    assert ch.hand_shape(Pose(r_hand="point"), "r") == "point"
