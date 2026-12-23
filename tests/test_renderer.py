"""Agent 5: renderer modes, scheduler, frame validation, encoder settings, recovery.

Small frame sizes keep the suite fast; the production configuration is checked
from the settings, and one 1 s production-size slice is encoded and probed."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

HAVE_FFMPEG = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None
QUIET = lambda *a: None  # noqa: E731


def _short(tmp, w=270, h=480, fps=10, name="pizza_heist", mode="preview"):
    from shorts.director import Short
    from shorts.stories import template
    return Short(template(name), work_dir=tmp / "work", width=w, height=h, fps=fps,
                 voices=False, mode=mode, log=QUIET)


class PlanTest(unittest.TestCase):
    def test_modes(self):
        from shorts.render import MODES, encoder_mode
        self.assertEqual(MODES["production"], {"width": 1080, "height": 1920, "fps": 30,
                                               "preset": "medium", "crf": 20})
        self.assertEqual((MODES["preview"]["width"], MODES["preview"]["height"],
                          MODES["preview"]["fps"]), (540, 960, 15))
        self.assertEqual(encoder_mode(1080, 1920, 30), "production")
        self.assertEqual(encoder_mode(540, 960, 15), "preview")
        self.assertEqual(encoder_mode(540, 960, 30), "production")

    def test_production_is_1800_frames_at_60s(self):
        from shorts.director import Short
        from shorts.stories import template
        tmp = Path(tempfile.mkdtemp())
        try:
            for name in ("last_slice", "gift_swap", "pizza_heist"):
                s = Short(template(name), work_dir=tmp / name, width=1080, height=1920, fps=30,
                          voices=False, mode="production", log=QUIET)
                self.assertTrue(55 <= s.duration <= 60, (name, s.duration))
                self.assertEqual(s.frames, round(s.duration * 30))
                self.assertLessEqual(s.frames, 1800)
                p = Short(template(name), work_dir=tmp / (name + "p"), width=540, height=960,
                          fps=15, voices=False, mode="preview", log=QUIET)
                self.assertAlmostEqual(p.duration, s.duration, places=6)   # same timeline
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_batches_cover_every_frame_once(self):
        from shorts.render import MIN_TAIL, RenderError, _batches, check_plan
        for n, w, per, start in ((1800, 4, None, 0), (1800, 3, 37, 0), (7, 8, None, 0),
                                 (899, 4, None, 300), (1, 1, None, 5)):
            b = _batches(n, w, per, start)
            check_plan(b, start, start + n)
            frames = [i for a, c in b for i in range(a, c)]
            self.assertEqual(frames, list(range(start, start + n)))
        for n, per in ((301, 100), (22, 10), (1793, 150)):   # no tail shorter than MIN_TAIL
            b = _batches(n, 4, per)
            check_plan(b, 0, n)
            self.assertGreaterEqual(b[-1][1] - b[-1][0], MIN_TAIL, (n, per, b))
        with self.assertRaises(RenderError):
            check_plan([(0, 10), (12, 20)], 0, 20)          # gap
        with self.assertRaises(RenderError):
            check_plan([(0, 10), (8, 20)], 0, 20)           # overlap
        with self.assertRaises(RenderError):
            check_plan([(0, 10)], 0, 20)                    # short

    def test_workers_follow_cpus_and_memory(self):
        from shorts.render import cpu_count, plan_workers, worker_memory_mb
        self.assertGreaterEqual(cpu_count(), 1)
        self.assertEqual(plan_workers(None, 540, 960, log=QUIET, max_memory_mb=10 ** 6),
                         min(cpu_count(), plan_workers(None, 540, 960, log=QUIET, max_memory_mb=10 ** 6)))
        per = worker_memory_mb(1080, 1920)
        self.assertGreater(per, worker_memory_mb(540, 960))
        self.assertLess(worker_memory_mb(1080, 1920, "frames"), per)
        msgs = []
        self.assertEqual(plan_workers(8, 1080, 1920, max_memory_mb=per * 2 + 1, log=msgs.append), 2)
        self.assertTrue(msgs and "memory" in msgs[0])
        self.assertEqual(plan_workers(8, 1080, 1920, max_memory_mb=10, log=QUIET), 1)
        self.assertEqual(plan_workers(3, 270, 480, max_memory_mb=10 ** 6, log=QUIET), 3)


class FrameValidationTest(unittest.TestCase):
    def test_png_folder_checks(self):
        import skia
        from shorts.render import png_size, validate_frames
        tmp = Path(tempfile.mkdtemp())
        try:
            for i in range(3, 8):
                skia.Surface(40, 30).makeImageSnapshot().save(str(tmp / f"frame_{i:06d}.png"), skia.kPNG)
            self.assertEqual(png_size(tmp / "frame_000003.png"), (40, 30))
            self.assertEqual(validate_frames(tmp, 3, 8, 40, 30), [])
            (tmp / "frame_000005.png").unlink()                              # missing
            (tmp / "frame_000006.png").write_bytes(b"\x89PNG\r\n\x1a\nbroken")  # corrupt
            skia.Surface(41, 30).makeImageSnapshot().save(str(tmp / "frame_000007.png"), skia.kPNG)
            (tmp / "frame_7.png").write_bytes(b"")                             # misnamed
            probs = " | ".join(validate_frames(tmp, 3, 8, 40, 30))
            for word in ("missing", "unexpected", "not a valid PNG", "41x30"):
                self.assertIn(word, probs)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg not installed")
class RenderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _meta(self, out):
        return json.loads(Path(out).with_suffix(".json").read_text())

    def test_preview_slice_validates(self):
        from shorts.render import render_short
        from shorts.validate import check
        s = _short(self.tmp, 270, 480, 15)
        out = render_short(s, self.tmp / "p.mp4", workers=2, start=10, seconds=3, log=QUIET)
        rep = check(out, 270, 480, 15, frames=45)
        self.assertTrue(rep["ok"], rep["problems"])
        self.assertEqual((rep["video_codec"], rep["pix_fmt"], rep["audio_codec"]), ("h264", "yuv420p", "aac"))
        self.assertEqual((rep["sample_rate"], rep["channels"]), (48000, 2))
        self.assertLessEqual(abs(rep["av_drift"]), 1.5 / 15)
        self.assertLess(rep["atoms"].index("moov"), rep["atoms"].index("mdat"))
        self.assertEqual(rep["tags"].get("title"), s.skit["title"])
        m = self._meta(out)["render"]
        self.assertEqual((m["start_frame"], m["end_frame"], m["frames"]), (150, 195, 45))
        self.assertEqual(m["preset"], "veryfast")                       # preview encoder
        for k in ("audio_mix", "frames", "validate_frames", "mux", "validate_mp4", "total"):
            self.assertIn(k, m["seconds"])
        self.assertFalse((self.tmp / "work/render").exists())          # temp cleaned up

    def test_result_does_not_depend_on_workers_or_backend(self):
        """Same frames whatever the worker count or backend: decoded pixels match."""
        from shorts.render import render_short
        s = _short(self.tmp, 180, 320, 10)
        outs = [render_short(s, self.tmp / f"{w}{b}.mp4", workers=w, backend=b, start=20, seconds=2,
                             per_batch=pb, preset="ultrafast", crf=0, log=QUIET)
                for w, b, pb in ((1, "segments", None), (3, "segments", 4), (2, "frames", 7))]

        def frames(p):
            return subprocess.run(["ffmpeg", "-v", "error", "-i", str(p), "-f", "rawvideo",
                                   "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
        ref = frames(outs[0])
        self.assertEqual(len(ref), 180 * 320 * 3 * 20)
        for o in outs[1:]:
            self.assertEqual(frames(o), ref, o.name)

    def test_failed_batches_are_retried(self):
        from shorts.render import render_short
        from shorts.validate import check
        s = _short(self.tmp)
        log = []
        out = render_short(s, self.tmp / "r.mp4", workers=3, per_batch=10, seconds=6,
                           inject={1: ["raise"], 3: ["raise", "raise"]}, log=log.append)
        rep = check(out, 270, 480, 10, frames=60)
        self.assertTrue(rep["ok"], rep["problems"])
        m = self._meta(out)["render"]
        self.assertEqual(m["retries"], 3)
        self.assertEqual(m["pool_rebuilds"], 0)
        self.assertTrue(any("batch 3" in x and "attempt 2" in x for x in log))

    def test_dead_worker_rebuilds_pool(self):
        from shorts.render import render_short
        from shorts.validate import check
        s = _short(self.tmp)
        out = render_short(s, self.tmp / "c.mp4", workers=2, per_batch=10, seconds=4,
                           inject={0: ["crash"]}, log=QUIET)
        self.assertTrue(check(out, 270, 480, 10, frames=40)["ok"])
        m = self._meta(out)["render"]
        self.assertGreaterEqual(m["pool_rebuilds"], 1)

    def test_gives_up_and_cleans_up(self):
        from shorts.render import RenderError, render_short
        s = _short(self.tmp)
        with self.assertRaises(RenderError):
            render_short(s, self.tmp / "x.mp4", workers=2, per_batch=10, seconds=2, retries=1,
                         inject={0: ["raise", "raise"]}, log=QUIET)
        self.assertFalse((self.tmp / "work/render").exists())
        self.assertFalse((self.tmp / "x.mp4").exists())

    def test_production_settings_on_a_full_size_slice(self):
        """1 s at 1080x1920/30: libx264 high, yuv420p, medium/crf 20, 30 frames, AAC 48 kHz."""
        from shorts.render import render_short
        from shorts.validate import check
        s = _short(self.tmp, 1080, 1920, 30, mode="production")
        out = render_short(s, self.tmp / "prod.mp4", start=25, seconds=1, log=QUIET)
        rep = check(out, 1080, 1920, 30, frames=30)
        self.assertTrue(rep["ok"], rep["problems"])
        v = json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                                       "-show_entries", "stream=profile,r_frame_rate,time_base",
                                       "-of", "json", str(out)], capture_output=True, text=True).stdout)
        self.assertEqual(v["streams"][0]["profile"], "High")
        self.assertEqual(v["streams"][0]["r_frame_rate"], "30/1")
        m = self._meta(out)["render"]
        self.assertEqual((m["preset"], m["crf"]), ("medium", 20))
        # timestamps strictly increasing, one frame apart
        pts = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                              "packet=pts_time", "-of", "csv=p=0", str(out)],
                             capture_output=True, text=True).stdout.split()
        times = sorted(float(x) for x in pts)
        self.assertEqual(len(times), 30)
        for a, b in zip(times, times[1:]):
            self.assertAlmostEqual(b - a, 1 / 30, places=3)

    def test_check_catches_bad_files(self):
        from shorts.validate import check
        src = self.tmp / "noaudio.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=270x480:r=10:d=1",
                        "-c:v", "libx264", "-pix_fmt", "yuv444p", str(src)], check=True)
        rep = check(src, 270, 480, 10, frames=10)
        probs = " | ".join(rep["problems"])
        self.assertIn("no audio stream", probs)
        self.assertIn("yuv444p", probs)
        self.assertIn("faststart", probs)
        drift = self.tmp / "drift.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=270x480:r=10:d=1",
                        "-f", "lavfi", "-i", "sine=d=2:sample_rate=48000", "-ac", "2",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                        "-movflags", "+faststart", str(drift)], check=True)
        self.assertTrue(any("differ" in p for p in check(drift, 270, 480, 10)["problems"]))


if __name__ == "__main__":
    unittest.main()
