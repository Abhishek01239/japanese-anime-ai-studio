"""CLI entry point: python main.py [--demo] [--resume] [--episode-key KEY]"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config.settings import load_settings, read_story_file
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
    p.add_argument("--backend", default=None, choices=["rig2d", "cpu", "local", "kaggle", "blender", "opentoonz"])
    p.add_argument("--max-runtime-seconds", type=int, default=None)
    p.add_argument("--publish", action="store_true")
    p.add_argument("--story", default=None,
                   help="your own story: story JSON, or plain text (needs GROQ_API_KEY)")
    p.add_argument("--story-file", default=None,
                   help="file holding story JSON (see AGENTS.md) or plain story text")
    args = p.parse_args(argv)

    overrides = {"demo_mode": True if args.demo else None,
                 "genre": args.genre,
                 "episode_duration_seconds": args.duration,
                 "num_scenes": args.scenes,
                 "width": args.width, "height": args.height, "fps": args.fps,
                 "animation_backend": args.backend,
                 "runtime_limit_seconds": args.max_runtime_seconds,
                 "auto_publish": True if args.publish else None,
                 "story_input": (read_story_file(args.story_file) if args.story_file
                                 else args.story)}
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
    now = datetime.now(timezone.utc)
    if not episode_key:
        if settings.story_input:
            # "story-" keys mark a story someone gave; continuous production
            # does not follow such an episode with a new original one
            episode_key = f"story-{now:%Y%m%d-%H%M}"
        elif settings.demo_mode:
            episode_key = "demo-episode"
        else:
            # minute precision: continuous runs can start several episodes a day
            episode_key = f"episode-{now:%Y%m%d-%H%M}-{settings.genre}"
    result = Orchestrator(settings, episode_key).run()
    print(json.dumps(result, indent=2, default=str))
    return 0 if result["status"] in ("completed", "resumable") else 1


if __name__ == "__main__":
    raise SystemExit(main())
