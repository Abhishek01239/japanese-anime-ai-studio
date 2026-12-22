"""Soft cartoon backgrounds for stickman Shorts, drawn in code.

One set per location (coffee shop, office, bedroom, classroom, kitchen,
living room, supermarket, gym, street, park). Rooms share a wall / floor
base and differ in their furniture. The finished set is slightly blurred so
the crisp ink stickmen stand out, like the soft painted backgrounds of
stickman channels. Colours vary per seed so repeated locations differ.
"""
from __future__ import annotations

import colorsys
import random

import skia

FLOOR_LINE = 0.80        # where the wall meets the floor (fraction of the set height)


def P(c, a=255):
    return skia.Paint(AntiAlias=True, Color=skia.Color(int(c[0]), int(c[1]), int(c[2]), a))


def S(c, w, a=255):
    return skia.Paint(AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeWidth=w,
                      Color=skia.Color(int(c[0]), int(c[1]), int(c[2]), a))


def tint(rng, base, amount=0.06):
    h, l, s = colorsys.rgb_to_hls(*[x / 255 for x in base])
    h = (h + rng.uniform(-amount, amount)) % 1
    r, g, b = colorsys.hls_to_rgb(h, l, s)
    return (r * 255, g * 255, b * 255)


def dark(c, k=0.8):
    return tuple(x * k for x in c)


class SetPainter:
    def __init__(self, c: skia.Canvas, w: int, h: int, rng: random.Random):
        self.c, self.w, self.h, self.rng = c, w, h, rng
        self.floor = h * FLOOR_LINE

    # -- shared pieces -----------------------------------------------------------
    def room(self, wall, floor, tiles=True):
        c, w, h, f = self.c, self.w, self.h, self.floor
        g = skia.GradientShader.MakeLinear([(0, 0), (0, f)],
                                           [skia.Color(*map(int, wall)),
                                            skia.Color(*map(int, dark(wall, 0.93)))])
        c.drawRect(skia.Rect(0, 0, w, f), skia.Paint(Shader=g))
        c.drawRect(skia.Rect(0, f - 24, w, f), P(dark(wall, 0.8)))              # skirting
        c.drawRect(skia.Rect(0, f, w, h), P(floor))
        if tiles:
            for k in range(-4, 16):
                x = k * 160
                c.drawLine(x, f, x + (x - w / 2) * 0.9, h, S(dark(floor, 0.9), 3))
            for k in range(1, 5):
                y = f + (h - f) * (k / 5) ** 1.4
                c.drawLine(0, y, w, y, S(dark(floor, 0.92), 3))

    def window(self, x, y, ww, wh, night=False):
        c = self.c
        frame = (240, 236, 228)
        c.drawRect(skia.Rect(x, y, x + ww, y + wh), P(frame))
        sky = (60, 70, 120) if night else (175, 215, 240)
        c.drawRect(skia.Rect(x + 16, y + 16, x + ww - 16, y + wh - 16), P(sky))
        if not night:
            c.drawCircle(x + ww * 0.3, y + wh * 0.4, wh * 0.12, P((255, 255, 255), 200))
            c.drawCircle(x + ww * 0.4, y + wh * 0.42, wh * 0.1, P((255, 255, 255), 200))
        c.drawRect(skia.Rect(x + ww / 2 - 6, y, x + ww / 2 + 6, y + wh), P(frame))
        c.drawRect(skia.Rect(x, y + wh / 2 - 6, x + ww, y + wh / 2 + 6), P(frame))

    def lamps(self, n=3, color=(200, 100, 70)):
        for k in range(n):
            x = self.w * (k + 0.5) / n
            self.c.drawLine(x, 0, x, self.h * 0.08, S((90, 70, 60), 4))
            p = skia.Path()
            p.addArc(skia.Rect(x - 70, self.h * 0.08, x + 70, self.h * 0.08 + 120), 180, 180)
            self.c.drawPath(p, P(color))
            self.c.drawCircle(x, self.h * 0.08 + 64, 110, P((255, 235, 180), 45))

    def shelf(self, x, y, wd, items=4, colors=None):
        c, rng = self.c, self.rng
        c.drawRect(skia.Rect(x, y, x + wd, y + 14), P((160, 115, 80)))
        colors = colors or [(170, 120, 80), (120, 85, 60), (200, 160, 110), (90, 130, 160)]
        for k in range(items):
            bx = x + 14 + k * (wd - 20) / items
            bh = rng.uniform(60, 100)
            c.drawRoundRect(skia.Rect(bx, y - bh, bx + (wd - 40) / items, y), 6, 6,
                            P(colors[(k + int(y)) % len(colors)]))

    def frame_pic(self, x, y, fw, fh):
        c = self.c
        c.drawRect(skia.Rect(x, y, x + fw, y + fh), P((150, 110, 80)))
        c.drawRect(skia.Rect(x + 12, y + 12, x + fw - 12, y + fh - 12), P((200, 225, 210)))
        p = skia.Path()
        p.moveTo(x + 12, y + fh - 12)
        p.lineTo(x + fw * 0.4, y + fh * 0.45)
        p.lineTo(x + fw * 0.65, y + fh * 0.7)
        p.lineTo(x + fw * 0.8, y + fh * 0.5)
        p.lineTo(x + fw - 12, y + fh - 12)
        p.close()
        c.drawPath(p, P((120, 170, 130)))

    def plant(self, x):
        c, f = self.c, self.floor
        c.drawRect(skia.Rect(x - 45, f - 110, x + 45, f), P((190, 110, 80)))
        for k, (dx, r) in enumerate(((-40, 55), (40, 55), (0, 70), (-15, 50))):
            c.drawCircle(x + dx, f - 160 - k * 25, r, P((90, 160, 100) if k % 2 else (70, 140, 85)))

    def counter(self, x0, x1, top, color=(176, 128, 88)):
        c, f = self.c, self.floor
        c.drawRect(skia.Rect(x0, top, x1, top + 34), P(dark(color, 1.12)))
        c.drawRect(skia.Rect(x0 + 10, top + 34, x1 - 10, f), P(color))
        for k in range(int((x1 - x0) / 170)):
            xx = x0 + 60 + k * 170
            c.drawLine(xx, top + 60, xx, f - 30, S(dark(color, 0.85), 4))

    def door(self, x):
        c, f = self.c, self.floor
        c.drawRect(skia.Rect(x, f - 560, x + 260, f), P((150, 105, 75)))
        c.drawRect(skia.Rect(x + 30, f - 520, x + 230, f - 300), P(dark((150, 105, 75), 0.9)))
        c.drawCircle(x + 225, f - 270, 12, P((230, 200, 120)))

    # -- locations ---------------------------------------------------------------
    def coffee_shop(self):
        rng, w, f = self.rng, self.w, self.floor
        self.room(tint(rng, (244, 226, 204)), (226, 210, 188))
        mb = skia.Rect(w * 0.45, f * 0.22, w * 0.92, f * 0.42)
        self.c.drawRect(mb, P((150, 105, 70)))
        self.c.drawRect(mb.makeInset(16, 16), P((250, 244, 232)))
        for k in range(5):
            y = mb.top() + 50 + k * 42
            self.c.drawRect(skia.Rect(mb.left() + 50, y, mb.left() + 220 + 70 * (k % 3), y + 12),
                            P((190, 170, 150)))
        for row in range(2):
            self.shelf(w * 0.05, f * (0.5 + 0.13 * row), w * 0.32)
        self.lamps()
        self.counter(w * 0.42, w * 1.0, f * 0.66)
        c = self.c
        c.drawRoundRect(skia.Rect(w * 0.62, f * 0.53, w * 0.8, f * 0.66), 14, 14, P((120, 120, 128)))
        c.drawRect(skia.Rect(w * 0.84, f * 0.58, w * 0.95, f * 0.66), P((70, 70, 78)))

    def office(self):
        rng, w, f = self.rng, self.w, self.floor
        self.room(tint(rng, (222, 228, 232)), (190, 196, 204))
        self.window(w * 0.08, f * 0.18, w * 0.3, f * 0.4)
        self.window(w * 0.62, f * 0.18, w * 0.3, f * 0.4)
        c = self.c
        for x in (w * 0.1, w * 0.58):                     # desks with monitors
            c.drawRect(skia.Rect(x, f * 0.72, x + w * 0.34, f * 0.75), P((150, 120, 95)))
            c.drawRect(skia.Rect(x + 20, f * 0.75, x + 40, f), P((120, 95, 75)))
            c.drawRect(skia.Rect(x + w * 0.34 - 40, f * 0.75, x + w * 0.34 - 20, f), P((120, 95, 75)))
            c.drawRoundRect(skia.Rect(x + w * 0.08, f * 0.6, x + w * 0.24, f * 0.71), 8, 8,
                            P((50, 55, 65)))
            c.drawRect(skia.Rect(x + w * 0.09, f * 0.61, x + w * 0.23, f * 0.7), P((120, 180, 220)))
        self.plant(w * 0.5)
        c.drawCircle(w * 0.5, f * 0.12, 50, P((250, 250, 250)))              # clock
        c.drawCircle(w * 0.5, f * 0.12, 50, S((80, 80, 90), 6))
        c.drawLine(w * 0.5, f * 0.12, w * 0.5, f * 0.12 - 32, S((80, 80, 90), 5))
        c.drawLine(w * 0.5, f * 0.12, w * 0.5 + 22, f * 0.12, S((80, 80, 90), 5))

    def bedroom(self):
        rng, w, f = self.rng, self.w, self.floor
        self.room(tint(rng, (206, 214, 236), 0.1), (200, 170, 140), tiles=False)
        self.window(w * 0.55, f * 0.2, w * 0.3, f * 0.35)
        c = self.c
        c.drawRoundRect(skia.Rect(w * 0.04, f * 0.62, w * 0.46, f * 0.86), 30, 30,
                        P(tint(rng, (120, 140, 200), 0.15)))                 # bed
        c.drawRoundRect(skia.Rect(w * 0.04, f * 0.5, w * 0.1, f), 12, 12, P((150, 110, 80)))
        c.drawRoundRect(skia.Rect(w * 0.1, f * 0.58, w * 0.22, f * 0.66), 20, 20, P((250, 250, 250)))
        c.drawRect(skia.Rect(w * 0.6, f * 0.68, w * 0.86, f * 0.71), P((150, 115, 85)))   # desk
        c.drawRect(skia.Rect(w * 0.62, f * 0.71, w * 0.64, f), P((130, 100, 75)))
        c.drawRect(skia.Rect(w * 0.82, f * 0.71, w * 0.84, f), P((130, 100, 75)))
        self.frame_pic(w * 0.15, f * 0.22, w * 0.18, f * 0.18)
        self.shelf(w * 0.6, f * 0.62, w * 0.22, 3)

    def classroom(self):
        rng, w, f = self.rng, self.w, self.floor
        self.room(tint(rng, (238, 226, 200)), (200, 180, 150))
        c = self.c
        c.drawRect(skia.Rect(w * 0.12, f * 0.2, w * 0.88, f * 0.55), P((160, 120, 80)))
        c.drawRect(skia.Rect(w * 0.14, f * 0.22, w * 0.86, f * 0.53), P((50, 90, 70)))
        font = skia.Font(None, 60)
        c.drawString("2 + 2 = ?", w * 0.3, f * 0.36, font, P((240, 240, 230)))
        c.drawString("E = mc²", w * 0.55, f * 0.46, font, P((240, 240, 230)))
        for x in (w * 0.08, w * 0.7):
            c.drawRect(skia.Rect(x, f * 0.78, x + w * 0.22, f * 0.8), P((170, 130, 90)))
            c.drawRect(skia.Rect(x + 20, f * 0.8, x + 34, f), P((110, 110, 120)))
            c.drawRect(skia.Rect(x + w * 0.22 - 34, f * 0.8, x + w * 0.22 - 20, f),
                       P((110, 110, 120)))

    def kitchen(self):
        rng, w, f = self.rng, self.w, self.floor
        self.room(tint(rng, (236, 238, 222)), (210, 200, 185))
        c = self.c
        for k in range(14):                                   # tiles behind the worktop
            for r in range(3):
                c.drawRect(skia.Rect(w * 0.05 + k * 80, f * 0.48 + r * 60, w * 0.05 + k * 80 + 76,
                                     f * 0.48 + r * 60 + 56), P((240, 244, 246)))
        self.counter(0, w * 0.75, f * 0.66, (120, 150, 170))
        c.drawRect(skia.Rect(w * 0.78, f * 0.3, w * 0.98, f), P((230, 232, 236)))   # fridge
        c.drawLine(w * 0.78, f * 0.55, w * 0.98, f * 0.55, S((180, 182, 190), 5))
        c.drawRect(skia.Rect(w * 0.8, f * 0.4, w * 0.81, f * 0.5), P((150, 150, 160)))
        c.drawRect(skia.Rect(w * 0.3, f * 0.62, w * 0.5, f * 0.66), P((60, 60, 66)))   # stove
        self.shelf(w * 0.08, f * 0.3, w * 0.3, 4, [(220, 220, 225), (200, 90, 80), (240, 200, 90)])

    def living_room(self):
        rng, w, f = self.rng, self.w, self.floor
        self.room(tint(rng, (236, 220, 200), 0.1), (190, 150, 115), tiles=False)
        c = self.c
        sofa = tint(rng, (180, 90, 80), 0.2)
        c.drawRoundRect(skia.Rect(w * 0.08, f * 0.6, w * 0.55, f * 0.78), 40, 40, P(dark(sofa, 0.9)))
        c.drawRoundRect(skia.Rect(w * 0.06, f * 0.7, w * 0.57, f * 0.9), 30, 30, P(sofa))
        c.drawRoundRect(skia.Rect(w * 0.65, f * 0.45, w * 0.95, f * 0.66), 10, 10, P((40, 40, 46)))
        c.drawRect(skia.Rect(w * 0.67, f * 0.47, w * 0.93, f * 0.64), P((80, 110, 150)))
        c.drawRect(skia.Rect(w * 0.66, f * 0.75, w * 0.94, f), P((150, 110, 80)))
        self.frame_pic(w * 0.18, f * 0.25, w * 0.22, f * 0.2)
        self.plant(w * 0.6)
        c.drawOval(skia.Rect(w * 0.1, f * 0.97, w * 0.9, f * 1.1), P((200, 120, 100), 120))

    def supermarket(self):
        rng, w, f = self.rng, self.w, self.floor
        self.room((240, 240, 236), (225, 225, 220))
        for row in range(4):
            y = f * (0.3 + 0.15 * row)
            self.shelf(w * 0.02, y, w * 0.46, 7, [(220, 80, 70), (250, 200, 70), (90, 160, 210),
                                                (110, 180, 100), (240, 140, 60)])
            self.shelf(w * 0.52, y, w * 0.46, 7, [(250, 200, 70), (220, 80, 70), (110, 180, 100),
                                                (240, 240, 240), (90, 160, 210)])
        self.lamps(4, (230, 230, 230))

    def gym(self):
        rng, w, f = self.rng, self.w, self.floor
        self.room(tint(rng, (210, 214, 220)), (90, 90, 100), tiles=False)
        c = self.c
        c.drawRect(skia.Rect(w * 0.1, f * 0.15, w * 0.9, f * 0.5), P((220, 230, 240)))  # mirror
        c.drawLine(w * 0.15, f * 0.2, w * 0.3, f * 0.45, S((255, 255, 255), 8, 160))
        for k in range(6):                                                         # dumbbells
            x = w * 0.15 + k * w * 0.12
            c.drawRect(skia.Rect(x, f * 0.7, x + 70, f * 0.72), P((60, 60, 66)))
            c.drawRect(skia.Rect(x - 10, f * 0.68, x + 10, f * 0.74), P((40, 40, 46)))
            c.drawRect(skia.Rect(x + 60, f * 0.68, x + 80, f * 0.74), P((40, 40, 46)))
        c.drawRect(skia.Rect(w * 0.05, f * 0.75, w * 0.95, f * 0.77), P((150, 150, 160)))

    def street(self, night=False):
        rng, w, h, f = self.rng, self.w, self.h, self.floor
        sky = skia.GradientShader.MakeLinear([(0, 0), (0, f)],
                                             [skia.Color(150, 200, 240), skia.Color(220, 236, 246)])
        self.c.drawRect(skia.Rect(0, 0, w, f), skia.Paint(Shader=sky))
        x = -40
        while x < w:
            bw, bh = rng.uniform(200, 340), rng.uniform(0.35, 0.65) * f
            col = tint(rng, (220, 190, 160), 0.2)
            self.c.drawRect(skia.Rect(x, f - bh, x + bw, f), P(col))
            for wy in range(int(f - bh + 40), int(f - 60), 90):
                for wx in range(int(x + 30), int(x + bw - 50), 80):
                    self.c.drawRect(skia.Rect(wx, wy, wx + 44, wy + 54), P((170, 205, 230)))
            x += bw + rng.uniform(10, 40)
        self.c.drawRect(skia.Rect(0, f - 20, w, f + 60), P((200, 200, 205)))     # pavement
        self.c.drawRect(skia.Rect(0, f + 60, w, h), P((110, 110, 118)))         # road
        for k in range(8):
            self.c.drawRect(skia.Rect(k * 260, f + 220, k * 260 + 140, f + 240), P((240, 240, 240)))

    def park(self):
        rng, w, h, f = self.rng, self.w, self.h, self.floor
        sky = skia.GradientShader.MakeLinear([(0, 0), (0, f)],
                                             [skia.Color(140, 200, 245), skia.Color(215, 238, 250)])
        self.c.drawRect(skia.Rect(0, 0, w, f), skia.Paint(Shader=sky))
        self.c.drawCircle(w * 0.8, f * 0.15, 90, P((255, 225, 120)))
        for k in range(3):
            self.c.drawOval(skia.Rect(-200 + k * 700, f * 0.7, 700 + k * 700, f * 1.2),
                            P(tint(rng, (130, 190, 120), 0.04)))
        self.c.drawRect(skia.Rect(0, f, w, h), P((120, 185, 110)))
        for k in range(4):
            x = w * (0.1 + 0.27 * k) + rng.uniform(-40, 40)
            self.c.drawRect(skia.Rect(x - 18, f * 0.55, x + 18, f), P((120, 85, 60)))
            self.c.drawCircle(x, f * 0.48, 150, P(tint(rng, (80, 150, 85), 0.05)))
        self.c.drawRect(skia.Rect(w * 0.55, f * 0.86, w * 0.85, f * 0.9), P((160, 110, 70)))   # bench
        self.c.drawRect(skia.Rect(w * 0.55, f * 0.78, w * 0.85, f * 0.81), P((160, 110, 70)))


LOCATION_KEYS = [("coffee", "coffee_shop"), ("cafe", "coffee_shop"), ("office", "office"),
                 ("work", "office"), ("bedroom", "bedroom"), ("dorm", "bedroom"),
                 ("class", "classroom"), ("school", "classroom"), ("kitchen", "kitchen"),
                 ("living", "living_room"), ("home", "living_room"), ("house", "living_room"),
                 ("super", "supermarket"), ("store", "supermarket"), ("shop", "supermarket"),
                 ("gym", "gym"), ("street", "street"), ("city", "street"), ("road", "street"),
                 ("park", "park"), ("garden", "park"), ("outside", "park")]


def paint_set(location: str, w: int, h: int, seed: int = 0, blur: float = 3.0) -> skia.Image:
    key = next((v for k, v in LOCATION_KEYS if k in location.lower()), "living_room")
    surf = skia.Surface(w, h)
    painter = SetPainter(surf.getCanvas(), w, h, random.Random(seed))
    getattr(painter, key)()
    img = surf.makeImageSnapshot()
    if blur <= 0:
        return img
    out = skia.Surface(w, h)
    out.getCanvas().drawImage(img, 0, 0, skia.SamplingOptions(),
                              skia.Paint(ImageFilter=skia.ImageFilters.Blur(blur, blur)))
    return out.makeImageSnapshot()
