import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from animation import local_animatediff as lad
from config.settings import load_settings
from engine.task_manager import ResumeNeeded
from tests.test_kaggle_backend import FakeCP, scene_jobs, tiny_clip


def fake_kernel(make_ids):
    """Stands in for the AnimateDiff subprocess: writes clips for some shots."""
    def run(self, folder, seconds_left):
        job = json.loads((folder / "job.json").read_text())
        run.job, run.budget = job, seconds_left
        done = [s["id"] for s in job["shots"] if make_ids is None or s["id"] in make_ids]
        for sid in done:
            tiny_clip(self.clips / f"{sid}.mp4")
        (self.dir / "status.json").write_text(json.dumps({"done": done, "failed": {}}))
        return 0
    return run


@unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg required")
class TestLocalAnimateDiff(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.s = load_settings(overrides={"work_dir": self.td.name})
        p = mock.patch.object(lad, "gpu_present", return_value=False)
        p.start()
        self.addCleanup(p.stop)
        q = mock.patch.object(lad, "ensure_torch", lambda log=print: None)
        q.start()
        self.addCleanup(q.stop)

    def tearDown(self):
        self.td.cleanup()

    def make(self, runner):
        shots = lad.LocalShots(self.s, Path(self.td.name), FakeCP(), log=lambda m: None)
        shots.runner = lambda f, b: runner(shots, f, b)
        return shots

    def test_cpu_job_uses_fast_settings_and_all_shots_come_back(self):
        runner = fake_kernel(None)
        clips = self.make(runner).run(scene_jobs(), seconds_left=lambda: 5 * 3600)
        job = runner.job
        self.assertEqual(job["scheduler"], "fast")
        self.assertEqual((job["width"], job["height"]), (512, 288))
        self.assertEqual(job["steps"], 8)
        self.assertEqual(set(clips), {s["id"] for s in job["shots"]})
        self.assertLess(runner.budget, 5 * 3600)

    def test_budget_stop_resumes_and_skips_finished_shots(self):
        first = fake_kernel(set())
        shots = self.make(first)
        job, _ = shots.build_job(scene_jobs())
        all_ids = [s["id"] for s in job["shots"]]
        first = fake_kernel({all_ids[0]})
        with self.assertRaises(ResumeNeeded):
            self.make(first).run(scene_jobs(), seconds_left=lambda: 5 * 3600)
        second = fake_kernel(None)
        clips = self.make(second).run(scene_jobs(), seconds_left=lambda: 5 * 3600)
        self.assertNotIn(all_ids[0], [s["id"] for s in second.job["shots"]])
        self.assertEqual(set(clips), set(all_ids))

    def test_job_carries_every_source_frame(self):
        shots = self.make(fake_kernel(None))
        job, folder = shots.build_job(scene_jobs())
        self.assertEqual(job["mode"], "v2v")
        for shot in job["shots"]:
            frames = sorted((folder / shot["frames"]).glob("*.png"))
            self.assertEqual(len(frames), shot["count"])

    def test_kernel_windows_cover_every_frame(self):
        import importlib.util
        import os
        os.environ.setdefault("JOB_DIR", self.td.name)
        spec = importlib.util.spec_from_file_location("kernel", lad.KERNEL_SOURCE)
        kernel = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(kernel)
        for n in (8, 16, 17, 30, 40, 63):
            wins = kernel.v2v_windows(n)
            covered = set()
            for start, length in wins:
                self.assertLessEqual(length, 16)
                self.assertGreaterEqual(length, 8)
                covered.update(range(start, start + length))
            self.assertEqual(covered, set(range(n)))

    def test_too_little_time_waits_for_next_run(self):
        with self.assertRaises(ResumeNeeded):
            self.make(fake_kernel(None)).run(scene_jobs(), seconds_left=lambda: 900)


if __name__ == "__main__":
    unittest.main()
