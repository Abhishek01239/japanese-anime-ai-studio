"""Render the scene and camera example: two stickmen, a table, a pizza box and a
slice; reach, grab, hold, chew with crumbs, a shocked reaction, punch and
reaction zooms, an explicit camera keyframe move and comic effects.

    python scripts/scene_example.py                       # preview, 540x960 @ 15 fps
    python scripts/scene_example.py --mode production     # 1080x1920 @ 30 fps
    python scripts/scene_example.py --out output/scene --frames-only

Writes to --out: scene_example.mp4 (unless --frames-only), contact_sheet.png,
scene_report.json (layout audit, camera keyframes, prop phases, the scene
graph order of a few frames).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

STORY = ROOT / "shorts" / "examples" / "pizza_table_scene.json"


def camera_keys():
    """A slow push-in on the box while Max opens it (explicit keyframes)."""
    return [{"t": 2.6, "focus": "Max", "zoom": 1.35},
            {"t": 4.2, "focus": "Max", "zoom": 1.7, "ease": "ease_in_out_cubic"},
            {"t": 4.9, "focus": "Max", "zoom": 1.7}]


def build(mode: str = "preview", work: Path | None = None):
    from shorts.director import Short
    w, h, fps = (540, 960, 15) if mode == "preview" else (1080, 1920, 30)
    story = json.loads(STORY.read_text(encoding="utf-8"))
    return Short(story, work_dir=work or ROOT / "output" / "scene_work", width=w, height=h, fps=fps,
                 voices=False, mode="preview", camera_keys=camera_keys(), log=lambda m: None)


def contact_sheet(short, path: Path, times):
    import skia
    tw, th = 270, 480
    cols = 4
    rows = (len(times) + cols - 1) // cols
    sheet = skia.Surface(tw * cols, th * rows)
    c = sheet.getCanvas()
    c.clear(skia.ColorWHITE)
    for i, t in enumerate(times):
        surf = skia.Surface(short.W, short.H)
        short.frame(surf.getCanvas(), t)
        img = surf.makeImageSnapshot()
        c.drawImageRect(img, skia.Rect((i % cols) * tw, (i // cols) * th,
                                       (i % cols + 1) * tw, (i // cols + 1) * th))
    sheet.makeImageSnapshot().save(str(path))


def report(short) -> dict:
    from shorts.spatial import audit
    rep = audit(short)
    slice_phases, last = [], None
    for i in range(int(short.duration * 10)):
        ph = short.world.phase("slice", i / 10)
        if ph != last:
            slice_phases.append({"t": round(i / 10, 1), "phase": ph})
            last = ph
    return {"duration": short.duration, "frames": short.frames,
            "layout": rep.summary(), "layout_problems": rep.problems(),
            "camera_keyframes": short.camera.keyframes(),
            "slice_phases": slice_phases,
            "props": [p.meta() for p in short.world],
            "draw_order": {str(t): short.draw_order(t) for t in (1.0, 11.0, 16.6)}}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--mode", choices=["preview", "production"], default="preview")
    ap.add_argument("--out", default="output/scene_example")
    ap.add_argument("--frames-only", action="store_true", help="contact sheet and report, no video")
    ap.add_argument("--workers", type=int, default=None)
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    short = build(a.mode, out / "work")
    times = [0.8, 3.2, 4.8, 6.4, 8.6, 10.2, 12.0, 13.6, 15.4, 16.6, 19.0, 22.0]
    contact_sheet(short, out / "contact_sheet.png", [t for t in times if t < short.duration])
    rep = report(short)
    (out / "scene_report.json").write_text(json.dumps(rep, indent=2), encoding="utf-8")
    print(f"scene: {short.duration:.2f}s, {short.frames} frames; layout: {rep['layout']}")
    for p in rep["layout_problems"]:
        print("  layout problem:", p)
    if not a.frames_only:
        path = short.render(out / "scene_example.mp4", workers=a.workers)
        print(f"video: {path}")
    return 1 if rep["layout_problems"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
