"""FFmpeg/ffprobe helpers."""
from __future__ import annotations

import json
import shutil
import subprocess


class FFmpegError(RuntimeError):
    pass


def require_ffmpeg():
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise FFmpegError("ffmpeg/ffprobe not found; install ffmpeg")


def run_ffmpeg(args: list[str], timeout: int = 3600) -> None:
    require_ffmpeg()
    r = subprocess.run(["ffmpeg", "-y", "-v", "error"] + args,
                       capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise FFmpegError(f"ffmpeg failed: {r.stderr.strip()[:500]}")


def probe(path: str) -> dict:
    require_ffmpeg()
    r = subprocess.run(["ffprobe", "-v", "error", "-show_format", "-show_streams",
                        "-of", "json", str(path)], capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        raise FFmpegError(f"ffprobe failed for {path}: {r.stderr.strip()[:300]}")
    return json.loads(r.stdout)


def duration_seconds(path: str) -> float:
    return float(probe(path)["format"]["duration"])


def video_info(path: str) -> dict:
    info = probe(path)
    v = next((s for s in info["streams"] if s["codec_type"] == "video"), {})
    a = next((s for s in info["streams"] if s["codec_type"] == "audio"), {})
    return {"duration": float(info["format"]["duration"]),
            "width": v.get("width"), "height": v.get("height"),
            "video_codec": v.get("codec_name"), "audio_codec": a.get("codec_name")}
