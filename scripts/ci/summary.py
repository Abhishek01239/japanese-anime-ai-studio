"""Write a GitHub job summary for a render, and annotate its problems.

    python scripts/ci/summary.py --out output [--title "Generate YouTube Short"]

Reads <out>/validation.json, <out>/youtube_short.json and <out>/agent_board.json
(whichever exist) and appends a markdown table to $GITHUB_STEP_SUMMARY (or
prints it). Every validation problem and blocked agent becomes an ::error::
line. It never fails the job itself: the render and validation steps do that.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path


def _load(p: Path):
    try:
        return json.loads(p.read_text())
    except (OSError, ValueError):
        return None


def _faststart(atoms: list) -> bool:
    return "moov" in atoms and "mdat" in atoms and atoms.index("moov") < atoms.index("mdat")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="output")
    ap.add_argument("--name", default="youtube_short")
    ap.add_argument("--title", default="Generate YouTube Short")
    a = ap.parse_args(argv)
    out = Path(a.out)
    val = _load(out / "validation.json")
    meta = _load(out / f"{a.name}.json") or {}
    board = _load(out / "agent_board.json")
    lines = [f"## {a.title}", ""]
    if val is None:
        lines += ["**No validation report**: the render did not finish. See the logs artifact.", ""]
        print("::error::no validation report: the render did not finish")
    else:
        ok = val.get("ok")
        lines += [f"**Result: {'PASSED' if ok else 'FAILED'}**", "", "| Check | Value |", "|---|---|"]
        lr = val.get("loudness") or {}
        r = meta.get("render") or {}
        rows = [("Size", f"{val.get('width')}x{val.get('height')}"),
                ("Frame rate", val.get("fps")), ("Frames", val.get("frames")),
                ("Duration", f"{val.get('duration', 0):.2f} s" if val.get("duration") else None),
                ("Video", f"{val.get('video_codec')} {val.get('pix_fmt')}"),
                ("Audio", f"{val.get('audio_codec')} {val.get('sample_rate')} Hz x{val.get('channels')}"),
                ("A/V drift", f"{val.get('av_drift')} s" if "av_drift" in val else None),
                ("Loudness", f"{lr.get('integrated')} LUFS, {lr.get('true_peak')} dBTP" if lr else None),
                ("Faststart", "yes" if _faststart(val.get("atoms") or []) else "no"),
                ("Size on disk", f"{val.get('size_bytes', 0) / 1e6:.1f} MB" if val.get("size_bytes") else None),
                ("Workers", r.get("workers")), ("Retries", r.get("retries")),
                ("Render time", f"{(r.get('seconds') or {}).get('total')} s" if r.get("seconds") else None),
                ("Shards", len(r["shards"]) if r.get("sharded") else None)]
        lines += [f"| {k} | {v} |" for k, v in rows if v not in (None, "None None", "")]
        for pr in val.get("problems") or []:
            lines.append(f"- problem: {pr}")
            print(f"::error::{pr}")
    if board:
        tasks = board.get("tasks") if isinstance(board, dict) else board
        blocked = [t for t in tasks or [] if isinstance(t, dict) and t.get("status") not in ("COMPLETED", None)]
        lines += ["", f"Agents: {len(tasks or [])} tasks, {len(blocked)} not completed"]
        for t in blocked:
            print(f"::warning::agent {t.get('agent')}: {t.get('title')} is {t.get('status')}")
    text = "\n".join(lines) + "\n"
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(text)
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
