"""Locate the face of an anime character and build eye/mouth/face masks.

Detection uses nagadomi's lbpcascade_animeface (MIT licence), a tiny
OpenCV cascade trained on anime faces that runs instantly on CPU. It is
downloaded once into models/face_detect/. If OpenCV or the cascade is not
available, or nothing is detected, the face is estimated from the
character silhouette (full-body front views put the head at the top).

Region fractions are relative to the detected face box, which spans from
the bangs/forehead down to the chin.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

CASCADE_URL = ("https://raw.githubusercontent.com/nagadomi/lbpcascade_animeface/"
               "master/lbpcascade_animeface.xml")

# (x0, y0, x1, y1) as fractions of the face box
REGIONS = {
    "face": (0.06, 0.12, 0.94, 0.98),
    "eyes": (0.06, 0.22, 0.94, 0.56),
    "mouth": (0.28, 0.54, 0.72, 0.78),
}


def cascade_path(model_dir: str | Path = "models/face_detect", download: bool = True) -> Path | None:
    path = Path(model_dir) / "lbpcascade_animeface.xml"
    if path.exists() and path.stat().st_size > 100_000:
        return path
    if not download:
        return None
    try:
        import requests
        path.parent.mkdir(parents=True, exist_ok=True)
        r = requests.get(CASCADE_URL, timeout=60)
        r.raise_for_status()
        path.write_bytes(r.content)
        return path if path.stat().st_size > 100_000 else None
    except Exception:
        return None


def _detect_cascade(img: Image.Image, model_dir, download) -> list[tuple[int, int, int, int]]:
    try:
        import cv2
        classifier_cls = cv2.CascadeClassifier
    except (ImportError, AttributeError):  # OpenCV missing, or OpenCV 5 without cascades
        return []
    path = cascade_path(model_dir, download)
    if path is None:
        return []
    rgb = Image.new("RGB", img.size, (255, 255, 255))
    rgb.paste(img.convert("RGBA"), mask=img.convert("RGBA").getchannel("A"))
    gray = cv2.equalizeHist(cv2.cvtColor(np.asarray(rgb), cv2.COLOR_RGB2GRAY))
    min_side = max(24, min(img.size) // 40)
    faces = classifier_cls(str(path)).detectMultiScale(
        gray, scaleFactor=1.05, minNeighbors=4, minSize=(min_side, min_side))
    return [tuple(int(v) for v in f) for f in faces]


def _silhouette_estimate(img: Image.Image) -> tuple[int, int, int, int]:
    """Face box guess for a full-body front view: head at the top of the figure."""
    rgba = img.convert("RGBA")
    alpha = np.asarray(rgba.getchannel("A")) > 40
    if rgba.getextrema()[3][0] == 255:  # opaque image: treat near-white as background
        alpha = np.asarray(rgba.convert("L")) < 235
    rows = np.where(alpha.any(axis=1))[0]
    if rows.size == 0:
        h = img.height
        return int(img.width / 2 - 0.05 * h), int(0.05 * h), int(0.1 * h), int(0.1 * h)
    top, bottom = int(rows[0]), int(rows[-1])
    fig_h = bottom - top + 1
    size = int(0.10 * fig_h)
    y = top + int(0.05 * fig_h)
    band = alpha[y:y + size]
    cols = np.where(band.any(axis=0))[0]
    cx = int(cols.mean()) if cols.size else img.width // 2
    return cx - size // 2, y, size, size


def _recentre_on_skin(img: Image.Image, face: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    """Shift a face box sideways onto the skin it should cover.

    The cascade box drifts toward the hair on three-quarter views. Skin is
    the light, warm, low-saturation area (hair, scarves and the white
    background are excluded), so its centre marks where the face really is.
    """
    x, y, w, h = face
    x0, x1 = max(0, x - w // 4), min(img.width, x + w + w // 4)
    y0, y1 = max(0, y + h // 4), min(img.height, y + h)
    if x1 - x0 < 8 or y1 - y0 < 8:
        return face
    rgba = np.asarray(img.convert("RGBA").crop((x0, y0, x1, y1))).astype(int)
    r, g, b, a = rgba[..., 0], rgba[..., 1], rgba[..., 2], rgba[..., 3]
    skin = ((a > 128) & (r > 150) & (g > 100) & (b > 70) & (r >= g) & (g >= b)
            & (r - g < 70) & (r - b > 15) & (r + g + b < 735))
    if skin.sum() < 0.08 * w * h:
        return face
    cx = x0 + float(np.nonzero(skin)[1].mean())
    shift = int(round(cx - (x + w / 2)))
    shift = max(-w // 4, min(w // 4, shift))  # a nudge, never a different face
    return x + shift, y, w, h


def detect_face(img: Image.Image, model_dir: str | Path = "models/face_detect",
                download: bool = True) -> tuple[tuple[int, int, int, int], str]:
    """Return ((x, y, w, h), method) for the main face of a full-body image."""
    faces = _detect_cascade(img, model_dir, download)
    if faces:
        # the head of a standing figure is in the top third; prefer the largest there
        top_faces = [f for f in faces if f[1] + f[3] / 2 < img.height * 0.35] or faces
        best = max(top_faces, key=lambda f: f[2] * f[3])
        return _recentre_on_skin(img, best), "lbpcascade_animeface"
    return _silhouette_estimate(img), "silhouette"


def face_crop_box(face: tuple[int, int, int, int], image_size: tuple[int, int],
                  scale: float = 1.9) -> tuple[int, int, int, int]:
    """Square crop around the face with context (hair, neck) for img2img."""
    x, y, w, h = face
    side = min(int(max(w, h) * scale), image_size[0], image_size[1])
    cx, cy = x + w / 2, y + h * 0.45
    left = max(0, min(int(round(cx - side / 2)), image_size[0] - side))
    top = max(0, min(int(round(cy - side / 2)), image_size[1] - side))
    return left, top, left + side, top + side


def region_mask(size: tuple[int, int], face: tuple[int, int, int, int], region: str,
                offset: tuple[int, int] = (0, 0), feather: float = 0.06) -> Image.Image:
    """Feathered elliptical mask (L) of a face region.

    `face` is in source-image coordinates; `offset` is subtracted so the mask
    can be built for a crop. `feather` is relative to the face size.
    "features" is the eyes and mouth together (an expression change that
    keeps the face shape and outline).
    """
    if region == "features":
        eyes = region_mask(size, face, "eyes", offset, feather)
        mouth = region_mask(size, face, "mouth", offset, feather)
        return Image.fromarray(np.maximum(np.asarray(eyes), np.asarray(mouth)))
    x, y, w, h = face
    fx0, fy0, fx1, fy1 = REGIONS[region]
    ox, oy = offset
    box = [x + fx0 * w - ox, y + fy0 * h - oy, x + fx1 * w - ox, y + fy1 * h - oy]
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).ellipse(box, fill=255)
    radius = max(1.0, feather * max(w, h))
    return mask.filter(ImageFilter.GaussianBlur(radius))
