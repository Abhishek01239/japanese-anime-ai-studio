"""Cartoon acting and secondary motion preview (C5).

    python scripts/cartoon/acting_preview.py [--out output/cartoon/acting] [--no-video] [--portrait]

A 10 s scene with Max: he walks in, notices a gift box on a tree stump (double
take), freezes (dramatic pause), startles, tiptoes closer, reaches for it with
anticipation, grabs it, lifts it to look, the box jiggles in his hand and he
does a big surprise take.

Writes:
- acting_scene.mp4  the scene, 1280x720 @ 30 fps, with sound (footsteps, reactions,
                    music; mixed to -14 LUFS by the Shorts mixer)
- acting_scene_1080x1920.mp4  with --portrait: the same scene framed for Shorts,
                    the camera following Max
- soundtrack.wav    the mixed sound
- keyframes.png     the same moments before (C2's rig alone) and after (C5)
- smears.png        every smear frame of the scene, close up
- metrics.json      timings, smear frames, spring settle, prop contact error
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

from animation.cartoon.acting import ActingPerformer  # noqa: E402
from animation.cartoon.assets import load_character  # noqa: E402
from animation.cartoon.interfaces import DrawContext  # noqa: E402
from animation.cartoon.motion import CartoonPerformer  # noqa: E402
from animation.cartoon.props_bridge import PropEvent, PropTrack, draw_prop, grip_point  # noqa: E402
from animation.cartoon.puppet import CartoonCharacter  # noqa: E402
from animation.rig2d.actions import Beat  # noqa: E402

MAX = ROOT / "assets" / "cartoon" / "max"
W, H, FPS, DUR = 1280, 720, 30, 10.0
SC = 0.46                      # screen pixels per character unit
GROUND_PX = 650
INK = skia.Color(50, 44, 60)
BOX_SCALE = 0.55
SEED = 3

CAPTIONS = [(0.0, "walk"), (2.6, "notice: double take"), (3.7, "dramatic pause"),
            (4.2, "react: startle"), (5.1, "tiptoe closer"),
            (5.9, "pickup: anticipation, reach, hover, grip, lift"), (7.9, "inspect"),
            (8.1, "the box jiggles"), (8.5, "surprise take")]


def font(size, bold=True):
    return skia.Font(skia.Typeface("DejaVu Sans", skia.FontStyle.Bold() if bold else skia.FontStyle()), size)


def label(c, text, x, y, size=22, color=INK, bold=True):
    c.drawString(text, x, y, font(size, bold), skia.Paint(Color=color, AntiAlias=True))


# ----------------------------------------------------------------------------- scene
class Scene:
    """Max, his timeline and the gift box, all in character units (y down,
    the ground at y = G; Max's root at (x(t), 0))."""

    def __init__(self, acting: bool = True):
        self.ch = CartoonCharacter(load_character(MAX))
        ch = self.ch
        self.G = ch.thigh + ch.shin + 12
        self.acting = acting
        f = 0.8
        reach = Beat(5.9, 7.9, "pickup", "curious", x_from=40, x_to=40, facing=f, side="l",
                     target=(190, 205), hold_at=(90, 10))
        self.beats = [
            Beat(0.0, 2.6, "walk", "happy", x_from=-820, x_to=-120, facing=f),
            Beat(2.6, 3.7, "notice", "curious", x_from=-120, x_to=-120, facing=f),
            Beat(3.7, 4.2, "pause", "curious", x_from=-120, x_to=-120, facing=f),
            Beat(4.2, 5.1, "react", "curious", x_from=-120, x_to=-120, facing=f),
            Beat(5.1, 5.9, "tiptoe", "curious", x_from=-120, x_to=40, facing=f),
            reach,
            Beat(7.9, 8.5, "inspect", "curious", x_from=40, x_to=40, facing=f, side="l",
                 hold_at=(118, -140)),
            Beat(8.5, 10.0, "take", "surprised", x_from=40, x_to=40, facing=f, side="l"),
        ]
        if not acting:                               # the same story on C2's rig alone
            names = {"notice": "look", "pause": "idle", "react": "shock", "pickup": "grab",
                     "inspect": "hold", "take": "shock"}
            self.beats = [Beat(b.start, b.end, names.get(b.action, b.action), b.emotion,
                               x_from=b.x_from, x_to=b.x_to, facing=b.facing, side=b.side,
                               target=b.target, hold_at=b.hold_at) for b in self.beats]
        self.track = None
        grab = self.beats[5]
        self.t_attach = ActingPerformer.attach_time(grab) if acting else grab.start + 0.5 * (grab.end - grab.start)
        kw = dict(fps=FPS, scale=1.0, leg=ch.thigh + ch.shin, seed=SEED)
        if acting:
            self.perf = ActingPerformer("max", self.beats, grips=self._grips, rig=self.ch, **kw)
        else:
            self.perf = CartoonPerformer("max", self.beats, **kw)
        self._ctx = {}
        # the box sits where the closing hand's grip will be: contact with no gap
        gx, gy = self.hand("max", "l", self.t_attach)[:2]
        sp_grip = -40.0 * BOX_SCALE
        self.box_x, self.stump_top = gx, gy - sp_grip
        self.track = PropTrack("gift_box", self.box_x, self.stump_top, [
            PropEvent(self.t_attach, "pickup", "max", "l"),
            PropEvent(8.1, "jiggle", dur=0.55),
            PropEvent(8.95, "jiggle", dur=0.4),
        ], self.hand, scale=BOX_SCALE, floor=self.G)
        self._ctx.clear()

    def _grips(self, t):
        if self.track is not None:
            return self.track.grips("max")(t)
        return {"l"} if t >= self.t_attach else set()     # while placing the box

    def x_at(self, t):
        return self.perf.x_at(max(0.0, t)) if hasattr(self.perf, "x_at") else self.perf.pose(t)[1]

    def pose(self, t):
        return self.perf.pose(max(0.0, t))[0]

    def ctx(self, t):
        c = self._ctx.get(t)
        if c is None:
            if len(self._ctx) > 64:
                self._ctx.clear()
            extras = {"x_at": self.x_at}
            c = DrawContext(t, FPS, "max", self.pose if self.acting else self._plain, seed=SEED,
                            extras=extras)
            self._ctx[t] = c
        return c

    def _plain(self, t):
        return self.perf.pose(max(0.0, t))[0]

    def hand(self, who, side, t):
        """World grip point of a hand: (x, y, facing)."""
        pose = self.pose(t)
        j = self.ch.solve(pose)
        gx, gy = grip_point(self.ch, j, side, pose, self.ctx(t) if self.acting else None)
        return self.x_at(t) + gx, gy, 1 if pose.turn >= 0 else -1


# ----------------------------------------------------------------------------- drawing
def background(c):
    sky = skia.Paint(Shader=skia.GradientShader.MakeLinear(
        [skia.Point(0, 0), skia.Point(0, GROUND_PX)], [skia.Color(168, 210, 240), skia.Color(228, 239, 236)]))
    c.drawRect(skia.Rect.MakeWH(W, GROUND_PX), sky)
    hills = skia.Path()
    hills.moveTo(0, GROUND_PX - 110)
    for i in range(9):
        x = W * (i + 0.5) / 8
        hills.quadTo(x - W / 16, GROUND_PX - 200 + 50 * math.sin(i * 1.7), x, GROUND_PX - 120 + 25 * math.cos(i))
    hills.lineTo(W, GROUND_PX)
    hills.lineTo(0, GROUND_PX)
    hills.close()
    c.drawPath(hills, skia.Paint(Color=skia.Color(150, 190, 150), AntiAlias=True))
    c.drawRect(skia.Rect.MakeLTRB(0, GROUND_PX, W, H), skia.Paint(Color=skia.Color(126, 170, 102)))
    c.drawRect(skia.Rect.MakeLTRB(0, GROUND_PX, W, GROUND_PX + 6), skia.Paint(Color=skia.Color(104, 146, 84)))


def shadow(c, x, y, w):
    p = skia.Paint(AntiAlias=True, Color=skia.Color(30, 40, 30, 70),
                   MaskFilter=skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, 10))
    c.drawOval(skia.Rect.MakeLTRB(x - w, y - 14, x + w, y + 14), p)


def stump(c, x, top, ground):
    """A knee-high tree stump (character units)."""
    w = 70
    body = skia.Path()
    body.moveTo(x - w, top)
    body.cubicTo(x - w - 6, top + 60, x - w - 4, ground - 30, x - w - 22, ground)
    body.lineTo(x + w + 22, ground)
    body.cubicTo(x + w + 4, ground - 30, x + w + 6, top + 60, x + w, top)
    body.close()
    fill = skia.Paint(AntiAlias=True, Color=skia.Color(150, 104, 66))
    c.drawPath(body, fill)
    shade = skia.Path()
    shade.addRect(skia.Rect.MakeLTRB(x + w * 0.35, top, x + w + 30, ground))
    c.save()
    c.clipPath(body, skia.ClipOp.kIntersect, True)
    c.drawPath(shade, skia.Paint(AntiAlias=True, Color=skia.Color(120, 80, 50)))
    c.restore()
    ring = skia.Rect.MakeLTRB(x - w, top - 18, x + w, top + 18)
    c.drawOval(ring, skia.Paint(AntiAlias=True, Color=skia.Color(222, 186, 132)))
    c.drawOval(skia.Rect.MakeLTRB(x - 40, top - 9, x + 40, top + 9),
               skia.Paint(AntiAlias=True, Color=skia.Color(196, 152, 98), Style=skia.Paint.kStroke_Style,
                          StrokeWidth=3))
    ink = skia.Paint(AntiAlias=True, Color=INK, Style=skia.Paint.kStroke_Style, StrokeWidth=6,
                     StrokeJoin=skia.Paint.kRound_Join)
    c.drawPath(body, ink)
    c.drawOval(ring, ink)


def exclaim(c, x, y, k, text="!"):
    """A comic '!' that pops in with overshoot (screen pixels)."""
    if k <= 0:
        return
    s = 1.0 + 0.35 * math.sin(math.pi * min(1.0, k * 2)) * (1 if k < 0.5 else 0)
    c.save()
    c.translate(x, y)
    c.scale(s, s)
    f = font(64)
    p = skia.Paint(AntiAlias=True, Color=skia.Color(230, 70, 60))
    o = skia.Paint(AntiAlias=True, Color=skia.Color(255, 255, 255), Style=skia.Paint.kStroke_Style,
                   StrokeWidth=8, StrokeJoin=skia.Paint.kRound_Join)
    wdt = f.measureText(text)
    c.drawString(text, -wdt / 2, 0, f, o)
    c.drawString(text, -wdt / 2, 0, f, p)
    c.restore()


def camera(t):
    """Static wide shot, a slow push-in on the surprise take."""
    from animation import easing as E
    k = E.ease_in_out_cubic(max(0.0, min(1.0, (t - 8.4) / 0.9)))
    zoom = 1.0 + 0.08 * k
    cx = -170 + 200 * k                  # world x at screen centre
    return zoom, cx


def draw_frame(c, sc: Scene, t: float, captions=True):
    zoom, cx = camera(t)
    background(c)
    c.save()
    c.translate(W / 2, GROUND_PX)
    c.scale(SC * zoom, SC * zoom)
    c.translate(-cx, -sc.G)
    pose = sc.pose(t)
    ctx = sc.ctx(t) if sc.acting else None
    x = sc.x_at(t)
    st = sc.track.state(t)
    stump(c, sc.box_x, sc.stump_top, sc.G)
    shadow(c, x, sc.G, 150)
    c.save()
    c.translate(x, 0)
    sc.ch.draw(c, pose, ctx)
    c.restore()
    draw_prop(c, sc.track, t)
    if st.held:
        c.save()
        c.translate(x, 0)
        sc.ch.draw_hand(c, pose, st.side, ctx)
        c.restore()
    head = sc.ch.solve(pose)["head"]
    c.restore()
    hx = W / 2 + (x + head[0] - cx) * SC * zoom
    hy = GROUND_PX + (head[1] - sc.G - 230) * SC * zoom
    if sc.acting:
        exclaim(c, hx + 20, hy, (t - 3.2) / 0.4 if 3.2 <= t < 4.2 else 0)
        exclaim(c, hx + 20, hy - 10, (t - 8.75) / 0.4 if 8.75 <= t < 10.0 else 0, "!?")
    if captions:
        cap = [txt for s, txt in CAPTIONS if s <= t][-1]
        r = skia.Rect.MakeXYWH(20, H - 52, font(22).measureText(cap) + 28, 38)
        c.drawRoundRect(r, 10, 10, skia.Paint(AntiAlias=True, Color=skia.Color(255, 255, 255, 215)))
        label(c, cap, 34, H - 25)
        label(c, f"{t:4.1f}s", W - 90, H - 25, 20, skia.Color(70, 70, 80), False)


# ----------------------------------------------------------------------------- outputs
def sound_cues(sc: Scene) -> list[tuple[str, float, float]]:
    """(event, time, volume) for every sound of the scene, timed from the animation:
    footsteps on the solved foot plants, the rest on the acting beats."""
    from audio.cues import step_times
    cues = []
    for b in sc.beats:
        if b.action in ("walk", "tiptoe"):
            name = "step" if b.action == "walk" else "step_sneak"
            cues += [(name, t, 0.8 if name == "step" else 0.6) for t in step_times(sc.perf, b)]
    t_snap = next(b for b in sc.beats if b.action == "notice")
    react = next(b for b in sc.beats if b.action == "react")
    take = next(b for b in sc.beats if b.action == "take")
    cues += [("pop", 3.2, 0.9),                                   # the "!" of the double take
             ("whoosh", react.start + 0.12, 0.7), ("gasp", react.start + 0.18, 0.8),
             ("click", sc.t_attach, 0.9),                         # the hand closes on the box
             ("boing", 8.1, 0.7), ("boing", 8.95, 0.6),           # the box jiggles
             ("whoosh", take.start + 0.22, 0.8), ("vine_boom", 8.75, 0.7)]
    del t_snap
    return sorted(cues, key=lambda c: c[1])


def soundtrack(out: Path, sc: Scene) -> tuple[Path, dict]:
    """The scene's sound, through the Shorts mixer (ducked music, -14 LUFS, -1.5 dBTP)."""
    from audio import shorts_mixer as M
    from audio.sfx_library import SfxLibrary
    lib = SfxLibrary(allow_download=False, log=lambda *a: None)
    trig = [M.Trigger(lib.resolve(n).file, t, v * lib.resolve(n).entry.volume, 1.0, 0.0, True, n)
            for n, t, v in sound_cues(sc)]
    music, vol = lib.music("funny", seed=SEED)
    beds = [M.Bed(music, 0.0, DUR, vol - 4.0, 0.6)]
    wav = out / "soundtrack.wav"
    M.mix(trig, [], beds, DUR, wav, out / ".audio_work", lib.mix_config())
    return wav, {"sounds": len(trig), **M.loudness(wav)}


def video(out: Path, sc: Scene, wav: Path | None = None, name: str = "acting_scene.mp4") -> dict:
    path = out / name
    audio = ["-i", str(wav), "-map", "0:v", "-map", "1:a", "-c:a", "aac", "-b:a", "160k",
             "-shortest"] if wav else []
    proc = subprocess.Popen([shutil.which("ffmpeg"), "-y", "-loglevel", "error", "-f", "rawvideo",
                             "-pix_fmt", "bgra", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", *audio,
                             "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18",
                             "-movflags", "+faststart", str(path)], stdin=subprocess.PIPE)
    surf = skia.Surface(W, H)
    t0 = time.perf_counter()
    n = int(DUR * FPS)
    for i in range(n):
        c = surf.getCanvas()
        draw_frame(c, sc, i / FPS)
        proc.stdin.write(surf.makeImageSnapshot().tobytes())
    ms = (time.perf_counter() - t0) / n * 1000
    proc.stdin.close()
    proc.wait()
    return {"frames": n, f"ms_per_frame_{W}x{H}": round(ms, 1)}


def portrait(sc: Scene):
    """Reframe the module for 1080x1920 Shorts: a taller ground line, a bigger Max
    and a camera that follows him (he walks further than a portrait frame is wide)."""
    global W, H, GROUND_PX, SC, camera
    from animation import easing as E
    W, H, GROUND_PX, SC = 1080, 1920, 1500, 0.95

    def follow(t):
        k = E.ease_in_out_cubic(max(0.0, min(1.0, (t - 8.4) / 0.9)))
        return 1.0 + 0.08 * k, sc.x_at(min(max(t, 0.0), 5.9)) + 120
    camera = follow


KEYS = [(3.22, "notice: head snaps back"), (4.45, "react: recoil"), (6.6, "pickup: hover"),
        (7.25, "grip"), (8.25, "box jiggles"), (8.9, "surprise take")]


def keyframes(out: Path, before: Scene, after: Scene):
    cw, chh = 420, 470
    surf = skia.Surface(cw * len(KEYS), chh * 2 + 60)
    c = surf.getCanvas()
    c.clear(skia.Color(245, 242, 236))
    full = skia.Surface(W, H)
    for col, (t, name) in enumerate(KEYS):
        for row, sc in enumerate((before, after)):
            fc = full.getCanvas()
            draw_frame(fc, sc, t, captions=False)
            img = full.makeImageSnapshot()
            zoom, cx = camera(t)
            px = W / 2 + (sc.x_at(t) + 60 - cx) * SC * zoom
            src = skia.Rect.MakeXYWH(px - cw / 2, GROUND_PX - chh + 40, cw, chh)
            dst = skia.Rect.MakeXYWH(col * cw, 50 + row * chh, cw, chh)
            c.drawImageRect(img, src, dst, skia.SamplingOptions(skia.FilterMode.kLinear))
        label(c, f"{t:.2f}s {name}", col * cw + 12, 34, 20)
    label(c, "before: C2 rig alone", 12, 50 + 28, 20, skia.Color(150, 60, 60))
    label(c, "after: C5 acting + secondary", 12, 50 + chh + 28, 20, skia.Color(40, 110, 60))
    surf.makeImageSnapshot().save(str(out / "keyframes.png"), skia.kPNG)


def smear_frames(sc: Scene) -> list[tuple[int, list[str]]]:
    hits = []
    for i in range(int(DUR * FPS)):
        t = i / FPS
        _, sm = sc.ch.motion_state(sc.pose(t), sc.ctx(t))
        if sm:
            hits.append((i, sorted(sm)))
    return hits


def smear_sheet(out: Path, sc: Scene, hits):
    pick = hits[:12]
    if not pick:
        return
    cw, chh = 320, 380
    cols = min(6, len(pick))
    rows = (len(pick) + cols - 1) // cols
    surf = skia.Surface(cw * cols, chh * rows)
    c = surf.getCanvas()
    c.clear(skia.Color(245, 242, 236))
    full = skia.Surface(W, H)
    for k, (i, parts) in enumerate(pick):
        t = i / FPS
        fc = full.getCanvas()
        draw_frame(fc, sc, t, captions=False)
        zoom, cx = camera(t)
        px = W / 2 + (sc.x_at(t) + 40 - cx) * SC * zoom
        src = skia.Rect.MakeXYWH(px - cw / 2, GROUND_PX - chh - 20, cw, chh)
        dst = skia.Rect.MakeXYWH((k % cols) * cw, (k // cols) * chh, cw, chh)
        c.drawImageRect(full.makeImageSnapshot(), src, dst, skia.SamplingOptions(skia.FilterMode.kLinear))
        from animation.cartoon.smear import GROUP_OF
        groups = sorted({"turn" if p == "*" else GROUP_OF.get(p, p).replace("l_", "near ").replace("r_", "far ")
                         for p in parts})
        label(c, f"frame {i} ({t:.2f}s)", (k % cols) * cw + 10, (k // cols) * chh + 26, 18)
        label(c, ", ".join(groups), (k % cols) * cw + 10, (k // cols) * chh + 48, 16, bold=False)
    surf.makeImageSnapshot().save(str(out / "smears.png"), skia.kPNG)


def contact_error(sc: Scene) -> dict:
    """How far the box is from the drawn hand's grip while held, and its biggest
    jump between frames (a visual jump would show here)."""
    worst, jump, prev = 0.0, 0.0, None
    for i in range(int(DUR * FPS)):
        t = i / FPS
        st = sc.track.state(t)
        if prev is not None:
            jump = max(jump, math.dist((st.x, st.y), prev))
        prev = (st.x, st.y)
        if st.held and t > sc.t_attach + 0.2 and not any(
                j.t <= t < j.t + j.dur for j in sc.track._jiggles):
            hx, hy, _ = sc.hand("max", st.side, t)
            worst = max(worst, math.dist((st.x, st.y), (hx, hy)))
    return {"held_offset_max_units": round(worst, 3), "max_move_per_frame_units": round(jump, 1)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "output" / "cartoon" / "acting"))
    ap.add_argument("--no-video", action="store_true")
    ap.add_argument("--portrait", action="store_true", help="also render 1080x1920 for Shorts")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    after = Scene(True)
    before = Scene(False)
    m = {"scene_seconds": DUR, "fps": FPS}
    keyframes(out, before, after)
    hits = smear_frames(after)
    smear_sheet(out, after, hits)
    m["smear_frames"] = [i for i, _ in hits]
    m["smear_parts"] = {str(i): p for i, p in hits}
    m.update(contact_error(after))
    if not a.no_video:
        wav, snd = soundtrack(out, after)
        m["sound"] = snd
        m.update(video(out, after, wav))
        if a.portrait:
            portrait(after)
            m.update(video(out, after, wav, "acting_scene_1080x1920.mp4"))
    (out / "metrics.json").write_text(json.dumps(m, indent=2))
    for k, v in m.items():
        if k != "smear_parts":
            print(f"[acting] {k}: {v}")
    print(f"[acting] wrote {out}")


if __name__ == "__main__":
    main()
