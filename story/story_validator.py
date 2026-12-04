"""Validate structured story JSON before any production stage consumes it."""
from __future__ import annotations

REQUIRED_TOP = ["title", "synopsis", "genre", "characters", "scenes"]
REQUIRED_CHARACTER = ["name", "age", "personality", "appearance"]
REQUIRED_SCENE = ["scene_number", "location", "description", "dialogue",
                  "camera", "duration_seconds"]
REQUIRED_LINE = ["speaker", "text", "emotion"]


def validate_story(data) -> tuple[bool, list[str]]:
    errors: list[str] = []
    if not isinstance(data, dict):
        return False, ["story is not a JSON object"]
    for k in REQUIRED_TOP:
        if k not in data:
            errors.append(f"missing top-level field: {k}")
    chars = data.get("characters") or []
    if not isinstance(chars, list) or not chars:
        errors.append("characters must be a non-empty list")
        chars = []
    names = set()
    for i, c in enumerate(chars):
        if not isinstance(c, dict):
            errors.append(f"characters[{i}] is not an object")
            continue
        for k in REQUIRED_CHARACTER:
            if k not in c:
                errors.append(f"characters[{i}] missing {k}")
        if c.get("name"):
            if c["name"] in names:
                errors.append(f"duplicate character name: {c['name']}")
            names.add(c["name"])
        app = c.get("appearance") or {}
        for k in ["hair_style", "hair_color", "eye_color", "skin_tone", "clothing"]:
            if k not in app:
                errors.append(f"characters[{i}].appearance missing {k}")
    scenes = data.get("scenes") or []
    if not isinstance(scenes, list) or not scenes:
        errors.append("scenes must be a non-empty list")
        scenes = []
    seen_numbers = set()
    for i, s in enumerate(scenes):
        if not isinstance(s, dict):
            errors.append(f"scenes[{i}] is not an object")
            continue
        for k in REQUIRED_SCENE:
            if k not in s:
                errors.append(f"scenes[{i}] missing {k}")
        n = s.get("scene_number")
        if n in seen_numbers:
            errors.append(f"duplicate scene_number: {n}")
        seen_numbers.add(n)
        dur = s.get("duration_seconds")
        if not isinstance(dur, (int, float)) or dur <= 0:
            errors.append(f"scenes[{i}].duration_seconds must be > 0")
        for j, line in enumerate(s.get("dialogue") or []):
            if not isinstance(line, dict):
                errors.append(f"scenes[{i}].dialogue[{j}] is not an object")
                continue
            for k in REQUIRED_LINE:
                if k not in line:
                    errors.append(f"scenes[{i}].dialogue[{j}] missing {k}")
            spk = line.get("speaker")
            if spk and spk != "Narrator" and names and spk not in names:
                errors.append(f"scenes[{i}].dialogue[{j}] speaker {spk!r} not in characters")
            if line.get("text") is not None and not str(line["text"]).strip():
                errors.append(f"scenes[{i}].dialogue[{j}] text is empty")
    return (len(errors) == 0), errors
