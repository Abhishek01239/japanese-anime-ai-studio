import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from animation.blender_engine import BlenderEngine
from characters.character_extractor import extract_characters
from characters.character_generator import generate_character_assets
from characters.character_manager import CharacterManager
from config.settings import load_settings
from image_generation.background_generator import generate_background
from story.story_generator import DemoStoryGenerator
from video_editor.ffmpeg_engine import video_info


@unittest.skipUnless(shutil.which("blender"), "blender not installed")
class TestBlenderBackend(unittest.TestCase):
    def test_blender_renders_scene(self):
        with tempfile.TemporaryDirectory() as td:
            settings = load_settings(overrides={"demo_mode": True, "width": 320,
                                                "height": 180, "fps": 12})
            story = DemoStoryGenerator().generate()
            cm = CharacterManager(Path(td) / "characters")
            characters = {}
            for p in extract_characters(story):
                profile, _ = cm.get_or_create(p)
                generate_character_assets(profile, cm.char_dir(profile["slug"]), settings)
                characters[profile["name"]] = {"profile": profile, "dir": cm.char_dir(profile["slug"])}
            scene = story["scenes"][0]
            bg = generate_background(scene, Path(td) / "bg", 320, 180)
            out = Path(td) / "blender_scene.mp4"
            BlenderEngine(settings).render_scene(scene, characters, bg, out,
                                                 Path(td) / "tmp", 1.0)
            info = video_info(str(out))
            self.assertEqual(info["video_codec"], "h264")
            self.assertGreater(info["duration"], 0.5)


if __name__ == "__main__":
    unittest.main()
