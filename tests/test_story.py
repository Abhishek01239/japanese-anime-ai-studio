import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from story.story_generator import DemoStoryGenerator, GroqStoryGenerator
from story.story_validator import validate_story
from story.screenplay import build_screenplay
from story.storyboard import build_storyboard


class FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self._payload


class FakeSession:
    """Unit-test double for the HTTP layer only (not a live Groq test)."""

    def post(self, url, headers=None, json=None, timeout=None):
        story = DemoStoryGenerator().generate()
        content = json_module.dumps(story)
        return FakeResponse({"choices": [{"message": {"content": content}}]})


import json as json_module


class TestStory(unittest.TestCase):
    def test_demo_story_valid(self):
        story = DemoStoryGenerator().generate()
        ok, errors = validate_story(story)
        self.assertTrue(ok, errors)
        self.assertEqual(story["source"], "demo")

    def test_validator_catches_unknown_speaker(self):
        story = DemoStoryGenerator().generate()
        story["scenes"][0]["dialogue"][0]["speaker"] = "Ghost"
        ok, errors = validate_story(story)
        self.assertFalse(ok)
        self.assertTrue(any("Ghost" in e for e in errors))

    def test_screenplay_and_storyboard(self):
        sp = build_screenplay(DemoStoryGenerator().generate())
        self.assertEqual(sp["total_duration_seconds"], 60)
        boards = build_storyboard(sp)
        self.assertEqual(len(boards), 3)
        self.assertTrue(all(b["shots"] for b in boards))

    def test_groq_parsing_with_fake_http(self):
        gen = GroqStoryGenerator("test-key", session=FakeSession())
        story = gen.generate("adventure", 3, 60)
        self.assertEqual(story["source"], "groq")
        ok, errors = validate_story(story)
        self.assertTrue(ok, errors)

    def test_groq_requires_key(self):
        with self.assertRaises(Exception):
            GroqStoryGenerator("")


if __name__ == "__main__":
    unittest.main()
