"""Check a story file before a production run.

    python scripts/validate_story.py stories/my_story.json

Exit code 0 = the pipeline accepts it as is. Plain text files are reported as
"plain text": those are adapted by Groq at run time (needs GROQ_API_KEY).
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from story.story_generator import StoryGenerationError, parse_story_input  # noqa: E402
from story.story_validator import validate_story  # noqa: E402


def check(text: str) -> tuple[bool, str]:
    try:
        data = parse_story_input(text)
    except StoryGenerationError as e:
        return False, str(e)
    if data is None:
        return True, ("plain text: it will be turned into scenes by Groq at run time "
                      "(GROQ_API_KEY needed); write JSON instead to skip that")
    ok, errors = validate_story(data)
    if not ok:
        return False, "invalid story JSON:\n  - " + "\n  - ".join(errors)
    scenes = data["scenes"]
    seconds = sum(s["duration_seconds"] for s in scenes)
    return True, (f"OK: '{data['title']}', {len(data['characters'])} characters, "
                  f"{len(scenes)} scenes, about {seconds:g} s")


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print(__doc__)
        return 2
    path = Path(argv[0])
    if not path.is_file():
        print(f"no such file: {path}")
        return 2
    ok, message = check(path.read_text(encoding="utf-8"))
    print(message)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
