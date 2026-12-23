"""Choreography: timed story beats → performers, prop interactions and cues.

For every character and beat this decides where they stand, which way they
face and what their body does, and turns object interactions into physical
steps that never teleport:

* `walk / run / sneak / tiptoe` "to" a spot, a prop or a character: the
  destination is the nearest free place (minimum separation, never walking
  through someone, never out of the safe frame), reached at gait speed;
  the rest of the beat is an idle (or a hold, when carrying something).
* `grab / take` a prop: walk next to it first if it is out of reach, reach
  it with arm IK (crouching for low targets), close the hand, then the prop
  is attached to the wrist and pulled to the chest.
* `open` a box / door: reach for the lid; it opens when the hand gets there.
* `eat / chew`: grab first if needed, then bite cycles: each bite removes
  a piece of the prop, plays `munch` and throws crumbs from the mouth.
* `drop`, or `fall` while holding something: the prop leaves the hand and
  flies on an arc to the floor (landing with a bounce).
* any other action while holding something keeps it in the hand.
* collision-aware placement: furniture standing on the floor is an obstacle.
  A character may lean in over a table's edge to reach something on it,
  but steps back out of the furniture before its next static action, and
  walking "to" a spot never ends inside furniture.
* food that is eaten up (its last bites, never put down again) is consumed.

It also adds the automatic cues the story did not spell out (crumbs, dust,
landing impacts, camera shakes) without duplicating the story's own.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from animation.rig2d.actions import MOVING, Beat, Performer
from animation.rig2d.gait import speed as gait_speed, style_for
from shorts.camera import ShakeTrigger
from shorts.props import FOOD, FURNITURE, Prop, PropEvent, PropWorld
from shorts.timeline import SoundEvent, VfxEvent

REACH = 0.9 * (150 + 140)          # comfortable arm reach (character units)
SHOULDER_Y = -224                  # shoulder height in a figure's local units (standing)
FOOT_Y = 185 + 175 + 12            # local y of the floor (thigh + shin + sole)
HOLD = (140, -137)                 # where a carried thing is held (x times facing)
MOUTH = (215, -322)              # fist position that puts a held slice's tip at the mouth
SKIT_TO_RIG = {"open": "reach", "drop": "reach", "talk": "talk"}


@dataclass
class Cues:
    sounds: list = field(default_factory=list)
    vfx: list = field(default_factory=list)
    shakes: list = field(default_factory=list)

    def sound(self, name, t, volume=1.0, existing=()):
        if any(s.name == name and abs(s.t - t) < 0.35 for s in list(existing) + self.sounds):
            return
        self.sounds.append(SoundEvent(name, round(t, 3), volume))

    def effect(self, kind, start, end, who, anchor="head", seed=0, scale=1.0, existing=()):
        if any(v.kind == kind and v.who == who and abs(v.start - start) < 0.35
               for v in list(existing) + self.vfx):
            return
        self.vfx.append(VfxEvent(kind, round(start, 3), round(end, 3), who, anchor, scale=scale,
                                 seed=seed))


class Choreographer:
    def __init__(self, story, tl, stage, chars, scale, envelope, fps, seed_of):
        self.story, self.tl, self.stage = story, tl, stage
        self.chars, self.scale, self.fps = chars, scale, fps
        self.envelope, self.seed_of = envelope, seed_of
        self.names = [c["name"] for c in story["characters"]]
        self.psc = sum(scale.values()) / len(scale)
        self.cues = Cues()
        self._x_at = {}
        self._hand = {}
        self.world = self._build_props()
        stage.obstacles = [(p.id, p.x - p.size[0] / 2, p.x + p.size[0] / 2) for p in self.world
                           if p.kind in FURNITURE and not p.parent]

    # -- props layout ------------------------------------------------------------------
    def _build_props(self) -> PropWorld:
        st, out = self.stage, []
        for p in self.story.get("props", []):
            pr = Prop(p["id"], p["kind"], scale=self.psc, parent=p.get("on") or p.get("in") or "",
                      inside=bool(p.get("in")), layer=2)
            pr.x = st.spot(p.get("at") or "center") if not pr.parent else 0.0
            pr.y = st.ground
            out.append(pr)
        world = PropWorld(out)
        for pr in out:                     # children: centred on their parent
            if pr.parent:
                par = world.get(pr.parent)
                pr.x = par.x
                pr.y = par.top() if not pr.inside else par.y - par.size[1] * 0.45
        return world

    def grip_point(self, pid: str, t: float) -> tuple[float, float]:
        """World point a hand goes to for a prop (its middle, or a box's lid edge)."""
        p = self.world.get(pid)
        x, y = self.world.rest_pos(pid, t)
        st = self.world.state(pid, t)
        w, h = p.size
        if p.kind == "pizza_slice" and abs((st.rotation % 180) - 90) < 1:
            d = 1 if st.rotation % 360 < 180 else -1
            return x + d * 75 * p.scale, y - 10 * p.scale      # lying on the floor
        if p.kind in ("pizza_box", "gift_box", "laptop"):
            return x, y - h
        if p.kind == "door":
            return x, y - h * 0.5
        return x, y - h * 0.4

    def stand_for(self, nm: str, wx: float, wy: float, from_x: float) -> float:
        """Where to stand so the hand reaches (wx, wy) comfortably, on the near side."""
        sc = self.scale[nm]
        ly = (wy - self.stage.ground) / sc + FOOT_Y
        crouch = max(0.0, min(1.0, (ly - 60) / 260))
        shoulder = SHOULDER_Y + 250 * crouch           # crouching lowers the shoulders
        dy = ly - shoulder
        horiz = math.sqrt(max(0.0, REACH ** 2 - dy * dy)) * 0.95 + 30.0   # full reach + lean
        horiz = max(70.0, horiz)
        side = -1 if from_x <= wx else 1
        return wx + side * horiz * sc

    def to_local(self, nm: str, x: float, wx: float, wy: float) -> tuple[float, float]:
        sc = self.scale[nm]
        return (wx - x) / sc, (wy - self.stage.ground) / sc + FOOT_Y

    # -- main pass -----------------------------------------------------------------------
    def run(self):
        st = self.stage
        homes = {c["name"]: c.get("home") for c in self.story["characters"]}
        default = {1: ["center"], 2: ["left", "right"], 3: ["left", "center", "right"]}[
            min(3, len(self.names))]
        x, first = {}, {}
        for b in self.tl.beats:
            for a in b["actions"]:
                first.setdefault(a["who"], a)
        for i, nm in enumerate(self.names):
            home = homes.get(nm) or default[i]
            x[nm] = st.spot(home)
            fa = first.get(nm, {})
            if fa.get("do") in MOVING and fa.get("to", "").startswith("offscreen") is False \
                    and self.tl.beats[0]["actions"] and all(
                        a["who"] != nm for a in self.tl.beats[0]["actions"]):
                x[nm] = st.spot("offscreen_left" if x[nm] <= st.center else "offscreen_right")
        emotion = {nm: "neutral" for nm in self.names}
        prop = {nm: "" for nm in self.names}
        holding: dict[str, str] = {nm: "" for nm in self.names}
        hand: dict[str, str] = {nm: "r" for nm in self.names}
        beats = {nm: [] for nm in self.names}
        last_fd: dict[str, int] = {}
        self.hand_props = {nm: [] for nm in self.names}
        existing_s, existing_v = self.tl.sounds, self.tl.vfx
        for bi, b in enumerate(self.tl.beats):
            start, end = b["start"], b["end"]
            acts = {a["who"]: a for a in b["actions"]}
            focus = b.get("focus") or (b["actions"][0]["who"] if b["actions"] else None)
            for nm in self.names:
                a = acts.get(nm)
                act = a["do"] if a else ("hold" if holding[nm] else "idle")
                if a:
                    emotion[nm] = a["emotion"]
                    if a.get("prop"):
                        prop[nm] = "" if a["prop"] == "none" else a["prop"]
                emo = emotion[nm]
                others = [o for o in self.names if o != nm and not st.is_offscreen(x[o])]
                look_x = x[focus] if focus and focus != nm and focus in x else (
                    sum(x[o] for o in others) / len(others) if others else None)
                fd = 1 if (look_x if look_x is not None else st.center) >= x[nm] else -1
                facing = 0.35 * fd if look_x is not None else 0.1
                say = (a or {}).get("say", "")
                t0 = start + float((a or {}).get("at") or 0.0)
                segs: list[Beat] = []
                if t0 > start + 1e-3:
                    segs.append(Beat(start, t0, "hold" if holding[nm] else "idle", emo, False, "",
                                     x[nm], x[nm], facing))
                tgt = (a or {}).get("target", "")
                tgt_prop = self.world.get(tgt) if tgt else None
                interacting = tgt_prop is not None and act in ("grab", "take", "eat", "chew", "open",
                                                               "reach") and holding[nm] != tgt
                if not interacting and act not in MOVING and act != "fall" \
                        and st.blocked(x[nm])[1] > st.body_half * 0.25 and end - t0 > 0.9:
                    out_x = st.clear_of_furniture(x[nm], prefer=st.spot(homes.get(nm) or default[min(
                        self.names.index(nm), len(default) - 1)]))
                    out_x = st.free_spot(out_x, [x[o] for o in others], avoid_furniture=True)
                    if abs(out_x - x[nm]) > 20:          # a small step back from the table
                        step_t = min(0.55 + abs(out_x - x[nm]) / (3.2 * st.frame_w), (end - t0) * 0.4)
                        d = 1 if out_x > x[nm] else -1
                        carry = {"hold_at": (-d * HOLD[0], HOLD[1]), "side": hand[nm]} if holding[nm] else {}
                        segs.append(Beat(t0, t0 + step_t, "walk", emo, False, "", x[nm], out_x,
                                         -0.35 * d if look_x is not None else 0.35 * d, **carry))
                        x[nm], t0 = out_x, t0 + step_t
                        fd = 1 if (look_x if look_x is not None else st.center) >= x[nm] else -1
                        facing = 0.35 * fd if look_x is not None else 0.1
                kind = act
                # interactions with props need the prop within reach: walk there first
                if tgt_prop is not None and act in ("grab", "take", "eat", "chew", "open", "reach") \
                        and not (act in ("eat", "chew") and holding[nm] == tgt):
                    gx, gy = self.grip_point(tgt, t0)
                    stand = self.stand_for(nm, gx, gy, x[nm])
                    stand = st.free_spot(stand, [x[o] for o in others], start=x[nm])
                    if abs(stand - x[nm]) > 30:
                        walk_t = self._walk_time(nm, "walk", emo, abs(stand - x[nm]))
                        walk_t = min(walk_t, (end - t0) * 0.55)
                        segs.append(Beat(t0, t0 + walk_t, "walk", emo, False, "", x[nm], stand,
                                         0.35 * (1 if stand > x[nm] else -1)))
                        x[nm], t0 = stand, t0 + walk_t
                    fd = 1 if gx >= x[nm] else -1
                    facing = 0.35 * fd
                    gx, gy = self.grip_point(tgt, t0)
                side = "l" if fd > 0 else "r"
                hold_at = (fd * HOLD[0], HOLD[1])
                mouth_at = (fd * MOUTH[0], MOUTH[1])
                if act in MOVING:
                    self._hand = hand
                    segs += self._move(nm, a, act, emo, say, t0, end, x, others, facing, holding)
                elif tgt_prop is not None and act in ("grab", "take"):
                    dur = end - t0
                    segs.append(Beat(t0, end, "grab", emo, bool(say), say, x[nm], x[nm], facing,
                                     target=self.to_local(nm, x[nm], gx, gy), hold_at=hold_at,
                                     side=side, blend_in=0.2))
                    tgt_prop.add(PropEvent(t0 + 0.47 * dur, "attach", nm, side))
                    holding[nm], hand[nm] = tgt, side
                elif tgt_prop is not None and act in ("open", "reach"):
                    dur = end - t0
                    segs.append(Beat(t0, end, "reach", emo, bool(say), say, x[nm], x[nm], facing,
                                     target=self.to_local(nm, x[nm], gx, gy), side=side))
                    if act == "open":
                        tgt_prop.add(PropEvent(t0 + min(0.5 * dur, 0.9), "open", nm, dur=0.35))
                elif act in ("eat", "chew") and (tgt_prop is not None or holding[nm]):
                    pid = tgt if tgt_prop is not None else holding[nm]
                    if holding[nm] == pid and nm in last_fd:     # keep facing: no hand swap
                        fd = last_fd[nm]
                        facing = 0.35 * fd
                        hold_at = (fd * HOLD[0], HOLD[1])
                        mouth_at = (fd * MOUTH[0], MOUTH[1])
                    if holding[nm] != pid:          # pick it up first
                        g_end = t0 + min(1.4, (end - t0) * 0.5)
                        gx, gy = self.grip_point(pid, t0)
                        segs.append(Beat(t0, g_end, "grab", emo, False, "", x[nm], x[nm], facing,
                                         target=self.to_local(nm, x[nm], gx, gy), hold_at=hold_at,
                                         side=side, blend_in=0.2))
                        self.world.get(pid).add(PropEvent(t0 + 0.47 * (g_end - t0), "attach", nm, side))
                        holding[nm], hand[nm] = pid, side
                        t0 = g_end
                    side = hand[nm]
                    segs.append(Beat(t0, end, "chew", emo, False, "", x[nm], x[nm], facing,
                                     hold_at=hold_at, mouth_at=mouth_at, side=side, blend_in=0.35))
                    k = 0
                    while t0 + 0.45 + 1.6 * k < end - 0.1:
                        tb = t0 + 0.45 + 1.6 * k
                        self.world.get(pid).add(PropEvent(tb, "bite", nm))
                        self.cues.sound("munch", tb, 0.9, existing_s)
                        self.cues.effect("crumbs", tb, tb + 0.9, nm, "mouth", seed=bi * 7 + k,
                                         existing=existing_v)
                        k += 1
                elif act == "drop" and holding[nm]:
                    segs.append(Beat(t0, end, "reach", emo, bool(say), say, x[nm], x[nm], facing,
                                     target=(fd * 170, 60), side=hand[nm]))
                    self._x_at = dict(x)
                    self._release(nm, holding[nm], hand[nm], t0 + 0.35, x[nm] + fd * 0.12 * st.frame_w)
                    holding[nm] = ""
                elif act == "fall":
                    segs.append(Beat(t0, end, "fall", emo, bool(say), say, x[nm], x[nm], facing))
                    self._x_at = dict(x)
                    if holding[nm]:
                        land = x[nm] + fd * 0.42 * st.frame_w
                        land = st.clamp_on_screen(land)
                        self._release(nm, holding[nm], hand[nm], t0 + 0.04, land)
                        holding[nm] = ""
                    self.cues.sound("impact", t0 + 0.45, 0.9, existing_s)
                    self.cues.effect("dust", t0 + 0.45, t0 + 1.2, nm, "feet", seed=bi,
                                     existing=existing_v)
                    self.cues.shakes.append(ShakeTrigger(t0 + 0.45, 18))
                else:
                    rig = SKIT_TO_RIG.get(act, act)
                    if holding[nm] and rig in ("idle", "listen", "hold", "nod", "sigh", "think"):
                        rig = "hold"
                    bt = Beat(t0, end, rig, emo, bool(say), say, x[nm], x[nm], facing,
                              hold_at=hold_at, side=hand[nm] if holding[nm] else None)
                    segs.append(bt)
                if act in ("shock", "angry") and b.get("camera") == "punch":
                    pass
                if act == "jump":
                    self.cues.effect("dust", t0 + 0.85, t0 + 1.4, nm, "feet", seed=bi,
                                     existing=existing_v)
                if segs:
                    last_fd[nm] = 1 if segs[-1].facing >= 0 else -1
                beats[nm] += segs
                self.hand_props[nm].append((start, end, prop[nm]))
        for p in self.world:                             # food eaten up is consumed
            if p.kind not in FOOD:
                continue
            bites = [e for e in p.events if e.kind == "bite"]
            if len(bites) >= 2 and not any(e.kind in ("detach", "place") and e.t > bites[-1].t
                                           for e in p.events):
                p.bites_to_finish = len(bites)
        for s in self.tl.shots:                          # punchline zooms kick the camera
            if s.kind == "punch":
                self.cues.shakes.append(ShakeTrigger(s.start + 0.05, 12))
        for ev in self.tl.sounds:
            if ev.name in ("impact", "vine_boom", "thud", "crash"):
                self.cues.shakes.append(ShakeTrigger(ev.t, 10 if ev.name != "vine_boom" else 7))
        performers = {nm: Performer(nm, self._fill(beats[nm]), seed=self.seed_of(nm),
                                    envelope=self.envelope, fps=self.fps, scale=self.scale[nm],
                                    leg=self.chars[nm].thigh + self.chars[nm].shin)
                      for nm in self.names}
        return performers

    def _fill(self, segs: list[Beat]) -> list[Beat]:
        """Sorted, gap-free list (an idle fills any hole)."""
        segs = sorted(segs, key=lambda b: b.start)
        out = []
        for b in segs:
            if out and b.start > out[-1].end + 1e-6:
                out.append(Beat(out[-1].end, b.start, "idle", b.emotion, False, "",
                                out[-1].x_to, out[-1].x_to, out[-1].facing))
            if out and b.start < out[-1].end - 1e-6:
                out[-1].end = b.start
            out.append(b)
        return out

    def _walk_time(self, nm, act, emo, dist):
        leg = self.chars[nm].thigh + self.chars[nm].shin
        v = gait_speed(style_for(act, emo), leg) * self.scale[nm]
        return max(0.6, dist / max(1.0, v) + 0.3)

    def _move(self, nm, a, act, emo, say, t0, end, x, others, facing, holding):
        st = self.stage
        to = a.get("to") or ""
        if to in self.world.props:
            gx, gy = self.grip_point(to, t0)
            p = self.world.get(to)
            if p.kind in ("table", "chair", "door"):     # stand beside furniture
                half = p.size[0] / 2 + 0.06 * st.frame_w
                target = p.x + (-half if x[nm] <= p.x else half)
            else:
                target = self.stand_for(nm, gx, gy, x[nm])
        elif to in self.names:
            d = 1 if x[nm] <= x[to] else -1
            target = x[to] - d * st.min_gap
        elif to:
            target = st.spot(to)
        else:
            target = x[nm]
        if abs(target - x[nm]) < 50:                      # moving "to" where you are: cross over
            target = st.spot("right" if x[nm] <= st.center else "left")
        target = st.free_spot(target, [x[o] for o in self.names if o != nm], start=x[nm],
                              avoid_furniture=True)
        walk_t = min(end - t0, self._walk_time(nm, act, emo, abs(target - x[nm])))
        d = 1 if target >= x[nm] else -1
        carry = {}
        if holding[nm]:                         # the carrying hand stays on its hold point
            carry = {"hold_at": (d * HOLD[0], HOLD[1]), "side": self._hand.get(nm, "r")}
        mv = Beat(t0, t0 + walk_t, act, emo, bool(say), say, x[nm], target, 0.35 * d, **carry)
        out = [mv]
        if act == "run":
            self.cues.effect("motion_lines", t0, t0 + walk_t, nm, "body", seed=int(t0 * 10),
                             existing=self.tl.vfx)
            self.cues.effect("dust", t0 + walk_t - 0.05, t0 + walk_t + 0.6, nm, "feet",
                             seed=int(t0 * 10) + 1, existing=self.tl.vfx)
        if end - (t0 + walk_t) > 0.05:
            out.append(Beat(t0 + walk_t, end, "hold" if holding[nm] else "idle", emo, bool(say),
                            say, target, target, 0.35 * d if not st.is_offscreen(target) else facing,
                            **carry))
        x[nm] = target
        return out

    def _release(self, nm, pid, side, t, land_x):
        p = self.world.get(pid)
        lie = p.kind == "pizza_slice"
        land_y = self.stage.ground - (60 * p.scale if lie else 0)
        x0 = self._x_at.get(nm, land_x)
        spin = (450 if land_x >= x0 else -450) if lie else (360 if land_x >= x0 else -360)
        p.add(PropEvent(t, "detach", nm, side, pos=(land_x, land_y), dur=0.7, spin=spin))
        self.cues.effect("dust", t + 0.7, t + 1.2, "", "world", seed=int(t * 10))
        self.cues.vfx[-1].pos = (land_x, self.stage.ground)
        self.cues.vfx[-1].scale = 0.6
