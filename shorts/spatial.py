"""Spatial layout audit: checks a built Short frame by frame.

What it measures (all in world pixels of the logical 1080x1920 frame):

* separation: the closest two on-screen characters (body centres)
* ground: how far the lowest foot is from the floor when standing
  (jumps, falls, crouches and lifts are allowed to leave it)
* furniture: whether a standing character's body overlaps a piece of
  furniture (a person inside the table)
* frame edges: whether the focus character's face is inside the frame with
  a margin, and in wide shots whether every on-screen body is

`audit(short)` returns a `LayoutReport`; `report.problems()` lists what is
wrong, so tests and the workflow scene check can use the same rules.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from animation.rig2d.actions import MOVING
from shorts.props import FURNITURE

INTERACT = {"reach", "grab"}       # may lean in over a table's edge
AIRBORNE = {"jump", "fall", "recover", "dance", "celebrate", "shock", "cheer", "run"}


@dataclass
class LayoutReport:
    frames: int = 0
    min_separation: float = 1e9
    worst_ground: float = 0.0
    furniture_overlaps: list = field(default_factory=list)      # (t, who, prop, overlap px)
    face_cut: list = field(default_factory=list)                # (t, who)
    body_cut: list = field(default_factory=list)                # (t, who) wide shots only
    min_gap: float = 0.0
    tolerance: dict = field(default_factory=dict)

    def problems(self) -> list[str]:
        out = []
        if self.min_separation < self.min_gap * 0.5:
            out.append(f"characters overlap: {self.min_separation:.0f}px apart "
                       f"(rule {self.min_gap:.0f}px)")
        if self.worst_ground > self.tolerance.get("ground", 24):
            out.append(f"feet leave the floor by {self.worst_ground:.0f}px while standing")
        if len(self.furniture_overlaps) > self.frames * 0.02:
            t, who, pid, d = max(self.furniture_overlaps, key=lambda o: o[3])
            out.append(f"{who} stands inside '{pid}' ({d:.0f}px) e.g. at {t:.2f}s "
                       f"({len(self.furniture_overlaps)} frames)")
        if len(self.face_cut) > self.frames * 0.02:
            t, who = self.face_cut[0]
            out.append(f"{who}'s face is cut by the frame edge, e.g. at {t:.2f}s "
                       f"({len(self.face_cut)} frames)")
        if len(self.body_cut) > self.frames * 0.03:
            t, who = self.body_cut[0]
            out.append(f"{who} is cut off in a wide shot, e.g. at {t:.2f}s ({len(self.body_cut)} frames)")
        return out

    def summary(self) -> dict:
        return {"frames": self.frames, "min_separation_px": round(self.min_separation, 1),
                "worst_ground_px": round(self.worst_ground, 1),
                "furniture_overlap_frames": len(self.furniture_overlaps),
                "face_cut_frames": len(self.face_cut), "body_cut_frames": len(self.body_cut)}


def furniture_spans(short, t: float) -> list[tuple[str, float, float]]:
    """(id, left, right) of every piece of furniture standing on the floor at time t."""
    out = []
    for p in short.world:
        if p.kind not in FURNITURE or p.parent:
            continue
        st = short.world.state(p.id, t)
        if not st.visible or abs(st.y - short.ground) > 4:
            continue
        w = p.size[0]
        out.append((p.id, st.x - w / 2, st.x + w / 2))
    return out


def audit(short, fps: int = 10, margin: float = 0.03) -> LayoutReport:
    st = short.stage
    rep = LayoutReport(min_gap=st.min_gap, tolerance={"ground": 24})
    n = int(short.duration * fps)
    W, H = st.frame_w, st.frame_h
    for i in range(n):
        t = i / fps
        rep.frames += 1
        poses = short.poses(t)
        on = {nm: x for nm, (_, x) in poses.items() if not st.is_offscreen(x)}
        xs = sorted(on.values())
        for a, b in zip(xs, xs[1:]):
            rep.min_separation = min(rep.min_separation, b - a)
        spans = furniture_spans(short, t)
        cx, cy, zoom, shx, shy = short.camera.at(t)
        si = max(0, max((k for k, s in enumerate(short.tl.shots) if s.start <= t), default=0))
        shot = short.tl.shots[si]
        glide = short.camera.transition_dur(si)
        for nm, x in on.items():
            perf = short.performers[nm]
            b = perf.beats[perf.beat_at(t)]
            pose = poses[nm][0]
            j = short.chars[nm].solve(pose)
            feet = max(short.to_world(nm, x, t, j[k])[1] for k in ("l_ankle", "r_ankle"))
            if b.action not in AIRBORNE and pose.lift < 1 and b.action not in MOVING:
                rep.worst_ground = max(rep.worst_ground, abs(feet - short.ground) - 18)
            k = perf.beat_at(t)
            prev = perf.beats[k - 1] if k > 0 else None
            leaning_in = b.action in INTERACT or (prev is not None and prev.action in INTERACT
                                                  and b.end - b.start < 0.9)
            if b.action not in MOVING and b.action not in ("fall", "recover") and not leaning_in:
                half = st.body_w / 2 * 0.6
                for pid, lo, hi in spans:
                    d = min(x + half, hi) - max(x - half, lo)
                    if d > 0:
                        rep.furniture_overlaps.append((t, nm, pid, d))
            # frame edges, in screen pixels
            hx, hy, r, _ = short.anchor(nm, t, "head")
            sx, sy = (hx - cx) * zoom + W / 2, (hy - cy) * zoom + H / 2
            rr = r * zoom
            m = margin * W
            settling = t - shot.start < glide                  # the camera is still moving in
            if nm == shot.focus and not settling and (sx - rr < -m or sx + rr > W + m or sy - rr < -m or sy + rr > H + m):
                rep.face_cut.append((t, nm))
            if shot.kind in ("wide", "establish") and not settling and b.action not in MOVING:
                bx0 = (x - st.body_half - cx) * zoom + W / 2      # torso and legs
                bx1 = (x + st.body_half - cx) * zoom + W / 2
                if bx0 < -m or bx1 > W + m:
                    rep.body_cut.append((t, nm))
    if rep.min_separation == 1e9:
        rep.min_separation = 0.0 if len(short.names) > 1 else st.frame_w
    return rep
