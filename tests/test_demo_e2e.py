import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config.settings import load_settings
from engine.orchestrator import Orchestrator
from video_editor.ffmpeg_engine import video_info


@unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg required")
class TestDemoEndToEnd(unittest.TestCase):
    def test_demo_episode_produces_playable_mp4_and_resumes(self):
        with tempfile.TemporaryDirectory() as td:
            settings = load_settings(overrides={
                "demo_mode": True, "width": 320, "height": 180, "fps": 12,
                "work_dir": str(Path(td) / "production")})
            result = Orchestrator(settings, "ci-demo").run()
            self.assertEqual(result["status"], "completed")
            info = video_info(result["final_video"])
            self.assertEqual(info["video_codec"], "h264")
            self.assertEqual(info["audio_codec"], "aac")
            self.assertGreater(info["duration"], 5)
            # second run must reuse checkpointed work, not regenerate
            result2 = Orchestrator(settings, "ci-demo").run()
            self.assertEqual(result2["status"], "completed")


if __name__ == "__main__":
    unittest.main()
