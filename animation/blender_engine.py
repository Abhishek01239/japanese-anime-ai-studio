"""Blender animation backend (optional; CPU animator is the CI default).

Runs Blender headless with animation/blender_scripts/build_scene.py.
If Blender is not installed this raises BlenderUnavailable and the
orchestrator falls back to the CPU animator, logging the reason.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from video_editor.ffmpeg_engine import run_ffmpeg


class BlenderUnavailable(RuntimeError):
    pass


class BlenderEngine:
    def __init__(self, settings):
        self.s = settings
        self.binary = shutil.which("blender")

    def available(self) -> bool:
        return self.binary is not None

    def version(self) -> str:
        if not self.available():
            return "not installed"
        r = subprocess.run([self.binary, "--version"], capture_output=True, text=True, timeout=30)
        return r.stdout.strip().splitlines()[0] if r.stdout else "unknown"

    def render_scene(self, scene, characters, background, out_path, work_dir,
                     duration_seconds: float) -> Path:
        if not self.available():
            raise BlenderUnavailable("blender binary not found on PATH")
        work_dir = Path(work_dir)
        frames_dir = work_dir / f"blender_scene{scene['scene_number']}"
        frames_dir.mkdir(parents=True, exist_ok=True)
        present = scene.get("characters_present") or list(characters.keys())
        chars = []
        for i, name in enumerate(present):
            sprite = Path(characters[name]["dir"]) / "front.png"
            chars.append({"name": name, "sprite": str(sprite.resolve()),
                          "x": (i - (len(present) - 1) / 2) * 1.6,
                          "action": (scene.get("movements") or ["idle"])[0]})
        params = {"width": self.s.width, "height": self.s.height, "fps": self.s.fps,
                  "frames": int(duration_seconds * self.s.fps),
                  "output_dir": str(frames_dir.resolve()),
                  "background_far": str(Path(background["layers"]["far"]).resolve()),
                  "characters": chars,
                  "camera": {"zoom": 0.6 if "push" in scene.get("camera", "") else 0.2}}
        params_path = work_dir / f"blender_params_{scene['scene_number']}.json"
        params_path.write_text(json.dumps(params), encoding="utf-8")
        script = Path(__file__).parent / "blender_scripts" / "build_scene.py"
        r = subprocess.run([self.binary, "--background", "--python", str(script),
                            "--", str(params_path)],
                           capture_output=True, text=True, timeout=5 * 3600)
        frames = sorted(frames_dir.glob("frame_*.png"))
        if r.returncode != 0 or not frames:
            raise RuntimeError(f"Blender render failed: {(r.stderr or r.stdout)[-500:]}")
        run_ffmpeg(["-framerate", str(self.s.fps), "-i", str(frames_dir / "frame_%04d.png"),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out_path)])
        return Path(out_path)
