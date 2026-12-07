import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from animation.kaggle_backend import (KaggleShots, _scene_prompt, shot_clip_to_scene_part,
                                      split_shots)
from config.settings import load_settings
from engine.task_manager import ResumeNeeded

PROFILES = {"Ren": {"profile": {"name": "Ren", "gender_presentation": "male",
                                "appearance": {"hair_color": "black", "eye_color": "blue",
                                               "clothing": "black hoodie"}}}}
SCENE = {"scene_number": 1, "characters_present": ["Ren"], "background": "rooftop at sunset",
         "location": "rooftop", "effects": ["petals"]}


def tiny_clip(path: Path, frames: int = 16):
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
                    f"testsrc=size=64x36:rate=8", "-frames:v", str(frames), "-pix_fmt",
                    "yuv420p", str(path)], check=True)


class FakeAnimator:
    def render_frame(self, scene, timeline, t, duration, idx, shots=None):
        from PIL import Image
        return Image.new("RGB", (320, 180), (int(t * 20) % 255, 80, 120))


class FakeCP:
    def __init__(self):
        self.data = {}
        self.saves = 0

    def save(self):
        self.saves += 1


class FakeCLI:
    """Pretends to be Kaggle: the kernel 'runs' the uploaded job instantly."""

    def __init__(self, statuses=("running", "complete"), fail_ids=()):
        self.statuses = list(statuses)
        self.fail_ids = set(fail_ids)
        self.pushed_datasets = 0
        self.pushed_kernels = 0
        self.job = None
        self.kernel_src = ""

    def dataset_status(self, ref):
        return "ready" if self.pushed_datasets else None

    def dataset_push(self, folder, ref, message):
        self.pushed_datasets += 1
        self.job = json.loads((Path(folder) / "job.json").read_text())

    def kernel_push(self, folder):
        self.pushed_kernels += 1
        self.kernel_src = (Path(folder) / "animate_kernel.py").read_text()
        self.meta = json.loads((Path(folder) / "kernel-metadata.json").read_text())

    def kernel_status(self, ref):
        return self.statuses.pop(0) if len(self.statuses) > 1 else self.statuses[0]

    def kernel_output(self, ref, dest):
        (dest / "clips").mkdir(parents=True)
        done = [s["id"] for s in self.job["shots"] if s["id"] not in self.fail_ids]
        for sid in done:
            tiny_clip(dest / "clips" / f"{sid}.mp4")
        (dest / "status.json").write_text(json.dumps({
            "job_id": self.job["job_id"], "done": done,
            "failed": {s: "boom" for s in self.fail_ids}}))


def settings(**extra):
    return load_settings(overrides={"animation_backend": "kaggle", "kaggle_poll_seconds": 0,
                                    "width": 320, "height": 180, "fps": 12,
                                    "kaggle_width": 64, "kaggle_height": 36, **extra})


SHOTS = [{"start_seconds": 0.0, "end_seconds": 7.0, "duration_seconds": 7.0, "speaker": "Ren",
          "focus": "Ren", "emotion": "surprised", "action": "walk", "framing": "close-up"},
         {"start_seconds": 7.0, "end_seconds": 9.0, "duration_seconds": 2.0, "speaker": "Ren",
          "focus": None, "emotion": "happy", "action": "idle", "framing": "wide"}]
TIMELINE = [{"speaker": "Ren", "emotion": "surprised", "start": 0.1, "end": 6.5},
            {"speaker": "Ren", "emotion": "happy", "start": 7.1, "end": 8.8}]


def scene_jobs():
    return [{"scene": SCENE, "timeline": TIMELINE, "duration": 9.0, "shots": SHOTS,
             "sub_shots": split_shots(SHOTS, 1), "profiles": PROFILES,
             "animator": FakeAnimator()}]


@mock.patch.dict(os.environ, {"KAGGLE_USERNAME": "someone", "KAGGLE_KEY": "x"})
class TestKaggleShots(unittest.TestCase):
    def test_long_shots_are_split(self):
        subs = split_shots(SHOTS, 1)
        self.assertEqual([s["id"] for s in subs], ["s1_0_0", "s1_0_1", "s1_1_0"])
        self.assertAlmostEqual(subs[1]["start_seconds"], 3.5)
        self.assertTrue(all(s["duration_seconds"] <= 5.0 for s in subs))

    def test_prompt_describes_the_shot(self):
        p = _scene_prompt(SCENE, SHOTS[0], PROFILES, TIMELINE[0])
        for tag in ("1boy", "solo", "black hair", "close-up", "walking", "surprised",
                    "talking", "rooftop at sunset", "anime screencap"):
            self.assertIn(tag, p)
        self.assertNotIn("Ren", p)  # names can pull in copyrighted characters

    def test_round_trip_and_reuse(self):
        with tempfile.TemporaryDirectory() as td:
            cli, cp = FakeCLI(), FakeCP()
            clips = KaggleShots(settings(), Path(td), cp, log=lambda m: None, cli=cli).run(
                scene_jobs())
            self.assertEqual(sorted(clips), ["s1_0_0", "s1_0_1", "s1_1_0"])
            self.assertEqual(cli.pushed_kernels, 1)
            self.assertIn(f'EXPECTED_JOB_ID = "{cli.job["job_id"]}"', cli.kernel_src)
            self.assertTrue(cli.meta["enable_gpu"] and cli.meta["is_private"])
            self.assertEqual(cli.meta["dataset_sources"], ["someone/anime-studio-job"])
            # everything is local now: a second run uploads nothing
            again = KaggleShots(settings(), Path(td), cp, log=lambda m: None, cli=cli).run(
                scene_jobs())
            self.assertEqual(len(again), 3)
            self.assertEqual(cli.pushed_kernels, 1)

    def test_failed_shots_get_one_retry_round(self):
        with tempfile.TemporaryDirectory() as td:
            cli = FakeCLI(fail_ids={"s1_1_0"})
            clips = KaggleShots(settings(kaggle_max_rounds=2), Path(td), FakeCP(),
                                log=lambda m: None, cli=cli).run(scene_jobs())
            self.assertNotIn("s1_1_0", clips)
            self.assertEqual(cli.pushed_kernels, 2)  # retried once, then gave up
            self.assertEqual(len(cli.job["shots"]), 1)  # retry only sends the missing shot

    def test_budget_resumes_same_kernel_without_repushing(self):
        with tempfile.TemporaryDirectory() as td:
            cli, cp = FakeCLI(statuses=("running",)), FakeCP()
            ks = KaggleShots(settings(), Path(td), cp, log=lambda m: None, cli=cli)
            with self.assertRaises(ResumeNeeded):
                ks.run(scene_jobs(), should_stop=lambda: True)
            self.assertEqual(cp.data["kaggle"]["status"], "pushed")
            cli.statuses = ["complete"]
            clips = KaggleShots(settings(), Path(td), cp, log=lambda m: None, cli=cli).run(
                scene_jobs())
            self.assertEqual(len(clips), 3)
            self.assertEqual(cli.pushed_kernels, 1)

    def test_stale_output_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            cli = FakeCLI()
            real_output = cli.kernel_output

            def stale(ref, dest):
                real_output(ref, dest)
                (dest / "status.json").write_text(json.dumps(
                    {"job_id": "other", "done": [s["id"] for s in cli.job["shots"]]}))
            cli.kernel_output = stale
            clips = KaggleShots(settings(kaggle_max_rounds=1), Path(td), FakeCP(),
                                log=lambda m: None, cli=cli).run(scene_jobs())
            self.assertEqual(clips, {})

    def test_clip_is_fitted_to_its_slot(self):
        with tempfile.TemporaryDirectory() as td:
            clip, out = Path(td) / "c.mp4", Path(td) / "o.mp4"
            tiny_clip(clip, frames=16)  # 2 s at 8 fps
            shot_clip_to_scene_part(clip, 3.0, settings(), out)
            probe = subprocess.run(
                ["ffprobe", "-v", "error", "-show_entries", "stream=width,height,r_frame_rate",
                 "-show_entries", "format=duration", "-of", "json", str(out)],
                capture_output=True, text=True, check=True)
            info = json.loads(probe.stdout)
            self.assertEqual((info["streams"][0]["width"], info["streams"][0]["height"]),
                             (320, 180))
            self.assertEqual(info["streams"][0]["r_frame_rate"], "12/1")
            self.assertAlmostEqual(float(info["format"]["duration"]), 3.0, delta=0.1)


if __name__ == "__main__":
    unittest.main()
