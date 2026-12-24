"""Which drawn view (front, three-quarter, side) a pose uses (C2).

`Pose.turn` runs from -1 (facing screen left) to 1 (facing screen right).
|turn| below VIEW_EDGES[0] is the front view, below VIEW_EDGES[1] three-quarter,
above it side. Turned views are drawn facing right; a left-facing figure is the
mirror image with the l/r art swapped.

Two things keep a turn from popping:
- `view_for` applies a stateless hysteresis (it compares this frame's turn
  with the previous frame's), so a turn hovering at an edge does not flicker;
- `view_weights` cross-fades the two views inside a narrow band around each
  edge. The joints move continuously with `turn`, so both drawings sit on the
  same skeleton and the dissolve reads as the body rotating.
"""
from __future__ import annotations

from animation.cartoon.interfaces import VIEW_EDGES, VIEW_HYSTERESIS, VIEWS

BLEND_BAND = 0.08        # width (in |turn|) of the cross-fade around each edge
MIN_TURN_SPEED = 0.004   # |turn| change per frame below which no cross-fade is drawn


def _smooth(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


def view_of(turn: float, prev_turn: float | None = None) -> str:
    """View for |turn|; with prev_turn the edge moves VIEW_HYSTERESIS/2 the way
    the turn is going, so it must pass the edge clearly before switching."""
    a = abs(turn)
    shift = 0.0
    if prev_turn is not None:
        d = a - abs(prev_turn)
        if d > 1e-6:
            shift = VIEW_HYSTERESIS / 2
        elif d < -1e-6:
            shift = -VIEW_HYSTERESIS / 2
    for i, edge in enumerate(VIEW_EDGES):
        if a < edge + shift:
            return VIEWS[i]
    return VIEWS[-1]


def is_mirrored(view: str, turn: float) -> bool:
    return view != "front" and turn < 0


def view_weights(turn: float, band: float = BLEND_BAND) -> list[tuple[str, float]]:
    """[(view, weight)]: one view, or two that cross-fade inside the band."""
    a = abs(turn)
    for i, edge in enumerate(VIEW_EDGES):
        lo, hi = edge - band / 2, edge + band / 2
        if a < lo:
            return [(VIEWS[i], 1.0)]
        if a < hi:
            w = _smooth((a - lo) / band)
            if w <= 0.0:
                return [(VIEWS[i], 1.0)]
            if w >= 1.0:
                return [(VIEWS[i + 1], 1.0)]
            return [(VIEWS[i], 1.0 - w), (VIEWS[i + 1], w)]
    return [(VIEWS[-1], 1.0)]
