"""Draw order and spatial rules for a Short's scene.

Layers are drawn strictly in this order; inside a layer, lower `z` first,
then insertion order (so the result never depends on dict ordering):

    0 background · 1 background decorations · 2 furniture and props
    3 rear characters · 4 main characters · 5 foreground characters
    6 particles and VFX · 7 captions and subtitles · 8 final overlays

`Stage` holds the world geometry and the placement rules: named spots,
safe horizontal margins, minimum separation between characters and edge
cropping prevention.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum


class Layer(IntEnum):
    BACKGROUND = 0
    BG_DECOR = 1
    FURNITURE = 2
    REAR = 3
    MAIN = 4
    FRONT = 5
    VFX = 6
    CAPTIONS = 7
    OVERLAY = 8


DEPTH_LAYER = {"rear": Layer.REAR, "main": Layer.MAIN, "front": Layer.FRONT}


@dataclass
class DrawList:
    """Collects draw calls and runs them in layer order."""
    items: list = field(default_factory=list)

    def add(self, layer: Layer, fn, z: float = 0.0, name: str = ""):
        self.items.append((int(layer), z, len(self.items), name, fn))

    def order(self) -> list[str]:
        return [it[3] for it in sorted(self.items, key=lambda it: it[:3])]

    def run(self, canvas):
        for layer, z, seq, name, fn in sorted(self.items, key=lambda it: it[:3]):
            fn(canvas)
        self.items.clear()


@dataclass
class Stage:
    """World geometry (pixels) and placement rules."""
    world_w: float
    world_h: float
    frame_w: float
    frame_h: float
    ground: float
    body_w: float            # widest part of a character (its head), pixels
    margin: float = 0.04     # safe margin, share of the frame width
    gap: float = 0.30        # minimum distance between characters, share of the frame width
    obstacles: list = field(default_factory=list)   # (id, left, right): furniture on the floor

    @property
    def body_half(self) -> float:
        """Half-width of a standing body (legs and torso, not the head), pixels."""
        return self.body_w / 2 * 0.6

    def blocked(self, x: float) -> tuple[str, float]:
        """(furniture id, overlap px) of the worst furniture a body at x stands inside."""
        worst = ("", 0.0)
        for pid, lo, hi in self.obstacles:
            d = min(x + self.body_half, hi) - max(x - self.body_half, lo)
            if d > worst[1]:
                worst = (pid, d)
        return worst

    def clear_of_furniture(self, x: float, prefer: float | None = None) -> float:
        """Nearest x where a body does not stand inside furniture (toward `prefer` on ties)."""
        pid, d = self.blocked(x)
        if d <= 0:
            return x
        lo, hi = next((lo, hi) for i, lo, hi in self.obstacles if i == pid)
        cands = [lo - self.body_half - 2, hi + self.body_half + 2]
        cands = [c for c in cands if self.blocked(c)[1] <= 0] or cands
        ref = x if prefer is None else prefer
        return min(cands, key=lambda c: (abs(c - x) + 0.5 * abs(c - ref), c))

    @property
    def center(self) -> float:
        return self.world_w / 2

    def spot(self, name: str) -> float:
        c, W = self.center, self.frame_w
        return {"left": c - 0.32 * W, "center": c, "right": c + 0.32 * W,
                "far_left": c - 0.4 * W, "far_right": c + 0.4 * W,
                "offscreen_left": c - 0.95 * W, "offscreen_right": c + 0.95 * W}.get(name, c)

    @property
    def min_gap(self) -> float:
        return max(self.gap * self.frame_w, self.body_w * 1.08)

    def clamp_on_screen(self, x: float) -> float:
        """Keep a character fully inside the default (wide) frame, margins included."""
        half = self.frame_w / 2 - self.margin * self.frame_w - self.body_w / 2
        return max(self.center - half, min(self.center + half, x))

    def is_offscreen(self, x: float) -> bool:
        return abs(x - self.center) > self.frame_w * 0.6

    def free_spot(self, target: float, taken: list[float], start: float | None = None,
                  avoid_furniture: bool = False) -> float:
        """The place nearest `target` that keeps `min_gap` from everyone on screen and,
        when walking from `start`, does not pass through anybody standing in the way.
        With `avoid_furniture`, a spot outside the furniture is preferred."""
        gap = self.min_gap
        on = [t for t in taken if not self.is_offscreen(t)]
        if start is not None:
            lo, hi = sorted((start, target))
            blockers = [t for t in on if lo + 1 < t < hi - 1]
            if blockers:                         # stop in front of the first one in the way
                d = 1 if target > start else -1
                first = min(blockers, key=lambda t: abs(t - start))
                target = first - d * gap
        if self.is_offscreen(target):
            return target
        target = self.clamp_on_screen(target)
        if all(abs(t - target) >= gap - 1e-6 for t in on) and (avoid_furniture is False
                                                                 or self.blocked(target)[1] <= 0):
            return target
        step = self.frame_w * 0.04
        cands = [self.clamp_on_screen(target + k * step) for k in range(-25, 26)]
        free = [x for x in cands if all(abs(t - x) >= gap - 1e-6 for t in on)]
        if avoid_furniture:
            clear = [x for x in free if self.blocked(x)[1] <= 0]
            free = clear or free
        if not free:
            return target
        return min(free, key=lambda x: (abs(x - target), x))
