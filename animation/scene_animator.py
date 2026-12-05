"""CPU scene animator: real layered 2D animation, rendered frame by frame.

Motion implemented per frame (not a slideshow):
- parallax background layers moving at different speeds
- storyboard shots: hard cuts between wide / medium / close-up framings,
  each with its own virtual camera (close-ups track the speaker)
- camera pan/zoom from the screenplay direction on wide shots
- walk/run cycles (pose alternation + bob), point/wave/talk poses
- blinking, expression changes per dialogue line, mouth movement while speaking
- speaker punch-in emphasis
- particles: petals, rain, fireflies, sparkles, wind leaves
- vignette

Frames are rendered in chunks; finished chunks are kept on disk so an
interrupted run resumes from the last completed chunk.
"""
from __future__ import annotations

import hashlib
import json
import math
import random
import subprocess
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from animation.camera_manager import camera_path
from engine.task_manager import ResumeNeeded  # noqa: F401  (re-exported)
from video_editor.ffmpeg_engine import duration_seconds, require_ffmpeg

EMOTION_MAP = {
    "happy": "happy", "excited": "happy", "warm": "warm", "joyful": "happy",
    "surprised": "surprised", "shocked": "surprised", "curious": "curious",
    "determined": "determined", "angry": "angry", "sad": "sad",
    "calm": "neutral", "neutral": "neutral", "scared": "surprised",
}
# when a character has no image for an expression, use the closest one it has
EXPRESSION_FALLBACK = {"angry": "determined", "sad": "neutral", "curious": "neutral",
                       "warm": "happy", "happy": "neutral", "surprised": "neutral",
                       "determined": "neutral"}
MOUTH_RATE = 12       # mouth shape changes per second (anime animates mouths on twos)
MOUTH_THRESHOLD = 0.35  # fraction of the line's loud level that opens the mouth
BLINK_SECONDS = 0.13
CHUNK_FRAMES = 240
# framing -> (zoom relative to the full stage, vertical aim as a fraction of
# the subject's height from the top of the sprite)
FRAMING = {"close-up": (2.3, 0.26), "medium": (1.5, 0.38)}
WAIST_UP = (2.0, 0.32)
# with a detected face: framing -> (view height in face heights,
# view centre below the face centre in face heights)
FACE_FRAMING = {"close-up": (3.6, 0.7), "medium": (7.0, 2.2)}


def _ease(x: float) -> float:
    return x * x * (3 - 2 * x)


def _single_shot(scene: dict, duration: float) -> list[dict]:
    return [{"shot": 1, "start_seconds": 0.0, "end_seconds": duration,
             "duration_seconds": duration, "framing": "wide", "focus": None,
             "camera": scene.get("camera", ""), "action": None}]


def _current_shot(shots: list[dict], t: float) -> dict:
    for shot in shots:
        if shot["start_seconds"] <= t < shot["end_seconds"]:
            return shot
    return shots[-1] if t >= shots[-1]["start_seconds"] else shots[0]


def _blit(out: Image.Image, img: Image.Image, rect, view, k: float) -> None:
    """Draw `img`, occupying `rect` on the stage, through the camera `view`.

    Only the visible part of the source is resampled, once, straight to
    output pixels, so close-ups stay as sharp as the source allows.
    """
    x0, y0, x1, y1 = rect
    left, top, vw, vh = view
    ix0, iy0 = max(x0, left), max(y0, top)
    ix1, iy1 = min(x1, left + vw), min(y1, top + vh)
    if ix1 <= ix0 or iy1 <= iy0:
        return
    dx0, dy0 = round((ix0 - left) * k), round((iy0 - top) * k)
    dx1, dy1 = round((ix1 - left) * k), round((iy1 - top) * k)
    if dx1 <= dx0 or dy1 <= dy0:
        return
    sx = img.width / (x1 - x0)
    sy = img.height / (y1 - y0)
    box = ((ix0 - x0) * sx, (iy0 - y0) * sy, (ix1 - x0) * sx, (iy1 - y0) * sy)
    piece = img.resize((dx1 - dx0, dy1 - dy0), Image.LANCZOS, box=box)
    out.alpha_composite(piece, (dx0, dy0))




def _load_sprite(char_dir: Path, kind: str, name: str) -> Image.Image | None:
    candidates = []
    if kind == "pose":
        candidates = [char_dir / "poses" / f"{name}.png"]
    elif kind == "expr":
        seen = set()
        expr = name
        while expr and expr not in seen:
            seen.add(expr)
            candidates.append(char_dir / "expressions" / f"{expr}.png")
            expr = EXPRESSION_FALLBACK.get(expr)
        candidates += [char_dir / "expressions" / "neutral.png", char_dir / "front.png"]
    elif kind == "overlay":
        candidates = [char_dir / "overlays" / f"{name}.png"]
    else:
        candidates = [char_dir / f"{name}.png"]
    for c in candidates:
        if c.exists():
            return Image.open(c).convert("RGBA")
    return None


def _wav_envelope(path) -> np.ndarray | None:
    """Loudness of a dialogue line at MOUTH_RATE steps, normalised to its loud level.

    Returns None for unreadable or silent placeholder audio, so the caller
    can fall back to a steady mouth flap.
    """
    try:
        with wave.open(str(path), "rb") as w:
            rate, channels, width = w.getframerate(), w.getnchannels(), w.getsampwidth()
            raw = w.readframes(w.getnframes())
    except Exception:
        return None
    if width != 2:
        return None
    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
    if channels > 1:
        samples = samples[: len(samples) // channels * channels].reshape(-1, channels).mean(axis=1)
    hop = max(1, rate // MOUTH_RATE)
    steps = len(samples) // hop
    if steps == 0:
        return None
    rms = np.sqrt((samples[: steps * hop].reshape(steps, hop) ** 2).mean(axis=1))
    loud = float(np.percentile(rms, 95))
    if loud < 60:  # effectively silence
        return None
    return rms / loud


def _name_seed(name: str) -> int:
    return int(hashlib.sha256(name.encode()).hexdigest()[:8], 16)


class SceneAnimator:
    def __init__(self, settings, characters: dict, background: dict):
        """characters: {name: {"profile":..., "dir": Path}}"""
        self.s = settings
        self.characters = characters
        self.bg = background
        self._sprite_cache: dict = {}
        self._bg_cache: dict = {}
        self._rig_cache: dict = {}
        self._env_cache: dict = {}

    def _sprite(self, name, kind, sprite_name):
        key = (name, kind, sprite_name)
        if key not in self._sprite_cache:
            img = _load_sprite(Path(self.characters[name]["dir"]), kind, sprite_name)
            if img is None and kind != "overlay":
                img = _load_sprite(Path(self.characters[name]["dir"]), "view", "front")
            self._sprite_cache[key] = img
        return self._sprite_cache[key]

    def _composed(self, name, kind, sprite_name, overlays: tuple):
        """Sprite with eye/mouth overlays applied (cached per combination)."""
        base = self._sprite(name, kind, sprite_name)
        layers = [o for o in overlays if self._sprite(name, "overlay", o) is not None]
        if base is None or not layers:
            return base
        key = (name, kind, sprite_name, tuple(layers))
        if key not in self._sprite_cache:
            img = base.copy()
            for o in layers:
                overlay = self._sprite(name, "overlay", o)
                if overlay.size == img.size:
                    img.alpha_composite(overlay)
            self._sprite_cache[key] = img
        return self._sprite_cache[key]

    def _rig(self, name) -> dict:
        if name not in self._rig_cache:
            path = Path(self.characters[name]["dir"]) / "rig.json"
            try:
                self._rig_cache[name] = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                self._rig_cache[name] = {}
        return self._rig_cache[name]

    def _mouth_open(self, line, t) -> bool:
        wav = line.get("wav")
        if wav not in self._env_cache:
            self._env_cache[wav] = _wav_envelope(wav) if wav else None
        env = self._env_cache[wav]
        if env is None:
            return int(t * 6) % 2 == 0  # no usable audio: steady flap
        i = int((t - line["start"]) * MOUTH_RATE)
        return 0 <= i < len(env) and env[i] > MOUTH_THRESHOLD

    @staticmethod
    def _blinking(name, t) -> bool:
        """Each character blinks on its own irregular schedule (2.6-4.8 s apart)."""
        seed = _name_seed(name)
        period = 2.6 + (seed % 100) / 100 * 2.2
        shifted = t + (seed % 997) / 997 * period
        cycle = int(shifted // period)
        jitter = ((cycle * 7919 + seed) % 100) / 100 * (period - BLINK_SECONDS - 0.2)
        return jitter <= shifted % period < jitter + BLINK_SECONDS

    def _bg_layer(self, layer):
        if layer not in self._bg_cache:
            self._bg_cache[layer] = Image.open(self.bg["layers"][layer]).convert("RGBA")
        return self._bg_cache[layer]

    def _current_line(self, timeline, t):
        for item in timeline:
            if item["start"] <= t < item["end"]:
                return item
        return None

    def _place_characters(self, scene, timeline, t, progress, action, canvas_w, canvas_h):
        """Lay characters out on the stage (canvas coordinates)."""
        H = self.s.height
        line = self._current_line(timeline, t)
        present = scene.get("characters_present") or list(self.characters.keys())
        present = [n for n in present if n in self.characters] or list(self.characters.keys())
        n = len(present)
        placements = []
        for i, name in enumerate(present):
            base_x = canvas_w * (0.5 + (i - (n - 1) / 2) * 0.34)
            speaking = line is not None and line["speaker"] == name
            emotion = EMOTION_MAP.get((line or {}).get("emotion", "neutral"), "neutral") if speaking else "neutral"
            blinking = self._blinking(name, t)
            mouth_open = speaking and self._mouth_open(line, t)
            cutout = self._rig(name).get("kind") == "cutout"
            walking = action in ("walk", "run")
            x = base_x
            bob = 0
            breath = 1.0
            if walking:
                x = canvas_w * (0.18 + 0.64 * progress) + (i - (n - 1) / 2) * canvas_w * 0.2
                phase = int(t * (2.2 if action == "walk" else 3.6)) % 2
                bob = -6 if phase == 0 else 2
            else:
                # slow breathing loop, offset per character
                breath = 1.0 + 0.006 * math.sin(2 * math.pi * t / 3.4 + _name_seed(name) % 7)
            if cutout:
                # one locked body; the face changes through expression images and
                # eye/mouth overlays, so every frame stays exactly on-model
                overlays = tuple(o for o, on in (("eyes_closed", blinking),
                                                 ("mouth_open", mouth_open)) if on)
                sprite = self._composed(name, "expr", emotion, overlays)
                if speaking and not walking:
                    bob = int(math.sin(t * 4) * 2)
            elif walking:
                pose = "run" if action == "run" else ("walk_a" if bob < 0 else "walk_b")
                sprite = self._sprite(name, "pose", pose)
            elif speaking:
                sprite = self._sprite(name, "pose", "talk") if mouth_open else \
                    self._sprite(name, "expr", emotion)
                bob = int(math.sin(t * 4) * 2)
            elif action == "point" and i == 0:
                sprite = self._sprite(name, "pose", "point")
            elif action == "wave" and i == 0:
                sprite = self._sprite(name, "pose", "wave")
            elif blinking:
                sprite = self._sprite(name, "expr", "blink")
            else:
                sprite = self._sprite(name, "pose", "idle")
            if sprite is None:
                continue
            # procedural sprites get a small punch-in while speaking; detailed
            # cutouts keep a constant size (shot cuts already give emphasis)
            target_h = H * (0.74 if speaking and not cutout else 0.70) * 1.2
            target_w = sprite.width * target_h / sprite.height
            target_h *= breath
            ground_y = canvas_h * 0.94
            face = None
            box = self._rig(name).get("face_box")
            if box:  # face box in sprite pixels -> stage units
                k = target_h / sprite.height
                fx, fy, fw, fh = box
                face = (x - target_w / 2 + (fx + fw / 2) * (target_w / sprite.width),
                        ground_y - target_h + bob + (fy + fh / 2) * k, fh * k)
            placements.append({"name": name, "sprite": sprite, "x": x, "w": target_w, "face": face,
                               "h": target_h, "ground_y": ground_y,
                               "top": ground_y - target_h + bob,
                               # a still body cannot walk: keep its legs out of frame
                               "hide_legs": walking and not self._rig(name).get("walk_cycle", True)})
        return placements

    def _view_rect(self, scene, shot, local, placements, canvas_w, canvas_h):
        """Camera window for this frame, as (left, top, width, height) in canvas units."""
        W, H = self.s.width, self.s.height
        framing = shot.get("framing", "wide")
        focus = shot.get("focus")
        target = next((p for p in placements if p["name"] == focus), None)
        if any(p["hide_legs"] for p in placements) and target is None and placements:
            # wide shot of a still-bodied character walking: cut to a waist-up
            # tracking shot instead, so the static legs never show
            framing, target = "medium", next(p for p in placements if p["hide_legs"])
        push = 1.0 + 0.035 * _ease(local)  # slow push-in held through the shot
        if framing in FRAMING and target is not None and target.get("face"):
            # framed from the real face size, so any body proportions work:
            # close-up = head and shoulders, medium = waist up
            fcx, fcy, fh = target["face"]
            span, below = FACE_FRAMING[framing]
            vh = min(canvas_h, fh * span / push)
            cx = fcx
            cy = fcy + fh * below
        elif framing in FRAMING and target is not None:
            zoom, head_frac = FRAMING[framing]
            if framing == "medium" and target["hide_legs"]:
                zoom, head_frac = WAIST_UP
            vh = canvas_h / (zoom * push)
            cx = target["x"]
            cy = target["top"] + target["h"] * head_frac
        else:
            zoom, pan_x, pan_y = camera_path(shot.get("camera") or scene.get("camera", ""))(local)
            vh = canvas_h / zoom
            cx = canvas_w / 2 + pan_x * W * 0.9
            cy = canvas_h / 2 + pan_y * H
        vw = vh * W / H
        vw, vh = min(vw, canvas_w), min(vh, canvas_h)
        left = max(0.0, min(cx - vw / 2, canvas_w - vw))
        top = max(0.0, min(cy - vh / 2, canvas_h - vh))
        return left, top, vw, vh

    def render_frame(self, scene, timeline, t, duration, frame_idx, shots=None):
        s = self.s
        W, H = s.width, s.height
        canvas_w, canvas_h = W * 1.2, H * 1.2
        progress = t / max(duration, 0.01)
        shots = shots or _single_shot(scene, duration)
        shot = _current_shot(shots, t)
        local = min(1.0, max(0.0, (t - shot["start_seconds"]) /
                             max(shot["end_seconds"] - shot["start_seconds"], 0.01)))
        movements = scene.get("movements") or ["idle"]
        action = shot.get("action") or \
            movements[min(int(progress * len(movements)), len(movements) - 1)]
        placements = self._place_characters(scene, timeline, t, progress, action,
                                            canvas_w, canvas_h)
        view = self._view_rect(scene, shot, local, placements, canvas_w, canvas_h)
        left, top, vw, vh = view
        k = W / vw  # canvas units -> output pixels

        def to_out(x, y):
            return (x - left) * k, (y - top) * k

        out = Image.new("RGBA", (W, H), (0, 0, 0, 255))
        # parallax: far layers follow the camera, near layers stay with the stage
        cam_dx = (left + vw / 2) - canvas_w / 2
        layer_w = canvas_w * 1.25
        slack = (layer_w - canvas_w) / 2
        for layer, speed in [("far", 0.25), ("mid", 0.6), ("near", 1.0)]:
            shift = max(-slack, min(slack, cam_dx * (1.0 - speed)))
            x0 = (canvas_w - layer_w) / 2 + shift
            _blit(out, self._bg_layer(layer), (x0, 0, x0 + layer_w, canvas_h), view, k)
        d = ImageDraw.Draw(out, "RGBA")
        for p in placements:
            sx0, sy0 = to_out(p["x"] - p["w"] / 2 + 6, p["ground_y"] - 4)
            sx1, sy1 = to_out(p["x"] + p["w"] / 2 - 6, p["ground_y"] + 14)
            if sx1 > 0 and sx0 < W and sy0 < H:
                d.ellipse([sx0, sy0, sx1, sy1], fill=(0, 0, 0, 70))
        for p in placements:
            x0 = p["x"] - p["w"] / 2
            _blit(out, p["sprite"], (x0, p["top"], x0 + p["w"], p["top"] + p["h"]), view, k)
        # particles (stage coordinates, projected through the camera)
        rng = random.Random(frame_idx * 7 + scene["scene_number"] * 131)
        d = ImageDraw.Draw(out, "RGBA")
        cw_i, ch_i = int(canvas_w), int(canvas_h)
        effects = [e.lower() for e in (scene.get("effects") or [])]
        if "petals" in effects:
            for i in range(26):
                px, py = to_out((i * 173 + int(t * 60)) % cw_i, (i * 97 + int(t * 90)) % ch_i)
                d.ellipse([px, py, px + 14 * k, py + 9 * k], fill=(250, 180, 205, 200))
        if "rain" in effects:
            for _ in range(70):
                px, py = to_out(rng.randrange(cw_i),
                                (rng.randrange(ch_i) + int(t * 700)) % ch_i)
                d.line([(px, py), (px - 4 * k, py + 22 * k)], fill=(180, 205, 240, 170),
                       width=max(1, round(2 * k)))
        if "fireflies" in effects:
            for i in range(24):
                px, py = to_out(
                    canvas_w * (0.1 + 0.8 * ((i * 37) % 100) / 100) + math.sin(t + i) * 18,
                    canvas_h * (0.4 + 0.4 * ((i * 53) % 100) / 100) + math.cos(t * 1.3 + i) * 12)
                d.ellipse([px, py, px + 7 * k, py + 7 * k], fill=(255, 240, 150, 230))
        if "sparkles" in effects:
            for _ in range(18):
                px, py = to_out(rng.randrange(cw_i), rng.randrange(ch_i // 2))
                r = 8 * k
                width = max(1, round(2 * k))
                d.line([(px - r, py), (px + r, py)], fill=(255, 250, 200, 220), width=width)
                d.line([(px, py - r), (px, py + r)], fill=(255, 250, 200, 220), width=width)
        # gentle vignette
        d.rectangle([0, 0, W, 10], fill=(0, 0, 0, 60))
        d.rectangle([0, H - 10, W, H], fill=(0, 0, 0, 60))
        return out.convert("RGB")

    def render_scene(self, scene, timeline, out_path, work_dir,
                     on_chunk=None, should_stop=None, shots=None) -> Path:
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
            self._render_chunk(scene, timeline, duration, start, end, chunk,
                               shots or _single_shot(scene, duration))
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

    def _render_chunk(self, scene, timeline, duration, start, end, chunk_path, shots):
        fps = self.s.fps
        proc = subprocess.Popen(
            ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
             "-s", f"{self.s.width}x{self.s.height}", "-r", str(fps), "-i", "-",
             "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "veryfast",
             str(chunk_path)], stdin=subprocess.PIPE)
        try:
            for fi in range(start, end):
                frame = self.render_frame(scene, timeline, fi / fps, duration, fi, shots)
                proc.stdin.write(frame.tobytes())
        finally:
            proc.stdin.close()
            proc.wait()
        if proc.returncode != 0:
            raise RuntimeError(f"ffmpeg chunk render failed for {chunk_path}")
