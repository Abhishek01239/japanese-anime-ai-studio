import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from audio.voice_manager import assign_voice, classify_voice_role
from config.settings import load_settings
from story.series_manager import SeriesManager
from video_editor.youtube_publisher import YouTubePublisher
from scripts.youtube_oauth import build_auth_url


def profile(name, age, gender, personality="", voice=""):
    return {"name": name, "slug": name.lower().replace(" ", "-"), "age": age,
            "gender_presentation": gender, "personality": personality,
            "voice_characteristics": voice, "appearance": {"special_features": ""}}


class TestKokoroVoices(unittest.TestCase):
    def test_roles_are_distinct(self):
        cases = [
            (profile("Yuna", 14, "female", "kind girl"), "girl"),
            (profile("Kaito", 14, "male", "brave boy"), "boy"),
            (profile("Mika", 28, "female", "teacher woman"), "woman"),
            (profile("Ren", 30, "male", "detective man"), "man"),
            (profile("Goro", 80, "male", "grandpa elder"), "elder_male"),
            (profile("Oni", 200, "male", "monster demon"), "monster"),
            (profile("Lord Vex", 45, "male", "evil villain"), "villain"),
            (profile("Narrator", 0, "", ""), "narrator"),
        ]
        voices = []
        for p, role in cases:
            self.assertEqual(classify_voice_role(p), role)
            v = assign_voice(p)
            self.assertEqual(v["role"], role)
            self.assertTrue(v["kokoro_voice"])
            voices.append(v["kokoro_voice"])
        self.assertEqual(len(set(voices)), len(voices))

    def test_existing_old_profile_upgraded_to_kokoro(self):
        p = profile("Yuna", 14, "female")
        p["voice_profile"] = {"piper_voice": "en_US-amy-medium", "pitch": 70}
        v = assign_voice(p)
        self.assertEqual(v["piper_voice"], "en_US-amy-medium")
        self.assertTrue(v["kokoro_voice"].startswith(("af_", "bf_")))


class TestSeriesArcs(unittest.TestCase):
    def test_story_ends_in_10_to_12_then_new_story_starts(self):
        settings = load_settings(overrides={"demo_mode": True})
        with tempfile.TemporaryDirectory() as td:
            sm = SeriesManager(Path(td))
            first = sm.plan_episode("ep-1", "adventure", settings)
            self.assertGreaterEqual(first["planned_episodes"], 10)
            self.assertLessEqual(first["planned_episodes"], 12)
            self.assertEqual(first["episode_number"], 1)
            self.assertFalse(first["is_finale"])
            # Same episode_key is idempotent on resume.
            self.assertEqual(sm.plan_episode("ep-1", "adventure", settings)["episode_number"], 1)
            plan = first
            for n in range(1, first["planned_episodes"] + 1):
                if n > 1:
                    plan = sm.plan_episode(f"ep-{n}", "adventure", settings)
                self.assertEqual(plan["episode_number"], n)
                self.assertEqual(plan["is_finale"], n == first["planned_episodes"])
                result = sm.complete_episode(f"ep-{n}", {"title": f"Ep {n}", "synopsis": "x"})
                self.assertEqual(result["series_completed"], n == first["planned_episodes"])
            new_plan = sm.plan_episode("ep-next", "adventure", settings)
            self.assertEqual(new_plan["episode_number"], 1)
            self.assertNotEqual(new_plan["series_id"], first["series_id"])


class TestYouTubeOAuth(unittest.TestCase):
    def test_auth_url_and_token_json(self):
        url = build_auth_url("client-123")
        self.assertIn("client_id=client-123", url)
        self.assertIn("youtube.upload", url)
        import os
        old = os.environ.get("YOUTUBE_TOKEN_JSON")
        os.environ["YOUTUBE_TOKEN_JSON"] = '{"client_id":"cid","client_secret":"sec","refresh_token":"ref"}'
        try:
            pub = YouTubePublisher(session=object())
            self.assertTrue(pub.configured())
            self.assertEqual(pub.client_id, "cid")
        finally:
            if old is None:
                os.environ.pop("YOUTUBE_TOKEN_JSON", None)
            else:
                os.environ["YOUTUBE_TOKEN_JSON"] = old


if __name__ == "__main__":
    unittest.main()
