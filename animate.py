"""One command from a fresh clone to a finished anime episode.

Made for AI agents that were handed only this repository's link:

    python animate.py                                  # original story (or the example)
    python animate.py --story-file stories/my_story.json
    python animate.py --story "A shy girl finds a talking fox at a shrine..."
    python animate.py --quality preview                # quick check in minutes

It installs what is missing (Python packages, and ffmpeg when it can), picks
the best quality this machine can do in reasonable time, runs the whole
pipeline and prints where the MP4 is. Read AGENTS.md for the story format.

Quality:
  full     (default) SDXL anime characters and painted backgrounds, every shot
           redrawn as AI anime motion with AnimateDiff. Fast on an NVIDIA GPU;
           on a CPU it works too but takes many hours (it checkpoints: run
           again with --resume after any stop). Downloads ~13 GB of models.
  preview  quick procedural art and the CPU puppet animator, minutes anywhere
Full quality animates every shot with AnimateDiff: on a free Kaggle GPU when
KAGGLE_USERNAME and KAGGLE_KEY are set, otherwise on this machine (a fast
few-step mode that also works on a CPU, just slowly). Preview uses the quick
CPU puppet animator.
"""
from __future__ import annotations

import argparse
import glob
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EXAMPLE = ROOT / "stories" / "example_story.json"
NEEDED_MODULES = ["requests", "PIL", "numpy", "cv2", "soundfile", "onnxruntime", "kokoro_onnx"]


def say(msg: str) -> None:
    print(f"[animate] {msg}", flush=True)


def has_gpu() -> bool:
    if not shutil.which("nvidia-smi"):
        return False
    try:
        r = subprocess.run(["nvidia-smi", "-L"], capture_output=True, text=True, timeout=10)
        return r.returncode == 0 and "GPU" in r.stdout
    except Exception:
        return False


def ensure_ffmpeg() -> None:
    if shutil.which("ffmpeg"):
        return
    say("ffmpeg is missing; trying to install it")
    cmds = []
    if shutil.which("apt-get"):
        sudo = [] if os.geteuid() == 0 else (["sudo"] if shutil.which("sudo") else None)
        if sudo is not None:
            cmds = [sudo + ["apt-get", "update", "-qq"],
                    sudo + ["apt-get", "install", "-y", "-qq", "ffmpeg", "espeak-ng"]]
    elif shutil.which("brew"):
        cmds = [["brew", "install", "ffmpeg", "espeak-ng"]]
    elif shutil.which("conda"):
        cmds = [["conda", "install", "-y", "-c", "conda-forge", "ffmpeg"]]
    for c in cmds:
        subprocess.run(c, check=False)
    if not shutil.which("ffmpeg"):
        sys.exit("[animate] ffmpeg is required and could not be installed here. "
                 "Install it (https://ffmpeg.org/download.html) and run again.")


def ensure_python_packages() -> None:
    missing = [m for m in NEEDED_MODULES if importlib.util.find_spec(m) is None]
    if not missing:
        return
    say(f"installing Python packages (missing: {', '.join(missing)})")
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-r",
                    str(ROOT / "requirements.txt")], check=True)


def comfyui_up(url: str = "http://127.0.0.1:8188") -> bool:
    import urllib.request
    try:
        with urllib.request.urlopen(url + "/system_stats", timeout=5) as r:
            return r.status == 200
    except Exception:
        return False


def start_comfyui() -> bool:
    if comfyui_up():
        return True
    say("setting up ComfyUI and the anime models (first time: a few GB to download)")
    r = subprocess.run(["bash", str(ROOT / "scripts" / "setup_comfyui_cpu.sh")], cwd=ROOT)
    return r.returncode == 0 and comfyui_up()


def pick_story(args) -> tuple[list[str], str]:
    if args.story_file:
        return ["--story-file", args.story_file], f"story file {args.story_file}"
    if args.story:
        return ["--story", args.story], "the story given with --story"
    if os.environ.get("GROQ_API_KEY"):
        return [], "an original story written by Groq"
    return ["--story-file", str(EXAMPLE)], (
        "the example story (no story given and no GROQ_API_KEY; write your own "
        "story JSON as AGENTS.md shows and pass --story-file)")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--story", default=None, help="story text or story JSON")
    p.add_argument("--story-file", default=None, help="file with story JSON or text")
    p.add_argument("--quality", choices=["full", "preview", "auto"], default="full",
                   help="auto = full on a GPU, preview otherwise")
    p.add_argument("--genre", default=None)
    p.add_argument("--resume", action="store_true", help="continue the last unfinished run")
    args = p.parse_args(argv)
    os.chdir(ROOT)

    if args.story_file and not Path(args.story_file).is_file():
        sys.exit(f"[animate] no such story file: {args.story_file}")

    ensure_ffmpeg()
    ensure_python_packages()

    gpu = has_gpu()
    quality = args.quality if args.quality != "auto" else ("full" if gpu else "preview")
    say(f"GPU: {'yes' if gpu else 'no'}; quality: {quality}")

    env = os.environ
    if quality == "full":
        if not gpu:
            say("no GPU: full quality on a CPU takes many hours (characters ~1 h each, "
                "animation ~5 min per 2 s of video). Progress is saved; after any stop "
                "run again with --resume. Use --quality preview for a quick check.")
        if start_comfyui():
            env["COMFYUI_MODE"] = "cpu_actions"
            env["COMFYUI_URL"] = "http://127.0.0.1:8188"
            subprocess.run([sys.executable, "scripts/download_aux_models.py"], check=False)
        else:
            say("ComfyUI could not start; falling back to preview art")
            quality = "preview"
    if quality == "preview":
        env["COMFYUI_MODE"] = "off"

    kaggle = bool(env.get("KAGGLE_USERNAME") and env.get("KAGGLE_KEY"))
    if quality == "preview":
        env["ANIMATION_BACKEND"] = "cpu"
        say("animation: quick CPU puppet animator (use --quality full for AnimateDiff)")
    else:
        env["ANIMATION_BACKEND"] = "kaggle" if kaggle else "local"
        say("animation: AnimateDiff " + ("on a free Kaggle GPU" if kaggle else
            "on this machine" + ("" if gpu else " (CPU: hours; it resumes with --resume)")))

    run_args = ["--resume"] if args.resume else []
    if not args.resume:
        story_args, what = pick_story(args)
        say(f"story: {what}")
        run_args += story_args
    if args.genre:
        run_args += ["--genre", args.genre]
    if quality == "preview":
        run_args += ["--width", "1280", "--height", "720"]

    from engine.main import main as run_pipeline
    from config.settings import load_settings
    from scripts.chain_resume import find_resumable
    rc = run_pipeline(run_args)
    # each run stops itself after ~5.5 h (the GitHub Actions limit) and saves its
    # progress; on this machine just carry on until the episode is finished
    for _ in range(30):
        _, unfinished = find_resumable(load_settings().work_dir)
        if rc != 0 or unfinished is None:
            break
        say(f"continuing {unfinished['episode_key']} from its last checkpoint")
        rc = run_pipeline(["--resume", "--episode-key", unfinished["episode_key"]]
                          + (["--width", "1280", "--height", "720"]
                             if quality == "preview" else []))

    videos = sorted(glob.glob("data/production/*/output/*.mp4"), key=os.path.getmtime)
    if rc == 0 and videos:
        say(f"done: {Path(videos[-1]).resolve()}")
    elif rc == 0:
        say("the run stopped before the video (time budget); run again with --resume")
    else:
        say("the run failed; see data/production/<episode>/production.log")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
