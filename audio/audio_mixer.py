"""Mix dialogue, music and SFX into one clean scene audio track.

The dialogue is cleaned and compressed, music is ducked under speech with a
sidechain compressor, SFX are limited, and the final mix is loudness
normalized with a limiter so the workflow output does not crackle/clip.
"""
from __future__ import annotations

from pathlib import Path

from video_editor.ffmpeg_engine import duration_seconds, run_ffmpeg

SAMPLE_RATE = 48000
DIALOGUE_CLEANUP = f"aresample={SAMPLE_RATE},highpass=f=60,alimiter=limit=0.89"
MASTER_CHAIN = "loudnorm=I=-16:TP=-1.5:LRA=11,alimiter=limit=0.89"


def mix_scene_audio(dialogue_wav: str, music_wav: str | None, sfx: list[tuple[str, float]],
                    out_path: str | Path, music_volume: float = 0.18,
                    dialogue_volume: float = 1.0, sfx_volume: float = 0.5,
                    target_duration: float | None = None) -> Path:
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    dur = target_duration or duration_seconds(dialogue_wav)
    inputs = ["-i", dialogue_wav]
    dlg_chain = f"[0:a]{DIALOGUE_CLEANUP},volume={dialogue_volume},apad=whole_dur={dur:.3f}"
    # An FFmpeg filter output label can only be consumed once. When music is
    # ducked, the dialogue feeds both the sidechain key and the final mix, so
    # it must be split into two streams first.
    filters = [dlg_chain + (",asplit=2[dlg][dlgkey]" if music_wav else "[dlg]")]
    labels = ["[dlg]"]
    idx = 1
    if music_wav:
        inputs += ["-stream_loop", "-1", "-i", music_wav]
        filters.append(
            f"[{idx}:a]aresample={SAMPLE_RATE},lowpass=f=9000,volume={music_volume},"
            f"atrim=0:{dur:.3f}[musraw]")
        filters.append(
            "[musraw][dlgkey]sidechaincompress=threshold=0.06:ratio=10:attack=15:release=250:makeup=1[mus]")
        labels.append("[mus]")
        idx += 1
    for sfx_path, at in sfx:
        inputs += ["-i", sfx_path]
        delay_ms = int(at * 1000)
        filters.append(
            f"[{idx}:a]aresample={SAMPLE_RATE},highpass=f=90,lowpass=f=12000,"
            f"volume={sfx_volume},alimiter=limit=0.85,adelay={delay_ms}|{delay_ms}[s{idx}]")
        labels.append(f"[s{idx}]")
        idx += 1
    filters.append("".join(labels) + f"amix=inputs={len(labels)}:duration=longest:normalize=0[mixraw]")
    filters.append(f"[mixraw]{MASTER_CHAIN}[mix]")
    run_ffmpeg(inputs + ["-filter_complex", ";".join(filters), "-map", "[mix]",
                         "-t", f"{dur:.3f}", "-ac", "1", "-ar", str(SAMPLE_RATE),
                         "-c:a", "pcm_s16le", str(out_path)])
    return out_path
