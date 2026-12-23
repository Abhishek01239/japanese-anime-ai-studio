"""Turn a skit into a finished vertical Short (1080x1920 MP4 with sound).

Each beat of the skit becomes acting for every stickman (via `Performer`, so
walks and runs plant their feet), a camera framing, effects, a caption, sound
effects and, for lines with `say`, a voice with lip-sync and a speech bubble.
"""
from __future__ import annotations

import hashlib
import math
import random
import subprocess
import wave
from pathlib import Path

import numpy as np
import skia

from animation.rig2d.actions import MOVING, Beat, Performer, ease
from animation.rig2d.design import Design
from animation.rig2d.gait import speed as gait_speed, style_for
from animation.rig2d.stage import voice_envelope
from animation.rig2d.stick import INK, StickFigure, ink, speed_lines, white
from shorts import sfx as SFX
from shorts.sets import FLOOR_LINE, paint_set

FONT = "DejaVu Sans"
CAPTION_FONT = "DejaVu Serif"


def _seed(text: str) -> int:
    return int(hashlib.sha256(text.encode()).hexdigest()[:8], 16)


def P(c, a=255):
    return skia.Paint(AntiAlias=True, Color=skia.Color(int(c[0]), int(c[1]), int(c[2]), a))


def wrap(text, font, max_w):
    words, lines, cur = text.split(), [], ""
    for w in words:
        test = (cur + " " + w).strip()
        if font.measureText(test) <= max_w or not cur:
            cur = test
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


class Short:
    def __init__(self, skit: dict, settings=None, work_dir: str | Path = ".",
                 width: int = 1080, height: int = 1920, fps: int = 30, voices: bool = True):
        self.skit, self.s = skit, settings
        self.W, self.H, self.fps = width, height, fps
        self.work = Path(work_dir)
        self.work.mkdir(parents=True, exist_ok=True)
        self.rng = random.Random(_seed(skit["title"]))
        self.tf = skia.Typeface(FONT, skia.FontStyle.Bold())
        self.names = [c["name"] for c in skit["characters"]]
        self.chars = {c["name"]: StickFigure(Design(name=c["name"]), look=c.get("look", ""))
                      for c in skit["characters"]}
        # world: a little wider than the frame so people can walk in and out
        self.BW, self.BH = int(width * 1.9), int(height * 1.1)
        self.ground = self.BH * FLOOR_LINE + (self.BH * (1 - FLOOR_LINE)) * 0.3
        base_h = 0.47 * height
        self.scale = {}
        for i, n in enumerate(self.names):
            ch = self.chars[n]
            self.scale[n] = base_h * (1.0 + 0.05 * ((_seed(n) % 5) - 2) / 2) / ch.standing_height
        self.lines = self._voice_lines() if voices else {}
        self._time_beats()
        self.envelope = voice_envelope(list(self.lines.values()), self.duration, fps)
        self.performers = self._choreograph()
        self.set_img = paint_set(skit["location"], self.BW, self.BH, _seed(skit["title"]))

    # -- voices --------------------------------------------------------------------
    def _voice_lines(self) -> dict:
        """{(beat, who): {wav, seconds}} for every line with `say` (Kokoro/Piper)."""
        out = {}
        try:
            from audio.tts_engine import TTSEngine, wav_duration
            from audio.voice_manager import assign_voice
            tts = TTSEngine(self.s.piper_voice_dir, provider=self.s.tts_provider,
                            kokoro_model_dir=getattr(self.s, "kokoro_model_dir", "models/kokoro"))
        except Exception as e:  # noqa: BLE001 - voices are optional
            print(f"[shorts] no TTS ({e}); lines shown as bubbles only", flush=True)
            return out
        for bi, beat in enumerate(self.skit["beats"]):
            for a in beat["actions"]:
                if not a["say"]:
                    continue
                look = next((c.get("look", "") for c in self.skit["characters"]
                             if c["name"] == a["who"]), "")
                profile = {"name": a["who"], "slug": a["who"].lower(),
                           "gender_presentation": "female" if any(
                               k in look for k in ("long hair", "bow")) else "male"}
                wav = self.work / f"line{bi}_{a['who']}.wav"
                try:
                    tts.synthesize(a["say"], wav, assign_voice(profile), emotion=a["emotion"])
                    out[(bi, a["who"])] = {"wav": str(wav), "seconds": wav_duration(wav),
                                           "speaker": a["who"], "text": a["say"]}
                except Exception as e:  # noqa: BLE001
                    print(f"[shorts] voice failed for {a['who']}: {e}", flush=True)
        return out

    def _time_beats(self):
        t = 0.0
        self.starts = []
        for bi, beat in enumerate(self.skit["beats"]):
            need = max([l["seconds"] + 0.5 for (b, _), l in self.lines.items() if b == bi] or [0])
            beat["seconds"] = max(beat["seconds"], need)
            self.starts.append(t)
            for (b, who), l in self.lines.items():
                if b == bi:
                    l["start"], l["end"] = t + 0.15, t + 0.15 + l["seconds"]
            t += beat["seconds"]
        self.duration = t

    # -- acting --------------------------------------------------------------------
    def _spot(self, name: str) -> float:
        c, W = self.BW / 2, self.W
        return {"left": c - 0.34 * W, "center": c, "right": c + 0.34 * W,
                "offscreen_left": c - 0.92 * W, "offscreen_right": c + 0.92 * W}.get(name, c)

    def _free_spot(self, target: float, taken: list[float]) -> float:
        """The place nearest `target` that is not inside anyone else (on screen)."""
        gap = 0.3 * self.W
        on = [t for t in taken if abs(t - self.BW / 2) < 0.6 * self.W]
        if all(abs(t - target) >= gap for t in on):
            return target
        cands = [self.BW / 2 + k * 0.17 * self.W for k in range(-3, 4)]
        free = [c for c in cands if all(abs(t - c) >= gap for t in on)]
        if not free:
            return target
        return min(free, key=lambda c: abs(c - target))

    def _choreograph(self) -> dict:
        # a character whose first action is walking/running in from somewhere starts
        # off screen (on the side nearer to where they go); the rest share the stage
        first_act = {}
        for beat in self.skit["beats"]:
            for a in beat["actions"]:
                if a["who"] not in first_act and a["do"] != "idle":
                    first_act[a["who"]] = a
        entering = [nm for nm in self.names
                    if first_act.get(nm, {}).get("do") in MOVING and first_act[nm]["to"]
                    and not first_act[nm]["to"].startswith("offscreen")]
        if len(entering) == len(self.names):     # somebody has to be there already
            entering = entering[1:] if len(self.names) > 1 else entering
        onstage = [nm for nm in self.names if nm not in entering]
        homes = {0: [], 1: ["center"], 2: ["left", "right"], 3: ["left", "center", "right"]}
        x = {nm: self._spot(h) for nm, h in zip(onstage, homes[len(onstage)])}
        for nm in entering:
            target = self._spot(first_act[nm]["to"])
            x[nm] = self._spot("offscreen_left" if target <= self.BW / 2 + 1 else "offscreen_right")
        self.props = {nm: [] for nm in self.names}    # (start, end, prop, take_at)
        beats = {nm: [] for nm in self.names}
        emotion = {nm: "neutral" for nm in self.names}
        prop = {nm: "" for nm in self.names}
        for bi, beat in enumerate(self.skit["beats"]):
            start = self.starts[bi]
            end = start + beat["seconds"]
            acts = {a["who"]: a for a in beat["actions"]}
            focus = beat["focus"] or (beat["actions"][0]["who"] if beat["actions"] else None)
            for nm in self.names:
                a = acts.get(nm)
                act = a["do"] if a else "idle"
                if a:
                    emotion[nm] = a["emotion"]
                    if a["prop"]:
                        prop[nm] = "" if a["prop"] == "none" else a["prop"]
                others = [x[o] for o in self.names if o != nm]
                look_x = x.get(focus) if focus and focus != nm else (
                    sum(others) / len(others) if others else None)
                facing = 0.35 * (1 if (look_x or self.BW / 2) >= x[nm] else -1) \
                    if look_x is not None else 0.1
                speaking = bool(a and a["say"])
                line = self.lines.get((bi, nm))
                b0 = Beat(start, end, act, emotion[nm], speaking, a["say"] if a else "",
                          x[nm], x[nm], facing)
                take_at = start + 0.55 * beat["seconds"] if act == "take" else None
                self.props[nm].append((start, end, prop[nm], take_at))
                if act in MOVING:
                    target = self._spot(a["to"]) if a["to"] else x[nm]
                    if abs(target - x[nm]) < 50:      # moving "to" where you are: cross over
                        target = self._spot("right" if x[nm] <= self.BW / 2 else "left")
                    target = self._free_spot(target, [x[o] for o in self.names if o != nm])
                    leg = self.chars[nm].thigh + self.chars[nm].shin
                    v = gait_speed(style_for(act, emotion[nm]), leg) * self.scale[nm]
                    walk_t = min(end - start, max(0.6, abs(target - x[nm]) / v + 0.3))
                    b0.x_to = target
                    if act == "run" and end - start > walk_t * 1.8:
                        # running around: zip back and forth for the whole beat
                        legs, t0, here, there = [], start, x[nm], target
                        while end - t0 > 0.5:
                            seg = min(walk_t, end - t0)
                            legs.append(Beat(t0, t0 + seg, "run", emotion[nm], speaking, b0.text,
                                             here, there, facing))
                            t0 += seg
                            here, there = there, here
                        legs[-1].end = end
                        beats[nm] += legs
                        x[nm] = legs[-1].x_to
                        continue
                    if end - start > walk_t + 0.25:
                        b0.end = start + walk_t
                        beats[nm] += [b0, Beat(start + walk_t, end, "idle", emotion[nm], speaking,
                                               b0.text, target, target,
                                               0.35 * (1 if target <= self.BW / 2 else -1))]
                    else:
                        beats[nm].append(b0)
                    x[nm] = target
                else:
                    beats[nm].append(b0)
                if line:
                    b0.start_line = line["start"]
        return {nm: Performer(nm, beats[nm], seed=_seed(nm), envelope=self.envelope,
                              fps=self.fps, scale=self.scale[nm],
                              leg=self.chars[nm].thigh + self.chars[nm].shin)
                for nm in self.names}

    def _beat_at(self, t):
        for i in range(len(self.starts) - 1, -1, -1):
            if t >= self.starts[i]:
                return i
        return 0

    def _prop_at(self, nm, t):
        for start, end, prop, take_at in self.props[nm]:
            if start <= t < end:
                if take_at is not None and t < take_at:
                    # before the grab: whatever was held in the previous beat
                    prev = [p for s, e, p, _ in self.props[nm] if e <= start]
                    return prev[-1] if prev and prev[-1] != prop else ""
                return prop
        return self.props[nm][-1][2] if self.props[nm] else ""

    # -- camera --------------------------------------------------------------------
    def _char_box(self, nm, x):
        h = self.chars[nm].standing_height * self.scale[nm]
        return x, self.ground - h, h

    def _camera(self, t, xs) -> tuple[float, float, float, float]:
        """Hard cut when the shot changes; a smooth glide when it continues."""
        bi = self._beat_at(t)
        target = self._camera_target(t, xs, bi)
        u = t - self.starts[bi]
        if bi > 0 and u < 0.45:
            a, b = self.skit["beats"][bi - 1], self.skit["beats"][bi]
            same = a["camera"] == b["camera"] and a["camera"] != "punch" and (
                a["camera"] == "wide" or (a["focus"] or "") == (b["focus"] or ""))
            if same:
                prev = self._camera_target(t, xs, bi - 1, at_end=True)
                w = ease(u / 0.45)
                return tuple(p + (q - p) * w for p, q in zip(prev, target))
        return target

    def _camera_target(self, t, xs, bi, at_end=False):
        beat = self.skit["beats"][bi]
        u = 1.0 if at_end else (t - self.starts[bi]) / max(0.1, beat["seconds"])
        cam = beat["camera"]
        focus = beat["focus"] or (beat["actions"][0]["who"] if beat["actions"] else None)
        shake = 0.0
        on = [v for v in xs.values() if abs(v - self.BW / 2) < self.W * 0.75]
        mid = sum(on) / len(on) if on else self.BW / 2
        if cam == "wide" or focus not in xs:
            zoom = 1.0 + 0.04 * u
            cx = mid
            cy = self.ground - (0.78 * self.H - self.H / 2)
        else:
            x, top, h = self._char_box(focus, xs[focus])
            lead = self.performers[focus].pose(t)[0].turn * h * 0.1
            if cam == "punch" and at_end:
                zoom, cy = 2.1, top + h * 0.2
            elif cam == "close":
                zoom, cy = 2.1 * (1 + 0.04 * u), top + h * 0.17
            elif cam == "punch":
                k = ease(min(1.0, (t - self.starts[bi]) / 0.18))
                zoom, cy = 1.1 + 1.0 * k, top + h * (0.45 - 0.25 * k)
                shake = 14 * max(0.0, 1 - (t - self.starts[bi]) / 0.5)
            else:
                zoom, cy = 1.45 * (1 + 0.03 * u), top + h * 0.3
            cx = x + lead
        vw, vh = self.W / zoom, self.H / zoom
        cx = max(vw / 2, min(self.BW - vw / 2, cx))
        cy = max(vh / 2, min(self.BH - vh / 2, cy))
        if shake:
            cx += math.sin(t * 97) * shake / zoom
            cy += math.cos(t * 83) * shake / zoom
        return cx, cy, zoom, shake

    # -- drawing helpers ---------------------------------------------------------
    def _caption(self, c, text):
        if not text:
            return
        font = skia.Font(skia.Typeface(CAPTION_FONT, skia.FontStyle.Bold()), 58)
        lines = wrap(text, font, self.W * 0.8)
        lh = 74
        w = max(font.measureText(l) for l in lines) + 60
        top = 230
        r = skia.Rect(self.W / 2 - w / 2, top, self.W / 2 + w / 2, top + lh * len(lines) + 34)
        c.drawRoundRect(r, 30, 30, P((255, 255, 255), 245))
        for i, l in enumerate(lines):
            c.drawString(l, self.W / 2 - font.measureText(l) / 2, top + 72 + i * lh, font, P(INK))

    def _bubble(self, c, x, y, text, zoom):
        font = skia.Font(self.tf, 52 / zoom)
        lines = wrap(text, font, 600 / zoom)
        lh = 64 / zoom
        w = max(font.measureText(l) for l in lines) + 50 / zoom
        h = lh * len(lines) + 34 / zoom
        r = skia.Rect(x - w / 2, y - h, x + w / 2, y)
        c.drawRoundRect(r, 24 / zoom, 24 / zoom, white())
        c.drawRoundRect(r, 24 / zoom, 24 / zoom, ink(6 / zoom))
        tail = skia.Path()
        tail.moveTo(x - 20 / zoom, y - 2 / zoom)
        tail.lineTo(x, y + 40 / zoom)
        tail.lineTo(x + 20 / zoom, y - 2 / zoom)
        c.drawPath(tail, white())
        c.drawLine(x - 20 / zoom, y, x, y + 40 / zoom, ink(6 / zoom))
        c.drawLine(x + 20 / zoom, y, x, y + 40 / zoom, ink(6 / zoom))
        for i, l in enumerate(lines):
            c.drawString(l, x - font.measureText(l) / 2, y - h + 17 / zoom + (i + 0.8) * lh,
                         font, P(INK))

    def _effect(self, c, kind, x, top, h, t, u):
        r = h * 0.16                                   # about a head radius
        hx, hy = x, top + r
        f = skia.Font(self.tf, r * 0.9)
        if kind == "zzz":
            for k in range(3):
                v = (t * 0.6 + k / 3) % 1
                c.drawString("Z", hx + r * (0.8 + v * 1.2), hy - r * (0.6 + v * 1.6),
                             skia.Font(self.tf, r * (0.4 + 0.5 * v)), P(INK, int(255 * (1 - v))))
        elif kind == "sweat":
            for k, (dx, dy) in enumerate(((1.0, -0.3), (-1.05, 0.0))):
                v = (t * 1.2 + k * 0.5) % 1
                px, py = hx + dx * r, hy + dy * r + v * r * 0.6
                drop = skia.Path()
                drop.moveTo(px, py - r * 0.25)
                drop.quadTo(px + r * 0.16, py + r * 0.05, px, py + r * 0.12)
                drop.quadTo(px - r * 0.16, py + r * 0.05, px, py - r * 0.25)
                c.drawPath(drop, P((120, 190, 245), int(255 * (1 - v * 0.6))))
        elif kind == "hearts":
            for k in range(3):
                v = (t * 0.5 + k / 3) % 1
                px, py, s = hx + (k - 1) * r * 0.9, hy - r * (1.2 + v * 1.4), r * 0.28
                heart = skia.Path()
                heart.moveTo(px, py + s)
                heart.cubicTo(px - s * 2, py - s * 0.5, px - s * 0.6, py - s * 1.8, px, py - s * 0.6)
                heart.cubicTo(px + s * 0.6, py - s * 1.8, px + s * 2, py - s * 0.5, px, py + s)
                c.drawPath(heart, P((235, 70, 100), int(255 * (1 - v))))
        elif kind == "anger":
            px, py, s = hx + r * 0.8, hy - r * 0.8, r * 0.35 * (1 + 0.15 * math.sin(t * 20))
            paint = skia.Paint(AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeWidth=s * 0.3,
                               Color=skia.Color(220, 40, 40), StrokeCap=skia.Paint.kRound_Cap)
            for a in range(4):
                ang = a * math.pi / 2 + math.pi / 4
                c.drawLine(px + math.cos(ang) * s * 0.3, py + math.sin(ang) * s * 0.3,
                           px + math.cos(ang) * s, py + math.sin(ang) * s, paint)
        elif kind in ("question", "exclaim"):
            pop = min(1.0, u * 6)
            ch = "?" if kind == "question" else "!"
            big = skia.Font(self.tf, r * 1.4 * pop)
            c.drawString(ch, hx + r * 0.7, hy - r * 1.1, big, P((230, 60, 50) if ch == "!" else INK))
        elif kind == "stars":
            for k in range(4):
                a = t * 4 + k * math.pi / 2
                px, py = hx + math.cos(a) * r * 1.1, hy - r * 1.05 + math.sin(a) * r * 0.3
                c.drawCircle(px, py, r * 0.12, P((250, 210, 60)))

    def _boom(self, c, u, word="BOOM!"):
        if u > 0.6:
            return
        k = ease(min(1.0, u / 0.12))
        c.save()
        c.translate(self.W / 2, self.H * 0.62)
        c.rotate(-8)
        c.scale(k, k)
        burst = skia.Path()
        for i in range(24):
            a = i * math.pi / 12
            rr = 330 if i % 2 == 0 else 220
            (burst.moveTo if i == 0 else burst.lineTo)(math.cos(a) * rr, math.sin(a) * rr * 0.7)
        burst.close()
        c.drawPath(burst, P((255, 214, 60)))
        c.drawPath(burst, ink(10))
        font = skia.Font(skia.Typeface(FONT, skia.FontStyle.Bold()), 120)
        c.drawString(word, -font.measureText(word) / 2, 42, font, P((220, 50, 40)))
        c.restore()

    def _draw_char(self, c, ch, pose, x, sc):
        c.save()
        c.translate(x, self.ground)
        c.scale(sc, sc)
        c.translate(0, -(ch.thigh + ch.shin + 12))
        ch.draw(c, pose)
        c.restore()

    def _vignette(self, c):
        if not hasattr(self, "_vig"):
            g = skia.GradientShader.MakeRadial(
                (self.W / 2, self.H * 0.48), self.H * 0.72,
                [skia.Color(0, 0, 0, 0), skia.Color(0, 0, 0, 0), skia.Color(40, 20, 10, 70)],
                [0.0, 0.62, 1.0])
            self._vig = skia.Paint(Shader=g)
        c.drawRect(skia.Rect(0, 0, self.W, self.H), self._vig)

    # -- frames ----------------------------------------------------------------------
    def frame(self, c, t):
        bi = self._beat_at(t)
        beat = self.skit["beats"][bi]
        u = t - self.starts[bi]
        speaker = next((l["speaker"] for l in self.lines.values()
                        if l["start"] <= t < l["end"]), None)
        raw = {nm: p.pose(t) for nm, p in self.performers.items()}
        xs = {nm: x for nm, (_, x) in raw.items()}
        sx = xs.get(speaker)
        poses = {nm: p.pose(t, speaker_x=sx if nm != speaker else None)
                 for nm, p in self.performers.items()}
        cx, cy, zoom, shake = self._camera(t, xs)
        c.clear(skia.ColorWHITE)
        c.save()
        c.translate(self.W / 2, self.H / 2)
        c.scale(zoom, zoom)
        c.translate(-cx, -cy)
        c.drawImage(self.set_img, 0, 0)
        focus = beat["focus"] or (beat["actions"][0]["who"] if beat["actions"] else None)
        order = sorted(self.names, key=lambda n: (n == focus, xs[n]))
        for nm in order:
            pose, x = poses[nm]
            ch, sc = self.chars[nm], self.scale[nm]
            ch.props = {}
            prop = self._prop_at(nm, t)
            if prop:
                ch.props = {"l" if pose.turn > 0.05 else "r": prop}   # near hand
            ch.hair_up = 1.0 if pose.emotion == "hyper" else 0.0
            ch.mug_tilt = 0.0
            cur = self.performers[nm].beats[self.performers[nm].beat_at(t)]
            if cur.action == "drink":
                ch.mug_tilt = -(1 if pose.turn >= 0 else -1) * 45 * ease((t - cur.start - 0.3) / 0.5)
            shadow = 120 * sc * (1 - min(0.5, pose.lift / 400))
            sp = P((50, 35, 25), int(70 * (1 - min(0.6, pose.lift / 300))))
            sp.setMaskFilter(skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, 10))
            c.drawOval(skia.Rect(x - shadow, self.ground - 16, x + shadow, self.ground + 16), sp)
            ch.boil = int(t * 8) + 1 + (_seed(nm) % 97)
            prev_x = self.performers[nm].x_at(max(0.0, t - 0.12))
            vx = (x - prev_x) / 0.12 / max(1e-6, sc)          # character units per second
            ch.hair_swing = max(-1.0, min(1.0, -vx / 1600))
            if cur.action == "run":                          # motion smear: faint ghosts
                for k, alpha in ((1, 55),):
                    gp, gx = self.performers[nm].pose(max(0.0, t - k / self.fps))
                    c.saveLayer(None, skia.Paint(Alpha=alpha))
                    self._draw_char(c, ch, gp, gx, sc)
                    c.restore()
            self._draw_char(c, ch, pose, x, sc)
            if cur.action == "run" and beat["effect"] in ("dust", "speed_lines", "none"):
                d = 1 if cur.x_to >= cur.x_from else -1
                for k in range(5):
                    v = (t * 2.5 + k / 5) % 1
                    c.drawCircle(x - d * (60 + v * 260) * sc * 1.2, self.ground - 20 - v * 50,
                                 (24 + v * 36), P((215, 205, 195), int(170 * (1 - v))))
        # effects attached to the focus character, and speech bubbles
        if focus in xs:
            x, top, h = self._char_box(focus, xs[focus])
            top -= poses[focus][0].lift * self.scale[focus]
            if beat["effect"] in ("zzz", "sweat", "hearts", "anger", "question", "exclaim", "stars"):
                self._effect(c, beat["effect"], x, top, h, t, u)
        c.restore()
        for line in self.lines.values():
            if line["start"] - 0.1 <= t < line["end"] + 0.4:
                x, top, h = self._char_box(line["speaker"], xs[line["speaker"]])
                sx_, sy_ = (x - cx) * zoom + self.W / 2, (top - 30 - cy) * zoom + self.H / 2
                sx_ = max(300, min(self.W - 300, sx_))
                bottom_min = 420 + 56 * 2 + 60      # keep clear of the caption
                self._bubble(c, sx_, max(bottom_min, sy_), line["text"], 1.0)
        self._vignette(c)
        if beat["effect"] == "speed_lines" or (beat["camera"] == "punch" and u < 0.6):
            speed_lines(c, self.W, self.H, t, 1.0 if beat["camera"] == "punch" else 0.6,
                        center=(self.W / 2, self.H * 0.45))
        if beat["effect"] == "boom":
            self._boom(c, u)
        self._caption(c, beat["caption"])

    # -- sound -----------------------------------------------------------------------
    def soundtrack(self, path):
        rate = SFX.RATE
        n = int(self.duration * rate) + rate
        mix = np.zeros(n)
        rng = np.random.default_rng(_seed(self.skit["title"]))
        mix[:int(self.duration * rate)] += 0.55 * SFX.music(self.duration, _seed(self.skit["title"]))

        def put(t0, x, gain=1.0):
            i = int(t0 * rate)
            x = x[:max(0, n - i)]
            mix[i:i + len(x)] += gain * x
        for bi, beat in enumerate(self.skit["beats"]):
            if beat["sfx"] != "none":
                delay = 0.3 if beat["sfx"] == "slurp" else 0.0
                put(self.starts[bi] + delay, SFX.make(beat["sfx"], rng))
            for a in beat["actions"]:
                if a["do"] in ("run",) and beat["sfx"] != "whoosh":
                    put(self.starts[bi], SFX.make("whoosh", rng), 0.6)
        for line in self.lines.values():
            with wave.open(line["wav"], "rb") as w:
                data = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32)
                if w.getnchannels() > 1:
                    data = data.reshape(-1, w.getnchannels()).mean(axis=1)
                src_rate = w.getframerate()
            data /= 32768.0
            if src_rate != rate:
                idx = np.arange(0, len(data), src_rate / rate)
                data = np.interp(idx, np.arange(len(data)), data)
            # duck the music under the voice
            i0, i1 = int(line["start"] * rate), int(line["end"] * rate)
            mix[i0:i1] *= 0.6
            put(line["start"], data, 1.3)
        mix = mix[:int(self.duration * rate)]
        peak = np.abs(mix).max() or 1.0
        mix = mix / max(1.0, peak / 0.95)
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes((mix * 32000).astype(np.int16).tobytes())

    def render(self, out_path) -> Path:
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        wav = self.work / "soundtrack.wav"
        self.soundtrack(wav)
        W, H = self.W, self.H
        proc = subprocess.Popen(
            ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgba",
             "-s", f"{W}x{H}", "-r", str(self.fps), "-i", "-", "-i", str(wav),
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart",
             str(out_path)], stdin=subprocess.PIPE)
        info = skia.ImageInfo.Make(W, H, skia.kRGBA_8888_ColorType, skia.kPremul_AlphaType)
        surf = skia.Surface(info)
        buf = np.empty((H, W, 4), np.uint8)
        try:
            for i in range(int(round(self.duration * self.fps))):
                self.frame(surf.getCanvas(), i / self.fps)
                surf.readPixels(info, buf, W * 4, 0, 0)
                proc.stdin.write(buf.tobytes())
        finally:
            proc.stdin.close()
        if proc.wait() != 0:
            raise RuntimeError("ffmpeg failed while encoding the Short")
        return out_path
