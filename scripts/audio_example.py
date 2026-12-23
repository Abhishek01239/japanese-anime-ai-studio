"""Example audio mix: the scene example's soundtrack, with stems and a measured report.

    python scripts/audio_example.py                          # mix + report into output/audio_example
    python scripts/audio_example.py --video                  # also render the preview video with it
    python scripts/audio_example.py --template pizza_heist   # any template instead of the scene

Writes to --out:
  mix.wav            the mastered soundtrack (48 kHz stereo, -14 LUFS)
  stems/music.wav    the ducked music bus (before mastering)
  stems/fx.wav       effects + dialogue bus (before mastering)
  cue_sheet.json     every sound: time, frame, source (story or automatic rule and why)
  audio_report.json  loudness, true peak, mastering method, music level, measured ducking
                     depth, onset sync error, silences, duration
  example.mp4        with --video
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def build(template: str | None, work: Path, preview: bool = True):
    from shorts.director import Short
    w, h, fps = (540, 960, 15) if preview else (1080, 1920, 30)
    if template:
        from shorts.stories import template as tpl
        story, mode, keys = tpl(template), "production", None
    else:
        from scripts.scene_example import STORY, camera_keys
        story, mode, keys = json.loads(STORY.read_text(encoding="utf-8")), "preview", camera_keys()
    return Short(story, work_dir=work, width=w, height=h, fps=fps, voices=False, mode=mode,
                 camera_keys=keys, log=lambda m: None)


def cue_sheet(short) -> list[dict]:
    auto = {(e.name, round(e.t, 3)): e for e in (short.cue_sheet.entries if short.cue_sheet else [])}
    rows = []
    for s in short.tl.sounds:
        e = auto.get((s.name, round(s.t, 3)))
        rows.append({"t": round(s.t, 3), "frame": round(s.t * short.fps), "sound": s.name,
                     "volume": s.volume, "source": "auto" if e else "story/choreography",
                     "reason": e.reason if e else ""})
    return rows


def measure(short, out: Path, stats: dict) -> dict:
    from audio import analysis as A
    from audio import shorts_mixer as M
    from audio.sfx_library import SfxLibrary
    lib = SfxLibrary(log=lambda *a: None)
    final = out / "mix.wav"
    gain = stats["rounds"][-1]["gain_db"] if stats.get("rounds") else 0.0
    fx = A.read(out / "stems" / "fx.wav")
    music = A.read(out / "stems" / "music.wav")
    trig = M.triggers_from_events(short.tl.sounds, lib, seed=short.seed)
    duck_t = [tr.t for tr in trig if tr.duck]
    lone = [tr for tr in trig
            if all(abs(o.t - tr.t) > 0.4 for o in trig if o is not tr) and tr.offset == 0]
    errors = []
    for tr in lone:
        on = A.onset(fx, tr.t)
        if on is not None:
            errors.append(round((on - tr.t) * 1000, 1))
    depths = A.duck_depths(music, duck_t)
    return {
        "duration_s": round(M.probe_duration(final), 3), "video_duration_s": round(short.duration, 3),
        "mastering": {"method": stats["method"], "final": stats["final"], "rounds": stats["rounds"]},
        "levels": A.level_report(final, out / "stems" / "music.wav", gain),
        "ducking": {**stats["duck"], "events": len(duck_t),
                    "measured_depth_db_median": round(sorted(depths)[len(depths) // 2], 1) if depths else None,
                    "measured_depth_db_max": round(max(depths), 1) if depths else None},
        "sync": {"isolated_sounds_checked": len(errors),
                 "onset_error_ms": errors,
                 "max_abs_error_ms": max((abs(e) for e in errors), default=None),
                 "one_video_frame_ms": round(1000 / short.fps, 1)},
        "silences": M.silences(final),
        "sounds": len(short.tl.sounds),
        "auto_cues": len(short.cue_sheet.entries) if short.cue_sheet else 0,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", default="output/audio_example")
    ap.add_argument("--template", default=None)
    ap.add_argument("--video", action="store_true")
    ap.add_argument("--production", action="store_true", help="1080x1920 @ 30 fps video")
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    short = build(a.template, out / "work", preview=not a.production)
    stats = short.soundtrack(out / "mix.wav", stems_dir=out / "stems")
    (out / "cue_sheet.json").write_text(json.dumps(cue_sheet(short), indent=2), encoding="utf-8")
    rep = measure(short, out, stats)
    (out / "audio_report.json").write_text(json.dumps(rep, indent=2), encoding="utf-8")
    f = rep["mastering"]["final"]
    print(f"mix: {rep['duration_s']}s, {f['integrated']} LUFS, {f['true_peak']} dBTP "
          f"({rep['mastering']['method']}); {rep['sounds']} sounds ({rep['auto_cues']} automatic); "
          f"music {rep['levels'].get('music_below_program_db')} dB under the program; "
          f"ducking median {rep['ducking']['measured_depth_db_median']} dB; "
          f"sync max {rep['sync']['max_abs_error_ms']} ms; silences {rep['silences']}")
    if a.video:
        path = short.render(out / "example.mp4")
        print(f"video: {path}")
    ok = abs(f["integrated"] + 14) <= 0.5 and f["true_peak"] <= -1.0 and not rep["silences"]
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
