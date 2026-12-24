"""Acting: turn story actions and emotions into poses over time.

Each character in a scene gets a list of beats (one per dialogue line): what
it does (walk, wave, point, jump, nod, think, ...), how it feels, whether it
is speaking, and where it stands. `Performer.pose(t)` returns the pose for
any moment: the beat's action, blended smoothly into the next one, with
breathing, blinking, glances at the speaker, lip-sync from the voice track
and hair / skirt swing on top.
"""
from __future__ import annotations

import math
import random
import re
from dataclasses import dataclass, field

from animation import easing as E
from animation.rig2d.rig import Pose, lerp_pose
from animation.rig2d.states import resolve as resolve_state

# words in a story action -> action name; checked in order, first match wins
ACTION_WORDS = [
    (r"\b(run|runs|running|ran|dash|dashes|sprint|rush|rushes|chase|chases|flee|flees)\b", "run"),
    (r"\b(jump|jumps|jumping|leap|leaps|hop|hops|bounce|bounces|lands?)\b", "jump"),
    (r"\b(walk|walks|walking|stroll|strolls|steps?|approach|approaches|wander|paces?|"
     r"enters?|arrives?|comes? in|leaves?|exits?|heads? (?:to|for|toward))\b", "walk"),
    (r"\b(wave|waves|waving)\b", "wave"),
    (r"\b(point|points|pointing|gestures? at)\b", "point"),
    (r"\b(bow|bows|bowing)\b", "bow"),
    (r"\b(nod|nods|nodding)\b", "nod"),
    (r"\b(shake|shakes) (?:his|her|their)? ?head\b", "shake_head"),
    (r"\b(think|thinks|ponder|ponders|wonder|wonders|hmm)\b", "think"),
    (r"\b(laugh|laughs|laughing|giggle|giggles|grin|grins)\b", "laugh"),
    (r"\b(cry|cries|crying|sob|sobs|tear|tears)\b", "cry"),
    (r"\b(clutch|clutches|hug|hugs|holds? (?:her|his|their) chest|hands? to (?:her|his|their) chest)\b",
     "clutch"),
    (r"\b(punch|punches|kick|kicks|fight|fights|strike|strikes|attack|attacks|swing|swings)\b", "fight"),
    (r"\b(cheer|cheers|celebrate|celebrates|fist pump|raises? (?:a|her|his|their) fists?)\b", "cheer"),
    (r"\b(shrug|shrugs)\b", "shrug"),
    (r"\b(dance|dances|dancing|spin|spins|twirl|twirls)\b", "dance"),
    (r"\b(sweep|sweeps|sweeping|clean|cleans|work|works|cook|cooks|write|writes|dig|digs)\b", "work"),
    (r"\b(sigh|sighs|slump|slumps)\b", "sigh"),
    (r"\b(gasp|gasps|startle|startled|flinch|flinches|step back|steps back)\b", "gasp"),
    (r"\b(tremble|trembles|shiver|shivers|shake|shakes)\b", "tremble"),
    (r"\b(look|looks|gaze|gazes|stare|stares|watch|watches|glance|glances)\b", "look"),
    (r"\b(sit|sits|sitting|kneel|kneels|crouch|crouches)\b", "crouch"),
]
EMOTION_ACTION = {"happy": "idle", "excited": "bounce", "joyful": "laugh", "sad": "sigh",
                  "angry": "angry", "scared": "tremble", "surprised": "gasp", "shocked": "gasp",
                  "determined": "cheer", "curious": "think", "warm": "idle", "calm": "idle"}
FACE_EMOTION = {"excited": "happy", "joyful": "joyful", "shocked": "surprised", "calm": "neutral",
                "warm": "warm", "happy": "happy", "sad": "sad", "angry": "angry",
                "scared": "scared", "surprised": "surprised", "determined": "determined",
                "curious": "curious", "tired": "tired", "hyper": "hyper", "bored": "tired",
                "sleepy": "tired", "confused": "curious", "nervous": "scared"}
MOVING = {"walk", "run", "sneak", "tiptoe"}


def set_arm(p: Pose, side: str, a: float, b: float, fd: int):
    """Point an arm toward the facing side: upper arm `a` degrees from hanging
    down, forearm a further `b` degrees (both measured toward the front)."""
    s = -1 if side == "l" else 1
    setattr(p, f"{side}_arm", s * fd * a)
    setattr(p, f"{side}_fore", -s * fd * b)


def _drink(p, u, dur, fd, side, other):
    up = ease(u / 0.45)
    set_arm(p, side, 20 + 32 * up, 10 + 118 * up, fd)
    p.head = -fd * 22 * ease((u - 0.3) / 0.5)
    p.blink = 1.0 if u > 0.5 else 0.0
    p.lean = -fd * 4 * up


def _eat(p, u, dur, fd, side, other):
    set_arm(p, side, 45, 115 + 8 * math.sin(u * 14), fd)
    p.mouth = 0.4 * abs(math.sin(u * 9))


def _take(p, u, dur, fd, side, other):
    reach = ease(u / 0.5) * (1 - 0.6 * ease((u - 0.7) / 0.4))
    set_arm(p, side, 10 + 70 * reach, 8 + 50 * (1 - reach), fd)
    p.lean = fd * 6 * reach


def _sweep(p, u, dur, fd, side, other):
    k = math.sin(u * 2 * math.pi * 1.6)
    set_arm(p, side, 35 + 22 * k, 30, fd)
    set_arm(p, other, 25 + 22 * k, 45, fd)
    p.lean = fd * (8 + 4 * k)
    p.head = fd * 10


def _type(p, u, dur, fd, side, other):
    for sd, ph in ((side, 0), (other, 1.7)):
        set_arm(p, sd, 38 + 3 * math.sin(u * 23 + ph), 52, fd)
    p.head = fd * 8
    p.eye_y = 0.6


def _phone(p, u, dur, fd, side, other):
    set_arm(p, side, 28, 105, fd)
    p.head = fd * 16
    p.eye_y, p.eye_x = 0.9, 0.4 * fd


def _sleep(p, u, dur, fd, side, other):
    p.head = fd * 24 + 3 * math.sin(u * 1.5)
    p.lean = fd * 6
    p.blink = 1.0
    p.breath = 0.5 + 0.5 * math.sin(u * 2)
    p.l_arm = p.r_arm = -2


def _facepalm(p, u, dur, fd, side, other):
    up = ease(u / 0.35)
    set_arm(p, side, 20 + 30 * up, 10 + 135 * up, fd)
    p.head = fd * 18 * up
    p.emotion = "sad"
    p.blink = 1.0 if up > 0.8 else 0.0


def _shock(p, u, dur, fd, side, other):
    k = ease(u / 0.15)
    shake = math.sin(u * 80) * 8 * max(0.0, 1 - u / 0.8)
    p.l_arm = p.r_arm = 30 + 45 * k
    p.l_fore = p.r_fore = -20 * k
    p.lift = 50 * math.sin(min(1.0, u / 0.4) * math.pi)
    p.squash = 1 + 0.06 * k
    p.lean, p.head = shake, -shake
    p.emotion = "hyper" if p.emotion in ("happy", "excited", "hyper") else "surprised"
    p.mouth = max(p.mouth, 0.6)


def _talk(p, u, dur, fd, side, other):
    k = int(u / 1.2) % 3
    w = ease((u % 1.2) / 0.3) * (1 - ease(((u % 1.2) - 0.9) / 0.3))
    def gesture(sd, a, b):      # from the resting arm (w = 0 at both ends) so gestures never jump
        rest = getattr(p, f"{sd}_arm"), getattr(p, f"{sd}_fore")
        set_arm(p, sd, a, b, fd)
        setattr(p, f"{sd}_arm", rest[0] + (getattr(p, f"{sd}_arm") - rest[0]) * w)
        setattr(p, f"{sd}_fore", rest[1] + (getattr(p, f"{sd}_fore") - rest[1]) * w)
    if k == 0:
        gesture(side, 45, 80)
    elif k == 1:
        gesture(side, 35, 40)
        gesture(other, 35, 40)
    p.head = 4 * math.sin(u * 5)


def _celebrate(p, u, dur, fd, side, other):
    k = abs(math.sin(u * 2 * math.pi * 1.3))
    p.l_arm = p.r_arm = 150 + 15 * k
    p.l_fore = p.r_fore = 10
    p.lift = 40 * k
    p.emotion = "joyful"


def _listen(p, u, dur, fd, side, other):
    """Attentive: head tilted toward the speaker, small nods, eyes on them."""
    p.head = fd * 7 + 4 * max(0.0, math.sin(u * 2 * math.pi * 0.7))
    p.eye_x = 0.6 * fd
    p.l_arm = p.r_arm = 6
    p.l_fore = p.r_fore = 14


def _confused(p, u, dur, fd, side, other):
    c = E.ease_out_back(u / 0.4)
    p.l_arm = p.r_arm = 12 + 22 * c
    p.l_fore = p.r_fore = -55 * c
    p.l_hand = p.r_hand = "open"
    p.head = -fd * 14 * c + 3 * math.sin(u * 3)
    p.eye_y, p.eye_x = -0.4, -0.3 * fd
    p.emotion = "curious"


def _reach_w(u, t_in=0.45):
    return E.ease_out_cubic(u / t_in)


def _reach(p, u, dur, fd, side, other, target=None):
    """Arm stretches to a point (IK); the body leans in."""
    w = _reach_w(u)
    if target is not None:
        setattr(p, f"{side}_reach", target)
        setattr(p, f"{side}_reach_w", w)
    else:
        set_arm(p, side, 10 + 75 * w, 6, fd)
    p.lean = fd * 9 * w
    p.head = fd * 6 * w
    p.eye_y = 0.4 * w
    setattr(p, f"{side}_hand", "open")
    _crouch(p, _low(target, w), fd)


def _crouch(p, k, fd):
    """Bend the knees (the hips drop because the feet stay on the floor) and lean in."""
    if k <= 0:
        return
    p.l_leg = p.r_leg = 45 * k
    p.l_shin = p.r_shin = 130 * k
    p.lean += fd * 30 * k
    p.head += fd * 8 * k


def _low(target, w):
    """How far to crouch for a hand target (0 at waist height, 1 for the floor)."""
    return max(0.0, min(1.0, (target[1] - 60) / 260)) * w if target is not None else 0.0


def _grab(p, u, dur, fd, side, other, target=None, hold_at=None):
    """Reach (0-45%), close the hand (45-60%), pull it back to the chest (60-100%)."""
    k = u / max(0.1, dur)
    if target is None:
        _take(p, u, dur, fd, side, other)
        return
    back = E.ease_in_out_cubic((k - 0.6) / 0.4)
    tgt = target if hold_at is None else (target[0] + (hold_at[0] - target[0]) * back,
                                          target[1] + (hold_at[1] - target[1]) * back)
    setattr(p, f"{side}_reach", tgt)
    setattr(p, f"{side}_reach_w", E.ease_out_cubic(k / 0.45))
    setattr(p, f"{side}_hand", "fist" if k > 0.5 else "open")
    lean = E.ease_out_cubic(k / 0.45) * (1 - back)
    p.lean = fd * 10 * lean
    p.head = fd * 6 * lean
    p.eye_y = 0.5 * lean
    _crouch(p, _low(target, lean), fd)


def _hold(p, u, dur, fd, side, other, hold_at=None):
    if hold_at is not None:
        bob = 6 * math.sin(u * 2.2)
        setattr(p, f"{side}_reach", (hold_at[0], hold_at[1] + bob))
        setattr(p, f"{side}_reach_w", 1.0)
    else:
        set_arm(p, side, 30, 95, fd)
    setattr(p, f"{side}_hand", "fist")


def _chew(p, u, dur, fd, side, other, mouth_at=None, hold_at=None):
    """Bring the food to the mouth for a bite, then chew with the hand lowered."""
    cyc = u % 1.6
    to_mouth = E.ease_in_out_cubic(cyc / 0.35) * (1 - E.ease_in_out_cubic((cyc - 0.55) / 0.35))
    if mouth_at is not None and hold_at is not None:
        tgt = (hold_at[0] + (mouth_at[0] - hold_at[0]) * to_mouth,
               hold_at[1] + (mouth_at[1] - hold_at[1]) * to_mouth)
        setattr(p, f"{side}_reach", tgt)
        setattr(p, f"{side}_reach_w", 1.0)
    else:
        set_arm(p, side, 40, 95 + 30 * to_mouth, fd)
    setattr(p, f"{side}_hand", "fist")
    p.mouth = 0.55 * to_mouth + 0.3 * abs(math.sin(u * 2 * math.pi * 3.2)) * (1 - to_mouth)
    p.viseme = "o" if to_mouth > 0.5 else "m"
    p.head = -fd * 6 * to_mouth + 2 * math.sin(u * 2 * math.pi * 3.2)
    p.blink = 0.85 if 0.35 < cyc < 0.6 else 0.0      # eyes shut in bliss at the bite


def _fall(p, u, dur, fd, side, other):
    """Slip: feet fly forward, the body drops onto the floor, arms flail."""
    k = E.ease_in_cubic(min(1.0, u / 0.45))
    p.l_leg = p.r_leg = fd * 0 + 70 * k
    p.l_shin = p.r_shin = 10 * k
    p.lean = -fd * 28 * k
    p.head = -fd * 10 * k
    flail = 12 * E.smoothstep(min(1.0, u / 0.25)) * math.sin(u * 22)   # fades in: no first-frame snap
    p.l_arm, p.r_arm = 60 + 90 * k + flail, 60 + 90 * k - flail
    p.l_fore = p.r_fore = 20
    p.emotion = "surprised"
    p.mouth = 0.7
    p.turn = 0.25 * fd


def _recover(p, u, dur, fd, side, other):
    k = E.ease_out_cubic(u / max(0.3, dur * 0.7))
    p.l_leg = p.r_leg = 70 * (1 - k) + 3
    p.l_shin = p.r_shin = 60 * (1 - k)
    p.lean = -fd * 20 * (1 - k)
    p.head = fd * 10 * (1 - k) + 3 * math.sin(u * 6) * (1 - k)
    p.l_arm = p.r_arm = 30 * (1 - k) + 8
    p.emotion = "tired" if k < 0.7 else p.emotion


TARGET_ACTIONS = {"reach", "grab", "hold", "chew"}

SKIT_ACTIONS = {"drink": _drink, "eat": _eat, "take": _take, "sweep": _sweep, "type": _type,
                "phone": _phone, "sleep": _sleep, "facepalm": _facepalm, "shock": _shock,
                "talk": _talk, "celebrate": _celebrate, "listen": _listen,
                "confused": _confused, "fall": _fall, "recover": _recover}


def parse_action(text: str) -> str | None:
    text = (text or "").lower()
    for pattern, action in ACTION_WORDS:
        if re.search(pattern, text):
            return action
    return None


def travel(t: float, T: float, ramp: float = 0.3) -> float:
    """Share of the way covered after t of T seconds: speed up, cruise, slow down."""
    r = min(ramp, T / 3)
    t = max(0.0, min(T, t))
    v = 1.0 / (T - r)                  # cruise speed (ramps cover r/2 each... in time r)
    if t < r:
        return 0.5 * v / r * t * t
    if t > T - r:
        k = T - t
        return 1.0 - 0.5 * v / r * k * k
    return 0.5 * v * r + v * (t - r)


def back_out(x: float, k: float = 1.3) -> float:
    """0..1 with a small overshoot past 1 near the end (about 6% for k=1.3)."""
    x = max(0.0, min(1.0, x)) - 1
    return 1 + x * x * ((k + 1) * x + k)


def ease(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


@dataclass
class Beat:
    start: float
    end: float
    action: str = "idle"
    emotion: str = "neutral"
    speaking: bool = False
    text: str = ""
    x_from: float = 0.0      # stage position (units) at the start of the beat
    x_to: float = 0.0        # ... and at its end (differs for walk / run)
    facing: float = 0.0      # -1..1 resting turn
    look_at: float | None = None   # stage x to look toward
    target: tuple | None = None    # reach / grab: hand target in character units
    hold_at: tuple | None = None   # grab / hold / chew: where the hand carries things
    mouth_at: tuple | None = None  # chew: where the mouth is
    side: str | None = None        # which hand acts ("l" / "r"); default: the near one
    blend_in: float | None = None  # seconds to blend in (default: the state's entry time)
    ease: str | None = None        # blend curve (default: the state's)


def _align_fk(p: Pose) -> None:
    """Give an arm that has an IK target matching FK angles (from a nominal shoulder).

    The rig blends FK and IK angles the short way round; when the FK arm points
    up and the target is low, "short way" flips side mid-blend and the arm pops.
    With FK already near the IK answer, pose blends interpolate plain numbers and
    the IK weight only corrects the last few degrees."""
    from animation.rig2d.ik import two_bone
    for side, sgn in (("l", -1), ("r", 1)):
        tgt, w = getattr(p, f"{side}_reach"), getattr(p, f"{side}_reach_w")
        if tgt is None or w <= 0:
            continue
        ia, ifore = two_bone((sgn * 44.0, -224.0), tgt, 150.0, 140.0, "down")[:2]
        arm = sgn * (ia + p.lean)
        fore = sgn * (ia - ifore)
        setattr(p, f"{side}_arm", arm)
        setattr(p, f"{side}_fore", fore)


_SLOPES: dict = {}


def _peak_slope(ease_name: str) -> float:
    """Steepest part of a blend curve (with the soft start), in progress per unit time."""
    if ease_name not in _SLOPES:
        f = E.get(ease_name)
        n = 200
        w = [f(i / n) * (E.smoothstep(i / n / 0.3) if i / n < 0.3 else 1.0) for i in range(n + 1)]
        _SLOPES[ease_name] = max(abs(b - a) * n for a, b in zip(w, w[1:]))
    return _SLOPES[ease_name]


@dataclass
class Performer:
    name: str
    beats: list
    seed: int = 0
    envelope: list = field(default_factory=list)   # mouth openness per frame (0..1)
    fps: int = 24
    blend: float = 0.32
    scale: float = 1.0       # stage pixels per character unit
    leg: float = 400.0       # character's leg length (units)
    squash_max: float = 0.16 # squash-and-stretch limit (fraction of height)

    def __post_init__(self):
        rnd = random.Random(self.seed)
        self.blinks = []
        t = rnd.uniform(0.5, 2.0)
        while t < (self.beats[-1].end + 5 if self.beats else 10):
            self.blinks.append(t)
            if rnd.random() < 0.18:
                self.blinks.append(t + 0.28)      # double blink
            t += rnd.uniform(2.2, 5.0)
        self.gestures = [rnd.random() for _ in range(400)]
        self.darts = []                       # (time, eye x, eye y) little glances
        t = rnd.uniform(1.0, 2.5)
        end = self.beats[-1].end + 5 if self.beats else 10
        while t < end:
            self.darts.append((t, rnd.uniform(-0.45, 0.45), rnd.uniform(-0.25, 0.2)))
            t += rnd.uniform(1.4, 3.2)
        self.kicks = []                       # (time, amplitude): squash-and-stretch springs
        prev = None
        for b in self.beats:
            st = resolve_state(b.action)
            amp = st.impact
            if prev is not None and prev.action in ("run",) and b.action not in MOVING:
                amp = max(amp, 0.1)           # skid to a stop
            if prev is not None and prev.action == "fall" and b.action != "fall":
                amp = max(amp, 0.06)
            if prev is not None and (prev.facing >= 0) != (b.facing >= 0) \
                    and b.action not in MOVING:
                amp = max(amp, 0.04)          # fast turn
            if amp:
                self.kicks.append((b.start, amp))
            # anticipation: a small dip just before taking off (start of a jump or a run)
            if b.action in ("jump", "run") and (prev is None or prev.action not in MOVING):
                self.kicks.append((max(0.0, b.start - 0.12), 0.05))
            if b.action == "fall":            # landing on the floor
                self.kicks.append((b.start + 0.45, 0.16))
            if b.action == "jump":
                k = 0.0
                while b.start + k + 0.85 < b.end:
                    self.kicks.append((b.start + k + 0.85, 0.1))
                    k += 1.4
            prev = b

    def squash_at(self, t: float) -> float:
        """Vertical stretch factor (1 = rest; <1 squashed, >1 stretched) from the kicks.

        The kick first squashes (impact) then wobbles back; the drawing scales
        x by 1/sqrt(s) so the figure keeps roughly the same area."""
        v = 0.0
        for t0, amp in self.kicks:
            d = t - t0
            if 0 < d < 1.5:
                v -= amp * E.spring_impulse(d, frequency=2.6, decay=6.0)
        return 1.0 + max(-self.squash_max, min(self.squash_max, v))

    # -- helpers ----------------------------------------------------------------
    def beat_at(self, t: float) -> int:
        for i, b in enumerate(self.beats):
            if b.start <= t < b.end:
                return i
        return len(self.beats) - 1 if t >= self.beats[-1].end else 0

    def x_at(self, t: float) -> float:
        b = self.beats[self.beat_at(t)]
        if b.action in MOVING and b.end > b.start:
            return b.x_from + (b.x_to - b.x_from) * travel(t - b.start, b.end - b.start)
        return b.x_to

    def mouth(self, t: float, beat: Beat) -> tuple[float, str]:
        if not beat.speaking or not self.envelope:
            return 0.0, "a"
        i = int(t * self.fps)
        if i < 0 or i >= len(self.envelope):
            return 0.0, "a"
        level = self.envelope[i]
        text = re.sub(r"[^a-z]", "", beat.text.lower()) or "a"
        u = (t - beat.start) / max(0.1, beat.end - beat.start)
        ch = text[min(len(text) - 1, int(u * len(text)))]
        vis = "o" if ch in "ouw" else "e" if ch in "eiy" else "m" if ch in "mbp" else "a"
        if vis == "m":
            level *= 0.35
        return level, vis

    BLINK_CLOSE, BLINK_HOLD, BLINK_OPEN = 0.06, 0.07, 0.10   # seconds

    def blink(self, t: float) -> float:
        """Eyelid closure 0..1: a quick close, fully shut for at least two frames at
        30 fps, then a slower open (real blinks open slower than they close)."""
        c, h, o = self.BLINK_CLOSE, self.BLINK_HOLD, self.BLINK_OPEN
        for b in self.blinks:
            d = t - b
            if 0 <= d < c:
                return E.ease_in_cubic(d / c)
            if c <= d < c + h:
                return 1.0
            if c + h <= d < c + h + o:
                return 1.0 - E.ease_out_cubic((d - c - h) / o)
        return 0.0

    # -- actions -------------------------------------------------------------
    def action_pose(self, action: str, t: float, beat: Beat) -> Pose:
        u = t - beat.start
        dur = max(0.1, beat.end - beat.start)
        face = FACE_EMOTION.get(beat.emotion, "neutral")
        facing = beat.facing
        fd = 1 if facing >= 0 else -1
        side = "l" if facing > 0.05 else "r"      # the near arm (drawn in front) acts
        other = "l" if side == "r" else "r"
        breath = 0.5 + 0.5 * math.sin(t * 2 * math.pi / 3.6 + self.seed % 7)
        p = Pose(turn=facing, emotion=face, breath=breath,
                 lean=1.2 * math.sin(t * 0.7 + self.seed), head=1.5 * math.sin(t * 0.9 + self.seed))
        arms = lambda **kw: p.__dict__.update(kw)  # noqa: E731

        if action in MOVING:
            from animation.rig2d.gait import gait, style_for
            st = style_for(action, beat.emotion)
            direction = 1 if beat.x_to >= beat.x_from else -1
            d = abs(self.x_at(t) - beat.x_from) / self.scale       # units travelled
            g = gait(d, st, self.leg)
            p.turn = 0.8 * direction
            p.r_foot, p.l_foot = g["r_foot"], g["l_foot"]
            p.hip_drop = g["hip_drop"]
            p.lean = direction * st.lean
            sw = g["swing"]
            # arms swing against the legs: the arm opposite the forward foot leads
            # (arm angles are mirrored per side, so equal values swing opposite ways)
            p.r_arm = 4 + direction * st.arm_swing * sw
            p.l_arm = 4 + direction * st.arm_swing * sw
            # elbows bend forward, more on the arm swinging forward
            p.r_fore = -direction * (st.elbow + 14 * max(0.0, sw))
            p.l_fore = direction * (st.elbow + 14 * max(0.0, -sw))
            p.head = -direction * st.lean * 0.4 + 2 * math.sin(4 * math.pi * g["phase"])
            p.sway = -direction * (0.5 if action == "run" else 0.25) + 0.12 * sw
            if action == "run":
                p.l_hand = p.r_hand = "fist"
            elif action == "sneak":         # cartoon sneak: hands up like paws, head low
                p.r_arm = 52 + 10 * sw * direction
                p.l_arm = 52 - 10 * sw * direction
                p.r_fore, p.l_fore = -direction * 115, direction * 115
                p.head = direction * 12
                p.eye_x = 0.6 * direction
                p.emotion = "curious" if p.emotion == "neutral" else p.emotion
            elif action == "tiptoe":        # arms out for balance, shoulders up
                p.r_arm = p.l_arm = 34 + 6 * math.sin(4 * math.pi * g["phase"])
                p.r_fore, p.l_fore = -direction * 50, direction * 50
                p.lift = 10 + 6 * abs(math.sin(2 * math.pi * g["phase"]))
                p.eye_x = 0.4 * direction
            return p
        if action == "wave":
            set_arm(p, side, 150, -25 - 28 * math.sin(u * 2 * math.pi * 2.2), fd)
            setattr(p, f"{side}_hand", "open")
            p.emotion = face if face != "neutral" else "happy"
            p.head = 6 * (1 if side == "r" else -1)
        elif action == "point":
            reach = ease(u / 0.35)
            set_arm(p, side, 8 + 82 * reach, 4, fd)
            setattr(p, f"{side}_hand", "point")
            p.lean = fd * 4 * reach
        elif action == "jump":
            k = u % 1.4
            arm0, leg0 = p.l_arm, p.l_leg
            if k < 0.25:                            # anticipation
                c = ease(k / 0.25)
                p.l_leg = p.r_leg = 10 * c
                p.l_shin = p.r_shin = 40 * c
                p.squash = 1 - 0.06 * c
                p.l_arm = p.r_arm = 20 - 15 * c
            elif k < 0.85:                          # airborne (arms swing up over 0.22 s)
                a = (k - 0.25) / 0.6
                r = E.ease_in_out_cubic(min(1.0, (k - 0.25) / 0.22))
                p.lift = 170 * math.sin(a * math.pi)
                p.l_arm = p.r_arm = 5 + 145 * r
                p.l_fore = p.r_fore = 10
                p.l_leg = p.r_leg = 10 - 4 * r
                p.l_shin = p.r_shin = 40 - 20 * r
                p.squash = 0.94 + 0.10 * r
                p.emotion = face if face != "neutral" else "happy"
                p.mouth = 0.5
            else:                                   # landing (arms come down over 0.32 s)
                c = 1 - ease((k - 0.85) / 0.4)
                r = E.ease_in_out_cubic(min(1.0, (k - 0.85) / 0.32))
                p.l_arm = p.r_arm = 150 + (arm0 - 150) * r
                p.l_fore = p.r_fore = 10
                p.l_leg = p.r_leg = 6 + (leg0 - 6) * r
                p.l_shin = p.r_shin = 20 + (36 * c - 20) * r
                p.squash = 1 - 0.05 * c
            p.sway = -0.4 if 0.25 < k < 0.85 else 0.2
        elif action == "bow":
            c = ease(min(u, dur - u) / 0.5)
            p.lean = 22 * c * (1 if facing >= 0 else -1)
            p.head = 18 * c * (1 if facing >= 0 else -1)
            p.squash = 1 - 0.04 * c
        elif action == "nod":
            p.head = 10 * max(0, math.sin(u * 2 * math.pi * 1.6)) * (1 if facing >= 0 else -1)
        elif action == "shake_head":
            p.look = 0.35 * math.sin(u * 2 * math.pi * 1.8)
        elif action == "think":
            set_arm(p, side, 30, 135, fd)
            setattr(p, f"{side}_hand", "fist")
            set_arm(p, other, 25, 85, fd)
            p.head = -fd * 8
            p.eye_y, p.eye_x = -0.8, 0.6 * fd
            p.emotion = "curious"
        elif action == "laugh":
            p.lift = 10 * abs(math.sin(u * 2 * math.pi * 2.4))
            p.head = -6 + 3 * math.sin(u * 15)
            p.l_arm = p.r_arm = 22
            p.l_fore = p.r_fore = 70
            p.emotion = "joyful"
            p.mouth = 0.55 + 0.25 * abs(math.sin(u * 2 * math.pi * 3))
        elif action == "cry":
            p.l_arm = p.r_arm = 28
            p.l_fore = p.r_fore = 150
            p.head = 12
            p.emotion = "sad"
            p.lift = 3 * abs(math.sin(u * 2 * math.pi * 1.7))
        elif action == "clutch":
            p.l_arm = p.r_arm = 26
            p.l_fore = p.r_fore = 138
            p.head = 4
        elif action == "fight":
            k = int(u / 0.45) % 2
            punch = ease((u % 0.45) / 0.15) * (1 - ease(((u % 0.45) - 0.25) / 0.2))
            a, b = (side, other) if k == 0 else (other, side)
            set_arm(p, a, 30 + 60 * punch, 120 * (1 - punch), fd)
            set_arm(p, b, 28, 125, fd)
            p.l_hand = p.r_hand = "fist"
            p.lean = (8 if facing >= 0 else -8)
            p.l_leg, p.r_leg = 14, 14
            p.emotion = face if face != "neutral" else "angry"
        elif action == "cheer":
            pump = abs(math.sin(u * 2 * math.pi * 1.2))
            arms(**{f"{side}_arm": 120 + 40 * pump, f"{side}_fore": 20, f"{side}_hand": "fist"})
            p.lift = 6 * pump
            p.emotion = face if face != "neutral" else "determined"
        elif action == "shrug":
            c = ease(min(u, dur - u) / 0.35)
            p.l_arm = p.r_arm = 30 * c + 10
            p.l_fore = p.r_fore = -70 * c
            p.head = 7 * c
        elif action == "dance":
            ph = u * 2 * math.pi * 1.4
            p.l_arm, p.r_arm = 100 + 50 * math.sin(ph), 100 - 50 * math.sin(ph)
            p.l_fore = p.r_fore = 30
            p.lift = 14 * abs(math.sin(ph))
            p.lean = 8 * math.sin(ph)
            p.turn = 0.4 * math.sin(ph / 2)
            p.emotion = "happy"
            p.sway = 0.6 * math.sin(ph)
        elif action == "work":
            ph = u * 2 * math.pi * 0.9
            p.l_arm, p.r_arm = 28 + 12 * math.sin(ph), 18 - 12 * math.sin(ph)
            p.l_fore, p.r_fore = 60, 70
            p.lean = 6 * (1 if facing >= 0 else -1) + 3 * math.sin(ph)
            p.head = 8
        elif action == "sigh":
            p.head = 10
            p.lean = 3
            p.squash = 0.98
            p.l_arm = p.r_arm = 4
            p.emotion = face if face != "neutral" else "sad"
        elif action == "gasp":
            c = ease(u / 0.2) * (1 - 0.4 * ease((u - 0.6) / 0.6))
            p.l_arm = p.r_arm = 30 + 40 * c
            p.l_fore = p.r_fore = 100 * c
            p.lift = 18 * math.sin(min(1.0, u / 0.35) * math.pi)
            p.lean = -6 * c * (1 if facing >= 0 else -1)
            p.emotion = "surprised"
            p.sway = -0.4 * c
        elif action == "tremble":
            p.l_arm = p.r_arm = 34
            p.l_fore = p.r_fore = 135
            p.lean = 2 * math.sin(u * 40)
            p.head = 3 * math.sin(u * 37)
            p.emotion = face if face in ("scared", "sad") else "scared"
            p.sweat = 1.0
        elif action == "angry":
            p.l_arm = p.r_arm = 32
            p.l_fore = p.r_fore = 105
            p.l_hand = p.r_hand = "fist"
            p.lean = 5 * (1 if facing >= 0 else -1)
            p.lift = 3 * abs(math.sin(u * 9))
        elif action == "bounce":
            p.lift = 14 * abs(math.sin(u * 2 * math.pi * 1.8))
            p.l_arm = p.r_arm = 30
            p.l_fore = p.r_fore = 40
            p.emotion = "happy"
        elif action == "crouch":
            p.l_leg = p.r_leg = 20
            p.l_shin = p.r_shin = 70
            p.squash = 0.95
        elif action in TARGET_ACTIONS:
            side = beat.side or side
            other = "l" if side == "r" else "r"
            if action == "reach":
                _reach(p, u, dur, fd, side, other, beat.target)
            elif action == "grab":
                _grab(p, u, dur, fd, side, other, beat.target, beat.hold_at)
            elif action == "hold":
                _hold(p, u, dur, fd, side, other, beat.hold_at)
            else:
                _chew(p, u, dur, fd, side, other, beat.mouth_at, beat.hold_at)
        elif action in SKIT_ACTIONS:
            SKIT_ACTIONS[action](p, u, dur, 1 if facing >= 0 else -1, side, other)
        elif action == "look":
            p.look = 0.25 * (1 if facing >= 0 else -1)
        if beat.speaking and action in ("idle", "look", "nod", "clutch", "work", "sigh",
                                        "angry", "bounce", "listen"):
            self._talk_gestures(p, u, beat, side, other, action)
        if action in ("idle", "listen", "hold", "think", "sigh"):
            self._idle_life(p, t)
        return p

    LIMB_SPEED = 1300.0       # deg/s: peak limb swing while changing state (~43 deg/frame at 30 fps)
    MAX_BLEND = 0.7
    TURN_SPEED = 5.0          # facing units/s at the blend's peak (the full -1..1 range ~0.4 s)

    def _blend_for(self, prev: Beat, b: Beat) -> float:
        """Blend length that keeps limbs under LIMB_SPEED: a small change keeps the
        state's snappy entry, a big swing (arms down -> arms up) takes longer."""
        key = (id(prev), id(b))
        cache = self.__dict__.setdefault("_blend_cache", {})
        if key not in cache:
            a = self.action_pose(prev.action, b.start, prev)
            z = self.action_pose(b.action, b.start + 0.25, b)
            ip = next((k for k, x in enumerate(self.beats) if x is prev), None)
            if ip is not None:
                self._keep_hold(a, b.start, ip, prev)   # a carried prop is part of the pose
            _align_fk(a)                     # measure the swing the blend really makes
            _align_fk(z)
            moved = max(abs(getattr(a, k) - getattr(z, k)) for k in
                        ("l_arm", "r_arm", "l_fore", "r_fore", "l_leg", "r_leg", "lean", "head"))
            slope = _peak_slope(b.ease or resolve_state(b.action).ease)
            dur = moved * slope / self.LIMB_SPEED
            # turning the whole body around (facing -0.8 -> +0.35) swings every limb through
            # the front view: give it time, or the legs and arms flip across in a frame
            dur = max(dur, abs(z.turn - a.turn) * slope / self.TURN_SPEED)
            if (a.l_foot is None) != (z.l_foot is None):
                dur = max(dur, self.FEET_BLEND)   # planted feet fade in/out (Pose.feet_w), never snap
            cache[key] = min(self.MAX_BLEND, dur)
        return cache[key]

    FEET_BLEND = 0.3          # seconds to hand the legs between planted feet and posed angles

    HOLD_BLEND = 0.3          # seconds for a carrying hand to settle into a new pose
    HOLD_FADE = 0.55          # seconds for a free arm to swing onto a new hold point
    HOLD_DIP = 110.0          # units a carried hand drops mid-turn (y points down)

    def _keep_hold(self, p: Pose, t: float, i: int, b: Beat):
        """A hand that carries something stays on its hold point through any other
        action (shock, angry, talk ...) and moves there smoothly, never snapping."""
        if b.side is None or b.hold_at is None or b.action in ("reach", "grab", "chew", "fall"):
            return
        side = b.side
        goal = b.hold_at
        prev = self.beats[i - 1] if i > 0 else None
        turning = prev is not None and prev.hold_at is not None and prev.hold_at[0] * goal[0] < 0
        k = (t - b.start) / (self.HOLD_BLEND * (1.6 if turning else 1.0))
        weight = 1.0
        free = prev is not None and not (prev.side == side and prev.hold_at is not None
                                         and prev.action not in ("reach", "grab", "chew", "fall"))
        if free and t - b.start < self.HOLD_FADE:    # a free arm's fade-in runs its own length
            k = min(k, 0.999)
        if prev is not None and k < 1:
            w = E.ease_in_out_cubic(min(1.0, k))
            if prev.side == side and prev.hold_at is not None \
                    and prev.action not in ("reach", "grab", "chew", "fall"):
                src = prev.hold_at                   # it was already being carried
            else:
                pp = self.action_pose(prev.action, t, prev)
                src = getattr(pp, f"{side}_reach")
            if src is None:                          # arm was free: fade the hold in slowly
                kf = min(1.0, (t - b.start) / self.HOLD_FADE)
                weight = max(getattr(p, f"{side}_reach_w"), E.ease_in_out_cubic(kf))
            else:
                # turning around: the hand swings low past the hip instead of cutting a
                # straight line under the shoulder, where the folded arm's elbow could flip
                dip = self.HOLD_DIP * math.sin(math.pi * w) if turning else 0.0
                goal = (src[0] + (goal[0] - src[0]) * w, src[1] + (goal[1] - src[1]) * w + dip)
        setattr(p, f"{side}_reach", goal)
        setattr(p, f"{side}_reach_w", weight)
        setattr(p, f"{side}_hand", "fist")

    def _follow_through(self, p: Pose, t: float, b: Beat):
        """Head follow-through: the head lags behind changes of speed (it tips back
        when the body starts moving and nods forward when it stops)."""
        dt = 0.12
        v1 = (self.x_at(t) - self.x_at(t - dt)) / dt / max(1e-6, self.scale)
        v0 = (self.x_at(t - dt) - self.x_at(t - 2 * dt)) / dt / max(1e-6, self.scale)
        acc = (v1 - v0) / dt                                 # units / s^2
        p.head += max(-9.0, min(9.0, -acc * 0.0022))

    def _idle_life(self, p: Pose, t: float):
        """Never frozen: slow weight shift between the legs and glances around."""
        w = math.sin(t * 2 * math.pi / 5.5 + self.seed % 5)
        p.l_leg += 2.5 * w
        p.r_leg -= 2.5 * w
        p.lean += 1.6 * w
        dart = None
        for d in self.darts:
            if d[0] <= t:
                dart = d
            else:
                break
        if dart is not None and t - dart[0] < 0.9:
            k = E.ease_out_cubic((t - dart[0]) / 0.12) * (1 - E.ease_in_out_cubic((t - dart[0] - 0.6) / 0.3))
            p.eye_x += dart[1] * k
            p.eye_y += dart[2] * k

    def _talk_gestures(self, p: Pose, u: float, beat: Beat, side, other, action):
        """Beat gestures while speaking: a new hand gesture every 1.2-1.8 s."""
        if action not in ("idle", "look", "nod"):
            p.head += 3 * math.sin(u * 7)
            return
        slot = int(u / 1.5)
        k = self.gestures[(slot + int(beat.start * 10)) % len(self.gestures)]
        w = ease(((u % 1.5) / 0.35)) * (1 - ease(((u % 1.5) - 1.1) / 0.4))
        fd = 1 if p.turn >= 0 else -1
        if k < 0.3:      # open palm toward the listener
            set_arm(p, side, 8 + 30 * w, 6 + 75 * w, fd)
        elif k < 0.5:    # both hands open
            p.l_arm = p.r_arm = 8 + 24 * w
            p.l_fore = p.r_fore = 6 + 60 * w
        elif k < 0.65:   # hand to chest
            set_arm(p, side, 8 + 18 * w, 6 + 125 * w, fd)
        elif k < 0.8:    # emphatic fist
            set_arm(p, side, 8 + 26 * w, 6 + 100 * w, fd)
            setattr(p, f"{side}_hand", "fist" if w > 0.5 else "open")
        p.head += 4 * math.sin(u * 5.3) + 2 * w

    # -- full pose -------------------------------------------------------------
    def pose(self, t: float, speaker_x: float | None = None) -> tuple[Pose, float]:
        """(pose, stage x) at time t."""
        i = self.beat_at(t)
        b = self.beats[i]
        p = self.action_pose(b.action, t, b)
        st = resolve_state(b.action)
        blend = b.blend_in if b.blend_in is not None else (
            st.entry if b.action != "idle" or i == 0 else self.blend)
        curve = E.get(b.ease or st.ease)
        if i > 0 and t - b.start < self.MAX_BLEND:
            prev = self.beats[i - 1]
            if b.blend_in is None:
                blend = max(blend, self._blend_for(prev, b))
        if i > 0 and t - b.start < blend:
            # entry curve per state (overshoot by default: limbs settle with weight),
            # with a soft start so the first frame never jumps
            x = (t - b.start) / blend
            w = curve(x) * (E.smoothstep(x / 0.3) if x < 0.3 else 1.0)
            src = self.action_pose(prev.action, t, prev)
            self._keep_hold(src, t, i - 1, prev)       # a carried prop leaves the hand smoothly
            _align_fk(src)
            _align_fk(p)
            released = [sd for sd in ("l", "r") if getattr(src, f"{sd}_reach") is not None
                        and getattr(p, f"{sd}_reach") is None]
            p = lerp_pose(src, p, w)
            for sd in released:      # FK already starts on the IK answer: let IK go early,
                # or IK-weight x FK-lerp makes the arm crawl, then snap at the end
                setattr(p, f"{sd}_reach_w", getattr(src, f"{sd}_reach_w") * (1 - E.smoothstep(min(1.0, w / 0.25))))
            p.lift = max(0.0, p.lift)
            p.blink = min(1.0, max(0.0, p.blink))
            p.mouth = min(1.0, max(0.0, p.mouth))
        else:
            _align_fk(p)             # as inside the blend above: aligned FK on both sides of
                                     # the blend's end, or the arm jumps the frame it ends
        p.l_reach_w = min(1.0, max(0.0, p.l_reach_w))      # overshooting blends must not
        p.r_reach_w = min(1.0, max(0.0, p.r_reach_w))      # push the arm past its target
        self._keep_hold(p, t, i, b)
        self._follow_through(p, t, b)
        x = self.x_at(t)
        # look at whoever speaks
        if speaker_x is not None and abs(speaker_x - x) > 40 and b.action not in MOVING:
            toward = 1 if speaker_x > x else -1
            p.eye_x = 0.7 * toward
            if p.turn * toward < 0.2:
                p.look += 0.2 * toward
        mouth, vis = self.mouth(t, b)
        if b.action not in ("laugh",) and p.mouth < 0.1:
            p.mouth = mouth
            p.viseme = vis
        p.blink = max(p.blink, self.blink(t))
        return p, x
