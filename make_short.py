"""Make stickman comedy Shorts (vertical 1080x1920 MP4s), start to finish.

    python make_short.py                          # Groq writes a skit (or a built-in one)
    python make_short.py --idea "when the wifi goes down"
    python make_short.py --count 3                # three Shorts in a row
    python make_short.py --skit-file my_skit.json # your own skit (see AGENTS.md)

Videos land in data/shorts/<key>/<key>.mp4 with the skit next to them.
Runs on any CPU in about real time (a 20 s Short renders in ~20-40 s).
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


def make_one(settings, idea="", skit=None, out_root=None, seed=None, voices=True) -> Path:
    from shorts.director import Short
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
    short = Short(skit, settings, out_dir / "work", voices=voices)
    out = short.render(out_dir / f"{key}.mp4")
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
    args = p.parse_args(argv)
    from config.settings import load_settings
    settings = load_settings()
    skit = json.loads(Path(args.skit_file).read_text(encoding="utf-8")) if args.skit_file else None
    made, failed = 0, 0
    for i in range(max(1, args.count)):
        try:
            make_one(settings, args.idea, skit, args.out, voices=not args.no_voices)
            made += 1
        except Exception as e:  # noqa: BLE001 - one bad skit must not stop the batch
            failed += 1
            print(f"[shorts] Short {i + 1} failed: {e}", flush=True)
    print(f"[shorts] made {made}, failed {failed}", flush=True)
    return 0 if made else 1


if __name__ == "__main__":
    raise SystemExit(main())
