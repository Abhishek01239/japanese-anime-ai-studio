"""Secondary motion for cutout parts: hair, caps, clothing and hands (C5).

`chain_angles(package, view, ctx, joints_at)` returns, for every loose part of
the view, how many degrees (rig convention: + turns toward screen right for a
part hanging down) it trails the bone it hangs from. The puppet adds this to
the part's rotation, so hair swings back when the head turns, the cap brim
wobbles when Max lands, and a hand flops after a fast arm swing.

Each part is a damped spring (stiffness and damping, as a frequency and a
damping ratio) pulled toward its bone, plus:

- **inertia**: the bone's pivot accelerating one way pushes the part the
  other way (hair flies back when Max starts to run, forward when he stops);
- **gravity**: a tilted head leaves its hair hanging a little closer to down;
- **lift**: hair flicks up while rising and down while falling.

The spring is never stored. Each frame it is simulated afresh over the last
`WINDOW` seconds of the motion, sampled through `joints_at(t)` (and the stage
position, when the director gives `ctx.extras["x_at"]`), so the answer only
depends on t: frames can render in any order (SHARED_INTERFACES §14.1).

Parameters come from the package (`character.json` "secondary": {part: {...}},
keys `bone`, `stiffness` or `freq`, `damping` or `zeta`, `gravity`, `accel`,
`lift`, `max_angle`) over the defaults below. A part named `clothing_*`,
`hair_*` or `accessory_*` gets a chain automatically.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace

from animation.cartoon.interfaces import REST_ANGLE, bone_angle

WINDOW = 0.6             # seconds of history (§14.1: at most 0.6 s)
SUBSTEPS = 120           # integration steps per second
SAMPLE_FRAMES = 2        # sample the motion every 2 frames (every frame below 20 fps)


@dataclass(frozen=True)
class Chain:
    bone: str                # the bone the part hangs from
    freq: float = 2.6        # Hz: how fast it follows (stiffness = (2 pi freq)^2)
    zeta: float = 0.35       # damping ratio (< 1 overshoots and wobbles)
    gravity: float = 0.0     # share of the bone's tilt the part keeps hanging down
    accel: float = 0.0       # degrees per unit/s^2 of the pivot's sideways acceleration
    lift: float = 0.0        # degrees per unit/s of vertical speed (hair flick)
    max_angle: float = 12.0  # clamp, degrees

    @property
    def stiffness(self) -> float:
        return (2 * math.pi * self.freq) ** 2

    @property
    def damping(self) -> float:
        return 2 * self.zeta * 2 * math.pi * self.freq


DEFAULTS = {
    "hair_back": Chain("head", 2.4, 0.36, gravity=0.25, accel=0.0035, lift=0.010, max_angle=14.0),
    "hair_front": Chain("head", 3.0, 0.38, gravity=0.10, accel=0.0022, lift=0.008, max_angle=9.0),
    "accessory_cap": Chain("head", 3.8, 0.42, accel=0.0007, lift=0.003, max_angle=4.0),
    "l_hand": Chain("l_forearm", 3.0, 0.45, accel=0.0016, max_angle=24.0),
    "r_hand": Chain("r_forearm", 3.0, 0.45, accel=0.0016, max_angle=24.0),
}
# loose layers not listed above, by name prefix
PREFIX_DEFAULTS = {
    "clothing_": Chain("torso", 2.2, 0.34, gravity=0.30, accel=0.0040, lift=0.006, max_angle=12.0),
    "hair_": Chain("head", 2.8, 0.36, gravity=0.15, accel=0.0028, lift=0.008, max_angle=10.0),
    "accessory_": Chain("head", 3.4, 0.42, accel=0.0010, max_angle=5.0),
}
HANDS = ("l_hand", "r_hand")
_KEYS = {"bone", "freq", "zeta", "gravity", "accel", "lift", "max_angle"}


def _wrap(a: float) -> float:
    return (a + 180.0) % 360.0 - 180.0


def chains_for(package, view: str) -> dict[str, Chain]:
    """The springs of one view: every loose part it has, and both hands."""
    m = package.manifest
    parts = m["views"][view]["parts"]
    over = m.get("secondary", {}) or {}
    out = {}
    for name in list(parts) + list(HANDS):
        base = DEFAULTS.get(name)
        if base is None:
            base = next((c for p, c in PREFIX_DEFAULTS.items() if name.startswith(p)), None)
            if base is None:
                continue
            bone = parts[name].get("bone", base.bone) if name in parts else base.bone
            base = replace(base, bone=bone)
        cfg = over.get(name)
        if cfg:
            kw = {k: cfg[k] for k in _KEYS if k in cfg}
            if "stiffness" in cfg:
                kw["freq"] = math.sqrt(float(cfg["stiffness"])) / (2 * math.pi)
            freq = float(kw.get("freq", base.freq))
            if "damping" in cfg:
                kw["zeta"] = float(cfg["damping"]) / (2 * 2 * math.pi * freq)
            base = replace(base, **kw)
        out[name] = base
    return out


def sample_times(t: float, fps: int, window: float = WINDOW) -> tuple[list[float], float]:
    """Sample times t - window .. t, on the frame grid (so frames share samples)."""
    step = (SAMPLE_FRAMES if fps >= 20 else 1) / max(1, fps)
    n = max(2, int(round(window / step)))
    return [t - (n - k) * step for k in range(n + 1)], step


def follow(signal: list[float], step: float, freq: float, zeta: float,
           drive: list[float] | None = None) -> tuple[float, float]:
    """Damped spring y'' = w^2 (s - y) - 2 zeta w y' + drive, over evenly sampled s.

    Starts on the signal, moving with it (no lag at the start of the window), and
    integrates at SUBSTEPS per second with the signal interpolated between samples.
    Returns (y, y') at the last sample."""
    w = 2 * math.pi * freq
    sub = max(1, int(math.ceil(step * SUBSTEPS)))
    dt = step / sub
    y = signal[0]
    v = (signal[1] - signal[0]) / step
    for i in range(1, len(signal)):
        s0, s1 = signal[i - 1], signal[i]
        d0 = drive[i - 1] if drive else 0.0
        d1 = drive[i] if drive else 0.0
        for k in range(1, sub + 1):
            f = k / sub
            s = s0 + (s1 - s0) * f
            a = w * w * (s - y) - 2 * zeta * w * v + d0 + (d1 - d0) * f
            v += a * dt                       # semi-implicit Euler: stable for w dt < 2
            y += v * dt
    return y, v


def chain_angles(package, view: str, ctx, joints_at) -> dict[str, float]:
    """{part: degrees} each loose part trails its bone (rig convention).

    Empty without a motion history (ctx None or without pose_at)."""
    if ctx is None or getattr(ctx, "pose_at", None) is None:
        return {}
    chains = chains_for(package, view)
    if not chains:
        return {}
    times, step = sample_times(ctx.t, ctx.fps)
    try:
        hist = [joints_at(q) for q in times]
    except Exception:                         # a history the timeline cannot give
        return {}
    x_at = (ctx.extras or {}).get("x_at")
    stage = [float(x_at(q)) for q in times] if x_at else [0.0] * len(times)
    try:
        facing = 1.0 if ctx.pose_at(ctx.t).turn >= 0 else -1.0
    except Exception:
        facing = 1.0
    out = {}
    for part, ch in chains.items():
        pivot_joint = _pivot(ch.bone)
        base = bone_angle(hist[0], ch.bone)
        if base is None:
            continue
        rest = REST_ANGLE.get(ch.bone, 0.0)
        sig = []
        for h in hist:
            a = base + _wrap(bone_angle(h, ch.bone) - base)
            sig.append(a - ch.gravity * _wrap(a - rest))       # gravity: hangs nearer down
        drive = None
        if ch.accel or ch.lift:
            xs = [h[pivot_joint][0] + sx for h, sx in zip(hist, stage)]
            ys = [h[pivot_joint][1] for h in hist]
            w2 = (2 * math.pi * ch.freq) ** 2
            drive = []
            for i, a in enumerate(sig):
                lo, hi = max(0, i - 1), min(len(sig) - 1, i + 1)
                ax = (xs[hi] - 2 * xs[i] + xs[lo]) / (step * step) if 0 < i < len(sig) - 1 else 0.0
                vy = (ys[hi] - ys[lo]) / (step * (hi - lo))
                r = math.radians(a)
                # inertia: the pivot accelerating sideways leaves the part's far end
                # behind (a part pointing up tips the other way from one hanging down)
                inertia = -ax * math.cos(r) * ch.accel
                # rising (vy < 0) flicks the part back, away from the facing direction
                flick = -vy * facing * ch.lift
                drive.append(w2 * (inertia + flick))
        y, _ = follow(sig, step, ch.freq, ch.zeta, drive)
        lag = _wrap(y - bone_angle(hist[-1], ch.bone))
        out[part] = max(-ch.max_angle, min(ch.max_angle, lag))
    return out


def _pivot(bone: str) -> str:
    from animation.cartoon.interfaces import BONES
    return BONES[bone][0] if bone in BONES else "head"
