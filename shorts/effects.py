"""Timeline-driven comic VFX, drawn procedurally.

Each effect is a `timeline.VfxEvent` (kind, start, end, who/anchor or pos,
scale, rotation, opacity, easing). It pops in with its easing, animates while
alive and fades out over its last 0.25 s. Particles (crumbs, dust) are seeded
per event, so they fall the same way on every render.

Kinds: exclaim, question, anger, steam, sweat, motion_lines, speed_lines,
crumbs, dust, impact, stars, hearts, zzz, symbols, explosion (alias boom).
World effects are drawn inside the camera transform at their anchor (a
character's head / hand / mouth / feet, or a world position); `screen`
effects are drawn over the whole frame.

Layers (`effect_layer`): `front` effects are drawn in the particles/VFX layer
over the characters, `behind` effects (dust puffs by default) in the props
layer just under the characters, `screen` effects over the whole frame. An
event's own `layer` wins over the kind's default.
"""
from __future__ import annotations

import math
import random

import skia

from animation import easing as E

INK = (22, 22, 26)
SCREEN_KINDS = {"speed_lines", "explosion", "boom", "flash"}
KINDS = ["exclaim", "question", "anger", "steam", "sweat", "motion_lines", "speed_lines",
         "crumbs", "dust", "impact", "stars", "hearts", "zzz", "symbols", "explosion", "boom",
         "flash"]


DEFAULT_LAYER = {"dust": "behind", **{k: "screen" for k in SCREEN_KINDS}}


def effect_layer(ev) -> str:
    """front | behind | screen for a VFX event."""
    lay = getattr(ev, "layer", "") or ""
    if lay in ("front", "behind", "screen"):
        return lay
    if ev.anchor == "screen" or (not ev.who and not ev.pos):
        return "screen"
    return DEFAULT_LAYER.get(ev.kind, "front")


def P(c, a=255):
    return skia.Paint(AntiAlias=True, Color=skia.Color(int(c[0]), int(c[1]), int(c[2]),
                                                       int(max(0, min(255, a)))))


def stroke(c, w, a=255):
    return skia.Paint(AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeWidth=w,
                      StrokeCap=skia.Paint.kRound_Cap, StrokeJoin=skia.Paint.kRound_Join,
                      Color=skia.Color(int(c[0]), int(c[1]), int(c[2]), int(max(0, min(255, a)))))


class Effects:
    def __init__(self, typeface: skia.Typeface):
        self.tf = typeface

    def envelope(self, ev, t) -> tuple[float, float]:
        """(pop scale, alpha 0..1) of an effect at time t."""
        u = t - ev.start
        pop = E.get(ev.ease)(u / 0.18) if ev.ease else 1.0
        fade = min(1.0, max(0.0, (ev.end - t) / 0.25))
        return pop, fade * ev.opacity

    def draw(self, c, ev, t, x, y, r, facing: int = 1, screen=(1080, 1920)):
        """Draw `ev` at anchor (x, y) with size unit r (about a head radius)."""
        if not ev.start <= t < ev.end:
            return
        pop, alpha = self.envelope(ev, t)
        if alpha <= 0.01:
            return
        u, life = t - ev.start, max(0.05, ev.end - ev.start)
        r *= ev.scale
        c.save()
        c.translate(x, y)
        if ev.rotation:
            c.rotate(ev.rotation)
        a = 255 * alpha
        k = ev.kind
        rnd = random.Random(ev.seed * 7919 + sum(map(ord, k)))
        if k == "exclaim" or k == "question":
            ch = "!" if k == "exclaim" else "?"
            col = (230, 50, 45) if ch == "!" else (40, 40, 48)
            s = r * 1.5 * pop * (1 + 0.06 * math.sin(u * 14))
            font = skia.Font(self.tf, s)
            w = font.measureText(ch)
            px, py = r * 0.85 * facing - w / 2, -r * 1.05
            c.drawString(ch, px, py, font, stroke((255, 255, 255), s * 0.16, a))
            c.drawString(ch, px, py, font, P(col, a))
        elif k == "anger":                       # the cross-shaped vein
            s = r * 0.3 * pop * (1 + 0.15 * math.sin(u * 20))
            cx, cy = r * 0.85 * facing, -r * 0.95
            for q in range(4):
                ang = q * math.pi / 2 + math.pi / 4
                c.drawLine(cx + math.cos(ang) * s * 0.25, cy + math.sin(ang) * s * 0.25,
                           cx + math.cos(ang) * s, cy + math.sin(ang) * s,
                           stroke((220, 40, 40), s * 0.32, a))
        elif k == "steam":                       # puffs rising from the head
            for q in range(4):
                v = (u * 1.4 + q / 4) % 1
                px = (q - 1.5) * r * 0.35 + math.sin(v * 6 + q) * r * 0.1
                py = -r * (1.0 + v * 1.6)
                c.drawCircle(px, py, r * (0.16 + 0.22 * v), P((245, 245, 245), a * (1 - v)))
                c.drawCircle(px, py, r * (0.16 + 0.22 * v), stroke((150, 150, 160), 3, a * (1 - v)))
        elif k == "sweat":
            for q, (dx, dy) in enumerate(((1.0, -0.3), (-1.05, 0.0))):
                v = (u * 1.2 + q * 0.5) % 1
                px, py = dx * r, dy * r + v * r * 0.6
                drop = skia.Path()
                drop.moveTo(px, py - r * 0.25)
                drop.quadTo(px + r * 0.16, py + r * 0.05, px, py + r * 0.12)
                drop.quadTo(px - r * 0.16, py + r * 0.05, px, py - r * 0.25)
                c.drawPath(drop, P((120, 190, 245), a * (1 - v * 0.6)))
        elif k == "hearts":
            for q in range(3):
                v = (u * 0.5 + q / 3) % 1
                px, py, s = (q - 1) * r * 0.9, -r * (1.2 + v * 1.4), r * 0.28
                heart = skia.Path()
                heart.moveTo(px, py + s)
                heart.cubicTo(px - s * 2, py - s * 0.5, px - s * 0.6, py - s * 1.8, px, py - s * 0.6)
                heart.cubicTo(px + s * 0.6, py - s * 1.8, px + s * 2, py - s * 0.5, px, py + s)
                c.drawPath(heart, P((235, 70, 100), a * (1 - v)))
        elif k == "zzz":
            for q in range(3):
                v = (u * 0.6 + q / 3) % 1
                font = skia.Font(self.tf, r * (0.4 + 0.5 * v))
                c.drawString("Z", r * (0.8 + v * 1.2) * facing, -r * (0.6 + v * 1.6), font,
                             P(INK, a * (1 - v)))
        elif k == "stars":                       # dizzy stars orbiting the head
            for q in range(5):
                ang = u * 5 + q * 2 * math.pi / 5
                px, py = math.cos(ang) * r * 1.15, -r * 1.0 + math.sin(ang) * r * 0.3
                self._star(c, px, py, r * 0.16 * pop, P((250, 205, 50), a))
        elif k == "symbols":                     # grawlix: #@$%!
            font = skia.Font(self.tf, r * 0.55 * pop)
            for q, ch in enumerate("#@$%!"):
                v = (u * 0.8 + q / 5) % 1
                px = (q - 2) * r * 0.45
                py = -r * (1.25 + 0.5 * v) + math.sin(u * 9 + q) * r * 0.08
                c.drawString(ch, px, py, font, P((210, 40, 40), a * (1 - v * 0.5)))
        elif k == "crumbs":                      # particles from the mouth, falling
            for q in range(14):
                t0 = rnd.uniform(0, life * 0.7)
                d = u - t0
                if d < 0 or d > 0.9:
                    continue
                vx = rnd.uniform(-1.0, 1.0) * r * 1.6
                vy = rnd.uniform(-1.6, -0.4) * r
                px, py = vx * d, vy * d + 3.4 * r * d * d
                c.drawCircle(px, py, r * rnd.uniform(0.04, 0.08),
                             P(rnd.choice([(200, 140, 70), (240, 190, 90), (190, 60, 50)]),
                               a * (1 - d / 0.9)))
        elif k == "dust":                        # puffs at the feet
            for q in range(7):
                v = min(1.0, (u / min(life, 0.8)) + q * 0.03)
                ang = math.pi + (q / 6) * math.pi
                px = math.cos(ang) * r * (0.6 + 1.6 * v)
                py = math.sin(ang) * r * 0.25 * v - r * 0.15
                c.drawCircle(px, py, r * (0.18 + 0.3 * v), P((220, 210, 196), a * (1 - v)))
        elif k == "impact":                      # burst lines + ring
            v = E.ease_out_cubic(u / 0.35)
            for q in range(12):
                ang = q * math.pi / 6 + 0.2
                r0, r1 = r * (0.5 + 0.9 * v), r * (0.9 + 1.4 * v)
                c.drawLine(math.cos(ang) * r0, math.sin(ang) * r0, math.cos(ang) * r1,
                           math.sin(ang) * r1, stroke((255, 220, 60), r * 0.12, a * (1 - v * 0.6)))
            c.drawCircle(0, 0, r * (0.4 + 1.3 * v), stroke((255, 255, 255), r * 0.1, a * (1 - v)))
        elif k == "motion_lines":                # streaks behind a moving character
            for q in range(5):
                yy = (q - 2) * r * 0.45
                ln = r * (1.2 + 0.4 * math.sin(u * 20 + q))
                c.drawLine(-facing * r * 0.9, yy, -facing * (r * 0.9 + ln), yy,
                           stroke(INK, r * 0.06, a * 0.6))
        elif k == "speed_lines":
            W, H = screen
            R = math.hypot(W, H) * 0.6
            rr = random.Random(int(t * 12) + ev.seed)
            paint = stroke((30, 30, 30), 6, a * 0.6)
            for _ in range(36):
                ang = rr.uniform(0, 2 * math.pi)
                r0 = R * rr.uniform(0.62, 0.8)
                c.drawLine(math.cos(ang) * r0, math.sin(ang) * r0, math.cos(ang) * R,
                           math.sin(ang) * R, paint)
        elif k in ("explosion", "boom"):
            s = E.ease_out_back(u / 0.15) * (1 + 0.04 * math.sin(u * 30))
            c.rotate(-8)
            c.scale(s, s)
            burst = skia.Path()
            for q in range(24):
                ang = q * math.pi / 12
                rr = 330 if q % 2 == 0 else 220
                (burst.moveTo if q == 0 else burst.lineTo)(math.cos(ang) * rr, math.sin(ang) * rr * 0.7)
            burst.close()
            c.drawPath(burst, P((255, 214, 60), a))
            c.drawPath(burst, stroke(INK, 10, a))
            font = skia.Font(self.tf, 120)
            word = "BOOM!"
            c.drawString(word, -font.measureText(word) / 2, 42, font, P((220, 50, 40), a))
        elif k == "flash":
            W, H = screen
            c.drawRect(skia.Rect(-W, -H, W, H), P((255, 255, 255), a * (1 - E.ease_out_cubic(u / 0.3))))
        c.restore()

    @staticmethod
    def _star(c, x, y, s, paint):
        path = skia.Path()
        for q in range(10):
            ang = -math.pi / 2 + q * math.pi / 5
            rr = s if q % 2 == 0 else s * 0.45
            (path.moveTo if q == 0 else path.lineTo)(x + math.cos(ang) * rr, y + math.sin(ang) * rr)
        path.close()
        c.drawPath(path, paint)
