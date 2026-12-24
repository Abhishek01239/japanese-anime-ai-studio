"""Validate a cartoon character package (C2).

    python scripts/cartoon/check_character.py assets/cartoon/max [more packages...]

Prints every problem (schema, missing files, SVG subset, palette colours,
pivots) and exits 1 if any package has one.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from animation.cartoon.assets import validate  # noqa: E402


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__.strip())
        return 2
    bad = 0
    for path in argv:
        probs = validate(path)
        if probs:
            bad += 1
            print(f"[check] {path}: {len(probs)} problem(s)")
            for p in probs:
                print(f"  - {p}")
        else:
            print(f"[check] {path}: ok")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
