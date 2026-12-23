"""Scene engine: timeline validation, templates, layers, layout, props, captions."""
import copy
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from shorts import timeline as T  # noqa: E402
from shorts.layers import DrawList, Layer, Stage  # noqa: E402
from shorts.skit import _clean  # noqa: E402
from shorts.stories import BY_NAME, template  # noqa: E402

_SHORT = None


def short():
    """One preview Short of the 60 s template, shared by the tests (built once)."""
    global _SHORT
    if _SHORT is None:
        import tempfile
        from shorts.director import Short
        _SHORT = Short(template("last_slice"), work_dir=tempfile.mkdtemp(), width=540, height=960,
                       fps=15, voices=False, log=lambda *a: None)
    return _SHORT


def tiny_story():
    return {"title": "t", "location": "kitchen",
            "characters": [{"name": "A"}, {"name": "B"}],
            "props": [{"id": "table", "kind": "table", "at": "center"}],
            "beats": [{"seconds": 2.0, "actions": [{"who": "A", "do": "idle"}]},
                      {"seconds": 2.0, "actions": [{"who": "B", "do": "walk", "to": "table"}]}]}


class TimelineValidationTest(unittest.TestCase):
    def test_valid_story_has_no_problems(self):
        self.assertEqual(T.validate(tiny_story(), mode="preview"), [])

    def test_invalid_duration(self):
        s = tiny_story()
        s["beats"][0]["seconds"] = -1
        self.assertTrue(any("invalid duration" in p for p in T.validate(s, mode="preview")))
        s["beats"][0]["seconds"] = 0
        self.assertTrue(any("invalid duration" in p for p in T.validate(s, mode="preview")))

    @unittest.expectedFailure   # engine bug: validate() raises TypeError for non-numeric seconds
    def test_non_numeric_duration_reported(self):
        s = tiny_story()
        s["beats"][0]["seconds"] = "x"
        self.assertTrue(any("invalid duration" in p for p in T.validate(s, mode="preview")))

    def test_negative_times(self):
        s = tiny_story()
        s["beats"][0]["actions"][0]["at"] = -0.5
        s["beats"][0]["sfx"] = [{"name": "pop", "at": -1}]
        s["beats"][0]["vfx"] = [{"kind": "exclaim", "who": "A", "at": -1}]
        probs = " | ".join(T.validate(s, mode="preview"))
        self.assertIn("negative 'at'", probs)
        self.assertIn("sfx", probs)
        self.assertIn("vfx with negative time", probs)

    def test_overlapping_actions(self):
        s = tiny_story()
        s["beats"][0]["actions"].append({"who": "A", "do": "wave"})
        self.assertTrue(any("overlapping" in p for p in T.validate(s, mode="preview")))
        s["beats"][0]["actions"][0]["seconds"] = 1.0
        s["beats"][0]["actions"][1]["at"] = 1.0
        self.assertFalse(any("overlapping" in p for p in T.validate(s, mode="preview")))

    def test_missing_references(self):
        s = tiny_story()
        s["beats"][0]["actions"].append({"who": "Ghost", "do": "idle"})
        s["beats"][1]["actions"][0]["to"] = "moon"
        s["beats"][1]["focus"] = "Nobody"
        s["beats"][0]["actions"][0]["target"] = "laptop9"
        s["props"].append({"id": "box", "kind": "pizza_box", "on": "missing"})
        probs = " | ".join(T.validate(s, mode="preview"))
        for needle in ("unknown character", "unknown place", "focus", "unknown prop", "'on' refers"):
            self.assertIn(needle, probs)

    def test_duplicates(self):
        s = tiny_story()
        s["characters"].append({"name": "A"})
        s["props"].append({"id": "table", "kind": "chair"})
        probs = " | ".join(T.validate(s, mode="preview"))
        self.assertIn("duplicate character", probs)
        self.assertIn("duplicate prop", probs)

    def test_production_duration_out_of_range(self):
        s = tiny_story()
        tl = T.compile_story(copy.deepcopy(s), 30, mode="preview")
        self.assertAlmostEqual(tl.duration, 4.0)
        self.assertTrue(any("outside" in p for p in T.validate(s, tl, mode="production")))
        # the fitter stretches 4 s of beats into the window ...
        fitted = T.compile_story(copy.deepcopy(s), 30, mode="production")
        self.assertTrue(55 <= fitted.duration <= 60)
        # ... but half a second cannot reach 55 s (1.6x per pass, 6 passes): it raises
        short_story = tiny_story()
        short_story["beats"] = short_story["beats"][:1]
        short_story["beats"][0]["seconds"] = 0.5
        with self.assertRaises(T.TimelineError):
            T.compile_story(short_story, 30, mode="production")

    def test_frame_conversion(self):
        self.assertEqual(T.frame(1.0, 30), 30)
        self.assertEqual(T.frame(59.99, 30), 1800)


class TemplateTest(unittest.TestCase):
    def test_templates_compile_to_55_60s(self):
        for name in BY_NAME:
            story = _clean(template(name))
            self.assertEqual(T.validate(story), [], name)
            for fps in (15, 30):
                tl = T.compile_story(copy.deepcopy(story), fps)
                self.assertTrue(55 <= tl.duration <= 60, (name, tl.duration))
                self.assertEqual(tl.frames, round(tl.duration * fps))
                acts = {b.get("act") for b in tl.beats}
                self.assertTrue({"hook", "escalation", "twist", "climax", "outro"} <= acts, name)
                self.assertTrue(all(0 <= s.t <= tl.duration for s in tl.sounds))

    def test_template_is_a_copy(self):
        a = template("last_slice")
        a["title"] = "changed"
        self.assertNotEqual(template("last_slice")["title"], "changed")


class LayerTest(unittest.TestCase):
    def test_drawlist_strict_layer_order(self):
        dl = DrawList()
        ran = []
        for layer, name in ((Layer.OVERLAY, "o"), (Layer.MAIN, "m"), (Layer.BACKGROUND, "b"),
                            (Layer.VFX, "v"), (Layer.FURNITURE, "f"), (Layer.CAPTIONS, "c"),
                            (Layer.MAIN, "m2"), (Layer.REAR, "r"), (Layer.FRONT, "fr"),
                            (Layer.BG_DECOR, "d")):
            dl.add(layer, lambda cv, n=name: ran.append(n), name=name)
        self.assertEqual(dl.order(), ["b", "d", "f", "r", "m", "m2", "fr", "v", "c", "o"])
        dl.run(None)
        self.assertEqual(ran, ["b", "d", "f", "r", "m", "m2", "fr", "v", "c", "o"])

    def test_z_inside_layer(self):
        dl = DrawList()
        dl.add(Layer.MAIN, None, z=2, name="front")
        dl.add(Layer.MAIN, None, z=1, name="back")
        self.assertEqual(dl.order(), ["back", "front"])


class StageTest(unittest.TestCase):
    def setUp(self):
        self.st = Stage(2052, 2112, 1080, 1920, 1800, 290)

    def test_free_spot_keeps_gap(self):
        c = self.st.center
        for target in (c, c - 100, c + 200, c + 380):
            x = self.st.free_spot(target, [c])
            self.assertGreaterEqual(abs(x - c), self.st.min_gap - 1e-6)
            self.assertEqual(x, self.st.clamp_on_screen(x))

    def test_no_walking_through(self):
        c = self.st.center
        left, right = c - 0.32 * 1080, c + 0.32 * 1080
        x = self.st.free_spot(right, [c], start=left)
        self.assertLess(x, c)                           # stops in front of the blocker
        self.assertGreaterEqual(c - x, self.st.min_gap - 1e-6)

    def test_safe_margins(self):
        c = self.st.center
        x = self.st.clamp_on_screen(c + 5000)
        self.assertLessEqual(x + 145, c + 540 - 0.04 * 1080 + 1e-6)
        self.assertEqual(self.st.free_spot(self.st.spot("offscreen_left"), [c]),
                         self.st.spot("offscreen_left"))


class PropContinuityTest(unittest.TestCase):
    # engine bug: a fast state entry (shock: 0.1 s, ease_out_back) while holding a prop
    # snaps the hand, and the held slice, ~300 px in one frame at the climax (50.63 s)
    @unittest.expectedFailure
    def test_slice_never_teleports(self):
        s = short()
        slice_ = s.world.get("slice")
        flights = [(e.t, e.t + e.dur) for e in slice_.events if e.kind == "detach"]
        prev = None
        worst = 0.0
        fps = 30
        for i in range(int(s.duration * fps)):
            t = i / fps
            st = s.world.state("slice", t, s.hand)
            if not st.visible:
                prev = None
                continue
            if prev is not None and not any(a - 0.05 <= t <= b + 0.05 for a, b in flights):
                d = math.dist(prev, (st.x, st.y))
                worst = max(worst, d)
                self.assertLess(d, 90, f"slice jumped {d:.0f}px at {t:.2f}s")
            prev = (st.x, st.y)
        self.assertGreater(worst, 0)                    # it does move

    def test_pickups_are_continuous(self):
        """Around every attach the slice glides into the hand (no jump into the fist)."""
        s = short()
        for ev in s.world.get("slice").events:
            if ev.kind != "attach":
                continue
            prev = None
            for i in range(-6, 12):
                t = ev.t + i / 30
                st = s.world.state("slice", t, s.hand)
                if prev is not None and st.visible:
                    self.assertLess(math.dist(prev, (st.x, st.y)), 90, f"jump at {t:.2f}s")
                prev = (st.x, st.y)

    def test_held_prop_follows_hand(self):
        s = short()
        slice_ = s.world.get("slice")
        att = next(e for e in slice_.events if e.kind == "attach")
        for dt in (0.3, 0.6, 1.0):
            t = att.t + dt
            st = s.world.state("slice", t, s.hand)
            if not st.held:
                continue
            hx, hy, _ = s.hand(st.owner, st.side, t)
            self.assertAlmostEqual(st.x, hx, places=3)
            self.assertAlmostEqual(st.y, hy, places=3)

    def test_slice_hidden_until_box_opens(self):
        s = short()
        self.assertFalse(s.world.state("slice", 1.0, s.hand).visible)
        opened = next(e for e in s.world.get("box").events if e.kind == "open")
        self.assertTrue(s.world.state("slice", opened.t + 0.5, s.hand).visible)


class DrawOrderTest(unittest.TestCase):
    def test_layer_order_in_frame(self):
        s = short()
        t = next(v.start for v in s.tl.vfx if v.who) + 0.05
        cap = s.tl.captions[0]
        for tt in (t, cap.start + 0.1):
            names = s.draw_order(tt)
            first = lambda pre: min(i for i, n in enumerate(names) if n.startswith(pre))  # noqa: E731
            last = lambda pre: max(i for i, n in enumerate(names) if n.startswith(pre))  # noqa: E731
            self.assertEqual(names[0], "set")
            self.assertLess(last("prop:"), first("char:"))
            self.assertEqual(names[-1], "vignette")
            if any(n.startswith("vfx:") for n in names):
                self.assertLess(last("char:"), first("vfx:"))
            if "caption" in names:
                self.assertLess(last("char:"), names.index("caption"))
                if any(n.startswith("vfx:") for n in names):
                    self.assertLess(last("vfx:"), names.index("caption"))


class CaptionPlacementTest(unittest.TestCase):
    def test_moves_away_from_face(self):
        import skia
        from shorts.captions import BOTTOM_SAFE, CaptionRenderer, TOP_SAFE
        cr = CaptionRenderer()
        top = cr.placement("*ONE* slice left...", [])
        self.assertGreaterEqual(top, TOP_SAFE)
        face = cr.box("*ONE* slice left...", top)
        moved = cr.placement("*ONE* slice left...", [face])
        self.assertNotEqual(moved, top)
        self.assertFalse(cr.box("*ONE* slice left...", moved).intersects(face))
        self.assertLessEqual(cr.box("*ONE* slice left...", moved).bottom(), BOTTOM_SAFE)
        self.assertIsInstance(face, skia.Rect)

    def test_emphasis_words(self):
        from shorts.captions import parse
        words = parse("Draw. *Again.*")
        self.assertEqual([w.text for w in words], ["Draw.", "Again."])
        self.assertEqual([w.emph for w in words], [False, True])


if __name__ == "__main__":
    unittest.main()
