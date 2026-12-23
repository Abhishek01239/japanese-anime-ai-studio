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


def min_reach(l1: float, l2: float, min_angle: float) -> float:
    """Shortest root→end distance allowed when the joint may close to `min_angle` degrees."""
    a = math.radians(max(0.0, min(180.0, min_angle)))
    return math.sqrt(max(0.0, l1 * l1 + l2 * l2 - 2 * l1 * l2 * math.cos(a)))


def interior_angle(root, mid, end) -> float:
    """Angle at the middle joint in degrees (180 = straight limb)."""
    ax, ay = root[0] - mid[0], root[1] - mid[1]
    bx, by = end[0] - mid[0], end[1] - mid[1]
    na, nb = math.hypot(ax, ay), math.hypot(bx, by)
    if na < 1e-9 or nb < 1e-9:
        return 0.0
    return math.degrees(math.acos(max(-1.0, min(1.0, (ax * bx + ay * by) / (na * nb)))))


def two_bone(root, target, l1: float, l2: float, bend: str | int = "down",
             min_angle: float = 12.0):
    """(upper angle, lower angle, middle joint, end point) reaching `target` from `root`.

    bend: "down" puts the middle joint (elbow/knee) on the lower solution,
    "up" on the higher one, +1 / -1 picks the side (positive = clockwise of
    the root→target line in screen space). Joint constraint: the elbow / knee
    never folds tighter than `min_angle` degrees (a target too close to the
    root is pushed out along the same line)."""
    dx, dy = target[0] - root[0], target[1] - root[1]
    dist = math.hypot(dx, dy)
    dist_c = max(abs(l1 - l2) + 1e-3, min_reach(l1, l2, min_angle),
                 min(l1 + l2 - 1e-3, dist))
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
