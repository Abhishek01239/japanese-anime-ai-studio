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


def _skin(rgba: np.ndarray) -> np.ndarray:
    r, g, b, a = (rgba[..., i].astype(int) for i in range(4))
    return ((a > 128) & (r > 140) & (g > 95) & (b > 65) & (r >= g) & (g >= b)
            & (r - g < 75) & (r - b > 12) & (r + g + b < 740))


def _fill_holes(mask: np.ndarray) -> np.ndarray:
    """Fill enclosed holes (eyes, mouth) of a boolean mask."""
    h, w = mask.shape
    # pad with background so the flood from the corner reaches everything outside
    # .copy(): Pillow 13 images made from numpy arrays share their buffer and
    # floodfill does not write to it
    pad = Image.fromarray(np.pad(~mask, 1, constant_values=True).astype(np.uint8) * 255,
                          "L").copy()
    ImageDraw.floodfill(pad, (0, 0), 128)
    outside = np.asarray(pad)[1:h + 1, 1:w + 1] == 128
    return ~outside


def _largest_component(mask: np.ndarray) -> np.ndarray:
    from image_generation.background_removal import _components
    labels, stats = _components(mask)
    if not stats:
        return mask
    best = max(range(len(stats)), key=lambda i: stats[i][4])
    return labels == best + 1


def _row_span(mask: np.ndarray) -> np.ndarray:
    """Fill each row between its leftmost and rightmost True pixel."""
    out = np.zeros_like(mask)
    for r_ in np.where(mask.any(axis=1))[0]:
        cols = np.nonzero(mask[r_])[0]
        out[r_, cols[0]:cols[-1] + 1] = True
    return out


def _clusters(idx: np.ndarray, gap: int) -> list[np.ndarray]:
    """Split sorted indices into runs separated by more than `gap`."""
    if idx.size == 0:
        return []
    cuts = np.where(np.diff(idx) > gap)[0] + 1
    return np.split(idx, cuts)


def face_geometry(img: Image.Image, face: tuple[int, int, int, int]) -> dict | None:
    """Measure the drawn face: outline, eye line, each eye, mouth and chin.

    The face is the largest skin area near the detector box (the box itself
    drifts and often runs past the chin on three-quarter views). The eye
    line is the lowest band of dark lines (lashes, pupils) inside the face
    outline; each eye is a run of non-skin columns along it; the mouth sits
    between the eyes and the chin. All boxes are (x0, y0, x1, y1) in image
    coordinates. Returns None when the face cannot be measured.
    """
    x, y, w, h = face
    x0, y0 = max(0, x - w // 6), max(0, y)
    x1, y1 = min(img.width, x + w + w // 6), min(img.height, y + h + h // 6)
    step = max(1, min(x1 - x0, y1 - y0) // 160)  # analyse at ~160 px for speed
    region = img.convert("RGBA").crop((x0, y0, x1, y1))
    small = region.resize((max(1, region.width // step), max(1, region.height // step)),
                          Image.NEAREST)
    rgba = np.asarray(small)
    skin = _skin(rgba)
    if skin.sum() < 0.08 * skin.size:
        return None
    skin = _largest_component(skin)
    outline = _row_span(_fill_holes(skin))
    widths = outline.sum(axis=1)
    rows = np.where(widths > 0)[0]
    top, bottom = int(rows[0]), int(rows[-1])
    if bottom - top < 12:
        return None
    # chin: last row where the face is still at least 30% of its widest
    chin = bottom
    for r_ in range(bottom, top, -1):
        if widths[r_] >= 0.3 * widths.max():
            chin = r_
            break
    fh = chin - top + 1
    # eye line: rows dense with dark pixels inside the outline, upper 70%
    lum = rgba[..., :3].astype(int).mean(axis=2)
    opaque = rgba[..., 3] > 128
    dark = outline & ~skin & (lum < 120) & opaque
    density = dark.sum(axis=1) / np.maximum(widths, 1)
    zone_lo, zone_hi = top + int(0.15 * fh), top + int(0.72 * fh)
    zone = density[zone_lo:zone_hi]
    if zone.size == 0 or zone.max() < 0.08:
        return None
    strong = np.where(zone >= 0.45 * zone.max())[0] + zone_lo
    # lowest cluster of strong rows (hair bangs give higher clusters)
    cluster = [int(strong[-1])]
    for r_ in strong[::-1][1:]:
        if cluster[-1] - r_ <= max(2, fh // 25):
            cluster.append(int(r_))
        else:
            break
    eye_top, eye_bot = min(cluster), max(cluster)
    eye_h = max(eye_bot - eye_top, int(0.12 * fh))
    eye_mid = (eye_top + eye_bot) / 2
    e_top, e_bot = eye_mid - 0.7 * eye_h, eye_mid + 0.95 * eye_h
    if chin - e_bot < 0.2 * fh:
        return None
    band = outline[int(e_top):int(e_bot) + 1].any(axis=0)
    cols = np.nonzero(band)[0]
    face_w = cols[-1] - cols[0] + 1
    # individual eyes: runs of columns along the eye line holding non-skin pixels
    rt, rb = max(top, eye_top - 1), min(chin, int(e_bot))
    eye_px = outline & ~skin & opaque
    eye_px[:rt] = False
    eye_px[rb + 1:] = False
    counts = eye_px.sum(axis=0)
    runs = _clusters(np.where(counts >= 2)[0], max(1, int(0.03 * face_w)))
    runs = [r for r in runs if r.size >= 0.07 * face_w]
    runs = sorted(sorted(runs, key=lambda r: -counts[r].sum())[:2], key=lambda r: r[0])
    eyes = []
    not_skin = ~_skin(rgba) & opaque
    for r in runs:
        c0, c1 = int(r[0]), int(r[-1]) + 1
        rws = np.where(eye_px[:, c0:c1].any(axis=1))[0]
        a, b = int(rws[0]), int(rws[-1])
        # the dark band can be just one lash line: grow up/down while the rows
        # are still mostly eye (iris, white, lashes), up to a plausible height
        limit = int(0.75 * (c1 - c0))
        while a > top and b - a < limit and not_skin[a - 1, c0:c1].mean() >= 0.3:
            a -= 1
        while b < chin and b - a < limit and not_skin[b + 1, c0:c1].mean() >= 0.3:
            b += 1
        eyes.append((float(c0), float(a), float(c1), float(b + 1)))
    if len(eyes) == 2:
        # a run can swallow side hair or shadow at the face edge: trim the outer
        # side of an eye much wider than the other (3/4 views differ less)
        wa, wb = eyes[0][2] - eyes[0][0], eyes[1][2] - eyes[1][0]
        if wb > 1.45 * wa:
            e = eyes[1]
            eyes[1] = (e[0], e[1], e[0] + 1.25 * wa, e[3])
        elif wa > 1.45 * wb:
            e = eyes[0]
            eyes[0] = (e[2] - 1.25 * wb, e[1], e[2], e[3])
    low = outline[int(e_bot):chin + 1].any(axis=0)
    lcols = np.nonzero(low)[0]
    mid = (lcols[0] + lcols[-1]) / 2
    if len(eyes) == 2:  # three-quarter views: the mouth sits under the gap between the eyes
        mid = 0.5 * mid + 0.5 * (eyes[0][2] + eyes[1][0]) / 2
    span = lcols[-1] - lcols[0] + 1
    m_top = e_bot + 0.38 * (chin - e_bot)
    m_bot = e_bot + 0.88 * (chin - e_bot)
    cheeks = skin.copy()
    cheeks[:int(e_bot)] = False
    cheeks[chin + 1:] = False
    skin_rgb = (np.median(rgba[cheeks][:, :3], axis=0) if cheeks.sum() > 4
                else np.median(rgba[skin][:, :3], axis=0))
    line_rgb = (np.percentile(rgba[dark][:, :3], 10, axis=0) if dark.sum() > 4
                else np.array([30, 20, 25]))

    def full(box):
        return tuple(float(v * step + o) for v, o in zip(box, (x0, y0, x0, y0)))

    return {
        "small": small, "region": (x0, y0, x1, y1), "step": step,
        "outline": outline, "eye_pixels": eye_px,
        "top": top * step + y0, "chin": chin * step + y0,
        "eye_box": full((cols[0], e_top, cols[-1] + 1, e_bot)),
        "eyes": [full(e) for e in eyes],
        "mouth_box": full((mid - 0.24 * span, m_top, mid + 0.24 * span, m_bot)),
        "mouth_centre": (float(mid * step + x0), float((e_bot + 0.62 * (chin - e_bot)) * step + y0)),
        "face_width": float(face_w * step),
        "skin_rgb": tuple(int(v) for v in skin_rgb),
        "line_rgb": tuple(int(v) for v in line_rgb),
    }


def _small_to_full(img_size, geom, arr_or_box) -> Image.Image:
    x0, y0, x1, y1 = geom["region"]
    small = geom["small"]
    if isinstance(arr_or_box, np.ndarray):
        m = Image.fromarray(arr_or_box.astype(np.uint8) * 255, "L")
        m = m.resize((x1 - x0, y1 - y0), Image.BILINEAR)
        full = Image.new("L", img_size, 0)
        full.paste(m, (x0, y0))
        return full
    full = Image.new("L", img_size, 0)
    ImageDraw.Draw(full).ellipse([float(v) for v in arr_or_box], fill=255)
    return full


def feature_masks(img: Image.Image, face: tuple[int, int, int, int],
                  feather: float = 0.035, geom: dict | None = None) -> dict[str, Image.Image] | None:
    """Face, eye and mouth masks (full image size, L) measured from the face itself.

    Returns None when the face cannot be measured; callers then fall back to
    fixed fractions of the box.
    """
    geom = geom or face_geometry(img, face)
    if geom is None:
        return None
    face_arr = np.asarray(Image.fromarray(geom["outline"].astype(np.uint8) * 255)
                          .filter(ImageFilter.MaxFilter(3))) > 0
    fh = geom["chin"] - geom["top"]
    radius = max(1.0, feather * fh)
    eyes = _small_to_full(img.size, geom, geom["eye_box"])
    d = ImageDraw.Draw(eyes)
    for ex0, ey0, ex1, ey1 in geom["eyes"]:  # each eye in full, lashes to lower lid
        px, py = 0.22 * (ex1 - ex0), 0.35 * (ey1 - ey0)
        d.ellipse([ex0 - px, ey0 - py, ex1 + px, ey1 + py], fill=255)
    out = {"face": _small_to_full(img.size, geom, face_arr),
           "eyes": eyes,
           "mouth": _small_to_full(img.size, geom, geom["mouth_box"])}
    out = {k: v.filter(ImageFilter.GaussianBlur(radius)) for k, v in out.items()}
    out["features"] = Image.fromarray(np.maximum(np.asarray(out["eyes"]),
                                                 np.asarray(out["mouth"])))
    return out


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
