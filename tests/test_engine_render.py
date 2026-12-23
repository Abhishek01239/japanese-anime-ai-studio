"""Rendering: parallel batches → H.264/AAC MP4, validated with ffprobe."""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

HAVE_FFMPEG = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None

STORY = {"title": "tiny render", "location": "kitchen",
         "characters": [{"name": "Max", "look": "cap", "home": "left"},
                        {"name": "Zoe", "look": "long hair", "home": "right"}],
         "props": [{"id": "table", "kind": "table", "at": "center"}],
         "beats": [{"seconds": 1.5, "camera": "establish", "caption": "*Tiny* test",
                    "sfx": [{"name": "pop", "at": 0.1}],
                    "actions": [{"who": "Max", "do": "walk", "to": "table"},
                                {"who": "Zoe", "do": "idle"}]},
                   {"seconds": 1.5, "camera": "punch", "focus": "Zoe", "sfx": "vine_boom",
                    "vfx": [{"kind": "exclaim", "who": "Zoe", "at": 0}],
                    "actions": [{"who": "Zoe", "do": "shock", "emotion": "surprised", "say": "Whoa!"}]}]}


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
class RenderTest(unittest.TestCase):
    def test_parallel_render_validates(self):
        from shorts.director import Short
        from shorts.render import render_short
        from shorts.skit import _clean
        from shorts.validate import check
        tmp = Path(tempfile.mkdtemp())
        try:
            s = Short(_clean(STORY), work_dir=tmp / "work", width=270, height=480, fps=10,
                      voices=False, mode="preview", duration_range=None, log=lambda *a: None)
            self.assertEqual(s.frames, 30)
            out = render_short(s, tmp / "tiny.mp4", workers=2, per_batch=8, log=lambda *a: None)
            rep = check(out, 270, 480, 10, frames=s.frames, loudness=True)
            self.assertTrue(rep["ok"], rep["problems"])
            self.assertEqual(rep["video_codec"], "h264")
            self.assertEqual(rep["audio_codec"], "aac")
            self.assertEqual(rep["frames"], 30)
            self.assertLess(rep["atoms"].index("moov"), rep["atoms"].index("mdat"))
            self.assertTrue((tmp / "tiny.json").exists())          # metadata next to the video
            self.assertFalse((tmp / "work/render").exists())       # temp segments cleaned up
            bad = check(out, 1080, 1920, 30, frames=1800, min_seconds=55)
            self.assertFalse(bad["ok"])
            self.assertGreaterEqual(len(bad["problems"]), 3)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_frames_are_deterministic(self):
        import numpy as np
        import skia
        from shorts.director import Short
        from shorts.skit import _clean

        def grab(short, t):
            surf = skia.Surface(270, 480)
            short.frame(surf.getCanvas(), t)
            return surf.makeImageSnapshot().toarray()
        tmp = Path(tempfile.mkdtemp())
        try:
            a = Short(_clean(STORY), work_dir=tmp / "a", width=270, height=480, fps=10,
                      voices=False, mode="preview", log=lambda *x: None)
            b = Short(_clean(STORY), work_dir=tmp / "b", width=270, height=480, fps=10,
                      voices=False, mode="preview", log=lambda *x: None)
            for t in (2.2, 0.5, 1.6):                     # out of order on purpose
                self.assertTrue(np.array_equal(grab(a, t), grab(b, t)), t)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_missing_file_reported(self):
        from shorts.validate import check
        rep = check("/nonexistent/video.mp4")
        self.assertFalse(rep["ok"])


if __name__ == "__main__":
    unittest.main()
