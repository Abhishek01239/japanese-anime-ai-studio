"""OpenToonz integration (optional 2D frame-by-frame path).

Exports a scene package (drawing PNGs + xsheet CSV) that OpenToonz can
import, and renders with the OpenToonz binary when one is installed.
This path is optional: the CPU animator and Blender backends are the
verified production paths. Status is always reported honestly.
"""
from __future__ import annotations

import csv
import shutil
import subprocess
from pathlib import Path


class OpenToonzEngine:
    def __init__(self):
        self.binary = shutil.which("opentoonz") or shutil.which("OpenToonz")

    def available(self) -> bool:
        return self.binary is not None

    def export_package(self, scene, characters, background, out_dir) -> Path:
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        for layer, path in background["layers"].items():
            shutil.copy2(path, out_dir / f"bg_{layer}.png")
        rows = []
        for name, info in characters.items():
            src = Path(info["dir"]) / "front.png"
            if src.exists():
                shutil.copy2(src, out_dir / f"{name}.png")
                rows.append({"frame": 1, "column": name, "drawing": f"{name}.png"})
        with open(out_dir / "xsheet.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=["frame", "column", "drawing"])
            w.writeheader()
            w.writerows(rows)
        (out_dir / "README.txt").write_text(
            "Import these drawings into OpenToonz (File > Load Level) and use "
            "xsheet.csv as the exposure sheet reference.\n", encoding="utf-8")
        return out_dir

    def render_package(self, package_dir, out_path) -> Path:
        if not self.available():
            raise RuntimeError("OpenToonz binary not installed; package exported only")
        r = subprocess.run([self.binary, "-o", str(out_path), str(package_dir)],
                           capture_output=True, text=True, timeout=3600)
        if r.returncode != 0:
            raise RuntimeError(f"OpenToonz render failed: {r.stderr[-400:]}")
        return Path(out_path)
