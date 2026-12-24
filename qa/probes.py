"""Independent QA probes over a built Short (Agent 7).

Each probe samples the real engine through its public hooks (Short.poses,
chars[...].solve, to_world, hand, world.state, camera.at, build_graph, tl)
and returns {"name", "ok", "severity", "value", "limit", "detail"}. Probes
measure; they never change engine state. The limits are QA's own, chosen from
what a viewer would notice at 1080x1920, not copied from the engine's checks.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

BONES = {"thigh": ("hip", "knee"), "shin": ("knee", "ankle"),
         "upper arm": ("shoulder", "elbow"), "forearm": ("elbow", "wrist")}
LIMB_KEYS = ("l_wrist", "r_wrist", "l_ankle", "r_ankle", "head", "l_elbow", "r_elbow", "l_knee", "r_knee")
AIRBORNE = {"jump", "fall", "celebrate", "recover", "sit", "sleep", "lie"}
CLOSE_SHOTS = {"close", "punch", "reaction", "closeup", "extreme_close"}
ACTS = ["hook", "escalation", "subplot", "climax", "outro"]


@dataclass
class Result:
    name: str
    ok: bool
    severity: str            # severity if it fails: CRITICAL, HIGH, MEDIUM, LOW
    value: object = None
    limit: object = None
    detail: list = field(default_factory=list)

    def as_dict(self):
        return {"name": self.name, "ok": self.ok, "severity": self.severity, "value": self.value,
                "limit": self.limit, "detail": self.detail[:8]}


class Sampler:
    """Joint/prop/camera samples of a Short at `fps`, computed once and shared by probes."""

    def __init__(self, short, fps: int = 30):
        self.s, self.fps = short, fps
        self.n = int(short.duration * fps)
        self.times = [i / fps for i in range(self.n)]
        self.names = list(short.performers)
        self.local, self.world, self.poses, self.xs = {}, {}, {}, {}
        for nm in self.names:
            self.local[nm], self.world[nm], self.poses[nm], self.xs[nm] = [], [], [], []
        for t in self.times:
            ps = short.poses(t)
            for nm, (pose, x) in ps.items():
                j = short.chars[nm].solve(pose)
                self.local[nm].append(j)
                self.world[nm].append({k: short.to_world(nm, x, t, j[k]) for k in LIMB_KEYS + ("pelvis",)})
                self.poses[nm].append(pose)
                self.xs[nm].append(x)
        self.cam = [short.camera.at(t) for t in self.times]

    def action(self, nm: str, t: float) -> str:
        p = self.s.performers[nm]
        i = p.beat_at(t)                       # an index into p.beats
        return p.beats[i].action if i is not None and 0 <= i < len(p.beats) else ""


# --------------------------------------------------------------------------- animation
def bone_lengths(sp: Sampler, tol: float = 0.01) -> Result:
    """Limbs never stretch or detach: every bone keeps its length (local rig units)."""
    worst, det = 0.0, []
    for nm in sp.names:
        for bone, (a, b) in BONES.items():
            for side in "lr":
                ls = [math.dist(j[f"{side}_{a}"], j[f"{side}_{b}"]) for j in sp.local[nm]]
                ref = sorted(ls)[len(ls) // 2]
                dev = max(abs(x - ref) for x in ls) / ref
                if dev > worst:
                    worst = dev
                if dev > tol:
                    det.append(f"{nm} {side} {bone}: length varies {dev:.1%}")
    return Result("bone lengths constant", not det, "HIGH", round(worst, 4), tol, det)


def joint_steps(sp: Sampler, min_px: float = 90.0, spike: float = 2.5) -> Result:
    """No joint pops: a one-frame jump (world px at 30 fps) that is both large and much larger
    than the steps right before and after it. Fast motion (a shock jolt, a run) moves joints
    far on several frames in a row and is not a pop."""
    det, fastest = [], (0.0, 0.0, "")
    for nm in sp.names:
        w = sp.world[nm]
        steps = [0.0] + [max(math.dist(w[i][k], w[i - 1][k]) for k in LIMB_KEYS) for i in range(1, len(w))]
        st = sp.s.stage if hasattr(sp.s, "stage") else None
        for i in range(1, len(steps)):
            d = steps[i]
            if st is not None and st.is_offscreen(sp.xs[nm][i]):
                continue                      # off stage: nobody sees it
            if d > fastest[0]:
                fastest = (d, sp.times[i], nm)
            around = [steps[j] for j in (i - 2, i - 1, i + 1, i + 2) if 0 < j < len(steps)]
            if d > min_px and d > spike * max(around or [0.0]):
                det.append(f"{nm}: {d:.0f}px pop at {sp.times[i]:.2f}s "
                           f"({sp.action(nm, sp.times[i - 1])} -> {sp.action(nm, sp.times[i])})")
    return Result("no joint pops", not det, "MEDIUM", len(det), f"> {min_px}px and > {spike}x neighbours",
                  det or [f"fastest joint {fastest[0]:.0f}px/frame ({fastest[2]} at {fastest[1]:.2f}s), no pops"])


def frozen(sp: Sampler, max_still_s: float = 1.0, eps: float = 0.05) -> Result:
    """Nobody freezes: some joint, the breath, a blink or the mouth changes at least once a second."""
    worst, det = (0, 0.0, ""), []
    for nm in sp.names:
        run = 0
        for i in range(1, sp.n):
            a, b = sp.world[nm][i], sp.world[nm][i - 1]
            pa, pb = sp.poses[nm][i], sp.poses[nm][i - 1]
            moved = (max(math.dist(a[k], b[k]) for k in LIMB_KEYS) > eps
                     or abs(pa.breath - pb.breath) > 1e-4 or pa.blink != pb.blink or pa.mouth != pb.mouth)
            run = 0 if moved else run + 1
            if run > worst[0]:
                worst = (run, sp.times[i], nm)
        if worst[2] == nm and worst[0] / sp.fps > max_still_s:
            det.append(f"{nm} still for {worst[0] / sp.fps:.2f}s ending {worst[1]:.2f}s")
    return Result("no frozen characters", not det, "HIGH", round(worst[0] / sp.fps, 2), max_still_s, det)


def foot_sliding(sp: Sampler, limit_px: float = 6.0) -> Result:
    """A planted foot stays put: world x drift of the ankle while its foot height is 0."""
    worst, det = (0.0, 0.0, ""), []
    for nm in sp.names:
        for side in "lr":
            run_x, start_t = None, 0.0
            for i, pose in enumerate(sp.poses[nm]):
                ft = getattr(pose, f"{side}_foot", None)
                planted = ft is not None and abs(ft[1]) < 1e-6 and getattr(pose, "feet_w", 1.0) >= 0.999 \
                    and sp.action(nm, sp.times[i]) in (
                    "walk", "run", "sneak", "tiptoe")
                x = sp.world[nm][i][f"{side}_ankle"][0]
                if planted:
                    if run_x is None:
                        run_x, start_t = x, sp.times[i]
                    d = abs(x - run_x)
                    if d > worst[0]:
                        worst = (d, sp.times[i], f"{nm} {side}")
                else:
                    run_x = None
            if worst[2] == f"{nm} {side}" and worst[0] > limit_px:
                det.append(f"{nm} {side} foot slides {worst[0]:.1f}px while planted (at {worst[1]:.2f}s)")
    return Result("planted feet do not slide", not det, "MEDIUM", round(worst[0], 2), limit_px, det)


def feet_on_floor(sp: Sampler, limit_px: float = 30.0, min_s: float = 0.5) -> Result:
    """Grounded actions keep a foot on the floor (lowest ankle within limit of the floor line)."""
    s, det, worst = sp.s, [], 0.0
    for nm in sp.names:
        floor = s.ground - 12 * s.scale[nm]
        run = 0
        for i in range(sp.n):
            act = sp.action(nm, sp.times[i])
            lowest = max(sp.world[nm][i]["l_ankle"][1], sp.world[nm][i]["r_ankle"][1])
            gap = floor - lowest
            if act in AIRBORNE or gap <= limit_px:
                run = 0
                continue
            run += 1
            worst = max(worst, gap)
            if run == int(min_s * sp.fps):
                det.append(f"{nm} floats {gap:.0f}px above the floor at {sp.times[i]:.2f}s ({act})")
    return Result("feet on the floor", not det, "MEDIUM", round(worst, 1), limit_px, det)


def blinking(sp: Sampler, max_gap_s: float = 7.0) -> Result:
    """Everyone blinks, eyes close fully, and never goes more than max_gap_s without a blink."""
    det, vals = [], {}
    for nm in sp.names:
        bl = [p.blink for p in sp.poses[nm]]
        closes = [sp.times[i] for i in range(1, sp.n) if bl[i] >= 0.99 and bl[i - 1] < 0.99]
        gaps = [b - a for a, b in zip([0.0] + closes, closes + [sp.times[-1]])]
        vals[nm] = {"blinks": len(closes), "max_gap_s": round(max(gaps), 2), "fully_closed": max(bl) >= 0.99}
        if not closes:
            det.append(f"{nm} never closes the eyes fully (max blink {max(bl):.2f})")
        elif max(gaps) > max_gap_s:
            det.append(f"{nm} goes {max(gaps):.1f}s without blinking")
    return Result("blinking", not det, "MEDIUM", vals, max_gap_s, det)


def breathing(sp: Sampler) -> Result:
    """Idle breathing is visible and periodic (2-6 s per breath)."""
    det, vals = [], {}
    for nm in sp.names:
        br = [p.breath for p in sp.poses[nm]]
        mean = sum(br) / len(br)
        cross = sum(1 for a, b in zip(br, br[1:]) if (a - mean) * (b - mean) < 0)
        period = 2 * sp.n / sp.fps / max(1, cross)
        vals[nm] = {"range": round(max(br) - min(br), 4), "period_s": round(period, 2)}
        if max(br) - min(br) < 1e-3:
            det.append(f"{nm} does not breathe")
        elif not 1.5 <= period <= 8.0:
            det.append(f"{nm} breathes every {period:.1f}s")
    return Result("idle breathing", not det, "LOW", vals, "1.5-8 s", det)


# --------------------------------------------------------------------------- scene
def z_order(short, times) -> Result:
    """Scene graph layers are drawn in non-decreasing order on every sampled frame."""
    det = []
    for t in times:
        g, _ = short.build_graph(t)
        layers = [n.layer for n in g.ordered()]
        if any(b < a for a, b in zip(layers, layers[1:])):
            det.append(f"layers out of order at {t:.2f}s")
    return Result("z-index order", not det, "HIGH", len(times), "monotonic", det)


def held_props(sp: Sampler, limit_px: float = 3.0) -> Result:
    """A held prop sits in its owner's hand (attachment), every frame."""
    s, worst, det, n = sp.s, 0.0, [], 0
    for t in sp.times:
        for p in s.world:
            st = s.world.state(p.id, t, s.hand)
            if not (st.visible and st.held and st.owner):
                continue
            att = max((e for e in p.events if e.kind == "attach" and e.t <= t), key=lambda e: e.t, default=None)
            if att is not None and t - att.t < max(0.15, att.dur) + 1e-6:
                continue                      # settling into the fist (props.state eases it in)
            hx, hy, _ = s.hand(st.owner, st.side, t)
            d = math.dist((hx, hy), (st.x, st.y))
            n += 1
            worst = max(worst, d)
            if d > limit_px and len(det) < 8:
                det.append(f"{p.id} is {d:.0f}px from {st.owner}'s hand at {t:.2f}s")
    return Result("held props stay in hand", not det, "HIGH", round(worst, 2), limit_px,
                  det or [f"{n} held-prop samples"])


def prop_continuity(sp: Sampler, limit_px: float = 90.0) -> Result:
    """Props move continuously (no teleports outside throws) and vanish only when eaten."""
    s, det, worst = sp.s, [], (0.0, "", 0.0)
    for p in s.world:
        flights = [(e.t - 0.04, e.t + e.dur + 0.04) for e in p.events if e.kind == "detach"]
        prev, prev_st = None, None
        for t in sp.times:
            st = s.world.state(p.id, t, s.hand)
            if st.visible and st.held:       # moves with the hand: held_props checks it
                prev, prev_st = None, st
                continue
            if not st.visible:
                gone_ok = any(e.kind in ("consume", "bite") and abs(e.t - t) < 0.1 for e in p.events) or \
                    (prev_st is not None and (prev_st.eaten > 0 or prev_st.held is False and p.inside))
                if prev is not None and not gone_ok:
                    det.append(f"{p.id} disappears at {t:.2f}s without being eaten")
                prev, prev_st = None, st
                prev = None
                continue
            if prev is not None and not any(a <= t <= b for a, b in flights):
                d = math.dist(prev, (st.x, st.y))
                if d > worst[0]:
                    worst = (d, p.id, t)
                if d > limit_px:
                    det.append(f"{p.id} jumps {d:.0f}px at {t:.2f}s")
            prev, prev_st = (st.x, st.y), st
    return Result("prop continuity", not det, "HIGH", round(worst[0], 1), limit_px,
                  det or [f"largest step {worst[0]:.0f}px ({worst[1]} at {worst[2]:.2f}s)"])


def character_overlap(sp: Sampler, min_px: float = 70.0) -> Result:
    """Two characters' bodies never occupy the same spot on stage (pelvis distance in world px)."""
    det, worst = [], (1e9, 0.0, "")
    names = sp.names
    for i in range(sp.n):
        for a in range(len(names)):
            for b in range(a + 1, len(names)):
                xa, xb = sp.world[names[a]][i]["pelvis"][0], sp.world[names[b]][i]["pelvis"][0]
                if sp.s.stage.is_offscreen(sp.xs[names[a]][i]) or sp.s.stage.is_offscreen(sp.xs[names[b]][i]):
                    continue                  # off stage nobody sees them stand together
                d = abs(xa - xb)
                if d < worst[0]:
                    worst = (d, sp.times[i], f"{names[a]}/{names[b]}")
    if worst[0] < min_px:
        det.append(f"{worst[2]} only {worst[0]:.0f}px apart at {worst[1]:.2f}s")
    return Result("characters do not overlap", not det, "MEDIUM", round(worst[0], 1), min_px, det)


def focus_in_frame(sp: Sampler, min_share: float = 0.97) -> Result:
    """After each camera move settles, the shot's focus character is fully inside the frame."""
    s = sp.s
    ok = total = 0
    det = []
    for i, t in enumerate(sp.times):
        si = next((k for k, sh in enumerate(s.tl.shots) if sh.start <= t < sh.end), None)
        if si is None:
            continue
        shot = s.tl.shots[si]
        if shot.focus not in s.performers or t - shot.start < max(0.25, s.camera.transition_dur(si)):
            continue
        if any(a.who == shot.focus and a.start <= t <= a.end + 2.0 and (a.to or "").startswith("offscreen")
               for a in getattr(s.tl, "actions", [])):
            continue                          # the story walks them out of the shot on purpose
        v = s.view(t)
        w = sp.world[shot.focus][i]
        head = (w["head"][0], w["head"][1] - s.chars[shot.focus].head_r * s.scale[shot.focus])
        pts = [v.to_screen(*head)]
        if shot.kind not in CLOSE_SHOTS:         # close-ups crop the body on purpose
            pts += [v.to_screen(*w["l_ankle"]), v.to_screen(*w["r_ankle"])]
        inside = all(0 <= x <= v.frame_w and 0 <= y <= v.frame_h for x, y in pts)
        total += 1
        ok += inside
        if not inside and len(det) < 8:
            det.append(f"{shot.focus} cut by the frame at {t:.2f}s ({shot.kind})")
    share = ok / max(1, total)
    return Result("focus character in frame", share >= min_share, "MEDIUM", round(share, 3), min_share, det)


def camera_motion(sp: Sampler, limit_px_frame: float = 4000.0 / 30) -> Result:
    """Camera moves are smooth: the largest on-screen displacement (1080-wide frame px) of the
    frame centre and corners between consecutive frames. The limit is the camera contract's
    peak speed (SHARED_INTERFACES §8: 4,000 screen px/s). Cuts and whip pans are excluded
    (a whip is meant to blur past); shake is excluded (it is an effect, not a move)."""
    s = sp.s
    fast = []
    for i, sh in enumerate(s.tl.shots):
        d = s.camera.transition_dur(i)
        if d == 0 or sh.transition in ("whip", "punch", "cut"):
            fast.append((sh.start - 1.5 / sp.fps, sh.start + d + 1.5 / sp.fps))
        if sh.kind == "punch":              # the comic snap zoom of a punch shot is deliberate
            fast.append((sh.start, sh.start + 0.3))
    pts = [(540, 960), (0, 0), (1080, 0), (0, 1920), (1080, 1920)]
    worst, det, events = (0.0, 0.0), [], []
    for i in range(1, sp.n):
        t = sp.times[i]
        if any(a <= t <= b for a, b in fast):
            continue
        (x0, y0, z0, *_), (x1, y1, z1, *_) = sp.cam[i - 1], sp.cam[i]
        d = 0.0
        for sx, sy in pts:
            wx, wy = x0 + (sx - 540) / z0, y0 + (sy - 960) / z0
            d = max(d, math.hypot((wx - x1) * z1 + 540 - sx, (wy - y1) * z1 + 960 - sy))
        if d > worst[0]:
            worst = (d, t)
        if d > limit_px_frame:
            if not events or t - events[-1][1] > 2 / sp.fps:
                events.append([t, t, d])
            else:
                events[-1][1], events[-1][2] = t, max(events[-1][2], d)
    det = [f"camera moves up to {d:.0f}px/frame {a:.2f}-{b:.2f}s" for a, b, d in events]
    return Result("smooth camera", not det, "MEDIUM", round(worst[0], 1), limit_px_frame,
                  det or [f"fastest {worst[0]:.0f}px/frame at {worst[1]:.2f}s"])


# --------------------------------------------------------------------------- story / timeline
def story_structure(short, production: bool = True) -> list[Result]:
    tl, out = short.tl, []
    d = short.duration
    out.append(Result("duration 55-60 s", (55 <= d <= 60) or not production, "HIGH", round(d, 3), "55-60"))
    acts = getattr(tl, "acts", {}) or {}
    names = list(acts)
    det = []
    if names != ACTS:
        det.append(f"acts {names}, expected {ACTS}")
    spans = list(acts.values())
    if spans:
        if abs(spans[0][0]) > 1e-6:
            det.append(f"first act starts at {spans[0][0]}")
        for (a0, a1), (b0, b1) in zip(spans, spans[1:]):
            if abs(a1 - b0) > 1e-6:
                det.append(f"gap/overlap between acts at {a1:.2f}/{b0:.2f}")
        if abs(spans[-1][1] - d) > 0.05:
            det.append(f"last act ends at {spans[-1][1]:.2f}, video at {d:.2f}")
    out.append(Result("five narrative acts", not det, "HIGH", names, ACTS, det))
    return out


def event_times(short) -> list[Result]:
    """Every event lies inside the video and its frame index is round(t * fps) in range."""
    tl, d, fps = short.tl, short.duration, short.fps
    from shorts.timeline import frame
    det = []
    groups = {"sound": [(e.name, e.t) for e in tl.sounds], "vfx": [(e.kind, e.start) for e in tl.vfx],
              "caption": [(c.text[:20], c.start) for c in tl.captions],
              "shot": [(s.kind, s.start) for s in tl.shots]}
    for g, evs in groups.items():
        for name, t in evs:
            f = frame(t, fps)
            if not (0 <= t < d + 1e-6) or not (0 <= f <= short.frames - 1 or t >= d - 0.5 / fps):
                det.append(f"{g} {name!r} at {t:.3f}s (frame {f}) outside 0-{d:.2f}s")
            if f != round(t * fps):
                det.append(f"{g} {name!r}: frame {f} != round({t} * {fps})")
    starts = [s.start for s in tl.shots]
    if starts != sorted(starts):
        det.append("shots are not in time order")
    n = sum(len(v) for v in groups.values())
    return [Result("event timestamps and frames", not det, "HIGH", n, "inside video", det)]


def references(short, manifest_events: set[str]) -> list[Result]:
    tl, det = short.tl, []
    for e in tl.sounds:
        if e.name not in manifest_events:
            det.append(f"sound {e.name!r} at {e.t:.2f}s is not in the SFX manifest")
    for c in tl.captions:
        for w in getattr(c, "words", []) or []:
            pass
    for b in tl.beats:
        for a in b.get("actions", []):
            if a.get("who") and a["who"] not in short.performers:
                det.append(f"action for unknown character {a['who']!r}")
    return [Result("no missing references", not det, "HIGH", len(tl.sounds), "all known", det)]


def captions_sync(short, lead_s: float = 0.25) -> list[Result]:
    """Captions: inside the video, non-overlapping, word timings inside their caption, long
    enough to read; dialogue bubbles of two speakers never overlap by more than lead_s."""
    tl, det = short.tl, []
    caps = sorted(tl.captions, key=lambda c: c.start)
    for c in caps:
        if not (0 <= c.start < c.end <= short.duration + 1e-6):
            det.append(f"caption {c.text[:24]!r} {c.start:.2f}-{c.end:.2f}s outside the video")
        words = getattr(c, "words", []) or []
        ws = [w.start for w in words]
        if ws != sorted(ws) or any(not (c.start - 1e-6 <= w.start <= c.end + 1e-6) for w in words):
            det.append(f"caption {c.text[:24]!r}: word timings out of order or outside it")
    for a, b in zip(caps, caps[1:]):
        if b.start < a.end - 1e-6 and getattr(a, "slot", None) == getattr(b, "slot", None):
            det.append(f"captions overlap at {b.start:.2f}s: {a.text[:16]!r} / {b.text[:16]!r}")
    for c in caps:
        n = len(c.text.split())
        need = max(0.8, 0.25 * n)               # about 4 words a second, at least 0.8 s
        if c.end - c.start < need - 1e-6:
            det.append(f"caption {c.text[:24]!r} shows {c.end - c.start:.2f}s for {n} words (< {need:.2f}s)")
    lines = [ln for ln in (getattr(tl, "lines", []) or []) if (ln.text or "").strip()]
    for a in lines:                           # two speakers' bubbles on screen at once
        for b in lines:
            if a is not b and a.who != b.who and a.start < b.start < a.end - lead_s:
                det.append(f"bubbles overlap at {b.start:.2f}s: {a.who} {a.text[:16]!r} / {b.who} {b.text[:16]!r}")
    return [Result("caption timing", not det, "MEDIUM", len(caps), f"lead {lead_s}s", det)]


def sound_sync(short, window_s: float = 0.35) -> list[Result]:
    """Authored and automatic sounds land inside a beat, and punchline sounds near their beat."""
    tl, det = short.tl, []
    beats = tl.beats
    for e in tl.sounds:
        if not any(b["start"] - 1e-6 <= e.t <= b["end"] + window_s for b in beats):
            det.append(f"sound {e.name!r} at {e.t:.2f}s is in no beat")
    return [Result("sound triggers inside beats", not det, "MEDIUM", len(tl.sounds), window_s, det)]


def run_all(short, manifest_events: set[str], production: bool = True, fps: int = 30) -> list[dict]:
    sp = Sampler(short, fps)
    res = [bone_lengths(sp), joint_steps(sp), frozen(sp), foot_sliding(sp), feet_on_floor(sp),
           blinking(sp), breathing(sp), z_order(short, sp.times[:: fps]), held_props(sp),
           prop_continuity(sp), character_overlap(sp), focus_in_frame(sp), camera_motion(sp)]
    res += story_structure(short, production) + event_times(short) + references(short, manifest_events)
    res += captions_sync(short) + sound_sync(short)
    return [r.as_dict() for r in res]
