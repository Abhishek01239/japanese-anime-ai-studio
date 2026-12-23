"""Scene and camera engineer's tests: scene graph, layers, spatial layout,
interactive props, camera controller, VFX and the example scene.

Run: python -m pytest -q tests/test_scene_camera.py
"""
from __future__ import annotations

import json
import math
import tempfile
import unittest
from pathlib import Path

import skia

from shorts.camera import CameraKey
from shorts.decor import Decor, LAYOUTS
from shorts.director import Short
from shorts.effects import KINDS, Effects, effect_layer
from shorts.layers import Layer, Stage
from shorts.props import PROP_KINDS, PROP_SPECS, VERBS, Prop, PropWorld
from shorts.scene_graph import SceneGraph, SceneNode, View
from shorts.skit import _clean
from shorts.spatial import audit
from shorts.stories import BY_NAME, template
from shorts.timeline import VfxEvent, compile_story

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = ROOT / "shorts" / "examples" / "pizza_table_scene.json"
_CACHE: dict = {}


def short(name="pizza_heist", fps=10, **kw):
    key = (name, fps, repr(sorted(kw.items())))
    if key not in _CACHE:
        story = json.loads(EXAMPLE.read_text()) if name == "example" else template(name)
        mode = "preview" if name == "example" else "production"
        _CACHE[key] = Short(story, work_dir=tempfile.mkdtemp(), width=270, height=480, fps=fps,
                            voices=False, mode=mode, log=lambda m: None, **kw)
    return _CACHE[key]


def pixel(surf, x, y):
    return surf.makeImageSnapshot().toarray()[y, x]


class SceneGraphTest(unittest.TestCase):
    def test_strict_layer_order_whatever_the_insert_order(self):
        g = SceneGraph()
        for layer in reversed(list(Layer)):
            g.node(layer.name.lower(), layer)
        self.assertEqual(g.order(), [l.name.lower() for l in Layer])

    def test_ties_keep_insertion_order_then_z(self):
        g = SceneGraph()
        g.node("a", Layer.MAIN, z=1)
        g.node("b", Layer.MAIN, z=0)
        g.node("c", Layer.MAIN, z=1)
        self.assertEqual(g.order(), ["b", "a", "c"])
        self.assertEqual(g.order(), g.order())

    def test_transform_and_opacity_are_applied(self):
        surf = skia.Surface(100, 100)
        c = surf.getCanvas()
        c.clear(skia.ColorWHITE)
        g = SceneGraph()
        sq = lambda cv: cv.drawRect(skia.Rect(-5, -5, 5, 5), skia.Paint(Color=skia.ColorBLACK))  # noqa: E731
        g.node("moved", Layer.MAIN, sq, x=70, y=30, space="screen")
        g.node("faded", Layer.MAIN, sq, x=20, y=80, opacity=0.5, space="screen")
        g.render(c)
        self.assertLess(pixel(surf, 70, 30)[0], 10)                  # moved to (70, 30)
        self.assertGreater(pixel(surf, 5, 5)[0], 250)                 # not at the origin
        self.assertTrue(100 < pixel(surf, 20, 80)[0] < 160)           # half transparent

    def test_children_follow_the_parent(self):
        surf = skia.Surface(100, 100)
        surf.getCanvas().clear(skia.ColorWHITE)
        parent = SceneNode("parent", Layer.MAIN, x=50, y=50, space="screen")
        parent.add(SceneNode("child", Layer.MAIN, lambda cv: cv.drawCircle(10, 0, 3, skia.Paint(
            Color=skia.ColorBLACK)), space="screen"))
        g = SceneGraph()
        g.add(parent)
        g.render(surf.getCanvas())
        self.assertLess(pixel(surf, 60, 50)[0], 60)                   # child at parent + (10, 0)
        self.assertGreater(pixel(surf, 10, 0)[0], 200)

    def test_view_round_trip(self):
        v = View(1000, 900, 1.7, 3, -2)
        sx, sy = v.to_screen(1100, 950)
        self.assertEqual(tuple(round(q, 6) for q in v.to_world(sx, sy)), (1100, 950))

    def test_frames_are_built_from_the_graph_in_layer_order(self):
        s = short()
        names = s.draw_order(20.0)
        rank = {n: i for i, n in enumerate(names)}
        self.assertLess(rank["set"], rank["decor:clock"])
        self.assertLess(rank["decor:clock"], rank["prop:table"])
        self.assertLess(rank["prop:table"], rank["prop:box"])
        self.assertLess(rank["prop:box"], min(rank["char:Max"], rank["char:Zoe"]))
        self.assertEqual(names[-1], "vignette")
        g, _ = s.build_graph(20.0)
        self.assertEqual(g.layer_of("decor:clock"), Layer.BG_DECOR)

    def test_dust_is_drawn_behind_characters(self):
        s = short("last_slice")
        dust = next(v for v in s.tl.vfx if v.kind == "dust" and v.who)
        names = s.draw_order(dust.start + 0.1)
        self.assertLess(names.index("vfx:dust"), names.index(f"char:{dust.who}"))


class DecorTest(unittest.TestCase):
    def test_clock_ticks_and_is_deterministic(self):
        d = Decor("kitchen", 2052, 2112, seed=4)
        clock = next(i for i in d.items if i.kind == "clock")

        def draw(t):
            surf = skia.Surface(2052, 1000)
            d.draw(surf.getCanvas(), clock, t)
            return surf.makeImageSnapshot().toarray()
        self.assertTrue((draw(3.5) == draw(3.5)).all())
        self.assertFalse((draw(3.5) == draw(13.5)).all())          # the second hand moved

    def test_every_location_has_a_layout(self):
        from shorts.sets import LOCATION_KEYS
        self.assertTrue({v for _, v in LOCATION_KEYS} <= set(LAYOUTS))


class LayoutTest(unittest.TestCase):
    def stage(self):
        st = Stage(2052, 2112, 1080, 1920, 1800, 300)
        st.obstacles = [("table", 800, 1250)]
        return st

    def test_blocked_and_clear(self):
        st = self.stage()
        self.assertEqual(st.blocked(1026)[0], "table")
        x = st.clear_of_furniture(1000)
        self.assertEqual(st.blocked(x)[1], 0)
        self.assertLess(x, 800)                                        # nearest side

    def test_free_spot_avoids_furniture_and_people(self):
        st = self.stage()
        x = st.free_spot(1026, [600], avoid_furniture=True)
        self.assertEqual(st.blocked(x)[1], 0)
        self.assertGreaterEqual(abs(x - 600), st.min_gap - 1e-6)

    def test_templates_pass_the_layout_audit(self):
        for name in BY_NAME:
            rep = audit(short(name))
            self.assertEqual(rep.problems(), [], name)
            self.assertEqual(rep.summary()["furniture_overlap_frames"], 0, name)
            self.assertGreaterEqual(rep.min_separation, rep.min_gap * 0.9, name)
            self.assertLess(rep.worst_ground, 24, name)

    def test_consistent_scale(self):
        s = short()
        vals = list(s.scale.values())
        self.assertLess(max(vals) / min(vals), 1.06)


class PropTest(unittest.TestCase):
    def world(self):
        return PropWorld([Prop("table", "table", 1000, 1800), Prop("cup", "cup", 1000, 1470),
                          Prop("slice", "pizza_slice", 900, 1470)])

    @staticmethod
    def hand(who, side, t):
        return 1200.0 + 100 * t, 1300.0, 1

    def test_every_kind_has_metadata(self):
        self.assertEqual(set(PROP_SPECS), set(PROP_KINDS))
        m = Prop("c", "cup").meta()
        for k in ("kind", "layer", "z", "holdable", "consumable", "grip", "verbs", "surface"):
            self.assertIn(k, m)
        self.assertFalse(PROP_SPECS["table"].holdable)
        self.assertNotEqual(PROP_SPECS["cup"].grip, (0.0, 0.0))     # held by the handle

    def test_verbs(self):
        w = self.world()
        self.assertIsNone(w.interact("approach", "cup", 0.5, "Max"))
        w.interact("lift", "cup", 1.0, "Max", "r")
        self.assertEqual(w.owner_at("cup", 1.2), "Max")
        self.assertIsNone(w.interact("hold", "cup", 1.5, "Max"))
        w.interact("release", "cup", 2.0, "Max", "r", pos=(1100, 1470))
        self.assertEqual(w.phase("cup", 2.1, ), "flying")
        self.assertEqual(w.phase("cup", 2.5), "resting")
        w.interact("move", "cup", 3.0, pos=(1300, 1470), dur=0.6)
        self.assertEqual(w.phase("cup", 3.3), "moving")
        w.interact("grab", "slice", 4.0, "Zoe", "l")
        w.interact("consume", "slice", 5.0, "Zoe")
        self.assertEqual(w.phase("slice", 5.1), "consumed")
        with self.assertRaises(ValueError):
            w.interact("grab", "table", 1.0, "Max")                  # furniture can't be held
        with self.assertRaises(ValueError):
            w.interact("hold", "cup", 6.0, "Zoe")                    # Zoe doesn't hold it
        with self.assertRaises(ValueError):
            w.interact("juggle", "cup", 1.0, "Max")
        self.assertIn("consume", VERBS)

    def test_moves_are_continuous(self):
        w = self.world()
        w.interact("lift", "cup", 1.0, "Max", "r")
        w.interact("drop", "cup", 3.0, "Max", "r", pos=(1500, 1800))
        w.interact("move", "slice", 0.5, pos=(700, 1470), dur=0.8)
        for pid in ("cup", "slice"):
            prev = None
            for i in range(0, 150):
                st = w.state(pid, i / 30, self.hand)
                if prev is not None:
                    self.assertLess(math.dist((st.x, st.y), prev), 120, (pid, i / 30))
                prev = (st.x, st.y)

    def test_lift_settles_slower_than_grab(self):
        a, b = self.world(), self.world()
        a.interact("grab", "cup", 1.0, "Max")
        b.interact("lift", "cup", 1.0, "Max")
        hx, hy, _ = self.hand("Max", "r", 1.15)
        da = math.dist((a.state("cup", 1.15, self.hand).x, a.state("cup", 1.15, self.hand).y), (hx, hy))
        db = math.dist((b.state("cup", 1.15, self.hand).x, b.state("cup", 1.15, self.hand).y), (hx, hy))
        self.assertLess(da, 1.0)
        self.assertGreater(db, 5.0)

    def test_props_never_jump_in_the_templates(self):
        for name in ("last_slice", "pizza_heist", "example"):
            s = short(name, fps=30)
            for p in s.world:
                prev = None
                for i in range(s.frames):
                    t = i / 30
                    st = s.world.state(p.id, t, s.hand)
                    if prev is not None and st.visible and prev[2]:
                        self.assertLess(math.dist((st.x, st.y), prev[:2]), 160, (name, p.id, t))
                    prev = (st.x, st.y, st.visible)

    def test_eaten_food_is_consumed(self):
        for name in ("pizza_heist", "example"):
            s = short(name)
            phases = {s.world.phase("slice", i / 10) for i in range(int(s.duration * 10))}
            self.assertIn("consumed", phases, name)


class CameraTest(unittest.TestCase):
    def test_keyframes_drive_the_camera(self):
        keys = [CameraKey(10.0, zoom=1.9, focus="Max"), CameraKey(11.5, zoom=1.2, focus="Zoe")]
        s = short("pizza_heist", camera_keys=keys)
        self.assertAlmostEqual(s.camera.at(10.0)[2], 1.9, places=2)
        self.assertAlmostEqual(s.camera.at(11.5)[2], 1.2, places=2)
        mid = s.camera.at(10.75)[2]
        self.assertTrue(1.2 < mid < 1.9)
        hx = s._head("Zoe", 11.5)[0]
        self.assertLess(abs(s.camera.at(11.5)[0] - hx), 60)
        # the key track blends in and out: no jumps around the keys
        zs = [s.camera.at(i / 10)[2] for i in range(90, 125)]
        self.assertLess(max(abs(b - a) for a, b in zip(zs, zs[1:])), 0.2)

    def test_easing_between_keys_is_ease_in_out_cubic(self):
        keys = [CameraKey(20.0, zoom=1.0, cx=1000, cy=1000), CameraKey(22.0, zoom=1.0, cx=1200, cy=1000)]
        s = short("pizza_heist", camera_keys=keys)
        from animation import easing as E
        x0, x1 = s.camera.at(20.0)[0], s.camera.at(22.0)[0]
        xm = s.camera.at(20.5)[0]
        self.assertAlmostEqual((xm - x0) / (x1 - x0), E.ease_in_out_cubic(0.25), places=1)

    def test_micro_shake_only_on_close_shots(self):
        s = short()
        punch = next(x for x in s.tl.shots if x.kind == "punch")
        wide = next(x for x in s.tl.shots if x.kind == "wide" and x.end - x.start > 1.5)
        sh_p = [s.camera.at(punch.start + 0.6 + k / 10)[3:] for k in range(5)]
        self.assertTrue(any(abs(a) > 0.2 for xy in sh_p for a in xy))
        near = [v.t for v in s.tl.sounds]
        t = wide.start + 1.0
        if all(abs(t - n) > 1.5 for n in near):
            self.assertEqual(s.camera.at(t)[3:], (0.0, 0.0))

    def test_keyframe_export(self):
        s = short()
        keys = s.camera.keyframes()
        self.assertEqual(keys[0]["frame"], 0)
        self.assertEqual(len(keys), len({round(x.start * s.fps) for x in s.tl.shots} | {len(s.camera.frames) - 1}))
        self.assertTrue(all({"cx", "cy", "zoom", "shake"} <= set(k) for k in keys))

    def test_punch_and_reaction_zoom_in(self):
        s = short("example")
        punch = next(x for x in s.tl.shots if x.kind == "punch")
        react = next(x for x in s.tl.shots if x.kind == "reaction")
        self.assertGreater(s.camera.at(punch.start + 0.5)[2], 1.8)
        self.assertGreater(s.camera.at(react.start + 1.0)[2], 1.5)

    def test_smooth_transitions_have_no_jumps(self):
        """A smooth move peaks under SMOOTH_SPEED unless it is already at the longest duration."""
        s = short("pizza_heist", fps=30)
        cam = s.camera
        for si, sh in enumerate(s.tl.shots):
            if si == 0 or sh.transition != "smooth" or sh.kind == "punch":
                continue
            dur = cam._dur_cache[si]
            i0 = round(sh.start * 30)
            fr = cam.frames[i0:i0 + round(dur * 30) + 1]
            peak = max(math.hypot(b[0] - a[0], b[1] - a[1]) * b[2] * 30 for a, b in zip(fr, fr[1:]))
            if dur < cam.SMOOTH_MAX - 1e-6:
                self.assertLess(peak, cam.SMOOTH_SPEED * 1.4, sh)      # + the subject walking
            self.assertGreaterEqual(dur, cam.SMOOTH_MIN)


class VfxTest(unittest.TestCase):
    def test_layers(self):
        self.assertEqual(effect_layer(VfxEvent("dust", 0, 1, "Max", "feet")), "behind")
        self.assertEqual(effect_layer(VfxEvent("crumbs", 0, 1, "Max", "mouth")), "front")
        self.assertEqual(effect_layer(VfxEvent("crumbs", 0, 1, "Max", "mouth", layer="behind")), "behind")
        self.assertEqual(effect_layer(VfxEvent("exclaim", 0, 1)), "screen")

    def test_story_fields_reach_the_timeline(self):
        st = {"title": "t", "characters": [{"name": "A"}], "beats": [{"seconds": 2, "actions": [], "vfx": [
            {"kind": "impact", "who": "A", "at": 0.2, "anchor": "body", "scale": 1.5, "rotation": 30,
             "opacity": 0.6, "layer": "behind"}]}]}
        ev = compile_story(_clean(st), 30, mode="preview").vfx[0]
        self.assertEqual((ev.anchor, ev.scale, ev.rotation, ev.opacity, ev.layer),
                         ("body", 1.5, 30.0, 0.6, "behind"))

    def test_every_kind_draws_with_transforms(self):
        fx = Effects(skia.Typeface("DejaVu Sans", skia.FontStyle.Bold()))
        for k in KINDS:
            surf = skia.Surface(400, 400)
            surf.getCanvas().clear(skia.Color(128, 128, 128))
            ev = VfxEvent(k, 0.0, 1.5, "A", scale=1.3, rotation=20, opacity=0.8, seed=3)
            fx.draw(surf.getCanvas(), ev, 0.12 if k == "flash" else 0.4, 200, 260, 60, 1, (400, 400))
            px = surf.makeImageSnapshot().toarray()[..., :3]
            self.assertTrue((px != 128).any(), k)                                     # drew something

    def test_opacity_scales_alpha(self):
        fx = Effects(skia.Typeface("DejaVu Sans"))
        full = fx.envelope(VfxEvent("exclaim", 0, 2), 1.0)[1]
        half = fx.envelope(VfxEvent("exclaim", 0, 2, opacity=0.5), 1.0)[1]
        self.assertAlmostEqual(half, full * 0.5)


class ExampleSceneTest(unittest.TestCase):
    def test_example_has_every_beat_of_the_brief(self):
        s = short("example")
        max_beats = [b.action for b in s.performers["Max"].beats]
        for a in ("reach", "grab", "chew", "shock"):
            self.assertIn(a, max_beats)
        self.assertLess(max_beats.index("reach"), max_beats.index("grab"))
        self.assertLess(max_beats.index("grab"), max_beats.index("chew"))
        kinds = {v.kind for v in s.tl.vfx}
        self.assertTrue({"crumbs", "impact", "anger", "exclaim", "sweat"} <= kinds)
        self.assertEqual({p.kind for p in s.world}, {"table", "pizza_box", "pizza_slice"})
        self.assertEqual(audit(s).problems(), [])

    def test_slice_goes_from_box_to_hand_to_mouth(self):
        s = short("example")
        seq = []
        for i in range(int(s.duration * 10)):
            ph = s.world.phase("slice", i / 10)
            if not seq or seq[-1] != ph:
                seq.append(ph)
        self.assertEqual(seq, ["inside", "resting", "held", "consumed"])
        att = next(e.t for e in s.world.get("slice").events if e.kind == "attach")
        st = s.world.state("slice", att + 0.5, s.hand)
        hx, hy, _ = s.hand("Max", st.side, att + 0.5)
        self.assertLess(math.dist((st.x, st.y), (hx, hy)), 1.0)


if __name__ == "__main__":
    unittest.main()
