"""Paint rough expression guides onto a face before it is repainted.

Img2img keeps the shapes it starts from, which is why an SDXL edit that
starts from the neutral face only nudges it: eyes stay open and mouths stay
shut. Here the target shapes are drawn first (eyelids closed, a smile, an
open mouth) in the character's own skin and line colours, and the sampler
then only has to clean the drawing up in style. This is the same idea as
an animator's rough key drawing.

Everything works in image coordinates using the measurements from
`face_regions.face_geometry`.
"""
from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from image_generation.face_regions import _small_to_full

# expression -> (eye shape, mouth shape)
GUIDES = {
    "eyes_closed": ("closed", None),
    "mouth_open": (None, "talk"),
    "happy": ("smile", "grin"),
    "surprised": ("wide", "o"),
    "determined": ("narrow", "line"),
    "sad": ("droop", "frown"),
    "angry": ("narrow", "shout"),
    "curious": (None, "small_o"),
    "warm": ("smile", "smile"),
}


def _darker(rgb, k):
    return tuple(int(max(0, c * k)) for c in rgb)


def _arc(draw, box, up: bool, colour, width):
    """A lash line: up=True is a happy '^' curve, False a closed '︶' curve."""
    x0, y0, x1, y1 = box
    pts = []
    for i in range(25):
        t = i / 24
        px = x0 + (x1 - x0) * t
        bulge = math.sin(math.pi * t)
        py = (y1 - (y1 - y0) * bulge) if up else (y0 + (y1 - y0) * bulge)
        pts.append((px, py))
    draw.line(pts, fill=colour, width=width, joint="curve")


def _erase(img: Image.Image, mask: Image.Image, rgb) -> Image.Image:
    fill = Image.new("RGB", img.size, rgb)
    out = img.convert("RGB").copy()
    out.paste(fill, (0, 0), mask)
    return out


def _eye_mask(img_size, geom, eye) -> Image.Image:
    """The whole drawn eye: an ellipse around the measured eye box.

    Colour alone cannot separate eyes from skin (amber and brown irises
    pass a skin test), so the box is covered completely.
    """
    ex0, ey0, ex1, ey1 = eye
    px, py = 0.1 * (ex1 - ex0), 0.18 * (ey1 - ey0)
    m = Image.new("L", img_size, 0)
    ImageDraw.Draw(m).ellipse([ex0 - px, ey0 - py, ex1 + px, ey1 + py], fill=255)
    return m.filter(ImageFilter.GaussianBlur(max(1.0, 0.04 * (ex1 - ex0))))


def paint_eyes(img: Image.Image, geom: dict, shape: str) -> Image.Image:
    out = img.convert("RGB")
    if not geom["eyes"]:
        return out
    skin, line = geom["skin_rgb"], geom["line_rgb"]
    centre = sum((e[0] + e[2]) / 2 for e in geom["eyes"]) / len(geom["eyes"])
    for eye in geom["eyes"]:
        ex0, ey0, ex1, ey1 = eye
        ew, eh = ex1 - ex0, ey1 - ey0
        lw = max(2, int(round(0.07 * ew)))
        # x of the inner (nose-side) and outer corner of this eye
        inner_left = (ex0 + ex1) / 2 > centre if len(geom["eyes"]) == 2 else False
        xi, xo = (ex0, ex1) if inner_left else (ex1, ex0)
        if shape in ("closed", "smile"):
            out = _erase(out, _eye_mask(out.size, geom, eye), skin)
            d = ImageDraw.Draw(out)
            cy = ey0 + 0.55 * eh
            if shape == "closed":      # relaxed closed lid, lashes curving down
                _arc(d, (ex0, cy - 0.06 * eh, ex1, cy + 0.16 * eh), False, line, lw)
            else:                      # happy closed eyes '^ ^'
                _arc(d, (ex0 + 0.05 * ew, cy - 0.22 * eh, ex1 - 0.05 * ew, cy + 0.08 * eh),
                     True, line, lw)
        elif shape in ("narrow", "droop"):
            # lower the upper lid: angry slants down to the nose, sad to the ear
            d = ImageDraw.Draw(out)
            hi, lo = ey0 + 0.22 * eh, ey0 + 0.42 * eh
            yi, yo = (lo, hi) if shape == "narrow" else (hi, lo)
            d.polygon([(xi, ey0 - 0.15 * eh), (xo, ey0 - 0.15 * eh), (xo, yo), (xi, yi)],
                      fill=skin)
            d.line([(xi, yi), (xo, yo)], fill=line, width=lw + 1)
        elif shape == "wide":          # small pupils, white around them
            d = ImageDraw.Draw(out)
            cx, cy = (ex0 + ex1) / 2, ey0 + 0.55 * eh
            r = 0.16 * min(ew, eh)
            d.ellipse([cx - 0.32 * ew, cy - 0.3 * eh, cx + 0.32 * ew, cy + 0.32 * eh],
                      fill=(250, 250, 250))
            d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=line)
    return out


def paint_mouth(img: Image.Image, geom: dict, shape: str) -> Image.Image:
    out = img.convert("RGB")
    skin, line = geom["skin_rgb"], geom["line_rgb"]
    fw = geom["face_width"]
    cx, cy = geom["mouth_centre"]
    mw = 0.17 * fw
    # cover the existing mouth with skin first
    m = Image.new("L", out.size, 0)
    mx0, my0, mx1, my1 = geom["mouth_box"]
    ImageDraw.Draw(m).ellipse([mx0, my0, mx1, my1], fill=255)
    out = _erase(out, m.filter(ImageFilter.GaussianBlur(2)), skin)
    d = ImageDraw.Draw(out)
    inside = (110, 35, 45)
    tongue = (215, 110, 110)
    lw = max(2, int(round(0.012 * fw)))
    if shape == "talk":
        box = [cx - 0.42 * mw, cy - 0.22 * mw, cx + 0.42 * mw, cy + 0.38 * mw]
        d.ellipse(box, fill=inside, outline=line, width=lw)
        d.ellipse([cx - 0.26 * mw, cy + 0.08 * mw, cx + 0.26 * mw, cy + 0.36 * mw], fill=tongue)
    elif shape == "grin":            # open smile: 'D' shape
        d.chord([cx - 0.55 * mw, cy - 0.45 * mw, cx + 0.55 * mw, cy + 0.55 * mw], 0, 180,
                fill=inside, outline=line, width=lw)
        d.chord([cx - 0.32 * mw, cy + 0.1 * mw, cx + 0.32 * mw, cy + 0.52 * mw], 0, 180,
                fill=tongue)
    elif shape == "o":               # surprised 'O'
        d.ellipse([cx - 0.24 * mw, cy - 0.3 * mw, cx + 0.24 * mw, cy + 0.42 * mw],
                  fill=inside, outline=line, width=lw)
    elif shape == "small_o":
        d.ellipse([cx - 0.14 * mw, cy - 0.12 * mw, cx + 0.14 * mw, cy + 0.2 * mw],
                  fill=inside, outline=line, width=lw)
    elif shape == "shout":           # angry: wide open, flat top with teeth
        d.chord([cx - 0.5 * mw, cy - 0.5 * mw, cx + 0.5 * mw, cy + 0.6 * mw], 0, 180,
                fill=inside, outline=line, width=lw)
        d.rectangle([cx - 0.42 * mw, cy - 0.02 * mw, cx + 0.42 * mw, cy + 0.1 * mw],
                    fill=(250, 250, 250))
    elif shape == "smile":
        _arc(d, (cx - 0.4 * mw, cy - 0.12 * mw, cx + 0.4 * mw, cy + 0.12 * mw), False, line, lw)
    elif shape == "frown":
        _arc(d, (cx - 0.3 * mw, cy - 0.1 * mw, cx + 0.3 * mw, cy + 0.08 * mw), True, line, lw)
    elif shape == "line":
        d.line([(cx - 0.3 * mw, cy), (cx + 0.3 * mw, cy + 0.02 * mw)], fill=line, width=lw)
    return out


def paint_guide(img: Image.Image, geom: dict, name: str) -> Image.Image:
    """The face with the rough shapes of expression/overlay `name` drawn in."""
    eyes, mouth = GUIDES.get(name, (None, None))
    src = img.convert("RGB")
    out = src
    if eyes:
        out = paint_eyes(out, geom, eyes)
    if mouth:
        out = paint_mouth(out, geom, mouth)
    # never paint past the face outline (onto side hair or the background)
    inside = _small_to_full(img.size, geom, geom["outline"])
    d = ImageDraw.Draw(inside)
    for ex0, ey0, ex1, ey1 in geom["eyes"]:  # eye corners can reach past the skin
        d.ellipse([ex0 - 0.1 * (ex1 - ex0), ey0 - 0.18 * (ey1 - ey0),
                   ex1 + 0.1 * (ex1 - ex0), ey1 + 0.18 * (ey1 - ey0)], fill=255)
    return Image.composite(out, src, inside)


def eyes_closed_score(img: Image.Image, geom: dict) -> float:
    """Share of the original eye area that now looks like skin (1.0 = fully shut)."""
    if not geom["eyes"]:
        return 1.0
    from image_generation.face_regions import _skin
    rgba = np.asarray(img.convert("RGBA"))
    skin = _skin(rgba)
    scores = []
    for eye in geom["eyes"]:
        m = np.asarray(_eye_mask(img.size, geom, eye)) > 128
        ex0, ey0, ex1, ey1 = (int(v) for v in eye)
        inner = np.zeros_like(m)
        inner[ey0:ey1, ex0:ex1] = True
        m &= inner
        # ignore the lash line drawn across the closed lid
        lid = np.zeros_like(m)
        lid[int(ey0 + 0.35 * (ey1 - ey0)):int(ey0 + 0.85 * (ey1 - ey0))] = True
        m &= ~lid
        if m.sum() == 0:
            continue
        scores.append(float(skin[m].mean()))
    return min(scores) if scores else 1.0
