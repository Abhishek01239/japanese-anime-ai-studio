import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from engine.checkpoint_manager import CheckpointManager
from engine.task_manager import TaskManager, task_key


class TestCheckpoint(unittest.TestCase):
    def test_task_skip_and_duplicate_prevention(self):
        with tempfile.TemporaryDirectory() as td:
            cp = CheckpointManager(td, "ep-test")
            tm = TaskManager(cp, max_retries=2, backoff_base=0.01)
            out = Path(td) / "out.txt"
            calls = []

            def make():
                calls.append(1)
                out.write_text("done")
                return "ok"

            tid = task_key("demo", "x")
            tm.run(tid, make, outputs=[str(out)])
            _, skipped = tm.run(tid, make, outputs=[str(out)])
            self.assertTrue(skipped)
            self.assertEqual(len(calls), 1)

    def test_corrupt_output_reruns(self):
        with tempfile.TemporaryDirectory() as td:
            cp = CheckpointManager(td, "ep-test")
            tm = TaskManager(cp, max_retries=2, backoff_base=0.01)
            out = Path(td) / "out.txt"
            calls = []

            def make():
                calls.append(1)
                out.write_text("done")

            tid = task_key("demo", "y")
            tm.run(tid, make, outputs=[str(out)])
            out.write_text("corrupted")
            _, skipped = tm.run(tid, make, outputs=[str(out)])
            self.assertFalse(skipped)
            self.assertEqual(len(calls), 2)

    def test_checkpoint_persists(self):
        with tempfile.TemporaryDirectory() as td:
            cp = CheckpointManager(td, "ep-test")
            cp.set_stage("animation")
            cp.mark_scene(1, True)
            cp2 = CheckpointManager(td, "ep-test")
            self.assertEqual(cp2.data["stage"], "animation")
            self.assertEqual(cp2.data["scenes_completed"], [1])

    def test_retry_then_success(self):
        with tempfile.TemporaryDirectory() as td:
            cp = CheckpointManager(td, "ep-test")
            tm = TaskManager(cp, max_retries=3, backoff_base=0.01)
            attempts = []

            def flaky():
                attempts.append(1)
                if len(attempts) < 2:
                    raise ValueError("boom")
                return "ok"

            result, _ = tm.run(task_key("demo", "z"), flaky)
            self.assertEqual(result, "ok")


if __name__ == "__main__":
    unittest.main()
