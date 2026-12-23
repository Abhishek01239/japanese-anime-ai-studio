"""Manage the sound-effect assets: validate, fetch approved CC0 files, generate
procedural fallbacks and write the attribution file.

    python scripts/sfx_assets.py validate          # every event playable, licences OK (exit 1 if not)
    python scripts/sfx_assets.py missing           # events without a recorded file
    python scripts/sfx_assets.py fetch             # download configured, approved CC0 assets
    python scripts/sfx_assets.py generate          # write procedural fallbacks for missing files
    python scripts/sfx_assets.py attribution       # write assets/sfx/ATTRIBUTION.md
    python scripts/sfx_assets.py all               # fetch, generate, validate, attribution

Downloads happen only for manifest entries with a `download` block (https URL,
SHA-256, licence in `allowed_licenses`) whose host is in `approved_sources`.
Nothing else is ever fetched; without such entries every sound is procedural.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main(argv=None) -> int:
    from audio.sfx_library import MANIFEST, ManifestError, SfxLibrary
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("command", choices=["validate", "missing", "fetch", "generate", "attribution", "all"])
    ap.add_argument("--manifest", default=str(MANIFEST))
    ap.add_argument("--out", default=str(ROOT / "assets" / "sfx" / "ATTRIBUTION.md"),
                    help="attribution file to write")
    ap.add_argument("--json", action="store_true", help="print the validation report as JSON")
    a = ap.parse_args(argv)
    try:
        lib = SfxLibrary(a.manifest, root=ROOT)
    except ManifestError as e:
        print(f"manifest error: {e}")
        return 1
    rc = 0
    cmds = ["fetch", "generate", "validate", "attribution"] if a.command == "all" else [a.command]
    for cmd in cmds:
        if cmd == "missing":
            miss = lib.missing()
            print("\n".join(miss) if miss else "every event has a recorded file")
        elif cmd == "fetch":
            res = lib.fetch()
            print(json.dumps(res, indent=2) if res else "no downloads configured (all sounds procedural)")
        elif cmd == "generate":
            made = lib.generate_fallbacks()
            print(f"procedural fallbacks ready for {len(made)} events")
        elif cmd == "validate":
            rep = lib.validate()
            if a.json:
                print(json.dumps(rep, indent=2))
            else:
                counts: dict[str, int] = {}
                for e in rep["events"].values():
                    counts[e["origin"]] = counts.get(e["origin"], 0) + 1
                print(f"{len(rep['events'])} events: {counts}")
                for p in rep["problems"]:
                    print("  PROBLEM:", p)
                print(f"  {len(rep['warnings'])} warnings (missing recorded files use the fallback)")
            rc = rc or (0 if rep["ok"] else 1)
        elif cmd == "attribution":
            Path(a.out).write_text(lib.attribution(), encoding="utf-8")
            print(f"wrote {a.out}")
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
