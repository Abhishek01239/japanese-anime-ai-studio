import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config.settings import load_settings
from engine import main as cli
from scripts import chain_resume
from scripts.validate_story import check
from story.story_generator import (GroqStoryGenerator, StoryGenerationError,
                                   generate_story, parse_story_input)

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = (ROOT / "stories" / "example_story.json").read_text(encoding="utf-8")


def settings(story="", key=""):
    return SimpleNamespace(story_input=story, groq_api_key=key, groq_model="m",
                           max_retries=1, genre="fantasy", num_scenes=4,
                           episode_duration_seconds=60, demo_mode=False)


class TestGivenStory(unittest.TestCase):
    def test_example_story_is_valid(self):
        ok, msg = check(EXAMPLE)
        self.assertTrue(ok, msg)

    def test_json_story_used_as_is_without_groq(self):
        story = generate_story(settings(EXAMPLE))
        self.assertEqual(story["source"], "provided")
        self.assertEqual(story["title"], "The Lantern Keeper's Last Night")

    def test_fenced_json_accepted(self):
        data = parse_story_input("```json\n" + EXAMPLE + "\n```")
        self.assertEqual(len(data["scenes"]), 4)

    def test_invalid_json_story_names_the_problems(self):
        bad = json.loads(EXAMPLE)
        del bad["characters"][0]["appearance"]["eye_color"]
        with self.assertRaises(StoryGenerationError) as e:
            generate_story(settings(json.dumps(bad)))
        self.assertIn("eye_color", str(e.exception))

    def test_plain_text_without_groq_explains(self):
        with self.assertRaises(StoryGenerationError) as e:
            generate_story(settings("A girl finds a dragon egg."))
        self.assertIn("JSON", str(e.exception))

    def test_plain_text_is_adapted_by_groq(self):
        seen = {}

        class Resp:
            status_code = 200
            text = ""

            def raise_for_status(self):
                pass

            def json(self):
                return {"choices": [{"message": {"content": EXAMPLE}}]}

        class Session:
            def post(self, url, **kw):
                seen["prompt"] = kw["json"]["messages"][0]["content"]
                return Resp()

        gen = GroqStoryGenerator("k", "m", max_retries=1, session=Session())
        story = gen.adapt("A girl finds a dragon egg.", "fantasy", 4, 60)
        self.assertEqual(story["source"], "adapted")
        self.assertIn("A girl finds a dragon egg.", seen["prompt"])

    def test_cli_story_file_gives_story_episode_key(self):
        captured = {}

        class FakeOrchestrator:
            def __init__(self, s, key):
                captured["key"], captured["story"] = key, s.story_input

            def run(self):
                return {"status": "completed"}

        real = cli.Orchestrator
        cli.Orchestrator = FakeOrchestrator
        try:
            rc = cli.main(["--story-file", str(ROOT / "stories" / "example_story.json")])
        finally:
            cli.Orchestrator = real
        self.assertEqual(rc, 0)
        self.assertTrue(captured["key"].startswith("story-"))
        self.assertIn("Lantern", captured["story"])

    def test_env_story_file(self):
        import os
        os.environ["ANIME_STORY_FILE"] = str(ROOT / "stories" / "example_story.json")
        try:
            s = load_settings()
        finally:
            del os.environ["ANIME_STORY_FILE"]
        self.assertIn("Lantern", s.story_input)

    def test_finished_given_story_does_not_start_next_episode(self):
        with tempfile.TemporaryDirectory() as td:
            ep = Path(td) / "story-20261222-1200"
            ep.mkdir()
            (ep / "checkpoint.json").write_text(json.dumps(
                {"episode_key": "story-20261222-1200", "status": "completed",
                 "updated_at": 1}))
            s = SimpleNamespace(work_dir=td, continuous_episodes=True, demo_mode=False,
                                groq_api_key="k", genre="fantasy")
            called = []
            real = chain_resume.dispatch_new_episode
            chain_resume.dispatch_new_episode = lambda *a: called.append(a) or 204
            try:
                chain_resume.maybe_next_episode(s)
            finally:
                chain_resume.dispatch_new_episode = real
            self.assertEqual(called, [])


class TestAnimateEntry(unittest.TestCase):
    def test_story_choice(self):
        import os
        import animate
        ns = SimpleNamespace(story=None, story_file=None)
        old = os.environ.pop("GROQ_API_KEY", None)
        try:
            args, what = animate.pick_story(ns)
            self.assertEqual(args[0], "--story-file")
            self.assertIn("example", what)
            os.environ["GROQ_API_KEY"] = "k"
            self.assertEqual(animate.pick_story(ns)[0], [])
            ns.story = "text"
            self.assertEqual(animate.pick_story(ns)[0], ["--story", "text"])
        finally:
            os.environ.pop("GROQ_API_KEY", None)
            if old is not None:
                os.environ["GROQ_API_KEY"] = old


@unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg required")
class TestGivenStoryEndToEnd(unittest.TestCase):
    def test_given_story_renders_and_leaves_series_alone(self):
        from engine.orchestrator import Orchestrator
        story = json.loads(EXAMPLE)
        story["scenes"] = story["scenes"][:2]
        for sc in story["scenes"]:
            sc["duration_seconds"] = 3
        with tempfile.TemporaryDirectory() as td:
            s = load_settings(overrides={
                "width": 320, "height": 180, "fps": 12, "comfyui_mode": "off",
                "animation_backend": "cpu", "story_input": json.dumps(story),
                "work_dir": str(Path(td) / "production")})
            orch = Orchestrator(s, "story-test")
            result = orch.run()
            self.assertEqual(result["status"], "completed", result)
            self.assertEqual(result["title"], story["title"])
            self.assertEqual(result["story_source"], "provided")
            self.assertTrue(result["series"]["series_id"].startswith("standalone-"))
            self.assertIsNone((orch.series.state.get("active_series") or {})
                              .get("pending_episode"))


if __name__ == "__main__":
    unittest.main()
