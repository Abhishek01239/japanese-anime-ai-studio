"""Check a rendered Short with ffprobe (and ffmpeg's EBU R128 meter).

`check(path, ...)` returns a report dict with `ok` and a list of `problems`:
dimensions, frame rate, exact frame count (packets are counted, not
estimated), H.264 + yuv420p video, AAC audio (48 kHz stereo), audio and video
durations within 1.5 frames of each other, duration window, faststart (the
`moov` index before `mdat`), container brand and tags and, optionally, loudness.
"""
from __future__ import annotations

import json
import struct
import subprocess
from fractions import Fraction
from pathlib import Path


def ffprobe(path: str | Path) -> dict:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-count_packets", "-show_streams", "-show_format",
         "-of", "json", str(path)], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def atoms(path: str | Path) -> list[str]:
    """Top-level MP4 box names in file order."""
    names = []
    with open(path, "rb") as f:
        while True:
            head = f.read(8)
            if len(head) < 8:
                break
            size, name = struct.unpack(">I4s", head)
            names.append(name.decode("latin-1"))
            if size == 1:
                size = struct.unpack(">Q", f.read(8))[0]
                f.seek(size - 16, 1)
            elif size == 0:
                break
            else:
                f.seek(size - 8, 1)
    return names


def check(path, width=1080, height=1920, fps=30, frames: int | None = None,
          min_seconds: float | None = None, max_seconds: float | None = None,
          loudness: bool = False, lufs=(-15.5, -12.5), max_true_peak=-0.5) -> dict:
    path = Path(path)
    problems = []
    if not path.exists() or path.stat().st_size == 0:
        return {"ok": False, "problems": [f"{path} is missing or empty"]}
    info = ffprobe(path)
    v = next((s for s in info["streams"] if s["codec_type"] == "video"), None)
    a = next((s for s in info["streams"] if s["codec_type"] == "audio"), None)
    rep = {"file": str(path), "size_bytes": path.stat().st_size}
    if v is None:
        problems.append("no video stream")
    else:
        rate = Fraction(v.get("avg_frame_rate") or v.get("r_frame_rate") or "0/1")
        rep.update(width=v["width"], height=v["height"], fps=float(rate), video_codec=v["codec_name"],
                   pix_fmt=v.get("pix_fmt"), frames=int(v.get("nb_read_packets") or 0))
        if (v["width"], v["height"]) != (width, height):
            problems.append(f"size {v['width']}x{v['height']}, expected {width}x{height}")
        if abs(float(rate) - fps) > 0.01:
            problems.append(f"frame rate {float(rate):.3f}, expected {fps}")
        if v["codec_name"] != "h264":
            problems.append(f"video codec {v['codec_name']}, expected h264")
        if v.get("pix_fmt") != "yuv420p":
            problems.append(f"pixel format {v.get('pix_fmt')}, expected yuv420p")
        if frames is not None and rep["frames"] != frames:
            problems.append(f"{rep['frames']} frames, expected exactly {frames}")
    if a is None:
        problems.append("no audio stream")
    else:
        rep.update(audio_codec=a["codec_name"], sample_rate=int(a.get("sample_rate", 0)),
                   channels=a.get("channels"))
        if a["codec_name"] != "aac":
            problems.append(f"audio codec {a['codec_name']}, expected aac")
        if rep["sample_rate"] != 48000 or a.get("channels") != 2:
            problems.append(f"audio {rep['sample_rate']} Hz x{a.get('channels')}, expected 48000 Hz stereo")
    if v is not None and a is not None:
        vd, ad = float(v.get("duration") or 0), float(a.get("duration") or 0)
        rep.update(video_duration=vd, audio_duration=ad, av_drift=round(ad - vd, 4))
        if abs(ad - vd) > 1.5 / max(1, fps):
            problems.append(f"audio {ad:.3f}s and video {vd:.3f}s differ by more than 1.5 frames")
    tags = info["format"].get("tags") or {}
    rep["brand"] = tags.get("major_brand", "")
    rep["tags"] = {k: tags[k] for k in ("title", "comment", "encoder") if k in tags}
    if info["format"].get("format_name", "").split(",")[0] not in ("mov", "mp4"):
        problems.append(f"container {info['format'].get('format_name')}, expected mp4")
    dur = float(info["format"].get("duration", 0))
    rep["duration"] = dur
    if min_seconds is not None and dur < min_seconds - 0.05:
        problems.append(f"duration {dur:.2f}s is under {min_seconds}s")
    if max_seconds is not None and dur > max_seconds + 0.05:
        problems.append(f"duration {dur:.2f}s is over {max_seconds}s")
    order = atoms(path)
    rep["atoms"] = order
    if "moov" not in order or "mdat" not in order or order.index("moov") > order.index("mdat"):
        problems.append("not faststart (moov is not before mdat)")
    if loudness and a is not None:
        from audio.shorts_mixer import loudness as measure
        lr = measure(path)
        rep["loudness"] = lr
        if not lufs[0] <= lr["integrated"] <= lufs[1]:
            problems.append(f"integrated loudness {lr['integrated']} LUFS outside {lufs}")
        if lr["true_peak"] > max_true_peak:
            problems.append(f"true peak {lr['true_peak']} dBTP above {max_true_peak}")
    rep["problems"] = problems
    rep["ok"] = not problems
    return rep
