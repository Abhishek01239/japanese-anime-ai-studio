"""Animate storyboard shots on a free Kaggle GPU (runs inside a Kaggle kernel).

The GitHub Actions runner has no GPU, so it uploads a job (job.json plus one
keyframe per shot, rendered by the CPU animator with the episode's
characters and backgrounds) as a private Kaggle dataset and pushes this file
as a GPU kernel. Each shot is animated with AnimateDiff:

* SparseCtrl RGB holds the first frame to the keyframe, so characters,
  outfits, layout and background stay those of the episode.
* An anime SD1.5 checkpoint redraws everything in one consistent anime
  screencap style (no pasted-cutout look) with real motion: hair, cloth,
  bodies, camera.
* Shots longer than one 16-frame window are chained: each window starts
  from the last frame of the previous one.

Clips are written to /kaggle/working/clips/<shot id>.mp4 at the job fps,
and status.json lists finished shots after every shot, so a kernel that
runs out of time still returns everything it finished.

This file only depends on the job directory; for a local smoke test run
it with JOB_DIR, OUT_DIR and small JOB_OVERRIDES on CPU.
"""
from __future__ import annotations

import json
import math
import os
import subprocess
import sys
import time
from pathlib import Path

START = time.time()
JOB_DIR = Path(os.environ.get("JOB_DIR") or next(
    (p.parent for p in Path("/kaggle/input").rglob("job.json")), Path("/kaggle/input")))
OUT_DIR = Path(os.environ.get("OUT_DIR", "/kaggle/working"))
MAX_SECONDS = float(os.environ.get("MAX_SECONDS", 11 * 3600))  # Kaggle stops GPU kernels at 12h
WINDOW = 16  # AnimateDiff context length
EXPECTED_JOB_ID = ""  # filled in by the runner when it pushes this kernel


def log(msg: str) -> None:
    print(f"[{time.time() - START:7.0f}s] {msg}", flush=True)


def ensure_packages() -> None:
    try:
        import diffusers  # noqa: F401
        import imageio_ffmpeg  # noqa: F401
        from diffusers import AnimateDiffSparseControlNetPipeline  # noqa: F401
    except ImportError:
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "diffusers>=0.32",
                        "accelerate", "imageio-ffmpeg"], check=True)


def load_pipeline(job: dict):
    import torch
    from diffusers import AnimateDiffSparseControlNetPipeline, DPMSolverMultistepScheduler
    from diffusers.models import AutoencoderKL, MotionAdapter, SparseControlNetModel

    cuda = torch.cuda.is_available()
    dtype = torch.float16 if cuda else torch.float32
    variant = "fp16" if cuda else None
    log(f"device: {'cuda ' + torch.cuda.get_device_name(0) if cuda else 'cpu'}")
    adapter = MotionAdapter.from_pretrained(job["motion_adapter"], torch_dtype=dtype,
                                            variant=variant)
    control = SparseControlNetModel.from_pretrained(job["sparsectrl"], torch_dtype=dtype,
                                                    variant=variant)
    vae = AutoencoderKL.from_pretrained(job["vae"], torch_dtype=dtype)
    pipe = AnimateDiffSparseControlNetPipeline.from_pretrained(
        job["base_model"], motion_adapter=adapter, controlnet=control, vae=vae,
        torch_dtype=dtype)
    pipe.scheduler = DPMSolverMultistepScheduler.from_config(
        pipe.scheduler.config, beta_schedule="linear", algorithm_type="dpmsolver++",
        use_karras_sigmas=True)
    if job.get("ip_adapter_scale", 0) > 0:
        pipe.load_ip_adapter("h94/IP-Adapter", subfolder="models",
                             weight_name="ip-adapter_sd15.safetensors")
        pipe.set_ip_adapter_scale(job["ip_adapter_scale"])
    if hasattr(pipe.vae, "enable_slicing"):
        pipe.vae.enable_slicing()  # decode frames one by one: less GPU memory
    return pipe.to("cuda" if cuda else "cpu"), cuda


def write_clip(frames, path: Path, fps: int) -> None:
    import imageio_ffmpeg
    import numpy as np
    w, h = frames[0].size
    tmp = path.with_suffix(".tmp.mp4")
    proc = subprocess.Popen(
        [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-v", "error", "-f", "rawvideo",
         "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps), "-i", "-",
         "-c:v", "libx264", "-crf", "12", "-preset", "medium", "-pix_fmt", "yuv420p",
         str(tmp)], stdin=subprocess.PIPE)
    for f in frames:
        proc.stdin.write(np.asarray(f.convert("RGB")).tobytes())
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError(f"ffmpeg failed for {path.name}")
    tmp.replace(path)


def animate_shot(pipe, cuda: bool, job: dict, shot: dict, budget_left) -> list:
    import torch
    from PIL import Image
    w, h, fps = job["width"], job["height"], job["fps"]
    key = Image.open(JOB_DIR / shot["keyframe"]).convert("RGB").resize((w, h), Image.LANCZOS)
    needed = max(WINDOW, int(math.ceil(shot["seconds"] * fps)))
    windows = 1 + max(0, math.ceil((needed - WINDOW) / (WINDOW - 1)))
    windows = min(windows, job.get("max_windows", 6))
    frames: list = []
    start = key
    for i in range(windows):
        if i and budget_left() < job.get("window_seconds_estimate", 120):
            break  # keep what we have; the runner holds the last frame for the rest
        gen = torch.Generator("cuda" if cuda else "cpu").manual_seed(shot["seed"] + i)
        kwargs = {}
        if job.get("ip_adapter_scale", 0) > 0:
            kwargs["ip_adapter_image"] = key
        out = pipe(prompt=shot["prompt"], negative_prompt=job["negative"],
                   width=w, height=h, num_frames=WINDOW,
                   num_inference_steps=job["steps"], guidance_scale=job["guidance"],
                   conditioning_frames=start, controlnet_frame_indices=[0],
                   controlnet_conditioning_scale=job.get("control_scale", 1.0),
                   generator=gen, **kwargs).frames[0]
        frames.extend(out if i == 0 else out[1:])  # chained windows share a frame
        start = out[-1]
    return frames


def main() -> None:
    job = json.loads((JOB_DIR / "job.json").read_text())
    job.update(json.loads(os.environ.get("JOB_OVERRIDES", "{}")))
    if EXPECTED_JOB_ID and job["job_id"] != EXPECTED_JOB_ID:
        # Kaggle mounted an older dataset version: fail loudly, never animate the wrong job
        raise SystemExit(f"stale job {job['job_id']}, expected {EXPECTED_JOB_ID}")
    clips = OUT_DIR / "clips"
    clips.mkdir(parents=True, exist_ok=True)
    status_path = OUT_DIR / "status.json"
    status = {"job_id": job["job_id"], "done": [], "failed": {}, "finished": False}

    def save_status():
        status_path.write_text(json.dumps(status, indent=2))

    save_status()
    ensure_packages()
    pipe, cuda = load_pipeline(job)
    budget_left = lambda: MAX_SECONDS - (time.time() - START)  # noqa: E731
    for n, shot in enumerate(job["shots"], 1):
        if budget_left() < job.get("window_seconds_estimate", 120) * 1.5:
            log("time budget reached; stopping early")
            break
        t0 = time.time()
        try:
            frames = animate_shot(pipe, cuda, job, shot, budget_left)
            write_clip(frames, clips / f"{shot['id']}.mp4", job["fps"])
            status["done"].append(shot["id"])
            log(f"shot {n}/{len(job['shots'])} {shot['id']}: {len(frames)} frames "
                f"in {time.time() - t0:.0f}s")
        except Exception as e:  # one bad shot must not lose the others
            status["failed"][shot["id"]] = str(e)[:300]
            log(f"shot {shot['id']} failed: {e}")
            if cuda:
                import torch
                torch.cuda.empty_cache()
        save_status()
    status["finished"] = len(status["done"]) + len(status["failed"]) == len(job["shots"])
    save_status()
    log(f"done: {len(status['done'])} clips, {len(status['failed'])} failed")


if __name__ == "__main__":
    main()
