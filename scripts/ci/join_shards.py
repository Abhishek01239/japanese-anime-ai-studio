"""CI join step: put the shard videos back together with the full soundtrack.

    python scripts/ci/join_shards.py --plan plan --shards shards --out output

Each matrix job rendered `<shards>/shard_NN.mp4` (+ .json) with
`scripts/render_video.py --story plan/story.json --start S --seconds N`.
This step:
  1. checks the shards against plan.json: every shard present, its recorded
     start/end frames equal the plan, the ranges contiguous from 0 to `frames`,
     and each file passes shorts.validate.check (size, fps, exact frame count);
  2. rebuilds the Short from the same story and mixes the soundtrack once (the
     shards' own audio is dropped, so there are no AAC seams);
  3. joins the shard video streams with the concat demuxer (-c copy, no
     re-encode; same encoder settings in every shard) and muxes AAC 192 kb/s
     48 kHz stereo, cut to frames / fps, with +faststart;
  4. validates the result (exact frame count, codecs, A/V drift, faststart, and
     for a full production render 55-60 s and loudness) and writes
     youtube_short.mp4, youtube_short.json and validation.json to --out.
Exit 1 on any problem.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--plan", default="plan")
    p.add_argument("--shards", default="shards")
    p.add_argument("--out", default="output")
    p.add_argument("--name", default="youtube_short")
    a = p.parse_args(argv)
    from shorts.director import Short
    from shorts.validate import check

    t0 = time.time()
    plan_dir, shard_dir, out = Path(a.plan), Path(a.shards), Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    plan = json.loads((plan_dir / "plan.json").read_text())
    W, H, fps, total = plan["width"], plan["height"], plan["fps"], plan["frames"]
    problems, files, expect = [], [], 0
    for sh in plan["shards"]:
        mp4 = shard_dir / f"{sh['name']}.mp4"
        meta = shard_dir / f"{sh['name']}.json"
        if not mp4.exists() or not meta.exists():
            problems.append(f"{sh['name']}: missing ({mp4.name} / {meta.name})")
            continue
        r = json.loads(meta.read_text()).get("render", {})
        got = (r.get("start_frame"), r.get("end_frame"))
        if got != (sh["start_frame"], sh["end_frame"]):
            problems.append(f"{sh['name']}: frames {got}, planned ({sh['start_frame']}, {sh['end_frame']})")
        if sh["start_frame"] != expect:
            problems.append(f"{sh['name']}: starts at {sh['start_frame']}, expected {expect}")
        expect = sh["end_frame"]
        rep = check(mp4, W, H, fps, frames=sh["end_frame"] - sh["start_frame"])
        problems += [f"{sh['name']}: {x}" for x in rep["problems"]]
        files.append(mp4.resolve())
    if expect != total:
        problems.append(f"shards end at frame {expect}, plan has {total}")
    if problems:
        for x in problems:
            print(f"::error::{x}", flush=True)
        (out / "validation.json").write_text(json.dumps({"ok": False, "problems": problems}, indent=2))
        return 1
    print(f"[join] {len(files)} shards cover frames 0-{total - 1}", flush=True)

    story = json.loads((plan_dir / "story.json").read_text(encoding="utf-8"))
    work = Path(tempfile.mkdtemp(prefix="join_"))
    short = Short(story, None, work, width=W, height=H, fps=fps, voices=False, mode=plan["mode"],
                  log=lambda *x: None)
    if short.frames != plan["full_frames"]:
        print(f"::error::story rebuilds to {short.frames} frames, plan says {plan['full_frames']}")
        return 1
    wav = work / "soundtrack.wav"
    stats = short.soundtrack(wav)
    print(f"[join] soundtrack mixed ({(stats.get('final') or {}).get('integrated')} LUFS)", flush=True)
    lst = work / "shards.txt"
    lst.write_text("".join(f"file '{f}'\n" for f in files))
    video = out / f"{a.name}.mp4"
    dur = f"{total / fps:.6f}"
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
           "-t", dur, "-i", str(wav), "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy",
           "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-t", dur,
           "-movflags", "+faststart", "-metadata", f"title={short.skit.get('title', '')}",
           "-metadata", "comment=stickman shorts engine (sharded render)", str(video)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print(f"::error::join failed: {r.stderr[-600:]}")
        return 1
    full = not plan["partial"]
    rep = check(video, W, H, fps, frames=total,
                min_seconds=55 if plan["mode"] == "production" and full else None,
                max_seconds=60 if plan["mode"] == "production" and full else None, loudness=full)
    (out / "validation.json").write_text(json.dumps(rep, indent=2))
    meta = {**short.metadata(), "audio": {k: v for k, v in stats.items() if k != "graph"},
            "render": {"sharded": True, "shards": plan["shards"], "frames": total,
                       "join_seconds": round(time.time() - t0, 1)},
            "validation": rep}
    (out / f"{a.name}.json").write_text(json.dumps(meta, indent=2))
    for x in rep["problems"]:
        print(f"::error::{x}", flush=True)
    print(f"[join] {'OK' if rep['ok'] else 'FAILED'}: {video} ({rep.get('frames')} frames, "
          f"{rep.get('duration', 0):.2f} s) in {time.time() - t0:.0f}s", flush=True)
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
