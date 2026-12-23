"""JSON Schema for story files, generated from the live vocabulary.

    from shorts.story_schema import story_schema, check_story
    problems = check_story(json.load(open("my_story.json")))

`story_schema()` is the structural contract (types, required keys, allowed
names); `shorts.timeline.validate()` adds the semantic checks a schema cannot
express (references, overlaps, events outside their beat, act order).
`check_story()` runs both. The schema is also written to
`schemas/story.schema.json` for editors and LLMs.
"""
from __future__ import annotations

import json
from pathlib import Path

SCHEMA_FILE = Path(__file__).resolve().parents[1] / "schemas" / "story.schema.json"


def story_schema() -> dict:
    from shorts import skit
    from shorts.timeline import ACT_ALIASES, ACTS, CAMERAS, CAPTION_STYLES, TIMING, TRANSITIONS, known_actions
    num = {"type": "number"}
    at = {"type": "number", "minimum": 0}
    return {
        "$schema": "http://json-schema.org/draft-07/schema#",
        "$id": "https://github.com/abhishek01239/japanese-anime-ai-studio/schemas/story.schema.json",
        "title": "Stickman Short story",
        "type": "object",
        "required": ["title", "characters", "beats"],
        "properties": {
            "title": {"type": "string", "minLength": 1, "maxLength": 90},
            "location": {"type": "string"},
            "music": {"type": "object", "properties": {"beds": {"type": "array", "items": {
                "type": "object", "required": ["mood"],
                "properties": {"mood": {"enum": ["funny", "suspense", "chill"]}, "start": at, "end": at,
                               "volume_db": num}}}}},
            "characters": {"type": "array", "minItems": 1, "maxItems": 3, "items": {
                "type": "object", "required": ["name"],
                "properties": {"name": {"type": "string", "minLength": 1, "maxLength": 16},
                               "look": {"type": "string"}, "home": {"enum": skit.SPOTS},
                               "depth": {"enum": ["rear", "main", "front"]}}}},
            "props": {"type": "array", "items": {
                "type": "object", "required": ["id", "kind"],
                "properties": {"id": {"type": "string", "minLength": 1}, "kind": {"enum": skit.WORLD_PROPS},
                               "at": {"enum": skit.SPOTS + [""]}, "on": {"type": "string"},
                               "in": {"type": "string"}}}},
            "beats": {"type": "array", "minItems": 1, "maxItems": 40, "items": {
                "type": "object", "required": ["seconds"],
                "properties": {
                    "act": {"enum": ACTS + sorted(ACT_ALIASES) + [""]},
                    "seconds": {"type": "number", "exclusiveMinimum": 0, "maximum": 8},
                    "camera": {"enum": CAMERAS}, "focus": {"type": "string"},
                    "transition": {"enum": TRANSITIONS},
                    "caption": {"type": "string", "maxLength": 70},
                    "caption_style": {"enum": CAPTION_STYLES},
                    "timing": {"oneOf": [{"enum": TIMING}, {"type": "array", "items": {"enum": TIMING}}]},
                    "callback": {"type": "integer", "minimum": 0},
                    "sfx": {"oneOf": [{"type": "string"}, {"type": "array", "items": {
                        "type": "object", "required": ["name"],
                        "properties": {"name": {"enum": skit.SFX}, "at": at, "volume": num,
                                       "on": {"enum": ["punchline"]}}}}]},
                    "vfx": {"type": "array", "items": {
                        "type": "object", "required": ["kind"],
                        "properties": {"kind": {"enum": skit.VFX}, "who": {"type": "string"}, "at": at,
                                       "seconds": {"type": "number", "exclusiveMinimum": 0},
                                       "on": {"enum": ["punchline"]},
                                       "anchor": {"enum": skit.VFX_ANCHORS},
                                       "layer": {"enum": skit.VFX_LAYERS},
                                       "scale": {"type": "number", "minimum": 0.2, "maximum": 4},
                                       "rotation": {"type": "number", "minimum": -180, "maximum": 180},
                                       "opacity": {"type": "number", "minimum": 0, "maximum": 1}}}},
                    "actions": {"type": "array", "items": {
                        "type": "object", "required": ["who", "do"],
                        "properties": {"who": {"type": "string"}, "do": {"enum": sorted(known_actions())},
                                       "emotion": {"type": "string"}, "to": {"type": "string"},
                                       "target": {"type": "string"}, "prop": {"type": "string"},
                                       "say": {"type": "string", "maxLength": 80}, "at": at,
                                       "seconds": {"type": "number", "exclusiveMinimum": 0}}}}}}}},
    }


def check_story(story, mode: str = "draft") -> list[str]:
    """Schema problems (when the jsonschema package is installed) plus semantic problems."""
    from shorts.timeline import validate
    out = []
    try:
        import jsonschema
        v = jsonschema.Draft7Validator(story_schema())
        for e in sorted(v.iter_errors(story), key=lambda e: list(e.path)):
            where = "/".join(str(p) for p in e.path) or "story"
            out.append(f"schema: {where}: {e.message[:160]}")
    except ImportError:
        pass
    return out + validate(story, mode=mode)


def write_schema(path: Path = SCHEMA_FILE) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(story_schema(), indent=2) + "\n", encoding="utf-8")
    return path
