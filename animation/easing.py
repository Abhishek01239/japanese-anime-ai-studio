"""Easing curves and simple physics for timeline animation.

Every function here is pure and deterministic: given the same inputs it
returns the same value, whatever the frame rate, so frames can be rendered
in any order (or in parallel) and still agree.

Curves take a progress value `x` (clamped to 0..1) and return 0..1, except
the overshooting ones (`ease_out_back`, `ease_out_elastic`), which pass 1
before settling on it.
"""
from __future__ import annotations

import math


def clamp01(x: float) -> float:
    return 0.0 if x <= 0 else 1.0 if x >= 1 else x


def linear(x: float) -> float:
    return clamp01(x)


def ease_in_cubic(x: float) -> float:
    x = clamp01(x)
    return x * x * x


def ease_out_cubic(x: float) -> float:
    x = clamp01(x) - 1
    return x * x * x + 1


def ease_in_out_cubic(x: float) -> float:
    x = clamp01(x)
    return 4 * x * x * x if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2


def ease_out_back(x: float, overshoot: float = 1.70158) -> float:
    x = clamp01(x) - 1
    return 1 + x * x * ((overshoot + 1) * x + overshoot)


def ease_in_back(x: float, overshoot: float = 1.70158) -> float:
    x = clamp01(x)
    return x * x * ((overshoot + 1) * x - overshoot)


def ease_out_elastic(x: float, period: float = 0.3) -> float:
    x = clamp01(x)
    if x in (0.0, 1.0):
        return x
    return 2 ** (-10 * x) * math.sin((x - period / 4) * (2 * math.pi) / period) + 1


def ease_out_bounce(x: float) -> float:
    x = clamp01(x)
    n, d = 7.5625, 2.75
    if x < 1 / d:
        return n * x * x
    if x < 2 / d:
        x -= 1.5 / d
        return n * x * x + 0.75
    if x < 2.5 / d:
        x -= 2.25 / d
        return n * x * x + 0.9375
    x -= 2.625 / d
    return n * x * x + 0.984375


def smoothstep(x: float) -> float:
    x = clamp01(x)
    return x * x * (3 - 2 * x)


EASINGS = {
    "linear": linear, "ease_in_cubic": ease_in_cubic, "ease_out_cubic": ease_out_cubic,
    "ease_in_out_cubic": ease_in_out_cubic, "ease_out_back": ease_out_back,
    "ease_in_back": ease_in_back, "ease_out_elastic": ease_out_elastic,
    "ease_out_bounce": ease_out_bounce, "smoothstep": smoothstep,
}
# camelCase aliases (as used in timeline JSON)
for _k, _f in list(EASINGS.items()):
    _parts = _k.split("_")
    EASINGS[_parts[0] + "".join(p.title() for p in _parts[1:])] = _f


def get(name: str | None):
    """An easing function by name (snake_case or camelCase); unknown names → ease_in_out_cubic."""
    return EASINGS.get(name or "", ease_in_out_cubic)


def cubic_bezier(x1: float, y1: float, x2: float, y2: float):
    """CSS-style cubic-bezier(x1, y1, x2, y2) easing, solved by Newton + bisection."""
    def bez(t, a, b):
        return 3 * a * (1 - t) ** 2 * t + 3 * b * (1 - t) * t * t + t ** 3

    def dbez(t, a, b):
        return 3 * a * (1 - t) ** 2 + 6 * (b - a) * (1 - t) * t + 3 * (1 - b) * t * t

    def f(x: float) -> float:
        x = clamp01(x)
        t = x
        for _ in range(8):
            d = dbez(t, x1, x2)
            if abs(d) < 1e-6:
                break
            t -= (bez(t, x1, x2) - x) / d
        if not 0 <= t <= 1 or abs(bez(t, x1, x2) - x) > 1e-4:
            lo, hi = 0.0, 1.0
            for _ in range(40):
                t = (lo + hi) / 2
                if bez(t, x1, x2) < x:
                    lo = t
                else:
                    hi = t
        return bez(t, y1, y2)
    return f


def spring(t: float, stiffness: float = 170.0, damping: float = 14.0, mass: float = 1.0) -> float:
    """Closed-form step response of a damped spring released at t=0 from 0 toward 1.

    Under-damped settings overshoot and wobble, like a cartoon reaction.
    Exact for any t, so it does not depend on the frame rate."""
    if t <= 0:
        return 0.0
    w0 = math.sqrt(stiffness / mass)
    zeta = damping / (2 * math.sqrt(stiffness * mass))
    if zeta < 1:
        wd = w0 * math.sqrt(1 - zeta * zeta)
        return 1 - math.exp(-zeta * w0 * t) * (math.cos(wd * t) + zeta * w0 / wd * math.sin(wd * t))
    if zeta == 1:
        return 1 - math.exp(-w0 * t) * (1 + w0 * t)
    r1 = -w0 * (zeta - math.sqrt(zeta * zeta - 1))
    r2 = -w0 * (zeta + math.sqrt(zeta * zeta - 1))
    return 1 - (r2 * math.exp(r1 * t) - r1 * math.exp(r2 * t)) / (r2 - r1)


def spring_impulse(t: float, frequency: float = 3.0, decay: float = 5.0) -> float:
    """A kick that wobbles around 0 and dies out: sin(2πft)·e^(−decay·t), 0 before t=0.

    Used for squash-and-stretch after a landing, a shock or a sudden stop."""
    if t <= 0:
        return 0.0
    return math.sin(2 * math.pi * frequency * t) * math.exp(-decay * t)


def smooth_damp(current: float, target: float, velocity: float, smooth_time: float,
                dt: float, max_speed: float = float("inf")) -> tuple[float, float]:
    """Critically damped follow (Game Programming Gems 4, 1.10); returns (value, velocity).

    Stable and frame-rate independent: integrating with many small steps or
    a few large ones arrives at (almost) the same place."""
    smooth_time = max(1e-4, smooth_time)
    omega = 2.0 / smooth_time
    x = omega * dt
    exp = 1.0 / (1.0 + x + 0.48 * x * x + 0.235 * x * x * x)
    change = current - target
    max_change = max_speed * smooth_time
    change = max(-max_change, min(max_change, change))
    tgt = current - change
    temp = (velocity + omega * change) * dt
    velocity = (velocity - omega * temp) * exp
    out = tgt + (change + temp) * exp
    if (target - current > 0) == (out > target):      # do not overshoot the target
        out = target
        velocity = (out - target) / dt if dt > 0 else 0.0
    return out, velocity


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def tween(t: float, t0: float, t1: float, a: float, b: float, easing="ease_in_out_cubic") -> float:
    """Value at time t of a tween from a (at t0) to b (at t1)."""
    f = get(easing) if isinstance(easing, str) else easing
    if t1 <= t0:
        return b if t >= t1 else a
    return lerp(a, b, f((t - t0) / (t1 - t0)))
