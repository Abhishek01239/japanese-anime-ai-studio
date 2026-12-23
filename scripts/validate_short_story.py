"""Check a story JSON file before rendering it.

    python scripts/validate_short_story.py my_story.json            # schema + semantic checks
    python scripts/validate_short_story.py --template pizza_heist --timeline out.json
    python scripts/validate_short_story.py --write-schema           # refresh schemas/story.schema.json

Prints every problem and the pacing report; exit code 1 when there are problems.
--timeline writes the compiled, frame-indexed event list (30 fps).
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("story", nargs="?")
    p.add_argument("--template")
    p.add_argument("--mode", choices=["draft", "preview", "production"], default="production")
    p.add_argument("--fps", type=int, default=30)
    p.add_argument("--timeline", help="write the compiled event list here")
    p.add_argument("--write-schema", action="store_true")
    a = p.parse_args(argv)
    from shorts.skit import _clean
    from shorts.stories import template
    from shorts.story_schema import check_story, write_schema
    from shorts.timeline import TimelineError, compile_story, pacing_report
    if a.write_schema:
        print(f"wrote {write_schema()}")
        if not (a.story or a.template):
            return 0
    if a.template:
        story = template(a.template)
    elif a.story:
        story = json.loads(Path(a.story).read_text(encoding="utf-8"))
    else:
        p.error("give a story file or --template")
    problems = check_story(story)
    if problems:
        print("PROBLEMS:")
        for x in problems:
            print("  -", x)
        return 1
    try:
        tl = compile_story(copy.deepcopy(_clean(story)), a.fps, mode=a.mode if a.mode != "draft" else "preview")
    except TimelineError as e:
        print("PROBLEMS:")
        for x in e.problems:
            print("  -", x)
        return 1
    rep = pacing_report(tl)
    print(f"OK: {tl.duration:.2f}s, {tl.frames} frames @ {a.fps} fps, {len(tl.beats)} beats, "
          f"{len(tl.actions)} actions, {len(tl.captions)} captions, {len(tl.sounds)} sounds, {len(tl.vfx)} vfx")
    for act, (s, e) in rep["acts"].items():
        print(f"  {act:<10} {s:6.2f} - {e:6.2f}s")
    for w in rep["warnings"]:
        print("  pacing:", w)
    if a.timeline:
        Path(a.timeline).write_text(json.dumps(tl.to_json(), indent=1), encoding="utf-8")
        print(f"wrote {a.timeline}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
