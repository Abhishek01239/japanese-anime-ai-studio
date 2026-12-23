"""QA: validate a rendered Short objectively with FFprobe/FFmpeg (Agent 7).

    python scripts/qa/validate_render.py output/youtube_short.mp4 --mode production
    python scripts/qa/validate_render.py out.mp4 --mode preview --report qa/  --partial

Goes beyond the renderer's own check() by decoding the file:
  container  ffprobe: codec, profile, pix_fmt, size, r/avg frame rate, counted
             frames, stream durations, brand, faststart (moov before mdat)
  timing     every video packet timestamp: strictly increasing, exactly 1/fps
             apart, count = expected frames; audio and video end together
  picture    every frame decoded at 108x192 grey: black frames, frozen stretches
             (no change for > 2 s), single-frame flashes
  audio      EBU R128 (integrated, true peak, LRA), sample peak and clipped
             samples (|x| >= 0.999), silences (> 1.5 s under -50 dBFS)
  sync       when <video>.json lists the sounds (render metadata), the onset of
             every isolated sound is found in the decoded audio and compared
             with its timeline time
Writes <report>/<name>.qa.json and .qa.md; exit 1 on any CRITICAL or HIGH issue.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

MODES = {"production": (1080, 1920, 30, (55.0, 60.0)), "preview": (540, 960, 15, None)}


def _run(cmd, binary=False):
    r = subprocess.run(cmd, capture_output=True, text=not binary)
    if r.returncode != 0:
        raise RuntimeError(f"{cmd[0]} failed: {(r.stderr if not binary else r.stderr.decode())[-400:]}")
    return r


def probe(path: Path) -> dict:
    return json.loads(_run(["ffprobe", "-v", "error", "-count_packets", "-show_streams", "-show_format",
                            "-of", "json", str(path)]).stdout)


def packet_times(path: Path, stream: str = "v:0") -> list[float]:
    out = _run(["ffprobe", "-v", "error", "-select_streams", stream, "-show_entries", "packet=pts_time",
                "-of", "csv=p=0", str(path)]).stdout.split()
    return sorted(float(x) for x in out if x not in ("", "N/A"))


def grey_frames(path: Path, w: int = 108, h: int = 192) -> np.ndarray:
    raw = _run(["ffmpeg", "-v", "error", "-i", str(path), "-vf", f"scale={w}:{h}", "-f", "rawvideo",
                "-pix_fmt", "gray", "-"], binary=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, h, w).astype(np.int16)


def audio_samples(path: Path, sr: int = 48000) -> np.ndarray:
    raw = _run(["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:a:0", "-ac", "1", "-ar", str(sr),
                "-f", "f32le", "-"], binary=True).stdout
    return np.frombuffer(raw, np.float32)


def stereo_peak(path: Path) -> tuple[float, int]:
    raw = _run(["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:a:0", "-f", "f32le", "-"],
               binary=True).stdout
    x = np.abs(np.frombuffer(raw, np.float32))
    return float(x.max()) if len(x) else 0.0, int((x >= 0.999).sum())


def _env(x: np.ndarray, hop: int) -> np.ndarray:
    n = len(x) // hop
    return np.sqrt((x[: n * hop].reshape(n, hop) ** 2).mean(axis=1) + 1e-12)


def sync_errors(mix: np.ndarray, sounds: list[dict], f0: float = 0.0, sr: int = 48000,
                search: float = 0.15, isolate: float = 0.6) -> list[tuple]:
    """(name, t, error ms) for every isolated timeline sound: the lag that best aligns the
    sound's own 2 ms loudness envelope (first 300 ms, from the SFX library, with its manifest
    delay) with the decoded mix around its time. Robust to soft attacks and to music under it;
    a negative error means the sound plays early."""
    import wave
    from audio.sfx_library import SfxLibrary
    lib, hop, out = SfxLibrary(), int(0.002 * sr), []
    menv = _env(mix.astype(np.float64), hop)
    for i, s in enumerate(sounds):
        if any(j != i and abs(u["t"] - s["t"]) < isolate for j, u in enumerate(sounds)):
            continue                           # overlapping sounds cannot be timed apart
        try:
            res = lib.resolve(s["name"])
            with wave.open(str(res.file)) as w:
                y = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float64) / 32768
                y = y.reshape(-1, w.getnchannels()).mean(axis=1)
                if w.getframerate() != sr:
                    y = np.interp(np.arange(0, len(y), w.getframerate() / sr), np.arange(len(y)), y)
        except Exception:  # noqa: BLE001
            continue
        y = y[int(res.entry.start_offset * sr):][: int(0.3 * sr)]
        if len(y) < 20 * hop:
            continue
        t = s["t"] + res.entry.delay - f0
        a, b = int((t - search) / 0.002), int((t + search) / 0.002)
        k = _env(y, hop)
        if a < 0 or b + len(k) > len(menv):
            continue
        k = (k - k.mean()) / (k.std() + 1e-12)
        best, lag = -1e9, 0
        for i in range(a, b + 1):
            seg = menv[i:i + len(k)]
            seg = (seg - seg.mean()) / (seg.std() + 1e-12)
            c = float((seg * k).mean())
            if c > best:
                best, lag = c, i
        if best > 0.75:                        # a confident match only
            out.append((s["name"], round(s["t"], 3), round((lag * 0.002 - t) * 1000, 1), round(best, 2)))
    return out


def blips(g: np.ndarray, jump: float = 20.0, back: float = 6.0, max_len: int = 3) -> list[int]:
    """Frames where the picture jumps to something else and comes back within max_len frames
    (a one-frame flash, a layer popping in and out): on 27x48 block averages (so micro camera
    shake over striped walls does not count), |f[i] - f[i-1]| > jump while the frame after the
    blip matches the frame before it (< back). Cuts that stay are not blips. A wrong framing
    between two different shots is not seen here: the camera probe (qa.probes) catches it."""
    h, w = g.shape[1] // 4, g.shape[2] // 4
    g = g[:, : h * 4, : w * 4].reshape(len(g), h, 4, w, 4).mean(axis=(2, 4))
    out, i, n = [], 1, len(g)
    while i < n:
        if np.abs(g[i] - g[i - 1]).mean() > jump:
            for k in range(1, max_len + 1):
                if i + k < n and np.abs(g[i + k] - g[i - 1]).mean() < back:
                    out.append(i)
                    i += k
                    break
        i += 1
    return out


def validate(path, mode: str = "production", partial: bool = False, frames: int | None = None) -> dict:
    from audio.shorts_mixer import loudness
    path = Path(path)
    W, H, fps, dur_range = MODES[mode]
    issues, obs = [], {}

    def issue(sev, area, msg):
        issues.append({"severity": sev, "area": area, "message": msg})

    if not path.exists() or path.stat().st_size == 0:
        issue("CRITICAL", "container", f"{path} is missing or empty")
        return {"file": str(path), "ok": False, "issues": issues, "observations": obs}
    info = probe(path)
    v = next((s for s in info["streams"] if s["codec_type"] == "video"), None)
    a = next((s for s in info["streams"] if s["codec_type"] == "audio"), None)
    fmt = info["format"]
    meta_path = path.with_suffix(".json")
    meta = json.loads(meta_path.read_text()) if meta_path.exists() else {}
    if frames is None:
        frames = (meta.get("render") or {}).get("frames") or meta.get("frames")
    # ---- container
    from shorts.validate import atoms
    order = atoms(path)
    obs["container"] = {"format": fmt.get("format_name"), "brand": (fmt.get("tags") or {}).get("major_brand"),
                        "size_mb": round(int(fmt.get("size", 0)) / 1e6, 2),
                        "bit_rate_kbps": round(int(fmt.get("bit_rate", 0)) / 1000),
                        "duration": float(fmt.get("duration", 0)), "atoms": order}
    if "mp4" not in fmt.get("format_name", "") and "mov" not in fmt.get("format_name", ""):
        issue("CRITICAL", "container", f"not an MP4 ({fmt.get('format_name')})")
    if "moov" not in order or "mdat" not in order or order.index("moov") > order.index("mdat"):
        issue("HIGH", "container", "no fast start: moov is not before mdat")
    if v is None:
        issue("CRITICAL", "video", "no video stream")
        return {"file": str(path), "ok": False, "issues": issues, "observations": obs}
    rate = Fraction(v.get("r_frame_rate", "0/1"))
    avg = Fraction(v.get("avg_frame_rate", "0/1") or "0/1")
    n_pk = int(v.get("nb_read_packets") or 0)
    obs["video"] = {"codec": v["codec_name"], "profile": v.get("profile"), "pix_fmt": v.get("pix_fmt"),
                    "size": f"{v['width']}x{v['height']}", "r_frame_rate": str(rate),
                    "avg_frame_rate": round(float(avg), 3), "frames": n_pk,
                    "duration": float(v.get("duration") or 0), "level": v.get("level")}
    if (v["width"], v["height"]) != (W, H):
        issue("HIGH", "video", f"size {v['width']}x{v['height']}, expected {W}x{H}")
    if v["codec_name"] != "h264":
        issue("HIGH", "video", f"codec {v['codec_name']}, expected h264")
    if v.get("pix_fmt") != "yuv420p":
        issue("HIGH", "video", f"pixel format {v.get('pix_fmt')}, expected yuv420p")
    if float(rate) != fps or abs(float(avg) - fps) > 0.01:
        issue("HIGH", "video", f"frame rate r={rate} avg={float(avg):.3f}, expected {fps}")
    if frames is not None and n_pk != frames:
        issue("CRITICAL", "video", f"{n_pk} frames, expected {frames}")
    if dur_range and not partial:
        d = float(v.get("duration") or 0)
        if not dur_range[0] - 0.05 <= d <= dur_range[1] + 0.05:
            issue("HIGH", "video", f"duration {d:.2f}s outside {dur_range}")
    # ---- timestamps
    pts = packet_times(path)
    steps = np.diff(pts) if len(pts) > 1 else np.array([])
    obs["timing"] = {"packets": len(pts), "first_pts": pts[0] if pts else None,
                     "step_min": float(steps.min()) if len(steps) else None,
                     "step_max": float(steps.max()) if len(steps) else None}
    if len(steps) and (steps.min() <= 0 or abs(steps.max() - 1 / fps) > 1e-3 or abs(steps.min() - 1 / fps) > 1e-3):
        issue("CRITICAL", "timing", f"frame timestamps not evenly spaced ({steps.min():.4f}-{steps.max():.4f}s)")
    if pts and abs(pts[0]) > 1e-3:
        issue("MEDIUM", "timing", f"first frame at {pts[0]:.3f}s, not 0")
    # ---- audio stream
    if a is None:
        issue("HIGH", "audio", "no audio stream")
    else:
        ad, vd = float(a.get("duration") or 0), float(v.get("duration") or 0)
        obs["audio_stream"] = {"codec": a["codec_name"], "sample_rate": int(a.get("sample_rate", 0)),
                               "channels": a.get("channels"), "bit_rate_kbps": round(int(a.get("bit_rate", 0)) / 1000),
                               "duration": ad, "av_drift_s": round(ad - vd, 4)}
        if a["codec_name"] != "aac":
            issue("HIGH", "audio", f"audio codec {a['codec_name']}, expected aac")
        if abs(ad - vd) > 1.5 / fps:
            issue("HIGH", "sync", f"audio {ad:.3f}s vs video {vd:.3f}s")
    # ---- picture
    g = grey_frames(path)
    means = g.reshape(len(g), -1).mean(axis=1)
    diffs = np.abs(np.diff(g, axis=0)).reshape(len(g) - 1, -1).mean(axis=1) if len(g) > 1 else np.array([])
    black = [i for i, m in enumerate(means) if m < 8]
    still, run, worst = [], 0, (0, 0)
    for i, d in enumerate(diffs):
        run = run + 1 if d < 0.05 else 0
        if run > worst[0]:
            worst = (run, i + 1)
    flashes = blips(g)
    obs["picture"] = {"decoded_frames": len(g), "mean_luma": round(float(means.mean()), 1),
                      "black_frames": len(black), "longest_still_s": round(worst[0] / fps, 2),
                      "longest_still_ends_s": round(worst[1] / fps, 2), "flash_frames": flashes[:10],
                      "mean_change": round(float(diffs.mean()), 2) if len(diffs) else 0}
    if frames is not None and len(g) != frames:
        issue("CRITICAL", "picture", f"decoded {len(g)} frames, expected {frames}")
    if black:
        issue("HIGH", "picture", f"{len(black)} black frames (first at {black[0] / fps:.2f}s)")
    if worst[0] / fps > 2.0:
        issue("MEDIUM", "picture", f"picture does not change for {worst[0] / fps:.1f}s (ends {worst[1] / fps:.2f}s)")
    if flashes:
        issue("MEDIUM", "picture", f"{len(flashes)} picture blips to review by eye (a jump that snaps back "
                                   f"within 3 frames: a glitch, or a comic jolt), at "
                                   f"{', '.join(f'{i / fps:.2f}s' for i in flashes[:6])}")
    # ---- audio content
    if a is not None:
        lr = loudness(path)
        peak, clipped = stereo_peak(path)
        x = audio_samples(path)
        hop = 4800
        env = np.array([np.sqrt(np.mean(x[i:i + hop] ** 2) + 1e-12) for i in range(0, len(x) - hop, hop)])
        db = 20 * np.log10(env + 1e-12)
        sil, run, start = [], 0, 0
        for i, d in enumerate(db):
            if d < -50:
                if run == 0:
                    start = i
                run += 1
            else:
                if run * hop / 48000 > 1.5:
                    sil.append((round(start * 0.1, 1), round((start + run) * 0.1, 1)))
                run = 0
        if run * hop / 48000 > 1.5:
            sil.append((round(start * 0.1, 1), round((start + run) * 0.1, 1)))
        obs["audio"] = {**lr, "sample_peak_dbfs": round(20 * np.log10(peak + 1e-12), 2),
                        "clipped_samples": clipped, "silences": sil}
        if not partial:
            if not -15.0 <= lr["integrated"] <= -13.0:
                issue("HIGH", "audio", f"integrated loudness {lr['integrated']} LUFS (target -14 +-1)")
            if lr["true_peak"] > -1.0:
                issue("HIGH", "audio", f"true peak {lr['true_peak']} dBTP above -1.0")
        if clipped:
            issue("HIGH", "audio", f"{clipped} clipped samples")
        if sil:
            issue("MEDIUM", "audio", f"silences {sil}")
        # ---- sync against the timeline
        sounds = meta.get("sounds") or []
        if sounds:
            f0 = ((meta.get("render") or {}).get("start_frame") or 0) / fps
            errs = sync_errors(x, sounds, f0)
            worst_ms = max((abs(e[2]) for e in errs), default=None)
            obs["sync"] = {"measured": len(errs), "worst_ms": worst_ms,
                           "median_ms": float(np.median([abs(e[2]) for e in errs])) if errs else None,
                           "samples": errs[:12]}
            if worst_ms is not None and worst_ms > 1000 / fps:
                issue("HIGH", "sync", f"a sound starts {worst_ms:.0f} ms from its frame (> 1 frame)")
    sev = {i["severity"] for i in issues}
    return {"file": str(path), "mode": mode, "partial": partial, "expected_frames": frames,
            "ok": not (sev & {"CRITICAL", "HIGH"}), "issues": issues, "observations": obs}


def markdown(rep: dict) -> str:
    o = rep["observations"]
    lines = [f"# FFprobe/FFmpeg validation: `{Path(rep['file']).name}`", "",
             f"Mode **{rep['mode']}**{' (partial)' if rep.get('partial') else ''}, "
             f"result **{'PASS' if rep['ok'] else 'FAIL'}**.", "", "| Area | Observed |", "|---|---|"]
    for area in ("container", "video", "timing", "audio_stream", "picture", "audio", "sync"):
        if area in o:
            lines.append(f"| {area} | " + ", ".join(f"{k}: {v}" for k, v in o[area].items()
                                                    if k not in ("atoms", "samples")) + " |")
    lines += ["", "Issues:" if rep["issues"] else "No issues."]
    lines += [f"- **{i['severity']}** ({i['area']}): {i['message']}" for i in rep["issues"]]
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("video")
    ap.add_argument("--mode", choices=list(MODES), default="production")
    ap.add_argument("--frames", type=int, default=None, help="expected frames (default: from <video>.json)")
    ap.add_argument("--partial", action="store_true", help="a slice: skip duration and loudness targets")
    ap.add_argument("--report", default=None, help="folder for <name>.qa.json / .qa.md")
    a = ap.parse_args(argv)
    rep = validate(a.video, a.mode, a.partial, a.frames)
    md = markdown(rep)
    if a.report:
        out = Path(a.report)
        out.mkdir(parents=True, exist_ok=True)
        stem = Path(a.video).stem
        (out / f"{stem}.qa.json").write_text(json.dumps(rep, indent=2))
        (out / f"{stem}.qa.md").write_text(md)
    print(md)
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
