"""Render one scene with rigged 2D characters: staging, acting, camera, effects.

Inputs are the same as the other animators get: the scene, its voice
timeline, storyboard shots and background layers. Every character becomes a
`Character` (its look read from the story) driven by a `Performer` (its
acting, one beat per dialogue line). The camera follows the storyboard:
wide shots show the whole stage, medium and close-up shots frame whoever the
shot is about, with slow push-ins and tracking. Frames go straight to
ffmpeg; the scene video has no sound (assembly adds the mixed audio).
"""
from __future__ import annotations

import hashlib
import math
import random
import re
import subprocess
import wave
from pathlib import Path

import numpy as np
import skia
from PIL import Image

from animation.rig2d.actions import (EMOTION_ACTION, MOVING, Beat, Performer, ease,
                                     parse_action)
from animation.rig2d.design import design_from_profile
from animation.rig2d.rig import Character, fill

GROUND = 0.9            # ground line, as a fraction of the background height
ADULT_HEIGHT = 0.6      # an adult's height in a wide shot, as a fraction of the frame
WALK_SPEED = 0.42       # frame heights per second
RUN_SPEED = 1.05


def _seed(text: str) -> int:
    return int(hashlib.sha256(text.encode()).hexdigest()[:8], 16)


def _to_skia(img: Image.Image) -> skia.Image:
    arr = np.ascontiguousarray(np.asarray(img.convert("RGBA")))
    return skia.Image.fromarray(arr, colorType=skia.kRGBA_8888_ColorType)


def voice_envelope(timeline: list, duration: float, fps: int) -> list:
    """Mouth openness per frame from each line's own voice file (0..1)."""
    n = int(math.ceil(duration * fps)) + 1
    env = np.zeros(n, dtype=np.float32)
    for line in timeline:
        path = line.get("wav")
        if not path or not Path(path).exists():
            continue
        try:
            with wave.open(str(path), "rb") as w:
                rate, ch, width = w.getframerate(), w.getnchannels(), w.getsampwidth()
                raw = w.readframes(w.getnframes())
        except (wave.Error, EOFError):
            continue
        if width != 2:
            continue
        data = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
        if ch > 1:
            data = data.reshape(-1, ch).mean(axis=1)
        hop = max(1, rate // fps)
        frames = len(data) // hop
        if frames == 0:
            continue
        rms = np.sqrt(np.mean(data[:frames * hop].reshape(frames, hop) ** 2, axis=1))
        ref = np.percentile(rms[rms > rms.max() * 0.05], 90) if np.any(rms > 0) else 1.0
        level = np.clip((rms / max(ref, 1.0)) ** 0.7, 0, 1)
        level[level < 0.12] = 0.0
        start = int(float(line["start"]) * fps)
        end = min(n, start + frames)
        env[start:end] = np.maximum(env[start:end], level[:end - start])
    # quick open, slower close, like a real mouth
    out = np.zeros_like(env)
    v = 0.0
    for i, x in enumerate(env):
        v = x if x > v else v * 0.55 + x * 0.45
        out[i] = v
    return out.tolist()


class Stage:
    def __init__(self, settings, profiles: dict, background: dict, scene: dict,
                 timeline: list, duration: float, shots: list | None):
        self.s = settings
        self.W, self.H, self.fps = settings.width, settings.height, settings.fps
        self.scene = scene
        self.timeline = timeline or []
        self.duration = duration
        self.shots = shots or [{"start_seconds": 0.0, "end_seconds": duration,
                                "framing": "wide", "focus": None, "action": "idle",
                                "camera": scene.get("camera", "")}]
        self.paper = getattr(settings, "art_style", "cartoon") == "paper"
        self.title = scene.get("title_card", "")
        if self.paper:
            from animation.rig2d import paper
            self.bw, self.bh = int(self.W * 1.5), int(self.H * 1.2)
            self.ground = self.bh * GROUND
            self.paperset = paper.PaperSet(scene, self.bw, self.bh, self.ground)
            self.grain = paper.grain(self.W, self.H, seed=scene.get("scene_number", 1))
            self.cut = paper.cut_filter(5.0, 12.0)
            self.layers = []
        else:
            self._load_background(background)
        present = [n for n in (scene.get("characters_present") or []) if n in profiles]
        speakers = [l["speaker"] for l in scene.get("dialogue") or [] if l["speaker"] in profiles]
        names = list(dict.fromkeys(present + speakers)) or list(profiles)[:2]
        self.names = names
        self.chars = {n: Character(design_from_profile(profiles[n]["profile"])) for n in names}
        self.scale = {n: ADULT_HEIGHT * self.H * c.design.height / c.standing_height
                      for n, c in self.chars.items()}
        self.envelope = voice_envelope(self.timeline, duration, self.fps)
        self.performers = self._choreograph()
        self.rng = random.Random(_seed(f"fx{scene.get('scene_number')}"))
        self.particles = self._particles()

    # -- background ------------------------------------------------------------
    def _load_background(self, bg: dict):
        layers = (bg or {}).get("layers") or {}
        self.layers = []
        for name, factor in (("far", 0.85), ("mid", 0.93), ("near", 1.0)):
            p = layers.get(name)
            if p and Path(p).exists():
                img = Image.open(p).convert("RGBA")
                if img.getextrema()[3][1] > 0:          # skip fully transparent layers
                    self.layers.append((_to_skia(img), factor))
        if self.layers:
            self.bw, self.bh = self.layers[0][0].width(), self.layers[0][0].height()
        else:
            self.bw, self.bh = int(self.W * 1.5), int(self.H * 1.2)
            sky = Image.new("RGBA", (self.bw, self.bh), (190, 214, 240, 255))
            self.layers = [(_to_skia(sky), 1.0)]
        self.ground = self.bh * GROUND

    # -- choreography ----------------------------------------------------------
    def _line_bounds(self) -> list[tuple[float, float]]:
        if self.shots and len(self.shots) == max(1, len(self.timeline)):
            return [(float(s["start_seconds"]), float(s["end_seconds"])) for s in self.shots]
        if self.timeline:
            starts = [0.0] + [float(l["start"]) for l in self.timeline[1:]]
            ends = starts[1:] + [self.duration]
            return list(zip(starts, ends))
        return [(0.0, self.duration)]

    def _movement_for(self, i: int, n_lines: int) -> tuple[str, int] | None:
        moves = self.scene.get("movements") or []
        if not moves:
            return None
        k = min(i * len(moves) // max(1, n_lines), len(moves) - 1)
        return moves[k], k

    def _choreograph(self) -> dict:
        names, W = self.names, self.W
        n = len(names)
        cx = self.bw / 2
        slots = {nm: cx + (i - (n - 1) / 2) * W * (0.3 if n <= 3 else 0.22)
                 for i, nm in enumerate(names)}
        x = dict(slots)
        lines = self.scene.get("dialogue") or []
        bounds = self._line_bounds()
        beats = {nm: [] for nm in names}
        used_moves = set()
        last_emotion = {nm: "neutral" for nm in names}
        for i, (start, end) in enumerate(bounds):
            line = lines[i] if i < len(lines) else {"speaker": "Narrator", "text": "",
                                                     "emotion": "calm"}
            tl = self.timeline[i] if i < len(self.timeline) else {}
            speaker = line.get("speaker")
            emotion = line.get("emotion", "neutral")
            if speaker in last_emotion:
                last_emotion[speaker] = emotion
            # who does what in this beat
            acts = {}
            explicit = line.get("action")
            if explicit:
                who = [nm for nm in names if nm.lower() in explicit.lower()] or [speaker]
                for nm in who:
                    acts[nm] = (parse_action(explicit), explicit)
            mv = self._movement_for(i, len(bounds))
            if mv and mv[1] not in used_moves:
                text, k = mv
                used_moves.add(k)
                for part in re.split(r"[;,.]| and ", text):
                    act = parse_action(part)
                    if not act:
                        continue
                    who = [nm for nm in names if nm.lower() in part.lower()]
                    if not who:
                        who = [speaker] if speaker in names else names[:1]
                    for nm in who:
                        acts.setdefault(nm, (act, part))
            for nm in names:
                speaking = nm == speaker
                act, text = acts.get(nm, (None, ""))
                if act is None:
                    act = EMOTION_ACTION.get(emotion, "idle") if speaking else "idle"
                    if speaking and act in ("cheer", "gasp", "bounce", "tremble") and i > 0 \
                            and lines[i - 1].get("speaker") == nm \
                            and lines[i - 1].get("emotion") == emotion:
                        act = "idle"            # the same big reaction twice looks robotic
                others = [x[o] for o in names if o != nm]
                face_to = (sum(others) / len(others)) if others else cx
                facing = 0.32 * (1 if face_to >= x[nm] else -1) if others else 0.12
                emo = emotion if speaking else (last_emotion[nm] if last_emotion[nm] in
                                                ("happy", "sad", "angry", "scared") else "neutral")
                b0 = Beat(start, end, act, emo, speaking, tl.get("text", line.get("text", "")),
                          x[nm], x[nm], facing)
                if act in MOVING:
                    target = self._walk_target(nm, text, x, slots, i, beats[nm])
                    from animation.rig2d.gait import speed as gait_speed, style_for
                    leg = self.chars[nm].thigh + self.chars[nm].shin
                    speed = gait_speed(style_for(act, emo), leg) * self.scale[nm]
                    if not beats[nm] and re.search(r"enter|arriv|comes? in|approach", text.lower()):
                        b0.x_from = x[nm] = -self.W * 0.1 if slots[nm] < cx else self.bw + self.W * 0.1
                        target = slots[nm]
                    dist = abs(target - x[nm])
                    walk_t = min(end - start, max(0.8, dist / speed + 0.3))
                    b0.x_from, b0.x_to = x[nm], target
                    if end - start > walk_t + 0.3:
                        b1 = Beat(start + walk_t, end, "idle", emo, speaking, b0.text, target,
                                  target, 0.32 * (1 if target <= cx else -1))
                        b0.end = start + walk_t
                        beats[nm] += [b0, b1]
                    else:
                        beats[nm].append(b0)
                    x[nm] = target
                else:
                    beats[nm].append(b0)
        return {nm: Performer(nm, beats[nm], seed=_seed(nm), envelope=self.envelope,
                              fps=self.fps, scale=self.scale[nm],
                              leg=self.chars[nm].thigh + self.chars[nm].shin)
                for nm in names}

    def _walk_target(self, nm, text, x, slots, i, history) -> float:
        t = (text or "").lower()
        cx = self.bw / 2
        if re.search(r"leave|exit|walks? away|runs? away|flee", t):
            return -self.W * 0.15 if x[nm] < cx else self.bw + self.W * 0.15
        others = [x[o] for o in x if o != nm]
        if others and re.search(r"toward|to (?:him|her|them)|approach|closer|up to", t):
            o = min(others, key=lambda v: abs(v - x[nm]))
            return o - math.copysign(self.W * 0.14, o - x[nm])
        # otherwise cross part of the stage, toward the side with more room
        direction = 1 if x[nm] < cx else -1
        if i % 2:
            direction = -direction
        return max(self.W * 0.35, min(self.bw - self.W * 0.35, x[nm] + direction * self.W * 0.22))

    # -- camera ----------------------------------------------------------------
    def _shot_at(self, t: float) -> dict:
        for s in self.shots:
            if float(s["start_seconds"]) <= t < float(s["end_seconds"]):
                return s
        return self.shots[-1]

    def _camera(self, t: float, xs: dict) -> tuple[float, float, float]:
        """(center x, center y, view height) in background pixels."""
        shot = self._shot_at(t)
        start, end = float(shot["start_seconds"]), float(shot["end_seconds"])
        u = (t - start) / max(0.1, end - start)
        framing = shot.get("framing", "wide")
        focus = shot.get("focus")
        cam = (shot.get("camera") or self.scene.get("camera") or "").lower()
        on_stage = [x for x in xs.values() if -self.W * 0.05 < x < self.bw + self.W * 0.05]
        mid_x = sum(on_stage) / len(on_stage) if on_stage else self.bw / 2
        if framing == "wide" or focus not in xs:
            vh = self.H
            if "push" in cam or "zoom in" in cam or "dolly in" in cam:
                vh *= 1 - 0.12 * ease(u)
            elif "pull" in cam or "zoom out" in cam:
                vh *= 0.88 + 0.12 * ease(u)
            else:
                vh *= 1 - 0.03 * u
            cx = mid_x
            if "pan" in cam:
                cx += (-1 if "left" in cam else 1) * self.W * 0.12 * (ease(u) - 0.5)
            cy = self.ground - vh * (GROUND - 0.5) - vh * 0.04
        else:
            char_h = self.chars[focus].standing_height * self.scale[focus]
            p = self.performers[focus]
            pose, fx = p.pose(t)
            lead = pose.turn * char_h * 0.12          # leave room in front of the face
            if framing == "close-up":
                vh = char_h * 0.62 * (1 - 0.05 * u)
                cy = self.ground - char_h * 0.85
            else:
                vh = char_h * 1.25 * (1 - 0.04 * u)
                cy = self.ground - char_h * 0.66
            cx = fx + lead
        vw = vh * self.W / self.H
        cx = max(vw / 2, min(self.bw - vw / 2, cx))
        cy = max(vh / 2, min(self.bh - vh / 2, cy))
        return cx, cy, vh

    # -- effects -----------------------------------------------------------------
    def _particles(self) -> dict | None:
        fx = " ".join(self.scene.get("effects") or []).lower() + " " + \
             str(self.scene.get("background", "")).lower()
        kinds = [("petal", "petals"), ("sakura", "petals"), ("blossom", "petals"),
                 ("rain", "rain"), ("snow", "snow"), ("firefl", "fireflies"),
                 ("ember", "embers"), ("spark", "sparkles"), ("magic", "sparkles"),
                 ("glow", "sparkles"), ("fox fire", "embers"), ("leaves", "leaves"),
                 ("leaf", "leaves")]
        kind = next((k for w, k in kinds if w in fx), None)
        if not kind:
            return None
        n = {"rain": 220, "snow": 120, "petals": 60, "leaves": 30}.get(kind, 45)
        pts = [(self.rng.random(), self.rng.random(), self.rng.uniform(0.6, 1.4),
                self.rng.uniform(0, 6.28)) for _ in range(n)]
        return {"kind": kind, "pts": pts}

    def _draw_particles(self, canvas, t):
        if not self.particles:
            return
        kind, W, H = self.particles["kind"], self.W, self.H
        for (px, py, sp, ph) in self.particles["pts"]:
            if kind == "rain":
                x = (px * W + t * 120 * sp) % W
                y = (py * H + t * 1400 * sp) % H
                canvas.drawLine(x, y, x - 6, y + 34, skia.Paint(AntiAlias=True, StrokeWidth=2,
                                                                 Color=skia.Color(200, 220, 255, 140)))
                continue
            fall = {"snow": 60, "petals": 90, "leaves": 110}.get(kind, -25)
            x = (px * W + math.sin(t * 0.9 * sp + ph) * 60 + t * 30 * sp) % W
            y = (py * H + t * fall * sp) % H
            if kind in ("petals", "leaves"):
                color = (255, 190, 210) if kind == "petals" else (200, 140, 60)
                canvas.save()
                canvas.translate(x, y)
                canvas.rotate(math.degrees(t * sp + ph))
                canvas.drawOval(skia.Rect(-9 * sp, -5 * sp, 9 * sp, 5 * sp), fill(color, 230))
                canvas.restore()
            elif kind == "snow":
                canvas.drawCircle(x, y, 4 * sp, fill((255, 255, 255), 220))
            else:
                glow = 0.5 + 0.5 * math.sin(t * 3 * sp + ph)
                color = {"fireflies": (230, 255, 140), "embers": (255, 160, 80),
                         "sparkles": (255, 245, 200)}[kind]
                canvas.drawCircle(x, y, 10 * sp, fill(color, int(60 * glow)))
                canvas.drawCircle(x, y, 3.5 * sp, fill(color, int(220 * glow)))

    # -- frame -----------------------------------------------------------------
    def render_frame(self, canvas, t: float):
        W, H = self.W, self.H
        if self.paper:              # stop-motion: 12 drawings a second, camera included
            from animation.rig2d.paper import PAPER_FPS
            t = math.floor(t * PAPER_FPS + 1e-6) / PAPER_FPS
        t_scene = t
        speaker = next((l["speaker"] for l in self.timeline
                        if float(l["start"]) <= t < float(l["end"])), None)
        poses = {}
        for nm, perf in self.performers.items():
            poses[nm] = perf.pose(t)
        xs = {nm: x for nm, (_, x) in poses.items()}
        sx = xs.get(speaker)
        poses = {nm: perf.pose(t, speaker_x=sx if nm != speaker else None)
                 for nm, perf in self.performers.items()}
        cx, cy, vh = self._camera(t, xs)
        zoom = H / vh
        canvas.clear(skia.Color(0, 0, 0))
        if self.paper:
            r, g, b = self.paperset.sky
            canvas.clear(skia.Color(r, g, b))
            canvas.save()
            canvas.translate(W / 2, H / 2)
            canvas.scale(zoom, zoom)
            canvas.translate(-cx, -cy)
            self.paperset.draw(canvas, t_scene, cx, cy)
            canvas.restore()
        for img, factor in self.layers:
            # far layers move less than the camera (parallax)
            lx = self.bw / 2 + (cx - self.bw / 2) * factor
            ly = self.bh / 2 + (cy - self.bh / 2) * factor
            canvas.save()
            canvas.translate(W / 2, H / 2)
            canvas.scale(zoom, zoom)
            canvas.translate(-lx, -ly)
            canvas.drawImageRect(img, skia.Rect(0, 0, self.bw, self.bh),
                                 skia.SamplingOptions(skia.FilterMode.kLinear))
            canvas.restore()
        canvas.save()
        canvas.translate(W / 2, H / 2)
        canvas.scale(zoom, zoom)
        canvas.translate(-cx, -cy)
        order = sorted(self.names, key=lambda nm: (nm == speaker, xs[nm]))
        for nm in order:
            pose, x = poses[nm]
            ch, sc = self.chars[nm], self.scale[nm]
            shadow_w = 150 * sc * ch.design.build * (1 - min(0.5, pose.lift / 400))
            if self.paper:
                canvas.save()
                canvas.translate(x, self.ground)
                canvas.scale(sc, sc)
                canvas.translate(0, -(ch.thigh + ch.shin + 30))
                canvas.saveLayer(None, skia.Paint(ImageFilter=self.cut))
                ch.draw(canvas, pose)
                canvas.restore()
                canvas.restore()
                continue
            canvas.drawOval(skia.Rect(x - shadow_w, self.ground - 14 * sc * 3,
                                      x + shadow_w, self.ground + 14 * sc * 3),
                            fill((20, 20, 40), 60))
            canvas.save()
            canvas.translate(x, self.ground)
            canvas.scale(sc, sc)
            canvas.translate(0, -(ch.thigh + ch.shin + 30))
            ch.draw(canvas, pose)
            canvas.restore()
        canvas.restore()
        self._draw_particles(canvas, t)
        if self.paper:
            from animation.rig2d.paper import title_card
            title_card(canvas, W, H, self.title, t_scene)
            canvas.drawImage(self.grain, 0, 0, skia.SamplingOptions(),
                             skia.Paint(BlendMode=skia.BlendMode.kMultiply))

    def render(self, out_path: str | Path) -> Path:
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        W, H, fps = self.W, self.H, self.fps
        frames = max(1, int(round(self.duration * fps)))
        tmp = out_path.with_suffix(".tmp.mp4")
        proc = subprocess.Popen(
            ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgba",
             "-s", f"{W}x{H}", "-r", str(fps), "-i", "-", "-c:v", "libx264", "-preset",
             "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", str(tmp)],
            stdin=subprocess.PIPE)
        surface = skia.Surface(skia.ImageInfo.Make(W, H, skia.kRGBA_8888_ColorType,
                                                   skia.kPremul_AlphaType))
        canvas = surface.getCanvas()
        buf = np.empty((H, W, 4), dtype=np.uint8)
        try:
            last = None
            for i in range(frames):
                t = i / fps
                if self.paper:
                    from animation.rig2d.paper import PAPER_FPS
                    key = math.floor(t * PAPER_FPS + 1e-6)
                    if key == last:          # same drawing held for this frame
                        proc.stdin.write(buf.tobytes())
                        continue
                    last = key
                self.render_frame(canvas, t)
                surface.readPixels(skia.ImageInfo.Make(W, H, skia.kRGBA_8888_ColorType,
                                                       skia.kPremul_AlphaType), buf, W * 4, 0, 0)
                proc.stdin.write(buf.tobytes())
        finally:
            proc.stdin.close()
        if proc.wait() != 0:
            raise RuntimeError(f"ffmpeg failed while encoding {out_path.name}")
        tmp.replace(out_path)
        return out_path
