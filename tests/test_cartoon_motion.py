"""C5: secondary motion, smears, hand acting, acting beats and props."""
from __future__ import annotations

import importlib.util
import math
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from animation.cartoon import acting as AC  # noqa: E402
from animation.cartoon import props_bridge as PB  # noqa: E402
from animation.cartoon import secondary as S2  # noqa: E402
from animation.cartoon import smear as SM  # noqa: E402
from animation.cartoon.assets import CharacterPackage, load_character  # noqa: E402
from animation.cartoon.interfaces import HAND_SHAPES, DrawContext, bone_angle  # noqa: E402
from animation.cartoon.motion import NEW_ACTIONS  # noqa: E402
from animation.cartoon.puppet import CartoonCharacter  # noqa: E402
from animation.rig2d.actions import MOVING, SKIT_ACTIONS, TARGET_ACTIONS, Beat  # noqa: E402
from animation.rig2d.rig import Pose  # noqa: E402

MAX = ROOT / "assets" / "cartoon" / "max"
FPS = 30


@pytest.fixture(scope="module")
def pkg():
    return load_character(MAX)


@pytest.fixture(scope="module")
def ch(pkg):
    return CartoonCharacter(pkg)


def perf(beats, **kw):
    return AC.ActingPerformer("max", beats, fps=FPS, scale=1.0, leg=335.0, seed=1, **kw)


def ctx_of(pose_at, t, **extras):
    return DrawContext(t, FPS, "max", pose_at, seed=1, extras=dict(extras))


def joints_of(ch, pose_at):
    return lambda q: ch.solve(pose_at(q))


def step_head(t):                 # head tilted 20 degrees, snapping upright at t = 1
    return Pose(turn=0.8, head=20.0 if t < 1.0 else 0.0)


# ----------------------------------------------------------------------------- secondary
def test_chains_cover_loose_parts_and_hands(pkg):
    for view in ("front", "three_quarter", "side"):
        chains = S2.chains_for(pkg, view)
        assert {"hair_back", "hair_front", "accessory_cap", "l_hand", "r_hand"} <= set(chains)
        assert all(c.max_angle > 0 and c.freq > 0 and 0 < c.zeta < 1 for c in chains.values())


def test_package_parameters_and_clothing_layers(pkg):
    m = dict(pkg.manifest)
    m["views"] = {v: dict(d, parts=dict(d["parts"])) for v, d in m["views"].items()}
    m["views"]["front"]["parts"]["clothing_hem"] = dict(m["views"]["front"]["parts"]["torso"])
    m["secondary"] = {"hair_back": {"stiffness": (2 * math.pi * 1.5) ** 2, "max_angle": 30.0}}
    fake = CharacterPackage(MAX, m)
    chains = S2.chains_for(fake, "front")
    assert chains["clothing_hem"].bone == "torso"            # cloth swings from its own bone
    assert chains["hair_back"].freq == pytest.approx(1.5)
    assert chains["hair_back"].max_angle == 30.0


def test_springs_trail_overshoot_and_settle_within_one_second(pkg, ch):
    j = joints_of(ch, step_head)
    d_bone = bone_angle(ch.solve(step_head(1.1)), "head") - bone_angle(ch.solve(step_head(0.9)), "head")
    lags = [S2.chain_angles(pkg, "side", ctx_of(step_head, 1.0 + k / FPS), j)["hair_back"]
            for k in range(1, 12)]
    assert lags[0] * d_bone < 0 and abs(lags[0]) > 2.0       # first it trails the move
    assert max(x * d_bone for x in lags) > 0                 # then swings past it
    late = S2.chain_angles(pkg, "side", ctx_of(step_head, 2.0), j)
    assert all(abs(v) < 0.5 for v in late.values())          # settled within 1 s


def test_springs_are_stateless(pkg, ch):
    def nod(t):
        return Pose(turn=0.8, head=18 * math.sin(t * 7.0), lean=6 * math.sin(t * 3.0))
    j = joints_of(ch, nod)
    times = [0.7 + k / FPS for k in range(12)]
    fwd = [S2.chain_angles(pkg, "side", ctx_of(nod, t), j) for t in times]
    back = [S2.chain_angles(pkg, "side", ctx_of(nod, t), j) for t in reversed(times)][::-1]
    assert fwd == back
    assert max(abs(f["hair_back"]) for f in fwd) > 1.0


def test_springs_are_clamped(pkg, ch):
    def violent(t):
        return Pose(turn=0.8, head=60 * math.sin(t * 30.0), lean=20 * math.sin(t * 17.0),
                    lift=80 * abs(math.sin(t * 9.0)), l_arm=120 * math.sin(t * 25))
    j = joints_of(ch, violent)
    for view in ("front", "side"):
        chains = S2.chains_for(pkg, view)
        for k in range(20):
            out = S2.chain_angles(pkg, view, ctx_of(violent, 0.6 + k / FPS), j)
            for part, v in out.items():
                assert abs(v) <= chains[part].max_angle + 1e-9


def test_stage_motion_swings_the_hair(pkg, ch):
    """Stopping a run (the stage x decelerates) throws the hair forward."""
    def still(t):
        return Pose(turn=0.8)

    def x_at(t):                      # runs right, stops dead at t = 1
        return 900.0 * min(t, 1.0)
    j = joints_of(ch, still)
    lag = S2.chain_angles(pkg, "side", ctx_of(still, 1.1, x_at=x_at), j)
    assert abs(lag["hair_back"]) > 1.0
    assert S2.chain_angles(pkg, "side", ctx_of(still, 1.1), j)["hair_back"] == pytest.approx(0.0, abs=1e-6)


def test_no_history_no_motion(pkg, ch):
    assert S2.chain_angles(pkg, "front", None, None) == {}
    assert SM.smear_for(pkg, None, None) == {}
    assert ch.motion_state(Pose(), None) == ({}, {})


# ----------------------------------------------------------------------------- smears
def run_lengths(flags):
    runs, n = [], 0
    for f in flags:
        n = n + 1 if f else 0
        runs.append(n)
    return max(runs or [0])


def test_no_smear_on_slow_motion(pkg, ch):
    p = perf([Beat(0, 3, "idle", facing=0.8), Beat(3, 5, "walk", x_from=0, x_to=300, facing=0.8)])
    pose_at = lambda q: p.pose(max(0.0, q))[0]  # noqa: E731
    j = joints_of(ch, pose_at)
    for k in range(0, 150, 3):
        assert SM.smear_for(pkg, ctx_of(pose_at, k / FPS), j) == {}


def test_fast_moves_smear_briefly(pkg, ch):
    p = perf([Beat(0, 0.6, "idle", facing=0.8), Beat(0.6, 2.4, "throw", facing=0.8),
              Beat(2.4, 3.4, "take", "surprised", facing=0.8)])
    pose_at = lambda q: p.pose(max(0.0, q))[0]  # noqa: E731
    j = joints_of(ch, pose_at)
    cfg = SM.config(pkg)
    flags = {g: [] for g in SM.GROUPS}
    for k in range(int(3.4 * FPS)):
        out = SM.smear_for(pkg, ctx_of(pose_at, k / FPS), j)
        for part, (st, ang) in out.items():
            assert 1.0 <= st <= cfg["max_stretch"]
            assert -180.0 <= ang <= 180.0
        for g, (_, parts, _, _) in SM.GROUPS.items():
            flags[g].append(parts[0] in out)
    assert any(any(f) for f in flags.values())               # the throw and the take smear
    assert all(run_lengths(f) <= SM.MAX_RUN for f in flags.values())


def test_smears_can_be_disabled(pkg, ch):
    m = dict(pkg.manifest)
    m["smear"] = dict(m.get("smear", {}), enabled=False)
    off = CharacterPackage(MAX, m)
    p = perf([Beat(0, 0.6, "idle", facing=0.8), Beat(0.6, 2.4, "throw", facing=0.8)])
    pose_at = lambda q: p.pose(max(0.0, q))[0]  # noqa: E731
    j = joints_of(ch, pose_at)
    assert all(SM.smear_for(off, ctx_of(pose_at, k / FPS), j) == {} for k in range(20, 50))


def test_smear_matrix_stretches_along_the_motion():
    m = SM.matrix((100.0, 50.0), 1.5, 90.0)                  # moving screen right
    assert m.mapXY(110, 50) == pytest.approx((115.0, 50.0))
    x, y = m.mapXY(100, 60)
    assert x == pytest.approx(100.0) and y == pytest.approx(50 + 10 * 1.5 ** -0.35)
    assert SM.matrix((0, 0), 1.0, 0.0).isIdentity()


# ----------------------------------------------------------------------------- hands
ALL_ACTIONS = sorted(set(MOVING) | set(TARGET_ACTIONS) | set(SKIT_ACTIONS) | set(NEW_ACTIONS)
                     | set(AC.ACTING_ACTIONS)
                     | {"idle", "wave", "point", "jump", "bow", "nod", "shake_head", "think", "laugh",
                        "cry", "clutch", "fight", "cheer", "shrug", "dance", "work", "sigh", "gasp",
                        "tremble", "angry", "bounce", "crouch", "look", "listen", "reach", "grab"})


@pytest.mark.parametrize("action", ALL_ACTIONS)
def test_every_action_gets_valid_hands(action):
    b = Beat(1, 3, action, "happy", x_from=0, x_to=200 if action in MOVING or action == "carry" else 0,
             facing=0.8, side="l", target=(150, 120), hold_at=(90, 30), mouth_at=(60, -300))
    p = perf([Beat(0, 1, "idle", facing=0.8), b])
    for t in (1.2, 2.0, 2.9):
        pose = p.pose(t)[0]
        shapes = AC.hand_shapes(pose, None)
        assert all(s in HAND_SHAPES for s in shapes), (action, shapes)
        assert all(math.isfinite(v) for v in (pose.lean, pose.head, pose.l_fore, pose.r_fore))


def test_hand_rules():
    assert AC.hand_shapes(Pose(), None) == ("relaxed", "relaxed")              # at rest
    assert AC.hand_shapes(Pose(l_hand="point", l_arm=-80), None)[0] == "point"
    assert AC.hand_shapes(Pose(emotion="angry"), None) == ("fist", "fist")     # clenched
    grip = ctx_of(lambda q: Pose(), 0.0, grip=("r",))
    assert AC.hand_shapes(Pose(), grip) == ("relaxed", "grip")                  # holding a prop
    wave = perf([Beat(0, 1, "idle", facing=0.8), Beat(1, 3, "wave", facing=0.8)])
    assert "wave" in AC.hand_shapes(wave.pose(2.0)[0], None)
    cel = perf([Beat(0, 1, "idle", facing=0.8), Beat(1, 3, "celebrate", "happy", facing=0.8)])
    assert "thumbs_up" in AC.hand_shapes(cel.pose(2.0)[0], None)
    held = perf([Beat(0, 3, "idle", facing=0.8)], grips=lambda t: {"l"} if t > 1 else set())
    assert AC.hand_shapes(held.pose(0.5)[0], None)[0] != "grip"
    assert AC.hand_shapes(held.pose(2.0)[0], None)[0] == "grip"


# ----------------------------------------------------------------------------- acting
def head_world(p, t):
    q = p.pose(t)[0]
    return q.lean + q.head


def test_notice_is_a_double_take_with_anticipation_and_overshoot():
    b = Beat(1, 2.2, "notice", "curious", facing=0.8)
    p = perf([Beat(0, 1, "idle", facing=0.8), b, Beat(2.2, 3.5, "idle", "curious", facing=0.8)],
             secondary=False)
    u = lambda k: 1 + k  # noqa: E731
    start = head_world(p, u(0.30))
    dip = min(head_world(p, u(x / 100)) for x in range(36, 50))
    peak = max(head_world(p, u(x / 100)) for x in range(50, 80))
    end = head_world(p, u(1.15))
    assert dip < start - 1.0                    # anticipation: away first
    assert peak > end + 1.0                     # overshoot, then settles back
    assert p.pose(u(0.4))[0].blink == 1.0       # blinks before the snap
    assert p.pose(u(0.6))[0].emotion == "surprised"


def test_pause_holds_the_previous_pose_alive():
    beats = [Beat(0, 1, "idle", facing=0.8), Beat(1, 2, "notice", "curious", facing=0.8),
             Beat(2, 2.8, "pause", "curious", facing=0.8)]
    p = perf(beats, secondary=False)
    before = p.pose(1.999)[0]
    for t in (2.2, 2.5, 2.79):
        q = p.pose(t)[0]
        assert abs(q.head - before.head) < 3.0 and abs(q.lean - before.lean) < 2.0
        assert q.blink == 0.0
    assert p.pose(2.2)[0].head != p.pose(2.7)[0].head   # a moving hold, not frozen


def test_take_has_anticipation_pop_and_settle():
    p = perf([Beat(0, 1, "idle", facing=0.8), Beat(1, 2.6, "take", "surprised", facing=0.8)],
             secondary=False)
    squash = [p.pose(1 + x / 100)[0].squash for x in range(0, 160, 2)]
    lift = [p.pose(1 + x / 100)[0].lift for x in range(0, 160, 2)]
    i_low = squash.index(min(squash))
    i_high = lift.index(max(lift))
    assert min(squash) < 0.96 and i_low < i_high                 # crouch, then pop
    assert max(lift) > 20
    assert p.pose(1.5)[0].emotion == "surprised" and p.pose(1.5)[0].mouth > 0.4
    assert p.pose(2.6)[0].lift < 2                               # settled


def test_pose_springs_add_overlap_and_are_deterministic():
    beats = [Beat(0, 1, "idle", facing=0.8), Beat(1, 2.5, "take", "surprised", facing=0.8)]
    on, off = perf(beats), perf(beats, secondary=False)
    diff = max(abs(head_world(on, t) - head_world(off, t)) for t in (1.2, 1.3, 1.4, 1.5))
    assert diff > 0.5                                            # the head overlaps
    a = [on.pose(t)[0] for t in (1.4, 1.2, 1.3)]
    b = [perf(beats).pose(t)[0] for t in (1.4, 1.2, 1.3)]
    assert [x.__dict__ for x in a] == [x.__dict__ for x in b]   # same t, same pose


def test_pickup_reaches_grips_and_lifts(ch):
    b = Beat(1, 3, "pickup", "curious", facing=0.8, side="l", target=(190, 205), hold_at=(90, 10))
    t_att = AC.ActingPerformer.attach_time(b)
    p = perf([Beat(0, 1, "idle", facing=0.8), b], grips=lambda t: {"l"} if t >= t_att else set())
    j = ch.solve(p.pose(t_att)[0])
    assert math.dist(j["l_wrist"], b.target) < 40                # got there (squatting)
    assert j["pelvis"][1] > 80                                   # by squatting
    assert p.pose(t_att - 0.05)[0].l_hand == "open"
    assert p.pose(t_att + 0.05)[0].l_hand == "grip"
    end = ch.solve(p.pose(3.0)[0])
    assert math.dist(end["l_wrist"], b.hold_at) < 35             # lifted to hold_at


def test_pickup_with_a_rig_keeps_the_feet_planted(ch):
    """C7 Q2: the squat bends the knees over planted feet (no skating on the lift)."""
    b = Beat(1, 3, "pickup", "curious", facing=0.8, side="l", target=(190, 205), hold_at=(90, 10))
    p = perf([Beat(0, 1, "idle", facing=0.8), b, Beat(3, 4, "idle", facing=0.8)], rig=ch)
    feet = []
    for k in range(int(1.35 * FPS), int(2.58 * FPS)):       # the squat, grip and lift
        j = ch.solve(p.pose(k / FPS)[0])
        feet.append((j["l_ankle"][0], j["r_ankle"][0]))
    for side in (0, 1):
        xs = [f[side] for f in feet]
        assert max(xs) - min(xs) < 6.0                            # units: under 6 px at 1080x1920
    # the settle step: a foot that moves is off the floor; it ends on the idle stance
    prev = None
    for k in range(int(2.58 * FPS), int(3.0 * FPS)):
        j = ch.solve(p.pose(k / FPS)[0])
        cur = {s: j[f"{s}_ankle"] for s in "lr"}
        if prev:
            for s in "lr":
                if abs(cur[s][0] - prev[s][0]) > 3.0:
                    assert cur[s][1] < 335 - 3 or prev[s][1] < 335 - 3, (k, s)
        prev = cur
    idle = ch.solve(Pose(turn=0.8))
    end = ch.solve(p.pose(2.999)[0])
    assert abs(end["l_ankle"][0] - idle["l_ankle"][0]) < 2 and abs(end["r_ankle"][0] - idle["r_ankle"][0]) < 2
    j = ch.solve(p.pose(1 + 0.64 * 2)[0])
    assert j["pelvis"][1] > 80                                    # still a real squat
    assert math.dist(j["l_wrist"], b.target) < 45


# ----------------------------------------------------------------------------- props
def moving_hand(who, side, t):
    return 100 + 80 * math.sin(t * 2.0), -50 + 30 * math.cos(t * 3.0), 1


def test_prop_never_jumps_and_sticks_to_the_hand():
    hx, hy, _ = moving_hand("max", "l", 1.0)          # the hand closes on the cookie at t = 1
    tr = PB.PropTrack("cookie", hx + 4, hy + 48 - 3, [PB.PropEvent(1.0, "pickup", "max", "l"),
                                           PB.PropEvent(2.5, "drop", "max", "l")], moving_hand,
                        floor=347.0)
    prev = None
    for k in range(0, 4 * 120):
        t = k / 120
        st = tr.state(t)
        if prev is not None:
            assert math.dist((st.x, st.y), prev) < 25            # no frame-to-frame jump
        prev = (st.x, st.y)
    for t in (1.3, 1.8, 2.4):                                    # settled: exactly in the hand
        st = tr.state(t)
        assert st.held and math.dist((st.x, st.y), moving_hand("", "", t)[:2]) < 1e-6
    rest = tr.state(4.0)
    assert not rest.held and rest.phase == "rest"
    assert rest.y == pytest.approx(347.0 + tr.grip[1])           # fell to the floor
    assert tr.holder(2.0) == ("max", "l") and tr.holder(3.0) is None
    assert tr.grips("max")(2.0) == {"l"} and tr.grips("max")(0.5) == set()


def test_throw_lands_in_the_catching_hand():
    def hands(who, side, t):
        return (0.0, -40.0, 1) if who == "a" else (600.0, -60.0 + 10 * t, -1)
    tr = PB.PropTrack("cookie", 0, 347, [PB.PropEvent(0.5, "pickup", "a", "r"),
                                         PB.PropEvent(1.5, "throw", "a", "r", dur=0.8, spin=360),
                                         PB.PropEvent(2.3, "catch", "b", "l")], hands)
    mid = tr.state(1.9)
    assert mid.phase == "flying" and mid.y < -40                 # an arc, up and over
    before, after = tr.state(2.3 - 1e-4), tr.state(2.3 + 1e-4)
    assert math.dist((before.x, before.y), (after.x, after.y)) < 1.0
    assert math.dist((after.x, after.y), hands("b", "l", 2.3)[:2]) < 1.0
    assert tr.state(3.0).held and tr.holder(3.0) == ("b", "l")


def test_place_and_unknown_verbs():
    tr = PB.PropTrack("cup", 0, 347, [PB.PropEvent(0.5, "pickup", "a", "r"),
                                      PB.PropEvent(1.5, "place", "a", "r", to=(200, 300), dur=0.4)],
                      lambda w, s, t: (50.0, 0.0, 1))
    st = tr.state(3.0)
    assert (st.x, st.y) == pytest.approx((200 + tr.grip[0], 300 + tr.grip[1]))
    with pytest.raises(ValueError):
        PB.PropTrack("cup", 0, 0, [PB.PropEvent(1, "juggle")], lambda w, s, t: (0, 0, 1))


def test_grip_point_is_where_the_hand_is_drawn(ch):
    """The grip follows the drawn hand: shape, view and follow-through included."""
    b = [Beat(0, 1, "idle", facing=0.8), Beat(1, 2.2, "throw", facing=0.8)]
    p = perf(b)
    pose_at = lambda q: p.pose(max(0.0, q))[0]  # noqa: E731
    t = 1.6
    pose = pose_at(t)
    ctx = ctx_of(pose_at, t)
    j = ch.solve(pose)
    gp = PB.grip_point(ch, j, "l", pose, ctx)
    lag, smears = ch.motion_state(pose, ctx)
    assert abs(lag.get("l_hand", 0.0)) > 0.1                     # the hand trails here
    still = PB.grip_point(ch, j, "l", pose, None)
    assert still == pytest.approx(tuple(ch.anchor("l_grip", j, pose, None)))
    if "l_hand" not in smears:
        assert math.dist(gp, still) > 0.05                        # the lag moves the grip


def test_follow_through_turns_the_part_the_same_way_flipped_or_not(ch):
    """part_matrix's extra is in rig degrees whether the art is flipped or not."""
    j = ch.solve(Pose(turn=0.8))
    e = {"pivot": [0, 0]}
    base = bone_angle(j, "l_hand")
    for flip in (False, True):
        m = ch.part_matrix(j, "l_hand", e, flip, 10.0)
        (px, py), (qx, qy) = m.mapXY(0, 0), m.mapXY(0, 50)
        assert math.degrees(math.atan2(qx - px, qy - py)) == pytest.approx(base + 10.0, abs=1e-4)


# ----------------------------------------------------------------------------- the scene
@pytest.fixture(scope="module")
def scene():
    spec = importlib.util.spec_from_file_location("acting_preview", ROOT / "scripts" / "cartoon" / "acting_preview.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_first_deliverable_scene(scene):
    sc = scene.Scene(True)
    assert [b.action for b in sc.beats] == ["walk", "notice", "pause", "react", "tiptoe", "pickup",
                                            "inspect", "take"]
    assert sc.beats[-1].end == scene.DUR == 10.0
    err = scene.contact_error(sc)
    assert err["held_offset_max_units"] < 0.5                    # the box sits in the fingers
    hits = scene.smear_frames(sc)
    frames = [i for i, _ in hits]
    assert frames, "the take and the fast moves smear"
    runs, n, last = [], 0, None
    for i in frames:
        n = n + 1 if last == i - 1 else 1
        runs.append(n)
        last = i
    assert max(runs) <= SM.MAX_RUN
    assert len(frames) < 0.1 * scene.DUR * scene.FPS             # brief: under 10% of frames


def test_scene_sounds_follow_the_animation(scene):
    sc = scene.Scene(True)
    cues = scene.sound_cues(sc)
    assert [t for _, t, _ in cues] == sorted(t for _, t, _ in cues)
    assert all(0 <= t < scene.DUR for _, t, _ in cues)
    names = {n for n, _, _ in cues}
    assert {"step", "step_sneak", "click", "boing", "vine_boom"} <= names
    assert any(abs(t - sc.t_attach) < 1e-6 for n, t, _ in cues if n == "click")   # on the grip
    for n, t, _ in cues:                                          # a step sounds on a planted foot
        if n == "step":
            a = ch_ankles(sc, t)
            b = ch_ankles(sc, t + 2 / scene.FPS)
            assert min(abs(a[0] - b[0]), abs(a[1] - b[1])) < 8.0


def ch_ankles(sc, t):
    j = sc.ch.solve(sc.pose(t))
    x = sc.x_at(t)
    return x + j["l_ankle"][0], x + j["r_ankle"][0]
