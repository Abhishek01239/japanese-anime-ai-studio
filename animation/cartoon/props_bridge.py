"""Props in cartoon hands: the grip point and prop motion (C5).

- `grip_point(figure, joints, side, pose=None, ctx=None) -> (x, y)`: the hand
  drawing's `grip` point in rig units, through the same transform the puppet
  draws the hand with (hand shape, view, mirroring, follow-through and smear),
  so a held prop sits in the drawn fingers, not on the wrist.

- `PropTrack`: one prop's motion through a scene, from a list of `PropEvent`s:
  `pickup`, `catch` (into a hand), `drop`, `throw` (out of it), `place` (set it
  down) and `jiggle` (the prop shakes by itself). It is a function of t, like
  everything else (§14.1), and it never jumps:

  - into a hand: the gap between the prop and the hand at the event closes over
    `settle` seconds (ease out), then the prop follows the grip exactly;
  - out of a hand: a drop starts from the held position with the hand's own
    velocity and falls under gravity, lands, bounces once and rests;
  - a throw flies a parabola that ends exactly where the catching hand is at
    the catch, so the catch starts with no gap.

  The only physics is a parabola and one bounce: no simulation.

- `draw_prop(canvas, track, t)`: draws it with the stick engine's prop drawings
  (`shorts/props.py`, unchanged), its grip point on the tracked position.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from animation import easing as E

GRAVITY = 2600.0          # units / s^2
BOUNCE = 0.28             # share of the landing speed kept by the bounce
SETTLE = 0.16             # s: a picked-up prop settles into the fingers
CATCH_SETTLE = 0.06


def grip_point(figure, joints: dict, side: str, pose=None, ctx=None) -> tuple[float, float]:
    """The hand art's grip, in rig units, exactly where the puppet draws that hand."""
    from animation.cartoon.puppet import SWAP
    from animation.rig2d.rig import Pose
    pose = pose or Pose()
    view, mirrored = figure.view_for(pose, ctx)
    art_side = SWAP[side] if mirrored else side
    shape = figure.hand_shape(pose, side, ctx)
    e = figure.package.entry(view, "hand", shape)
    flip = mirrored != (art_side == "l")
    lag, smears = figure.motion_state(pose, ctx) if hasattr(figure, "motion_state") else ({}, {})
    figure.solve(pose)
    m = figure.part_matrix(joints, f"{side}_hand", e, flip, lag.get(f"{side}_hand", 0.0))
    x, y = m.mapXY(*e["grip"])
    from animation.cartoon import smear as S
    sm = S.part_matrix(smears, f"{side}_hand", joints)
    if sm is not None:
        x, y = sm.mapXY(x, y)
    fm = S.figure_matrix(smears, joints)
    if fm is not None:
        x, y = fm.mapXY(x, y)
    return float(x), float(y)


@dataclass
class PropEvent:
    t: float
    verb: str                     # pickup | catch | drop | throw | place | jiggle
    who: str = ""
    side: str = "l"
    to: tuple | None = None       # throw: landing grip point (None: the next catch's hand)
                                  # place: where its base ends up
    dur: float = 0.0              # throw: flight time; place: move time; jiggle: length
    spin: float = 0.0             # throw / drop: degrees turned on the way


@dataclass
class PropPose:
    x: float                      # world position of the prop's grip point
    y: float
    rotation: float = 0.0
    held: bool = False
    who: str = ""
    side: str = ""
    phase: str = "rest"           # rest | held | falling | flying | placing


VERBS = ("pickup", "catch", "drop", "throw", "place", "jiggle")


@dataclass
class PropTrack:
    """One prop over a scene. `hand(who, side, t) -> (x, y, facing)` is the grip
    point of that hand in world units (`grip_point` plus the figure's stage
    position). `x, ground` is where its base rests at the start."""
    kind: str
    x: float
    ground: float
    events: list
    hand: object
    scale: float = 1.0
    rotation: float = 0.0
    floor: float | None = None
    _segs: list = field(default_factory=list, init=False, repr=False)

    def __post_init__(self):
        from shorts.props import spec
        sp = spec(self.kind)
        self.grip = (sp.grip[0] * self.scale, sp.grip[1] * self.scale)
        self.held_angle = sp.held_angle
        for e in self.events:
            if e.verb not in VERBS:
                raise ValueError(f"unknown prop verb {e.verb!r}; use one of {', '.join(VERBS)}")
        self.events = sorted(self.events, key=lambda e: e.t)
        self._moves = [e for e in self.events if e.verb != "jiggle"]
        self._jiggles = [e for e in self.events if e.verb == "jiggle"]
        self._starts = {}

    # -- holders -------------------------------------------------------------------
    def holder(self, t: float) -> tuple[str, str] | None:
        """(who, side) holding it at t, or None."""
        h = None
        for e in self._moves:
            if e.t > t:
                break
            h = (e.who, e.side) if e.verb in ("pickup", "catch") else None
        return h

    def grips(self, who: str):
        """For ActingPerformer(grips=...): the sides of `who` holding this prop."""
        def sides(t):
            h = self.holder(t)
            return {h[1]} if h is not None and h[0] == who else set()
        return sides

    # -- motion ----------------------------------------------------------------------
    def _rest_grip(self, bx: float, by: float, rot: float) -> tuple[float, float]:
        a = math.radians(rot)
        gx, gy = self.grip
        return bx + gx * math.cos(a) - gy * math.sin(a), by + gx * math.sin(a) + gy * math.cos(a)

    def _velocity(self, i: int, t: float) -> tuple[float, float]:
        h = 1.0 / 60.0
        a = self._in_segment(i, t - h)
        b = self._in_segment(i, t)
        return (b.x - a.x) / h, (b.y - a.y) / h

    def _start(self, i: int) -> PropPose:
        """The state at the start of move segment i (i = 0: resting)."""
        if i not in self._starts:
            if i == 0:
                gx, gy = self._rest_grip(self.x, self.ground, self.rotation)
                self._starts[0] = PropPose(gx, gy, self.rotation)
            else:
                self._starts[i] = self._in_segment(i - 1, self._moves[i - 1].t)
        return self._starts[i]

    def _in_segment(self, i: int, t: float) -> PropPose:
        """State at t, following segment i (which starts at event i - 1)."""
        if i == 0:
            s = self._start(0)
            return PropPose(s.x, s.y, s.rotation)
        e = self._moves[i - 1]
        s0 = self._start(i)
        u = max(0.0, t - e.t)
        if e.verb in ("pickup", "catch"):
            hx, hy, fd = self.hand(e.who, e.side, t)
            h0x, h0y, _ = self.hand(e.who, e.side, e.t)
            ox, oy = s0.x - h0x, s0.y - h0y
            k = E.ease_out_cubic(min(1.0, u / (SETTLE if e.verb == "pickup" else CATCH_SETTLE)))
            rot = s0.rotation + (self.held_angle * fd - s0.rotation) * k
            return PropPose(hx + ox * (1 - k), hy + oy * (1 - k), rot, True, e.who, e.side, "held")
        if e.verb == "place":
            bx, by = e.to
            gx, gy = self._rest_grip(bx, by, 0.0)
            k = E.ease_in_out_cubic(min(1.0, u / max(0.05, e.dur)))
            return PropPose(s0.x + (gx - s0.x) * k, s0.y + (gy - s0.y) * k, s0.rotation * (1 - k),
                            phase="placing" if k < 1 else "rest")
        # out of the hand: velocity at the moment of release
        vx, vy = self._velocity(i - 1, e.t)
        if e.verb == "throw":
            T = max(0.1, e.dur)
            if e.to is not None:
                tx, ty = e.to
            else:
                nxt = self._moves[i] if i < len(self._moves) else None
                if nxt is None or nxt.verb != "catch":
                    raise ValueError("a throw needs `to` or a catch right after it")
                tx, ty, _ = self.hand(nxt.who, nxt.side, e.t + T)
            vx = (tx - s0.x) / T
            vy = (ty - s0.y - 0.5 * GRAVITY * T * T) / T
            if u <= T or e.to is None:
                k = min(u, T) / T
                return PropPose(s0.x + vx * min(u, T), s0.y + vy * min(u, T) + 0.5 * GRAVITY * min(u, T) ** 2,
                                s0.rotation + e.spin * k, phase="flying")
            # landed at `to`: one small bounce, then rest
            land = PropPose(tx, ty, s0.rotation + e.spin)
            return self._bounce(land, vx, vy + GRAVITY * T, u - T)
        # drop: fall from the hand with its velocity, onto the floor
        floor = self.ground if self.floor is None else self.floor
        ground_gy = self._rest_grip(0.0, floor, 0.0)[1]
        a = 0.5 * GRAVITY
        disc = vy * vy + 4 * a * max(0.0, ground_gy - s0.y)
        T = (-vy + math.sqrt(disc)) / (2 * a)
        vx *= 0.6
        if u <= T:
            k = u / max(1e-6, T)
            rot = s0.rotation + (e.spin - s0.rotation) * E.ease_in_out_cubic(k)
            return PropPose(s0.x + vx * u, s0.y + vy * u + a * u * u, rot, phase="falling")
        land = PropPose(s0.x + vx * T, ground_gy, e.spin)
        return self._bounce(land, vx, vy + GRAVITY * T, u - T)

    def _bounce(self, land: PropPose, vx: float, vy: float, u: float) -> PropPose:
        vb = BOUNCE * abs(vy)
        tb = 2 * vb / GRAVITY
        if u < tb:
            return PropPose(land.x + 0.3 * vx * u, land.y - vb * u + 0.5 * GRAVITY * u * u,
                            land.rotation, phase="falling")
        return PropPose(land.x + 0.3 * vx * tb, land.y, land.rotation, phase="rest")

    def state(self, t: float) -> PropPose:
        i = sum(1 for e in self._moves if e.t <= t)
        st = self._in_segment(i, t)
        for j in self._jiggles:                      # the prop shakes by itself
            u = t - j.t
            if 0.0 <= u < j.dur:
                env = math.sin(math.pi * u / j.dur)
                st.rotation += 11.0 * env * math.sin(u * 2 * math.pi * 7.0)
                st.y -= 7.0 * env * abs(math.sin(u * 2 * math.pi * 3.5)) * self.scale
                st.x += 3.0 * env * math.sin(u * 2 * math.pi * 5.0) * self.scale
        return st


def draw_prop(canvas, track: PropTrack, t: float):
    """Draw the prop with its grip point on the tracked position."""
    from shorts.props import DRAW, PropState, _draw_food
    from shorts.sets import CelCanvas
    st = track.state(t)
    c = CelCanvas(canvas, 100000, 100000)
    c.save()
    c.translate(st.x, st.y)
    if st.rotation:
        c.rotate(st.rotation % 360)
    c.scale(track.scale, track.scale)
    c.translate(-track.grip[0] / track.scale, -track.grip[1] / track.scale)
    DRAW.get(track.kind, _draw_food)(c, PropState(st.x, st.y, st.rotation, held=st.held), held=st.held)
    c.restore()
