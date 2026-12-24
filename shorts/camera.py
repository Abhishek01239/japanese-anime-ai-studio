"""Timeline-driven camera: shots become eased moves, follows and shakes.

Each shot of the timeline gives a framing over time (centre x/y and zoom in
world pixels). The camera is pre-computed for every frame before rendering:

* inside a shot the framing glides (push-ins, pans, follow with smooth-damp)
* between shots it blends with easeInOutCubic (`smooth`, 0.42-1.0 s: longer
  for a longer move, so it never whips), snaps (`cut`) or
  whips fast with easeOutBack (`whip`); reaction and punchline zooms use a
  spring overshoot
* shakes come from triggers (impacts, shocks, punchlines) and decay; the
  offsets are deterministic noise, so every render of a story is identical

* frame-edge protection: every shot's framing is nudged (never jumped) so
  the focus face, and in wide shots every on-screen face, stays inside the
  frame with a margin
* explicit keyframes (`CameraKey`): a key pins centre / zoom / focus at a
  time; between keys the camera eases with easeInOutCubic, and the key track
  blends in and out of the shot framing over 0.4 s
* micro shake: a tiny handheld drift on reaction, punch and close shots
  (on top of impact shakes)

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
class CameraKey:
    """A camera keyframe. Any field left None follows the shot framing."""
    t: float
    cx: float | None = None
    cy: float | None = None
    zoom: float | None = None
    focus: str | None = None       # centre on this character's face
    ease: str = "ease_in_out_cubic"


KEY_BLEND = 0.4                    # seconds the key track takes to take over / hand back
MICRO = {"punch": 2.2, "reaction": 1.6, "close": 0.9}   # handheld micro shake, screen px
FACE_MARGIN = 0.03                 # share of the frame width kept around a protected face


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
        self.head = None           # optional head(name, t) -> (x, y, radius) in world px
        self.keys: list[CameraKey] = []
        self._tidy_mode: dict = {}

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
        return self._protect(self._tidy(self._target(shot, t, xs), shot, t, xs), shot, t, xs)

    def _tidy(self, f: Framing, shot, t: float, xs: dict) -> Framing:
        """A shot on one character never cuts another one in half at the frame edge.

        Medium shots take the neighbour in whole when both fit (a two
        shot, at the planned zoom or down to `TWO_SHOT_MIN`); otherwise, and in close
        and punch shots, the frame slides (up to `TIDY_MAX` of its width) until the
        neighbour is clear of it (reaction and punch shots keep their zoom). The choice is made once per shot from where the cast
        stands when it starts, so the framing never switches mid-shot."""
        st = self.stage
        if shot.kind not in ("medium", "close", "reaction", "punch") or shot.focus not in xs \
                or self.extent is None:
            return f
        others = [n for n, x in xs.items() if n != shot.focus and not st.is_offscreen(x)]
        if not others:
            return f
        def span(n):
            e = self.extent(n, t)
            return xs[n] - e[0], xs[n] + e[1]
        fl, fr = span(shot.focus)
        hw = st.frame_w / 2 / f.zoom
        key = id(shot)
        if key not in self._tidy_mode:
            start = self.positions(shot.start)
            mode = {}
            for n in others:
                if n not in start or st.is_offscreen(start[n]):
                    continue
                lo, hi = min(fl, span(n)[0]), max(fr, span(n)[1])
                both = (hi - lo + 2 * st.margin * st.frame_w)
                fits = shot.kind == "medium" and \
                    st.frame_w / both >= self.TWO_SHOT_MIN
                mode[n] = "include" if fits else "exclude"
            self._tidy_mode[key] = mode
        mode = self._tidy_mode[key]
        cx, zoom = f.cx, f.zoom
        for n, m in mode.items():
            if n not in others:
                continue
            nl, nr = span(n)
            if m == "include":
                lo, hi = min(fl, nl), max(fr, nr)
                need = hi - lo + 2 * st.margin * st.frame_w
                zoom = min(zoom, st.frame_w / need)
                hw = st.frame_w / 2 / zoom
                cx = max(hi + st.margin * st.frame_w - hw, min(lo - st.margin * st.frame_w + hw, cx))
            else:
                pad = st.margin * st.frame_w / zoom
                left, right = cx - hw, cx + hw
                if nr > left and nl < right:          # cut by (or inside) the frame
                    if xs[n] < xs[shot.focus]:
                        cx = min(cx + (nr + pad - left), cx + self.TIDY_MAX * 2 * hw)
                    else:
                        cx = max(cx - (right - (nl - pad)), cx - self.TIDY_MAX * 2 * hw)
        return Framing(cx, f.cy, zoom)

    def _protect(self, f: Framing, shot, t: float, xs: dict) -> Framing:
        """Shift the framing (no zoom change) so the protected faces are inside the frame."""
        if self.head is None:
            return f
        st = self.stage
        wide = shot.kind in ("wide", "establish") or shot.focus not in xs
        names = [n for n, x in xs.items() if not st.is_offscreen(x)] if wide else [shot.focus]
        if not names:
            return f
        zoom = max(st.frame_h / st.world_h, f.zoom)
        hw, hh = st.frame_w / 2 / zoom, st.frame_h / 2 / zoom
        m = FACE_MARGIN * st.frame_w / zoom
        lo_x, hi_x, lo_y, hi_y = -1e9, 1e9, -1e9, 1e9
        for n in names:
            hx, hy, r = self.head(n, t)
            lo_x, hi_x = max(lo_x, hx + r + m - hw), min(hi_x, hx - r - m + hw)
            lo_y, hi_y = max(lo_y, hy + r + m - hh), min(hi_y, hy - r - m + hh)
        cx = f.cx if lo_x > hi_x else max(lo_x, min(hi_x, f.cx))
        cy = f.cy if lo_y > hi_y else max(lo_y, min(hi_y, f.cy))
        return Framing(cx, cy, f.zoom)

    def _target(self, shot, t: float, xs: dict) -> Framing:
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

    SMOOTH_MIN, SMOOTH_MAX, SMOOTH_SPEED = 0.42, 1.3, 4000.0   # s, s, peak screen px / s
    TWO_SHOT_MIN = 1.0         # a medium shot widens to a two shot down to this zoom
    TIDY_MAX = 0.3             # share of the frame a shot may slide to clear a neighbour
    REFRAME = 0.8              # s to glide when the cast of a wide shot changes

    def transition_dur(self, si: int, xs: dict | None = None) -> float:
        """Seconds the camera takes to move into shot `si` (0 for a cut)."""
        shot = self.tl.shots[si]
        if si == 0 or shot.transition == "cut":
            return 0.0
        if shot.transition == "whip" or shot.kind == "punch":
            return 0.18
        return self._smooth_dur(si, xs if xs is not None else self.positions(shot.start))

    def _smooth_dur(self, si: int, xs: dict) -> float:
        """A smooth transition lasts longer when the camera travels farther (it never whips)."""
        cache = self.__dict__.setdefault("_dur_cache", {})
        if si not in cache:
            shots = self.tl.shots
            t = shots[si].start
            a, b = self.target(shots[si - 1], t, xs), self.target(shots[si], t, xs)
            zoom = max(a.zoom, b.zoom)          # the pan is seen at the closer zoom
            dist = math.hypot(b.cx - a.cx, b.cy - a.cy) * zoom
            # a zoom moves the frame corners too: count it (half diagonal x log zoom ratio)
            dist += math.hypot(self.stage.frame_w, self.stage.frame_h) / 2 * abs(math.log(b.zoom / a.zoom))
            longest = min(self.SMOOTH_MAX, max(self.SMOOTH_MIN, 0.7 * (shots[si].end - shots[si].start)))
            cache[si] = max(self.SMOOTH_MIN, min(longest, 3.2 * dist / self.SMOOTH_SPEED))  # cubic in-out peaks at 3x mean (+7 % margin)
        return cache[si]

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
        cast, cast_shot, reframe, last = None, None, None, None   # who a wide shot frames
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
                dur = self.transition_dur(si, xs)
                u = t - shot.start
                if u < dur:
                    prev = self.target(shots[si - 1], t, xs)
                    curve = E.ease_out_back if shot.transition == "whip" else E.ease_in_out_cubic
                    w = curve(u / dur)
                    f = Framing(prev.cx + (f.cx - prev.cx) * w, prev.cy + (f.cy - prev.cy) * w,
                                prev.zoom * (f.zoom / prev.zoom) ** min(1.2, max(-0.2, w)))
            # A wide shot frames whoever is on stage; when someone walks off (or on) the
            # target jumps, so glide to the new framing instead of cutting to it.
            on = tuple(sorted(n for n, x in xs.items() if not self.stage.is_offscreen(x)))
            if cast_shot == si and on != cast and last is not None and \
                    (shot.kind in ("wide", "establish", "pan") or shot.focus not in xs):
                reframe = (t, last)
            if cast_shot != si:
                reframe = None
            cast, cast_shot = on, si
            if reframe is not None:
                u = (t - reframe[0]) / self.REFRAME
                if u < 1.0:
                    a, w = reframe[1], E.ease_in_out_cubic(u)
                    f = Framing(a.cx + (f.cx - a.cx) * w, a.cy + (f.cy - a.cy) * w,
                                a.zoom * (f.zoom / a.zoom) ** w)
                else:
                    reframe = None
            last = Framing(f.cx, f.cy, f.zoom)
            f = self._apply_keys(f, t, xs)
            f = self._clamp(f)
            sx, sy = self._shake(t, MICRO.get(shot.kind, 0.0))
            out.append((f.cx, f.cy, f.zoom, sx, sy))
        self.frames = out
        return self

    # -- keyframes ---------------------------------------------------------------------
    def _key_values(self, k: CameraKey, t: float, xs: dict, f: Framing) -> Framing:
        cx, cy = f.cx, f.cy
        if k.focus and k.focus in xs:
            if self.head is not None:
                cx, cy, _ = self.head(k.focus, t)
            else:
                x, top, h = self.char_box(k.focus, xs[k.focus])
                cx, cy = x, top + h * 0.3
        return Framing(k.cx if k.cx is not None else cx, k.cy if k.cy is not None else cy,
                       k.zoom if k.zoom is not None else f.zoom)

    def _apply_keys(self, f: Framing, t: float, xs: dict) -> Framing:
        if not self.keys:
            return f
        keys = sorted(self.keys, key=lambda k: k.t)
        if t < keys[0].t - KEY_BLEND or t > keys[-1].t + KEY_BLEND:
            return f
        if t <= keys[0].t:
            g = self._key_values(keys[0], t, xs, f)
        elif t >= keys[-1].t:
            g = self._key_values(keys[-1], t, xs, f)
        else:
            i = max(j for j, k in enumerate(keys) if k.t <= t)
            a, b = keys[i], keys[i + 1]
            w = E.get(b.ease)((t - a.t) / max(1e-6, b.t - a.t))
            fa, fb = self._key_values(a, t, xs, f), self._key_values(b, t, xs, f)
            g = Framing(fa.cx + (fb.cx - fa.cx) * w, fa.cy + (fb.cy - fa.cy) * w,
                        fa.zoom * (fb.zoom / fa.zoom) ** w)
        if t < keys[0].t:                     # blend in from the shot framing
            w = E.ease_in_out_cubic(1 - (keys[0].t - t) / KEY_BLEND)
        elif t > keys[-1].t:                  # and hand back to it
            w = E.ease_in_out_cubic(1 - (t - keys[-1].t) / KEY_BLEND)
        else:
            w = 1.0
        return Framing(f.cx + (g.cx - f.cx) * w, f.cy + (g.cy - f.cy) * w,
                       f.zoom * (g.zoom / f.zoom) ** w)

    def keyframes(self, step: int | None = None) -> list[dict]:
        """The built path as keyframes (every `step` frames; default: shot boundaries)."""
        if step:
            idx = list(range(0, len(self.frames), step))
        else:
            idx = sorted({min(len(self.frames) - 1, round(s.start * self.fps)) for s in self.tl.shots}
                         | {len(self.frames) - 1})
        out = []
        for i in idx:
            cx, cy, zoom, sx, sy = self.frames[i]
            out.append({"frame": i, "t": round(i / self.fps, 3), "cx": round(cx, 2), "cy": round(cy, 2),
                        "zoom": round(zoom, 4), "shake": [round(sx, 2), round(sy, 2)]})
        return out

    def _shake(self, t: float, micro: float = 0.0) -> tuple[float, float]:
        amp = 0.0
        for s in self.shakes:
            d = t - s.t
            if 0 <= d < 1.5:
                amp += s.amount * math.exp(-s.decay * d)
        ph = self.phase
        mx = my = 0.0
        if micro > 0:                          # slow handheld drift, a few Hz
            mx = micro * (math.sin(t * 5.3 + ph[0]) + 0.5 * math.sin(t * 8.9 + ph[2])) / 1.5
            my = micro * (math.sin(t * 4.7 + ph[3]) + 0.5 * math.sin(t * 7.3 + ph[5])) / 1.5
        if amp < 0.05:
            return mx, my
        nx = (math.sin(t * 61.0 + ph[0]) + 0.6 * math.sin(t * 97.0 + ph[1]) +
              0.3 * math.sin(t * 143.0 + ph[2])) / 1.9
        ny = (math.sin(t * 67.0 + ph[3]) + 0.6 * math.sin(t * 89.0 + ph[4]) +
              0.3 * math.sin(t * 131.0 + ph[5])) / 1.9
        return nx * amp + mx, ny * amp + my

    def at(self, t: float) -> tuple[float, float, float, float, float]:
        """(cx, cy, zoom, shake_x, shake_y) for time t (nearest pre-computed frame)."""
        i = max(0, min(len(self.frames) - 1, int(round(t * self.fps))))
        return self.frames[i]
