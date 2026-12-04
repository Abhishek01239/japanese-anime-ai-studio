"""Storyboard: split each scene into shots with camera and timing."""
from __future__ import annotations


def build_storyboard(screenplay: dict) -> list[dict]:
    boards = []
    for scene in screenplay["scenes"]:
        lines = scene["dialogue"] or [{"speaker": "Narrator", "text": "", "emotion": "calm"}]
        per_line = scene["duration_seconds"] / len(lines)
        shots = []
        t = 0.0
        for i, line in enumerate(lines):
            shots.append({
                "shot": i + 1,
                "start_seconds": round(t, 3),
                "duration_seconds": round(per_line, 3),
                "speaker": line["speaker"],
                "emotion": line.get("emotion", "neutral"),
                "camera": scene["camera"],
                "action": scene["movements"][i % len(scene["movements"])] if scene["movements"] else "idle",
                "framing": "close-up" if line["speaker"] != "Narrator" and i % 2 == 0 else "medium",
            })
            t += per_line
        boards.append({"scene_number": scene["scene_number"],
                       "location": scene["location"], "shots": shots})
    return boards
