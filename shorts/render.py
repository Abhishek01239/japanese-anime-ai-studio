"""Parallel frame rendering and final encode for a Short.

    parent: build the Short once (voices, timeline, camera), mix the soundtrack,
      plan the frame range into batches that cover it exactly once
    fork N workers (they inherit the built Short, so nothing is pickled); N comes
      from the usable CPUs (affinity and cgroup quota) and is capped by memory
    backend "segments" (default): each worker renders a contiguous batch and pipes
      raw RGBA straight into its own H.264 segment (nothing is kept in RAM or on
      disk as images)
    backend "frames": each worker writes numbered PNG files to disk
      (frame_000000.png …), validated, then encoded in one ffmpeg pass
    failed batches are retried (up to `retries` times); if a worker process dies
      (for example out of memory) the pool is rebuilt with half the workers
    every batch is checked (frame indices, frame count, size) before the join;
      segments are joined with the concat demuxer (-c copy, no re-encode) and muxed
      with the AAC soundtrack; +faststart moves the index to the front
    the result is validated with ffprobe (frames, size, codecs, A/V duration)
    the temporary files are deleted (unless keep_temp), on failure too

Every frame is a pure function of its time (camera, props and acting are
pre-computed), so the result does not depend on the number of workers.
"""
from __future__ import annotations

import json
import multiprocessing as mp
import os
import resource
import shutil
import struct
import subprocess
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import skia

X264 = ["-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
        "-profile:v", "high"]
MODES = {"preview": {"width": 540, "height": 960, "fps": 15, "preset": "veryfast", "crf": 23},
         "production": {"width": 1080, "height": 1920, "fps": 30, "preset": "medium", "crf": 20}}
BACKENDS = ("segments", "frames")
MIN_TAIL = 8           # frames: a shorter last batch is merged into the one before it
PNG_SIG = b"\x89PNG\r\n\x1a\n"

_SHORT = None          # set in the parent before forking; workers read it


class RenderError(RuntimeError):
    pass


# --------------------------------------------------------------------------- resources
def cpu_count() -> int:
    """CPUs this process may really use: affinity mask, then the cgroup CPU quota."""
    try:
        n = len(os.sched_getaffinity(0))
    except (AttributeError, OSError):
        n = os.cpu_count() or 1
    try:
        quota, period = Path("/sys/fs/cgroup/cpu.max").read_text().split()[:2]
        if quota != "max":
            n = min(n, max(1, int(int(quota) / int(period))))
    except (OSError, ValueError):
        pass
    return max(1, n)


def available_memory_mb() -> int:
    """Memory available to new processes (MemAvailable, capped by the cgroup limit)."""
    avail = None
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemAvailable:"):
                avail = int(line.split()[1]) // 1024
    except OSError:
        pass
    try:
        lim = Path("/sys/fs/cgroup/memory.max").read_text().strip()
        used = int(Path("/sys/fs/cgroup/memory.current").read_text().strip())
        if lim != "max":
            room = (int(lim) - used) // (1024 * 1024)
            avail = room if avail is None else min(avail, room)
    except (OSError, ValueError):
        pass
    return avail if avail is not None else 4096


def worker_memory_mb(width: int, height: int, backend: str = "segments", threads: int = 1) -> int:
    """Estimated peak memory of one worker and its encoder, scaled by frame area.

    Measured at 1080x1920 (pizza_heist): a forked worker peaks at about 90 MB of its
    own (the built Short is shared with the parent copy-on-write); its libx264
    -preset medium encoder at 140 / 207 / 336 MB with 1 / 2 / 4 threads (VmHWM),
    about 75 + 65 per thread. 50 MB margin."""
    area = width * height / (1080 * 1920)
    enc = 0 if backend == "frames" else (80 + 65 * max(1, threads)) * area
    return int(60 + 60 * area + enc + 50)


def default_workers() -> int:
    n = cpu_count()
    return max(1, min(n, int(os.environ.get("RENDER_WORKERS", n))))


def plan_workers(requested: int | None, width: int, height: int, backend: str = "segments",
                 max_memory_mb: int | None = None, log=print) -> int:
    """Workers to use: the request (or the usable CPUs), capped so their estimated
    memory fits in 80 % of what is available (or `max_memory_mb`)."""
    want = requested or default_workers()
    budget = max_memory_mb or int(available_memory_mb() * 0.8)
    per = worker_memory_mb(width, height, backend, max(1, cpu_count() // want))
    cap = max(1, budget // per)
    if cap < want:
        log(f"[render] memory: {budget} MB allows {cap} workers of ~{per} MB (asked for {want})")
    return max(1, min(want, cap))


def encoder_mode(width: int, height: int, fps: int) -> str:
    """'preview' (fast encode) for preview-sized or lower renders, else 'production'."""
    p = MODES["preview"]
    return "preview" if width * height <= p["width"] * p["height"] and fps <= p["fps"] else "production"


# --------------------------------------------------------------------------- batches
def _batches(n_frames: int, workers: int, per_batch: int | None, start: int = 0) -> list[tuple[int, int]]:
    """Contiguous [a, b) frame ranges covering start .. start + n_frames exactly once."""
    size = per_batch or max(10, -(-n_frames // (workers * 3)))   # ~3 batches per worker
    end = start + n_frames
    out = [(a, min(end, a + size)) for a in range(start, end, size)]
    # a tail of a few frames is encoded without B-frames, so its decode timestamps lack
    # the delay of the other segments; joined, that leaves a DTS jump and ffprobe
    # reports a wrong average frame rate. Fold such a tail into the batch before it.
    if len(out) > 1 and out[-1][1] - out[-1][0] < MIN_TAIL:
        out[-2:] = [(out[-2][0], end)]
    return out


def check_plan(batches: list[tuple[int, int]], first: int, last: int) -> None:
    """Raise if the batches miss or repeat a frame of [first, last)."""
    cur = first
    for a, b in batches:
        if a != cur or b <= a:
            raise RenderError(f"batch plan broken at frame {cur}: next batch is [{a}, {b})")
        cur = b
    if cur != last:
        raise RenderError(f"batch plan ends at frame {cur}, expected {last}")


@dataclass
class Job:
    index: int
    start: int
    end: int
    path: str                    # segment file, or frame folder for the frames backend
    backend: str = "segments"
    threads: int = 1
    preset: str = "medium"
    crf: int = 20
    fail: str = ""               # test hook: "raise" or "crash" on this attempt


def _x264(preset: str, crf: int) -> list[str]:
    # crf 0 is lossless, which libx264 allows only in the High 4:4:4 profile (tests use it
    # to compare decoded pixels exactly)
    return ["-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-pix_fmt", "yuv420p",
            "-profile:v", "high444" if crf == 0 else "high"]


def _render_batch(job: Job) -> dict:
    short = _SHORT
    W, H, fps = short.W, short.H, short.fps
    t0 = time.time()
    if job.fail == "crash":
        os._exit(3)                                   # simulate a worker dying (e.g. OOM kill)
    info = skia.ImageInfo.Make(W, H, skia.kRGBA_8888_ColorType, skia.kPremul_AlphaType)
    surf = skia.Surface(info)
    buf = np.empty((H, W, 4), np.uint8)
    frames = []
    draw = enc = 0.0
    if job.backend == "frames":
        out = Path(job.path)
        out.mkdir(parents=True, exist_ok=True)
        for i in range(job.start, job.end):
            if job.fail == "raise" and i == job.start + (job.end - job.start) // 2:
                raise RenderError(f"injected failure in batch {job.index} at frame {i}")
            a = time.time()
            short.frame(surf.getCanvas(), i / fps)
            b = time.time()
            surf.makeImageSnapshot().save(str(out / f"frame_{i:06d}.png"), skia.kPNG)
            enc += time.time() - b
            draw += b - a
            frames.append(i)
        children = 0
    else:
        proc = subprocess.Popen(
            ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x{H}",
             "-r", str(fps), "-i", "-", *_x264(job.preset, job.crf), "-threads", str(job.threads),
             "-g", str(fps * 2), "-an", job.path], stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            for i in range(job.start, job.end):
                if job.fail == "raise" and i == job.start + (job.end - job.start) // 2:
                    raise RenderError(f"injected failure in batch {job.index} at frame {i}")
                a = time.time()
                short.frame(surf.getCanvas(), i / fps)
                surf.readPixels(info, buf, W * 4, 0, 0)
                b = time.time()
                proc.stdin.write(buf.tobytes())
                enc += time.time() - b
                draw += b - a
                frames.append(i)
            children = _vm_hwm_mb(proc.pid)            # the encoder's own peak, before EOF
        except BaseException:
            proc.kill()
            proc.wait()
            raise
        finally:
            if proc.stdin and not proc.stdin.closed:
                proc.stdin.close()
        err = proc.stderr.read().decode(errors="replace")
        if proc.wait() != 0:
            raise RenderError(f"segment {job.index} encode failed: {err[-400:]}")
    return {"index": job.index, "frames": frames, "seconds": time.time() - t0,
            "draw_seconds": draw, "encode_wait_seconds": enc,
            "worker_rss_mb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024,
            "encoder_rss_mb": children}


def _vm_hwm_mb(pid: int) -> int:
    """Peak resident memory of a running process (VmHWM; it resets at exec, so for the
    encoder it measures ffmpeg itself, not the forked copy of the worker)."""
    try:
        for line in Path(f"/proc/{pid}/status").read_text().splitlines():
            if line.startswith("VmHWM:"):
                return int(line.split()[1]) // 1024
    except (OSError, ValueError):
        pass
    return 0


# --------------------------------------------------------------------------- validation
def png_size(path: Path) -> tuple[int, int] | None:
    """(width, height) of a complete PNG file, or None if it is not one."""
    try:
        with open(path, "rb") as f:
            head = f.read(24)
            if len(head) < 24 or head[:8] != PNG_SIG or head[12:16] != b"IHDR":
                return None
            f.seek(-12, 2)
            if f.read(12)[4:8] != b"IEND":
                return None
            return struct.unpack(">II", head[16:24])
    except OSError:
        return None


def validate_frames(folder: Path, first: int, last: int, width: int, height: int) -> list[str]:
    """Problems with a numbered frame folder: missing, extra or misnamed files, bad PNGs,
    wrong sizes."""
    problems = []
    want = {f"frame_{i:06d}.png" for i in range(first, last)}
    have = {p.name for p in folder.iterdir()} if folder.exists() else set()
    missing = sorted(want - have)
    extra = sorted(have - want)
    if missing:
        problems.append(f"{len(missing)} missing frames (first {missing[0]})")
    if extra:
        problems.append(f"{len(extra)} unexpected files (first {extra[0]})")
    for name in sorted(want & have):
        size = png_size(folder / name)
        if size is None:
            problems.append(f"{name} is not a valid PNG")
        elif size != (width, height):
            problems.append(f"{name} is {size[0]}x{size[1]}, expected {width}x{height}")
    return problems


def probe_segment(path: Path) -> dict:
    out = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v:0",
                          "-show_entries", "stream=width,height,nb_read_packets,codec_name",
                          "-of", "json", str(path)], capture_output=True, text=True)
    s = (json.loads(out.stdout or "{}").get("streams") or [{}])[0]
    return {"width": s.get("width"), "height": s.get("height"), "codec": s.get("codec_name"),
            "frames": int(s.get("nb_read_packets") or 0)}


def validate_segment(path: Path, frames: int, width: int, height: int) -> list[str]:
    if not path.exists() or path.stat().st_size == 0:
        return [f"{path.name} is missing or empty"]
    p = probe_segment(path)
    probs = []
    if p["frames"] != frames:
        probs.append(f"{path.name} has {p['frames']} frames, expected {frames}")
    if (p["width"], p["height"]) != (width, height):
        probs.append(f"{path.name} is {p['width']}x{p['height']}, expected {width}x{height}")
    if p["codec"] != "h264":
        probs.append(f"{path.name} codec {p['codec']}")
    return probs


# --------------------------------------------------------------------------- render
@dataclass
class RenderStats:
    workers: int = 0
    backend: str = "segments"
    frames: int = 0
    batches: int = 0
    retries: int = 0
    pool_rebuilds: int = 0
    seconds: dict = field(default_factory=dict)
    batch_seconds: list = field(default_factory=list)
    worker_rss_mb: int = 0
    encoder_rss_mb: int = 0


def render_short(short, out_path, workers: int | None = None, retries: int = 2,
                 per_batch: int | None = None, keep_temp: bool = False, log=print,
                 metadata: dict | None = None, backend: str = "segments",
                 start: float = 0.0, seconds: float | None = None,
                 preset: str | None = None, crf: int | None = None,
                 max_memory_mb: int | None = None, validate: bool = True,
                 inject: dict | None = None) -> Path:
    """Render `short` to an MP4 (see the module docstring).

    start / seconds pick a part of the video (default: all of it); preset / crf
    override the mode's encoder settings (production: medium / 20, preview:
    veryfast / 23); `inject` = {batch index: ["raise" | "crash", ...]} makes those
    attempts fail (tests)."""
    global _SHORT
    if backend not in BACKENDS:
        raise ValueError(f"backend must be one of {BACKENDS}")
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    work = short.work / "render"
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    mode = encoder_mode(short.W, short.H, short.fps)
    preset = preset or MODES[mode]["preset"]
    crf = crf if crf is not None else MODES[mode]["crf"]
    fps = short.fps
    f0 = max(0, min(short.frames - 1, int(round(start * fps))))
    f1 = short.frames if seconds is None else min(short.frames, f0 + max(1, int(round(seconds * fps))))
    n = f1 - f0
    workers = plan_workers(workers, short.W, short.H, backend, max_memory_mb, log)
    st = RenderStats(workers=workers, backend=backend, frames=n)
    t_start = time.time()
    log(f"[render] {short.W}x{short.H} {fps} fps, frames {f0}-{f1 - 1} ({n}, {n / fps:.2f}s), "
        f"{workers} workers, {backend}, x264 {preset} crf {crf}")
    try:
        # audio
        t = time.time()
        wav = work / "soundtrack.wav"
        stats = short.soundtrack(wav)
        st.seconds["audio_mix"] = round(time.time() - t, 2)
        fin = stats.get("final") or {}
        log(f"[render] soundtrack mixed in {st.seconds['audio_mix']}s "
            f"({fin.get('integrated', '?')} LUFS, {fin.get('true_peak', '?')} dBTP)")
        # frames
        _SHORT = short
        batches = _batches(n, workers, per_batch, f0)
        check_plan(batches, f0, f1)
        st.batches = len(batches)
        paths = [work / (f"seg_{i:04d}.mp4" if backend == "segments" else "frames")
                 for i in range(len(batches))]
        threads = max(1, cpu_count() // workers)
        attempts = {i: 0 for i in range(len(batches))}
        results: dict[int, dict] = {}
        t = time.time()
        pool_workers = workers
        while len(results) < len(batches):
            todo = [i for i in range(len(batches)) if i not in results]
            jobs = []
            for i in todo:
                fail = ""
                plan = (inject or {}).get(i) or []
                if attempts[i] < len(plan):
                    fail = plan[attempts[i]]
                jobs.append(Job(i, *batches[i], str(paths[i]), backend, threads, preset, crf, fail))
            failed, broken = _run_jobs(jobs, pool_workers, results, n, t_start, t, log,
                                       in_process=workers == 1 and not st.pool_rebuilds)
            for i, e in failed:
                attempts[i] += 1
                st.retries += 1
                log(f"[render] batch {i} [{batches[i][0]}, {batches[i][1]}) failed "
                    f"(attempt {attempts[i]}): {e}")
                if attempts[i] > retries:
                    raise RenderError(f"batch {i} failed after {retries} retries: {e}")
                if backend == "segments":
                    Path(paths[i]).unlink(missing_ok=True)
                else:
                    for k in range(*batches[i]):
                        (Path(paths[i]) / f"frame_{k:06d}.png").unlink(missing_ok=True)
            if broken:
                pool_workers = max(1, pool_workers // 2)
                st.pool_rebuilds += 1          # later rounds stay in a process pool (isolated)
                log(f"[render] a worker died; retrying with {pool_workers} workers")
        st.seconds["frames"] = round(time.time() - t, 2)
        # every frame exactly once, every batch valid
        seen = sorted(k for r in results.values() for k in r["frames"])
        if seen != list(range(f0, f1)):
            dup = len(seen) - len(set(seen))
            raise RenderError(f"frame bookkeeping: {len(set(range(f0, f1)) - set(seen))} missing, "
                              f"{dup} duplicated")
        t = time.time()
        problems = []
        if backend == "segments":
            for i, (a, b) in enumerate(batches):
                problems += validate_segment(paths[i], b - a, short.W, short.H)
        else:
            problems += validate_frames(work / "frames", f0, f1, short.W, short.H)
        if problems:
            raise RenderError("frame validation failed: " + "; ".join(problems[:5]))
        st.seconds["validate_frames"] = round(time.time() - t, 2)
        st.batch_seconds = [round(results[i]["seconds"], 2) for i in range(len(batches))]
        st.worker_rss_mb = max(r["worker_rss_mb"] for r in results.values())
        st.encoder_rss_mb = max(r["encoder_rss_mb"] for r in results.values())
        draw = sum(r["draw_seconds"] for r in results.values())
        st.seconds["draw_cpu"] = round(draw, 2)
        st.seconds["encode_wait_cpu"] = round(sum(r["encode_wait_seconds"] for r in results.values()), 2)
        # join + mux
        t = time.time()
        _mux(short, backend, work, paths, wav, f0, n, out_path, preset, crf, metadata)
        st.seconds["mux"] = round(time.time() - t, 2)
        # validate the MP4
        report = None
        if validate:
            from shorts.validate import check
            t = time.time()
            report = check(out_path, short.W, short.H, fps, frames=n)
            st.seconds["validate_mp4"] = round(time.time() - t, 2)
            if not report["ok"]:
                raise RenderError("output validation failed: " + "; ".join(report["problems"]))
        st.seconds["total"] = round(time.time() - t_start, 2)
        meta = {**short.metadata(), "audio": {k: v for k, v in stats.items() if k != "graph"},
                "render": {**st.__dict__, "start_frame": f0, "end_frame": f1, "preset": preset,
                           "crf": crf, "fps_rendered": round(n / max(1e-6, st.seconds["frames"]), 2)},
                "render_seconds": st.seconds["total"], "workers": workers}
        if report is not None:
            meta["validation"] = report
        out_path.with_suffix(".json").write_text(json.dumps(meta, indent=2))
        log(f"[render] wrote {out_path} in {st.seconds['total']:.0f}s "
            f"({meta['render']['fps_rendered']} frames/s, {st.retries} retries)")
        return out_path
    finally:
        _SHORT = None
        if not keep_temp:
            shutil.rmtree(work, ignore_errors=True)


def _run_jobs(jobs: list[Job], workers: int, results: dict, total: int, t_start: float,
              t_frames: float, log, in_process: bool = False) -> tuple[list, bool]:
    """Run jobs; record results; return (failed [(index, error)], whether the pool broke)."""
    failed, broken = [], False

    def progress(r):
        results[r["index"]] = r
        done = sum(len(x["frames"]) for x in results.values())
        rate = done / max(1e-6, time.time() - t_frames)
        eta = (total - done) / max(1e-6, rate)
        log(f"[render] {done}/{total} frames ({100 * done // max(1, total)}%), "
            f"{rate:.1f} frames/s, ETA {eta:.0f}s")
    if in_process:
        for j in jobs:
            if j.fail == "crash":                       # no process to lose in-process
                failed.append((j.index, RenderError("injected crash")))
                broken = True
                continue
            try:
                progress(_render_batch(j))
            except Exception as e:  # noqa: BLE001
                failed.append((j.index, e))
        return failed, broken
    ctx = mp.get_context("fork")
    with ProcessPoolExecutor(max_workers=workers, mp_context=ctx) as pool:
        futs = {pool.submit(_render_batch, j): j.index for j in jobs}
        for f in as_completed(futs):
            i = futs[f]
            try:
                progress(f.result())
            except BrokenProcessPool as e:
                failed.append((i, e))
                broken = True
            except Exception as e:  # noqa: BLE001
                failed.append((i, e))
    return failed, broken


def _mux(short, backend, work, paths, wav, f0, n, out_path, preset, crf, metadata):
    fps = short.fps
    dur = f"{n / fps:.6f}"
    meta = metadata or {}
    if backend == "segments":
        concat = work / "segments.txt"
        concat.write_text("".join(f"file '{Path(p).name}'\n" for p in paths))
        video_in = ["-f", "concat", "-safe", "0", "-i", str(concat)]
        vcodec = ["-c:v", "copy"]
    else:
        video_in = ["-framerate", str(fps), "-start_number", str(f0), "-i",
                    str(work / "frames" / "frame_%06d.png")]
        vcodec = _x264(preset, crf) + ["-g", str(fps * 2), "-r", str(fps)]
    cmd = ["ffmpeg", "-y", "-v", "error", *video_in,
           "-ss", f"{f0 / fps:.6f}", "-t", dur, "-i", str(wav),
           "-map", "0:v:0", "-map", "1:a:0", *vcodec,
           "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
           "-t", dur, "-movflags", "+faststart"]
    for k, v in (("title", meta.get("title") or short.skit["title"]),
                 ("comment", meta.get("comment", "stickman shorts engine"))):
        cmd += ["-metadata", f"{k}={v}"]
    r = subprocess.run(cmd + [str(out_path)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RenderError(f"mux failed: {r.stderr[-600:]}")
