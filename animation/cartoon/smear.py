"""Smear frames for fast motion (C5).

`smear_for(package, ctx, joints_at)` returns {part: (stretch, angle)}: the part
is drawn stretched by `stretch` (1 .. `smear.max_stretch`) along the direction
`angle` (rig convention, degrees) it is moving in, about the joint that drives
it, and thinned a little across, the way an animator draws one elongated
in-between instead of a blur.

Smears are deliberate and short:

- a limb smears only while its tip moves faster than its threshold
  (`smear.min_speed` from the package, in rig units per second, scaled per
  group below);
- only on the first `MAX_RUN` frames of a fast move, never more than 3 frames
  in a row, so a long fast motion (a wave, a run) shows a flick, not a blur;
- nothing at all when the package disables smears or without motion history.

Groups (all parts of a group get the same transform, so they stay joined):

| group | driven by | parts | catches |
|---|---|---|---|
| arms | wrist speed | forearm, hand | fast swings, throws, grabs |
| head | head speed | head, hair, cap, face | head snaps, takes, impacts |
| legs | ankle speed | shin, foot | fast running steps, kicks |
| `*` (whole figure) | turn speed | everything, sideways | sudden turns |
"""
from __future__ import annotations

import math

import skia

MAX_RUN = 3                 # longest run of smeared frames
TURN_SPEED = 4.5            # facing units per second that start a turn smear
# group -> (driving joint, parts, threshold as a multiple of smear.min_speed, trail units)
GROUPS = {
    "l_arm": ("l_wrist", ("l_forearm", "l_hand"), 1.5, 34.0),
    "r_arm": ("r_wrist", ("r_forearm", "r_hand"), 1.5, 34.0),
    "head": ("head", ("head", "hair_back", "hair_front", "accessory_cap", "face", "ears"), 0.72, 40.0),
    "l_leg": ("l_ankle", ("l_shin", "l_foot"), 0.6, 24.0),
    "r_leg": ("r_ankle", ("r_shin", "r_foot"), 0.6, 24.0),
}
GROUP_OF = {part: g for g, (_, parts, _, _) in GROUPS.items() for part in parts}


def config(package) -> dict:
    s = dict(package.manifest.get("smear", {}) or {})
    return {"enabled": bool(s.get("enabled", True)),
            "max_stretch": max(1.0, float(s.get("max_stretch", 1.5))),
            "min_speed": max(1.0, float(s.get("min_speed", 2600.0)))}


def _amount(v: float, thr: float, max_stretch: float) -> float:
    return 1.0 + (max_stretch - 1.0) * max(0.0, min(1.0, (v - thr) / thr))


def smear_for(package, ctx, joints_at) -> dict[str, tuple[float, float]]:
    """{part: (stretch, angle)} for this frame; empty when nothing moves fast."""
    if ctx is None or getattr(ctx, "pose_at", None) is None:
        return {}
    cfg = config(package)
    if not cfg["enabled"]:
        return {}
    fps = max(1, int(ctx.fps))
    dt = 1.0 / fps
    try:
        js = [joints_at(ctx.t - k * dt) for k in range(MAX_RUN + 2)]      # now, 1, 2, 3, 4 frames ago
    except Exception:
        return {}
    out: dict[str, tuple[float, float]] = {}
    for g, (joint, parts, mult, _) in GROUPS.items():
        thr = cfg["min_speed"] * mult
        speeds = [math.dist(js[k][joint], js[k + 1][joint]) * fps for k in range(MAX_RUN + 1)]
        if speeds[0] <= thr or all(s > thr for s in speeds):   # slow, or past its 3rd frame
            continue
        (x1, y1), (x0, y0) = js[0][joint], js[1][joint]
        ang = math.degrees(math.atan2(x1 - x0, y1 - y0))
        st = _amount(speeds[0], thr, cfg["max_stretch"])
        for p in parts:
            out[p] = (st, ang)
    try:                                       # sudden turn: the whole figure, sideways
        turns = [ctx.pose_at(ctx.t - k * dt).turn for k in range(MAX_RUN + 2)]
    except Exception:
        turns = None
    if turns:
        sp = [abs(turns[k] - turns[k + 1]) * fps for k in range(MAX_RUN + 1)]
        if sp[0] > TURN_SPEED and not all(s > TURN_SPEED for s in sp):
            st = 1.0 + 0.5 * (cfg["max_stretch"] - 1.0) * min(1.0, (sp[0] - TURN_SPEED) / TURN_SPEED)
            out["*"] = (st, 90.0 if turns[0] >= turns[1] else -90.0)
    return out


def matrix(center: tuple[float, float], stretch: float, angle: float, trail: float = 0.0) -> skia.Matrix:
    """Rig-space matrix: stretch by `stretch` along `angle` about `center`, thin across
    (area kept roughly), and pull back by `trail` * (stretch - 1) so the smear trails."""
    m = skia.Matrix()
    if stretch <= 1.0:
        return m
    a = math.radians(angle)
    ux, uy = math.sin(a), math.cos(a)            # rig angle -> screen direction
    back = trail * (stretch - 1.0)
    m.preTranslate(center[0] - ux * back, center[1] - uy * back)
    rot = math.degrees(math.atan2(uy, ux))       # skia angle of the motion direction
    m.preRotate(rot)
    m.preScale(stretch, stretch ** -0.35)
    m.preRotate(-rot)
    m.preTranslate(-center[0], -center[1])
    return m


def part_matrix(smears: dict, part: str, joints: dict) -> skia.Matrix | None:
    """The smear transform for one part (None when it is not smeared)."""
    s = smears.get(part)
    if s is None:
        return None
    g = GROUP_OF.get(part)
    if g is None:
        return None
    joint, _, _, trail = GROUPS[g]
    return matrix(joints[joint], s[0], s[1], trail)


def figure_matrix(smears: dict, joints: dict) -> skia.Matrix | None:
    s = smears.get("*")
    if s is None:
        return None
    return matrix(joints["pelvis"], s[0], s[1], 0.0)
