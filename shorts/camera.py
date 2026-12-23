"""Timeline-driven camera: shots become eased moves, follows and shakes.

Each shot of the timeline gives a framing over time (centre x/y and zoom in
world pixels). The camera is pre-computed for every frame before rendering:

* inside a shot the framing glides (push-ins, pans, follow with smooth-damp)
* between shots it blends with easeInOutCubic (`smooth`), snaps (`cut`) or
  whips fast with easeOutBack (`whip`); reaction and punchline zooms use a
  spring overshoot
* shakes come from triggers (impacts, shocks, punchlines) and decay; the
  offsets are deterministic noise, so every render of a story is identical

Because the whole path is computed up front, parallel workers that render
different frame ranges agree exactly.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass

from animation import easing as E


@dataclass
class Framing:
    cx: float
    cy: float
    zoom: float


@dataclass
class ShakeTrigger:
    t: float
    amount: float              # pixels (screen) at the start
    decay: float = 7.0


class CameraPath:
    def __init__(self, timeline, stage, char_box, positions, seed: int = 0):
        """char_box(name, x) -> (x, top, height); positions(t) -> {name: x}."""
        self.tl, self.stage, self.char_box, self.positions = timeline, stage, char_box, positions
        self.fps = timeline.fps
        self.n = timeline.frames + 1
        self.shakes: list[ShakeTrigger] = []
        rnd = random.Random(seed)
        self.phase = [rnd.uniform(0, 2 * math.pi) for _ in range(6)]
        self.frames: list[tuple[float, float, float, float, float]] = []
        self.extent = None         # optional extent(name, t) -> (left, right) half-widths

    # -- framing of one shot ---------------------------------------------------------
    def _wide(self, t, xs):
        st = self.stage
        on = [n for n, x in xs.items() if not st.is_offscreen(x)]
        if on:
            ext = {n: (self.extent(n, t) if self.extent else (st.body_w / 2, st.body_w / 2)) for n in on}
            lo = min(xs[n] - ext[n][0] for n in on)
            hi = max(xs[n] + ext[n][1] for n in on)
            spread = hi - lo + 2 * st.margin * st.frame_w
            mid = (lo + hi) / 2
        else:
            spread, mid = st.frame_w, st.center
        zoom = max(st.frame_h / st.world_h, min(1.08, st.frame_w * 0.98 / max(1.0, spread)))
        cy = st.ground - (0.78 * st.frame_h - st.frame_h / 2) / zoom
        return Framing(mid, cy, zoom)

    def _on(self, name, xs, zoom, head_frac):
        x, top, h = self.char_box(name, xs[name])
        return Framing(x, top + h * head_frac, zoom)

    def target(self, shot, t: float, xs: dict) -> Framing:
        u = (t - shot.start) / max(0.1, shot.end - shot.start)
        kind = shot.kind
        if kind in ("wide", "follow", "pan", "establish") or shot.focus not in xs:
            f = self._wide(t, xs)
            if kind == "establish":            # start a bit wider and push in
                f.zoom *= 0.92 + 0.08 * E.ease_in_out_cubic(u)
            elif kind == "pan":
                span = self.stage.frame_w * 0.25
                f.cx += -span + 2 * span * E.ease_in_out_cubic(u)
            elif kind == "follow" and shot.focus in xs:
                f.cx = xs[shot.focus]
                f.zoom = max(f.zoom, 1.15)
            else:
                f.zoom *= 1 + 0.035 * u        # slow drift so wides never sit dead still
            return f
        if kind == "medium":
            f = self._on(shot.focus, xs, 1.45, 0.32)
            f.zoom *= 1 + 0.03 * u
        elif kind == "close":
            f = self._on(shot.focus, xs, 2.05, 0.18)
            f.zoom *= 1 + 0.04 * u
        elif kind == "reaction":
            k = E.spring(t - shot.start, stiffness=220, damping=16)
            f = self._on(shot.focus, xs, 1.3 + 0.7 * k, 0.3 - 0.1 * k)
        else:                                  # punch: fast spring zoom onto the face
            k = E.spring(t - shot.start, stiffness=420, damping=20)
            f = self._on(shot.focus, xs, 1.15 + 1.05 * k, 0.42 - 0.24 * k)
        return f

    def _clamp(self, f: Framing) -> Framing:
        st = self.stage
        zoom = max(st.frame_h / st.world_h, f.zoom)
        vw, vh = st.frame_w / zoom, st.frame_h / zoom
        cx = max(vw / 2, min(st.world_w - vw / 2, f.cx))
        cy = max(vh / 2, min(st.world_h - vh / 2, f.cy))
        return Framing(cx, cy, zoom)

    # -- whole path --------------------------------------------------------------------
    def build(self):
        shots = self.tl.shots
        follow_x, follow_v = None, 0.0
        dt = 1.0 / self.fps
        out = []
        for i in range(self.n):
            t = min(i / self.fps, self.tl.duration)
            si = max(0, max((k for k, s in enumerate(shots) if s.start <= t + 1e-9), default=0))
            shot = shots[si]
            xs = self.positions(t)
            f = self.target(shot, t, xs)
            if shot.kind == "follow":          # smooth-damp the follow so it lags naturally
                if follow_x is None:
                    follow_x = f.cx
                follow_x, follow_v = E.smooth_damp(follow_x, f.cx, follow_v, 0.35, dt)
                f.cx = follow_x
            else:
                follow_x, follow_v = None, 0.0
            if si > 0 and shot.transition != "cut":
                dur = 0.18 if shot.transition == "whip" or shot.kind == "punch" else 0.42
                u = t - shot.start
                if u < dur:
                    prev = self.target(shots[si - 1], t, xs)
                    curve = E.ease_out_back if shot.transition == "whip" else E.ease_in_out_cubic
                    w = curve(u / dur)
                    f = Framing(prev.cx + (f.cx - prev.cx) * w, prev.cy + (f.cy - prev.cy) * w,
                                prev.zoom * (f.zoom / prev.zoom) ** min(1.2, max(-0.2, w)))
            f = self._clamp(f)
            sx, sy = self._shake(t)
            out.append((f.cx, f.cy, f.zoom, sx, sy))
        self.frames = out
        return self

    def _shake(self, t: float) -> tuple[float, float]:
        amp = 0.0
        for s in self.shakes:
            d = t - s.t
            if 0 <= d < 1.5:
                amp += s.amount * math.exp(-s.decay * d)
        if amp < 0.05:
            return 0.0, 0.0
        ph = self.phase
        nx = (math.sin(t * 61.0 + ph[0]) + 0.6 * math.sin(t * 97.0 + ph[1]) +
              0.3 * math.sin(t * 143.0 + ph[2])) / 1.9
        ny = (math.sin(t * 67.0 + ph[3]) + 0.6 * math.sin(t * 89.0 + ph[4]) +
              0.3 * math.sin(t * 131.0 + ph[5])) / 1.9
        return nx * amp, ny * amp

    def at(self, t: float) -> tuple[float, float, float, float, float]:
        """(cx, cy, zoom, shake_x, shake_y) for time t (nearest pre-computed frame)."""
        i = max(0, min(len(self.frames) - 1, int(round(t * self.fps))))
        return self.frames[i]
