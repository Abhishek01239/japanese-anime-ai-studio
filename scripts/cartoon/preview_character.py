"""Preview a cartoon character through the production path (C6).

    python scripts/cartoon/preview_character.py max [--no-clip] [--no-voice] [--workers N]

Writes to `output/cartoon/<id>/`:
- `turnaround.png`: front, three-quarter, side and the mirrored views;
- `expressions.png`: every expression in `animation.cartoon.face.EXPRESSIONS`;
- `visemes.png`: the ten Preston Blair mouths, each from a one-phoneme speech track;
- `hands.png`: every hand drawing in `interfaces.HAND_SHAPES`;
- `test_clip.mp4`: a 10 s voiced clip at 540x960, 15 fps (idle, walk, a spoken
  Kokoro line, point, fist, wave), made by `shorts.director.Short(style="cartoon")`
  and the normal renderer, exactly as a story would be.

Every sheet is drawn by `CartoonCharacter.draw` (C2-C5: puppet, faces,
lip-sync, acting, ink and paint), not by the art preview of C1, so it shows
what a render shows. Without Kokoro (or with --no-voice) the line is silent and
the mouth flaps from the rig.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import skia

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from animation.cartoon.assets import load_character  # noqa: E402
from animation.cartoon.face import EXPRESSIONS  # noqa: E402
from animation.cartoon.interfaces import HAND_SHAPES, DrawContext, LipSyncTrack, PhonemeTiming  # noqa: E402
from animation.cartoon.lipsync import PHONEME_VISEME  # noqa: E402
from animation.cartoon.puppet import CartoonCharacter  # noqa: E402
from animation.rig2d.rig import Pose  # noqa: E402

BG = skia.Color(246, 244, 238)
INK = skia.Color(60, 54, 70)
VIEWS = [("front", 0.0), ("three quarter", 0.45), ("side", 0.8),
         ("three quarter, mirrored", -0.45), ("side, mirrored", -0.8)]
VISEMES = ["rest", "MBP", "FV", "AI", "E", "O", "U", "WQ", "L", "etc"]


def ctx_for(name: str, t: float = 0.0, speech=None, **extras) -> DrawContext:
    return DrawContext(t, 15, name, lambda q: Pose(), speech=speech, seed=7, extras=extras)


def _font(size):
    return skia.Font(skia.Typeface("DejaVu Sans", skia.FontStyle.Bold()), size)


def label(canvas, s, x, y, size=22):
    canvas.drawSimpleText(s, x, y, _font(size), skia.Paint(AntiAlias=True, Color=INK))


def figure_cell(canvas, ch, pose, ctx, cx, top, height, focus="body", width=None):
    """Draw the figure so its body (or head, or right hand) fills a cell of the given
    height, clipped to the cell."""
    j = ch.solve(pose)
    canvas.save()
    w = width or height
    canvas.clipRect(skia.Rect(cx - w / 2, top, cx + w / 2, top + height))
    if focus == "hand":
        hx, hy = j["r_wrist"]
        k = height / (ch.head_r * 1.6)
        canvas.translate(cx, top + height * 0.4)
        canvas.scale(k, k)
        canvas.translate(-hx, -hy)
    elif focus == "head":
        hx, hy = j["head"]
        k = height / (ch.head_r * 3.2)
        canvas.translate(cx, top + height * 0.52)
        canvas.scale(k, k)
        canvas.translate(-hx, -hy)
    else:
        k = height / (ch.standing_height * 1.08)
        ground = ch.thigh + ch.shin + 12
        canvas.translate(cx, top + height * 0.97)
        canvas.scale(k, k)
        canvas.translate(0, -ground)
    ch.draw(canvas, pose, ctx)
    canvas.restore()


def sheet(cells, cols, cw, ch_, title, draw, out: Path):
    rows = -(-len(cells) // cols)
    W, H = cols * cw, rows * ch_ + 70
    surf = skia.Surface(W, H)
    c = surf.getCanvas()
    c.clear(BG)
    label(c, title, 24, 44, 30)
    for k, cell in enumerate(cells):
        x0, y0 = (k % cols) * cw, 70 + (k // cols) * ch_
        draw(c, cell, x0, y0)
    surf.makeImageSnapshot().save(str(out), skia.kPNG)
    return out


def turnaround(ch, name, out):
    def draw(c, cell, x0, y0):
        title, turn = cell
        figure_cell(c, ch, Pose(turn=turn), ctx_for(name), x0 + 160, y0 + 10, 560)
        label(c, title, x0 + 16, y0 + 600, 20)
    return sheet(VIEWS, 5, 320, 630, f"{name}: turnaround (production puppet)", draw,
                 out / "turnaround.png")


def expressions(ch, name, out):
    names = list(EXPRESSIONS)

    def draw(c, emo, x0, y0):
        for i, turn in enumerate((0.0, 0.45)):
            figure_cell(c, ch, Pose(turn=turn, emotion=emo), ctx_for(name, emotion=emo),
                        x0 + 75 + i * 150, y0 + 6, 200, focus="head", width=146)
        label(c, emo, x0 + 16, y0 + 232, 20)
    return sheet(names, 4, 300, 250, f"{name}: expressions (front, three quarter)", draw,
                 out / "expressions.png")


def _phoneme_for(viseme):
    return next((ph for ph, v in PHONEME_VISEME.items() if v == viseme), None)


def visemes(ch, name, out):
    def draw(c, vis, x0, y0):
        ph = _phoneme_for(vis)
        track = None
        if ph is not None:              # one long phoneme: the mouth holds that viseme
            track = LipSyncTrack(name, 0.0, 1.0, (PhonemeTiming(ph, 0.0, 1.0),))
        for i, turn in enumerate((0.0, 0.45)):
            figure_cell(c, ch, Pose(turn=turn), ctx_for(name, 0.5, track),
                        x0 + 75 + i * 150, y0 + 6, 200, focus="head", width=146)
        label(c, vis + (f"  /{ph}/" if ph else ""), x0 + 16, y0 + 232, 20)
    return sheet(VISEMES, 5, 300, 250, f"{name}: visemes from a speech track", draw,
                 out / "visemes.png")


def hands(ch, name, out):
    shapes = list(HAND_SHAPES)

    def draw(c, shape, x0, y0):
        for i, turn in enumerate((0.0, 0.8)):
            p = Pose(turn=turn, r_arm=60, r_fore=20)
            p.r_hand = shape
            grip = ("r",) if shape == "grip" else ()
            figure_cell(c, ch, p, ctx_for(name, grip=grip), x0 + 75 + i * 150, y0 + 6, 200,
                        focus="hand", width=146)
        label(c, shape, x0 + 16, y0 + 232, 20)
    return sheet(shapes, 4, 300, 250, f"{name}: hand drawings (right hand, front and side)", draw,
                 out / "hands.png")


def clip_story(name: str) -> dict:
    """10 s: idle, walk, a spoken line, point, fist (angry), wave."""
    b = lambda act, s, acts, **kw: {"act": act, "seconds": s, "camera": kw.get("camera", "wide"),  # noqa: E731
                                     "focus": name, "caption": kw.get("caption", ""),
                                     "caption_style": "pop", "transition": "smooth",
                                     "sfx": [], "vfx": [], "actions": acts}
    a = lambda do, emo="neutral", **kw: {"who": name, "do": do, "emotion": emo, **kw}  # noqa: E731
    return {"title": f"{name} test clip", "location": "kitchen",
            "characters": [{"name": name, "asset": name.lower()}],
            "beats": [b("hook", 1.2, [a("idle", "happy")]),
                      b("escalation", 2.0, [a("walk", "neutral", to="table")]),
                      b("escalation", 2.8, [a("talk", "excited", say="Hi! I'm Max, and this is my kitchen.")],
                        camera="medium"),
                      b("subplot", 1.3, [a("point", "determined")]),
                      b("climax", 1.3, [a("angry", "angry")]),
                      b("outro", 1.4, [a("wave", "happy")])]}


def test_clip(name, out, voice=True, workers=None, log=print):
    from shorts.director import Short
    from shorts.render import MODES
    settings = None
    if voice:
        from config.settings import load_settings
        settings = load_settings()
    m = MODES["preview"]
    short = Short(clip_story(name), settings, out / "clip_work", width=m["width"], height=m["height"],
                  fps=m["fps"], voices=voice, mode="preview", log=log, style="cartoon",
                  duration_range=(9.5, 10.5))
    video = short.render(out / "test_clip.mp4", workers=workers, log=log)
    meta = short.metadata()
    meta["speech_tracks"] = [{"start": round(t.start, 2), "end": round(t.end, 2),
                              "phonemes": len(t.timings)} for t in short.speech]
    return video, meta


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("id", help="package id under assets/cartoon/")
    p.add_argument("--out", default=None, help="default output/cartoon/<id>")
    p.add_argument("--no-clip", action="store_true", help="sheets only")
    p.add_argument("--no-voice", action="store_true", help="silent clip (no Kokoro)")
    p.add_argument("--workers", type=int, default=None)
    a = p.parse_args(argv)
    pkg = ROOT / "assets" / "cartoon" / a.id
    if not (pkg / "character.json").exists():
        print(f"no package at {pkg}", file=sys.stderr)
        return 2
    out = Path(a.out) if a.out else ROOT / "output" / "cartoon" / a.id
    out.mkdir(parents=True, exist_ok=True)
    ch = CartoonCharacter(load_character(pkg))
    name = ch.package.manifest.get("name", a.id.title())
    t0 = time.time()
    files = [turnaround(ch, name, out), expressions(ch, name, out), visemes(ch, name, out),
             hands(ch, name, out)]
    print(f"[preview] sheets in {time.time() - t0:.1f}s: " + ", ".join(f.name for f in files))
    if not a.no_clip:
        video, meta = test_clip(name, out, voice=not a.no_voice, workers=a.workers)
        (out / "test_clip.json").write_text(json.dumps(meta, indent=2))
        print(f"[preview] clip {video} ({meta['duration']} s, speech tracks {meta['speech_tracks']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
