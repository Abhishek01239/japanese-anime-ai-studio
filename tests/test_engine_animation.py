"""Animation primitives: easing, springs, smooth damp, IK, states, squash."""
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from animation import easing as E  # noqa: E402
from animation.rig2d.ik import two_bone  # noqa: E402
from animation.rig2d import states  # noqa: E402

REQUIRED_STATES = ["idle", "breathing", "blinking", "talking", "listening", "thinking", "pointing",
                   "walking", "running", "sneaking", "tiptoeing", "reaching", "grabbing", "holding",
                   "chewing", "laughing", "angry", "shocked", "confused", "sad", "celebrating",
                   "falling", "recovering"]


class EasingTest(unittest.TestCase):
    def test_endpoints(self):
        for name in ("linear", "ease_in_cubic", "ease_out_cubic", "ease_in_out_cubic", "ease_out_back",
                     "ease_in_back", "ease_out_elastic", "ease_out_bounce", "smoothstep"):
            f = getattr(E, name)
            self.assertAlmostEqual(f(0.0), 0.0, places=6, msg=name)
            self.assertAlmostEqual(f(1.0), 1.0, places=6, msg=name)

    def test_clamped_outside_range(self):
        self.assertAlmostEqual(E.ease_in_out_cubic(-3), 0.0)
        self.assertAlmostEqual(E.ease_in_out_cubic(7), 1.0)

    def test_in_out_cubic_monotonic(self):
        vals = [E.ease_in_out_cubic(i / 200) for i in range(201)]
        self.assertTrue(all(b >= a - 1e-12 for a, b in zip(vals, vals[1:])))
        self.assertAlmostEqual(E.ease_in_out_cubic(0.5), 0.5, places=6)

    def test_back_overshoots(self):
        self.assertGreater(max(E.ease_out_back(i / 100) for i in range(101)), 1.0)
        self.assertLess(min(E.ease_in_back(i / 100) for i in range(101)), 0.0)

    def test_bounce_ends_at_one(self):
        self.assertAlmostEqual(E.ease_out_bounce(1.0), 1.0, places=6)
        self.assertTrue(all(0 <= E.ease_out_bounce(i / 100) <= 1.0 + 1e-9 for i in range(101)))

    def test_aliases_and_default(self):
        self.assertIs(E.get("easeInOutCubic"), E.get("ease_in_out_cubic"))
        self.assertIs(E.get(None), E.ease_in_out_cubic)

    def test_cubic_bezier(self):
        lin = E.cubic_bezier(0.25, 0.25, 0.75, 0.75)
        for x in (0.0, 0.2, 0.5, 0.9, 1.0):
            self.assertAlmostEqual(lin(x), x, places=3)
        ease = E.cubic_bezier(0.42, 0.0, 0.58, 1.0)
        self.assertAlmostEqual(ease(0.5), 0.5, places=3)
        self.assertLess(ease(0.2), 0.2)

    def test_spring_settles(self):
        for damping in (8, 26, 60):            # under, around and over damped
            self.assertAlmostEqual(E.spring(0.0, damping=damping), 0.0, places=6)
            self.assertAlmostEqual(E.spring(5.0, damping=damping), 1.0, places=2)
        self.assertGreater(max(E.spring(i / 100, damping=8) for i in range(200)), 1.0)

    def test_spring_impulse_dies(self):
        self.assertEqual(E.spring_impulse(0.0), 0.0)
        self.assertLess(abs(E.spring_impulse(3.0)), 1e-5)

    def _damp(self, dt, seconds=1.0):
        x, v = 0.0, 0.0
        hist = []
        for _ in range(int(round(seconds / dt))):
            x, v = E.smooth_damp(x, 100.0, v, 0.3, dt)
            hist.append(x)
        return x, hist

    def test_smooth_damp_no_overshoot(self):
        for dt in (1 / 15, 1 / 30, 1 / 60, 0.5):
            _, hist = self._damp(dt, 3.0)
            self.assertLessEqual(max(hist), 100.0 + 1e-9)
            self.assertTrue(all(b >= a - 1e-9 for a, b in zip(hist, hist[1:])))

    def test_smooth_damp_frame_rate_independent(self):
        a, _ = self._damp(1 / 15, 0.6)
        b, _ = self._damp(1 / 30, 0.6)
        self.assertLess(abs(a - b), 2.0)       # within 2 % of the travel

    def test_tween(self):
        self.assertAlmostEqual(E.tween(0.0, 1, 2, 10, 20), 10)
        self.assertAlmostEqual(E.tween(5.0, 1, 2, 10, 20), 20)


class IKTest(unittest.TestCase):
    def _check(self, root, target, l1=150, l2=140, bend="down"):
        a1, a2, mid, end = two_bone(root, target, l1, l2, bend)
        self.assertAlmostEqual(math.dist(root, mid), l1, places=4)
        self.assertAlmostEqual(math.dist(mid, end), l2, places=4)
        # the angles agree with the joints (vec convention: (sin a, cos a))
        rad1, rad2 = math.radians(a1), math.radians(a2)
        self.assertAlmostEqual(root[0] + math.sin(rad1) * l1, mid[0], places=4)
        self.assertAlmostEqual(mid[1] + math.cos(rad2) * l2, end[1], places=4)
        return mid, end

    def test_reaches_reachable(self):
        for tgt in ((200, 50), (-120, 180), (0, 280), (60, -60)):
            _, end = self._check((0, 0), tgt)
            self.assertAlmostEqual(end[0], tgt[0], places=3)
            self.assertAlmostEqual(end[1], tgt[1], places=3)

    def test_clamps_unreachable(self):
        _, end = self._check((0, 0), (1000, 0))
        self.assertLessEqual(math.dist((0, 0), end), 290 + 1e-6)
        self.assertGreater(end[0], 280)        # still points at the target
        self.assertAlmostEqual(end[1], 0.0, places=3)

    def test_bend_choice(self):
        mid_d, _ = self._check((0, 0), (200, 0), bend="down")
        mid_u, _ = self._check((0, 0), (200, 0), bend="up")
        self.assertGreater(mid_d[1], mid_u[1])


class StatesTest(unittest.TestCase):
    def test_required_states_exist(self):
        for name in REQUIRED_STATES:
            self.assertIn(name, states.STATES, name)
            st = states.resolve(name)
            self.assertGreater(st.entry, 0)
            self.assertTrue(callable(E.get(st.ease)))

    def test_unknown_resolves_to_default(self):
        st = states.resolve("moonwalk")
        self.assertEqual(st.action, "moonwalk")


class SquashTest(unittest.TestCase):
    def test_squash_bounded_and_rests(self):
        from animation.rig2d.actions import Beat, Performer
        beats = [Beat(0, 1, "run", x_from=0, x_to=400, facing=0.35), Beat(1, 2, "shock"),
                 Beat(2, 4, "fall"), Beat(4, 6, "jump"), Beat(6, 9, "idle")]
        p = Performer("a", beats, seed=1, fps=30)
        vals = [p.squash_at(i / 30) for i in range(9 * 30)]
        self.assertTrue(all(1 - p.squash_max - 1e-9 <= v <= 1 + p.squash_max + 1e-9 for v in vals))
        self.assertLess(min(vals), 0.97)       # there is visible squash
        self.assertAlmostEqual(p.squash_at(8.9), 1.0, places=3)

    def test_pose_for_every_state(self):
        from animation.rig2d.actions import Beat, Performer
        for name in REQUIRED_STATES:
            act = states.action_for(name)
            p = Performer("a", [Beat(0, 2, act, target=(100, 0), hold_at=(140, -137),
                                     mouth_at=(215, -322))], fps=30)
            pose, x = p.pose(1.0)
            self.assertTrue(math.isfinite(x), name)
            self.assertTrue(all(math.isfinite(getattr(pose, f)) for f in ("lean", "l_arm", "r_arm")), name)


if __name__ == "__main__":
    unittest.main()
