"""Animated background decorations (scene layer 1): the set is a still painting,
these make the room feel alive without pulling attention from the characters.

* a wall clock whose second hand ticks (with a tiny overshoot) and minute hand creeps
* a TV screen that flickers with slowly shifting colour
* dust motes drifting in the room light
* clouds drifting across an outdoor sky

Placement is per location, in fractions of the set width and of the wall
height (the floor line), on wall space the set painter leaves empty. Every
item is a pure function of time and the scene seed, so frames render in any
order and parallel workers agree.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass

import skia

from animation import easing as E
from shorts.sets import FLOOR_LINE, LOCATION_KEYS

INK = (40, 36, 34)


def _p(c, a=255):
    return skia.Paint(AntiAlias=True, Color=skia.Color(int(c[0]), int(c[1]), int(c[2]), int(a)))


def _s(c, w, a=255):
    return skia.Paint(AntiAlias=True, Style=skia.Paint.kStroke_Style, StrokeWidth=w,
                      StrokeCap=skia.Paint.kRound_Cap, Color=skia.Color(*map(int, c), int(a)))


@dataclass
class DecorItem:
    kind: str                  # clock | tv | motes | clouds
    x: float                   # fraction of the set width
    y: float                   # fraction of the wall height (floor line)
    w: float = 0.0             # tv: width / height fractions; clock: radius in px
    h: float = 0.0


# wall spaces left empty by shorts/sets.py, per set painter key
LAYOUTS: dict[str, list[DecorItem]] = {
    "kitchen": [DecorItem("clock", 0.60, 0.36, 58), DecorItem("motes", 0.5, 0.5)],
    "living_room": [DecorItem("clock", 0.50, 0.33, 54),
                    DecorItem("tv", 0.67, 0.47, 0.26, 0.17), DecorItem("motes", 0.5, 0.5)],
    "office": [DecorItem("clock", 0.50, 0.30, 56), DecorItem("motes", 0.5, 0.5)],
    "bedroom": [DecorItem("clock", 0.44, 0.34, 50), DecorItem("motes", 0.5, 0.5)],
    "classroom": [DecorItem("motes", 0.5, 0.5)],
    "coffee_shop": [DecorItem("motes", 0.5, 0.5)],
    "supermarket": [DecorItem("motes", 0.5, 0.5)],
    "gym": [DecorItem("motes", 0.5, 0.5)],
    "street": [DecorItem("clouds", 0.5, 0.2)],
    "park": [DecorItem("clouds", 0.5, 0.2)],
}


def set_key(location: str) -> str:
    return next((v for k, v in LOCATION_KEYS if k in location.lower()), "living_room")


class Decor:
    def __init__(self, location: str, world_w: float, world_h: float, seed: int = 0):
        self.key = set_key(location)
        self.items = LAYOUTS.get(self.key, [])
        self.W, self.F = world_w, world_h * FLOOR_LINE
        self.seed = seed
        rnd = random.Random(seed * 31 + 7)
        self.motes = [(rnd.uniform(0.2, 0.8), rnd.uniform(0.2, 0.95), rnd.uniform(2.0, 4.5),
                       rnd.uniform(0, 2 * math.pi), rnd.uniform(0.04, 0.1)) for _ in range(26)]
        self.clouds = [(rnd.uniform(0, 1), rnd.uniform(0.06, 0.3), rnd.uniform(40, 70),
                        rnd.uniform(8, 18)) for _ in range(3)]
        self.hour = rnd.uniform(0, 12)

    def names(self) -> list[str]:
        return [f"decor:{it.kind}" for it in self.items]

    def draw(self, canvas, item: DecorItem, t: float):
        getattr(self, "_" + item.kind)(canvas, item, t)

    # -- items ---------------------------------------------------------------------
    def _clock(self, c, it, t):
        x, y, r = it.x * self.W, it.y * self.F, it.w
        c.drawCircle(x, y + 6, r, _p((0, 0, 0), 40))                    # soft drop shadow
        c.drawCircle(x, y, r, _p((250, 248, 240)))
        c.drawCircle(x, y, r, _s(INK, 7))
        for k in range(12):
            a = k * math.pi / 6
            r0 = r * (0.78 if k % 3 else 0.68)
            c.drawLine(x + math.sin(a) * r0, y - math.cos(a) * r0, x + math.sin(a) * r * 0.88,
                       y - math.cos(a) * r * 0.88, _s(INK, 4 if k % 3 else 6))
        sec = math.floor(t) + min(1.0, E.ease_out_back((t % 1.0) / 0.12))   # tick + overshoot
        minute = self.hour * 60 + t / 60
        for ang, ln, wd, col in ((minute / 720 * 2 * math.pi, 0.45, 8, INK),
                                 (minute / 60 * 2 * math.pi, 0.66, 6, INK),
                                 (sec / 60 * 2 * math.pi, 0.74, 3, (200, 50, 45))):
            c.drawLine(x, y, x + math.sin(ang) * r * ln, y - math.cos(ang) * r * ln, _s(col, wd))
        c.drawCircle(x, y, 6, _p((200, 50, 45)))

    def _tv(self, c, it, t):
        x0, y0 = it.x * self.W, it.y * self.F
        w, h = it.w * self.W, it.h * self.F
        hue = 0.5 + 0.5 * math.sin(t * 0.7 + self.seed)
        flick = 0.75 + 0.25 * (0.5 + 0.5 * math.sin(t * 9.0) * math.sin(t * 3.1 + 1.0))
        col = (int(90 + 80 * hue), int(130 + 50 * (1 - hue)), int(190 + 40 * hue))
        c.drawRect(skia.Rect(x0, y0, x0 + w, y0 + h), _p(col, 120 * flick))
        band = (t * 0.35) % 1.0                                            # a slow scan band
        c.drawRect(skia.Rect(x0, y0 + h * band, x0 + w, y0 + h * min(1.0, band + 0.08)),
                   _p((255, 255, 255), 40 * flick))

    def _motes(self, c, it, t):
        for fx, fy, r, ph, sp in self.motes:
            v = (fy - t * sp * 0.08) % 1.0                                 # drift slowly up
            x = fx * self.W + math.sin(t * 0.6 + ph) * 28
            y = (0.15 + 0.8 * v) * self.F
            a = 70 * (0.5 + 0.5 * math.sin(t * 1.3 + ph))
            c.drawCircle(x, y, r, _p((255, 250, 230), a))

    def _clouds(self, c, it, t):
        for fx, fy, r, sp in self.clouds:
            x = ((fx * self.W + t * sp) % (self.W + 4 * r)) - 2 * r
            y = fy * self.F
            for dx, dy, k in ((0, 0, 1.0), (r * 0.9, r * 0.2, 0.8), (-r * 0.9, r * 0.25, 0.75)):
                c.drawCircle(x + dx, y + dy, r * k, _p((255, 255, 255), 235))
