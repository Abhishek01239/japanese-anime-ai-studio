"""CLI entry point: python main.py [--demo] [--resume] [--episode-key KEY]"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config.settings import load_settings
from engine.orchestrator import Orchestrator


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Japanese Anime AI Studio")
    p.add_argument("--demo", action="store_true", help="demo mode: no API keys needed")
    p.add_argument("--resume", action="store_true", help="resume from checkpoint")
    p.add_argument("--episode-key", default=None)
    p.add_argument("--config", default=None)
    p.add_argument("--genre", default=None)
    p.add_argument("--duration", type=int, default=None, help="episode seconds")
    p.add_argument("--scenes", type=int, default=None)
    p.add_argument("--width", type=int, default=None)
    p.add_argument("--height", type=int, default=None)
    p.add_argument("--fps", type=int, default=None)
    p.add_argument("--backend", default=None, choices=["cpu", "kaggle", "blender", "opentoonz"])
    p.add_argument("--max-runtime-seconds", type=int, default=None)
    p.add_argument("--publish", action="store_true")
    args = p.parse_args(argv)

    overrides = {"demo_mode": True if args.demo else None,
                 "genre": args.genre,
                 "episode_duration_seconds": args.duration,
                 "num_scenes": args.scenes,
                 "width": args.width, "height": args.height, "fps": args.fps,
                 "animation_backend": args.backend,
                 "runtime_limit_seconds": args.max_runtime_seconds,
                 "auto_publish": True if args.publish else None}
    settings = load_settings(args.config, overrides)
    episode_key = args.episode_key
    if args.resume and not episode_key:
        import subprocess
        out = subprocess.run([sys.executable, "scripts/resume_latest.py"],
                             capture_output=True, text=True)
        episode_key = out.stdout.strip() or None
        if not episode_key:
            print("nothing resumable found")
            return 0
    episode_key = episode_key or (
        "demo-episode" if settings.demo_mode
        # minute precision: continuous runs can start several episodes a day
        else f"episode-{datetime.now(timezone.utc):%Y%m%d-%H%M}-{settings.genre}")
    result = Orchestrator(settings, episode_key).run()
    print(json.dumps(result, indent=2, default=str))
    return 0 if result["status"] in ("completed", "resumable") else 1


if __name__ == "__main__":
    raise SystemExit(main())
