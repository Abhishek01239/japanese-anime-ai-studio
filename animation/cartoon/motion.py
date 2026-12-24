"""Cartoon acting on top of the existing rig (C2).

Two parts, both reusing `animation.rig2d` unchanged:

- `CartoonPerformer`: the stickman `Performer` (walk, run, sneak, tiptoe,
  jump, reach, grab, hold, point, wave, fall, recover, shock, laugh, ...) plus
  the actions it lacks: `sit`, `throw`, `raise` and `turn`. Each new action
  has anticipation, an eased main move with overshoot and a follow-through.
  Existing story timelines keep working: unknown actions still go to the base
  class.
- `overlap_angles`: follow-through and overlapping motion for the puppet's
  loose parts (hair, cap brim, hands). Each part is a damped spring driven by
  the angle of the bone it hangs from. The spring is simulated over the last
  `WINDOW` seconds of the pose history (`ctx.pose_at`), so the result depends
  only on (pose history, t): frames can render in any order (§14.1).
"""
from __future__ import annotations

import math

from animation import easing as E
from animation.rig2d.actions import Performer, ease, set_arm
from animation.rig2d.rig import Pose

NEW_ACTIONS = ("sit", "throw", "raise", "turn")


def _wrap(a: float) -> float:
    return (a + 180.0) % 360.0 - 180.0


# ----------------------------------------------------------------------------- actions
def sit(p: Pose, u: float, dur: float, fd: int, side: str, other: str) -> None:
    """Lower onto a seat at knee height: lean forward (anticipation), drop the hips,
    settle back with a small overshoot, then rest the hands on the knees."""
    k = E.ease_in_out_cubic(min(1.0, u / 0.7))
    settle = E.ease_out_back(min(1.0, max(0.0, (u - 0.45) / 0.45)))
    if abs(p.turn) < 0.5:                      # thighs read only from the side
        p.turn = 0.55 * fd
    p.r_leg = fd * 86 * k
    p.l_leg = -fd * 86 * k
    p.r_shin = p.l_shin = 86 * k
    p.lean = fd * (16 * math.sin(math.pi * min(1.0, u / 0.7)) - 4 * settle)
    p.head = -p.lean * 0.4
    set_arm(p, side, 8 + 26 * k, 6 + 6 * k, fd)          # hands come to rest on the knees
    set_arm(p, other, 8 + 20 * k, 6 + 10 * k, fd)
    p.squash = 1.0 - 0.04 * math.sin(math.pi * min(1.0, max(0.0, (u - 0.55) / 0.35)))


def throw(p: Pose, u: float, dur: float, fd: int, side: str, other: str) -> None:
    """Overarm throw: wind-up (anticipation), whip forward (fast, eased in), release,
    follow-through across the body, recover."""
    wind = E.ease_in_out_cubic(min(1.0, u / 0.4))                  # 0.0-0.4 s
    whip = E.ease_in_cubic(min(1.0, max(0.0, (u - 0.4) / 0.14)))   # 0.4-0.54 s
    thru = E.ease_out_cubic(min(1.0, max(0.0, (u - 0.54) / 0.3)))  # 0.54-0.84 s
    back = E.ease_in_out_cubic(min(1.0, max(0.0, (u - 1.0) / 0.5)))
    a = 8 - 70 * wind                     # behind the body
    a += (150 + 70 * wind) * whip         # over the top
    a -= 95 * thru                        # down and across
    a = a * (1 - back) + 8 * back
    fore = 60 * wind * (1 - whip) + 10 * whip
    set_arm(p, side, a, fore * (1 - back) + 6 * back, fd)
    set_arm(p, other, 8 + 40 * wind * (1 - thru), 30, fd)         # balancing arm
    p.lean = fd * (-12 * wind * (1 - whip) + 16 * whip * (1 - 0.5 * thru)) * (1 - back)
    p.head = -p.lean * 0.3
    p.r_leg, p.l_leg = (3 + fd * 10 * wind * (1 - back), 3 - fd * 10 * wind * (1 - back))
    p.squash = 1.0 - 0.05 * wind * (1 - whip) + 0.04 * whip * (1 - thru)
    setattr(p, f"{side}_hand", "fist" if u < 0.47 else "open")
    p.eye_x = 0.6 * fd


def raise_arm(p: Pose, u: float, dur: float, fd: int, side: str, other: str) -> None:
    """Hand up (asking, volunteering): a small dip, then the arm rises past the head
    with overshoot and settles; the body leans away from the arm."""
    dip = 6 * math.sin(math.pi * min(1.0, u / 0.18))
    k = E.ease_out_back(min(1.0, max(0.0, (u - 0.1) / 0.45)), 1.4)
    set_arm(p, side, 8 - dip + 160 * k, 6 + 10 * k, fd)
    p.lean = -(1 if side == "r" else -1) * 4 * k
    p.head = (1 if side == "r" else -1) * 4 * k
    setattr(p, f"{side}_hand", "open")
    p.emotion = "happy" if p.emotion == "neutral" else p.emotion


def turn(p: Pose, u: float, dur: float, fd: int, side: str, other: str) -> None:
    """Turning on the spot: the head and eyes lead, the body follows (the turn itself
    is the facing blend between beats)."""
    lead = 1 - E.ease_out_cubic(min(1.0, u / 0.5))
    p.eye_x = 0.8 * fd * lead
    p.look += 0.15 * fd * lead


CROUCHING = ("reach", "grab", "take")


def side_squat(p: Pose) -> None:
    """The stick rig's crouch spreads the thighs (fine from the front). Seen from the
    side that sends one thigh backwards into a lunge; a turned body squats with both
    knees forward instead (same depth, the hips still drop with the feet planted)."""
    if p.l_foot is not None or abs(p.turn) < 0.3:
        return
    k = max(0.0, min(1.0, max(p.l_shin, p.r_shin) / 130.0))
    if k <= 0.0:
        return
    fd = 1 if p.turn > 0 else -1
    p.r_leg = fd * (96 * k + 4)
    p.l_leg = -fd * (84 * k + 2)
    p.r_shin = 118 * k
    p.l_shin = 104 * k
    p.lean += fd * 14 * k                     # deeper squat: reach the floor


_NEW = {"sit": sit, "throw": throw, "raise": raise_arm, "turn": turn}


class CartoonPerformer(Performer):
    """`Performer` with sit, throw, raise and turn; every other action unchanged."""

    def action_pose(self, action: str, t: float, beat) -> Pose:
        fn = _NEW.get(action)
        if fn is None:
            p = super().action_pose(action, t, beat)
            if action in CROUCHING:
                side_squat(p)
            return p
        p = super().action_pose("idle", t, beat)
        fd = 1 if beat.facing >= 0 else -1
        side = beat.side or ("l" if beat.facing > 0.05 else "r")
        other = "l" if side == "r" else "r"
        fn(p, t - beat.start, max(0.1, beat.end - beat.start), fd, side, other)
        return p


# ----------------------------------------------------------------------------- overlap
WINDOW = 0.45            # seconds of history the springs see
# part -> (driving bone angle, response, frequency Hz, damping ratio, clamp degrees)
LOOSE = {
    "hair_back": ("head", 0.9, 2.6, 0.32, 14.0),
    "hair_front": ("head", 0.55, 3.2, 0.35, 9.0),
    "accessory_cap": ("head", 0.25, 3.6, 0.4, 5.0),
    "l_hand": ("l_forearm", 0.55, 3.0, 0.45, 28.0),
    "r_hand": ("r_forearm", 0.55, 3.0, 0.45, 28.0),
}


def _angles(fig, pose) -> dict:
    from animation.cartoon.interfaces import bone_angle
    j = fig.solve(pose)
    out = {b: bone_angle(j, b) for b in {v[0] for v in LOOSE.values()}}
    out["lift"] = pose.lift
    return out


def overlap_angles(fig, ctx) -> dict[str, float]:
    """{part: degrees added to its rotation}: how far each loose part trails its bone.

    A damped spring follows the bone's angle over the last WINDOW seconds; the
    lag (spring minus bone) is the overlap. Vertical motion (jumps) also flicks
    the hair. Empty with no context."""
    if ctx is None or getattr(ctx, "pose_at", None) is None:
        return {}
    fps = max(1, int(ctx.fps))
    n = max(2, int(round(WINDOW * fps)))
    dt = 1.0 / fps
    try:
        hist = [_angles(fig, ctx.pose_at(ctx.t - (n - k) * dt)) for k in range(n + 1)]
    except Exception:                          # a history the timeline cannot give
        return {}
    out = {}
    for part, (bone, resp, freq, zeta, clamp) in LOOSE.items():
        w = 2 * math.pi * freq
        base = hist[0][bone]
        sig = [base + _wrap(h[bone] - base) for h in hist]
        y, v = sig[0], 0.0
        for s in sig[1:]:
            a = w * w * (s - y) - 2 * zeta * w * v
            v += a * dt
            y += v * dt
        lag = (y - sig[-1]) * resp
        if part.startswith("hair"):            # hair flicks up while rising, down while falling
            vy = (hist[-1]["lift"] - hist[-2]["lift"]) * fps
            lag += max(-6.0, min(6.0, -vy * 0.012))
        out[part] = max(-clamp, min(clamp, lag))
    fig.solve(ctx.pose_at(ctx.t))              # leave fig.joints on the current pose
    return out
