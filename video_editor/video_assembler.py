"""Assemble scene videos + audio into the final MP4 with FFmpeg."""
from __future__ import annotations

from pathlib import Path

from video_editor.ffmpeg_engine import duration_seconds, run_ffmpeg, video_info


def concat_videos(scene_videos: list[str], out_path: str | Path) -> Path:
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    list_file = out_path.with_suffix(".concat.txt")
    list_file.write_text("".join(f"file '{Path(v).resolve()}'\n" for v in scene_videos),
                         encoding="utf-8")
    run_ffmpeg(["-f", "concat", "-safe", "0", "-i", str(list_file),
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "24",
                "-c:a", "aac", "-b:a", "192k", "-ar", "48000", str(out_path)])
    return out_path


def assemble_episode(scene_videos: list[str], scene_audios: list[str],
                     subtitle_path: str | None, out_path: str | Path,
                     fps: int = 24, burn_subtitles: bool = True) -> dict:
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_video = out_path.with_suffix(".video.mp4")
    list_file = out_path.with_suffix(".concat.txt")
    list_file.write_text("".join(f"file '{Path(v).resolve()}'\n" for v in scene_videos),
                         encoding="utf-8")
    run_ffmpeg(["-f", "concat", "-safe", "0", "-i", str(list_file),
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", str(fps), str(tmp_video)])
    # concat audio
    tmp_audio = out_path.with_suffix(".audio.wav")
    alist = out_path.with_suffix(".aconcat.txt")
    alist.write_text("".join(f"file '{Path(a).resolve()}'\n" for a in scene_audios),
                     encoding="utf-8")
    run_ffmpeg(["-f", "concat", "-safe", "0", "-i", str(alist), str(tmp_audio)])
    vf = []
    burned = False
    if subtitle_path and burn_subtitles:
        vf = ["-vf", f"subtitles={Path(subtitle_path).resolve()}"]
        burned = True
    try:
        run_ffmpeg(["-i", str(tmp_video), "-i", str(tmp_audio)] + vf +
                   ["-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
                    "-af", "loudnorm=I=-16:TP=-1.5:LRA=11,alimiter=limit=0.89",
                    "-shortest", str(out_path)])
    except Exception:
        if not burned:
            raise
        # libass unavailable: fall back to unburned video, subtitles stay as .ass sidecar
        burned = False
        run_ffmpeg(["-i", str(tmp_video), "-i", str(tmp_audio),
                    "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
                    "-af", "loudnorm=I=-16:TP=-1.5:LRA=11,alimiter=limit=0.89",
                    "-shortest", str(out_path)])
    info = video_info(str(out_path))
    info["subtitles_burned"] = burned
    info["duration"] = round(duration_seconds(str(out_path)), 3)
    return info
