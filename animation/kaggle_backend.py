"""Real anime motion on a free Kaggle GPU, driven from the GitHub Actions runner.

GitHub's free runners have no GPU, and AI video models are hopeless on CPU.
Kaggle gives every verified account about 30 free GPU hours a week and can
be driven entirely from its command-line API, so the heavy step runs there:

1. The CPU animator renders one keyframe per (sub)shot: the episode's own
   background and characters, framed by the storyboard.
2. job.json (prompts, timing, settings) and the keyframes are uploaded as a
   private Kaggle dataset, and animation/kaggle/animate_kernel.py is pushed
   as a private GPU kernel that animates every shot with AnimateDiff.
3. The runner polls the kernel, downloads the clips and the orchestrator
   cuts them to the dialogue timing (scenes are assembled with the voices
   and subtitles exactly as before).

Everything is resumable: the job state lives in the checkpoint and finished
clips in the episode folder (both cached between workflow runs), so a
GitHub job that hits its time limit picks up the same Kaggle job. Shots
that Kaggle could not animate fall back to the CPU animator.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from engine.task_manager import ResumeNeeded

KERNEL_SOURCE = Path(__file__).with_name("kaggle") / "animate_kernel.py"
SUB_SHOT_SECONDS = 5.0  # longer shots are split: fresh keyframes limit drift

ACTION_TAGS = {
    "walk": "walking, dynamic pose, hair moving",
    "run": "running, motion blur, dynamic angle, hair flowing",
    "point": "pointing forward, arm raised",
    "wave": "waving hand, smile",
    "idle": "standing, breathing, hair swaying in the wind",
}
FRAMING_TAGS = {
    "close-up": "close-up, portrait, face focus",
    "medium": "upper body, cowboy shot",
    "wide": "wide shot, full body, scenery",
}
EMOTION_TAGS = {
    "happy": "smile, happy", "joyful": "laughing, happy", "excited": "excited, open mouth",
    "surprised": "surprised, wide-eyed", "shocked": "shocked, wide-eyed",
    "sad": "sad, teary eyes", "angry": "angry, v-shaped eyebrows",
    "determined": "serious, determined", "scared": "scared, sweat",
    "curious": "curious, head tilt", "warm": "gentle smile", "calm": "calm",
}
STYLE = "anime screencap, anime coloring, masterpiece, best quality, cel shading, clean lineart"
NEGATIVE = ("worst quality, low quality, lowres, blurry, 3d, realistic, photo, deformed, "
            "bad anatomy, extra limbs, text, watermark, signature, jpeg artifacts, flicker")


class KaggleUnavailable(RuntimeError):
    pass


def _cli_env() -> dict:
    """Environment for the kaggle CLI.

    Kaggle now issues API tokens ("KGAT_...") that the CLI reads from
    KAGGLE_API_TOKEN; older accounts have a key used with KAGGLE_USERNAME.
    Either can be stored in the KAGGLE_KEY secret.
    """
    env = dict(os.environ)
    key = env.get("KAGGLE_KEY", "")
    if key.startswith("KGAT_") and not env.get("KAGGLE_API_TOKEN"):
        env["KAGGLE_API_TOKEN"] = key
        env.pop("KAGGLE_KEY", None)
    return env


def kaggle_configured() -> bool:
    env = os.environ
    if env.get("KAGGLE_USERNAME") and (env.get("KAGGLE_KEY") or env.get("KAGGLE_API_TOKEN")):
        return True
    return (Path.home() / ".kaggle" / "kaggle.json").exists()


def _username() -> str:
    if os.environ.get("KAGGLE_USERNAME"):
        return os.environ["KAGGLE_USERNAME"]
    cfg = Path.home() / ".kaggle" / "kaggle.json"
    if cfg.exists():
        return json.loads(cfg.read_text())["username"]
    raise KaggleUnavailable("KAGGLE_USERNAME and KAGGLE_KEY (or KAGGLE_API_TOKEN) are not set")


class KaggleCLI:
    """Thin wrapper over the official `kaggle` command-line tool."""

    def __init__(self, exe: str = "kaggle"):
        self.exe = exe
        if shutil.which(exe) is None:
            raise KaggleUnavailable("the kaggle CLI is not installed (pip install kaggle)")

    def _run(self, *args, check=True, timeout=600) -> str:
        p = subprocess.run([self.exe, *args], capture_output=True, text=True, timeout=timeout,
                           env=_cli_env())
        out = (p.stdout or "") + (p.stderr or "")
        if check and p.returncode != 0:
            lines = [l for l in out.strip().splitlines() if l.strip()]
            # the last lines hold the actual error (e.g. a Python exception)
            raise RuntimeError(f"kaggle {' '.join(args[:2])} failed: " + " | ".join(lines[-4:])[-500:])
        return out

    def dataset_status(self, ref: str) -> str | None:
        out = self._run("datasets", "status", ref, check=False, timeout=120).strip().lower()
        if "ready" in out:
            return "ready"
        if "pending" in out or "processing" in out:
            return "pending"
        return None  # missing (404) or error

    def dataset_push(self, folder: Path, ref: str, message: str) -> None:
        if self.dataset_status(ref) is None:
            self._run("datasets", "create", "-p", str(folder), "--dir-mode", "zip", "-q")
        else:
            self._run("datasets", "version", "-p", str(folder), "-m", message,
                      "--dir-mode", "zip", "-q")

    def kernel_push(self, folder: Path) -> str:
        return self._run("kernels", "push", "-p", str(folder))

    def kernel_status(self, ref: str) -> str:
        out = self._run("kernels", "status", ref, check=False, timeout=120).lower()
        for state in ("complete", "error", "cancel", "running", "queued"):
            if state in out:
                return state
        return "unknown:" + out.strip()[-200:]

    def kernel_output(self, ref: str, dest: Path) -> None:
        dest.mkdir(parents=True, exist_ok=True)
        self._run("kernels", "output", ref, "-p", str(dest), timeout=1800)


def _scene_prompt(scene: dict, shot: dict, profiles: dict, line: dict | None) -> str:
    from characters.character_generator import _appearance_tags, _subject_tag
    present = [c for c in scene.get("characters_present") or [] if c in profiles]
    focus = shot.get("focus")
    shown = [focus] if focus in profiles and shot.get("framing") != "wide" else present
    parts = []
    if shown:
        subjects = [_subject_tag(profiles[c]["profile"]) for c in shown]
        boys, girls = subjects.count("1boy"), subjects.count("1girl")
        count = ", ".join(t for t in (f"{boys}boy{'s' if boys > 1 else ''}" if boys else "",
                                      f"{girls}girl{'s' if girls > 1 else ''}" if girls else "")
                          if t)
        parts.append(count or "1other")
        parts.append("solo" if len(shown) == 1 else "multiple characters")
        for c in shown[:2]:
            parts.append(_appearance_tags(profiles[c]["profile"]))
    parts.append(FRAMING_TAGS.get(shot.get("framing", "medium"), ""))
    parts.append(ACTION_TAGS.get(shot.get("action", "idle"), ACTION_TAGS["idle"]))
    emotion = (line or {}).get("emotion") or shot.get("emotion")
    if shown and emotion in EMOTION_TAGS:
        parts.append(EMOTION_TAGS[emotion])
    if line and line.get("speaker") in shown:
        parts.append("talking")
    parts.append(scene.get("background") or scene.get("location", ""))
    parts.extend(scene.get("effects") or [])
    parts.append(STYLE)
    return ", ".join(p for p in parts if p)


def split_shots(shots: list[dict], scene_number: int) -> list[dict]:
    """Storyboard shots -> AI sub-shots of at most SUB_SHOT_SECONDS."""
    out = []
    for i, shot in enumerate(shots):
        start, end = float(shot["start_seconds"]), float(shot["end_seconds"])
        pieces = max(1, int(-(-(end - start) // SUB_SHOT_SECONDS)))
        step = (end - start) / pieces
        for k in range(pieces):
            sub = dict(shot)
            sub["id"] = f"s{scene_number}_{i}_{k}"
            sub["start_seconds"] = round(start + k * step, 3)
            sub["end_seconds"] = round(start + (k + 1) * step, 3)
            sub["duration_seconds"] = round(step, 3)
            out.append(sub)
    return out


class AIShots:
    """Shared job building for the AnimateDiff backends (Kaggle GPU, local CPU)."""

    folder_name = "kaggle"

    def __init__(self, settings, ep_dir: Path, checkpoint, log=print):
        self.s = settings
        self.dir = Path(ep_dir) / self.folder_name
        self.clips = self.dir / "clips"
        self.clips.mkdir(parents=True, exist_ok=True)
        self.cp = checkpoint
        self.log = log

    def job_params(self) -> dict:
        return {"fps": self.s.kaggle_fps, "width": self.s.kaggle_width,
                "height": self.s.kaggle_height, "steps": self.s.kaggle_steps,
                "guidance": 7.0, "ip_adapter_scale": 0.0, "max_windows": 4,
                "mode": "v2v", "strength": self.s.ai_motion_strength}

    # -- job building -------------------------------------------------------
    def build_job(self, scene_jobs: list[dict]) -> tuple[dict, Path]:
        """scene_jobs: [{scene, timeline, duration, shots, animator, profiles}]."""
        folder = self.dir / "job"
        if folder.exists():
            shutil.rmtree(folder)
        (folder / "keyframes").mkdir(parents=True)
        params = self.job_params()
        w, h = params["width"], params["height"]
        shots_out = []
        digest = hashlib.sha256()
        for sj in scene_jobs:
            scene, timeline = sj["scene"], sj["timeline"]
            for sub in sj["sub_shots"]:
                if (self.clips / f"{sub['id']}.mp4").exists():
                    continue
                t = sub["start_seconds"] + min(0.4, sub["duration_seconds"] * 0.3)
                line = next((l for l in timeline if l["start"] <= t < l["end"]), None)
                prompt = _scene_prompt(scene, sub, sj["profiles"], line)
                seed = int(hashlib.sha256(sub["id"].encode()).hexdigest()[:8], 16) % 2 ** 31
                shot = {"id": sub["id"], "prompt": prompt,
                        "seconds": sub["duration_seconds"], "seed": seed}
                if params.get("mode") == "v2v":
                    # every frame of the shot from the CPU animator: AnimateDiff
                    # redraws them, so characters and layout cannot drift
                    fps = params["fps"]
                    count = max(1, int(round(sub["duration_seconds"] * fps)))
                    fdir = folder / "frames" / sub["id"]
                    fdir.mkdir(parents=True)
                    for i in range(count):
                        ft = sub["start_seconds"] + i / fps
                        frame = sj["animator"].render_frame(scene, timeline, ft, sj["duration"],
                                                            int(ft * self.s.fps), sj["shots"])
                        fpath = fdir / f"f{i:04d}.png"
                        frame.resize((w, h)).save(fpath)
                        if i in (0, count // 2, count - 1):
                            digest.update(fpath.read_bytes())
                    shot.update({"frames": f"frames/{sub['id']}", "count": count})
                else:
                    frame = sj["animator"].render_frame(scene, timeline, t, sj["duration"],
                                                        int(t * self.s.fps), sj["shots"])
                    key_path = folder / "keyframes" / f"{sub['id']}.png"
                    frame.resize((w, h)).save(key_path)
                    shot["keyframe"] = f"keyframes/{sub['id']}.png"
                    digest.update(key_path.read_bytes())
                shots_out.append(shot)
                digest.update(prompt.encode())
        job = {
            "control_scale": 1.0, **params,
            "base_model": self.s.kaggle_base_model,
            "motion_adapter": "guoyww/animatediff-motion-adapter-v1-5-3",
            "sparsectrl": "guoyww/animatediff-sparsectrl-rgb",
            "vae": "stabilityai/sd-vae-ft-mse",
            "negative": NEGATIVE, "shots": shots_out,
        }
        digest.update(json.dumps({k: v for k, v in job.items() if k != "shots"},
                                 sort_keys=True).encode())
        job["job_id"] = digest.hexdigest()[:16]
        (folder / "job.json").write_text(json.dumps(job, indent=2), encoding="utf-8")
        self._job_written(folder)
        return job, folder

    def _job_written(self, folder: Path) -> None:
        pass


class KaggleShots(AIShots):
    """Animate every shot of an episode on Kaggle; returns {shot id: clip path}."""

    def __init__(self, settings, ep_dir: Path, checkpoint, log=print, cli: KaggleCLI | None = None):
        super().__init__(settings, ep_dir, checkpoint, log)
        self.cli = cli or KaggleCLI()
        user = _username()
        self.dataset_ref = f"{user}/{settings.kaggle_dataset_slug}"
        self.kernel_ref = f"{user}/{settings.kaggle_kernel_slug}"

    def _job_written(self, folder: Path) -> None:
        (folder / "dataset-metadata.json").write_text(json.dumps({
            "title": self.s.kaggle_dataset_slug, "id": self.dataset_ref,
            "licenses": [{"name": "CC0-1.0"}]}), encoding="utf-8")

    def _kernel_folder(self, job_id: str) -> Path:
        folder = self.dir / "kernel"
        folder.mkdir(parents=True, exist_ok=True)
        src = KERNEL_SOURCE.read_text(encoding="utf-8")
        # the kernel refuses a stale dataset version (Kaggle mounts the latest)
        src = src.replace('EXPECTED_JOB_ID = ""', f'EXPECTED_JOB_ID = "{job_id}"', 1)
        (folder / "animate_kernel.py").write_text(src, encoding="utf-8")
        (folder / "kernel-metadata.json").write_text(json.dumps({
            "id": self.kernel_ref, "title": self.s.kaggle_kernel_slug,
            "code_file": "animate_kernel.py", "language": "python", "kernel_type": "script",
            "is_private": True, "enable_gpu": True, "enable_internet": True,
            "dataset_sources": [self.dataset_ref], "competition_sources": [],
            "kernel_sources": []}), encoding="utf-8")
        return folder

    # -- running ------------------------------------------------------------
    def _wait_dataset(self, should_stop) -> None:
        for _ in range(60):
            if self.cli.dataset_status(self.dataset_ref) == "ready":
                return
            if should_stop():
                raise ResumeNeeded("runtime budget reached while Kaggle processed the dataset")
            time.sleep(20)
        raise RuntimeError("Kaggle dataset was not ready after 20 minutes")

    def _collect(self, job_id: str) -> tuple[list, dict]:
        out = self.dir / "output"
        if out.exists():
            shutil.rmtree(out)
        self.cli.kernel_output(self.kernel_ref, out)
        status_file = next(out.rglob("status.json"), None)
        if status_file is None:
            log_file = next(out.rglob("*.log"), None)
            tail = log_file.read_text(errors="replace")[-600:] if log_file else ""
            raise RuntimeError(f"Kaggle kernel produced no status.json. Log tail: {tail}")
        status = json.loads(status_file.read_text())
        if status.get("job_id") != job_id:
            raise RuntimeError(f"Kaggle output is for job {status.get('job_id')}, not {job_id}")
        got = []
        for sid in status.get("done", []):
            clip = next(out.rglob(f"{sid}.mp4"), None)
            if clip is not None:
                shutil.copy2(clip, self.clips / f"{sid}.mp4")
                got.append(sid)
        shutil.rmtree(out, ignore_errors=True)  # clips are kept; no duplicate in the cache
        return got, status.get("failed", {})

    def run(self, scene_jobs: list[dict], should_stop=lambda: False) -> dict[str, Path]:
        state = self.cp.data.setdefault("kaggle", {})
        for _round in range(self.s.kaggle_max_rounds):
            job, folder = self.build_job(scene_jobs)
            if not job["shots"]:
                break
            job_id = job["job_id"]
            if state.get("job_id") != job_id or state.get("status") not in ("pushed",):
                if state.get("rounds", 0) >= self.s.kaggle_max_rounds:
                    self.log("Kaggle: round limit reached; the rest uses the CPU animator")
                    break
                self.log(f"Kaggle: uploading {len(job['shots'])} keyframes (job {job_id})")
                self.cli.dataset_push(folder, self.dataset_ref, f"job {job_id}")
                self._wait_dataset(should_stop)
                self.cli.kernel_push(self._kernel_folder(job_id))
                state.update({"job_id": job_id, "status": "pushed", "pushed_at": time.time(),
                              "rounds": state.get("rounds", 0) + 1})
                self.cp.save()
                self.log(f"Kaggle: GPU kernel started for {len(job['shots'])} shots")
            else:
                self.log(f"Kaggle: resuming the wait for job {job_id}")
            last = None
            while True:
                status = self.cli.kernel_status(self.kernel_ref)
                if status != last:
                    self.log(f"Kaggle kernel: {status}")
                    last = status
                if status in ("complete", "error", "cancel"):
                    break
                if should_stop():
                    raise ResumeNeeded("runtime budget reached while the Kaggle GPU kernel runs")
                time.sleep(self.s.kaggle_poll_seconds)
            state["status"] = "collected"
            self.cp.save()
            try:
                got, failed = self._collect(job_id)
            except RuntimeError as e:
                self.log(f"Kaggle: {e}")
                got, failed = [], {}
            self.log(f"Kaggle: {len(got)} clips back" +
                     (f", {len(failed)} failed: {list(failed.items())[:2]}" if failed else ""))
            if not got:
                break  # retrying an empty round would only burn GPU quota
        return {p.stem: p for p in self.clips.glob("*.mp4")}


def shot_clip_to_scene_part(clip: Path, seconds: float, settings, out: Path) -> Path:
    """Fit an AI clip to its slot: smooth to the output fps, scale up, exact length."""
    fps = settings.fps
    vf = (f"minterpolate=fps={fps}:mi_mode=blend,"
          f"scale={settings.width}:{settings.height}:flags=lanczos,"
          f"tpad=stop_mode=clone:stop_duration={seconds:.3f},setsar=1")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(clip), "-vf", vf,
                    "-t", f"{seconds:.3f}", "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-preset", "veryfast", "-r", str(fps), str(out)], check=True)
    return out


def safe_name(text: str) -> str:
    return re.sub(r"[^a-z0-9-]+", "-", text.lower()).strip("-")[:50] or "anime-studio"
