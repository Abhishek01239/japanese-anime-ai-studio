"""Walk and run cycles with planted feet.

The step phase comes from the distance the hips have travelled, never from
the clock, so a foot on the ground stays exactly where it was put down: no
sliding, whatever the speed (slowing down, speeding up, stopping). Each foot
alternates a stance phase (fixed on the ground while the body passes over
it) and a swing phase (an arc forward to its next footprint). Knees bend by
inverse kinematics in `Character.solve`.
"""
from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass
class GaitStyle:
    stride: float = 1.3      # full cycle length, in leg lengths
    period: float = 1.05     # seconds per cycle at normal speed
    duty: float = 0.58       # share of the cycle a foot is on the ground
    lift: float = 0.16       # swing foot height, in leg lengths
    bob: float = 0.035       # hip rise and fall, in leg lengths
    crouch: float = 0.04     # hips lower than a straight leg, in leg lengths
    lean: float = 4.0        # forward lean (degrees)
    arm_swing: float = 26.0  # degrees
    elbow: float = 18.0      # resting elbow bend
    bounce: float = 0.0      # extra hop in the hips (happy walk)


STYLES = {
    "walk": GaitStyle(),
    "tired": GaitStyle(stride=0.85, period=1.35, duty=0.66, lift=0.07, bob=0.02, crouch=0.06,
                       lean=10, arm_swing=8, elbow=4),
    "happy": GaitStyle(stride=1.35, period=0.9, lift=0.22, bob=0.05, lean=1, arm_swing=34,
                       elbow=30, bounce=0.05),
    "sneak": GaitStyle(stride=1.0, period=1.4, duty=0.7, lift=0.2, crouch=0.2, lean=14,
                       arm_swing=10, elbow=80),
    "tiptoe": GaitStyle(stride=0.7, period=1.1, duty=0.55, lift=0.24, bob=0.04, crouch=0.0,
                        lean=-2, arm_swing=6, elbow=70),
    "angry": GaitStyle(stride=1.4, period=0.85, lift=0.12, bob=0.03, lean=9, arm_swing=30,
                       elbow=60),
    "run": GaitStyle(stride=2.6, period=0.62, duty=0.36, lift=0.42, bob=0.05, crouch=0.08,
                     lean=12, arm_swing=48, elbow=95),
    "sprint": GaitStyle(stride=3.2, period=0.5, duty=0.32, lift=0.5, bob=0.05, crouch=0.1,
                        lean=20, arm_swing=60, elbow=100),
}

EMOTION_STYLE = {"tired": "tired", "sad": "tired", "happy": "happy", "excited": "happy",
                 "joyful": "happy", "angry": "angry", "scared": "sneak", "curious": "sneak"}


def style_for(action: str, emotion: str = "") -> GaitStyle:
    if action in ("sneak", "tiptoe"):
        return STYLES[action]
    if action == "run":
        return STYLES["sprint" if emotion in ("hyper", "scared", "excited") else "run"]
    return STYLES.get(EMOTION_STYLE.get(emotion, "walk"), STYLES["walk"])


def speed(style: GaitStyle, leg: float) -> float:
    """Travel speed (character units per second) at the style's cadence."""
    return style.stride * leg / style.period


def foot(d: float, offset: float, st: GaitStyle, leg: float) -> tuple[float, float, float]:
    """Foot position relative to the hips for hips at distance d (units).

    Returns (forward x, height above ground, phase 0..1 of this foot)."""
    L = st.stride * leg
    u = ((d / L) + offset) % 1.0
    n = math.floor((d / L) + offset)
    stance_len = st.duty * L
    if u < st.duty:                      # planted: hips pass over it
        plant = (n - offset) * L + stance_len / 2
        return plant - d, 0.0, u
    # swing from this footprint to the next one, in an arc
    k = (u - st.duty) / (1 - st.duty)
    k_e = k * k * (3 - 2 * k)
    start = (n - offset) * L + stance_len / 2
    end = start + L
    x = start + (end - start) * k_e
    h = math.sin(math.pi * k) * st.lift * leg * (1.0 + 0.3 * math.sin(math.pi * k))
    return x - d, h, u


def gait(d: float, st: GaitStyle, leg: float) -> dict:
    """Everything a walk/run pose needs at travelled distance d (units)."""
    L = st.stride * leg
    rf = foot(d, 0.0, st, leg)
    lf = foot(d, 0.5, st, leg)
    phase = (d / L) % 1.0
    # hips: highest when passing over the planted foot, lowest at the steps
    bob = math.cos(4 * math.pi * (phase - st.duty / 2)) * st.bob * leg
    hop = abs(math.sin(2 * math.pi * phase)) * st.bounce * leg
    airborne = st.duty < 0.5           # running: both feet off the ground mid-step
    hip_drop = st.crouch * leg - bob - hop
    if airborne:
        hip_drop -= max(0.0, math.sin(4 * math.pi * phase)) * st.bob * leg
    swing = math.sin(2 * math.pi * phase)
    return {"r_foot": rf, "l_foot": lf, "hip_drop": hip_drop, "swing": swing,
            "phase": phase}
