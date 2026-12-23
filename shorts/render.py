"""Parallel frame rendering and final encode for a Short.

    parent: build the Short once (voices, timeline, camera) and mix the soundtrack
    fork N workers (they inherit the built Short, so nothing is pickled)
    each worker renders a contiguous batch of frames straight into its own
      H.264 segment (libx264 -preset medium -crf 20, yuv420p, fixed frame rate)
    failed batches are retried (up to `retries` times) with a fresh encoder
    segments are joined with the concat demuxer (-c copy, no re-encode) and
      muxed with the AAC soundtrack; +faststart moves the index to the front
    the temporary segments are deleted (unless keep_temp)

Every frame is a pure function of its time (the camera, props and acting are
pre-computed), so the result does not depend on the number of workers.
"""
from __future__ import annotations

import json
import multiprocessing as mp
import os
import shutil
import subprocess
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import skia

MODES = {"preview": {"width": 540, "height": 960, "fps": 15},
         "production": {"width": 1080, "height": 1920, "fps": 30}}
X264 = ["-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
        "-profile:v", "high"]

_SHORT = None          # set in the parent before forking; workers read it


def default_workers() -> int:
    n = os.cpu_count() or 2
    return max(1, min(n, int(os.environ.get("RENDER_WORKERS", n))))


def _render_batch(index: int, start: int, end: int, seg_path: str, threads: int) -> dict:
    short = _SHORT
    W, H, fps = short.W, short.H, short.fps
    t0 = time.time()
    proc = subprocess.Popen(
        ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x{H}",
         "-r", str(fps), "-i", "-", *X264, "-threads", str(threads), "-g", str(fps * 2),
         "-r", str(fps), "-an", seg_path], stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    info = skia.ImageInfo.Make(W, H, skia.kRGBA_8888_ColorType, skia.kPremul_AlphaType)
    surf = skia.Surface(info)
    buf = np.empty((H, W, 4), np.uint8)
    try:
        for i in range(start, end):
            short.frame(surf.getCanvas(), i / fps)
            surf.readPixels(info, buf, W * 4, 0, 0)
            proc.stdin.write(buf.tobytes())
    finally:
        proc.stdin.close()
    err = proc.stderr.read().decode(errors="replace")
    if proc.wait() != 0:
        raise RuntimeError(f"segment {index} encode failed: {err[-400:]}")
    return {"index": index, "frames": end - start, "seconds": time.time() - t0}


def _batches(n_frames: int, workers: int, per_batch: int | None) -> list[tuple[int, int]]:
    size = per_batch or max(30, -(-n_frames // (workers * 3)))   # ~3 batches per worker
    return [(a, min(n_frames, a + size)) for a in range(0, n_frames, size)]


def render_short(short, out_path, workers: int | None = None, retries: int = 2,
                 per_batch: int | None = None, keep_temp: bool = False, log=print,
                 metadata: dict | None = None) -> Path:
    global _SHORT
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    work = short.work / "render"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    workers = workers or default_workers()
    n = short.frames
    t_start = time.time()
    log(f"[render] {short.W}x{short.H} {short.fps} fps, {n} frames "
        f"({short.duration:.2f}s), {workers} workers")
    wav = work / "soundtrack.wav"
    stats = short.soundtrack(wav)
    log(f"[render] soundtrack mixed (measured {stats['measured'].get('input_i')} LUFS "
        f"before normalisation)")
    _SHORT = short
    batches = _batches(n, workers, per_batch)
    segs = [work / f"seg_{i:04d}.mp4" for i in range(len(batches))]
    threads = max(1, (os.cpu_count() or 2) // workers)
    done, attempts = set(), {i: 0 for i in range(len(batches))}
    ctx = mp.get_context("fork")
    rendered = 0
    while len(done) < len(batches):
        todo = [i for i in range(len(batches)) if i not in done]
        failed = []
        if workers == 1:
            for i in todo:
                try:
                    _render_batch(i, *batches[i], str(segs[i]), threads)
                    done.add(i)
                    rendered += batches[i][1] - batches[i][0]
                    log(f"[render] {rendered}/{n} frames ({time.time() - t_start:.0f}s)")
                except Exception as e:  # noqa: BLE001
                    failed.append((i, e))
        else:
            with ProcessPoolExecutor(max_workers=workers, mp_context=ctx) as pool:
                futs = {pool.submit(_render_batch, i, *batches[i], str(segs[i]), threads): i
                        for i in todo}
                for f in as_completed(futs):
                    i = futs[f]
                    try:
                        f.result()
                        done.add(i)
                        rendered += batches[i][1] - batches[i][0]
                        log(f"[render] {rendered}/{n} frames ({time.time() - t_start:.0f}s)")
                    except Exception as e:  # noqa: BLE001
                        failed.append((i, e))
        for i, e in failed:
            attempts[i] += 1
            log(f"[render] batch {i} failed (attempt {attempts[i]}): {e}")
            if attempts[i] > retries:
                raise RuntimeError(f"batch {i} failed after {retries} retries: {e}")
    concat = work / "segments.txt"
    concat.write_text("".join(f"file '{s.name}'\n" for s in segs))
    meta = metadata or {}
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(concat),
           "-i", str(wav), "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy",
           "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
           "-t", f"{n / short.fps:.6f}", "-movflags", "+faststart"]
    for k, v in (("title", meta.get("title") or short.skit["title"]),
                 ("comment", meta.get("comment", "stickman shorts engine"))):
        cmd += ["-metadata", f"{k}={v}"]
    subprocess.run(cmd + [str(out_path)], check=True)
    (out_path.with_suffix(".json")).write_text(json.dumps(
        {**short.metadata(), "audio": {k: v for k, v in stats.items() if k != "graph"},
         "render_seconds": round(time.time() - t_start, 1), "workers": workers}, indent=2))
    if not keep_temp:
        shutil.rmtree(work, ignore_errors=True)
    log(f"[render] wrote {out_path} in {time.time() - t_start:.0f}s")
    return out_path
