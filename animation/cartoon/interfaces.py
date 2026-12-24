"""Shared contracts of the cartoon puppet engine (docs/SHARED_INTERFACES.md §14).

Owned by the orchestrator. Specialist agents import these names and never
redefine them; a change here is a contract change (version bump, board row).

The cartoon engine is an extension of the existing rig, not a new engine:
`animation.rig2d.rig.Character.solve(pose)` still computes every joint, and a
cartoon figure only changes how the solved skeleton is drawn (SVG parts
placed on bones instead of stick lines).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Protocol

SCHEMA_ID = "cartoon-character/1"          # character.json "schema" value
PHONEME_SCHEMA_ID = "kokoro-phonemes/1"    # <line>.phonemes.json "schema" value

# -- views ----------------------------------------------------------------------
VIEWS = ("front", "three_quarter", "side")
# |Pose.turn| boundaries between front | three_quarter | side, and the dead band
# that keeps a view from flickering when |turn| sits on a boundary.
VIEW_EDGES = (0.22, 0.62)
VIEW_HYSTERESIS = 0.04
# Art is drawn facing screen RIGHT (turn > 0) for three_quarter and side; a
# figure facing left (turn < 0) is the same art mirrored about x = 0.

# -- skeleton -> bones ------------------------------------------------------------
# Angles use the RIG convention (animation.rig2d.rig.vec): 0 = down (+y), +90 =
# screen right (+x), 180 = up; the angle of a direction (dx, dy) is atan2(dx, dy).
# Skia rotates the other way, so a part is drawn with canvas.rotate(-(angle - rest)).
#
# BONES[name] = (pivot joint, aim). The part's pivot sits on the pivot joint; its
# angle is the direction from aim[0] to aim[1]. aim None = the part stays level
# (feet keep ground contact). Joint names are keys of Character.solve().
BONES: dict[str, tuple[str, tuple[str, str] | None]] = {
    "pelvis": ("pelvis", ("pelvis", "neck_base")),
    "torso": ("pelvis", ("pelvis", "neck_base")),
    "neck": ("neck_base", ("neck_base", "head")),
    "head": ("head", ("neck_base", "head")),
    "l_upper_arm": ("l_shoulder", ("l_shoulder", "l_elbow")),
    "r_upper_arm": ("r_shoulder", ("r_shoulder", "r_elbow")),
    "l_forearm": ("l_elbow", ("l_elbow", "l_wrist")),
    "r_forearm": ("r_elbow", ("r_elbow", "r_wrist")),
    "l_hand": ("l_wrist", ("l_elbow", "l_wrist")),
    "r_hand": ("r_wrist", ("r_elbow", "r_wrist")),
    "l_thigh": ("l_hip", ("l_hip", "l_knee")),
    "r_thigh": ("r_hip", ("r_hip", "r_knee")),
    "l_shin": ("l_knee", ("l_knee", "l_ankle")),
    "r_shin": ("r_knee", ("r_knee", "r_ankle")),
    "l_foot": ("l_ankle", None),
    "r_foot": ("r_ankle", None),
}
# Default rest_angle (direction the bone points in the art): limbs and hands hang
# down (0); pelvis, torso, neck and head point up (180).
REST_ANGLE = {b: (180.0 if b in ("pelvis", "torso", "neck", "head") else 0.0) for b in BONES}


def bone_angle(joints: dict, bone: str) -> float | None:
    """Rig-convention angle of a bone in solved joints (None for level parts)."""
    import math
    aim = BONES[bone][1]
    if aim is None:
        return None
    (ax, ay), (bx, by) = joints[aim[0]], joints[aim[1]]
    return math.degrees(math.atan2(bx - ax, by - ay))


REQUIRED_PARTS = ("head", "torso", "l_upper_arm", "r_upper_arm", "l_forearm", "r_forearm",
                  "l_thigh", "r_thigh", "l_shin", "r_shin", "l_foot", "r_foot")
OPTIONAL_PARTS = ("pelvis", "neck", "hair_back", "hair_front", "ears")
PART_PREFIXES = ("clothing_", "accessory_", "hair_")    # free-named extra layers

# -- hands, face, mouth --------------------------------------------------------------
HAND_SHAPES = ("open", "relaxed", "fist", "point", "grip", "thumbs_up", "wave")
POSE_HAND_TO_SHAPE = {"open": "open", "fist": "fist", "point": "point"}   # Pose.l_hand / r_hand

EYE_STATES = ("open", "half", "closed", "happy", "angry", "sad", "surprised")
BROW_STATES = ("neutral", "raised", "angry", "sad", "worried")
# Mouth shapes for speech (Preston Blair set, as used in studio lip-sync)
VISEMES = ("rest", "MBP", "AI", "E", "O", "U", "FV", "L", "WQ", "etc")
# Mouth shapes for expressions while not speaking
MOUTH_EXPRESSIONS = ("smile", "grin", "frown", "open_smile", "shout", "smirk", "wavy")


# -- speech timing --------------------------------------------------------------------
@dataclass(frozen=True)
class PhonemeTiming:
    phoneme: str          # Kokoro (misaki) phoneme symbol, e.g. "ɪ", "t", " "
    start: float          # seconds from the start of the line's audio
    end: float


@dataclass(frozen=True)
class LipSyncTrack:
    """One spoken line placed on the video timeline."""
    who: str
    start: float                        # line start on the video timeline (s)
    end: float
    timings: tuple[PhonemeTiming, ...]  # empty when the voice gave no timings


# -- drawing ------------------------------------------------------------------------
@dataclass
class DrawContext:
    """What a cartoon figure may know besides its pose. Frames are rendered
    independently (shards, retries, any order): nothing is carried from one frame
    to the next. Motion history is sampled with `pose_at`, never stored."""
    t: float                                   # video time (s)
    fps: int
    who: str
    pose_at: Callable[[float], object]         # Pose of this character at any time
    speech: LipSyncTrack | None = None         # the line this character is speaking, if any
    seed: int = 0                              # stable per character
    extras: dict = field(default_factory=dict)


class CartoonFigure(Protocol):
    """A cartoon character as the director sees it. Implementations subclass
    animation.rig2d.rig.Character, keep solve() unchanged (proportions come from
    character.json) and replace draw()."""
    standing_height: float
    head_r: float
    thigh: float
    shin: float

    def solve(self, pose) -> dict: ...

    def draw(self, canvas, pose, ctx: DrawContext | None = None) -> None: ...

    def anchor(self, name: str, joints: dict) -> tuple[float, float]:
        """Rig-unit point for props, bubbles and effects: "head_top", "mouth",
        "l_grip", "r_grip", "feet"."""
        ...
