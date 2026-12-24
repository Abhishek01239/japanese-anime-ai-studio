"""Preview render of the cartoon puppet rig (C2).

    python scripts/cartoon/rig_preview.py [--package assets/cartoon/max] [--out output/cartoon/rig]

Renders two short clips with the real `CartoonPerformer` driving
`CartoonCharacter` (the figure is placed exactly as `shorts/director.py` places
characters, squash and stretch included):

- `first_deliverable.mp4`: walk, turn front to side, raise an arm, point,
  pick up a ball and hold it;
- `moves.mp4`: run, sneak, jump, sit, throw, fall and recover, react;

plus `first_deliverable_sheet.png`, a contact sheet of key frames. Preview
only: flat background, no audio.
"""
from __future__ import annotations

import argparse
import math
import shutil
import subprocess
import sys
from pathlib import Path

import skia

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from animation.cartoon.interfaces import DrawContext  # noqa: E402
from animation.cartoon.motion import CartoonPerformer  # noqa: E402
from animation.cartoon.puppet import CartoonCharacter  # noqa: E402
from animation.rig2d.actions import Beat  # noqa: E402

W, H, FPS = 1280, 720, 30
GROUND = 640
SC = 0.6                        # stage px per character unit
BALL_R = 40                     # units

FIRST = [
    # (start, end, action, emotion, x_from, x_to, facing, label, extra)
    (0.0, 1.0, "idle", "neutral", 330, 330, 0.0, "standing (front)", {}),
    (1.0, 2.1, "turn", "neutral", 330, 330, 0.8, "turning front to side",
     {"blend_in": 0.7, "ease": "ease_in_out_cubic"}),
    (2.1, 4.9, "walk", "happy", 330, 700, 0.8, "walking", {}),
    (4.9, 5.6, "idle", "neutral", 700, 700, 0.8, "stop: settle (follow-through)", {}),
    (5.6, 6.5, "turn", "neutral", 700, 700, 0.0, "turning side to front",
     {"blend_in": 0.7, "ease": "ease_in_out_cubic"}),
    (6.5, 8.1, "raise", "happy", 700, 700, 0.0, "raising an arm", {"side": "r"}),
    (8.1, 9.7, "point", "excited", 700, 700, 0.45, "pointing (three-quarter)", {}),
    (9.7, 11.9, "grab", "curious", 700, 700, 0.8, "picking up the ball",
     {"target": (165.0, 330.0), "hold_at": (95.0, -150.0)}),
    (11.9, 13.6, "hold", "joyful", 700, 700, 0.62, "holding it", {"hold_at": (95.0, -150.0)}),
]

MOVES = [
    (0.0, 0.6, "idle", "neutral", 160, 160, 0.8, "ready", {}),
    (0.6, 2.4, "run", "excited", 160, 620, 0.8, "running", {}),
    (2.4, 4.6, "sneak", "curious", 620, 380, -0.8, "sneaking", {}),
    (4.6, 6.0, "jump", "excited", 380, 380, 0.45, "jumping (anticipation, squash)", {}),
    (6.0, 7.8, "sit", "neutral", 380, 380, 0.8, "sitting", {}),
    (7.8, 9.6, "throw", "angry", 380, 380, 0.8, "throwing", {}),
    (9.6, 10.9, "fall", "surprised", 380, 380, 0.8, "falling", {}),
    (10.9, 12.2, "recover", "tired", 380, 380, 0.8, "getting up", {}),
    (12.2, 13.6, "shock", "surprised", 380, 380, 0.0, "reacting", {}),
]


def beats(spec):
    out = []
    for s, e, act, emo, x0, x1, face, _label, extra in spec:
        out.append(Beat(s, e, act, emo, x_from=x0, x_to=x1, facing=face, **extra))
    return out


def label_at(spec, t):
    for s, e, *_rest in spec:
        if s <= t < e:
            return _rest[5]
    return spec[-1][7]


def to_stage(ch, x, s, pt):
    return (x + pt[0] * SC / math.sqrt(s), GROUND + (pt[1] - (ch.thigh + ch.shin + 12)) * SC * s)


def render(spec, ch, out: Path, ball=False, sheet_times=()):
    perf = CartoonPerformer("max", beats(spec), fps=FPS, scale=SC, leg=ch.thigh + ch.shin)
    pose_at = lambda tt: perf.pose(max(0.0, tt))[0]   # noqa: E731
    font = skia.Font(skia.Typeface("DejaVu Sans", skia.FontStyle.Bold()), 30)
    small = skia.Font(skia.Typeface("DejaVu Sans"), 20)
    n = int(round(spec[-1][1] * FPS))
    ff = shutil.which("ffmpeg")
    proc = subprocess.Popen([ff, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgra",
                             "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264",
                             "-pix_fmt", "yuv420p", "-crf", "18", "-movflags", "+faststart", str(out)],
                            stdin=subprocess.PIPE)
    grab = next((b for b in perf.beats if b.action == "grab"), None)
    ball_at = None
    if ball and grab is not None:          # the ball lies where the hand closes on it
        tc = grab.start + 0.5 * (grab.end - grab.start)
        pc, xc = perf.pose(tc)
        sc_ = perf.squash_at(tc)
        ctx_c = DrawContext(tc, FPS, "max", pose_at, extras={"grip": {"l"}})
        gx, gy = to_stage(ch, xc, sc_, ch.anchor("l_grip", ch.solve(pc), pc, ctx_c))
        ball_at = (gx, GROUND - BALL_R * SC)
        print(f"[rig] grip at close {gx:.0f},{gy:.0f}; ball {ball_at[0]:.0f},{ball_at[1]:.0f}")
    seat = None
    sitb = next((b for b in perf.beats if b.action == "sit"), None)
    if sitb is not None:                   # a crate under the seated hips
        ps, xs = perf.pose(sitb.end - 0.05)
        hip = ch.solve(ps)["pelvis"]
        sx, sy = to_stage(ch, xs, 1.0, (hip[0] - 20, hip[1] + 34))
        seat = (sitb.start, sitb.end, skia.Rect(sx - 95, sy, sx + 75, GROUND))
    shots = {}
    surf = skia.Surface(W, H)
    for i in range(n):
        t = i / FPS
        pose, x = perf.pose(t)
        s = perf.squash_at(t)
        c = surf.getCanvas()
        c.clear(skia.Color(236, 230, 214))
        c.drawRect(skia.Rect(0, GROUND, W, H), skia.Paint(Color=skia.Color(204, 186, 160)))
        c.drawLine(0, GROUND, W, GROUND, skia.Paint(Color=skia.Color(150, 128, 104), StrokeWidth=4))
        c.drawOval(skia.Rect(x - 100, GROUND - 10, x + 100, GROUND + 12),
                   skia.Paint(Color=skia.Color(60, 40, 30, 50), AntiAlias=True))
        if seat is not None and seat[0] - 0.4 <= t <= seat[1] + 0.2:
            c.drawRect(seat[2], skia.Paint(Color=skia.Color(176, 120, 72), AntiAlias=True))
            c.drawRect(seat[2], skia.Paint(Color=skia.Color(43, 34, 51), AntiAlias=True,
                                           Style=skia.Paint.kStroke_Style, StrokeWidth=4))
        held = ball and grab is not None and t >= grab.start + 0.5 * (grab.end - grab.start)
        side = "l"
        ctx = DrawContext(t, FPS, "max", pose_at, extras={"grip": {side} if held else set()})
        c.save()
        c.translate(x, GROUND)
        c.scale(SC / math.sqrt(s), SC * s)
        c.translate(0, -(ch.thigh + ch.shin + 12))
        ch.draw(c, pose, ctx)
        c.restore()
        if ball:
            if held:
                j = ch.solve(pose)
                bx, by = to_stage(ch, x, s, ch.anchor(f"{side}_grip", j, pose, ctx))
            else:
                bx, by = ball_at
            r = BALL_R * SC
            c.drawCircle(bx, by, r, skia.Paint(Color=skia.Color(58, 170, 92), AntiAlias=True))
            c.drawCircle(bx - r * 0.3, by - r * 0.3, r * 0.35, skia.Paint(Color=skia.Color(128, 214, 150), AntiAlias=True))
            c.drawCircle(bx, by, r, skia.Paint(Color=skia.Color(43, 34, 51), AntiAlias=True,
                                               Style=skia.Paint.kStroke_Style, StrokeWidth=4))
            if held:                    # fingers wrap the ball: redraw the hand on top
                c.save()
                c.translate(x, GROUND)
                c.scale(SC / math.sqrt(s), SC * s)
                c.translate(0, -(ch.thigh + ch.shin + 12))
                ch.draw_hand(c, pose, side, ctx)
                c.restore()
        c.drawString(label_at(spec, t), 40, 60, font, skia.Paint(Color=skia.Color(60, 54, 70), AntiAlias=True))
        c.drawString(f"t = {t:4.1f} s   turn = {pose.turn:+.2f}   view = {ch.view_for(pose, ctx)[0]}",
                     40, 92, small, skia.Paint(Color=skia.Color(110, 100, 120), AntiAlias=True))
        img = surf.makeImageSnapshot()
        proc.stdin.write(img.tobytes())
        for st in sheet_times:
            if abs(t - st) < 0.5 / FPS:
                shots[st] = img.toarray()
    proc.stdin.close()
    proc.wait()
    return shots


def contact_sheet(shots, out: Path, cols=4):
    from PIL import Image
    keys = sorted(shots)
    tw, th = W // 2, H // 2
    rows = (len(keys) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * tw, rows * th), (255, 255, 255))
    for k, t in enumerate(keys):
        a = shots[t][:, :, [2, 1, 0]]
        sheet.paste(Image.fromarray(a).resize((tw, th)), ((k % cols) * tw, (k // cols) * th))
    sheet.save(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--package", default=str(ROOT / "assets" / "cartoon" / "max"))
    ap.add_argument("--out", default=str(ROOT / "output" / "cartoon" / "rig"))
    ap.add_argument("--only", choices=("first", "moves"), default=None)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    ch = CartoonCharacter(a.package)
    if a.only in (None, "first"):
        times = (0.5, 1.4, 1.7, 3.0, 3.4, 5.2, 6.0, 7.2, 9.0, 10.5, 11.3, 12.6)
        shots = render(FIRST, ch, out / "first_deliverable.mp4", ball=True, sheet_times=times)
        contact_sheet(shots, out / "first_deliverable_sheet.png")
        print(f"[rig] {out / 'first_deliverable.mp4'}")
    if a.only in (None, "moves"):
        times = (1.2, 1.4, 3.4, 4.75, 5.3, 7.4, 8.2, 8.45, 8.8, 10.5, 11.6, 12.6)
        shots = render(MOVES, ch, out / "moves.mp4", sheet_times=times)
        contact_sheet(shots, out / "moves_sheet.png")
        print(f"[rig] {out / 'moves.mp4'}")


if __name__ == "__main__":
    main()
