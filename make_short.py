"""Make stickman comedy Shorts (vertical 1080x1920 MP4s), start to finish.

    python make_short.py                          # Groq writes a skit (or a built-in one)
    python make_short.py --idea "when the wifi goes down"
    python make_short.py --count 3                # three Shorts in a row
    python make_short.py --skit-file my_skit.json # your own skit (see AGENTS.md)
    python make_short.py --template last_slice    # a built-in 60-second story
    python make_short.py --mode preview           # fast 540x960 / 15 fps check

Videos land in data/shorts/<key>/<key>.mp4 with the skit and metadata next to them.
Production mode makes a 55-60 s 1080x1920 30 fps Short; frames render in
parallel on every CPU core (see scripts/render_video.py for all options).
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))


def make_one(settings, idea="", skit=None, out_root=None, seed=None, voices=True,
             mode="production", workers=None, validate=True) -> Path:
    from shorts.director import Short
    from shorts.render import MODES
    from shorts.skit import _clean, write_skit
    rng = random.Random(seed)
    if skit is not None:
        skit, source = _clean(skit), "provided"
    else:
        skit, source = write_skit(settings, idea, rng)
    key = time.strftime("short-%Y%m%d-%H%M%S")
    out_dir = Path(out_root or ROOT / "data" / "shorts") / key
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "skit.json").write_text(json.dumps(skit, indent=2, ensure_ascii=False),
                                       encoding="utf-8")
    t0 = time.time()
    m = MODES[mode]
    short = Short(skit, settings, out_dir / "work", width=m["width"], height=m["height"],
                  fps=m["fps"], voices=voices, mode=mode)
    out = short.render(out_dir / f"{key}.mp4", workers=workers)
    if validate:
        from shorts.validate import check
        rep = check(out, m["width"], m["height"], m["fps"], frames=short.frames,
                    min_seconds=55 if mode == "production" else None,
                    max_seconds=60 if mode == "production" else None, loudness=True)
        (out_dir / "validation.json").write_text(json.dumps(rep, indent=2), encoding="utf-8")
        print(f"[shorts] validation: {'OK' if rep['ok'] else rep['problems']}", flush=True)
        if not rep["ok"]:
            raise RuntimeError(f"rendered video failed validation: {rep['problems']}")
    (out_dir / "info.json").write_text(json.dumps(
        {"title": skit["title"], "source": source, "seconds": round(short.duration, 2),
         "render_seconds": round(time.time() - t0, 1), "video": str(out)}, indent=2),
        encoding="utf-8")
    print(f"[shorts] {skit['title']!r} ({source}, {short.duration:.1f}s) -> {out}", flush=True)
    return out


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--idea", default="", help="what the skit is about")
    p.add_argument("--count", type=int, default=1)
    p.add_argument("--skit-file", default=None, help="skit JSON to animate as is")
    p.add_argument("--out", default=None, help="output folder (default data/shorts)")
    p.add_argument("--no-voices", action="store_true", help="speech bubbles only, no TTS")
    p.add_argument("--template", default=None, help="built-in story: last_slice, gift_swap")
    p.add_argument("--mode", choices=["preview", "production"], default="production")
    p.add_argument("--workers", type=int, default=None, help="render processes (default: all cores)")
    args = p.parse_args(argv)
    from config.settings import load_settings
    settings = load_settings()
    skit = json.loads(Path(args.skit_file).read_text(encoding="utf-8")) if args.skit_file else None
    if args.template:
        from shorts.stories import template
        skit = template(args.template)
    made, failed = 0, 0
    for i in range(max(1, args.count)):
        try:
            make_one(settings, args.idea, skit, args.out, voices=not args.no_voices,
                     mode=args.mode, workers=args.workers)
            made += 1
        except Exception as e:  # noqa: BLE001 - one bad skit must not stop the batch
            failed += 1
            print(f"[shorts] Short {i + 1} failed: {e}", flush=True)
    print(f"[shorts] made {made}, failed {failed}", flush=True)
    return 0 if made else 1


if __name__ == "__main__":
    raise SystemExit(main())
