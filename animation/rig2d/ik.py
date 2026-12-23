"""Two-bone inverse kinematics in the rig's angle convention.

Angles are degrees measured from straight down toward +x, the same as
`rig.vec(angle, length) = (sin a, cos a) * length` (y grows downward). The
solver keeps both bone lengths exact: an unreachable target is approached
along the straight line until the chain is fully extended.
"""
from __future__ import annotations

import math


def _vec(a: float, length: float) -> tuple[float, float]:
    r = math.radians(a)
    return (math.sin(r) * length, math.cos(r) * length)


def two_bone(root, target, l1: float, l2: float, bend: str | int = "down"):
    """(upper angle, lower angle, middle joint, end point) reaching `target` from `root`.

    bend: "down" puts the middle joint (elbow/knee) on the lower solution,
    "up" on the higher one, +1 / -1 picks the side (positive = clockwise of
    the root→target line in screen space)."""
    dx, dy = target[0] - root[0], target[1] - root[1]
    dist = math.hypot(dx, dy)
    dist_c = max(abs(l1 - l2) + 1e-3, min(l1 + l2 - 1e-3, dist))
    base = math.degrees(math.atan2(dx, dy))
    cos_a = (l1 * l1 + dist_c * dist_c - l2 * l2) / (2 * l1 * dist_c)
    alpha = math.degrees(math.acos(max(-1.0, min(1.0, cos_a))))
    sols = []
    for s in (1, -1):
        a1 = base + s * alpha
        mid = (root[0] + _vec(a1, l1)[0], root[1] + _vec(a1, l1)[1])
        # the end point lies on the clamped line toward the target
        ex = root[0] + (dx / dist * dist_c if dist > 1e-9 else 0.0)
        ey = root[1] + (dy / dist * dist_c if dist > 1e-9 else dist_c)
        a2 = math.degrees(math.atan2(ex - mid[0], ey - mid[1]))
        sols.append((s, a1, a2, mid, (ex, ey)))
    if bend == "down":
        pick = max(sols, key=lambda v: v[3][1])
    elif bend == "up":
        pick = min(sols, key=lambda v: v[3][1])
    else:
        pick = sols[0] if int(bend) >= 0 else sols[1]
    _, a1, a2, mid, end = pick
    return a1, a2, mid, end


def blend_angle(a: float, b: float, w: float) -> float:
    """Blend two angles in degrees along the shorter way round."""
    d = (b - a + 180.0) % 360.0 - 180.0
    return a + d * w
