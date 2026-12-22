"""Real AnimateDiff motion on the machine itself, CPU included.

When no Kaggle GPU is set up, the same AnimateDiff + SparseCtrl animation
that runs on Kaggle (animation/kaggle/animate_kernel.py) runs here instead,
in a fast few-step mode (Hyper-SD LoRA: 8 steps without a second guidance
pass, instead of 20 steps with one)
at a smaller size that is then upscaled. On a 4-core GitHub runner one
2-second window takes several minutes, so an episode spreads over a few
chained workflow runs: each finished shot is saved as a clip at once, a run
that reaches its time budget stops cleanly, and the next run continues with
the shots still missing. With an NVIDIA GPU it is many times faster.
"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from animation.kaggle_backend import KERNEL_SOURCE, AIShots
from engine.task_manager import ResumeNeeded


def gpu_present() -> bool:
    try:
        r = subprocess.run(["nvidia-smi", "-L"], capture_output=True, text=True, timeout=10)
        return r.returncode == 0 and "GPU" in r.stdout
    except Exception:
        return False


def ensure_torch(log=print) -> None:
    if importlib.util.find_spec("torch") is not None:
        return
    log("local AnimateDiff: installing PyTorch")
    cmd = [sys.executable, "-m", "pip", "install", "-q", "torch", "torchvision"]
    if not gpu_present():
        cmd += ["--index-url", "https://download.pytorch.org/whl/cpu"]
    subprocess.run(cmd, check=True)


class LocalShots(AIShots):
    """Animate every shot with AnimateDiff on this machine; {shot id: clip path}."""

    folder_name = "local_animatediff"

    def __init__(self, settings, ep_dir: Path, checkpoint, log=print, runner=None):
        super().__init__(settings, ep_dir, checkpoint, log)
        self.runner = runner or self._run_kernel

    def job_params(self) -> dict:
        s = self.s
        gpu = gpu_present()
        return {
            "fps": s.local_ad_fps,
            "width": s.kaggle_width if gpu else s.local_ad_width,
            "height": s.kaggle_height if gpu else s.local_ad_height,
            "steps": s.local_ad_steps, "guidance": s.local_ad_guidance,
            "scheduler": "fast", "ip_adapter_scale": 0.0, "max_windows": 4,
            "mode": "v2v", "strength": s.ai_motion_strength,
            # seconds one 16-frame window takes; the kernel will not start a
            # shot it cannot finish inside the run's time budget
            "window_seconds_estimate": 60 if gpu else s.local_ad_window_seconds,
        }

    def _run_kernel(self, folder: Path, seconds_left: float) -> int:
        env = dict(os.environ, JOB_DIR=str(folder), OUT_DIR=str(self.dir),
                   MAX_SECONDS=str(int(seconds_left)))
        proc = subprocess.Popen([sys.executable, str(KERNEL_SOURCE)], env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        for line in proc.stdout:
            line = line.rstrip()
            if line.startswith("[") or "Error" in line:
                self.log(f"AnimateDiff: {line}")
        return proc.wait()

    def run(self, scene_jobs: list[dict], seconds_left) -> dict[str, Path]:
        job, folder = self.build_job(scene_jobs)
        todo = len(job["shots"])
        if todo:
            ensure_torch(self.log)
            est = job["window_seconds_estimate"]
            self.log(f"local AnimateDiff: {todo} shots to animate at "
                     f"{job['width']}x{job['height']} ({job['steps']} steps, about "
                     f"{est // 60} min per 2-second window)")
            budget = seconds_left() - 600  # keep time for assembly and the cache save
            if budget < est * 2:
                raise ResumeNeeded("not enough time left in this run for AI animation")
            t0 = time.time()
            rc = self.runner(folder, budget)
            status_file = self.dir / "status.json"
            status = json.loads(status_file.read_text()) if status_file.exists() else {}
            failed = status.get("failed") or {}
            remaining = [s["id"] for s in job["shots"]
                         if not (self.clips / f"{s['id']}.mp4").exists()]
            self.log(f"local AnimateDiff: {todo - len(remaining)} shots done in "
                     f"{(time.time() - t0) / 60:.0f} min, {len(remaining)} left"
                     + (f", {len(failed)} failed: {list(failed.items())[:2]}" if failed else "")
                     + (f" (exit {rc})" if rc else ""))
            unfinished = [r for r in remaining if r not in failed]
            if unfinished and rc == 0:
                # stopped by the time budget: the next run animates the rest
                raise ResumeNeeded(f"{len(unfinished)} shots still to animate")
        return {p.stem: p for p in self.clips.glob("*.mp4")}
