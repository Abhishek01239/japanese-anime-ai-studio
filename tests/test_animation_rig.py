"""Animation engineer's tests: rig constraints, gaits, physics, idle life, determinism.

Run: python -m pytest -q tests/test_animation_rig.py
"""
from __future__ import annotations

import math
import unittest

from animation import easing as E
from animation.rig2d.actions import Beat, Performer
from animation.rig2d.design import Design
from animation.rig2d.ik import interior_angle, min_reach, two_bone
from animation.rig2d.rig import Pose, lerp_pose
from animation.rig2d.states import STATES
from animation.rig2d.stick import StickFigure

SC = 0.97
FIG = StickFigure(Design(name="Test"))
GROUND = FIG.thigh + FIG.shin


def performer(beats, seed=3, fps=30):
    return Performer("Test", beats, seed=seed, fps=fps, scale=SC, leg=GROUND)


def walk(action, dist=1200.0, start=0.5, end=4.5):
    return performer([Beat(0, start, "idle", x_from=0, x_to=0, facing=0.35),
                      Beat(start, end, action, x_from=0, x_to=dist, facing=0.35),
                      Beat(end, end + 1.5, "idle", x_from=dist, x_to=dist, facing=0.35)])


class JointConstraintTest(unittest.TestCase):
    def test_elbow_never_folds_past_limit(self):
        root = (0.0, 0.0)
        for tx, ty in ((0, 5), (3, 2), (10, -10), (-4, 1)):
            a1, a2, mid, end = two_bone(root, (tx, ty), 150, 140, "down", min_angle=12)
            self.assertGreaterEqual(interior_angle(root, mid, end), 12 - 1e-6)
            self.assertAlmostEqual(math.dist(root, mid), 150, places=6)
            self.assertAlmostEqual(math.dist(mid, end), 140, places=6)

    def test_min_reach_matches_law_of_cosines(self):
        self.assertAlmostEqual(min_reach(150, 140, 180), 290, places=6)
        self.assertAlmostEqual(min_reach(150, 140, 0), 10, places=6)

    def test_rig_limbs_keep_length_in_every_state(self):
        for name, st in STATES.items():
            p = performer([Beat(0, 2, st.action, x_from=0, x_to=300 if st.moving else 0,
                                facing=0.35, target=(150, -100), hold_at=(140, -137),
                                mouth_at=(215, -322), side="l")])
            for t in (0.05, 0.5, 1.3):
                j = FIG.solve(p.pose(t)[0])
                for s in "lr":
                    self.assertAlmostEqual(math.dist(j[f"{s}_elbow"], j[f"{s}_wrist"]), FIG.forearm,
                                           places=4, msg=f"{name} forearm")
                    self.assertAlmostEqual(math.dist(j[f"{s}_knee"], j[f"{s}_ankle"]), FIG.shin,
                                           places=4, msg=f"{name} shin")


class GaitTest(unittest.TestCase):
    def stance_slides(self, action):
        p = walk(action)
        slides, cur = [], {"l": None, "r": None}
        for i in range(int(0.7 * 30), int(4.3 * 30)):
            t = i / 30
            pose, x = p.pose(t)
            j = FIG.solve(pose)
            for s in "lr":
                ax, ay = j[f"{s}_ankle"]
                wx = x + SC * ax
                if ay > GROUND - 4:                       # foot on the floor
                    cur[s] = [wx, wx] if cur[s] is None else [cur[s][0], wx]
                elif cur[s] is not None:
                    slides.append(abs(cur[s][1] - cur[s][0]))
                    cur[s] = None
        return slides

    def test_planted_feet_do_not_slide(self):
        for action in ("walk", "run", "sneak", "tiptoe"):
            slides = self.stance_slides(action)
            self.assertGreaterEqual(len(slides), 3, f"{action}: no foot contacts found")
            self.assertLess(max(slides), 4.0, f"{action}: foot slides {max(slides):.1f}px")

    def test_walk_arrives_and_speeds_differ(self):
        for action in ("walk", "run", "sneak"):
            p = walk(action)
            self.assertAlmostEqual(p.x_at(4.5), 1200, delta=1)
            self.assertAlmostEqual(p.x_at(0.5), 0, delta=1)

    def test_torso_leans_into_the_walk(self):
        p = walk("walk")
        j = FIG.solve(p.pose(2.0)[0])
        self.assertGreater(j["neck_base"][0], j["pelvis"][0], "walking right must lean right")


class PhysicsTest(unittest.TestCase):
    def test_landing_squash_is_bounded_and_settles(self):
        p = performer([Beat(0, 1, "idle"), Beat(1, 3, "fall"), Beat(3, 5, "idle")])
        vals = [p.squash_at(i / 30) for i in range(150)]
        self.assertTrue(all(0.84 - 1e-9 <= v <= 1.16 + 1e-9 for v in vals))
        self.assertLess(min(vals[30:60]), 0.97, "fall landing must squash")
        self.assertAlmostEqual(vals[-1], 1.0, places=2)

    def test_anticipation_before_jump(self):
        p = performer([Beat(0, 1, "idle"), Beat(1, 3, "jump"), Beat(3, 4, "idle")])
        self.assertLess(p.squash_at(0.95), 1.0, "a dip before take-off")

    def test_head_follow_through(self):
        p = walk("run")
        accel_head = p.pose(0.62)[0].head            # just started running right
        p_idle = performer([Beat(0, 6, "idle", facing=0.35)])
        self.assertLess(accel_head, p.pose(2.5)[0].head + 0.5)
        self.assertNotEqual(round(accel_head, 3), round(p_idle.pose(0.62)[0].head, 3))

    def test_overshoot_curves(self):
        self.assertGreater(max(E.ease_out_back(i / 50) for i in range(51)), 1.0)
        self.assertGreater(max(E.ease_out_elastic(i / 50) for i in range(51)), 1.0)


class TransitionTest(unittest.TestCase):
    def joints(self, p, t):
        j = FIG.solve(p.pose(t)[0])
        return [j[k] for k in ("l_wrist", "r_wrist", "l_ankle", "r_ankle", "head")]

    def test_state_changes_are_continuous(self):
        names = [n for n, s in STATES.items() if not s.moving]
        for a, b in zip(names, names[1:]):
            sa, sb = STATES[a], STATES[b]
            p = performer([Beat(0, 1.0, sa.action, facing=0.35, target=(150, -100),
                                hold_at=(140, -137), mouth_at=(215, -322), side="l"),
                           Beat(1.0, 2.0, sb.action, facing=0.35, target=(150, -100),
                                hold_at=(140, -137), mouth_at=(215, -322), side="l")])
            worst = max(math.dist(u, v) for i in range(27, 40)
                        for u, v in zip(self.joints(p, i / 30), self.joints(p, (i + 1) / 30)))
            self.assertLess(worst, 260, f"{a} -> {b} jumps {worst:.0f} units in one frame")

    def test_carrying_hand_survives_reactions(self):
        hold = (140, -137)
        p = performer([Beat(0, 1, "hold", facing=0.35, hold_at=hold, side="l"),
                       Beat(1, 2, "shock", facing=0.35, hold_at=hold, side="l"),
                       Beat(2, 3, "angry", facing=0.35, hold_at=hold, side="l")])
        for t in (1.05, 1.5, 2.2, 2.9):
            pose = p.pose(t)[0]
            self.assertEqual(pose.l_reach_w, 1.0)
            self.assertLess(math.dist(pose.l_reach, hold), 15, f"hand left the hold at {t}")

    def test_reach_weights_stay_in_range(self):
        a = Pose(l_reach=(100, 0), l_reach_w=1.0)
        b = Pose()
        p = performer([Beat(0, 1, "reach", target=(150, -50), side="l", facing=0.35),
                       Beat(1, 2, "shock", facing=0.35)])
        for i in range(60):
            w = p.pose(i / 30)[0]
            self.assertTrue(0.0 <= w.l_reach_w <= 1.0 and 0.0 <= w.r_reach_w <= 1.0)
        self.assertEqual(lerp_pose(a, b, 0.5).l_reach, (100, 0))


class IdleLifeTest(unittest.TestCase):
    def test_idle_is_never_frozen(self):
        p = performer([Beat(0, 8, "idle", facing=0.2)])
        prev = None
        still = 0
        for i in range(0, 240):
            pose = p.pose(i / 30)[0]
            sig = (round(pose.breath, 3), round(pose.lean, 3), round(pose.head, 3),
                   round(pose.eye_x, 3), round(pose.blink, 3))
            still = still + 1 if sig == prev else 0
            self.assertLess(still, 3, f"frozen around {i / 30:.2f}s")
            prev = sig

    def test_blinks_close_fully(self):
        p = performer([Beat(0, 10, "idle")])
        self.assertGreaterEqual(max(p.pose(i / 30)[0].blink for i in range(300)), 0.99)

    def test_eyes_glance_around(self):
        p = performer([Beat(0, 10, "idle")])
        xs = {round(p.pose(i / 30)[0].eye_x, 2) for i in range(300)}
        self.assertGreater(len(xs), 5)


class DeterminismTest(unittest.TestCase):
    def test_same_seed_same_frames_any_order(self):
        beats = lambda: [Beat(0, 1, "idle"), Beat(1, 3, "walk", x_from=0, x_to=500, facing=0.35),  # noqa: E731
                         Beat(3, 5, "laugh", x_from=500, x_to=500)]
        a, b = performer(beats()), performer(beats())
        times = [i / 30 for i in range(150)]
        fwd = [a.pose(t)[0].__dict__ for t in times]
        back = [b.pose(t)[0].__dict__ for t in reversed(times)][::-1]
        self.assertEqual(fwd, back)

    def test_frame_rate_independent_poses(self):
        beats = [Beat(0, 1, "idle"), Beat(1, 3, "jump"), Beat(3, 5, "celebrate")]
        p15, p30 = performer(beats, fps=15), performer(list(beats), fps=30)
        for t in (0.4, 1.2, 2.0, 3.6):
            self.assertEqual(p15.pose(t)[0].lift, p30.pose(t)[0].lift)
            self.assertEqual(p15.squash_at(t), p30.squash_at(t))


if __name__ == "__main__":
    unittest.main()
