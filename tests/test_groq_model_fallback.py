import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from story.story_generator import DemoStoryGenerator, GroqStoryGenerator, pick_groq_model


class Resp:
    def __init__(self, status, body):
        self.status_code = status
        self.body = body
        self.text = json.dumps(body)

    def json(self):
        return self.body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


class FakeSession:
    def __init__(self, live_models):
        self.live = live_models
        self.posted_models = []

    def post(self, url, headers=None, json=None, timeout=0):
        self.posted_models.append(json["model"])
        if json["model"] not in self.live:
            return Resp(404, {"error": {"message": "The model does not exist",
                                        "code": "model_not_found"}})
        story = DemoStoryGenerator().generate()
        return Resp(200, {"choices": [{"message": {"content": __import__("json").dumps(story)}}]})

    def get(self, url, headers=None, timeout=0):
        assert url.endswith("/openai/v1/models")
        return Resp(200, {"data": [{"id": m, "active": True} for m in
                                   ["whisper-large-v3", "llama-guard-4-12b", *self.live]]})


class TestGroqModelFallback(unittest.TestCase):
    def test_retired_model_is_replaced(self):
        session = FakeSession(["llama-3.1-8b-instant", "openai/gpt-oss-120b"])
        gen = GroqStoryGenerator("key", "llama-3.3-70b-versatile", session=session)
        story = gen.generate("adventure", 3, 60)
        self.assertEqual(story["source"], "groq")
        self.assertEqual(session.posted_models,
                         ["llama-3.3-70b-versatile", "openai/gpt-oss-120b"])

    def test_pick_prefers_strong_chat_models(self):
        self.assertEqual(pick_groq_model(["whisper-large-v3", "llama-3.1-8b-instant",
                                          "meta-llama/llama-4-scout-17b"]),
                         "meta-llama/llama-4-scout-17b")
        self.assertIsNone(pick_groq_model(["whisper-large-v3"]))


if __name__ == "__main__":
    unittest.main()
