import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from characters.character_extractor import extract_characters
from characters.character_generator import generate_character_assets
from characters.character_manager import CharacterManager
from characters.consistency_manager import verify_assets, verify_identity
from characters.outfit_manager import OutfitManager
from config.settings import load_settings
from image_generation.image_validator import validate_image
from story.story_generator import DemoStoryGenerator


class TestCharacters(unittest.TestCase):
    def setUp(self):
        self.story = DemoStoryGenerator().generate()
        self.profiles = extract_characters(self.story)

    def test_extraction_deterministic(self):
        again = extract_characters(self.story)
        self.assertEqual(self.profiles, again)
        self.assertEqual(self.profiles[0]["palette"]["hair"], [45, 60, 140])

    def test_manager_reuse_and_identity_lock(self):
        with tempfile.TemporaryDirectory() as td:
            cm = CharacterManager(Path(td) / "characters")
            p1, created = cm.get_or_create(self.profiles[0])
            self.assertTrue(created)
            changed = dict(self.profiles[0])
            changed["appearance"] = dict(changed["appearance"], hair_color="green")
            p2, created2 = cm.get_or_create(changed)
            self.assertFalse(created2)
            self.assertEqual(p2["appearance"]["hair_color"], "dark blue")
            self.assertTrue(verify_identity(p2))

    def test_procedural_assets_and_consistency(self):
        with tempfile.TemporaryDirectory() as td:
            cm = CharacterManager(Path(td) / "characters")
            profile, _ = cm.get_or_create(self.profiles[1])
            settings = load_settings(overrides={"demo_mode": True})
            gen = generate_character_assets(profile, cm.char_dir(profile["slug"]), settings)
            self.assertEqual(gen["source"], "procedural_cpu")
            profile["assets"] = gen["assets"]
            cm.save(profile)
            for rel in ["front.png", "side.png", "back.png", "reference.png",
                        "expressions/happy.png", "poses/walk_a.png"]:
                ok, info = validate_image(cm.char_dir(profile["slug"]) / rel)
                self.assertTrue(ok, f"{rel}: {info}")
            ok, problems = verify_assets(profile, cm.char_dir(profile["slug"]))
            self.assertTrue(ok, problems)

    def test_outfit_keeps_identity(self):
        with tempfile.TemporaryDirectory() as td:
            cm = CharacterManager(Path(td) / "characters")
            profile, _ = cm.get_or_create(self.profiles[0])
            outfit = OutfitManager(cm).get_or_create_outfit(profile, "winter coat", "red winter coat")
            self.assertEqual(outfit["identity_hash"], profile["identity_hash"])


if __name__ == "__main__":
    unittest.main()
