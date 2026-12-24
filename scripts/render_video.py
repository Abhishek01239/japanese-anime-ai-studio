"""Render a stickman Short in preview or production mode, then validate it.

    python scripts/render_video.py --mode preview                     # 540x960, 15 fps
    python scripts/render_video.py --mode production                  # 1080x1920, 30 fps, 55-60 s
    python scripts/render_video.py --template gift_swap --workers 4
    python scripts/render_video.py --story my_story.json --out out/   # your own story JSON
    python scripts/render_video.py --idea "monday mornings"           # Groq writes it (GROQ_API_KEY)
    python scripts/render_video.py --mode preview --seconds 10        # only the first 10 s (fast iteration)
    python scripts/render_video.py --mode production --start 20 --seconds 5   # a 5 s slice at full quality
    python scripts/render_video.py --backend frames                   # numbered PNG frames on disk, validated

Writes <out>/<name>.mp4, <name>.json (metadata), story.json, validation.json
and render.log. Exit code 1 if rendering or validation fails.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--mode", choices=["preview", "production"], default="preview")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--template", default=None, help="built-in story (last_slice, gift_swap)")
    g.add_argument("--story", default=None, help="story JSON file")
    g.add_argument("--idea", default=None, help="let Groq write a story about this")
    p.add_argument("--out", default=str(ROOT / "output"), help="output folder")
    p.add_argument("--name", default="youtube_short")
    p.add_argument("--workers", type=int, default=None, help="render processes (default: nproc)")
    p.add_argument("--voices", action="store_true", help="speak lines with the local TTS")
    p.add_argument("--style", choices=["stick", "cartoon"], default="stick",
                   help="stick figures (default) or cartoon puppets for cast members with a package")
    p.add_argument("--seed", type=int, default=None)
    p.add_argument("--keep-temp", action="store_true")
    p.add_argument("--seconds", type=float, default=None, help="render only this many seconds")
    p.add_argument("--start", type=float, default=0.0, help="start at this time (seconds)")
    p.add_argument("--backend", choices=["segments", "frames"], default="segments",
                   help="segments: workers encode H.264 directly (default); frames: PNG files on disk")
    p.add_argument("--batch-size", type=int, default=None, help="frames per batch (default ~3 per worker)")
    p.add_argument("--max-memory-mb", type=int, default=None, help="memory budget for the workers")
    p.add_argument("--preset", default=None, help="x264 preset (default: medium, preview veryfast)")
    p.add_argument("--crf", type=int, default=None, help="x264 CRF (default: 20, preview 23)")
    p.add_argument("--retries", type=int, default=2, help="retries per failed batch")
    args = p.parse_args(argv)

    from shorts.director import Short
    from shorts.render import MODES
    from shorts.stories import template
    from shorts.validate import check

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    log_f = open(out / "render.log", "a", encoding="utf-8")

    def log(msg):
        line = f"{time.strftime('%H:%M:%S')} {msg}"
        print(line, flush=True)
        log_f.write(line + "\n")
        log_f.flush()

    settings = None
    if args.story:
        story = json.loads(Path(args.story).read_text(encoding="utf-8"))
    elif args.idea is not None:
        from config.settings import load_settings
        from shorts.skit import write_skit
        settings = load_settings()
        story, source = write_skit(settings, args.idea, random.Random(args.seed))
        log(f"story source: {source}")
    else:
        story = template(args.template or "last_slice")
    if args.voices and settings is None:
        from config.settings import load_settings
        settings = load_settings()
    m = MODES[args.mode]
    t0 = time.time()
    short = Short(story, settings, out / "work", width=m["width"], height=m["height"], fps=m["fps"],
                  voices=args.voices, mode=args.mode, log=log, style=args.style)
    (out / "story.json").write_text(json.dumps(short.skit, indent=2, ensure_ascii=False), encoding="utf-8")
    log(f"timeline: {short.duration:.2f}s, {short.frames} frames, {len(short.tl.beats)} beats, "
        f"{len(short.tl.sounds)} sounds, {len(short.tl.vfx)} effects")
    video = short.render(out / f"{args.name}.mp4", workers=args.workers, log=log,
                         keep_temp=args.keep_temp, backend=args.backend, start=args.start,
                         seconds=args.seconds, per_batch=args.batch_size, preset=args.preset,
                         crf=args.crf, max_memory_mb=args.max_memory_mb, retries=args.retries)
    rendered = json.loads(video.with_suffix(".json").read_text())["render"]["frames"]
    full = rendered == short.frames
    rep = check(video, m["width"], m["height"], m["fps"], frames=rendered,
                min_seconds=55 if args.mode == "production" and full else None,
                max_seconds=60 if args.mode == "production" and full else None, loudness=full)
    (out / "validation.json").write_text(json.dumps(rep, indent=2), encoding="utf-8")
    log(f"validation: {'OK' if rep['ok'] else 'FAILED ' + '; '.join(rep['problems'])}")
    log(f"total {time.time() - t0:.0f}s -> {video}")
    return 0 if rep["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
