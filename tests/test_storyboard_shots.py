import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from animation.scene_animator import SceneAnimator, _current_shot
from config.settings import load_settings
from story.screenplay import build_screenplay
from story.story_generator import DemoStoryGenerator
from story.storyboard import build_storyboard, time_shots


def _scene(lines, movements=("idle",)):
    return {"scene_number": 1, "location": "park", "camera": "slow pan right",
            "duration_seconds": 12, "movements": list(movements),
            "characters_present": ["Kaito", "Yuna"],
            "dialogue": [{"speaker": s, "text": "line", "emotion": e} for s, e in lines]}


class TestStoryboardFraming(unittest.TestCase):
    def test_framing_rules(self):
        sc = _scene([("Kaito", "calm"), ("Yuna", "surprised"), ("Narrator", "calm"),
                     ("Kaito", "calm")])
        shots = build_storyboard({"scenes": [sc]})[0]["shots"]
        self.assertEqual([s["framing"] for s in shots],
                         ["wide", "close-up", "wide", "medium"])
        self.assertIsNone(shots[0]["focus"])
        self.assertEqual(shots[1]["focus"], "Yuna")
        self.assertIsNone(shots[2]["focus"])

    def test_no_jump_cut_on_same_subject(self):
        sc = _scene([("Kaito", "calm"), ("Yuna", "calm"), ("Yuna", "calm")])
        shots = build_storyboard({"scenes": [sc]})[0]["shots"]
        self.assertEqual(shots[1]["framing"], "medium")
        self.assertEqual(shots[2]["framing"], "close-up")

    def test_moving_shots_are_medium(self):
        sc = _scene([("Kaito", "calm"), ("Yuna", "excited")], movements=["walk"])
        shots = build_storyboard({"scenes": [sc]})[0]["shots"]
        self.assertEqual(shots[1]["framing"], "medium")

    def test_demo_storyboard_has_cuts(self):
        boards = build_storyboard(build_screenplay(DemoStoryGenerator().generate()))
        for b in boards:
            self.assertGreater(len({s["framing"] for s in b["shots"]}), 1)


class TestShotTiming(unittest.TestCase):
    def test_cuts_follow_dialogue_timeline(self):
        sc = _scene([("Kaito", "calm"), ("Yuna", "calm"), ("Kaito", "calm")])
        shots = build_storyboard({"scenes": [sc]})[0]["shots"]
        timeline = [{"start": 0.0, "end": 2.0}, {"start": 2.25, "end": 6.0},
                    {"start": 6.25, "end": 7.0}]
        timed = time_shots(shots, timeline, 9.0)
        self.assertEqual(timed[0]["start_seconds"], 0.0)
        self.assertAlmostEqual(timed[1]["start_seconds"], 2.13, places=2)
        self.assertAlmostEqual(timed[2]["start_seconds"], 6.13, places=2)
        self.assertEqual(timed[-1]["end_seconds"], 9.0)
        for a, b in zip(timed, timed[1:]):
            self.assertEqual(a["end_seconds"], b["start_seconds"])
        # the input storyboard is not mutated
        self.assertEqual(shots[1]["start_seconds"], 4.0)

    def test_mismatched_timeline_scales_estimates(self):
        sc = _scene([("Kaito", "calm"), ("Yuna", "calm")])
        shots = build_storyboard({"scenes": [sc]})[0]["shots"]
        timed = time_shots(shots, [], 6.0)
        self.assertEqual([s["start_seconds"] for s in timed], [0.0, 3.0])
        self.assertEqual(timed[-1]["end_seconds"], 6.0)

    def test_current_shot_lookup(self):
        shots = [{"start_seconds": 0.0, "end_seconds": 2.0},
                 {"start_seconds": 2.0, "end_seconds": 5.0}]
        self.assertIs(_current_shot(shots, 1.0), shots[0])
        self.assertIs(_current_shot(shots, 2.0), shots[1])
        self.assertIs(_current_shot(shots, 9.0), shots[1])


class TestAnimatorFraming(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        root = Path(self.td.name)
        self.settings = load_settings(overrides={"width": 320, "height": 180, "fps": 12})
        chars = {}
        for name, colour in [("Kaito", (40, 60, 160, 255)), ("Yuna", (230, 120, 170, 255))]:
            d = root / name
            d.mkdir()
            Image.new("RGBA", (64, 128), colour).save(d / "front.png")
            chars[name] = {"profile": {"name": name}, "dir": d}
        layers = {}
        for layer in ("far", "mid", "near"):
            p = root / f"{layer}.png"
            Image.new("RGBA", (320, 180), (90, 150, 220, 255) if layer == "far"
                      else (0, 0, 0, 0)).save(p)
            layers[layer] = str(p)
        self.animator = SceneAnimator(self.settings, chars, {"layers": layers})
        self.scene = _scene([("Kaito", "calm"), ("Yuna", "surprised")])
        self.timeline = [{"speaker": "Kaito", "emotion": "calm", "start": 0.0, "end": 2.0},
                         {"speaker": "Yuna", "emotion": "surprised", "start": 2.2, "end": 4.0}]
        self.shots = time_shots(build_storyboard({"scenes": [self.scene]})[0]["shots"],
                                self.timeline, 4.0)

    def tearDown(self):
        self.td.cleanup()

    def test_close_up_tracks_speaker(self):
        canvas_w, canvas_h = 320 * 1.2, 180 * 1.2
        placements = self.animator._place_characters(self.scene, self.timeline, 3.0, 0.75,
                                                     "idle", canvas_w, canvas_h)
        yuna = next(p for p in placements if p["name"] == "Yuna")
        left, top, vw, vh = self.animator._view_rect(self.scene, self.shots[1], 0.5,
                                                     placements, canvas_w, canvas_h)
        self.assertLess(vw, canvas_w / 2)
        self.assertLess(left, yuna["x"])
        self.assertGreater(left + vw, yuna["x"])
        self.assertAlmostEqual(vw / vh, 320 / 180, places=3)

    def test_cut_changes_the_frame(self):
        wide = self.animator.render_frame(self.scene, self.timeline, 1.0, 4.0, 12, self.shots)
        close = self.animator.render_frame(self.scene, self.timeline, 3.0, 4.0, 36, self.shots)
        self.assertEqual(wide.size, (320, 180))
        self.assertEqual(close.size, (320, 180))
        # Yuna (pink) fills far more of the close-up than of the wide shot
        def pink(img):
            return sum(1 for px in img.getdata() if px[0] > 200 and 90 < px[1] < 150)
        self.assertGreater(pink(close), pink(wide) * 2)


if __name__ == "__main__":
    unittest.main()
