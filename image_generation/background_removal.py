"""Cut anime characters out of their background (free, CPU).

Primary: the isnet-anime segmentation model (ONNX, ~170 MB, runs on CPU
with onnxruntime, which kokoro-onnx already installs). It is downloaded
once into models/rembg/ and cached by the GitHub workflow.

Fallback: flood-fill the near-white background from the image border.
Character prompts ask for a plain white background, so this works for
most generated or supplied sheets when the model cannot be downloaded.

Also provides `largest_figure`, which picks the tallest figure out of a
multi-view character sheet (e.g. the full-body front view on the left of
a turnaround sheet) so a supplied sheet can be used directly.
"""
from __future__ import annotations

from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ISNET_URL = "https://github.com/danielgatis/rembg/releases/download/v0.0.0/isnet-anime.onnx"
ISNET_MIN_BYTES = 150_000_000
_SESSIONS: dict = {}


def _download(url: str, dest: Path, min_bytes: int) -> Path:
    import requests
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    with requests.get(url, stream=True, timeout=120) as r:
        r.raise_for_status()
        with open(tmp, "wb") as f:
            for chunk in r.iter_content(chunk_size=4 * 1024 * 1024):
                f.write(chunk)
    if tmp.stat().st_size < min_bytes:
        tmp.unlink()
        raise RuntimeError(f"download too small: {url}")
    tmp.replace(dest)
    return dest


def isnet_model_path(model_dir: str | Path = "models/rembg", download: bool = True) -> Path | None:
    path = Path(model_dir) / "isnet-anime.onnx"
    if path.exists() and path.stat().st_size >= ISNET_MIN_BYTES:
        return path
    if not download:
        return None
    try:
        return _download(ISNET_URL, path, ISNET_MIN_BYTES)
    except Exception:
        return None


def _isnet_mask(img: Image.Image, model_path: Path) -> Image.Image:
    import onnxruntime as ort
    key = str(model_path)
    if key not in _SESSIONS:
        _SESSIONS[key] = ort.InferenceSession(key, providers=["CPUExecutionProvider"])
    sess = _SESSIONS[key]
    rgb = img.convert("RGB")
    x = np.asarray(rgb.resize((1024, 1024), Image.LANCZOS), dtype=np.float32)
    x = x / max(float(x.max()), 1e-6)
    x = x - np.array([0.485, 0.456, 0.406], dtype=np.float32)
    x = x.transpose(2, 0, 1)[None].astype(np.float32)
    pred = sess.run(None, {sess.get_inputs()[0].name: x})[0][0, 0]
    lo, hi = float(pred.min()), float(pred.max())
    pred = (pred - lo) / max(hi - lo, 1e-6)
    # sharpen the soft matte a little so edges stay clean against new backgrounds
    pred = np.clip((pred - 0.15) / 0.7, 0.0, 1.0)
    mask = Image.fromarray((pred * 255).astype(np.uint8), "L")
    return mask.resize(rgb.size, Image.LANCZOS)


def _floodfill_mask(img: Image.Image, threshold: int = 28) -> Image.Image:
    """Alpha mask: 0 where near-white background connects to the border."""
    rgb = img.convert("RGB")
    w, h = rgb.size
    work = rgb.copy()
    sentinel = (255, 0, 255)
    step = max(8, min(w, h) // 40)
    seeds = ([(x, 0) for x in range(0, w, step)] + [(x, h - 1) for x in range(0, w, step)] +
             [(0, y) for y in range(0, h, step)] + [(w - 1, y) for y in range(0, h, step)])
    for seed in seeds:
        px = work.getpixel(seed)
        if px == sentinel or min(px) < 255 - threshold * 2:
            continue
        ImageDraw.floodfill(work, seed, sentinel, thresh=threshold)
    arr = np.asarray(work)
    bg = (arr[..., 0] == 255) & (arr[..., 1] == 0) & (arr[..., 2] == 255)
    mask = Image.fromarray(np.where(bg, 0, 255).astype(np.uint8), "L")
    # soften the hard flood edge by one pixel
    return mask.filter(ImageFilter.GaussianBlur(0.8))


def remove_background(img: Image.Image, model_dir: str | Path = "models/rembg",
                      download: bool = True) -> tuple[Image.Image, str]:
    """Return (RGBA cutout, method) where method is 'isnet-anime' or 'floodfill'."""
    rgba = img.convert("RGBA")
    method = "floodfill"
    mask = None
    model = isnet_model_path(model_dir, download=download)
    if model is not None:
        try:
            mask = _isnet_mask(rgba, model)
            method = "isnet-anime"
        except Exception:
            mask = None
    if mask is None:
        mask = _floodfill_mask(rgba)
    if rgba.getextrema()[3][0] < 255:  # keep any transparency the source already had
        mask = Image.fromarray(np.minimum(np.asarray(mask), np.asarray(rgba.getchannel("A"))))
    rgba.putalpha(mask)
    return rgba, method


def _components(solid: np.ndarray) -> tuple[np.ndarray, list[tuple[int, int, int, int, int]]]:
    """Label connected components of a small boolean grid.

    Returns (labels, stats) where labels[y, x] is the 1-based component id
    and stats[i] = (y0, x0, y1, x1, cells) for component i + 1.
    """
    h, w = solid.shape
    labels = np.zeros(solid.shape, dtype=np.int32)
    stats = []
    for y in range(h):
        for x in range(w):
            if not solid[y, x] or labels[y, x]:
                continue
            label = len(stats) + 1
            q = deque([(y, x)])
            labels[y, x] = label
            y0 = y1 = y
            x0 = x1 = x
            n = 0
            while q:
                cy, cx = q.popleft()
                n += 1
                y0, y1, x0, x1 = min(y0, cy), max(y1, cy), min(x0, cx), max(x1, cx)
                for ny, nx in ((cy + 1, cx), (cy - 1, cx), (cy, cx + 1), (cy, cx - 1)):
                    if 0 <= ny < h and 0 <= nx < w and solid[ny, nx] and not labels[ny, nx]:
                        labels[ny, nx] = label
                        q.append((ny, nx))
            stats.append((y0, x0, y1, x1, n))
    return labels, stats


def largest_figure(cutout: Image.Image, pad_fraction: float = 0.03) -> Image.Image:
    """Crop an RGBA cutout to its tallest figure (the full-body view of a sheet)."""
    alpha = np.asarray(cutout.getchannel("A"))
    cell = max(4, max(alpha.shape) // 200)
    h, w = alpha.shape[0] // cell, alpha.shape[1] // cell
    if h == 0 or w == 0:
        return cutout
    grid = alpha[:h * cell, :w * cell].reshape(h, cell, w, cell).max(axis=(1, 3)) > 40
    labels, stats = _components(grid)
    candidates = [i for i, c in enumerate(stats) if c[4] >= 4]
    if not candidates:
        return cutout
    # a standing full-body view is the tallest and narrowest figure on a sheet
    best = max(candidates, key=lambda i: ((stats[i][2] - stats[i][0]) -
                                          0.3 * (stats[i][3] - stats[i][1]), stats[i][4]))
    y0, x0, y1, x1, _ = stats[best]
    box = [x0 * cell, y0 * cell, (x1 + 1) * cell, (y1 + 1) * cell]
    # keep only that figure: other figures overlapping its box are cleared
    keep = labels == best + 1
    keep = np.kron(keep, np.ones((cell, cell), dtype=bool))
    # grow by one cell so anti-aliased edges are not clipped
    keep = np.asarray(Image.fromarray(keep.astype(np.uint8) * 255)
                      .filter(ImageFilter.MaxFilter(2 * cell + 1))) > 0
    full_keep = np.pad(keep, ((0, alpha.shape[0] - keep.shape[0]),
                              (0, alpha.shape[1] - keep.shape[1])))
    out = cutout.copy()
    a = np.where(full_keep, np.asarray(out.getchannel("A")), 0).astype(np.uint8)
    out.putalpha(Image.fromarray(a, "L"))
    pad = int(max(box[2] - box[0], box[3] - box[1]) * pad_fraction)
    box = [max(0, box[0] - pad), max(0, box[1] - pad),
           min(cutout.width, box[2] + pad), min(cutout.height, box[3] + pad)]
    return out.crop(box)
