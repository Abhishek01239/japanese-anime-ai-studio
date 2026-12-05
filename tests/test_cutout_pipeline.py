import io
import json
import sys
import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from animation.scene_animator import SceneAnimator, _wav_envelope
from characters.character_generator import (_character_prompt, find_reference_image,
                                            generate_character_assets)
from config.settings import load_settings
from engine.task_manager import ResumeNeeded, TaskManager
from image_generation.background_removal import _floodfill_mask, largest_figure, remove_background
from image_generation.face_regions import (_fill_holes, detect_face, face_crop_box,
                                           feature_masks, region_mask)

PROFILE = {"slug": "ren", "name": "Ren", "gender_presentation": "male", "identity_hash": "abc",
           "appearance": {"hair_style": "messy short", "hair_color": "black", "eye_color": "blue",
                          "skin_tone": "light", "clothing": "black hoodie", "accessories": "",
                          "special_features": ""}}


def figure_sheet(w=600, h=800) -> Image.Image:
    """White sheet: a tall standing 'figure' on the left, a small head on the right."""
    img = Image.new("RGB", (w, h), (255, 255, 255))
    d = ImageDraw.Draw(img)
    d.ellipse([90, 40, 190, 150], fill=(240, 200, 170), outline=(20, 20, 20), width=4)  # head
    d.rectangle([80, 150, 200, 460], fill=(30, 30, 40))                               # body
    d.rectangle([90, 460, 130, 760], fill=(30, 30, 40))                               # legs
    d.rectangle([150, 460, 190, 760], fill=(30, 30, 40))
    d.ellipse([380, 60, 560, 240], fill=(240, 200, 170), outline=(20, 20, 20), width=4)
    return img


def fast_settings(td, **extra):
    return load_settings(overrides={"download_helper_models": False,
                                    "rembg_model_dir": str(Path(td) / "none"),
                                    "face_model_dir": str(Path(td) / "none"),
                                    "character_reference_dir": str(Path(td) / "refs"),
                                    "comfyui_face_size": 256, **extra})


def drawn_face() -> Image.Image:
    """Skin-coloured face whose chin ends well above the detector box bottom."""
    img = Image.new("RGBA", (400, 400), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse([110, 60, 290, 280], fill=(245, 215, 190, 255))
    d.rectangle([100, 40, 300, 100], fill=(30, 25, 40, 255))      # bangs
    for ex in (140, 220):
        d.ellipse([ex, 150, ex + 40, 185], fill=(40, 60, 120, 255))  # eyes
        d.line([ex - 4, 150, ex + 44, 150], fill=(10, 10, 10, 255), width=5)
    d.line([185, 240, 215, 240], fill=(120, 40, 40, 255), width=3)  # mouth
    return img


class FakeComfy:
    """Stands in for ComfyUI: returns a tinted copy of the uploaded image."""

    def __init__(self, front: Image.Image):
        self.front = front
        self.calls = []
        self.uploads = {}

    def is_available(self):
        return True

    def upload_image(self, path):
        name = Path(path).name
        self.uploads[name] = Image.open(path).convert("RGB")
        return name

    def run_workflow(self, wf, timeout_seconds=0):
        types = {n["class_type"] for n in wf.values()}
        self.calls.append(types)
        if "EmptyLatentImage" in types:
            img = self.front
        else:
            loaded = next(n for n in wf.values() if n["class_type"] == "LoadImage")
            img = self.uploads[loaded["inputs"]["image"]]
            if "ImageUpscaleWithModel" in types:
                img = img.resize((img.width * 2, img.height * 2))
            else:
                img = Image.blend(img, Image.new("RGB", img.size, (200, 40, 40)), 0.5)
        buf = io.BytesIO()
        img.save(buf, "PNG")
        return [buf.getvalue()]


class TestBackgroundRemoval(unittest.TestCase):
    def test_floodfill_removes_white_background_only(self):
        img = figure_sheet()
        mask = np.asarray(_floodfill_mask(img))
        self.assertLess(mask[5, 5], 10)          # corner background
        self.assertGreater(mask[300, 140], 245)  # body
        self.assertGreater(mask[95, 140], 245)   # inside the head (enclosed by outline)

    def test_largest_figure_picks_the_standing_figure(self):
        cut, method = remove_background(figure_sheet(), model_dir="/nonexistent", download=False)
        self.assertEqual(method, "floodfill")
        fig = largest_figure(cut)
        self.assertGreater(fig.height, fig.width * 2)
        self.assertLess(fig.width, 200)


class TestFaceRegions(unittest.TestCase):
    def test_silhouette_estimate_finds_head_at_top(self):
        cut, _ = remove_background(figure_sheet(), model_dir="/nonexistent", download=False)
        fig = largest_figure(cut)
        (x, y, w, h), method = detect_face(fig, model_dir="/nonexistent", download=False)
        self.assertEqual(method, "silhouette")
        self.assertLess(y + h, fig.height * 0.25)
        self.assertLess(abs((x + w / 2) - fig.width / 2), fig.width * 0.2)

    def test_masks_and_crop_box(self):
        face = (100, 100, 100, 100)
        crop = face_crop_box(face, (400, 600))
        self.assertEqual(crop[2] - crop[0], crop[3] - crop[1])
        self.assertTrue(crop[0] <= 100 and crop[2] >= 200)
        mouth = np.asarray(region_mask((400, 600), face, "mouth"))
        eyes = np.asarray(region_mask((400, 600), face, "eyes"))
        self.assertGreater(mouth[166, 150], 200)
        self.assertLess(mouth[136, 150], 60)
        self.assertGreater(eyes[139, 150], 200)
        self.assertLess(eyes[172, 150], 60)

    def test_fill_holes(self):
        m = np.zeros((7, 7), bool)
        m[1:6, 1:6] = True
        m[3, 3] = False
        filled = _fill_holes(m)
        self.assertTrue(filled[3, 3])
        self.assertFalse(filled[0, 0])

    def test_feature_masks_follow_the_drawn_face(self):
        img = drawn_face()
        m = feature_masks(img, (100, 40, 200, 320))
        self.assertIsNotNone(m)
        eyes, mouth = np.asarray(m["eyes"]), np.asarray(m["mouth"])
        self.assertGreater(eyes[167, 160], 200)
        self.assertLess(eyes[240, 200], 60)
        self.assertGreater(mouth[240, 200], 200)
        self.assertLess(mouth[167, 160], 60)
        self.assertLess(mouth[330, 200], 30)  # nothing below the chin

    def test_guides_close_the_eyes_and_open_the_mouth(self):
        from image_generation.face_guides import eyes_closed_score, paint_guide
        from image_generation.face_regions import face_geometry
        img = drawn_face()
        g = face_geometry(img, (100, 40, 200, 320))
        self.assertEqual(len(g["eyes"]), 2)
        self.assertLess(eyes_closed_score(img, g), 0.5)
        shut = paint_guide(img, g, "eyes_closed")
        self.assertGreater(eyes_closed_score(shut, g), 0.9)
        talk = np.asarray(paint_guide(img, g, "mouth_open")).astype(int)
        cx, cy = (int(v) for v in g["mouth_centre"])
        self.assertLess(talk[cy, cx].sum(), 400)  # dark open mouth where skin was
        # nothing is painted outside the face
        self.assertEqual(np.asarray(shut)[5, 5].tolist(), np.asarray(img.convert("RGB"))[5, 5].tolist())

    def test_feature_masks_give_up_without_skin(self):
        img = Image.new("RGBA", (200, 200), (20, 20, 20, 255))
        self.assertIsNone(feature_masks(img, (50, 50, 100, 100)))


class TestCharacterPipeline(unittest.TestCase):
    def test_prompt_is_tag_style_without_name(self):
        p = _character_prompt(PROFILE, "front", "anime coloring")
        self.assertTrue(p.startswith("1boy, solo"))
        self.assertIn("full body", p)
        self.assertIn("white background", p)
        self.assertNotIn("Ren", p)

    def test_reference_image_without_comfyui(self):
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "refs").mkdir()
            figure_sheet().save(Path(td) / "refs" / "ren.png")
            s = fast_settings(td)
            self.assertIsNotNone(find_reference_image(PROFILE, s))
            gen = generate_character_assets(PROFILE, Path(td) / "ren", s, None)
            self.assertEqual(gen["source"], "reference")
            front = Image.open(Path(td) / "ren" / "front.png")
            self.assertEqual(front.mode, "RGBA")
            self.assertLess(front.getpixel((0, 0))[3], 10)
            rig = json.loads((Path(td) / "ren" / "rig.json").read_text())
            self.assertEqual(rig["kind"], "cutout")

    def test_comfy_pipeline_locks_body_and_resumes(self):
        with tempfile.TemporaryDirectory() as td:
            s = fast_settings(td, comfyui_expression_set="key")
            comfy = FakeComfy(figure_sheet(300, 800).crop((0, 0, 300, 800)))
            out = Path(td) / "ren"
            gen = generate_character_assets(PROFILE, out, s, comfy)
            self.assertEqual(gen["source"], "comfyui", gen["comfy_error"])
            # txt2img + upscale + refine + 5 expressions + 2 overlays
            self.assertEqual(len(comfy.calls), 10)
            for rel in ["front.png", "poses/walk_a.png", "poses/talk.png", "expressions/happy.png",
                        "expressions/blink.png", "overlays/mouth_open.png",
                        "overlays/eyes_closed.png", "reference.png", "rig.json"]:
                self.assertTrue((out / rel).exists(), rel)
            front = np.asarray(Image.open(out / "front.png"))
            happy = np.asarray(Image.open(out / "expressions" / "happy.png"))
            self.assertEqual(front.shape, happy.shape)
            rig = json.loads((out / "rig.json").read_text())
            fx, fy, fw, fh = rig["face_box"]
            # the body below the face is pixel-identical; only the face changed
            self.assertTrue(np.array_equal(front[fy + fh * 2:], happy[fy + fh * 2:]))
            self.assertFalse(np.array_equal(front[fy:fy + fh], happy[fy:fy + fh]))
            mouth = np.asarray(Image.open(out / "overlays" / "mouth_open.png"))
            self.assertEqual(mouth[..., 3][: fy].max(), 0)  # overlay is face-only
            # a second run reuses every finished ComfyUI image
            comfy.calls.clear()
            generate_character_assets(PROFILE, out, s, comfy)
            self.assertEqual(comfy.calls, [])

    def test_runtime_budget_raises_resume_not_fallback(self):
        with tempfile.TemporaryDirectory() as td:
            s = fast_settings(td)
            comfy = FakeComfy(figure_sheet(300, 800))
            with self.assertRaises(ResumeNeeded):
                generate_character_assets(PROFILE, Path(td) / "ren", s, comfy,
                                          should_stop=lambda: True)


class TestResumeNeededNotRetried(unittest.TestCase):
    def test_task_manager_propagates_resume(self):
        class CP:
            def task_done(self, _):
                return None

            def record_task(self, *a, **k):
                self.recorded = a

        calls = []

        def fn():
            calls.append(1)
            raise ResumeNeeded("budget")

        with self.assertRaises(ResumeNeeded):
            TaskManager(CP(), max_retries=3, backoff_base=0).run("t", fn)
        self.assertEqual(len(calls), 1)


class TestLipSyncAndOverlays(unittest.TestCase):
    def test_envelope_follows_loudness(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "line.wav"
            sr = 48000
            t = np.arange(sr) / sr
            sig = np.where(t < 0.5, 0.6 * np.sin(2 * np.pi * 220 * t), 0.0)
            with wave.open(str(path), "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(sr)
                w.writeframes((sig * 32767).astype(np.int16).tobytes())
            env = _wav_envelope(path)
            self.assertEqual(len(env), 12)
            self.assertGreater(env[2], 0.9)
            self.assertLess(env[9], 0.05)

    def test_cutout_character_uses_mouth_overlay_while_speaking(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td) / "ren"
            for sub in ("expressions", "overlays", "poses"):
                (d / sub).mkdir(parents=True)
            body = Image.new("RGBA", (60, 120), (20, 20, 30, 255))
            body.save(d / "front.png")
            body.save(d / "expressions" / "neutral.png")
            mouth = Image.new("RGBA", (60, 120), (0, 0, 0, 0))
            ImageDraw.Draw(mouth).rectangle([25, 30, 35, 36], fill=(255, 0, 0, 255))
            mouth.save(d / "overlays" / "mouth_open.png")
            (d / "rig.json").write_text(json.dumps({"kind": "cutout", "walk_cycle": False}))
            s = load_settings(overrides={"width": 320, "height": 180, "fps": 12})
            anim = SceneAnimator(s, {"Ren": {"profile": PROFILE, "dir": d}}, {"layers": {}})
            scene = {"scene_number": 1, "characters_present": ["Ren"]}
            line = {"speaker": "Ren", "emotion": "neutral", "start": 0.0, "end": 2.0}
            p_open = anim._place_characters(scene, [line], 0.0, 0.0, "idle", 384, 216)[0]
            p_shut = anim._place_characters(scene, [line], 1 / 6 + 0.01, 0.0, "idle", 384, 216)[0]
            self.assertEqual(p_open["sprite"].getpixel((30, 33))[:3], (255, 0, 0))
            self.assertNotEqual(p_shut["sprite"].getpixel((30, 33))[:3], (255, 0, 0))
            walking = anim._place_characters(scene, [], 0.5, 0.2, "walk", 384, 216)[0]
            self.assertTrue(walking["hide_legs"])


if __name__ == "__main__":
    unittest.main()
