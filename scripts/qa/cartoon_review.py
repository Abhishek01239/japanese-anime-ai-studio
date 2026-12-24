"""C7 review of the cartoon engine: probes, a 1080x1920 QA render, review sheets.

    python scripts/qa/cartoon_review.py [--out output/qa/cartoon] [--sheets docs/qa/cartoon/c7]

What it does (nothing here changes an engine module):

1. Builds review clips from the engine's own public pieces:
   - `acting`: C5's 10 s scene (scripts/cartoon/acting_preview.py), with the box;
   - `turn`: front -> three-quarter -> side -> mirrored side, a walk and a run;
   - `lipsync`: C3's four voiced lines, from the existing wavs and phoneme sidecars.
2. Runs `qa/cartoon_probes.py` on them.
3. Renders the acting scene again at 1080x1920 / 30 fps (portrait framing,
   camera following Max) as `acting_1080x1920.mp4`, and runs
   `scripts/qa/validate_render.py` on it and on the existing previews (the
   voiced 1080x1920 one comes from `acting_preview.py --portrait`).
4. Writes review sheets (contact sheets, joint crops, turnaround, run cycle,
   mouth close-ups) and `cartoon_review.json`.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import shutil
import subprocess
import sys
import time
import wave
from pathlib import Path

import numpy as np
import skia

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from animation.cartoon import lipsync as L  # noqa: E402
from animation.cartoon.assets import load_character  # noqa: E402
from animation.cartoon.interfaces import DrawContext  # noqa: E402
from animation.cartoon.motion import CartoonPerformer  # noqa: E402
from animation.cartoon.puppet import CartoonCharacter  # noqa: E402
from animation.rig2d.actions import Beat  # noqa: E402
from qa import cartoon_probes as P  # noqa: E402

MAX = ROOT / "assets" / "cartoon" / "max"
FPS = 30
PW, PH = 1080, 1920
P_GROUND, P_SC = 1500, 0.95               # portrait QA framing: px per rig unit


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def font(size, bold=True):
    return skia.Font(skia.Typeface("DejaVu Sans", skia.FontStyle.Bold() if bold else skia.FontStyle()), size)


def text(c, s, x, y, size=26, color=skia.Color(40, 36, 50)):
    c.drawString(s, x, y, font(size), skia.Paint(AntiAlias=True, Color=color))


def save_png(arr: np.ndarray, path: Path):
    img = skia.Image.fromarray(np.ascontiguousarray(arr), colorType=skia.kRGBA_8888_ColorType)
    img.save(str(path), skia.kPNG)


def save_jpg(arr: np.ndarray, path: Path, q=88):
    img = skia.Image.fromarray(np.ascontiguousarray(arr), colorType=skia.kRGBA_8888_ColorType)
    img.save(str(path), skia.kJPEG, q)


# ----------------------------------------------------------------------------- clips
def acting_clip(ap):
    sc = ap.Scene(True)
    return sc, P.Clip("acting", sc.ch, sc.pose, sc.x_at, ap.DUR, FPS, ctx_at=sc.ctx)


def turn_clip(ch):
    beats = [Beat(0.0, 1.0, "idle", "neutral", facing=0.0),
             Beat(1.0, 2.0, "idle", "happy", facing=0.45),
             Beat(2.0, 3.0, "idle", "happy", facing=0.85),
             Beat(3.0, 4.2, "idle", "curious", facing=-0.85),
             Beat(4.2, 6.2, "walk", "happy", x_from=0, x_to=-420, facing=-0.85),
             Beat(6.2, 8.4, "run", "excited", x_from=-420, x_to=900, facing=0.85),
             Beat(8.4, 9.4, "idle", "happy", facing=0.0)]
    perf = CartoonPerformer("max", beats, fps=FPS, scale=1.0, leg=335.0, seed=5)
    pose_at = lambda t: perf.pose(max(0.0, t))[0]           # noqa: E731
    x_at = lambda t: perf.pose(max(0.0, t))[1]              # noqa: E731
    cache = {}

    def ctx_at(t):
        if t not in cache:
            if len(cache) > 64:
                cache.clear()
            cache[t] = DrawContext(t, FPS, "max", pose_at, seed=5, extras={"x_at": x_at})
        return cache[t]
    return perf, P.Clip("turn", ch, pose_at, x_at, 9.4, FPS, ctx_at=ctx_at)


def lipsync_clip(lp, ch):
    out = ROOT / "output" / "cartoon" / "lipsync"
    tracks, t = [], lp.LEAD
    for i, (txt, *_rest) in enumerate(lp.LINES):
        wav = out / f"line_{i}.wav"
        with wave.open(str(wav), "rb") as w:
            dur = w.getnframes() / w.getframerate()
        tracks.append(L.load_track("max", t, t + dur, wav, txt))
        t += dur + lp.GAP
    total = t - lp.GAP + lp.TAIL
    perf = lp.performer(tracks, total)
    pose_at = lambda q: perf.pose(max(0.0, q))[0]            # noqa: E731

    def ctx_at(q):
        beat = perf.beats[perf.beat_at(q)]
        return DrawContext(q, FPS, "max", pose_at, speech=L.speech_for(tracks, "max", q), seed=3,
                           extras={"emotion": beat.emotion})
    return tracks, P.Clip("lipsync", ch, pose_at, lambda q: 0.0, total, FPS, ctx_at=ctx_at)


# ----------------------------------------------------------------------------- 1080x1920 render
def portrait_render(ap, sc, out: Path) -> tuple[Path, list[np.ndarray], list, float]:
    """The acting scene re-framed for Shorts: the module's own draw_frame with
    portrait globals and a camera that follows Max."""
    ap.W, ap.H, ap.GROUND_PX, ap.SC = PW, PH, P_GROUND, P_SC
    from animation import easing as E

    def follow(t):
        x = sc.x_at(min(max(t, 0.0), 5.9))
        k = E.ease_in_out_cubic(max(0.0, min(1.0, (t - 8.4) / 0.9)))
        return 1.0 + 0.08 * k, x + 120
    ap.camera = follow
    path = out / "acting_1080x1920.mp4"
    proc = subprocess.Popen([shutil.which("ffmpeg"), "-y", "-loglevel", "error", "-f", "rawvideo",
                             "-pix_fmt", "rgba", "-s", f"{PW}x{PH}", "-r", str(FPS), "-i", "-",
                             "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
                             "-map", "0:v", "-map", "1:a", "-shortest",
                             "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", "-preset", "medium",
                             "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(path)],
                            stdin=subprocess.PIPE)
    surf = skia.Surface(PW, PH)
    frames, boxes, times = [], [], []
    for i in range(int(ap.DUR * FPS)):
        t = i / FPS
        c = surf.getCanvas()
        t0 = time.perf_counter()
        ap.draw_frame(c, sc, t)
        arr = surf.makeImageSnapshot().toarray(colorType=skia.kRGBA_8888_ColorType)
        times.append(time.perf_counter() - t0)
        proc.stdin.write(arr.tobytes())
        frames.append(arr[::2, ::2].copy())
        boxes.append(figure_box(ap, sc, t))
    proc.stdin.close()
    proc.wait()
    return path, frames, boxes, 1000 * float(np.mean(times))


def figure_box(ap, sc, t):
    """Max's drawn bounds in portrait screen px (from his joints, padded for the art)."""
    zoom, cx = ap.camera(t)
    j = sc.ch.solve(sc.pose(t))
    x = sc.x_at(t)
    xs = [x + p[0] for k, p in j.items() if isinstance(p, tuple)]
    ys = [p[1] for k, p in j.items() if isinstance(p, tuple)]
    s = P_SC * zoom
    pad = 150
    return (PW / 2 + (min(xs) - pad - cx) * s, P_GROUND + (min(ys) - pad - sc.G) * s,
            PW / 2 + (max(xs) + pad - cx) * s, P_GROUND + (max(ys) - sc.G) * s)


# ----------------------------------------------------------------------------- sheets
def contact_sheet(frames, idx, labels, cols, path, title):
    h, w = frames[0].shape[:2]
    s = 0.5
    tw, th = int(w * s), int(h * s)
    rows = math.ceil(len(idx) / cols)
    surf = skia.Surface(cols * tw, rows * (th + 36) + 60)
    c = surf.getCanvas()
    c.clear(skia.Color(245, 243, 238))
    text(c, title, 14, 40, 30)
    for k, (i, lab) in enumerate(zip(idx, labels)):
        img = skia.Image.fromarray(np.ascontiguousarray(frames[i]), colorType=skia.kRGBA_8888_ColorType)
        x, y = (k % cols) * tw, 60 + (k // cols) * (th + 36)
        c.drawImageRect(img, skia.Rect.MakeXYWH(x, y, tw, th), skia.SamplingOptions(skia.FilterMode.kLinear))
        text(c, lab, x + 8, y + th + 27, 22)
    save_jpg(surf.makeImageSnapshot().toarray(colorType=skia.kRGBA_8888_ColorType), path)


def figure_strip(clip, times, labels, path, title, scale=0.62, crop=None, cell=(420, 620), origin=(210, 560)):
    """Max alone on a light cel, one cell per time (crop: rig-unit box to zoom in on)."""
    cw, chh = cell
    surf = skia.Surface(cw * len(times), chh + 90)
    c = surf.getCanvas()
    c.clear(skia.Color(250, 249, 245))
    text(c, title, 12, 34, 26)
    for k, (t, lab) in enumerate(zip(times, labels)):
        c.save()
        c.clipRect(skia.Rect.MakeXYWH(k * cw, 50, cw, chh))
        c.drawRect(skia.Rect.MakeXYWH(k * cw + 2, 50, cw - 4, chh), skia.Paint(Color=skia.Color(236, 240, 244)))
        c.translate(k * cw + origin[0], 50 + origin[1])
        if crop:
            (x0, y0, x1, y1) = crop(t)
            z = min(cw / (x1 - x0), chh / (y1 - y0))
            c.translate(-origin[0], -origin[1])
            c.scale(z, z)
            c.translate(-x0, -y0)
        else:
            c.scale(scale, scale)
        clip.figure.draw(c, clip.pose_at(t), clip.ctx(t))
        c.restore()
        text(c, lab, k * cw + 8, chh + 80, 20)
    save_jpg(surf.makeImageSnapshot().toarray(colorType=skia.kRGBA_8888_ColorType), path)


# ----------------------------------------------------------------------------- main
def main():
    ap_ = argparse.ArgumentParser()
    ap_.add_argument("--out", default=str(ROOT / "output" / "qa" / "cartoon"))
    ap_.add_argument("--sheets", default=str(ROOT / "docs" / "qa" / "cartoon" / "c7"))
    args = ap_.parse_args()
    out, sheets = Path(args.out), Path(args.sheets)
    out.mkdir(parents=True, exist_ok=True)
    sheets.mkdir(parents=True, exist_ok=True)

    ap = load_module("acting_preview", ROOT / "scripts" / "cartoon" / "acting_preview.py")
    lp = load_module("lipsync_preview", ROOT / "scripts" / "cartoon" / "lipsync_preview.py")
    vr = load_module("validate_render", ROOT / "scripts" / "qa" / "validate_render.py")
    ch = CartoonCharacter(load_character(MAX))
    sc, acting = acting_clip(ap)
    _, turn = turn_clip(ch)
    tracks, lips = lipsync_clip(lp, ch)
    results = {}

    def keep(clip_name, r):
        results.setdefault(clip_name, []).append(r.as_dict())
        mark = "ok " if r.ok else "FAIL"
        print(f"[c7] {clip_name:8s} {mark} {r.name}: {r.value} (limit {r.limit}) {r.detail[:2]}")

    # ---- rig and z order
    sample = [acting.pose_at(t) for t in acting.times(15)] + [turn.pose_at(t) for t in turn.times(15)]
    keep("rig", P.parts_attached(ch, sample))
    keep("rig", P.far_arm_behind(ch.package))
    for clip in (acting, turn):
        keep(clip.name, P.joint_gaps(clip, clip.times(10)))
        keep(clip.name, P.view_changes(clip))
        keep(clip.name, P.smear_limits(clip))
        keep(clip.name, P.foot_sliding(clip, px_per_unit=P_SC))
    keep("acting", P.held_prop(sc.track, sc.hand, acting.times(), px_per_unit=P_SC))
    for r in P.lip_sync(lips, tracks):
        keep("lipsync", r)
    keep("lipsync", P.face_alive(lips, tracks))

    # ---- determinism and budget (the figure alone at production scale)
    surf = skia.Surface(PW, PH)

    def render(clip):
        def go(t):
            c = surf.getCanvas()
            c.clear(skia.Color(255, 255, 255))
            c.translate(PW / 2, P_GROUND)
            c.scale(P_SC, P_SC)
            c.translate(0, -347)
            clip.figure.draw(c, clip.pose_at(t), clip.ctx(t))
            c.resetMatrix()
            return surf.makeImageSnapshot().toarray()
        return go
    for clip in (acting, turn):
        ts = [clip.times()[i] for i in range(7, clip.n, clip.n // 9)]
        keep(clip.name, P.determinism(render(clip), ts))
        keep(clip.name, P.frame_budget(render(clip), clip.times(5)[:40], limit_ms=150.0))

    # ---- the 1080x1920 QA render
    path, frames, boxes, ms = portrait_render(ap, ap.Scene(True), out)
    keep("render", P.picture_blips(frames))
    keep("render", P.in_frame(boxes, PW, PH))
    def validate(f, **kw):
        try:
            return vr.validate(str(f), "production", partial=True, **kw)
        except Exception as e:               # a validator crash is a finding, not a stop
            return {"file": str(f), "ok": False, "crash": f"{type(e).__name__}: {e}",
                    "issues": [{"severity": "HIGH", "area": "validator", "message": f"validate_render crashed: {e!r}"}]}
    tech = {"qa_render_1080x1920_silent": validate(path, frames=300)}
    for name, f in (("acting_preview_1080x1920", ROOT / "output/cartoon/acting/acting_scene_1080x1920.mp4"),
                    ("acting_preview_1280x720", ROOT / "output/cartoon/acting/acting_scene.mp4"),
                    ("lipsync_preview_1280x720", ROOT / "output/cartoon/lipsync/lipsync_preview.mp4")):
        if f.exists():
            tech[name] = validate(f)
    for k, v in tech.items():
        print(f"[c7] tech {k}: ok={v.get('ok')} {[i['severity'] + ' ' + i['message'] for i in v.get('issues', [])]}")

    # ---- sheets
    idx = list(range(0, 300, 20))
    contact_sheet(frames, idx, [f"{i / FPS:.2f}s" for i in idx], 5, sheets / "contact_1080x1920.jpg",
                  "acting scene, 1080x1920 QA render, every 0.67 s")
    keys = [(3.22, "notice"), (4.45, "react"), (6.6, "reach"), (7.18, "grip"), (8.25, "inspect"), (9.0, "take")]
    contact_sheet(frames, [int(t * FPS) for t, _ in keys], [f"{lab} {t:.2f}s" for t, lab in keys], 6,
                  sheets / "key_poses.jpg", "acting key poses (1080x1920)")
    tt = [0.5, 1.5, 2.5, 3.0, 3.1, 3.6, 5.0, 6.9, 7.1, 8.9]
    figure_strip(turn, tt, [f"{t:.1f}s {ch.view_for(turn.pose_at(t), turn.ctx(t))[0]}" for t in tt],
                 sheets / "turnaround.jpg", "turn: front -> 3/4 -> side -> mirrored side, walk, run", scale=0.54,
                 cell=(300, 560), origin=(150, 335))
    rt = [6.6 + k / FPS * 2 for k in range(10)]
    figure_strip(turn, rt, [f"{t:.2f}s" for t in rt], sheets / "run_cycle.jpg", "run cycle, every 2nd frame",
                 scale=0.54, cell=(300, 560), origin=(150, 335))
    wt = [4.6 + k / FPS * 3 for k in range(10)]
    figure_strip(turn, wt, [f"{t:.2f}s" for t in wt], sheets / "walk_cycle.jpg", "walk cycle, every 3rd frame",
                 scale=0.54, cell=(300, 560), origin=(150, 335))

    def joints_crop(clip, names, pad=70):
        def f(t):
            j = clip.figure.solve(clip.pose_at(t))
            xs = [j[n][0] for n in names]
            ys = [j[n][1] for n in names]
            cx_, cy_ = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
            r = max(max(xs) - min(xs), max(ys) - min(ys)) / 2 + pad
            return cx_ - r, cy_ - r * 1.3, cx_ + r, cy_ + r * 1.3
        return f
    jt = [3.2, 4.45, 6.6, 7.2, 8.25, 9.0]
    figure_strip(acting, jt, [f"{t:.2f}s" for t in jt], sheets / "crops_arms.jpg",
                 "joint crops: shoulder, elbow, wrist (left arm)",
                 crop=joints_crop(acting, ("l_shoulder", "l_elbow", "l_wrist")), cell=(320, 420))
    figure_strip(acting, jt, [f"{t:.2f}s" for t in jt], sheets / "crops_legs.jpg",
                 "joint crops: hips, knees, ankles", crop=joints_crop(acting, ("l_hip", "l_knee", "l_ankle",
                                                                              "r_ankle")), cell=(320, 420))
    mt = []
    for tr in tracks:
        for p in tr.timings:
            if L.viseme_of(p.phoneme) == "MBP":
                mt.append(round(tr.start + p.start + 0.02, 3))
    mt = mt[:5] + [tracks[0].start + 0.4, tracks[2].start + 0.5, tracks[3].start + 0.3]
    figure_strip(lips, mt, [f"{t:.2f}s {P.mouths(lips, [t])[0]}" for t in mt], sheets / "mouths.jpg",
                 "lip-sync close-ups: M/B/P closures, then open vowels",
                 crop=lambda t: (-150, -560, 150, -260), cell=(300, 320))

    summary = {"probes": results, "technical": tech, "portrait_ms_per_frame": round(ms, 1),
               "files": {"render": str(path.relative_to(ROOT)), "sheets": str(sheets.relative_to(ROOT))}}
    (out / "cartoon_review.json").write_text(json.dumps(summary, indent=1, default=str))
    print(f"[c7] portrait render {ms:.1f} ms/frame -> {path}")


if __name__ == "__main__":
    main()
