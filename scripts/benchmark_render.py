"""Benchmark the renderer stage by stage on a slice of a story.

    python scripts/benchmark_render.py                              # production size, 3 s slice
    python scripts/benchmark_render.py --mode preview --seconds 10
    python scripts/benchmark_render.py --workers 1 2 4 --out output/bench

Measures, on the same frames:
  draw         drawing frames with skia only (one process), ms per frame
  encode       libx264 encoding of raw frames only (one process), frames per second
  sequential   the full renderer with 1 worker
  parallel     the full renderer with each --workers value
  audio_mix    mixing and mastering the full soundtrack
  mux          joining segments and muxing the audio (from the renderer's timings)
and projects the time for the whole video. Writes bench.json and bench.md to --out.
A complete production render is not run here.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main(argv=None) -> int:
    import numpy as np
    import skia
    from shorts.director import Short
    from shorts.render import MODES, _x264, cpu_count, encoder_mode, render_short
    from shorts.stories import template

    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--mode", choices=list(MODES), default="production")
    ap.add_argument("--template", default="pizza_heist")
    ap.add_argument("--start", type=float, default=20.0)
    ap.add_argument("--seconds", type=float, default=3.0)
    ap.add_argument("--workers", type=int, nargs="*", default=None)
    ap.add_argument("--out", default="output/bench")
    a = ap.parse_args(argv)
    m = MODES[a.mode]
    W, H, fps = m["width"], m["height"], m["fps"]
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="bench_"))
    quiet = lambda *x: None  # noqa: E731
    t = time.time()
    short = Short(template(a.template), work_dir=work, width=W, height=H, fps=fps, voices=False,
                  log=quiet)
    build_s = time.time() - t
    f0 = int(a.start * fps)
    n = int(a.seconds * fps)
    res = {"mode": a.mode, "size": f"{W}x{H}", "fps": fps, "frames": n, "cpus": cpu_count(),
           "template": a.template, "full_frames": short.frames, "build_seconds": round(build_s, 2)}

    # draw only
    info = skia.ImageInfo.Make(W, H, skia.kRGBA_8888_ColorType, skia.kPremul_AlphaType)
    surf = skia.Surface(info)
    buf = np.empty((H, W, 4), np.uint8)
    frames = []
    t = time.time()
    for i in range(f0, f0 + n):
        short.frame(surf.getCanvas(), i / fps)
        surf.readPixels(info, buf, W * 4, 0, 0)
        if len(frames) < 30:
            frames.append(buf.tobytes())
    draw = time.time() - t
    res["draw_ms_per_frame"] = round(1000 * draw / n, 1)

    # encode only (the same frames, cycled)
    mode = encoder_mode(W, H, fps)
    t = time.time()
    p = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgba",
                          "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
                          *_x264(m["preset"], m["crf"]), "-threads", "1", str(work / "enc.mp4")],
                         stdin=subprocess.PIPE)
    for k in range(n):
        p.stdin.write(frames[k % len(frames)])
    p.stdin.close()
    p.wait()
    enc = time.time() - t
    res["encode_fps_1_thread"] = round(n / enc, 1)
    res["encoder"] = f"libx264 {m['preset']} crf {m['crf']} ({mode})"

    # full renderer
    runs = []
    for w in (a.workers or sorted({1, max(1, cpu_count() // 2), cpu_count()})):
        path = out / f"bench_w{w}.mp4"
        render_short(short, path, workers=w, start=a.start, seconds=a.seconds, log=quiet)
        r = json.loads(path.with_suffix(".json").read_text())["render"]
        runs.append({"workers": w, "frames_seconds": r["seconds"]["frames"],
                     "frames_per_second": r["fps_rendered"], "mux_seconds": r["seconds"]["mux"],
                     "audio_mix_seconds": r["seconds"]["audio_mix"],
                     "worker_rss_mb": r["worker_rss_mb"], "encoder_rss_mb": r["encoder_rss_mb"]})
        path.unlink(missing_ok=True)
        path.with_suffix(".json").unlink(missing_ok=True)
    res["runs"] = runs
    seq = next((r for r in runs if r["workers"] == 1), runs[0])
    best = max(runs, key=lambda r: r["frames_per_second"])
    res["speedup"] = round(best["frames_per_second"] / max(1e-6, seq["frames_per_second"]), 2)
    res["audio_mix_seconds"] = round(sum(r["audio_mix_seconds"] for r in runs) / len(runs), 2)
    res["projected_full_seconds"] = round(build_s + res["audio_mix_seconds"]
                                          + short.frames / best["frames_per_second"]
                                          + best["mux_seconds"] * short.frames / n, 1)
    (out / "bench.json").write_text(json.dumps(res, indent=2))
    lines = [f"# Render benchmark ({a.mode}, {W}x{H} @ {fps} fps, {res['cpus']} CPUs)", "",
             f"Slice: {a.template} {a.start:.0f}-{a.start + a.seconds:.0f} s ({n} frames).", "",
             "| Stage | Result |", "|---|---|",
             f"| Build the Short (timeline, choreography, camera) | {res['build_seconds']} s |",
             f"| Draw only (skia, 1 process) | {res['draw_ms_per_frame']} ms/frame |",
             f"| Encode only ({res['encoder']}, 1 thread) | {res['encode_fps_1_thread']} frames/s |",
             f"| Audio mix + master (full {short.duration:.1f} s) | {res['audio_mix_seconds']} s |"]
    for r in runs:
        lines.append(f"| Render, {r['workers']} worker(s) | {r['frames_per_second']} frames/s "
                     f"(mux {r['mux_seconds']} s; peak worker {r['worker_rss_mb']} MB + encoder "
                     f"{r['encoder_rss_mb']} MB) |")
    lines += [f"| Parallel speed-up | {res['speedup']}x |",
              f"| Projected full video ({short.frames} frames) | {res['projected_full_seconds']} s |"]
    (out / "bench.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
