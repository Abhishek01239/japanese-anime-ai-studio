"""Cartoon vs stick performance at 1080x1920, against the architecture's §6 budget (C6).

    python scripts/cartoon/benchmark.py [--frames 40] [--template cookie_chase] [--out output/cartoon/benchmark.json]

All timings are one process on one core (the budget's unit):
- `load_s`: package load and bake (`load_character` + first draw) per character;
- `figure_ms`: one cartoon figure drawn alone at production scale (budget 12 ms);
- `stick_frame_ms` / `cartoon_frame_ms`: whole `Short.frame` calls of the same
  story, stick style vs cartoon style; `two_cartoon_frame_ms` draws both cast
  members with the cartoon package (budget: 2 x the stick frame);
- `runner_estimate_min`: 1,800 frames on a 4-core runner, from the measured
  cartoon frame, with the encoder's share taken from the stick production runs.

Frames are spread evenly over the story so walks, talks and props all count.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

import skia

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

BUDGET = {"figure_ms": 12.0, "frame_ratio": 2.0, "load_s": 3.0, "runner_min": 10.0}
ENCODE_SHARE = 0.25          # encode, mux and audio as a share of render time (stick production logs)


def _time_frames(short, times, surf):
    c = surf.getCanvas()
    short.frame(c, times[0])                 # warm: caches, glyphs, baked pictures
    out = []
    for t in times:
        t0 = time.perf_counter()
        short.frame(c, t)
        out.append((time.perf_counter() - t0) * 1000)
    return out


def _stats(ms):
    ms = sorted(ms)
    return {"mean": round(statistics.fmean(ms), 2), "median": round(statistics.median(ms), 2),
            "p95": round(ms[min(len(ms) - 1, int(len(ms) * 0.95))], 2), "max": round(ms[-1], 2)}


def figure_only(pkg: Path, n: int = 60) -> tuple[float, dict]:
    from animation.cartoon.assets import load_character
    from animation.cartoon.interfaces import DrawContext
    from animation.cartoon.puppet import CartoonCharacter
    from animation.rig2d.rig import Pose
    t0 = time.perf_counter()
    ch = CartoonCharacter(load_character(pkg))
    surf = skia.Surface(1080, 1920)
    c = surf.getCanvas()
    sc = 0.47 * 1920 / ch.standing_height

    def draw(pose, t):
        c.save()
        c.translate(540, 1500)
        c.scale(sc, sc)
        c.translate(0, -(ch.thigh + ch.shin + 12))
        ch.draw(c, pose, DrawContext(t, 30, "bench", lambda q: pose, seed=3))
        c.restore()
    draw(Pose(), 0.0)
    load = time.perf_counter() - t0
    ms = []
    for k in range(n):
        t = k / 30
        p = Pose(turn=(-0.8, -0.45, 0.0, 0.45, 0.8)[k % 5], r_arm=40 + k % 90, l_arm=-20 - k % 50,
                 emotion=("happy", "angry", "surprised", "neutral")[k % 4])
        c.clear(skia.ColorWHITE)
        t0 = time.perf_counter()
        draw(p, t)
        ms.append((time.perf_counter() - t0) * 1000)
    return load, _stats(ms)


def run(template: str = "cookie_chase", frames: int = 40, log=print) -> dict:
    from shorts.director import CARTOON_ROOT, Short
    from shorts.stories import template as story_of
    story = story_of(template)
    quiet = lambda *a: None  # noqa: E731
    surf = skia.Surface(1080, 1920)

    def short(style, cls=Short):
        return cls(story, None, ROOT / "output" / "cartoon" / "bench_work", width=1080, height=1920,
                   fps=30, voices=False, mode="production", log=quiet, style=style)

    class AllCartoon(Short):                 # both cast members with the Max package
        def _figure(self, c):
            from animation.cartoon.assets import load_character
            from animation.cartoon.puppet import CartoonCharacter
            return CartoonCharacter(load_character(CARTOON_ROOT / "max"))

    load, fig = figure_only(CARTOON_ROOT / "max")
    log(f"[bench] package load + bake {load:.2f}s; figure {fig['mean']} ms mean, {fig['p95']} ms p95")
    s_stick = short("stick")
    times = [(k + 0.5) * s_stick.duration / frames for k in range(frames)]
    res = {}
    for key, sh in (("stick_frame_ms", s_stick), ("cartoon_frame_ms", short("cartoon")),
                    ("two_cartoon_frame_ms", short("cartoon", AllCartoon))):
        res[key] = _stats(_time_frames(sh, times, surf))
        log(f"[bench] {key}: {res[key]['mean']} ms mean, {res[key]['p95']} ms p95 "
            f"({'cartoon: ' + ','.join(sorted(sh.cartoon)) if sh.cartoon else 'stick'})")
    ratio = res["two_cartoon_frame_ms"]["mean"] / res["stick_frame_ms"]["mean"]
    runner = 1800 * res["two_cartoon_frame_ms"]["mean"] / 1000 / 4 * (1 + ENCODE_SHARE) / 60
    rows = [
        {"item": "one cartoon character", "budget": "<= 12 ms", "measured": f"{fig['mean']} ms",
         "ok": fig["mean"] <= BUDGET["figure_ms"]},
        {"item": "whole frame, 2 cartoon characters", "budget": "<= 2 x stick frame",
         "measured": f"{ratio:.2f} x ({res['two_cartoon_frame_ms']['mean']} vs {res['stick_frame_ms']['mean']} ms)",
         "ok": ratio <= BUDGET["frame_ratio"]},
        {"item": "package load and bake", "budget": "<= 3 s", "measured": f"{load:.2f} s",
         "ok": load <= BUDGET["load_s"]},
        {"item": "production on a 4-core runner (estimate)", "budget": "<= 10 min",
         "measured": f"{runner:.1f} min", "ok": runner <= BUDGET["runner_min"]},
    ]
    return {"template": template, "frames_timed": frames, "size": "1080x1920", "load_s": round(load, 3),
            "figure_ms": fig, **res, "two_cartoon_ratio": round(ratio, 3),
            "runner_estimate_min": round(runner, 2), "budget": rows,
            "ok": all(r["ok"] for r in rows)}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--template", default="cookie_chase")
    p.add_argument("--frames", type=int, default=40)
    p.add_argument("--out", default=str(ROOT / "output" / "cartoon" / "benchmark.json"))
    a = p.parse_args(argv)
    rep = run(a.template, a.frames)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(rep, indent=2))
    print("\n| Item | Budget | Measured | |\n|---|---|---|---|")
    for r in rep["budget"]:
        print(f"| {r['item']} | {r['budget']} | {r['measured']} | {'ok' if r['ok'] else 'OVER'} |")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
