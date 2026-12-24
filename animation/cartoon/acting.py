"""Cartoon acting: hand shapes, acting beats and pose-level follow-through (C5).

Three things, all on top of the existing rig and timelines (nothing here
changes `animation/rig2d`):

1. `hand_shapes(pose, ctx) -> (l_shape, r_shape)`: which hand drawing each hand
   uses (`HAND_SHAPES`): the held-prop grip, the action's own hand (point, wave,
   thumbs up, fist), the emotion (an angry hanging hand clenches), and a
   relaxed hand at rest. The puppet (C2) calls it for every hand.

2. `ActingPerformer`: C2's `CartoonPerformer` plus acting beats, each built
   from anticipation, the main action with overshoot, and follow-through:

   | action | what it does |
   |---|---|
   | `notice` | double take: the eyes catch it, the head glances and looks away, a blink, a small dip (anticipation), then the head snaps back with overshoot |
   | `pause` | dramatic pause: holds the previous beat's last pose, alive (breath, a slow drift), no blink |
   | `react` | startle: dip, recoil back with a hop and hands to the chest, settle curious |
   | `take` | big surprise take: crouch, pop up and back with arms flung out, a tremble in the hold, settle |
   | `pickup` | anticipation, reach and crouch, hover, close the grip, lift with overshoot (`attach_time`) |
   | `inspect` | holds the prop up, head tilted, eyes on it |
   | `drop` | hand opens (`release_time`), arm flicks down, eyes follow the fall |
   | `catch` | hands open toward the catch point, close on it (`catch_time`), the arm gives |
   | `gesture` | an emotional gesture picked by the beat's emotion |
   | `carry` | a walk with the prop kept on `hold_at` |

   Every other action (walk, run, reach, grab, throw, wave, point, shock, ...)
   is unchanged.

3. Pose-level secondary motion inside `ActingPerformer.pose`: the head
   overlaps the body (it lags and overshoots changes of lean), the forearms
   follow through after the upper arm moves, the body settles (lean and squash
   overshoot when a move stops), a small breathing nod, and eye micro-saccades.
   Like `secondary.py`, these springs are simulated afresh every frame over a
   short sampled window, so a pose depends only on t.
"""
from __future__ import annotations

import math
import zlib
from dataclasses import dataclass

from animation import easing as E
from animation.cartoon.interfaces import HAND_SHAPES, POSE_HAND_TO_SHAPE
from animation.cartoon.motion import CartoonPerformer, side_squat
from animation.cartoon.secondary import follow, sample_times
from animation.rig2d.actions import MOVING, Performer, _crouch, _low, set_arm
from animation.rig2d.rig import Pose

POSE_WINDOW = 0.5            # seconds of history for the pose-level springs
ACTING_ACTIONS = ("notice", "pause", "react", "take", "pickup", "inspect", "drop", "catch",
                  "gesture", "carry")
PICKUP = {"antic": 0.10, "reach": 0.48, "hover": 0.58, "grip": 0.64, "lift": 0.66}
PICKUP_SQUAT = 1.6          # squat depth for a pickup, relative to a plain reach
PICKUP_DROP = 150.0         # hip drop of a full planted squat (units)
PICKUP_LEAN = 40.0          # forward lean of a full squat (degrees)
SETTLE_STEP = (0.80, 0.90, 1.0)   # beat fractions: the settle step after a pickup, foot by foot
STEP_LIFT = 34.0            # how high a settle step lifts the foot (units)
DROP_AT = 0.12               # share of a drop beat at which the hand opens
CATCH_AT = 0.62              # share of a catch beat at which the hands close
THROW_RELEASE = 0.47         # seconds into a throw beat (motion.throw opens the hand)
NO_KEEP_HOLD = ("pickup", "drop", "catch", "take")    # these move the hand themselves


def _c(x: float) -> float:
    return max(0.0, min(1.0, x))


def _seg(u: float, a: float, b: float) -> float:
    """0..1 progress of u through [a, b]."""
    return _c((u - a) / max(1e-6, b - a))


def _bump(u: float, a: float, b: float) -> float:
    """0 -> 1 -> 0 over [a, b] (a sine bump)."""
    k = _seg(u, a, b)
    return math.sin(math.pi * k) if 0 < k < 1 else 0.0


# ----------------------------------------------------------------------------- hands
GRIP_ACTIONS = ("grab", "hold", "chew", "carry", "inspect", "drink", "eat", "phone")


def hand_shape(pose: Pose, side: str, ctx=None) -> str:
    """One hand's drawing, from the prop, the pose's hand, the arm and the emotion."""
    extras = (getattr(ctx, "extras", None) or {}) if ctx is not None else {}
    if side in (extras.get("grip", ()) or ()):
        return "grip"                              # holding a prop
    kind = getattr(pose, f"{side}_hand", "open")
    if kind in HAND_SHAPES and kind != "open":
        return kind                                # the action chose it
    shape = POSE_HAND_TO_SHAPE.get(kind, "relaxed")
    if shape != "open":
        return shape
    a = abs(getattr(pose, f"{side}_arm", 0.0))
    fore = abs(getattr(pose, f"{side}_fore", 0.0))
    reach = getattr(pose, f"{side}_reach_w", 0.0)
    if a > 125 and fore >= 20 and reach < 0.3:
        return "wave"                              # hand up by the head, forearm swinging
    if a < 30 and reach < 0.3:                     # hanging down
        if getattr(pose, "emotion", "") in ("angry", "determined"):
            return "fist"
        return "relaxed"
    return "open"


def hand_shapes(pose: Pose, ctx=None) -> tuple[str, str]:
    """(left, right) hand drawings, each one of HAND_SHAPES."""
    return hand_shape(pose, "l", ctx), hand_shape(pose, "r", ctx)


# ----------------------------------------------------------------------------- acting beats
def notice(p, u, dur, fd, side, other, beat, perf):
    """Double take."""
    glance = _bump(u, 0.06, 0.34)                  # first glance, then away: not registered yet
    dart = E.ease_out_cubic(_seg(u, 0.0, 0.07)) * (1 - _bump(u, 0.26, 0.5) * 0.9)
    antic = _bump(u, 0.34, 0.5)                    # dip away before the snap
    snap = E.ease_out_back(_seg(u, 0.46, 0.66), 2.6)
    p.eye_x = fd * (0.85 * dart * (1 - _seg(u, 0.24, 0.32)) + 0.95 * _seg(u, 0.44, 0.5))
    p.eye_y = 0.5 * max(dart * (1 - _seg(u, 0.24, 0.32)), _seg(u, 0.44, 0.5))
    p.head += fd * (5 * glance - 4 * antic + 13 * snap)
    p.lean += fd * (-2 * antic + 4 * snap)
    p.look += 0.12 * fd * snap
    p.squash = 1.0 - 0.035 * antic + 0.03 * _bump(u, 0.46, 0.8)
    p.lift = 9 * _bump(u, 0.46, 0.72)
    p.blink = 1.0 if 0.36 < u < 0.44 else 0.0
    p.emotion = "neutral" if u < 0.46 else ("surprised" if u < 0.95 else (beat.emotion if beat.emotion != "neutral" else "curious"))
    p.mouth = 0.45 * _bump(u, 0.5, 1.0)
    p.viseme = "o"
    set_arm(p, side, 8 + 10 * snap, 10 + 20 * snap, fd)
    set_arm(p, other, 8 + 6 * snap, 8 + 14 * snap, fd)


def pause(p, u, dur, fd, side, other, beat, perf):
    """Dramatic pause: the previous beat's last pose, held but alive."""
    i = next((k for k, b in enumerate(perf.beats) if b is beat), 0)
    if i == 0:
        return
    held, _ = Performer.pose(perf, beat.start - 1e-4)
    for k, v in held.__dict__.items():
        setattr(p, k, v)
    drift = E.ease_in_out_cubic(_c(u / max(0.3, dur)))
    p.head += fd * 1.5 * drift                    # a moving hold, never frozen
    p.lean += 0.4 * math.sin(u * 2.1)
    p.blink = 0.0
    if beat.emotion != "neutral":
        from animation.rig2d.actions import FACE_EMOTION
        p.emotion = FACE_EMOTION.get(beat.emotion, beat.emotion)


def react(p, u, dur, fd, side, other, beat, perf):
    """Startle: dip, recoil back with a little hop and hands to the chest, settle."""
    antic = _bump(u, 0.0, 0.16)
    rec = E.ease_out_back(_seg(u, 0.1, 0.36), 2.0)
    settle = E.ease_in_out_cubic(_seg(u, 0.45, max(0.6, dur)))
    k = rec * (1 - 0.65 * settle)
    p.squash = 1.0 - 0.05 * antic + 0.05 * _bump(u, 0.1, 0.4)
    p.lift = 22 * _bump(u, 0.1, 0.42)
    p.lean = fd * (3 * antic - 12 * k)
    p.head = -fd * 7 * k + fd * 6 * settle
    set_arm(p, side, 8 + 22 * k, 8 + 128 * k, fd)       # hands up to the chest
    set_arm(p, other, 8 + 16 * k, 8 + 132 * k, fd)
    setattr(p, f"{side}_hand", "open")
    setattr(p, f"{other}_hand", "open")
    p.eye_x = 0.7 * fd
    p.eye_y = 0.35
    p.emotion = "surprised" if u < 0.6 else (beat.emotion if beat.emotion != "neutral" else "curious")
    p.mouth = 0.5 * _bump(u, 0.1, 0.6)
    p.viseme = "o"


def take(p, u, dur, fd, side, other, beat, perf):
    """Big surprise take: crouch, pop up and back, arms out, tremble, settle."""
    antic = E.ease_in_out_cubic(_seg(u, 0.0, 0.14)) * (1 - _seg(u, 0.14, 0.2))
    pop = E.ease_out_back(_seg(u, 0.14, 0.34), 2.4)
    settle = E.ease_in_out_cubic(_seg(u, max(0.9, dur - 0.55), dur))
    k = pop * (1 - 0.75 * settle)
    p.squash = 1.0 - 0.08 * antic + 0.1 * _bump(u, 0.14, 0.42)
    p.lift = 34 * _bump(u, 0.14, 0.5)
    p.lean = fd * (5 * antic - 9 * k)
    p.head = fd * 4 * antic - fd * 10 * k
    trem = math.sin(u * 47) * _bump(u, 0.4, max(0.8, dur - 0.4))
    p.lean += 0.9 * trem
    p.head += 1.2 * trem
    set_arm(p, side, 8 - 4 * antic + 92 * k, 8 + 30 * k, fd)
    set_arm(p, other, 8 - 4 * antic + 104 * k, 8 + 38 * k, fd)
    setattr(p, f"{other}_hand", "open")
    if side not in perf.grip_sides(beat.start + u):
        setattr(p, f"{side}_hand", "open")
    p.emotion = "surprised"
    p.mouth = 0.82 * pop * (1 - 0.6 * settle)
    p.viseme = "o"
    p.eye_y = -0.15 * k
    p.sway = -0.6 * fd * k


def pickup(p, u, dur, fd, side, other, beat, perf):
    """Pick something up: anticipation, reach and crouch, hover, grip, lift."""
    tgt = beat.target or (fd * 150.0, 300.0)
    hold = beat.hold_at or (fd * 95.0, 40.0)
    un = u / max(0.1, dur)
    A, R, H, G, L = (PICKUP[k] for k in ("antic", "reach", "hover", "grip", "lift"))
    antic = _bump(un, 0.0, A * 1.6)
    w = E.ease_in_out_cubic(_seg(un, A * 0.6, R))
    hover = (tgt[0], tgt[1] - 34 + 2.5 * math.sin(u * 19) * _bump(un, R, H))
    down = E.ease_in_out_cubic(_seg(un, H, G))
    lift = E.ease_out_back(_seg(un, L, 1.0), 1.5)
    x = hover[0] + (tgt[0] - hover[0]) * down
    y = hover[1] + (tgt[1] - hover[1]) * down
    x, y = x + (hold[0] - x) * lift, y + (hold[1] - y) * lift
    setattr(p, f"{side}_reach", (x, y))
    setattr(p, f"{side}_reach_w", w)
    # squat deeper than the target's height alone asks: the arm then reaches it bent,
    # with room to hover above it and come down
    crouch = min(1.0, _low(tgt, w) * PICKUP_SQUAT) * (1 - E.ease_in_out_cubic(_seg(un, L, 0.92)))
    stance = perf.stance(p.turn, beat) if hasattr(perf, "stance") else None
    if stance is not None:
        # feet planted on the idle stance; the hips drop and the knees bend over them
        # (posed leg angles would carry the feet forward and slide them back on the lift)
        # ... and after the lift a settle step, one foot then the other, onto the idle
        # stance, so the next standing beat starts where the feet already are
        end = perf.idle_stance(p.turn)
        order = sorted((0, 1), key=lambda i: stance[i][0] - end[i][0])   # the back foot first
        feet = list(stance)
        for n, i in enumerate(order):
            k = E.ease_in_out_cubic(_seg(un, SETTLE_STEP[n], SETTLE_STEP[n + 1]))
            x0, x1 = stance[i][0], end[i][0]
            feet[i] = (x0 + (x1 - x0) * k, STEP_LIFT * math.sin(math.pi * k) * min(1.0, abs(x1 - x0) / 20), 0.0)
        p.l_foot, p.r_foot = feet
        p.feet_w = 1.0
        p.hip_drop = PICKUP_DROP * crouch
        p.lean += fd * PICKUP_LEAN * crouch
        p.head += fd * 8 * crouch
    else:                                          # no rig to plant on: posed squat
        _crouch(p, crouch, fd)
        side_squat(p)                              # a turned body squats, knees forward
    p.lean += fd * (-4 * antic + 3 * w * (1 - lift)) - fd * 4 * _bump(un, 0.8, 1.0)
    p.head += fd * (5 * w * (1 - lift)) - fd * 3 * antic
    p.eye_x = 0.7 * fd
    p.eye_y = 0.65 * (1 - lift) + 0.2 * lift
    set_arm(p, other, 8 + 14 * w, 10 + 20 * w, fd)       # the free arm balances
    holding = side in perf.grip_sides(beat.start + u)
    setattr(p, f"{side}_hand", "grip" if holding else "open")
    if 0.5 < un < 0.8:
        p.emotion = "curious"


def inspect(p, u, dur, fd, side, other, beat, perf):
    """Hold the prop up to look at it: head tilted, eyes on it."""
    hold = beat.hold_at or (fd * 110.0, -60.0)
    setattr(p, f"{side}_reach", (hold[0] + 3 * math.sin(u * 1.7), hold[1] + 5 * math.sin(u * 2.3)))
    setattr(p, f"{side}_reach_w", 1.0)
    tilt = E.ease_in_out_cubic(_c(u / 0.5))
    p.head += fd * (8 * tilt + 2.5 * math.sin(u * 1.3))
    p.lean += fd * 2 * tilt
    p.eye_x = 0.55 * fd
    p.eye_y = 0.2
    set_arm(p, other, 10, 12, fd)
    setattr(p, f"{side}_hand", "grip")


def drop(p, u, dur, fd, side, other, beat, perf):
    """Let go: the hand opens, the arm flicks down and settles; eyes follow the fall."""
    hold = beat.hold_at or (fd * 95.0, 40.0)
    rel = _seg(u / max(0.1, dur), DROP_AT, DROP_AT + 0.4)
    setattr(p, f"{side}_reach", (hold[0], hold[1] + 30 * E.ease_out_cubic(rel)))
    setattr(p, f"{side}_reach_w", 1.0 - E.ease_in_out_cubic(rel))
    set_arm(p, side, 12 + 20 * _bump(u / max(0.1, dur), DROP_AT, 0.7), 8, fd)
    setattr(p, f"{side}_hand", "open")
    look = E.ease_out_cubic(_seg(u / max(0.1, dur), DROP_AT, DROP_AT + 0.3))
    p.eye_x = 0.6 * fd
    p.eye_y = 0.2 + 0.7 * look
    p.head += fd * 6 * look


def catch(p, u, dur, fd, side, other, beat, perf):
    """Hands open toward the catch point, close on it, the arm gives with the weight."""
    tgt = beat.target or (fd * 140.0, -20.0)
    hold = beat.hold_at or (fd * 95.0, 40.0)
    un = u / max(0.1, dur)
    w = E.ease_out_cubic(_seg(un, 0.0, CATCH_AT - 0.08))
    give = _bump(un, CATCH_AT, min(1.0, CATCH_AT + 0.3))
    back = E.ease_in_out_cubic(_seg(un, CATCH_AT + 0.12, 1.0))
    x = tgt[0] + (hold[0] - tgt[0]) * back
    y = tgt[1] + (hold[1] - tgt[1]) * back + 28 * give
    setattr(p, f"{side}_reach", (x, y))
    setattr(p, f"{side}_reach_w", w)
    p.squash = 1.0 - 0.04 * give
    p.lean += fd * (4 * w - 5 * give)
    p.eye_x = 0.7 * fd
    p.eye_y = -0.2 * (1 - back)
    holding = side in perf.grip_sides(beat.start + u)
    setattr(p, f"{side}_hand", "grip" if holding else "open")


GESTURES = {"happy": "thumbs_up", "joyful": "thumbs_up", "excited": "fist", "angry": "fist",
            "determined": "fist", "sad": "chest", "scared": "hands_up", "surprised": "cheeks",
            "curious": "shrug", "confused": "shrug", "neutral": "open_palm"}


def gesture(p, u, dur, fd, side, other, beat, perf):
    """An emotional gesture, picked by the beat's emotion."""
    kind = GESTURES.get(beat.emotion, "open_palm")
    k = E.ease_out_back(_seg(u, 0.05, 0.4), 1.6) * (1 - E.ease_in_out_cubic(_seg(u, dur - 0.35, dur)))
    if kind == "thumbs_up":
        set_arm(p, side, 8 + 62 * k, 8 + 70 * k, fd)
        setattr(p, f"{side}_hand", "thumbs_up")
        p.head += fd * 5 * k
    elif kind == "fist":
        shake = math.sin(u * 2 * math.pi * 3.2) * _bump(u, 0.35, max(0.5, dur - 0.3))
        set_arm(p, side, 8 + (100 + 12 * shake) * k, 8 + 40 * k, fd)
        setattr(p, f"{side}_hand", "fist")
        p.lean += fd * 3 * k
    elif kind == "chest":
        set_arm(p, side, 8 + 30 * k, 8 + 125 * k, fd)
        set_arm(p, other, 8 + 26 * k, 8 + 120 * k, fd)
        p.head += fd * 7 * k
        p.lean += fd * 2 * k
    elif kind == "hands_up":
        set_arm(p, side, 8 + 70 * k, 8 + 95 * k, fd)
        set_arm(p, other, 8 + 64 * k, 8 + 100 * k, fd)
        setattr(p, f"{side}_hand", "open")
        setattr(p, f"{other}_hand", "open")
        p.lean -= fd * 6 * k
    elif kind == "cheeks":
        set_arm(p, side, 8 + 40 * k, 8 + 140 * k, fd)
        set_arm(p, other, 8 + 36 * k, 8 + 140 * k, fd)
        setattr(p, f"{side}_hand", "open")
        setattr(p, f"{other}_hand", "open")
        p.mouth = 0.6 * k
        p.viseme = "o"
    elif kind == "shrug":
        p.l_arm = p.r_arm = 10 + 28 * k
        p.l_fore = p.r_fore = -70 * k
        p.l_hand = p.r_hand = "open"
        p.head += fd * 8 * k
        p.lift = 6 * _bump(u, 0.1, 0.5)
    else:
        set_arm(p, side, 8 + 30 * k, 8 + 70 * k, fd)
        setattr(p, f"{side}_hand", "open")


ACTING = {"notice": notice, "pause": pause, "react": react, "take": take, "pickup": pickup,
          "inspect": inspect, "drop": drop, "catch": catch, "gesture": gesture}
# base actions whose fist means "holding something": draw it as the grip hand
HAND_FOR_ACTION = {"wave": "wave", "celebrate": "thumbs_up"}


# ----------------------------------------------------------------------------- performer
@dataclass
class ActingPerformer(CartoonPerformer):
    """`CartoonPerformer` with acting beats and pose-level follow-through.

    `grips(t) -> set of sides` says which hands hold a prop (props_bridge.PropTrack
    gives it); those hands use the grip drawing. `secondary=False` turns the
    pose-level springs off (for comparisons)."""
    grips: object = None
    secondary: bool = True
    rig: object = None          # the figure (its solve): squats keep the feet planted

    def stance(self, turn: float, beat=None):
        """IK foot targets for standing still at `turn`: where the feet are as `beat`
        starts (the end of the previous beat), put down on the floor; with no previous
        beat, the idle stance. A squat planted on these never skates."""
        if self.rig is None:
            return None
        key = ("stance", round(turn, 3), id(beat))
        if key not in self._cache:
            i = next((k for k, b in enumerate(self.beats) if b is beat), None)
            if i:                                     # the previous beat's last pose
                prev = self.beats[i - 1]
                q = self.action_pose(prev.action, beat.start, prev)
            else:
                q = Pose(turn=turn)
            j = self.rig.solve(q)
            fwd = 1 if turn >= 0 else -1
            self._cache[key] = tuple((fwd * j[f"{s}_ankle"][0], 0.0, 0.0)
                                     for s in ("l", "r"))
        return self._cache[key]

    def idle_stance(self, turn: float):
        """IK foot targets of the idle legs at `turn` (where a standing beat puts them)."""
        key = ("idle_stance", round(turn, 3))
        if key not in self._cache:
            j = self.rig.solve(Pose(turn=turn))
            fwd = 1 if turn >= 0 else -1
            self._cache[key] = tuple((fwd * j[f"{s}_ankle"][0], 0.0, 0.0) for s in ("l", "r"))
        return self._cache[key]

    def __post_init__(self):
        super().__post_init__()
        self._cache = {}

    def grip_sides(self, t: float) -> set:
        return set(self.grips(t)) if self.grips is not None else set()

    # -- beats -------------------------------------------------------------------
    def action_pose(self, action: str, t: float, beat) -> Pose:
        fn = ACTING.get(action)
        if fn is None:
            p = super().action_pose("walk" if action == "carry" else action, t, beat)
            fd = 1 if beat.facing >= 0 else -1
            side = beat.side or ("l" if beat.facing > 0.05 else "r")
            if action in HAND_FOR_ACTION:
                setattr(p, f"{side}_hand", HAND_FOR_ACTION[action])
            if action in GRIP_ACTIONS and getattr(p, f"{side}_hand") == "fist":
                setattr(p, f"{side}_hand", "grip")
            return p
        p = Performer.action_pose(self, "idle", t, beat)
        fd = 1 if beat.facing >= 0 else -1
        side = beat.side or ("l" if beat.facing > 0.05 else "r")
        other = "l" if side == "r" else "r"
        fn(p, t - beat.start, max(0.1, beat.end - beat.start), fd, side, other, beat, self)
        return p

    def _keep_hold(self, p, t, i, b):
        if b.action in NO_KEEP_HOLD:
            return
        super()._keep_hold(p, t, i, b)

    # -- event times (props_bridge uses them) ------------------------------------------
    @staticmethod
    def attach_time(beat) -> float:
        """When a pickup's hand closes on the prop."""
        return beat.start + PICKUP["grip"] * (beat.end - beat.start)

    @staticmethod
    def release_time(beat) -> float:
        """When a drop or throw lets go."""
        if beat.action == "throw":
            return beat.start + THROW_RELEASE
        return beat.start + DROP_AT * (beat.end - beat.start)

    @staticmethod
    def catch_time(beat) -> float:
        return beat.start + CATCH_AT * (beat.end - beat.start)

    # -- full pose -----------------------------------------------------------------------
    def _base(self, t: float, speaker_x=None):
        key = (round(t * 1000.0, 3), speaker_x)
        hit = self._cache.get(key)
        if hit is None:
            hit = Performer.pose(self, t, speaker_x)
            if len(self._cache) > 4096:
                self._cache.clear()
            self._cache[key] = hit
        return hit

    def pose(self, t: float, speaker_x: float | None = None) -> tuple[Pose, float]:
        base, x = self._base(t, speaker_x)
        p = base.copy()
        b = self.beats[self.beat_at(t)]
        for side in self.grip_sides(t):
            setattr(p, f"{side}_hand", "grip")
        if b.action == "pause":
            p.blink = 0.0                                   # a held look does not blink
        if not self.secondary:
            return p, x
        times, step = sample_times(t, self.fps, POSE_WINDOW)
        hist = [self._base(q, speaker_x)[0] for q in times]
        # body settles: lean and squash overshoot when a move stops
        y, _ = follow([h.lean for h in hist], step, 2.2, 0.42)
        lean = p.lean + max(-5.0, min(5.0, y - p.lean))
        y, _ = follow([h.squash for h in hist], step, 3.6, 0.3)
        p.squash = p.squash + max(-0.05, min(0.05, y - p.squash))
        # head overlap: the head's world angle lags and overshoots the body's
        y, _ = follow([h.lean + h.head for h in hist], step, 3.4, 0.4)
        world = p.lean + p.head
        head_world = world + max(-12.0, min(12.0, y - world))
        # arm follow-through: each forearm's world angle lags its upper arm (FK only)
        for side, s in (("l", -1), ("r", 1)):
            w_ik = min(1.0, max(0.0, getattr(p, f"{side}_reach_w")))
            if w_ik >= 0.999:
                continue
            sig = [s * getattr(h, f"{side}_arm") - h.lean - s * getattr(h, f"{side}_fore") for h in hist]
            y, _ = follow(sig, step, 3.0, 0.38)
            d = max(-22.0, min(22.0, y - sig[-1])) * (1 - w_ik)
            arm_a = s * getattr(p, f"{side}_arm") - lean
            setattr(p, f"{side}_fore", s * (arm_a - (sig[-1] + d)))
        p.lean = lean
        p.head = head_world - lean
        p.head += 0.6 * (p.breath - 0.5)                    # breathing nod
        if b.action not in MOVING and b.action != "pause":
            ex, ey = self._saccade(t)
            p.eye_x += ex
            p.eye_y += ey
        return p, x

    def _saccade(self, t: float) -> tuple[float, float]:
        """Tiny eye jumps every ~0.9 s (eyes never sit perfectly still)."""
        slot = math.floor((t + (self.seed % 7) * 0.13) / 0.9)
        def off(n):
            h = zlib.crc32(f"{self.seed}:{n}".encode()) & 0xFFFF
            return (h / 0xFFFF - 0.5) * 0.12, ((h >> 4) % 997 / 997 - 0.5) * 0.08
        a, b = off(slot - 1), off(slot)
        k = E.ease_out_cubic(_c((t + (self.seed % 7) * 0.13 - slot * 0.9) / 0.05))
        return a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k
