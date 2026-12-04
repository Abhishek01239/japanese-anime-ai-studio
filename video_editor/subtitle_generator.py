"""ASS subtitles from dialogue timelines (styled, speaker-labelled)."""
from __future__ import annotations

from pathlib import Path


def _ts(seconds: float) -> str:
    h = int(seconds // 3600)
    m = int(seconds % 3600 // 60)
    s = seconds % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def write_ass(scene_timelines: list[dict], out_path: str | Path,
              width: int = 1920, height: int = 1080) -> Path:
    """scene_timelines: [{offset, timeline:[{speaker,text,start,end}]}]"""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,DejaVu Sans,{max(28, height // 28)},&H00FFFFFF,&H0000FFFF,&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,3,1,2,40,40,40,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [header]
    for scene in scene_timelines:
        offset = scene.get("offset", 0.0)
        for item in scene["timeline"]:
            text = item["text"].replace("\n", " ")
            label = f"{{\\b1}}{item['speaker']}:{{\\b0}} " if item["speaker"] != "Narrator" else ""
            lines.append(
                f"Dialogue: 0,{_ts(offset + item['start'])},{_ts(offset + item['end'])},"
                f"Default,,0,0,0,,{label}{text}")
    out_path.write_text("\n".join(lines), encoding="utf-8")
    return out_path
