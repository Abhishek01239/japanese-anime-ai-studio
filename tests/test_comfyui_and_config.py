import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config.settings import load_settings
from image_generation.comfyui_client import ComfyUIClient
from image_generation.workflow_manager import (build_controlnet_pose_workflow,
                                               build_ipadapter_workflow,
                                               build_txt2img_workflow,
                                               validate_workflow)


class TestComfyUIWorkflows(unittest.TestCase):
    def test_workflows_validate(self):
        for wf in [build_txt2img_workflow("a", "b", "m.safetensors", 1),
                   build_ipadapter_workflow("a", "b", "m.safetensors", "ref.png", 1),
                   build_controlnet_pose_workflow("a", "b", "m.safetensors", "pose.png", 1)]:
            ok, errors = validate_workflow(wf)
            self.assertTrue(ok, errors)

    def test_cpu_mode_steps_reach_sampler(self):
        wf = build_txt2img_workflow("a", "b", "m.safetensors", 1, width=640, height=960, steps=16)
        self.assertEqual(wf["3"]["inputs"]["steps"], 16)
        self.assertEqual(wf["5"]["inputs"]["width"], 640)

    def test_cpu_download_specs_complete(self):
        from image_generation.model_manager import REQUIRED_MODELS
        cpu = [m for m in REQUIRED_MODELS if m.get("download", {}).get("cpu_actions")]
        # free CPU route: the SDXL anime checkpoint + the small anime upscaler only
        self.assertEqual({m["file"] for m in cpu},
                         {"animagine-xl-3.1.safetensors", "RealESRGAN_x4plus_anime_6B.pth"})
        for m in cpu:
            dl = m["download"]
            self.assertTrue(dl.get("url") or (dl["repo_id"] and dl["filename"]))

    def test_unreachable_comfyui_reports_unavailable(self):
        client = ComfyUIClient("http://127.0.0.1:9")
        self.assertFalse(client.is_available())


class TestConfig(unittest.TestCase):
    def test_defaults(self):
        s = load_settings()
        self.assertEqual(s.runtime_limit_seconds, 19800)
        self.assertEqual((s.width, s.height), (1920, 1080))
        self.assertFalse(s.auto_publish)
        self.assertEqual(s.comfyui_mode, "cpu_actions")
        self.assertEqual(s.comfyui_steps, 20)
        self.assertEqual(s.comfyui_face_steps, 12)

    def test_bad_genre_rejected(self):
        with self.assertRaises(ValueError):
            load_settings(overrides={"genre": "not-a-genre"})

    def test_public_dict_has_no_secrets(self):
        s = load_settings()
        self.assertNotIn("groq_api_key", s.public_dict())


if __name__ == "__main__":
    unittest.main()
