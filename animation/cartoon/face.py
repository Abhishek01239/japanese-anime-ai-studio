"""Cartoon faces: expressions, blinks, squints, pupils, brows and the speaking mouth (C3).

`face_state(pose, ctx)` decides what the face shows at one moment;
`draw_face(canvas, package, view, state, frame)` draws it with the package's
art (Agent 1's eyes, pupils, brows and mouths; nothing is redrawn here). The
canvas is already at the head pivot, turned with the head and flipped for a
left-facing figure (C2's puppet does that).

Layers, from the bottom of the decision up:
1. the expression (eyes, brows, mouth, brow offset, squint, pupil bias) from the
   story emotion (`ctx.extras["emotion"]`, which keeps names such as
   "suspicious" that `Pose.emotion` folds away) or else `Pose.emotion`;
2. speech: while a line plays, the lip-sync mouth replaces the expression
   mouth (a long pause shows the expression again), and stressed syllables
   and questions lift the brows;
3. blinks (`Pose.blink`: above 0.5 closed, above 0.2 half) override the eyes;
4. pupils follow `Pose.eye_x/eye_y` plus the expression's bias, held under a
   half lid, with a fast deterministic tremble when scared.
Everything is a function of (pose, ctx): frames render in any order.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace

from animation.cartoon import lipsync

PUPIL_EYES = ("open", "half", "surprised")


@dataclass(frozen=True)
class Expression:
    eyes: str
    brows: str
    mouth: str
    brow_lift: float = 0.0          # units, negative = up
    pupil: tuple = (0.0, 0.0)       # bias added to the look direction (-1..1)
    squint: bool = False            # narrow the eyes (half lid)


EXPRESSIONS: dict[str, Expression] = {
    "neutral": Expression("open", "neutral", "rest"),
    "happy": Expression("open", "raised", "smile", -3.0),
    "sad": Expression("sad", "sad", "frown", 2.0, (0.0, 0.35)),
    "angry": Expression("angry", "angry", "frown", 3.0),
    "surprised": Expression("surprised", "raised", "O", -8.0),
    "confused": Expression("open", "worried", "wavy", -2.0, (0.35, -0.45)),
    "scared": Expression("surprised", "worried", "wavy", -5.0, (-0.2, 0.0)),
    "excited": Expression("surprised", "raised", "grin", -6.0),
    "suspicious": Expression("half", "angry", "smirk", 5.0, (0.7, 0.0), True),
    # rig and story names that map onto the nine above
    "joyful": Expression("happy", "raised", "open_smile", -4.0),
}
ALIASES = {"curious": "confused", "hyper": "excited", "warm": "happy", "calm": "neutral",
           "shocked": "surprised", "nervous": "scared", "determined": "angry",
           "tired": "sad", "bored": "neutral", "sleepy": "sad", "doubtful": "suspicious",
           "sly": "suspicious", "suspicion": "suspicious", "joy": "joyful", "laughing": "joyful"}
SPEECH_BROW = -7.0                  # units of lift on a full brow beat
BROW_LIFT_RANGE = (-11.0, 6.0)      # higher would slide the brows under Max's cap brim
LEGACY_VISEME = {"a": "AI", "o": "O", "e": "E", "m": "MBP"}


@dataclass(frozen=True)
class FaceState:
    eyes: str
    brows: str
    mouth: str
    pupil: tuple                    # look direction (-1..1, -1..1) in screen terms
    mouth_scale: float = 1.0        # lip-sync transition stretch (vertical)
    brow_lift: float = 0.0          # units added to brows_at y (negative = up)
    speaking: bool = False


def expression_for(name: str | None) -> Expression:
    n = (name or "neutral").lower()
    n = ALIASES.get(n, n)
    return EXPRESSIONS.get(n, EXPRESSIONS["neutral"])


def face_state(pose, ctx=None) -> FaceState:
    emo = None
    if ctx is not None and getattr(ctx, "extras", None):
        emo = ctx.extras.get("emotion")
    ex = expression_for(emo or getattr(pose, "emotion", "neutral"))
    eyes, brows, mouth = ex.eyes, ex.brows, ex.mouth
    lift = ex.brow_lift
    scale, speaking = 1.0, False
    t = ctx.t if ctx is not None else 0.0
    track = getattr(ctx, "speech", None) if ctx is not None else None
    if track is not None:
        m = lipsync.mouth_at(track, t)
        if m.speaking:
            speaking = True
            if m.viseme != "rest" or m.seg_dur < 0.35:
                mouth, scale = m.viseme, m.scale_y
        lift += SPEECH_BROW * lipsync.brow_beat(track, t)
    elif getattr(pose, "mouth", 0.0) > 0.12:       # no track: the rig's open-close mouth
        mouth = LEGACY_VISEME.get(getattr(pose, "viseme", "a"), "AI")
        if mouth == "AI" and pose.mouth < 0.3:
            mouth = "etc"
        speaking = True
    lift = max(BROW_LIFT_RANGE[0], min(BROW_LIFT_RANGE[1], lift))
    blink = getattr(pose, "blink", 0.0)
    if eyes not in ("closed", "happy"):
        if blink > 0.5:
            eyes = "closed"
        elif blink > 0.2 and eyes in ("open", "surprised"):
            eyes = "half"
    px = getattr(pose, "eye_x", 0.0) + ex.pupil[0]
    py = getattr(pose, "eye_y", 0.0) + ex.pupil[1]
    if (emo or getattr(pose, "emotion", "")) in ("scared", "nervous"):
        seed = getattr(ctx, "seed", 0) if ctx is not None else 0
        px += 0.12 * math.sin(t * 41.0 + seed)
        py += 0.08 * math.sin(t * 29.0 + 2 * seed)
    px, py = max(-1.0, min(1.0, px)), max(-1.0, min(1.0, py))
    return FaceState(eyes, brows, mouth, (px, py), scale, lift, speaking)


def mirrored(state: FaceState) -> FaceState:
    """The state as seen in a flipped (left-facing) drawing: look x reversed."""
    return replace(state, pupil=(-state.pupil[0], state.pupil[1]))


def draw_face(canvas, package, view: str, state: FaceState, frame: int = 0) -> None:
    f = package.manifest["face"][view]
    # eyes and pupils
    if package.has(view, "eyes", state.eyes):
        e = package.entry(view, "eyes", state.eyes)
        canvas.save()
        canvas.translate(f["eyes_at"][0] - e["pivot"][0], f["eyes_at"][1] - e["pivot"][1])
        package.art(view, "eyes", state.eyes).draw(canvas, frame)
        canvas.restore()
        if state.eyes in PUPIL_EYES:
            pe = f["pupils"]
            rx, ry = pe["range"]
            lx, ly = state.pupil[0] * rx, state.pupil[1] * ry
            if state.eyes == "half":
                ly = max(ly, 0.3 * ry)              # held under the lid
            for px, py in pe["at"]:
                canvas.save()
                canvas.translate(f["eyes_at"][0] + px + lx - pe["art"]["pivot"][0],
                                 f["eyes_at"][1] + py + ly - pe["art"]["pivot"][1])
                package.art(view, "pupil", "pupil").draw(canvas, frame)
                canvas.restore()
    # brows (moved by the brow lift)
    if package.has(view, "brows", state.brows):
        b = package.entry(view, "brows", state.brows)
        canvas.save()
        canvas.translate(f["brows_at"][0] - b["pivot"][0], f["brows_at"][1] + state.brow_lift - b["pivot"][1])
        package.art(view, "brows", state.brows).draw(canvas, frame)
        canvas.restore()
    # mouth (transition stretch about its anchor)
    if package.has(view, "mouth", state.mouth):
        mo = package.entry(view, "mouth", state.mouth)
        canvas.save()
        canvas.translate(*f["mouth_at"])
        if state.mouth_scale != 1.0:
            canvas.scale(1.0 + (1.0 - state.mouth_scale) * 0.3, state.mouth_scale)
        canvas.translate(-mo["pivot"][0], -mo["pivot"][1])
        package.art(view, "mouth", state.mouth).draw(canvas, frame)
        canvas.restore()
