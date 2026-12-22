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

from animation.rig2d.rig import Pose, lerp_pose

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
                "curious": "curious"}
MOVING = {"walk", "run"}


def parse_action(text: str) -> str | None:
    text = (text or "").lower()
    for pattern, action in ACTION_WORDS:
        if re.search(pattern, text):
            return action
    return None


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


@dataclass
class Performer:
    name: str
    beats: list
    seed: int = 0
    envelope: list = field(default_factory=list)   # mouth openness per frame (0..1)
    fps: int = 24
    blend: float = 0.32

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

    # -- helpers ----------------------------------------------------------------
    def beat_at(self, t: float) -> int:
        for i, b in enumerate(self.beats):
            if b.start <= t < b.end:
                return i
        return len(self.beats) - 1 if t >= self.beats[-1].end else 0

    def x_at(self, t: float) -> float:
        b = self.beats[self.beat_at(t)]
        if b.action in MOVING and b.end > b.start:
            # accelerate in, cruise, slow down at the end of the walk
            u = (t - b.start) / (b.end - b.start)
            return b.x_from + (b.x_to - b.x_from) * ease(u * 1.15)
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

    def blink(self, t: float) -> float:
        for b in self.blinks:
            d = t - b
            if 0 <= d < 0.16:
                return 1.0 - abs(d - 0.08) / 0.08 * 0.6
        return 0.0

    # -- actions -------------------------------------------------------------
    def action_pose(self, action: str, t: float, beat: Beat) -> Pose:
        u = t - beat.start
        dur = max(0.1, beat.end - beat.start)
        face = FACE_EMOTION.get(beat.emotion, "neutral")
        facing = beat.facing
        side = "r" if facing >= 0 else "l"        # the arm on the facing side leads
        other = "l" if side == "r" else "r"
        breath = 0.5 + 0.5 * math.sin(t * 2 * math.pi / 3.6 + self.seed % 7)
        p = Pose(turn=facing, emotion=face, breath=breath,
                 lean=1.2 * math.sin(t * 0.7 + self.seed), head=1.5 * math.sin(t * 0.9 + self.seed))
        arms = lambda **kw: p.__dict__.update(kw)  # noqa: E731

        if action in MOVING:
            run = action == "run"
            period = 0.62 if run else 1.0
            ph = (u / period) * 2 * math.pi
            swing = 34 if run else 24
            direction = 1 if beat.x_to >= beat.x_from else -1
            p.turn = 0.75 * direction
            s = math.sin(ph)
            # legs swing forward/back in the walking direction, the back leg bends
            lw, rw = swing * s, -swing * s
            p.l_leg = -direction * lw
            p.r_leg = direction * rw
            p.l_shin = max(0.0, -s) * (60 if run else 38) + 4
            p.r_shin = max(0.0, s) * (60 if run else 38) + 4
            p.lift = abs(math.cos(ph)) * (26 if run else 8)
            arm_sw = 40 if run else 22
            p.l_arm = 6 + direction * (arm_sw * s) * 0.6
            p.r_arm = 6 + direction * (arm_sw * s) * 0.6
            p.l_fore = 80 if run else 16
            p.r_fore = 80 if run else 16
            p.lean = direction * (11 if run else 3)
            p.sway = -direction * (0.6 if run else 0.3) + 0.15 * s
            if run:
                p.l_hand = p.r_hand = "fist"
            return p
        if action == "wave":
            arms(**{f"{side}_arm": 150, f"{side}_fore": 25 + 28 * math.sin(u * 2 * math.pi * 2.2),
                    f"{side}_hand": "open"})
            p.emotion = face if face != "neutral" else "happy"
            p.head = 6 * (1 if side == "r" else -1)
        elif action == "point":
            reach = ease(u / 0.35)
            arms(**{f"{side}_arm": 8 + 82 * reach, f"{side}_fore": 4, f"{side}_hand": "point"})
            p.lean = (4 if side == "r" else -4) * reach
        elif action == "jump":
            k = u % 1.4
            if k < 0.25:                            # anticipation
                c = ease(k / 0.25)
                p.l_leg = p.r_leg = 10 * c
                p.l_shin = p.r_shin = 40 * c
                p.squash = 1 - 0.06 * c
                p.l_arm = p.r_arm = 20 - 15 * c
            elif k < 0.85:                          # airborne
                a = (k - 0.25) / 0.6
                p.lift = 170 * math.sin(a * math.pi)
                p.l_arm = p.r_arm = 150
                p.l_fore = p.r_fore = 10
                p.l_leg, p.r_leg = 6, 6
                p.l_shin = p.r_shin = 20
                p.squash = 1.04
                p.emotion = face if face != "neutral" else "happy"
                p.mouth = 0.5
            else:                                   # landing
                c = 1 - ease((k - 0.85) / 0.4)
                p.l_shin = p.r_shin = 36 * c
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
            arms(**{f"{side}_arm": 22, f"{side}_fore": 150, f"{side}_hand": "fist",
                    f"{other}_arm": 18, f"{other}_fore": 95})
            p.head = -8 if side == "r" else 8
            p.eye_y, p.eye_x = -0.8, 0.6 if side == "r" else -0.6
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
            arms(**{f"{a}_arm": 30 + 60 * punch, f"{a}_fore": 120 * (1 - punch), f"{a}_hand": "fist",
                    f"{b}_arm": 28, f"{b}_fore": 125, f"{b}_hand": "fist"})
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
        elif action == "look":
            p.look = 0.25 * (1 if facing >= 0 else -1)
        if beat.speaking and action in ("idle", "look", "nod", "clutch", "work", "sigh",
                                        "angry", "bounce"):
            self._talk_gestures(p, u, beat, side, other, action)
        return p

    def _talk_gestures(self, p: Pose, u: float, beat: Beat, side, other, action):
        """Beat gestures while speaking: a new hand gesture every 1.2-1.8 s."""
        if action not in ("idle", "look", "nod"):
            p.head += 3 * math.sin(u * 7)
            return
        slot = int(u / 1.5)
        k = self.gestures[(slot + int(beat.start * 10)) % len(self.gestures)]
        w = ease(((u % 1.5) / 0.35)) * (1 - ease(((u % 1.5) - 1.1) / 0.4))
        if k < 0.3:      # open palm toward the listener
            setattr(p, f"{side}_arm", 8 + 30 * w)
            setattr(p, f"{side}_fore", 6 + 75 * w)
        elif k < 0.5:    # both hands open
            p.l_arm = p.r_arm = 8 + 24 * w
            p.l_fore = p.r_fore = 6 + 60 * w
        elif k < 0.65:   # hand to chest
            setattr(p, f"{other}_arm", 8 + 18 * w)
            setattr(p, f"{other}_fore", 6 + 125 * w)
        elif k < 0.8:    # emphatic fist
            setattr(p, f"{side}_arm", 8 + 26 * w)
            setattr(p, f"{side}_fore", 6 + 100 * w)
            setattr(p, f"{side}_hand", "fist" if w > 0.5 else "open")
        p.head += 4 * math.sin(u * 5.3) + 2 * w

    # -- full pose -------------------------------------------------------------
    def pose(self, t: float, speaker_x: float | None = None) -> tuple[Pose, float]:
        """(pose, stage x) at time t."""
        i = self.beat_at(t)
        b = self.beats[i]
        p = self.action_pose(b.action, t, b)
        if i > 0 and t - b.start < self.blend:
            prev = self.beats[i - 1]
            w = ease((t - b.start) / self.blend)
            p = lerp_pose(self.action_pose(prev.action, t, prev), p, w)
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
