"""Ink-and-paint preview and measurements (C4).

    python scripts/cartoon/ink_preview.py [--out output/cartoon/ink] [--no-video]

Writes, for Max:
- before_after.png  the three views: skia's plain SVG drawing (before) and
                    ink and paint (after), same poses
- closeups.png      head and hand at 3x, before and after
- boil.png          the three line-boil drawings of the head at 3x
- composite.png     Max composited over a painted background
- ink_walk.mp4      4 s walk and turn at 1280x720 (line stability and boil)
- perf.json         bake and per-frame draw times (one core)
"""
from __future__ import annotations

import argparse
import json
import math
import shutil
import subprocess
import sys
import time
from pathlib import Path

import skia

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import animation.cartoon.assets as A  # noqa: E402
from animation.cartoon import inkpaint as IP  # noqa: E402
from animation.cartoon.interfaces import DrawContext  # noqa: E402
from animation.cartoon.motion import CartoonPerformer  # noqa: E402
from animation.cartoon.puppet import CartoonCharacter  # noqa: E402
from animation.rig2d.actions import Beat  # noqa: E402
from animation.rig2d.rig import Pose  # noqa: E402

MAX = ROOT / "assets" / "cartoon" / "max"
BG = skia.Color(241, 237, 228)
INK = skia.Color(50, 44, 60)


class FlatPackage(A.CharacterPackage):
    """The same package drawn with skia's SVG renderer: the 'before' look."""

    def art(self, view, kind, name):
        rel = self.entry(view, kind, name)["file"]
        if rel not in self._arts:
            a = A._FlatArt((self.root / rel).read_bytes(), rel)
            a.set_far_tint(float(self.manifest.get("style", {}).get("far_tint", 0.0)))
            self._arts[rel] = a
        return self._arts[rel]


def packages():
    m = A.load_character(MAX).manifest
    return FlatPackage(MAX, m), A.CharacterPackage(MAX, m)


def font(size, bold=False):
    return skia.Font(skia.Typeface("DejaVu Sans", skia.FontStyle.Bold() if bold else skia.FontStyle()), size)


def label(c, text, x, y, size=26, bold=True, color=INK):
    c.drawString(text, x, y, font(size, bold), skia.Paint(Color=color, AntiAlias=True))


def draw_max(c, ch, pose, x, ground, sc, ctx=None):
    c.save()
    c.translate(x, ground)
    c.scale(sc, sc)
    c.translate(0, -(ch.thigh + ch.shin + 12))
    ch.draw(c, pose, ctx)
    c.restore()


def save(surf, path):
    surf.makeImageSnapshot().save(str(path), skia.kPNG)


POSES = [("front", Pose(emotion="happy", r_arm=35, r_fore=40, l_arm=-12, look=0.2)),
         ("three-quarter", Pose(turn=0.5, emotion="curious", r_arm=55, r_fore=70, r_hand="point", head=-6)),
         ("side", Pose(turn=1.0, emotion="happy", l_arm=-25, r_arm=30, l_leg=-18, r_leg=20, r_shin=25))]


def before_after(out, flat, ink):
    W, H = 1920, 1300
    surf = skia.Surface(W, H)
    c = surf.getCanvas()
    c.clear(BG)
    for row, (pkg, name) in enumerate(((flat, "before: plain SVG drawing"), (ink, "after: ink and paint"))):
        ch = CartoonCharacter(pkg)
        label(c, name, 40, 60 + row * 650, 34)
        for k, (view, pose) in enumerate(POSES):
            draw_max(c, ch, pose, 330 + k * 640, 620 + row * 650, 0.52)
            label(c, view, 260 + k * 640, 640 + row * 650, 22, False)
    save(surf, out / "before_after.png")


def closeups(out, flat, ink):
    W, H = 1920, 1080
    surf = skia.Surface(W, H)
    c = surf.getCanvas()
    c.clear(BG)
    pose = Pose(turn=0.5, emotion="happy", r_arm=80, r_fore=95, r_hand="open", head=-4)
    for k, (pkg, name) in enumerate(((flat, "before"), (ink, "after"))):
        ch = CartoonCharacter(pkg)
        c.save()
        c.clipRect(skia.Rect.MakeXYWH(k * W / 2, 0, W / 2, H))
        draw_max(c, ch, pose, k * W / 2 + 400, 2460, 2.4)
        c.restore()
        label(c, name, k * W / 2 + 30, 50, 34)
    c.drawLine(W / 2, 0, W / 2, H, skia.Paint(Color=INK, StrokeWidth=3))
    save(surf, out / "closeups.png")


def boil(out, ink):
    W, H = 1920, 760
    surf = skia.Surface(W, H)
    c = surf.getCanvas()
    c.clear(BG)
    ch = CartoonCharacter(ink)
    pose = Pose(emotion="neutral")
    for v in range(IP.BOIL_VARIANTS):
        c.save()
        c.clipRect(skia.Rect.MakeXYWH(v * W / 3, 0, W / 3, H))
        c.save()
        c.translate(v * W / 3 + W / 6, 1500)
        c.scale(1.6, 1.6)
        c.translate(0, -(ch.thigh + ch.shin + 12))
        ch.draw(c, pose, DrawContext(v * IP.BOIL_HOLD / 24, 24, "max", lambda t: pose))
        c.restore()
        c.restore()
        c.drawRect(skia.Rect.MakeXYWH(v * W / 3 + 16, H - 58, 470, 46), skia.Paint(Color=BG))
        label(c, f"boil drawing {v + 1} (frames {v * 2}-{v * 2 + 1})", v * W / 3 + 30, H - 24, 26)
    save(surf, out / "boil.png")


def background(c, W, H, ground):
    sky = skia.Paint(Shader=skia.GradientShader.MakeLinear(
        [skia.Point(0, 0), skia.Point(0, ground)], [skia.Color(170, 212, 240), skia.Color(226, 238, 236)]))
    c.drawRect(skia.Rect.MakeWH(W, ground), sky)
    hills = skia.Path()
    hills.moveTo(0, ground - 120)
    for i in range(9):
        x = W * (i + 0.5) / 8
        hills.quadTo(x - W / 16, ground - 230 + 60 * math.sin(i * 1.7), x, ground - 130 + 30 * math.cos(i))
    hills.lineTo(W, ground)
    hills.lineTo(0, ground)
    hills.close()
    c.drawPath(hills, skia.Paint(Color=skia.Color(150, 190, 150), AntiAlias=True))
    c.drawRect(skia.Rect.MakeLTRB(0, ground, W, H), skia.Paint(Color=skia.Color(126, 170, 102)))
    c.drawRect(skia.Rect.MakeLTRB(0, ground, W, ground + 8), skia.Paint(Color=skia.Color(104, 146, 84)))


def contact_shadow(c, x, ground, w):
    p = skia.Paint(AntiAlias=True, Color=skia.Color(30, 40, 30, 70),
                   MaskFilter=skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, 6))
    c.drawOval(skia.Rect.MakeLTRB(x - w, ground - 12, x + w, ground + 12), p)


def composite(out, ink):
    W, H, ground = 1920, 1080, 940
    surf = skia.Surface(W, H)
    c = surf.getCanvas()
    background(c, W, H, ground)
    ch = CartoonCharacter(ink)
    for x, pose, sc in ((620, POSES[0][1], 0.82), (1300, POSES[1][1], 0.82)):
        contact_shadow(c, x, ground + 6, 150 * sc)
        draw_max(c, ch, pose, x, ground + 6, sc)
    label(c, "ink and paint over a painted background", 40, 60, 32)
    save(surf, out / "composite.png")


def walk_video(out, ink):
    W, H, fps, ground = 1280, 720, 30, 690
    ch = CartoonCharacter(ink)
    perf = CartoonPerformer("max", [Beat(0, 1.8, "walk", "happy", x_from=-260, x_to=120, facing=0.0),
                                    Beat(1.8, 2.4, "turn", "curious", x_from=120, x_to=120, facing=1.0),
                                    Beat(2.4, 4.2, "walk", "happy", x_from=120, x_to=-200, facing=1.0)],
                            fps=fps, scale=1.0, leg=335.0, seed=2)
    path = out / "ink_walk.mp4"
    proc = subprocess.Popen([shutil.which("ffmpeg"), "-y", "-loglevel", "error", "-f", "rawvideo",
                             "-pix_fmt", "bgra", "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
                             "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "17",
                             "-movflags", "+faststart", str(path)], stdin=subprocess.PIPE)
    surf = skia.Surface(W, H)
    for i in range(int(4.2 * fps)):
        t = i / fps
        pose, x = perf.pose(t)
        c = surf.getCanvas()
        background(c, W, H, ground - 40)
        sc = 0.62
        contact_shadow(c, W / 2 + x * 1.2, ground - 34, 95)
        c.save()
        c.translate(W / 2 + x * 1.2, ground - 34)
        c.scale(sc, sc)
        c.translate(0, -(ch.thigh + ch.shin + 12))
        ch.draw(c, pose, DrawContext(t, fps, "max", lambda q: perf.pose(max(0.0, q))[0], seed=2))
        c.restore()
        proc.stdin.write(surf.makeImageSnapshot().tobytes())
    proc.stdin.close()
    proc.wait()


def measure(out):
    """Bake (cold and from the disk cache) and per-frame draw cost, one core."""
    m = A.load_character(MAX).manifest
    res = {}
    cache_dir = IP.CACHE_DIR
    tmp = out / "_perf_cache"
    shutil.rmtree(tmp, ignore_errors=True)
    IP.CACHE_DIR = str(tmp)

    def bake_all():
        pkg = A.CharacterPackage(MAX, m)
        t0 = time.perf_counter()
        n = 0
        for view in ("front", "three_quarter", "side"):
            for part in m["views"][view]["parts"]:
                pkg.art(view, "part", part)
                n += 1
            for kind, key in (("eyes", "eyes"), ("brows", "brows"), ("mouth", "mouths")):
                for name in m["face"][view][key]:
                    pkg.art(view, kind, name)
                    n += 1
        for shape in m["hands"]:
            for view in m["hands"][shape]:
                pkg.art(view, "hand", shape)
                n += 1
        return time.perf_counter() - t0, n

    res["bake_cold_s"], res["files"] = bake_all()
    res["bake_disk_cache_s"], _ = bake_all()
    IP.CACHE_DIR = cache_dir
    shutil.rmtree(tmp, ignore_errors=True)

    flat, ink = packages()

    def frame_cost(pkg, W, H, sc, n=60):
        ch = CartoonCharacter(pkg)
        perf = CartoonPerformer("max", [Beat(0, 2, "walk", "happy", x_from=-60, x_to=60, facing=0.0),
                                        Beat(2, 4, "walk", "happy", x_from=60, x_to=-60, facing=1.0)],
                                fps=30, scale=1.0, leg=335.0)
        surf = skia.Surface(W, H)
        c = surf.getCanvas()

        def frame(i):
            t = (i % 120) / 30
            pose, x = perf.pose(t)
            c.clear(BG)
            draw_max(c, ch, pose, W / 2 + x * sc, H - 60 * sc / 1.05, sc,
                     DrawContext(t, 30, "max", lambda q: perf.pose(max(0, q))[0]))
            surf.flushAndSubmit()
        for i in range(120):
            frame(i)                              # every drawing used is baked
        t0 = time.perf_counter()
        for i in range(n):
            frame(i * 2)
        return (time.perf_counter() - t0) / n * 1000

    for label_, (W, H, sc) in {"1080x1920": (1080, 1920, 1.05), "540x960": (540, 960, 0.525)}.items():
        res[f"flat_ms_{label_}"] = round(frame_cost(flat, W, H, sc), 2)
        res[f"ink_ms_{label_}"] = round(frame_cost(ink, W, H, sc), 2)
    res["bake_cold_s"] = round(res["bake_cold_s"], 2)
    res["bake_disk_cache_s"] = round(res["bake_disk_cache_s"], 3)
    res["note"] = ("Max walking (front and side views), about 1000 px tall at 1080x1920; one core; "
                   "draw times after every drawing used is baked")
    (out / "perf.json").write_text(json.dumps(res, indent=2) + "\n")
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "output" / "cartoon" / "ink"))
    ap.add_argument("--no-video", action="store_true")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    flat, ink = packages()
    before_after(out, flat, ink)
    closeups(out, flat, ink)
    boil(out, ink)
    composite(out, ink)
    if not args.no_video:
        walk_video(out, ink)
    res = measure(out)
    for k, v in res.items():
        print(f"[ink] {k}: {v}")
    print(f"[ink] wrote {out}")


if __name__ == "__main__":
    main()
