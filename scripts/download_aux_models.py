"""Download the small free CPU models used for character cutouts.

- isnet-anime (ONNX, ~170 MB): anime character background removal
- lbpcascade_animeface (OpenCV cascade, ~250 KB): anime face detection

Both are also fetched lazily on first use; running this first (and caching
models/rembg and models/face_detect in the workflow) avoids re-downloading.
Exits 0 even if a download fails: the pipeline then falls back to
flood-fill background removal and silhouette-based face estimates.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config.settings import load_settings
from image_generation.background_removal import isnet_model_path
from image_generation.face_regions import cascade_path


def main():
    s = load_settings()
    rembg = isnet_model_path(s.rembg_model_dir)
    print(f"isnet-anime background removal model: {rembg or 'unavailable (flood-fill fallback)'}")
    face = cascade_path(s.face_model_dir)
    print(f"anime face cascade: {face or 'unavailable (silhouette fallback)'}")


if __name__ == "__main__":
    main()
