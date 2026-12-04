"""Validate generated images: readable, sized, not blank."""
from __future__ import annotations

from pathlib import Path

from PIL import Image


def validate_image(path: str | Path, min_width: int = 64, min_height: int = 64):
    path = Path(path)
    if not path.exists():
        return False, "file missing"
    try:
        with Image.open(path) as img:
            img.verify()
        with Image.open(path) as img:
            w, h = img.size
            if w < min_width or h < min_height:
                return False, f"too small: {w}x{h}"
            small = img.convert("L").resize((32, 32))
            pixels = list(small.getdata())
            mean = sum(pixels) / len(pixels)
            var = sum((p - mean) ** 2 for p in pixels) / len(pixels)
            if var < 5:
                return False, "image appears blank/flat"
            return True, f"{w}x{h} variance={var:.1f}"
    except Exception as e:
        return False, f"unreadable: {e}"
