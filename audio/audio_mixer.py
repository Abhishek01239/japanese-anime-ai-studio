"""Mix dialogue, music and SFX into one scene audio track with FFmpeg."""
from __future__ import annotations

from pathlib import Path

from video_editor.ffmpeg_engine import duration_seconds, run_ffmpeg


def mix_scene_audio(dialogue_wav: str, music_wav: str | None, sfx: list[tuple[str, float]],
                    out_path: str | Path, music_volume: float = 0.18,
                    dialogue_volume: float = 1.0, sfx_volume: float = 0.5,
                    target_duration: float | None = None) -> Path:
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    dur = target_duration or duration_seconds(dialogue_wav)
    inputs = ["-i", dialogue_wav]
    filters = [f"[0:a]volume={dialogue_volume},apad=whole_dur={dur:.3f}[dlg]"]
    labels = ["[dlg]"]
    idx = 1
    if music_wav:
        inputs += ["-stream_loop", "-1", "-i", music_wav]
        filters.append(f"[{idx}:a]volume={music_volume},atrim=0:{dur:.3f}[mus]")
        labels.append("[mus]")
        idx += 1
    for sfx_path, at in sfx:
        inputs += ["-i", sfx_path]
        delay_ms = int(at * 1000)
        filters.append(f"[{idx}:a]volume={sfx_volume},adelay={delay_ms}|{delay_ms}[s{idx}]")
        labels.append(f"[s{idx}]")
        idx += 1
    filters.append("".join(labels) + f"amix=inputs={len(labels)}:duration=longest:normalize=0[mix]")
    run_ffmpeg(inputs + ["-filter_complex", ";".join(filters), "-map", "[mix]",
                         "-t", f"{dur:.3f}", "-ar", "44100", str(out_path)])
    return out_path
