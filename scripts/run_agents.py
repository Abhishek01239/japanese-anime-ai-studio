"""Make a Short with the free workflow agent team (see agents/team.py).

    python scripts/run_agents.py --mode preview --template last_slice
    python scripts/run_agents.py --mode production --idea "monday mornings"   # Groq writer + critic
    python scripts/run_agents.py --mode production --story my_story.json

Writes <out>/youtube_short.mp4, story.json, validation.json, agent_board.md/.json,
contact_sheet.png and render.log. Exit code 1 if the video fails validation
(with --strict, also if any agent reports a blocking problem).
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--mode", choices=["preview", "production"], default="preview")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--template", default=None, help="built-in story (last_slice, gift_swap)")
    g.add_argument("--story", default=None, help="story JSON file")
    g.add_argument("--idea", default=None, help="Groq writes a story about this (blank = it picks)")
    p.add_argument("--out", default=str(ROOT / "output"))
    p.add_argument("--workers", type=int, default=None)
    p.add_argument("--seed", type=int, default=None)
    p.add_argument("--voices", action="store_true", help="speak lines with the local TTS")
    p.add_argument("--strict", action="store_true", help="fail when any agent is blocked")
    p.add_argument("--style", choices=["stick", "cartoon"], default="stick",
                   help="stick figures (default) or cartoon puppets for cast members with a package")
    a = p.parse_args(argv)

    from agents.team import run_team
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    log_f = open(out / "render.log", "a", encoding="utf-8")

    def log(msg):
        line = f"{time.strftime('%H:%M:%S')} {msg}"
        print(line, flush=True)
        log_f.write(line + "\n")
        log_f.flush()

    template = a.template if a.template else (None if (a.idea is not None or a.story) else "last_slice")
    return run_team(out, a.mode, template, a.idea or "", a.story, a.workers, a.seed, a.strict, a.voices, log,
                    style=a.style)


if __name__ == "__main__":
    raise SystemExit(main())
