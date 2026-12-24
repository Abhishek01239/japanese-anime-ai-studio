"""World props that characters can interact with, and their state over time.

A prop has a kind, a world position (or a parent it sits on / in), a draw
layer and a track of interaction events. Its state at any time - where it
is, who holds it, how open it is, how many bites are gone - is a pure
function of time, so frames can be rendered in any order:

    place  ─▶ (open) ─▶ attach(who, hand) ─▶ bite… ─▶ detach(drop / place) ─▶ consume

While attached, the prop is drawn at the holder's wrist (the director passes
a `hand(who, side, t)` function), so it moves with the hand on every frame
and never teleports. A drop flies from the hand to its landing spot on an
arc and settles with a bounce.

Interaction verbs (`PropWorld.interact`) map onto these events:

    approach / reach   no event: the grip point the character walks or reaches to
    grab / lift        attach (lift also eases the prop up over 0.3 s, the hand carries it)
    hold               nothing new: checks the prop is held
    move               place with a duration: the prop slides to a new spot
    release            detach placed gently at a spot (short flight, no bounce)
    drop               detach with a flight and a bounce
    consume            consume: the prop is gone (food that is eaten up)

`PROP_SPECS` holds each kind's metadata: size, grip point (where the fist
holds it, coordinated with the rig's `hold_at`), whether it can be held,
eaten or carry things, its depth inside the props layer and its held angle.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import skia

from animation import easing as E
from shorts.sets import CelCanvas, S, P, dark

# size of each kind in character units (stick figure ≈ 930 units tall)
SIZES = {"table": (460, 330), "chair": (260, 420), "pizza_box": (300, 46),
         "pizza_slice": (120, 150), "cup": (70, 90), "phone": (60, 110), "laptop": (240, 160),
         "gift_box": (170, 150), "door": (300, 620), "food": (90, 80), "plate": (200, 24),
         "cookie": (96, 96)}
FURNITURE = {"table", "chair", "door"}
FOOD = {"pizza_slice", "food", "cookie"}
HELD_ANGLE = {"pizza_slice": -75.0, "food": 0.0, "cookie": 0.0}   # times the holder's facing (+1 right)
HAND_KINDS = {"pizza_slice", "cup", "phone", "food", "cookie", "gift_box", "laptop", "pizza_box", "plate"}


@dataclass(frozen=True)
class PropSpec:
    size: tuple                   # (w, h) in character units
    grip: tuple = (0.0, 0.0)      # the fist's point, in the drawing's units (origin: bottom centre)
    holdable: bool = True
    consumable: bool = False
    surface: bool = False         # other props can sit on it
    z: float = 0.0                # depth inside the props layer (furniture first)
    held_angle: float = 0.0       # degrees while held, times the holder's facing
    verbs: tuple = ("approach", "reach", "grab", "lift", "hold", "move", "release", "drop")


_HAND = ("approach", "reach", "grab", "lift", "hold", "move", "release", "drop")
PROP_SPECS = {
    "table": PropSpec(SIZES["table"], holdable=False, surface=True, z=0, verbs=("approach", "reach")),
    "chair": PropSpec(SIZES["chair"], holdable=False, surface=True, z=0, verbs=("approach", "move")),
    "door": PropSpec(SIZES["door"], holdable=False, z=-1, verbs=("approach", "reach")),
    "pizza_box": PropSpec(SIZES["pizza_box"], grip=(0.0, 0.0), surface=True, z=1),
    "pizza_slice": PropSpec(SIZES["pizza_slice"], consumable=True, z=2, held_angle=-75.0,
                            verbs=_HAND + ("consume",)),
    "food": PropSpec(SIZES["food"], grip=(0.0, -40.0), consumable=True, z=2, verbs=_HAND + ("consume",)),
    "cookie": PropSpec(SIZES["cookie"], grip=(0.0, -48.0), consumable=True, z=2, verbs=_HAND + ("consume",)),
    "cup": PropSpec(SIZES["cup"], grip=(44.0, -50.0), z=2),
    "phone": PropSpec(SIZES["phone"], grip=(0.0, -40.0), z=2),
    "laptop": PropSpec(SIZES["laptop"], grip=(0.0, -8.0), surface=True, z=1),
    "gift_box": PropSpec(SIZES["gift_box"], grip=(0.0, -40.0), z=1),
    "plate": PropSpec(SIZES["plate"], grip=(0.0, -12.0), surface=True, z=1),
}
VERBS = ("approach", "reach", "grab", "lift", "hold", "move", "release", "drop", "consume")


def spec(kind: str) -> PropSpec:
    return PROP_SPECS.get(kind, PropSpec(SIZES.get(kind, (100, 100))))


@dataclass
class PropEvent:
    t: float
    kind: str                  # place | open | close | attach | detach | bite | consume | lift
    who: str = ""
    side: str = "r"
    pos: tuple | None = None   # landing / placing position (world)
    dur: float = 0.0
    spin: float = 0.0          # detach: degrees turned during the flight (final rotation)


@dataclass
class Prop:
    id: str
    kind: str
    x: float = 0.0             # world x of its centre (resting)
    y: float = 0.0             # world y of its bottom (resting)
    scale: float = 1.0         # world pixels per unit
    parent: str = ""           # sits on / inside another prop
    inside: bool = False       # hidden inside the parent until it opens
    layer: int = 2
    rotation: float = 0.0      # resting rotation (degrees)
    events: list = field(default_factory=list)
    bites_to_finish: int = 4

    @property
    def size(self) -> tuple[float, float]:
        w, h = SIZES.get(self.kind, (100, 100))
        return w * self.scale, h * self.scale

    def top(self) -> float:
        """World y of the surface on top of the prop (for things placed on it)."""
        return self.y - self.size[1]

    def add(self, ev: PropEvent):
        self.events.append(ev)
        self.events.sort(key=lambda e: e.t)

    @property
    def spec(self) -> PropSpec:
        return spec(self.kind)

    def meta(self) -> dict:
        """Interaction metadata (what the choreography and tools may do with it)."""
        sp = self.spec
        return {"id": self.id, "kind": self.kind, "layer": self.layer, "z": sp.z,
                "holdable": sp.holdable, "consumable": sp.consumable, "surface": sp.surface,
                "grip": sp.grip, "verbs": list(sp.verbs), "parent": self.parent,
                "inside": self.inside, "bites_to_finish": self.bites_to_finish}


@dataclass
class PropState:
    x: float
    y: float
    rotation: float = 0.0
    owner: str = ""
    side: str = "r"
    open: float = 0.0
    bites: int = 0
    visible: bool = True
    held: bool = False
    eaten: float = 0.0         # share of a food that is gone (bites / bites_to_finish)


class PropWorld:
    """All props of a scene, their layout and their states over time."""

    def __init__(self, props: list[Prop]):
        self.props = {p.id: p for p in props}

    def __iter__(self):
        return iter(self.props.values())

    def get(self, pid: str) -> Prop | None:
        return self.props.get(pid)

    def owner_at(self, pid: str, t: float) -> str:
        owner = ""
        for ev in self.props[pid].events:
            if ev.t > t:
                break
            if ev.kind == "attach":
                owner = ev.who
            elif ev.kind in ("detach", "consume"):
                owner = ""
        return owner

    def held_by(self, who: str, t: float) -> list[str]:
        return [pid for pid in self.props if self.owner_at(pid, t) == who]

    def rest_pos(self, pid: str, t: float) -> tuple[float, float]:
        """Where the prop lies when nobody holds it (follows its parent)."""
        p = self.props[pid]
        x, y = p.x, p.y
        for ev in p.events:
            if ev.t > t:
                break
            if ev.kind == "place" and ev.pos is not None and ev.dur > 0 and t < ev.t + ev.dur:
                k = E.ease_in_out_cubic((t - ev.t) / ev.dur)          # move: slide there
                x, y = x + (ev.pos[0] - x) * k, y + (ev.pos[1] - y) * k
            elif ev.kind in ("detach", "place") and ev.pos is not None:
                x, y = ev.pos
        if p.parent and not any(e.kind in ("attach", "detach", "place") and e.t <= t
                                for e in p.events):
            par = self.props[p.parent]
            px, py = self.rest_pos(par.id, t)
            top = py - (par.size[1] if not p.inside else par.size[1] * 0.45)
            x, y = px + (x - par.x), top
        return x, y

    def state(self, pid: str, t: float, hand=None) -> PropState:
        p = self.props[pid]
        st = PropState(*self.rest_pos(pid, t))
        st.rotation = next((e.spin for e in reversed(p.events)
                            if e.kind == "detach" and e.t + e.dur <= t), p.rotation)
        opened = 0.0
        for ev in p.events:
            if ev.t > t:
                break
            if ev.kind == "open":
                opened = E.ease_out_back(min(1.0, (t - ev.t) / max(0.05, ev.dur)))
            elif ev.kind == "close":
                opened = 1 - E.ease_in_out_cubic(min(1.0, (t - ev.t) / max(0.05, ev.dur)))
            elif ev.kind == "attach":
                st.owner, st.side, st.held = ev.who, ev.side, True
                st.rotation = next((e.spin for e in reversed(p.events)
                                    if e.kind == "detach" and e.t + e.dur <= ev.t), p.rotation)
            elif ev.kind == "detach":
                st.owner, st.held = "", False
                if ev.dur > 0 and t - ev.t < ev.dur and ev.pos is not None and hand is not None:
                    # flight: from the hand at release to the landing spot
                    hx, hy, fd = hand(ev.who, ev.side, ev.t)
                    r0 = HELD_ANGLE.get(p.kind, 0.0) * fd
                    k = (t - ev.t) / ev.dur
                    st.x = hx + (ev.pos[0] - hx) * E.ease_out_cubic(k)
                    arc = -math.sin(math.pi * min(1.0, k * 1.15)) * 160 * p.scale
                    st.y = hy + (ev.pos[1] - hy) * E.ease_out_bounce(k) + arc * (1 - k)
                    st.rotation = r0 + (ev.spin - r0) * E.ease_out_cubic(k)
                elif ev.pos is not None:
                    st.rotation = ev.spin
            elif ev.kind == "bite":
                st.bites += 1
            elif ev.kind == "consume":
                st.visible = False
        st.open = opened
        if p.inside and p.parent:
            par_open = self.state(p.parent, t).open
            if not st.held and st.owner == "" and not any(
                    e.kind in ("attach", "detach") and e.t <= t for e in p.events):
                st.visible = st.visible and par_open > 0.45
        if st.held and hand is not None:
            hx, hy, fd = hand(st.owner, st.side, t)
            ang = p.spec.held_angle * fd
            att_ev = max((e for e in p.events if e.kind == "attach" and e.t <= t), key=lambda e: e.t)
            att = att_ev.t
            k = (t - att) / max(0.15, att_ev.dur)
            if k < 1:          # the last few centimetres: the prop settles into the fist
                w = E.ease_out_cubic(k)
                st.x, st.y = st.x + (hx - st.x) * w, st.y + (hy - st.y) * w
                st.rotation = st.rotation * (1 - w) + ang * w
            else:
                st.x, st.y, st.rotation = hx, hy, ang
        if p.kind in FOOD:
            st.eaten = min(1.0, st.bites / max(1, p.bites_to_finish))
            if st.bites >= p.bites_to_finish:
                st.visible = False
        return st

    def phase(self, pid: str, t: float) -> str:
        """inside | resting | moving | opening | held | flying | consumed."""
        p = self.props[pid]
        st = self.state(pid, t)
        if not st.visible:
            if p.inside and not any(e.kind in ("attach", "detach") and e.t <= t for e in p.events):
                return "inside"
            return "consumed"
        if st.held:
            return "held"
        for ev in reversed(p.events):
            if ev.t > t:
                continue
            if ev.kind == "detach" and ev.dur > 0 and t < ev.t + ev.dur:
                return "flying"
            if ev.kind == "place" and ev.dur > 0 and t < ev.t + ev.dur:
                return "moving"
            if ev.kind == "open" and t < ev.t + max(0.05, ev.dur):
                return "opening"
            break
        return "resting"

    def interact(self, verb: str, pid: str, t: float, who: str = "", side: str = "r",
                 pos: tuple | None = None, dur: float = 0.0, spin: float | None = None):
        """Record an interaction; returns the event added (None for approach/reach/hold)."""
        p = self.props[pid]
        if verb not in VERBS:
            raise ValueError(f"unknown verb {verb!r}; use one of {', '.join(VERBS)}")
        if verb not in p.spec.verbs:
            raise ValueError(f"{p.kind} '{pid}' does not support {verb!r}")
        if verb in ("approach", "reach"):
            return None
        if verb == "hold":
            if self.owner_at(pid, t) != who:
                raise ValueError(f"{who} does not hold '{pid}' at {t:.2f}s")
            return None
        if verb in ("grab", "lift"):
            ev = PropEvent(t, "attach", who, side, dur=0.3 if verb == "lift" else 0.0)
        elif verb == "move":
            if pos is None:
                raise ValueError("move needs a position")
            ev = PropEvent(t, "place", who, side, pos=pos, dur=dur or 0.5)
        elif verb in ("release", "drop"):
            if pos is None:
                raise ValueError(f"{verb} needs a landing position")
            if verb == "release":
                ev = PropEvent(t, "detach", who, side, pos=pos, dur=dur or 0.25,
                               spin=p.rotation if spin is None else spin)
            else:
                ev = PropEvent(t, "detach", who, side, pos=pos, dur=dur or 0.7,
                               spin=90.0 if spin is None else spin)
        else:
            ev = PropEvent(t, "consume", who)
        p.add(ev)
        return ev

    # -- drawing -----------------------------------------------------------------
    def draw(self, canvas, pid: str, t: float, hand=None):
        p = self.props[pid]
        st = self.state(pid, t, hand)
        if not st.visible:
            return
        c = CelCanvas(canvas, 100000, 100000)       # cel shading + outlines, never "huge"
        c.save()
        c.translate(st.x, st.y)
        c.scale(p.scale, p.scale)
        if st.rotation:
            c.rotate(st.rotation % 360)
        if st.held:                       # the fist holds the grip point, not the base
            gx, gy = p.spec.grip
            c.translate(-gx, -gy)
        DRAW.get(p.kind, _draw_food)(c, st, held=st.held)
        c.restore()


# -- drawing per kind (origin: bottom centre when resting, the grip when held) -------
def _draw_table(c, st, held=False):
    wood = (176, 122, 78)
    c.drawRect(skia.Rect(-230, -330, 230, -296), P(wood))
    c.drawRect(skia.Rect(-214, -296, 214, -270), P(dark(wood, 0.85)))
    for x in (-200, 170):
        c.drawRect(skia.Rect(x, -270, x + 30, 0), P(dark(wood, 0.9)))


def _draw_chair(c, st, held=False):
    wood = (150, 100, 70)
    c.drawRect(skia.Rect(-120, -420, -90, -210), P(wood))
    c.drawRect(skia.Rect(-130, -210, 130, -180), P(wood))
    for x in (-115, 95):
        c.drawRect(skia.Rect(x, -180, x + 22, 0), P(dark(wood, 0.9)))


def _draw_pizza_box(c, st, held=False):
    card = (214, 170, 110)
    y0 = -46 if not held else -23
    if st.open > 0.02:                       # the lid swings up and back, inside showing
        k = min(1.2, st.open)
        lid = skia.Path()
        h = 280 * min(1.0, k)
        lean = 40 * min(1.0, k)
        lid.moveTo(-150, y0)
        lid.lineTo(150, y0)
        lid.lineTo(150 + lean, y0 - h)
        lid.lineTo(-150 + lean, y0 - h)
        lid.close()
        c.drawPath(lid, P((236, 214, 176)))
        c.drawOval(skia.Rect(-80 + lean * 0.5, y0 - h * 0.75, 80 + lean * 0.5, y0 - h * 0.35),
                   P((226, 196, 150)))
        c.drawRect(skia.Rect(-140, y0 - 8, 140, y0 + 4), P((200, 158, 100)))      # empty base
        c.drawOval(skia.Rect(-60, y0 - 10, 20, y0 - 2), P((176, 120, 60), 140))  # grease spot
    c.drawRect(skia.Rect(-150, y0, 150, y0 + 46), P(card))
    font = skia.Font(skia.Typeface("DejaVu Sans", skia.FontStyle.Bold()), 26)
    c.drawString("PIZZA", -44, y0 + 33, font, P((180, 50, 40)))


def _draw_slice(c, st, held=False):
    # a triangle, tip up; the crust is the bottom edge (where the hand grips)
    path = skia.Path()
    path.moveTo(-60, 0)
    path.lineTo(60, 0)
    path.lineTo(0, -150)
    path.close()
    bites = min(3, int(round(st.eaten * 4)))          # holes show the share eaten, tip first
    for k in range(bites):                            # bites eat down from the tip
        hole = skia.Path()
        hole.addCircle(-14 + 26 * (k % 2), -150 + 46 * k, 46)
        path = skia.Op(path, hole, skia.PathOp.kDifference_PathOp) or path
    c.drawPath(path, P((248, 196, 82)))
    crust = skia.Path()
    crust.addRRect(skia.RRect.MakeRectXY(skia.Rect(-68, -16, 68, 8), 10, 10))
    c.drawPath(crust, P((196, 128, 60)))
    for dx, dy in ((-18, -48), (16, -80), (2, -112)):
        if dy > -150 + 46 * bites + 30:
            c.drawCircle(dx, dy, 13, P((200, 60, 50)))


def _draw_cup(c, st, held=False):
    c.drawRoundRect(skia.Rect(-35, -90, 35, 0), 10, 10, P((250, 250, 250)))
    c.drawArc(skia.Rect(25, -70, 60, -30), -90, 180, False, S((60, 60, 70), 8))


def _draw_phone(c, st, held=False):
    c.drawRoundRect(skia.Rect(-30, -110, 30, 0), 12, 12, P((40, 44, 52)))
    c.drawRect(skia.Rect(-24, -100, 24, -12), P((120, 190, 240)))


def _draw_laptop(c, st, held=False):
    c.drawRect(skia.Rect(-120, -160, 120, -14), P((70, 74, 82)))
    c.drawRect(skia.Rect(-108, -150, 108, -24), P((130, 190, 230)))
    c.drawRect(skia.Rect(-140, -14, 140, 0), P((100, 104, 112)))


def _draw_gift(c, st, held=False):
    c.drawRect(skia.Rect(-85, -150, 85, 0), P((220, 70, 90)))
    c.drawRect(skia.Rect(-12, -150, 12, 0), P((250, 210, 70)))
    c.drawRect(skia.Rect(-85, -88, 85, -64), P((250, 210, 70)))


def _draw_door(c, st, held=False):
    w = 300 * (1 - 0.7 * st.open)
    c.drawRect(skia.Rect(-150, -620, 150, 0), P((70, 60, 55)))
    c.drawRect(skia.Rect(-150, -620, -150 + w, 0), P((160, 110, 75)))
    c.drawCircle(-150 + w - 30, -300, 12, P((230, 200, 110)))


def _draw_food(c, st, held=False):
    c.drawCircle(0, -40, 42, P((220, 60, 60)))
    c.drawRect(skia.Rect(-4, -95, 4, -78), P((110, 80, 50)))


def _draw_cookie(c, st, held=False):
    """A big chocolate-chip cookie (ink outline, chips, bites taken out of the top)."""
    path = skia.Path()
    path.addCircle(0, -48, 46)
    bites = min(3, int(round(st.eaten * 4)))
    for k in range(bites):                            # round bites around the top edge
        hole = skia.Path()
        hole.addCircle(-30 + 30 * k, -96 + 4 * (k % 2), 22)
        path = skia.Op(path, hole, skia.PathOp.kDifference_PathOp) or path
    c.drawPath(path, P((214, 150, 72)))
    c.save()
    c.clipPath(path, skia.ClipOp.kIntersect, True)
    c.drawCircle(-10, -40, 40, P((228, 170, 92)))     # baked highlight
    for dx, dy, r in ((-20, -58, 8), (14, -66, 7), (20, -34, 8), (-14, -26, 7), (2, -48, 6), (-28, -40, 5)):
        c.drawCircle(dx, dy, r, P((84, 50, 32)))
    c.restore()
    c.drawPath(path, S((60, 40, 28), 6))


def _draw_plate(c, st, held=False):
    c.drawOval(skia.Rect(-100, -24, 100, 0), P((245, 245, 245)))


DRAW = {"table": _draw_table, "chair": _draw_chair, "pizza_box": _draw_pizza_box,
        "pizza_slice": _draw_slice, "cup": _draw_cup, "phone": _draw_phone,
        "laptop": _draw_laptop, "gift_box": _draw_gift, "door": _draw_door,
        "food": _draw_food, "plate": _draw_plate, "cookie": _draw_cookie}
PROP_KINDS = sorted(DRAW)
