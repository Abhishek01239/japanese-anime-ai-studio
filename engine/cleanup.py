"""Cleanup: remove only temporary render chunks. Character references,
completed episodes and checkpoints are never deleted."""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

PROTECTED = {"characters", "output", "storage"}


def cleanup(work_dir: str | Path = "data/production") -> list[str]:
    removed = []
    root = Path(work_dir)
    if not root.exists():
        return removed
    for tmp in root.glob("*/tmp"):
        if tmp.is_dir():
            shutil.rmtree(tmp)
            removed.append(str(tmp))
    for f in root.rglob("*.concat.txt"):
        f.unlink()
        removed.append(str(f))
    return removed


if __name__ == "__main__":
    done = cleanup(sys.argv[1] if len(sys.argv) > 1 else "data/production")
    print(f"removed {len(done)} temporary items; permanent assets untouched")
