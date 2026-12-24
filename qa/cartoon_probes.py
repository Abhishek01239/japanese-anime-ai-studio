"""Independent QA probes for the cartoon puppet engine (C7).

The stickman probes (`qa/probes.py`) sample a built `Short`. The cartoon style
is not wired into the director yet (C6), so these probes sample a `Clip`: one
cartoon figure, its pose over time and its stage position, exactly as a
renderer would draw it. Each probe returns a `qa.probes.Result` (name, ok,
severity if it fails, value, limit, detail). Probes only measure.

The limits are QA's, chosen from what a viewer notices at 1080x1920:

| # | probe | limit |
|---|---|---|
| 1 | parts attached: every part's pivot on its joint, all views, flipped or not | 1 unit |
| 2 | joint gaps: rendered alpha at elbows, knees, shoulders, hips, wrists, neck | coverage >= 0.9 |
| 3 | view changes: no view flips back within 0.3 s (flicker) | 0 |
| 4 | far arm never in front of the torso in turned views (z order) | 0 |
| 5 | lip-sync: MBP within 1 frame of every M/B/P; no mouth held < 2 frames | 0 misses |
| 6 | face alive while speaking: the mouth changes within every 0.5 s | 0 |
| 7 | determinism: the same frame rendered twice (any order) is identical | 0 px |
| 8 | frame budget at 1080x1920, one core | <= 150 ms |
| 9 | picture blips: a frame that jumps and snaps back | 0 |
| 10 | foot sliding: a planted foot drifts on the ground | <= 6 px at 1080x1920 |
| 11 | in frame: the figure inside the 1080x1920 frame (sides 4 %) | 100 % |
| 12 | smears: at most 3 frames in a row, under 10 % of frames | - |
| 13 | held prop on the grip | <= 1 px |
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from typing import Callable

import numpy as np
import skia

from qa.probes import Result

JOINTS = ("l_elbow", "r_elbow", "l_knee", "r_knee", "l_shoulder", "r_shoulder", "l_hip", "r_hip",
          "l_wrist", "r_wrist", "neck_base")


@dataclass
class Clip:
    """One cartoon figure over time, in rig units (root at (x(t), 0), y down)."""
    name: str
    figure: object
    pose_at: Callable
    x_at: Callable
    duration: float
    fps: int = 30
    ctx_at: Callable | None = None          # t -> DrawContext (None: no motion history)
    scale: float = 1.0                      # screen px per rig unit in the review render
    extras: dict = field(default_factory=dict)

    @property
    def n(self) -> int:
        return int(round(self.duration * self.fps))

    def times(self, step: int = 1):
        return [i / self.fps for i in range(0, self.n, step)]

    def ctx(self, t):
        return self.ctx_at(t) if self.ctx_at else None


def figure_image(clip: Clip, t: float, scale: float = 1.0, size=(1100, 1300), origin=(550, 760)):
    """The figure alone on a transparent canvas: (RGBA array, origin in px, scale)."""
    surf = skia.Surface(*size)
    c = surf.getCanvas()
    c.clear(skia.Color(0, 0, 0, 0))
    c.translate(*origin)
    c.scale(scale, scale)
    clip.figure.draw(c, clip.pose_at(t), clip.ctx(t))
    return surf.makeImageSnapshot().toarray(), origin, scale


# ----------------------------------------------------------------------------- 1
def parts_attached(figure, poses, tol: float = 1.0) -> Result:
    from animation.cartoon.interfaces import BONES
    worst, bad = 0.0, []
    for k, pose in enumerate(poses):
        j = figure.solve(pose)
        for view, v in figure.package.manifest["views"].items():
            for flip in (False, True):
                for name, e in v["parts"].items():
                    m = figure.part_matrix(j, e["bone"], e, flip, extra=5.0)
                    d = math.dist(m.mapXY(*e["pivot"]), j[BONES[e["bone"]][0]])
                    worst = max(worst, d)
                    if d > tol:
                        bad.append(f"pose {k} {view} {name}: {d:.2f}")
    return Result("parts_attached", not bad, "CRITICAL", round(worst, 3), tol, bad)


# ----------------------------------------------------------------------------- 2
def joint_gaps(clip: Clip, times, min_cover: float = 0.9, radius: float = 5.0) -> Result:
    """Alpha coverage of a small disk at each joint: a hole there is a visible gap."""
    worst, bad = 1.0, []
    offs = [(dx, dy) for dx in (-radius, 0, radius) for dy in (-radius, 0, radius)]
    for t in times:
        img, (ox, oy), s = figure_image(clip, t)
        j = clip.figure.solve(clip.pose_at(t))
        for name in JOINTS:
            x, y = j[name]
            vals = []
            for dx, dy in offs:
                px, py = int(round(ox + (x + dx) * s)), int(round(oy + (y + dy) * s))
                if 0 <= px < img.shape[1] and 0 <= py < img.shape[0]:
                    vals.append(img[py, px, 3] / 255.0)
            cover = float(np.mean(vals)) if vals else 0.0
            worst = min(worst, cover)
            if cover < min_cover:
                bad.append(f"{t:.2f}s {name}: alpha {cover:.2f}")
    return Result("joint_gaps", not bad, "HIGH", round(worst, 3), min_cover, bad)


# ----------------------------------------------------------------------------- 3
def view_changes(clip: Clip, revert_s: float = 0.3) -> Result:
    views = []
    for t in clip.times():
        views.append(clip.figure.view_for(clip.pose_at(t), clip.ctx(t)))
    changes = [i for i in range(1, len(views)) if views[i] != views[i - 1]]
    bad = []
    for a, b in zip(changes, changes[1:]):
        if (b - a) / clip.fps < revert_s and views[b] == views[a - 1]:
            bad.append(f"{a / clip.fps:.2f}s {views[a - 1][0]} -> {views[a][0]} -> back at {b / clip.fps:.2f}s")
    return Result("view_flicker", not bad, "HIGH", len(changes), f"no revert within {revert_s}s", bad)


# ----------------------------------------------------------------------------- 4
def far_arm_behind(package) -> Result:
    bad = []
    for view, v in package.manifest["views"].items():
        if view == "front":
            continue
        torso = v["parts"]["torso"]["z"]
        for part in ("r_upper_arm", "r_forearm"):
            if v["parts"][part]["z"] >= torso:
                bad.append(f"{view}: {part} z {v['parts'][part]['z']} >= torso {torso}")
        hz = v.get("hand_z", {}).get("r", v["parts"]["r_forearm"]["z"] + 1)
        if hz >= torso:
            bad.append(f"{view}: far hand z {hz} >= torso {torso}")
    return Result("far_arm_behind", not bad, "HIGH", len(bad), 0, bad)


# ----------------------------------------------------------------------------- 5, 6
def mouths(clip: Clip, times=None):
    from animation.cartoon.face import face_state
    out = []
    for t in times or clip.times():
        out.append(face_state(clip.pose_at(t), clip.ctx(t)).mouth)
    return out


def lip_sync(clip: Clip, tracks, min_hold: int = 2) -> list[Result]:
    from animation.cartoon import lipsync as L
    fps = clip.fps
    ms = mouths(clip)
    misses, plosives = [], 0
    for tr in tracks:
        for p in tr.timings:
            if L.viseme_of(p.phoneme) != "MBP":
                continue
            plosives += 1
            f0 = int(math.floor((tr.start + p.start) * fps))
            f1 = int(math.ceil((tr.start + p.end) * fps))
            window = ms[max(0, f0 - 1):min(len(ms), max(f1, f0 + 1) + 2)]
            if "MBP" not in window:
                misses.append(f"{tr.start + p.start:.2f}s /{p.phoneme}/ mouths {window}")
    short = []
    speaking = [any(tr.start <= i / fps < tr.end for tr in tracks) for i in range(len(ms))]
    i = 0
    while i < len(ms):
        k = i
        while k + 1 < len(ms) and ms[k + 1] == ms[i]:
            k += 1
        if speaking[i] and k - i + 1 < min_hold and 0 < i and k < len(ms) - 1 and speaking[k]:
            short.append(f"{i / fps:.2f}s {ms[i]} held {k - i + 1} frame")
        i = k + 1
    return [Result("lipsync_mbp", not misses, "HIGH", f"{plosives - len(misses)}/{plosives}", "all", misses),
            Result("lipsync_min_hold", not short, "MEDIUM", len(short), f">= {min_hold} frames", short)]


def face_alive(clip: Clip, tracks, window_s: float = 0.5) -> Result:
    fps = clip.fps
    ms = mouths(clip)
    w = int(window_s * fps)
    bad = []
    for tr in tracks:
        a, b = int(tr.start * fps), int(tr.end * fps)
        for i in range(a, max(a + 1, b - w)):
            if len(set(ms[i:i + w])) == 1:
                bad.append(f"{i / fps:.2f}s mouth '{ms[i]}' frozen {window_s}s while speaking")
                break
    return Result("face_alive", not bad, "HIGH", len(bad), 0, bad)


# ----------------------------------------------------------------------------- 7, 8
def determinism(render: Callable[[float], np.ndarray], times) -> Result:
    """render(t) -> pixels. Frames rendered forwards, then backwards, must match."""
    first = {t: render(t) for t in times}
    bad = []
    for t in reversed(times):
        d = int(np.abs(render(t).astype(np.int16) - first[t].astype(np.int16)).max())
        if d:
            bad.append(f"{t:.2f}s differs by up to {d}")
    return Result("determinism", not bad, "CRITICAL", len(bad), 0, bad)


def frame_budget(render: Callable[[float], object], times, limit_ms: float = 150.0) -> Result:
    t0 = time.perf_counter()
    for t in times:
        render(t)
    ms = (time.perf_counter() - t0) / max(1, len(times)) * 1000
    return Result("frame_budget", ms <= limit_ms, "MEDIUM", round(ms, 1), limit_ms, [])


# ----------------------------------------------------------------------------- 9
def picture_blips(frames: list[np.ndarray], ratio: float = 3.0, min_diff: float = 2.0) -> Result:
    """A frame that differs from both neighbours far more than they differ from
    each other: a one-frame pop (a part, a view or a colour flickering)."""
    small = [f[::8, ::8, :3].astype(np.float32) for f in frames]
    bad = []
    for k in range(1, len(small) - 1):
        a = np.abs(small[k] - small[k - 1]).mean()
        b = np.abs(small[k + 1] - small[k]).mean()
        c = np.abs(small[k + 1] - small[k - 1]).mean()
        if min(a, b) > min_diff and min(a, b) > ratio * max(c, 0.25):
            bad.append(f"frame {k}: {a:.1f}/{b:.1f} vs {c:.1f} across")
    return Result("picture_blips", not bad, "HIGH", len(bad), 0, bad)


# ----------------------------------------------------------------------------- 10
def foot_sliding(clip: Clip, px_per_unit: float, limit_px: float = 6.0, floor_tol: float = 4.0) -> Result:
    """While a foot is planted (at the floor, for 3+ frames) its world x must not drift."""
    worst, bad = 0.0, []
    for side in ("l", "r"):
        xs, ys = [], []
        for t in clip.times():
            j = clip.figure.solve(clip.pose_at(t))
            ax, ay = j[f"{side}_ankle"]
            xs.append(clip.x_at(t) + ax)
            ys.append(ay)
        floor = max(ys)
        run = []
        for i, (x, y) in enumerate(zip(xs + [None], ys + [-1e9])):
            if y >= floor - floor_tol:
                run.append(i)
                continue
            if len(run) >= 3:                 # a plant just ended (or the clip did)
                d = (max(xs[k] for k in run) - min(xs[k] for k in run)) * px_per_unit
                worst = max(worst, d)
                if d > limit_px:
                    bad.append(f"{side} foot {run[0] / clip.fps:.2f}-{run[-1] / clip.fps:.2f}s slides {d:.1f}px")
            run = []
    return Result("foot_sliding", not bad, "MEDIUM", round(worst, 1), limit_px, bad)


# ----------------------------------------------------------------------------- 11
def in_frame(boxes: list[tuple[float, float, float, float]], W: int, H: int, side: float = 0.04) -> Result:
    """boxes: the figure's drawn bounds per frame, in screen px."""
    bad = []
    for i, (l, t, r, b) in enumerate(boxes):
        if l < W * side or r > W * (1 - side) or t < 0 or b > H:
            bad.append(f"frame {i}: bounds {l:.0f},{t:.0f}-{r:.0f},{b:.0f}")
    share = 1 - len(bad) / max(1, len(boxes))
    return Result("in_frame", not bad, "MEDIUM", round(share, 3), 1.0, bad)


def alpha_bounds(img: np.ndarray) -> tuple[float, float, float, float] | None:
    ys, xs = np.nonzero(img[:, :, 3] > 16)
    if len(xs) == 0:
        return None
    return float(xs.min()), float(ys.min()), float(xs.max()), float(ys.max())


# ----------------------------------------------------------------------------- 12, 13
def smear_limits(clip: Clip, max_run: int = 3, max_share: float = 0.1) -> Result:
    hits = []
    for i, t in enumerate(clip.times()):
        _, sm = clip.figure.motion_state(clip.pose_at(t), clip.ctx(t))
        hits.append(bool(sm))
    run = best = 0
    for h in hits:
        run = run + 1 if h else 0
        best = max(best, run)
    share = sum(hits) / max(1, len(hits))
    ok = best <= max_run and share <= max_share
    frames = [i for i, h in enumerate(hits) if h]
    return Result("smear_limits", ok, "MEDIUM", {"frames": len(frames), "longest_run": best,
                                                  "share": round(share, 3)},
                  {"run": max_run, "share": max_share}, [f"frames {frames}"])


def held_prop(track, hand, times, px_per_unit: float, limit_px: float = 1.0) -> Result:
    worst, bad = 0.0, []
    for t in times:
        st = track.state(t)
        if not st.held or any(j.t <= t < j.t + j.dur for j in track._jiggles):
            continue
        hx, hy, _ = hand(st.who, st.side, t)
        d = math.dist((st.x, st.y), (hx, hy)) * px_per_unit
        if t > track.events[0].t + 0.2:
            worst = max(worst, d)
            if d > limit_px:
                bad.append(f"{t:.2f}s {d:.1f}px")
    return Result("held_prop", not bad, "HIGH", round(worst, 2), limit_px, bad)
