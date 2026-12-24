"""CI planning step: freeze the story and split the frames into shards.

    python scripts/ci/plan_render.py --mode production --template last_slice --shards 1 --out plan
    python scripts/ci/plan_render.py --mode preview --template groq --idea "..." --preview-seconds 15

Writes <out>/story.json (the story every later job renders, so the Groq writer
runs once and all shards draw the same video) and <out>/plan.json:

    {"mode", "width", "height", "fps", "duration", "frames" (to render),
     "full_frames", "partial", "shards": [{"index", "name", "start_frame",
     "end_frame", "start", "seconds"}]}

Shards are contiguous frame ranges covering 0 .. frames exactly once
(shorts.render.check_plan). `start` / `seconds` are exact multiples of 1/fps,
so `render_video.py --start S --seconds N` renders exactly that range. When
GITHUB_OUTPUT is set, `matrix`, `frames`, `duration` and `shards` are written
to it for the workflow. Exit 1 on an invalid input or story.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

TEMPLATES = ("cookie_chase", "last_slice", "gift_swap", "pizza_heist")


def fail(msg: str) -> int:
    print(f"::error::{msg}", flush=True)
    return 1


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--mode", choices=["preview", "production"], required=True)
    p.add_argument("--template", required=True, help="a built-in template, or groq")
    p.add_argument("--idea", default="")
    p.add_argument("--shards", default="1")
    p.add_argument("--preview-seconds", default="", help="blank = the whole story")
    p.add_argument("--voices", default="false")
    p.add_argument("--style", choices=["stick", "cartoon"], default="stick")
    p.add_argument("--seed", type=int, default=None)
    p.add_argument("--out", default="plan")
    a = p.parse_args(argv)

    # inputs arrive as strings from workflow_dispatch: check them before use
    if a.template not in TEMPLATES + ("groq",):
        return fail(f"unknown template {a.template!r}")
    if not a.shards.isdigit() or not 1 <= int(a.shards) <= 4:
        return fail("shards must be 1, 2, 3 or 4")
    shards = int(a.shards)
    voices = a.voices.strip().lower() == "true"
    if voices and shards > 1:
        return fail("voices change line timing per run; render voiced Shorts with shards=1")
    seconds = None
    if a.preview_seconds.strip():
        if a.mode != "preview":
            return fail("preview_seconds is only for mode=preview (production renders the whole story)")
        try:
            seconds = float(a.preview_seconds)
        except ValueError:
            return fail(f"preview_seconds {a.preview_seconds!r} is not a number")
        if not 1 <= seconds <= 60:
            return fail("preview_seconds must be between 1 and 60")
    if len(a.idea) > 300:
        return fail("idea is longer than 300 characters")

    from agents.team import LLM, Board, critique, write_story
    from shorts.director import Short
    from shorts.render import MODES, _batches, check_plan
    from shorts.timeline import TimelineError

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    log = lambda m: print(m, flush=True)  # noqa: E731
    board, llm = Board(out, log), LLM(log=log)
    rng = random.Random(a.seed)
    template = None if a.template == "groq" else a.template
    if a.template == "groq" and not llm.available:
        log("::warning::GROQ_API_KEY is not set: the writer falls back to a built-in story")
    story = board.run(board.task("2 Story writer", "write the story"),
                      lambda t: write_story(t, llm, a.idea, rng, template))
    try:
        story = board.run(board.task("2 Story critic", "validate and review the story"),
                          lambda t: critique(t, llm, story, a.mode, rounds=2 if llm.available else 0,
                                             fallback=True))
    except TimelineError as e:
        return fail("invalid story: " + "; ".join(e.problems))

    m = MODES[a.mode]
    story = json.loads(json.dumps(story))        # what the JSON file will hold
    short = Short(story, None, out / "work", width=m["width"], height=m["height"], fps=m["fps"],
                  voices=False, mode=a.mode, log=lambda *x: None, style=a.style)
    fps = m["fps"]
    frames = short.frames if seconds is None else min(short.frames, int(round(seconds * fps)))
    # a shard needs enough frames for libx264's B-frame delay (see shorts.render.MIN_TAIL)
    # and to be worth a runner: at least 2 s of video
    shards = max(1, min(shards, frames // (2 * fps)))
    per = -(-frames // shards)
    ranges = _batches(frames, shards, per)
    check_plan(ranges, 0, frames)
    plan = {"mode": a.mode, "style": a.style, "width": m["width"], "height": m["height"], "fps": fps,
            "duration": round(short.duration, 3), "frames": frames, "full_frames": short.frames,
            "partial": frames != short.frames, "title": short.skit.get("title", ""),
            "shards": [{"index": i, "name": f"shard_{i:02d}", "start_frame": s, "end_frame": e,
                        "start": f"{s / fps:.6f}", "seconds": f"{(e - s) / fps:.6f}"}
                       for i, (s, e) in enumerate(ranges)]}
    # freeze the story as the critic returned it: every later job compiles it again.
    # (short.skit, the compiled form, does not always validate when loaded again:
    # a sound moved onto a delayed punchline can fall past its beat's end)
    (out / "story.json").write_text(json.dumps(story, indent=2, ensure_ascii=False), encoding="utf-8")
    (out / "plan.json").write_text(json.dumps(plan, indent=2), encoding="utf-8")
    import shutil
    shutil.rmtree(out / "work", ignore_errors=True)
    log(f"[plan] {a.mode} {a.style} {m['width']}x{m['height']} @ {fps} fps: {frames} of {short.frames} frames "
        f"({short.duration:.2f} s story), {len(ranges)} shard(s): "
        + ", ".join(f"{s}-{e - 1}" for s, e in ranges))
    gh = os.environ.get("GITHUB_OUTPUT")
    if gh:
        with open(gh, "a", encoding="utf-8") as f:
            f.write(f"matrix={json.dumps({'include': plan['shards']})}\n")
            f.write(f"frames={frames}\nduration={plan['duration']}\nshards={len(ranges)}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
