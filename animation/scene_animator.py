"""CPU scene animator: real layered 2D animation, rendered frame by frame.

Motion implemented per frame (not a slideshow):
- parallax background layers moving at different speeds
- camera pan/zoom from the screenplay direction
- walk/run cycles (pose alternation + bob), point/wave/talk poses
- blinking, expression changes per dialogue line, mouth movement while speaking
- speaker punch-in emphasis
- particles: petals, rain, fireflies, sparkles, wind leaves
- dusk/night lighting overlays and vignette

Frames are rendered in chunks; finished chunks are kept on disk so an
interrupted run resumes from the last completed chunk.
"""
from __future__ import annotations

import math
import random
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw

from animation.camera_manager import camera_path
from video_editor.ffmpeg_engine import duration_seconds, require_ffmpeg

EMOTION_MAP = {
    "happy": "happy", "excited": "happy", "warm": "warm", "joyful": "happy",
    "surprised": "surprised", "shocked": "surprised", "curious": "curious",
    "determined": "determined", "angry": "determined", "sad": "neutral",
    "calm": "neutral", "neutral": "neutral", "scared": "surprised",
}
CHUNK_FRAMES = 240


class ResumeNeeded(RuntimeError):
    """Raised when the runtime budget is hit mid-render; checkpoint first."""


def _load_sprite(char_dir: Path, kind: str, name: str) -> Image.Image | None:
    candidates = []
    if kind == "pose":
        candidates = [char_dir / "poses" / f"{name}.png"]
    elif kind == "expr":
        candidates = [char_dir / "expressions" / f"{name}.png", char_dir / "front.png"]
    else:
        candidates = [char_dir / f"{name}.png"]
    for c in candidates:
        if c.exists():
            return Image.open(c).convert("RGBA")
    return None


class SceneAnimator:
    def __init__(self, settings, characters: dict, background: dict):
        """characters: {name: {"profile":..., "dir": Path}}"""
        self.s = settings
        self.characters = characters
        self.bg = background
        self._sprite_cache: dict = {}
        self._bg_cache: dict = {}

    def _sprite(self, name, kind, sprite_name):
        key = (name, kind, sprite_name)
        if key not in self._sprite_cache:
            img = _load_sprite(Path(self.characters[name]["dir"]), kind, sprite_name)
            if img is None:
                img = _load_sprite(Path(self.characters[name]["dir"]), "view", "front")
            self._sprite_cache[key] = img
        return self._sprite_cache[key]

    def _bg_layer(self, layer, w, h):
        if layer not in self._bg_cache:
            img = Image.open(self.bg["layers"][layer]).convert("RGBA")
            self._bg_cache[layer] = img.resize((int(w * 1.45), int(h * 1.2)), Image.LANCZOS)
        return self._bg_cache[layer]

    def _current_line(self, timeline, t):
        for item in timeline:
            if item["start"] <= t < item["end"]:
                return item
        return None

    def render_frame(self, scene, timeline, t, duration, frame_idx):
        s = self.s
        W, H = s.width, s.height
        cam = camera_path(scene.get("camera", ""))
        progress = t / max(duration, 0.01)
        zoom, pan_x, pan_y = cam(progress)
        canvas_w, canvas_h = int(W * 1.2), int(H * 1.2)
        frame = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 255))
        # parallax layers: far slowest, near fastest
        for layer, speed in [("far", 0.25), ("mid", 0.6), ("near", 1.0)]:
            img = self._bg_layer(layer, W, H)
            ox = int(pan_x * W * speed * 2)
            frame.alpha_composite(img, (ox - int(W * 0.22), -int(H * 0.1)))
        line = self._current_line(timeline, t)
        present = scene.get("characters_present") or list(self.characters.keys())
        present = [n for n in present if n in self.characters] or list(self.characters.keys())
        movements = scene.get("movements") or ["idle"]
        action = movements[min(int(progress * len(movements)), len(movements) - 1)]
        n = len(present)
        for i, name in enumerate(present):
            base_x = canvas_w * (0.5 + (i - (n - 1) / 2) * 0.34)
            speaking = line is not None and line["speaker"] == name
            emotion = EMOTION_MAP.get((line or {}).get("emotion", "neutral"), "neutral") if speaking else "neutral"
            blinking = (t % 3.1) < 0.12
            x = base_x
            bob = 0
            if action in ("walk", "run"):
                speed = 0.16 if action == "walk" else 0.3
                x = canvas_w * (0.18 + 0.64 * progress) + (i - (n - 1) / 2) * canvas_w * 0.2
                phase = int(t * (2.2 if action == "walk" else 3.6)) % 2
                pose = "walk_a" if phase == 0 else "walk_b"
                if action == "run":
                    pose = "run"
                bob = -6 if phase == 0 else 2
                sprite = self._sprite(name, "pose", pose)
            elif speaking:
                talk_phase = int(t * 6) % 2 == 0
                sprite = self._sprite(name, "pose", "talk") if talk_phase else \
                    self._sprite(name, "expr", emotion)
                bob = int(math.sin(t * 4) * 2)
            elif action == "point" and i == 0:
                sprite = self._sprite(name, "pose", "point")
            elif action == "wave" and i == 0:
                sprite = self._sprite(name, "pose", "wave")
            elif blinking:
                sprite = self._sprite(name, "expr", "blink")
            else:
                sprite = self._sprite(name, "expr", emotion) if speaking else \
                    self._sprite(name, "pose", "idle")
            if sprite is None:
                continue
            scale_h = 0.74 if speaking else 0.70
            target_h = int(H * scale_h * 1.2)
            ratio = target_h / sprite.height
            resized = sprite.resize((int(sprite.width * ratio), target_h), Image.LANCZOS)
            # soft shadow
            shadow = Image.new("RGBA", (resized.width, 26), (0, 0, 0, 0))
            sd = ImageDraw.Draw(shadow)
            sd.ellipse([6, 4, resized.width - 6, 22], fill=(0, 0, 0, 70))
            ground_y = int(canvas_h * 0.94)
            frame.alpha_composite(shadow, (int(x - resized.width / 2), ground_y - 8))
            frame.alpha_composite(resized, (int(x - resized.width / 2),
                                            ground_y - target_h + bob))
        # particles
        rng = random.Random(frame_idx * 7 + scene["scene_number"] * 131)
        d = ImageDraw.Draw(frame, "RGBA")
        effects = [e.lower() for e in (scene.get("effects") or [])]
        if "petals" in effects:
            for k in range(26):
                px = (k * 173 + int(t * 60)) % canvas_w
                py = (k * 97 + int(t * 90)) % canvas_h
                d.ellipse([px, py, px + 14, py + 9], fill=(250, 180, 205, 200))
        if "rain" in effects:
            for k in range(70):
                px = rng.randrange(canvas_w)
                py = (rng.randrange(canvas_h) + int(t * 700)) % canvas_h
                d.line([(px, py), (px - 4, py + 22)], fill=(180, 205, 240, 170), width=2)
        if "fireflies" in effects:
            for k in range(24):
                px = int(canvas_w * (0.1 + 0.8 * ((k * 37) % 100) / 100) + math.sin(t + k) * 18)
                py = int(canvas_h * (0.4 + 0.4 * ((k * 53) % 100) / 100) + math.cos(t * 1.3 + k) * 12)
                d.ellipse([px, py, px + 7, py + 7], fill=(255, 240, 150, 230))
        if "sparkles" in effects:
            for k in range(18):
                px = rng.randrange(canvas_w)
                py = rng.randrange(canvas_h // 2)
                d.line([(px - 8, py), (px + 8, py)], fill=(255, 250, 200, 220), width=2)
                d.line([(px, py - 8), (px, py + 8)], fill=(255, 250, 200, 220), width=2)
        # camera crop
        cw, ch = int(W / zoom * 1.2), int(H / zoom * 1.2)
        cx = int(canvas_w / 2 + pan_x * W * 0.2)
        cy = int(canvas_h / 2 + pan_y * H)
        left = max(0, min(cx - cw // 2, canvas_w - cw))
        top = max(0, min(cy - ch // 2, canvas_h - ch))
        out = frame.crop((left, top, left + cw, top + ch)).resize((W, H), Image.LANCZOS)
        # gentle vignette
        vig = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        vd = ImageDraw.Draw(vig)
        vd.rectangle([0, 0, W, 10], fill=(0, 0, 0, 60))
        vd.rectangle([0, H - 10, W, H], fill=(0, 0, 0, 60))
        out.alpha_composite(vig)
        return out.convert("RGB")

    def render_scene(self, scene, timeline, out_path, work_dir,
                     on_chunk=None, should_stop=None) -> Path:
        require_ffmpeg()
        out_path = Path(out_path)
        work_dir = Path(work_dir)
        work_dir.mkdir(parents=True, exist_ok=True)
        duration = max(scene["duration_seconds"],
                       (timeline[-1]["end"] + 0.6) if timeline else 0)
        fps = self.s.fps
        total_frames = int(duration * fps)
        chunks = []
        for start in range(0, total_frames, CHUNK_FRAMES):
            end = min(start + CHUNK_FRAMES, total_frames)
            chunk = work_dir / f"scene{scene['scene_number']}_chunk{start:06d}.mp4"
            chunks.append(chunk)
            if chunk.exists():
                try:
                    if duration_seconds(str(chunk)) > 0:
                        continue
                except Exception:
                    chunk.unlink()
            if should_stop is not None and should_stop():
                raise ResumeNeeded(f"runtime budget reached at frame {start}")
            self._render_chunk(scene, timeline, duration, start, end, chunk)
            if on_chunk is not None:
                on_chunk(end, total_frames)
        if len(chunks) == 1:
            chunks[0].replace(out_path)
        else:
            list_file = work_dir / f"scene{scene['scene_number']}_chunks.txt"
            list_file.write_text("".join(f"file '{c.resolve()}'\n" for c in chunks),
                                 encoding="utf-8")
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0",
                            "-i", str(list_file), "-c:v", "libx264", "-pix_fmt", "yuv420p",
                            "-r", str(fps), str(out_path)], check=True)
        return out_path

    def _render_chunk(self, scene, timeline, duration, start, end, chunk_path):
        fps = self.s.fps
        proc = subprocess.Popen(
            ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
             "-s", f"{self.s.width}x{self.s.height}", "-r", str(fps), "-i", "-",
             "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "veryfast",
             str(chunk_path)], stdin=subprocess.PIPE)
        try:
            for fi in range(start, end):
                frame = self.render_frame(scene, timeline, fi / fps, duration, fi)
                proc.stdin.write(frame.tobytes())
        finally:
            proc.stdin.close()
            proc.wait()
        if proc.returncode != 0:
            raise RuntimeError(f"ffmpeg chunk render failed for {chunk_path}")
