"""Turn validated story JSON into a normalized screenplay structure."""
from __future__ import annotations

import copy


def build_screenplay(story: dict) -> dict:
    sp = copy.deepcopy(story)
    scenes = []
    for s in sorted(sp["scenes"], key=lambda x: x["scene_number"]):
        s.setdefault("background", s.get("location", ""))
        s.setdefault("movements", ["idle"])
        s.setdefault("sound_effects", [])
        s.setdefault("effects", [])
        s.setdefault("characters_present",
                     sorted({l["speaker"] for l in s["dialogue"] if l["speaker"] != "Narrator"}))
        scenes.append(s)
    sp["scenes"] = scenes
    sp["total_duration_seconds"] = sum(s["duration_seconds"] for s in scenes)
    return sp
