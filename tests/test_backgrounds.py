import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config.settings import load_settings
from image_generation.background_generator import SDXL_WIDE, generate_background

SCENE = {"scene_number": 1, "location": "forest path",
         "background": "forest path at twilight, fireflies"}


class FakeComfy:
    def __init__(self):
        self.workflows = []

    def is_available(self):
        return True

    def upload_image(self, path):
        return Path(path).name

    def run_workflow(self, wf, timeout_seconds=0):
        self.workflows.append(wf)
        latent = next((n for n in wf.values() if n["class_type"] == "EmptyLatentImage"), None)
        if latent is None:  # upscale: return a 2x image
            img = Image.new("RGB", (SDXL_WIDE[0] * 2, SDXL_WIDE[1] * 2), (20, 90, 60))
        else:
            w, h = latent["inputs"]["width"], latent["inputs"]["height"]
            img = Image.new("RGB", (w, h), (20, 90, 60))
            for x in range(0, w, 64):  # vertical stripes reveal any stretching
                img.paste((200, 200, 40), (x, 0, x + 8, h))
        buf = io.BytesIO()
        img.save(buf, "PNG")
        return [buf.getvalue()]


class TestPaintedBackgrounds(unittest.TestCase):
    def test_painting_fills_the_scene_with_nothing_drawn_over_it(self):
        with tempfile.TemporaryDirectory() as td:
            comfy = FakeComfy()
            s = load_settings(overrides={"comfyui_upscale": False})
            bg = generate_background(SCENE, td, 320, 180, comfy, s)
            self.assertEqual(bg["source"], "comfyui")
            latent = next(n for n in comfy.workflows[0].values()
                          if n["class_type"] == "EmptyLatentImage")
            self.assertEqual((latent["inputs"]["width"], latent["inputs"]["height"]), SDXL_WIDE)
            prompt = next(n for n in comfy.workflows[0].values()
                          if n["class_type"] == "CLIPTextEncode")["inputs"]["text"]
            self.assertIn("no humans, scenery", prompt)
            far = Image.open(bg["layers"]["far"])
            self.assertEqual(far.size, (480, 216))  # the animator's parallax layer size
            for layer in ("mid", "near"):
                alpha = np.asarray(Image.open(bg["layers"][layer]).getchannel("A"))
                self.assertEqual(alpha.max(), 0)  # no cartoon shapes on top
            # reuse keeps the source and does not render again
            again = generate_background(SCENE, td, 320, 180, comfy, s)
            self.assertTrue(again["reused"])
            self.assertEqual(again["source"], "comfyui")
            self.assertEqual(len(comfy.workflows), 1)

    def test_upscale_is_used_when_available(self):
        with tempfile.TemporaryDirectory() as td:
            comfy = FakeComfy()
            generate_background(SCENE, td, 320, 180, comfy, load_settings())
            self.assertEqual(len(comfy.workflows), 2)
            types = {n["class_type"] for n in comfy.workflows[1].values()}
            self.assertIn("ImageUpscaleWithModel", types)

    def test_procedural_fallback_without_comfyui(self):
        with tempfile.TemporaryDirectory() as td:
            bg = generate_background(SCENE, td, 320, 180)
            self.assertEqual(bg["source"], "procedural_cpu")
            meta = json.loads(next(Path(td).glob("*.json")).read_text())
            self.assertEqual(meta["source"], "procedural_cpu")


if __name__ == "__main__":
    unittest.main()
