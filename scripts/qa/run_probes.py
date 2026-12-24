"""QA: run the independent motion / scene / story probes on built Shorts (Agent 7).

    python scripts/qa/run_probes.py                       # every template
    python scripts/qa/run_probes.py --template pizza_heist --report qa_out/
    python scripts/qa/run_probes.py --story my_story.json

Builds each Short (no rendering, about a second each), samples every frame at
30 fps with qa.probes and prints a table; with --report writes probes.json and
probes.md. Exit 1 when a CRITICAL or HIGH probe fails.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

TEMPLATES = ["pizza_heist", "last_slice", "gift_swap", "cookie_chase"]


def build(story: dict, work: str):
    from shorts.director import Short
    return Short(story, work_dir=work, width=1080, height=1920, fps=30, voices=False, log=lambda *a: None)


def run(stories: dict[str, dict]) -> dict:
    from audio.sfx_library import SfxLibrary
    from qa.probes import run_all
    events = set(SfxLibrary().entries)
    out = {}
    with tempfile.TemporaryDirectory() as work:
        for name, story in stories.items():
            out[name] = run_all(build(story, work), events)
    return out


def markdown(res: dict) -> str:
    names = list(res)
    probes = [r["name"] for r in res[names[0]]]
    lines = ["| Probe | Severity | " + " | ".join(names) + " |", "|---|---|" + "---|" * len(names)]
    for i, p in enumerate(probes):
        cells = []
        for n in names:
            r = res[n][i]
            v = r["value"] if not isinstance(r["value"], (dict, list)) else "see json"
            cells.append(("PASS" if r["ok"] else "**FAIL**") + f" ({v})")
        lines.append(f"| {p} | {res[names[0]][i]['severity']} | " + " | ".join(cells) + " |")
    lines.append("")
    for n in names:
        for r in res[n]:
            if not r["ok"]:
                lines.append(f"- **{n}: {r['name']}** ({r['severity']}): " + "; ".join(map(str, r["detail"][:5])))
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    from shorts.stories import template
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--template", action="append", choices=TEMPLATES)
    ap.add_argument("--story", action="append", help="a story JSON file")
    ap.add_argument("--report", default=None, help="folder for probes.json / probes.md")
    a = ap.parse_args(argv)
    stories = {t: template(t) for t in (a.template or ([] if a.story else TEMPLATES))}
    for p in a.story or []:
        stories[Path(p).stem] = json.loads(Path(p).read_text())
    res = run(stories)
    md = markdown(res)
    if a.report:
        out = Path(a.report)
        out.mkdir(parents=True, exist_ok=True)
        (out / "probes.json").write_text(json.dumps(res, indent=2, default=str))
        (out / "probes.md").write_text(md)
    print(md)
    bad = [r for rs in res.values() for r in rs if not r["ok"] and r["severity"] in ("CRITICAL", "HIGH")]
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
