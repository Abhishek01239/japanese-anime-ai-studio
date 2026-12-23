"""Validate a rendered Short with ffprobe.

    python scripts/validate_video.py output/youtube_short.mp4                 # production rules
    python scripts/validate_video.py out.mp4 --mode preview
    python scripts/validate_video.py out.mp4 --frames 1800 --loudness

Prints a JSON report; exit code 1 if any check fails.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("video")
    p.add_argument("--mode", choices=["preview", "production"], default="production")
    p.add_argument("--frames", type=int, default=None, help="exact frame count expected")
    p.add_argument("--loudness", action="store_true", help="also measure EBU R128 loudness")
    args = p.parse_args(argv)
    from shorts.render import MODES
    from shorts.validate import check
    m = MODES[args.mode]
    prod = args.mode == "production"
    rep = check(args.video, m["width"], m["height"], m["fps"], frames=args.frames,
                min_seconds=55 if prod else None, max_seconds=60 if prod else None,
                loudness=args.loudness)
    print(json.dumps(rep, indent=2))
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
