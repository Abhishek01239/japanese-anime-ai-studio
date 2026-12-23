"""Paper cut-out look: every piece looks cut from coloured paper.

Characters get a thin white cut edge and a soft drop shadow, as if laid on
the page; scenery is built from separate paper pieces (sky, sun or moon,
clouds, hills, trees, buildings) that pop onto the stage at the start of a
scene; a paper grain is printed over the whole frame. Poses are held for two
frames (12 drawings a second), like stop-motion paper animation.
"""
from __future__ import annotations

import hashlib
import math
import random

import numpy as np
import skia

PAPER_FPS = 12


def _rgb(c, a=255):
    return skia.Color(int(c[0]), int(c[1]), int(c[2]), a)


def cut_filter(edge: float = 5.0, shadow: float = 9.0) -> skia.ImageFilter:
    """White cut edge around the drawing, then a soft shadow under it."""
    outline = skia.ImageFilters.ColorFilter(
        skia.ColorFilters.Blend(skia.ColorWHITE, skia.BlendMode.kSrcIn),
        skia.ImageFilters.Dilate(edge, edge))
    cut = skia.ImageFilters.Merge([outline, None])
    return skia.ImageFilters.DropShadow(shadow * 0.5, shadow * 0.8, shadow, shadow,
                                        skia.Color(30, 20, 10, 110), cut)


def wobble(points, rng, amount=6.0, step=40.0):
    """Hand-cut edge: subdivide a polygon and jitter it a little."""
    out = []
    n = len(points)
    for i in range(n):
        (x0, y0), (x1, y1) = points[i], points[(i + 1) % n]
        seg = max(1, int(math.hypot(x1 - x0, y1 - y0) / step))
        for k in range(seg):
            u = k / seg
            out.append((x0 + (x1 - x0) * u + rng.uniform(-amount, amount),
                        y0 + (y1 - y0) * u + rng.uniform(-amount, amount)))
    path = skia.Path()
    path.moveTo(*out[0])
    for p in out[1:]:
        path.lineTo(*p)
    path.close()
    return path


def grain(w: int, h: int, seed: int = 7) -> skia.Image:
    """Paper fibre texture, used with multiply over the frame."""
    rng = np.random.default_rng(seed)
    small = rng.normal(0, 1, (h // 2 + 1, w // 2 + 1)).astype(np.float32)
    fine = np.kron(small, np.ones((2, 2), np.float32))[:h, :w]
    fibres = rng.normal(0, 1, (h, w)).astype(np.float32)
    v = 244 + fine * 5 + fibres * 3
    v = np.clip(v, 215, 255).astype(np.uint8)
    rgba = np.dstack([v, v, (v.astype(np.int16) - 4).clip(0, 255).astype(np.uint8),
                      np.full_like(v, 255)])
    return skia.Image.fromarray(np.ascontiguousarray(rgba), colorType=skia.kRGBA_8888_ColorType)


class Piece:
    """One paper cut-out, pre-rendered with its edge and shadow."""

    def __init__(self, draw, bounds, x, y, delay=0.0, depth=1.0, edge=5.0, shadow=10.0):
        l, t, r, b = bounds
        pad = int(edge + shadow * 2 + 6)
        w, h = int(r - l) + 2 * pad, int(b - t) + 2 * pad
        surf = skia.Surface(w, h)
        c = surf.getCanvas()
        c.clear(skia.ColorTRANSPARENT)
        c.saveLayer(None, skia.Paint(ImageFilter=cut_filter(edge, shadow)))
        c.translate(pad - l, pad - t)
        draw(c)
        c.restore()
        self.img = surf.makeImageSnapshot()
        self.ox, self.oy = l - pad, t - pad        # image offset from the anchor
        self.x, self.y = x, y                      # anchor (bottom centre) on the stage
        self.delay, self.depth = delay, depth

    def draw(self, canvas, t):
        u = (t - self.delay) / 0.45
        if u <= 0:
            return
        # pop on: overshoot then settle, with a little twist
        s = 1.0 if u >= 1 else 1 + math.sin(u * math.pi) * 0.12 - (1 - u) ** 3
        rot = 0.0 if u >= 1 else (1 - u) * 6
        canvas.save()
        canvas.translate(self.x, self.y)
        canvas.rotate(rot)
        canvas.scale(max(0.01, s), max(0.01, s))
        canvas.drawImage(self.img, self.ox, self.oy)
        canvas.restore()


def _paint(color, a=255):
    return skia.Paint(AntiAlias=True, Color=_rgb(color, a))


class PaperSet:
    """Scenery for one location, built from paper pieces."""

    def __init__(self, scene: dict, bw: int, bh: int, ground: float):
        self.bw, self.bh, self.ground = bw, bh, ground
        text = " ".join(str(scene.get(k, "")) for k in
                        ("location", "background", "time_of_day", "mood")).lower()
        seed = int(hashlib.sha256(text.encode()).hexdigest()[:8], 16)
        rng = random.Random(seed)
        self.night = bool(any(w in text for w in ("night", "midnight", "moon", "dark")))
        dusk = any(w in text for w in ("dusk", "sunset", "evening"))
        indoor = any(w in text for w in ("room", "inside", "indoor", "classroom", "kitchen",
                                         "office", "house interior", "hall", "cafe", "shop"))
        self.sky = ((40, 52, 98) if self.night else (246, 176, 128) if dusk else (168, 214, 236))
        self.pieces: list[Piece] = []
        if indoor:
            self._room(rng, text)
        else:
            self._outdoor(rng, text, dusk)

    def _add(self, *a, **k):
        self.pieces.append(Piece(*a, **k))

    def _outdoor(self, rng, text, dusk):
        bw, bh, g = self.bw, self.bh, self.ground
        if self.night:
            stars = [(rng.uniform(0, bw), rng.uniform(0, g * 0.5), rng.uniform(4, 9))
                     for _ in range(40)]

            def draw_stars(c):
                for x, y, r in stars:
                    star = skia.Path()
                    for k in range(10):
                        a = k * math.pi / 5 - math.pi / 2
                        rr = r if k % 2 == 0 else r * 0.45
                        (star.moveTo if k == 0 else star.lineTo)(x + rr * math.cos(a),
                                                                   y + rr * math.sin(a))
                    star.close()
                    c.drawPath(star, _paint((255, 240, 170)))
            self._add(draw_stars, (0, 0, bw, g * 0.55), 0, 0, delay=0.1, depth=0.6, shadow=4)
        r = bh * 0.07
        sun = (250, 240, 200) if self.night else (255, 196, 70) if not dusk else (255, 150, 90)
        sx = bw * rng.uniform(0.62, 0.8)

        def draw_sun(c):
            c.drawPath(wobble([(r * math.cos(a), r * math.sin(a)) for a in
                               np.linspace(0, 2 * math.pi, 24, endpoint=False)], rng, 2, 20),
                       _paint(sun))
            if self.night:
                c.drawCircle(r * 0.35, -r * 0.2, r * 0.18, _paint((225, 215, 180)))
        self._add(draw_sun, (-r, -r, r, r), sx, bh * 0.2, delay=0.15, depth=0.5)
        for i in range(3):          # clouds
            cw = bw * rng.uniform(0.08, 0.13)
            cy = bh * rng.uniform(0.12, 0.3)
            blobs = [(rng.uniform(-cw * 0.6, cw * 0.6), rng.uniform(-cw * 0.15, 0.05 * cw),
                      cw * rng.uniform(0.25, 0.4)) for _ in range(5)]

            def draw_cloud(c, blobs=blobs, cw=cw):
                p = skia.Path()
                for x, y, rr in blobs:
                    p.addCircle(x, y, rr)
                p.addRRect(skia.RRect.MakeRectXY(skia.Rect(-cw * 0.8, -cw * 0.1, cw * 0.8, cw * 0.2),
                                                 cw * 0.15, cw * 0.15))
                c.drawPath(p, _paint((120, 130, 170) if self.night else (255, 255, 255)))
            self._add(draw_cloud, (-cw * 1.2, -cw * 0.6, cw * 1.2, cw * 0.3),
                      bw * (0.15 + 0.33 * i) + rng.uniform(-60, 60), cy,
                      delay=0.2 + i * 0.08, depth=0.55)
        # hills, far to near
        cols = ([(70, 90, 120), (60, 100, 90), (50, 80, 70)] if self.night else
                [(150, 200, 150), (110, 180, 110), (90, 160, 90)])
        for k, col in enumerate(cols):
            top = g - bh * (0.28 - k * 0.08)
            pts = [(0, bh)] + [(x, top + math.sin(x / bw * math.pi * (2 + k) + rng.random() * 6)
                                * bh * 0.04) for x in np.linspace(0, bw, 14)] + [(bw, bh)]
            pts = [(x - bw / 2, y - bh) for x, y in pts]

            def draw_hill(c, pts=pts, col=col):
                c.drawPath(wobble(pts, rng, 3, 60), _paint(col))
            self._add(draw_hill, (-bw / 2, min(y for _, y in pts) - 10, bw / 2, 0),
                      bw / 2, bh, delay=0.05 + k * 0.08, depth=0.7 + k * 0.1, shadow=8)
        # trees and props stand on the ground line
        props = []
        if any(w in text for w in ("shrine", "temple", "torii")):
            props.append(("torii", bw * rng.uniform(0.25, 0.35)))
        if any(w in text for w in ("town", "village", "street", "city", "festival", "market")):
            props += [("house", bw * x) for x in (0.12, 0.82)]
        n_trees = 5 if any(w in text for w in ("forest", "wood", "park", "garden")) else 3
        for i in range(n_trees):
            props.append(("tree", bw * (0.05 + 0.9 * (i + rng.random() * 0.6) / n_trees)))
        props.sort(key=lambda p: p[1])
        for i, (kind, x) in enumerate(props):
            self._prop(kind, x, g - bh * 0.02 * rng.random(), rng, 0.35 + i * 0.06,
                       festival="festival" in text or "lantern" in text)

    def _prop(self, kind, x, y, rng, delay, festival=False):
        h = self.bh
        if kind == "tree":
            th = h * rng.uniform(0.32, 0.45)
            cr = th * 0.32
            leaf = (60, 90, 80) if self.night else rng.choice([(70, 150, 80), (90, 170, 90),
                                                               (240, 170, 190)])

            def draw(c):
                c.drawPath(wobble([(-th * 0.05, 0), (-th * 0.035, -th * 0.65),
                                   (th * 0.035, -th * 0.65), (th * 0.05, 0)], rng, 2, 30),
                           _paint((120, 80, 50)))
                p = skia.Path()
                for dx, dy, rr in ((0, -th * 0.72, cr), (-cr * 0.7, -th * 0.6, cr * 0.75),
                                   (cr * 0.7, -th * 0.6, cr * 0.75)):
                    p.addCircle(dx, dy, rr)
                c.drawPath(p, _paint(leaf))
            self._add(draw, (-cr * 1.6, -th * 0.72 - cr, cr * 1.6, 0), x, y, delay=delay,
                      depth=0.95)
        elif kind == "torii":
            tw, th = h * 0.34, h * 0.36
            red = (205, 50, 45)

            def draw(c):
                for s in (-1, 1):
                    c.drawRect(skia.Rect(s * tw * 0.36 - tw * 0.04, -th, s * tw * 0.36 + tw * 0.04,
                                         0), _paint(red))
                c.drawPath(wobble([(-tw * 0.6, -th * 1.02), (tw * 0.6, -th * 1.02),
                                   (tw * 0.5, -th * 0.92), (-tw * 0.5, -th * 0.92)], rng, 2, 40),
                           _paint((40, 30, 30)))
                c.drawRect(skia.Rect(-tw * 0.5, -th * 0.92, tw * 0.5, -th * 0.85), _paint(red))
                c.drawRect(skia.Rect(-tw * 0.45, -th * 0.72, tw * 0.45, -th * 0.66), _paint(red))
            self._add(draw, (-tw * 0.62, -th * 1.05, tw * 0.62, 0), x, y, delay=delay, depth=0.95)
        elif kind == "house":
            hw, hh = h * 0.3, h * 0.26
            wall = rng.choice([(240, 220, 180), (230, 200, 170), (200, 220, 230)])

            def draw(c):
                c.drawRect(skia.Rect(-hw / 2, -hh, hw / 2, 0), _paint(wall))
                c.drawPath(wobble([(-hw * 0.62, -hh), (0, -hh * 1.55), (hw * 0.62, -hh)], rng, 2, 40),
                           _paint((150, 70, 60)))
                win = (255, 220, 120) if self.night else (150, 190, 220)
                for s in (-1, 1):
                    c.drawRect(skia.Rect(s * hw * 0.25 - hw * 0.09, -hh * 0.75,
                                         s * hw * 0.25 + hw * 0.09, -hh * 0.5), _paint(win))
                c.drawRect(skia.Rect(-hw * 0.08, -hh * 0.4, hw * 0.08, 0), _paint((110, 70, 50)))
                if festival:
                    for k in range(5):
                        lx = -hw * 0.5 + k * hw * 0.25
                        c.drawOval(skia.Rect(lx - 14, -hh - 8, lx + 14, -hh + 26),
                                   _paint((235, 80, 60)))
            self._add(draw, (-hw * 0.65, -hh * 1.6, hw * 0.65, 0), x, y, delay=delay, depth=0.95)

    def _room(self, rng, text):
        bw, bh, g = self.bw, self.bh, self.ground
        self.sky = (236, 222, 196)
        wall2 = rng.choice([(214, 196, 170), (190, 210, 200), (220, 200, 210)])

        def draw_wall(c):
            c.drawRect(skia.Rect(-bw / 2, -g * 0.55, bw / 2, 0), _paint(wall2))
        self._add(draw_wall, (-bw / 2, -g * 0.55, bw / 2, 0), bw / 2, g * 0.75, delay=0.05,
                  depth=0.9, shadow=6)
        ww, wh = bh * 0.34, bh * 0.28

        def draw_window(c):
            c.drawRect(skia.Rect(-ww / 2, -wh, ww / 2, 0), _paint((120, 90, 60)))
            sky = (40, 52, 98) if self.night else (170, 215, 240)
            c.drawRect(skia.Rect(-ww / 2 + 14, -wh + 14, ww / 2 - 14, -14), _paint(sky))
            c.drawRect(skia.Rect(-5, -wh, 5, 0), _paint((120, 90, 60)))
        self._add(draw_window, (-ww / 2, -wh, ww / 2, 0), bw * 0.68, g * 0.52, delay=0.2,
                  depth=0.92)

        def draw_floor(c):
            c.drawRect(skia.Rect(-bw / 2, -bh * 0.13, bw / 2, bh * 0.2), _paint((170, 120, 80)))
        self._add(draw_floor, (-bw / 2, -bh * 0.13, bw / 2, bh * 0.2), bw / 2, g + bh * 0.03,
                  delay=0.1, depth=1.0, shadow=6)
        tw, th = bh * 0.32, bh * 0.16

        def draw_table(c):
            c.drawRect(skia.Rect(-tw / 2, -th, tw / 2, -th + 16), _paint((140, 90, 60)))
            for s in (-1, 1):
                c.drawRect(skia.Rect(s * tw * 0.4 - 7, -th, s * tw * 0.4 + 7, 0),
                           _paint((120, 75, 50)))
        self._add(draw_table, (-tw / 2, -th, tw / 2, 0), bw * 0.2, g, delay=0.35, depth=1.0)

    def draw(self, canvas, t, cx, cy):
        """Pieces in background space; parallax by depth around the camera centre."""
        for p in self.pieces:
            canvas.save()
            canvas.translate((cx - self.bw / 2) * (1 - p.depth), (cy - self.bh / 2) * (1 - p.depth))
            p.draw(canvas, t)
            canvas.restore()


def title_card(canvas, W, H, text: str, t: float, hold: float = 2.6):
    """Torn paper banner with the title, sliding in and out."""
    if not text or t > hold + 0.5:
        return
    u_in = min(1.0, t / 0.4)
    u_out = max(0.0, (t - hold) / 0.5)
    y = H * 0.16 - H * 0.4 * ((1 - u_in) ** 2 + u_out ** 2)
    font = skia.Font(skia.Typeface("DejaVu Sans", skia.FontStyle.Bold()), H * 0.06)
    tw = font.measureText(text)
    rng = random.Random(len(text))
    w2, h2 = tw / 2 + H * 0.05, H * 0.055
    canvas.save()
    canvas.translate(W / 2, y)
    canvas.rotate(-2.0)
    canvas.saveLayer(None, skia.Paint(ImageFilter=cut_filter(4, 10)))
    canvas.drawPath(wobble([(-w2, -h2), (w2, -h2), (w2, h2), (-w2, h2)], rng, 5, 30),
                    _paint((255, 236, 160)))
    canvas.drawString(text, -tw / 2, h2 * 0.36, font, _paint((60, 40, 30)))
    canvas.restore()
    canvas.restore()
