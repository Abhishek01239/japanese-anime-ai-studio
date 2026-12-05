"""Storyboard: split each scene into shots with framing, camera and timing.

Each dialogue line becomes one shot. Framing follows simple anime editing
rules:
- the first shot of a multi-line scene is a wide establishing shot
- narrator lines are wide (nobody on screen is speaking)
- walking/running is framed medium so the movement reads
- strong emotions get a close-up on the speaker
- otherwise a medium shot on the speaker, switching framing when the same
  subject would be shown with the same framing twice in a row (avoids
  jump cuts)

Shot times are first estimated from the scene duration. Once the dialogue
audio exists, `time_shots` re-times them to the real voice timeline so
every cut lands on a line change.
"""
from __future__ import annotations

STRONG_EMOTIONS = {"surprised", "shocked", "determined", "angry", "excited",
                   "scared", "sad", "joyful"}
MOVING_ACTIONS = {"walk", "run"}
CUT_LEAD_SECONDS = 0.12  # cut slightly before the next line starts speaking


def _framing(i: int, n_lines: int, speaker: str, emotion: str, action: str,
             prev: dict | None) -> str:
    if i == 0 and n_lines > 1:
        return "wide"
    if speaker == "Narrator":
        return "wide"
    if action in MOVING_ACTIONS:
        framing = "medium"
    elif emotion in STRONG_EMOTIONS:
        framing = "close-up"
    else:
        framing = "medium"
    if prev and prev["speaker"] == speaker and prev["framing"] == framing:
        framing = "close-up" if framing == "medium" else "medium"
    return framing


def build_storyboard(screenplay: dict) -> list[dict]:
    boards = []
    for scene in screenplay["scenes"]:
        lines = scene["dialogue"] or [{"speaker": "Narrator", "text": "", "emotion": "calm"}]
        movements = scene.get("movements") or ["idle"]
        per_line = scene["duration_seconds"] / len(lines)
        shots = []
        t = 0.0
        for i, line in enumerate(lines):
            emotion = line.get("emotion", "neutral")
            action = movements[min(i * len(movements) // len(lines), len(movements) - 1)]
            framing = _framing(i, len(lines), line["speaker"], emotion, action,
                               shots[-1] if shots else None)
            shots.append({
                "shot": i + 1,
                "start_seconds": round(t, 3),
                "end_seconds": round(t + per_line, 3),
                "duration_seconds": round(per_line, 3),
                "speaker": line["speaker"],
                "focus": None if framing == "wide" else line["speaker"],
                "emotion": emotion,
                "camera": scene["camera"],
                "action": action,
                "framing": framing,
            })
            t += per_line
        boards.append({"scene_number": scene["scene_number"],
                       "location": scene["location"], "shots": shots})
    return boards


def time_shots(shots: list[dict], timeline: list[dict], duration: float) -> list[dict]:
    """Re-time storyboard shots to the real dialogue timeline.

    `timeline` holds one entry per dialogue line (start/end seconds). Shot i
    starts just before line i is spoken and runs until the next cut; the
    last shot runs to the end of the scene. If the timeline does not match
    the shots (e.g. a scene without dialogue), the estimated times are
    scaled to `duration` instead.
    """
    if not shots:
        return []
    timed = [dict(s) for s in shots]
    if timeline and len(timeline) == len(shots):
        starts = [0.0]
        for i in range(1, len(timeline)):
            prev_end = float(timeline[i - 1]["end"])
            start = max(prev_end, float(timeline[i]["start"]) - CUT_LEAD_SECONDS)
            starts.append(max(start, starts[-1]))
    else:
        total = max(float(shots[-1].get("end_seconds") or
                          shots[-1]["start_seconds"] + shots[-1]["duration_seconds"]), 0.01)
        starts = [float(s["start_seconds"]) * duration / total for s in shots]
    for i, shot in enumerate(timed):
        start = starts[i]
        end = starts[i + 1] if i + 1 < len(timed) else max(duration, start)
        shot["start_seconds"] = round(start, 3)
        shot["end_seconds"] = round(end, 3)
        shot["duration_seconds"] = round(end - start, 3)
    return timed
