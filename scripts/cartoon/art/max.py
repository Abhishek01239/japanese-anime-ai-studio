"""Max: the first cartoon character package (C1).

    python scripts/cartoon/art/max.py        # writes assets/cartoon/max/

An original design: an energetic 16-year-old in a blue cap with a white front
panel, a mustard T-shirt with a red chest stripe, slate shorts, striped socks
and red sneakers. Every part is drawn in its own coordinates with the pivot at
(0, 0) and at rig scale (docs/CHARACTER_ASSET_SCHEMA.md): limbs hang down
(+y), the torso, neck and head point up, hands hang with the fingers down.
Three-quarter and side art face screen right; there the rig's r_* limbs are the
far side.
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from shapes import (Art, arc_pts, capsule, diff, ellipse, inter, limb_ink, mirror, rect,  # noqa: E402
                    smooth, union, xf)

ROOT = HERE.parents[2]
OUT = ROOT / "assets" / "cartoon" / "max"

PAL = {
    "outline": "#2b2233",
    "skin": "#f6cfae", "skin_shadow": "#e2a684", "skin_highlight": "#fde6d2",
    "hair": "#6b3e26", "hair_shadow": "#4b2a18", "hair_highlight": "#8f5c3b",
    "cap": "#2f6fd6", "cap_shadow": "#2152a6", "cap_highlight": "#5d95ef",
    "panel": "#f4f2ec", "panel_shadow": "#cfd2d9",
    "shirt": "#ffb427", "shirt_shadow": "#e08a10", "shirt_highlight": "#ffd572",
    "trim": "#e4502b", "trim_shadow": "#b83a1c",
    "shorts": "#3c5672", "shorts_shadow": "#283d55", "shorts_highlight": "#56738f",
    "sock": "#f7f6f1", "sock_shadow": "#d7d6ce",
    "shoe": "#e4502b", "shoe_shadow": "#b83a1c", "shoe_highlight": "#ff8a5e",
    "sole": "#f7f6f1", "sole_shadow": "#cfcfc6",
    "eye_white": "#ffffff", "iris": "#5a3a22", "pupil": "#1d1520",
    "brow": "#4b2a18",
    "mouth": "#5c1f2b", "tongue": "#e8696b", "teeth": "#ffffff",
}
P = PAL
INK = P["outline"]
LW, DW = 7.0, 4.0
PROPORTIONS = {"thigh": 170, "shin": 165, "torso": 255, "neck": 30, "head_r": 132,
               "upper_arm": 140, "forearm": 128, "shoulder_w": 80, "hip_w": 46}
UA, FA, TH, SH = PROPORTIONS["upper_arm"], PROPORTIONS["forearm"], PROPORTIONS["thigh"], PROPORTIONS["shin"]
VIEWS = ("front", "three_quarter", "side")

FILES: dict[str, tuple] = {}      # relative path -> viewBox


def art(ink_w=LW):
    return Art(PAL, INK, ink_w)


def move(a: Art, **kw):
    """Transform every layer of an Art (shapes, lines and open ink paths)."""
    new = []
    for it in a.items:
        it = list(it)
        it[1] = xf(it[1], **kw)
        if it[0] == "region" and it[-1] is not None:
            it[-1] = xf(it[-1], **kw)
        new.append(tuple(it))
    a.items = new
    return a


def save(rel: str, a: Art):
    text, vb = a.svg()
    path = OUT / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    FILES[rel] = vb
    return rel


# ==================================================================================
# body parts
# ==================================================================================
def head(view):
    a = art()
    if view == "front":
        sil = smooth([(0, -128), (72, -118), (116, -82), (128, -22), (122, 40), (100, 88),
                      (58, 118), (0, 128), (-58, 118), (-100, 88), (-122, 40), (-128, -22),
                      (-116, -82), (-72, -118)])
        ears = [ellipse(s * 124, 16, 22, 30) for s in (-1, 1)]
        for e in ears:
            a.region(e, P["skin"], P["skin_shadow"], sd=8)
        a.region(sil, P["skin"], P["skin_shadow"], P["skin_highlight"], sd=16, hd=10)
        for s in (-1, 1):   # inner ear curls (drawn over the head edge they peek past)
            a.line([(s * 128, 4), (s * 136, 16), (s * 130, 30)], 4)
        a.line([(-9, 40), (0, 46), (9, 40)], DW)                    # nose
        a.region(ellipse(0, 33, 9, 7), P["skin_shadow"], ink=False)
    elif view == "three_quarter":
        sil = smooth([(-118, -40), (-96, -98), (-40, -128), (30, -128), (94, -102), (122, -52),
                      (128, 0), (124, 42), (106, 90), (68, 120), (24, 128), (-30, 120),
                      (-80, 96), (-112, 50), (-124, 4)])
        a.region(sil, P["skin"], P["skin_shadow"], P["skin_highlight"], sd=16, hd=10)
        ear = ellipse(-74, 16, 20, 28)
        a.region(ear, P["skin"], P["skin_shadow"], sd=7)
        a.line([(-80, 4), (-70, 14), (-78, 30)], 4)
        nose = smooth([(112, 14), (132, 30), (130, 42), (112, 48), (104, 30)])
        a.region(nose, P["skin"], P["skin_shadow"], sd=5, ink_w=5,
                 ink_path=smooth([(118, 16), (133, 31), (129, 43), (116, 47)], closed=False))
    else:
        sil = smooth([(-118, -20), (-108, -82), (-58, -124), (12, -132), (80, -110),
                      (116, -62), (126, -14), (130, 10), (148, 30), (134, 46), (126, 62),
                      (122, 92), (100, 118), (60, 128), (8, 120), (-40, 106), (-88, 72),
                      (-114, 28)])
        a.region(sil, P["skin"], P["skin_shadow"], P["skin_highlight"], sd=16, hd=10)
        ear = ellipse(-12, 16, 20, 28)
        a.region(ear, P["skin"], P["skin_shadow"], sd=7)
        a.line([(-18, 4), (-6, 14), (-14, 30)], 4)
        a.line([(130, 44), (136, 40)], 4)                           # nostril
    return a


def neck(view):
    a = art()
    w = {"front": 22, "three_quarter": 22, "side": 24}[view]
    shape = smooth([(-w, 12), (w, 12), (w - 2, -40), (w - 4, -64), (-(w - 4), -64), (-(w - 2), -40)])
    a.region(shape, P["skin"], P["skin_shadow"], sd=8, extra_shade=[rect(-60, -80, 60, -34)])
    return a


def torso(view):
    a = art()
    if view == "front":
        sil = smooth([(-36, -258), (0, -238), (36, -258), (78, -246), (104, -224), (98, -170),
                      (84, -110), (80, -50), (88, 6), (60, 24), (0, 28), (-60, 24), (-88, 6),
                      (-80, -50), (-84, -110), (-98, -170), (-104, -224), (-78, -246)])
        collar = inter(sil, diff(ellipse(0, -256, 48, 30), ellipse(0, -262, 36, 22)))
        chest = (-200, 200)
        stripe_shift = 0
    elif view == "three_quarter":
        sil = smooth([(-46, -256), (-6, -242), (30, -258), (80, -246), (100, -222), (100, -170),
                      (92, -110), (84, -50), (90, 6), (60, 24), (0, 28), (-54, 22), (-76, 4),
                      (-70, -50), (-76, -110), (-88, -170), (-92, -222), (-74, -246)])
        collar = inter(sil, diff(ellipse(-6, -256, 44, 28), ellipse(-2, -262, 32, 20)))
        chest = (-200, 200)
        stripe_shift = 0
    else:
        sil = smooth([(-40, -258), (8, -256), (48, -250), (82, -226), (92, -180), (92, -120),
                      (80, -50), (84, 8), (50, 26), (-20, 26), (-62, 16), (-66, -40),
                      (-62, -110), (-74, -180), (-70, -232)])
        collar = inter(sil, diff(ellipse(10, -258, 40, 24), ellipse(6, -264, 30, 18)))
        chest = (-200, 200)
        stripe_shift = 6
    a.region(sil, P["shirt"], P["shirt_shadow"], P["shirt_highlight"], sd=18, hd=12)
    stripe = inter(sil, rect(chest[0], -152 + stripe_shift, chest[1], -128 + stripe_shift))
    a.region(stripe, P["trim"], P["trim_shadow"], sd=14, ink_w=5)
    a.region(collar, P["trim"], P["trim_shadow"], sd=6, ink_w=5)
    a.line([(-70, 4), (0, 12), (70, 4)] if view == "front" else
           [(-60, 4), (10, 12), (76, 4)] if view == "three_quarter" else [(-52, 6), (30, 12), (76, 4)], DW)
    a.line([(-62, -40), (-54, -24)], DW)                       # fold
    return a


def pelvis(view):
    a = art()
    if view == "front":
        seat = smooth([(-80, -16), (80, -16), (86, 40), (44, 62), (0, 48), (-44, 62), (-86, 40)])
        band = smooth([(-80, -24), (80, -24), (82, 2), (-82, 2)])
        fly = [(0, 4), (2, 40)]
    elif view == "three_quarter":
        seat = smooth([(-66, -16), (82, -16), (86, 40), (48, 62), (6, 50), (-36, 60), (-72, 36)])
        band = smooth([(-66, -24), (82, -24), (84, 2), (-68, 2)])
        fly = [(26, 4), (28, 40)]
    else:
        seat = smooth([(-64, -16), (74, -16), (80, 40), (40, 60), (-30, 58), (-70, 30)])
        band = smooth([(-64, -24), (74, -24), (76, 2), (-66, 2)])
        fly = [(56, 4), (56, 34)]
    a.region(seat, P["shorts"], P["shorts_shadow"], P["shorts_highlight"], sd=14)
    a.region(band, P["shorts_shadow"], P["shorts_shadow"], sd=0, ink_w=5)
    a.line(fly, DW)
    return a


def thigh(view, side):
    """Long shorts leg, hip at (0,0), knee at (0, TH); the hem passes below the
    knee so the knee joint is always hidden under the fabric."""
    a = art()
    k = 0.92 if view == "side" else 1.0
    hem = TH + 26
    leg = smooth([(-40 * k, -26), (40 * k, -26), (44 * k, 60), (45 * k, hem - 8), (36 * k, hem + 2),
                  (0, hem + 6), (-36 * k, hem + 2), (-45 * k, hem - 8), (-44 * k, 60)])
    if view == "front":     # shorts flare outward
        leg = xf(leg, rot=-3 * side, about=(0, -20))
    a.region(leg, P["shorts"], P["shorts_shadow"], P["shorts_highlight"], sd=14,
             extra_shade=[rect(-80, hem - 16, 80, hem + 20)])
    a.line([(-40 * k, hem - 18), (0, hem - 12), (40 * k, hem - 18)], DW)       # cuff seam
    a.line([(30 * k * (1 if side > 0 else -1), 40), (32 * k * (1 if side > 0 else -1), 90)], 3)  # side seam
    return a


def shin(view):
    a = art()
    k = 0.94 if view == "side" else 1.0
    skin = capsule((0, 0), 22 * k, (0, SH), 18 * k)
    sock = smooth([(-23 * k, 104), (23 * k, 104), (25 * k, 140), (23 * k, 178), (-23 * k, 178), (-25 * k, 140)])
    a.region(skin, P["skin"], P["skin_shadow"], P["skin_highlight"], sd=9, hd=6,
             ink_path=limb_ink((0, 0), 22 * k, (0, SH), 18 * k))
    a.region(sock, P["sock"], P["sock_shadow"], sd=9)
    a.region(inter(sock, rect(-40, 112, 40, 124)), P["trim"], P["trim_shadow"], sd=6, ink_w=4)
    return a


def foot(view, side=1):
    """Sneaker, ankle at (0,0); the ground is ~12 units below the ankle."""
    a = art()
    if view == "front":
        upper = smooth([(-28, -40), (28, -40), (40, -14), (44, 6), (0, 12), (-44, 6), (-40, -14)])
        sole = smooth([(-50, 0), (50, 0), (52, 14), (0, 20), (-52, 14)])
        toe = inter(upper, ellipse(0, 4, 32, 14))
        laces = [[(-14, -30), (14, -26)], [(-16, -20), (16, -16)]]
        dx = 7
    elif view == "three_quarter":
        upper = smooth([(-30, -40), (18, -42), (44, -20), (66, -6), (70, 8), (40, 14), (-30, 12),
                        (-38, -10)])
        sole = smooth([(-40, 2), (72, 2), (76, 16), (20, 22), (-40, 16)])
        toe = inter(upper, ellipse(52, 4, 28, 13))
        laces = [[(0, -34), (22, -26)], [(4, -24), (30, -16)]]
        dx = 4
    else:
        upper = smooth([(-28, -40), (14, -42), (40, -22), (76, -8), (84, 8), (60, 14), (-28, 14),
                        (-36, -8)])
        sole = smooth([(-38, 4), (86, 4), (90, 18), (-38, 18)])
        toe = inter(upper, ellipse(66, 4, 26, 12))
        laces = [[(4, -36), (24, -28)], [(12, -26), (34, -18)]]
        dx = 0
    a.region(sole, P["sole"], P["sole_shadow"], sd=6)
    a.region(upper, P["shoe"], P["shoe_shadow"], P["shoe_highlight"], sd=12, hd=7)
    a.region(toe, P["sole"], P["sole_shadow"], sd=6, ink_w=5)
    for ln in laces:
        a.line(ln, DW, color=P["sole"])
    move(a, dx=dx * side)
    if view == "front" and side < 0:
        move(a, sx=-1.0)
    return a


def upper_arm(view):
    """Shoulder at (0,0), elbow at (0, UA): rounded short sleeve over the arm."""
    a = art()
    k = 0.9 if view == "side" else 1.0
    a.region(capsule((0, 40), 22 * k, (0, UA), 19 * k), P["skin"], P["skin_shadow"], sd=8)
    sleeve = smooth([(0, -34), (22 * k, -29), (32 * k, -10), (36 * k, 30), (38 * k, 62), (20 * k, 70),
                     (0, 72), (-20 * k, 70), (-38 * k, 62), (-36 * k, 30), (-32 * k, -10), (-22 * k, -29)])
    a.region(sleeve, P["shirt"], P["shirt_shadow"], P["shirt_highlight"], sd=14, hd=8,
             extra_shade=[rect(-60, 56, 60, 90)])
    a.line([(-34 * k, 54), (0, 61), (34 * k, 54)], DW)
    return a


def forearm(view):
    """Elbow at (0,0), wrist at (0, FA). Drawn above the upper arm with no ink on
    its top cap, so the elbow reads as one continuous arm."""
    a = art()
    k = 0.92 if view == "side" else 1.0
    a.region(capsule((0, 0), 19.5 * k, (0, FA), 16 * k), P["skin"], P["skin_shadow"],
             P["skin_highlight"], sd=8, hd=5, ink_path=limb_ink((0, 0), 19.5 * k, (0, FA), 16 * k))
    return a


# ==================================================================================
# hair and cap
# ==================================================================================
def spikes(base_pts, tips):
    """A tuft: a smooth outline through alternating base and tip points."""
    pts = []
    for i, b in enumerate(base_pts):
        pts.append(b)
        if i < len(tips):
            pts.append(tips[i])
    return smooth(pts, t=0.12)


def hair_back(view):
    a = art()
    if view == "front":
        shapes = [spikes([(s * 104, -96), (s * 132, -60), (s * 138, -16), (s * 112, 0)],
                         [(s * 142, -92), (s * 154, -44), (s * 140, 2)]) for s in (-1, 1)]
        shape = union(*shapes)
    elif view == "three_quarter":
        shape = spikes([(-90, -100), (-124, -70), (-134, -20), (-118, 20), (-80, 30), (-60, -10)],
                       [(-140, -98), (-156, -50), (-150, 8), (-112, 44), (-74, 22)])
    else:
        shape = spikes([(-70, -110), (-118, -78), (-128, -30), (-116, 22), (-80, 50), (-40, 30)],
                       [(-124, -116), (-152, -60), (-150, 4), (-118, 62), (-64, 60)])
    a.region(shape, P["hair"], P["hair_shadow"], P["hair_highlight"], sd=14, hd=8)
    return a


def hair_front(view):
    a = art()
    if view == "front":
        shapes = []
        for s in (-1, 1):
            shapes.append(spikes([(s * 96, -78), (s * 124, -66), (s * 128, -34), (s * 112, -24)],
                                 [(s * 132, -84), (s * 140, -46), (s * 122, -10)]))
        shape = union(*shapes, spikes([(-40, -78), (-4, -70), (30, -78)], [(-30, -54), (10, -50)]))
    elif view == "three_quarter":
        shape = union(spikes([(-70, -82), (-110, -70), (-118, -36), (-96, -26)],
                             [(-120, -88), (-128, -48), (-108, -10)]),
                      spikes([(-34, -76), (2, -66), (34, -74)], [(-20, -52), (20, -48)]),
                      smooth([(-56, -40), (-44, -40), (-42, 2), (-54, 4)]))
    else:
        shape = union(spikes([(-30, -84), (-74, -72), (-86, -38), (-60, -28)],
                             [(-84, -94), (-98, -52), (-74, -12)]),
                      smooth([(10, -44), (22, -44), (22, -4), (10, -2)]))
    a.region(shape, P["hair"], P["hair_shadow"], P["hair_highlight"], sd=10, hd=6)
    return a


def cap(view):
    a = art()
    if view == "front":
        dome = smooth([(-134, -62), (-130, -112), (-82, -152), (0, -164), (82, -152),
                       (130, -112), (134, -62), (0, -76)])
        panel = inter(dome, ellipse(0, -108, 60, 62))
        brim = smooth([(-128, -70), (0, -86), (128, -70), (118, -48), (0, -58), (-118, -48)])
        button = ellipse(0, -164, 13, 8)
        badge = ellipse(0, -110, 15, 15)
        seams = [[(-60, -150), (-100, -80)], [(60, -150), (100, -80)]]
    elif view == "three_quarter":
        dome = smooth([(-124, -58), (-118, -112), (-60, -154), (20, -162), (92, -140),
                       (126, -96), (128, -62), (20, -76)])
        panel = inter(dome, ellipse(52, -110, 52, 58))
        brim = smooth([(40, -74), (128, -82), (190, -70), (198, -54), (150, -46), (60, -52)])
        button = ellipse(6, -162, 12, 8)
        badge = ellipse(56, -112, 13, 14)
        seams = [[(-20, -156), (-70, -80)]]
    else:
        dome = smooth([(-124, -50), (-118, -106), (-60, -150), (16, -160), (86, -138),
                       (118, -92), (120, -58), (0, -68)])
        panel = inter(dome, ellipse(100, -104, 40, 56))
        brim = smooth([(96, -66), (178, -70), (212, -58), (214, -46), (170, -42), (100, -48)])
        button = ellipse(-4, -160, 12, 8)
        badge = None
        seams = [[(-10, -156), (-60, -76)], [(40, -154), (20, -72)]]
    a.region(dome, P["cap"], P["cap_shadow"], P["cap_highlight"], sd=16, hd=10)
    a.region(panel, P["panel"], P["panel_shadow"], sd=12, ink_w=5)
    if badge is not None:
        a.region(badge, P["cap"], P["cap_shadow"], sd=5, ink_w=4)
    for sm in seams:
        a.line(sm, 3.5)
    a.region(brim, P["cap"], P["cap_shadow"], P["cap_highlight"], sd=10, hd=6)
    a.region(button, P["cap"], P["cap_shadow"], sd=4, ink_w=4)
    return a


# ==================================================================================
# hands (right hand, wrist at (0,0), fingers hanging down +y)
# ==================================================================================
def _palm():
    return smooth([(-24, -2), (24, -2), (28, 20), (26, 46), (-26, 46), (-28, 20)])


def _finger(x0, y0, length, angle, r=8.0):
    """Finger from a knuckle, angle in degrees from straight down (+ = toward +x)."""
    import math
    a = math.radians(angle)
    return capsule((x0, y0), r, (x0 + math.sin(a) * length, y0 + math.cos(a) * length), r * 0.92)


def _gaps(a, pairs, width=3.0):
    for p in pairs:
        a.line(p, width)


def hand(shape, view):
    a = art(6.0)
    if shape in ("open", "wave"):
        spread = 1.0 if shape == "open" else 1.9
        fingers = [_finger(-17, 40, 38, -9 * spread), _finger(-6, 42, 44, -3 * spread),
                   _finger(6, 42, 41, 3 * spread), _finger(17, 40, 32, 9 * spread, 7)]
        thumb = _finger(-22, 16, 30, -55 if shape == "open" else -70, 8.5)
        sil = union(_palm(), thumb, *fingers)
        a.region(sil, P["skin"], P["skin_shadow"], P["skin_highlight"], sd=9, hd=5)
        _gaps(a, [[(-11, 50), (-12, 64)], [(0, 52), (0, 66)], [(11, 50), (12, 62)]])
        grip = (0, 48)
    elif shape == "relaxed":
        fingers = [_finger(-16, 40, 34, 6), _finger(-5, 42, 38, 8), _finger(6, 42, 36, 10),
                   _finger(16, 40, 28, 12, 7)]
        thumb = _finger(-24, 14, 26, -18, 8.5)
        sil = union(_palm(), thumb, *fingers)
        a.region(sil, P["skin"], P["skin_shadow"], P["skin_highlight"], sd=9, hd=5)
        _gaps(a, [[(-10, 52), (-8, 70)], [(1, 54), (3, 72)], [(12, 52), (14, 66)]])
        a.line([(-26, 22), (-30, 36)], 3)
        grip = (0, 50)
    else:
        fist = smooth([(-26, -2), (26, -2), (32, 24), (30, 54), (-30, 54), (-32, 24)])
        knuckles = union(*[ellipse(x, 54, 9.5, 9) for x in (-19, -6.5, 6.5, 19)])
        block = union(fist, knuckles)
        extra = []
        if shape == "point":
            extra.append(_finger(-19, 46, 50, -4, 8.5))
        if shape == "thumbs_up":
            extra.append(_finger(-22, 12, 40, -100, 9.5))
        sil = union(block, *extra)
        if shape == "grip":
            sil = diff(sil, ellipse(0, 40, 12, 16))
        a.region(sil, P["skin"], P["skin_shadow"], P["skin_highlight"], sd=9, hd=5)
        if shape != "grip":
            _gaps(a, [[(-13, 46), (-13, 60)], [(0, 47), (0, 61)], [(13, 46), (13, 60)]])
            a.line([(-24, 40), (24, 40)], 3)
        else:
            _gaps(a, [[(-13, 54), (-13, 62)], [(13, 54), (13, 62)]])
        if shape in ("fist", "point", "grip"):
            thumb = capsule((-26, 22), 9, (2, 34), 8.5)
            a.region(thumb, P["skin"], P["skin_shadow"], sd=6, ink_w=5)
        grip = (0, 40)
    HS = 1.2                                   # cartoon hands read big
    k = {"front": 1.0, "three_quarter": 0.84, "side": 0.62}[view]
    move(a, sx=HS * k, sy=HS)
    return a, (grip[0] * HS * k, grip[1] * HS)


# ==================================================================================
# face (each item centred on its own pivot)
# ==================================================================================
EYE = {"front": [(-40, 0, 25, 32), (40, 0, 25, 32)],
       "three_quarter": [(-34, 0, 24, 32), (40, 0, 17, 30)],
       "side": [(0, 0, 16, 30)]}


def _sclera(cx, cy, rx, ry):
    return smooth(arc_pts(cx, cy, rx, ry, 0, 360, 16)[:-1])


def eyes(state, view):
    a = art(6.0)
    for cx, cy, rx, ry in EYE[view]:
        sc = _sclera(cx, cy, rx, ry)
        inner = -1 if cx > 0 or view == "side" else 1      # direction of the nose
        if view == "side":
            inner = 1
        if state in ("open", "surprised", "half"):
            if state == "surprised":
                sc = _sclera(cx, cy, rx * 1.16, ry * 1.16)
            a.region(sc, P["eye_white"], P["sock_shadow"], sd=5)
            top = arc_pts(cx, cy, rx * (1.16 if state == "surprised" else 1), ry * (1.16 if state == "surprised" else 1), 195, 345, 10)
            a.line(top, 8)
            if state == "half":
                lid = inter(sc, rect(cx - 60, cy - 60, cx + 60, cy - 20))
                a.region(lid, P["skin"], P["skin_shadow"], sd=4, ink=False)
                a.line([(cx - rx, cy - 20), (cx, cy - 23), (cx + rx, cy - 20)], 7)
        elif state == "closed":
            a.line(arc_pts(cx, cy + 6, rx, ry * 0.45, 10, 170, 8), 7)
        elif state == "happy":
            a.line(arc_pts(cx, cy + 10, rx, ry * 0.7, 190, 350, 8), 7)
        else:                     # angry / sad: lid cut + baked pupils
            # lid line through an outer and an inner point; angry = inner end low,
            # sad = inner end high. The cut removes everything above that line.
            drop = 15 if state == "angry" else -13
            xo, yo = cx - inner * 60, cy - 14 - drop
            xi, yi = cx + inner * 60, cy - 14 + drop
            cut = smooth([(xo, cy - 90), (xi, cy - 90), (xi, yi), (xo, yi + (yo - yi))], t=0)
            visible = diff(sc, cut)
            a.region(visible, P["eye_white"], P["sock_shadow"], sd=5)
            pc = (cx + 2 * inner, cy + (8 if state == "angry" else 12))
            a.region(inter(ellipse(*pc, 12, 12), visible), P["iris"], ink=False)
            a.region(inter(ellipse(*pc, 6.5, 6.5), visible), P["pupil"], ink=False)
            a.region(inter(ellipse(pc[0] - 4, pc[1] - 4, 3.5, 3.5), visible), P["eye_white"], ink=False)

            def on_line(x):
                return yo + (yi - yo) * (x - xo) / (xi - xo)
            x1, x2 = cx - inner * rx * 1.12, cx + inner * rx * 1.05
            a.line([(x1, on_line(x1)), (x2, on_line(x2))], 8)
    return a


def pupil():
    a = art(0)
    a.region(ellipse(0, 0, 13, 13), P["iris"], ink=False)
    a.region(ellipse(0, 0, 7, 7), P["pupil"], ink=False)
    a.region(ellipse(-4.5, -4.5, 3.8, 3.8), P["eye_white"], ink=False)
    return a


def brows(state, view):
    a = art(5.0)
    xs = [e[0] for e in EYE[view]]
    for cx in xs:
        inner = -1 if cx > 0 else 1
        if view == "side":
            inner = 1
        w = 30 if not (view == "three_quarter" and cx > 0) else 22
        lift = {"neutral": 0, "raised": -12, "angry": 4, "sad": 0, "worried": -4}[state]
        tilt = {"neutral": -3, "raised": -4, "angry": 12, "sad": -12, "worried": -14}[state]
        x_in, x_out = cx + w * inner * 0.8, cx - w * inner
        y_in, y_out = lift + tilt, lift - tilt * 0.4
        arch = -6 if state in ("neutral", "raised") else (4 if state == "worried" else -2)
        top = [(x_out, y_out - 4), ((x_in + x_out) / 2, (y_in + y_out) / 2 - 9 + arch), (x_in, y_in - 6)]
        bot = [(x_in, y_in + 5), ((x_in + x_out) / 2, (y_in + y_out) / 2 + 3 + arch), (x_out, y_out + 3)]
        a.region(smooth(top + bot, t=0.14), P["brow"], P["hair_shadow"], sd=0)
    return a


def _mouth_shape(name):
    """Front-view mouth items, all inside a 140 x 100 box centred on (0,0)."""
    a = art(6.0)
    open_mouth = None
    lip_line = None
    if name == "rest":
        lip_line = [(-26, -2), (0, 4), (26, -2)]
    elif name == "MBP":
        lip_line = [(-24, 0), (0, 2), (24, 0)]
        a.region(smooth([(-16, 4), (16, 4), (10, 12), (-10, 12)]), P["skin_shadow"], ink=False)
    elif name == "smile":
        lip_line = [(-34, -8), (-14, 6), (14, 6), (34, -8)]
    elif name == "frown":
        lip_line = [(-30, 8), (0, -4), (30, 8)]
    elif name == "smirk":
        lip_line = [(-24, 4), (8, 4), (30, -10)]
    elif name == "wavy":
        lip_line = [(-30, 2), (-18, -4), (-6, 4), (6, -4), (18, 4), (30, -2)]
    elif name == "AI":
        open_mouth = smooth([(-36, -14), (36, -14), (30, 18), (0, 34), (-30, 18)])
    elif name == "E":
        open_mouth = smooth([(-40, -10), (40, -10), (34, 10), (0, 18), (-34, 10)])
    elif name == "O":
        open_mouth = ellipse(0, 6, 20, 26)
    elif name == "U":
        open_mouth = ellipse(0, 4, 15, 19)
    elif name == "WQ":
        open_mouth = smooth([(-13, 0), (0, -12), (13, 0), (0, 16)])
    elif name == "FV":
        open_mouth = smooth([(-30, -8), (30, -8), (26, 8), (-26, 8)])
    elif name == "L":
        open_mouth = smooth([(-32, -12), (32, -12), (28, 16), (0, 26), (-28, 16)])
    elif name == "etc":
        open_mouth = smooth([(-32, -8), (32, -8), (28, 8), (0, 14), (-28, 8)])
    elif name == "grin":
        open_mouth = smooth([(-44, -14), (44, -14), (34, 10), (0, 22), (-34, 10)])
    elif name == "open_smile":
        open_mouth = smooth([(-42, -12), (42, -12), (32, 18), (0, 38), (-32, 18)])
    elif name == "shout":
        open_mouth = smooth([(-38, -22), (38, -22), (44, 18), (20, 42), (-20, 42), (-44, 18)])
    if open_mouth is not None:
        a.region(open_mouth, P["mouth"], ink=False)
        b = open_mouth.computeTightBounds()
        if name in ("AI", "L", "open_smile", "shout", "O"):
            a.region(inter(open_mouth, ellipse(0, b.bottom() + 2, b.width() * 0.32, b.height() * 0.42)),
                     P["tongue"], ink=False)
        if name == "L":
            a.region(inter(open_mouth, ellipse(0, b.top() + 10, 10, 14)), P["tongue"], ink=False)
        if name in ("AI", "E", "open_smile", "shout", "L", "etc"):
            a.region(inter(open_mouth, rect(-60, b.top() - 2, 60, b.top() + (7 if name != "etc" else 8))),
                     P["teeth"], ink=False)
        if name in ("E", "etc"):
            a.region(inter(open_mouth, rect(-60, b.bottom() - 7, 60, b.bottom() + 2)), P["teeth"], ink=False)
        if name == "grin":
            a.region(inter(open_mouth, rect(-60, b.top() - 2, 60, b.bottom() + 2)), P["teeth"], ink=False)
            a.line([(-38, -2), (0, 2), (38, -2)], 3)
            for x in (-20, 0, 20):
                a.line([(x, -12), (x * 1.04, 10)], 2.5)
        if name == "FV":
            a.region(inter(open_mouth, rect(-60, b.top() - 2, 60, b.top() + 8)), P["teeth"], ink=False)
            a.region(smooth([(-28, 4), (28, 4), (22, 14), (-22, 14)]), P["tongue"], ink=False)
        a.region(open_mouth, "none", ink=True, ink_w=6)
    if lip_line is not None:
        a.line(lip_line, 6)
        if name in ("smile", "smirk"):
            ends = [lip_line[0], lip_line[-1]]
            for ex, ey in ends:
                if ey < -5:
                    s = 1 if ex > 0 else -1
                    a.line([(ex - 4 * s, ey - 6), (ex + 4 * s, ey + 2)], 4)
    return a


def mouth(name, view):
    a = _mouth_shape(name)
    if view == "three_quarter":
        move(a, sx=0.86)
    elif view == "side":
        clip = rect(-4, -80, 80, 80)
        new = []
        for it in a.items:
            if it[0] == "line" and it[3] < 5:
                continue                      # teeth separators: not seen in profile
            p = xf(it[1], sx=0.6, about=(0, 0))
            if it[0] == "region":
                p = inter(p, xf(clip, sx=0.6))
                it = list(it)
                it[1] = p
                if it[-1] is not None:
                    it[-1] = xf(it[-1], sx=0.6)
                new.append(tuple(it))
            else:
                new.append((it[0], p, *it[2:]))
        a.items = new
    return a


# ==================================================================================
# package
# ==================================================================================
FACE_AT = {"front": {"eyes_at": [0, 0], "brows_at": [0, -46], "mouth_at": [0, 64]},
           "three_quarter": {"eyes_at": [26, -2], "brows_at": [26, -48], "mouth_at": [44, 66]},
           "side": {"eyes_at": [80, -2], "brows_at": [84, -46], "mouth_at": [112, 70]}}
PUPIL_AT = {"front": [[-40, 4], [40, 4]], "three_quarter": [[-34, 4], [40, 4]], "side": [[2, 4]]}
PUPIL_RANGE = {"front": [9, 9], "three_quarter": [8, 8], "side": [3, 8]}

# z order (CHARACTER_ASSET_SCHEMA §3). In three_quarter and side the art faces
# right, where r_* limbs are the far side.
Z_FRONT = {"hair_back": -40, "l_thigh": -22, "r_thigh": -22, "l_shin": -24, "r_shin": -24,
           "l_foot": -20, "r_foot": -20, "pelvis": -10, "neck": -5, "torso": 0, "head": 30,
           "hair_front": 40, "accessory_cap": 45, "l_upper_arm": 60, "r_upper_arm": 60,
           "l_forearm": 61, "r_forearm": 61}
Z_TURNED = {"r_upper_arm": -61, "r_forearm": -60, "hair_back": -40, "r_thigh": -32, "r_shin": -34,
            "r_foot": -30, "l_thigh": -22, "l_shin": -24, "l_foot": -20, "pelvis": -10, "neck": -5,
            "torso": 0, "head": 30, "hair_front": 40, "accessory_cap": 45, "l_upper_arm": 60,
            "l_forearm": 61}
BONE = {"head": "head", "neck": "neck", "torso": "torso", "pelvis": "pelvis",
        "hair_back": "head", "hair_front": "head", "accessory_cap": "head"}
for s in "lr":
    BONE.update({f"{s}_upper_arm": f"{s}_upper_arm", f"{s}_forearm": f"{s}_forearm",
                 f"{s}_thigh": f"{s}_thigh", f"{s}_shin": f"{s}_shin", f"{s}_foot": f"{s}_foot"})

HAND_SHAPES = ("open", "relaxed", "fist", "point", "grip", "thumbs_up", "wave")
EYE_STATES = ("open", "half", "closed", "happy", "angry", "sad", "surprised")
BROW_STATES = ("neutral", "raised", "angry", "sad", "worried")
MOUTHS = ("rest", "MBP", "AI", "E", "O", "U", "FV", "L", "WQ", "etc",
          "smile", "grin", "frown", "open_smile", "shout", "smirk", "wavy")


def build():
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    views, faces, hands = {}, {}, {s: {} for s in HAND_SHAPES}
    for v in VIEWS:
        parts = {}
        z = Z_FRONT if v == "front" else Z_TURNED

        def part(name, a, file_name=None):
            rel = save(f"views/{v}/{file_name or name}.svg", a)
            parts[name] = {"file": rel, "pivot": [0, 0], "bone": BONE[name], "z": z[name]}

        part("head", head(v))
        part("neck", neck(v))
        part("torso", torso(v))
        part("pelvis", pelvis(v))
        part("hair_back", hair_back(v))
        part("hair_front", hair_front(v))
        part("accessory_cap", cap(v))
        if v == "front":
            for s, sg in (("l", -1), ("r", 1)):
                part(f"{s}_thigh", thigh(v, sg))
                part(f"{s}_foot", foot(v, sg))
            ua, fa, sh = save(f"views/{v}/upper_arm.svg", upper_arm(v)), \
                save(f"views/{v}/forearm.svg", forearm(v)), save(f"views/{v}/shin.svg", shin(v))
        else:
            th, ft = save(f"views/{v}/thigh.svg", thigh(v, 1)), save(f"views/{v}/foot.svg", foot(v))
            ua, fa, sh = save(f"views/{v}/upper_arm.svg", upper_arm(v)), \
                save(f"views/{v}/forearm.svg", forearm(v)), save(f"views/{v}/shin.svg", shin(v))
            for s in "lr":
                parts[f"{s}_thigh"] = {"file": th, "pivot": [0, 0], "bone": f"{s}_thigh", "z": z[f"{s}_thigh"]}
                parts[f"{s}_foot"] = {"file": ft, "pivot": [0, 0], "bone": f"{s}_foot", "z": z[f"{s}_foot"]}
        for s in "lr":
            parts[f"{s}_upper_arm"] = {"file": ua, "pivot": [0, 0], "bone": f"{s}_upper_arm", "z": z[f"{s}_upper_arm"]}
            parts[f"{s}_forearm"] = {"file": fa, "pivot": [0, 0], "bone": f"{s}_forearm", "z": z[f"{s}_forearm"]}
            parts[f"{s}_shin"] = {"file": sh, "pivot": [0, 0], "bone": f"{s}_shin", "z": z[f"{s}_shin"]}
        hand_z = {"l": z["l_forearm"] + 1, "r": z["r_forearm"] + 1}
        views[v] = {"parts": dict(sorted(parts.items(), key=lambda kv: kv[1]["z"])), "hand_z": hand_z}

        for shp in HAND_SHAPES:
            a, grip = hand(shp, v)
            rel = save(f"hands/{v}/{shp}.svg", a)
            hands[shp][v] = {"file": rel, "pivot": [0, 0], "grip": [round(grip[0], 1), round(grip[1], 1)]}

        f = dict(FACE_AT[v])
        f["eyes"] = {s: {"file": save(f"face/{v}/eyes_{s}.svg", eyes(s, v)), "pivot": [0, 0]} for s in EYE_STATES}
        f["pupils"] = {"art": {"file": save(f"face/{v}/pupil.svg", pupil()), "pivot": [0, 0]},
                       "at": PUPIL_AT[v], "range": PUPIL_RANGE[v]}
        f["brows"] = {s: {"file": save(f"face/{v}/brows_{s}.svg", brows(s, v)), "pivot": [0, 0]} for s in BROW_STATES}
        f["mouths"] = {m: {"file": save(f"face/{v}/mouth_{m.lower()}.svg", mouth(m, v)), "pivot": [0, 0]} for m in MOUTHS}
        faces[v] = f

    manifest = {
        "schema": "cartoon-character/1", "id": "max", "name": "Max", "version": "0.1.0",
        "license": "original-repo", "authors": ["japanese-anime-ai-studio contributors (C1)"],
        "description": "Energetic 16-year-old in a blue cap with a white front panel, mustard "
                       "T-shirt with a red stripe, slate shorts, striped socks, red sneakers.",
        "proportions": PROPORTIONS, "palette": PAL,
        "style": {"line_width": LW, "taper": 0.55, "boil": 0.7, "far_tint": 0.16},
        "views": views, "face": faces, "hands": hands,
        "smear": {"enabled": True, "max_stretch": 1.6, "min_speed": 2600},
    }
    (OUT / "character.json").write_text(json.dumps(manifest, indent=2) + "\n")
    (OUT / "LICENSE.md").write_text(
        "# Max: artwork licence\n\nOriginal character designed for this repository by the cartoon "
        "program's artwork agent (C1). Every SVG here is written by "
        "`scripts/cartoon/art/max.py` (shapes from `shapes.py`); no third-party art, fonts or "
        "references were copied. Licensed with the repository (`original-repo`).\n")
    return manifest


if __name__ == "__main__":
    m = build()
    total = sum((OUT / r).stat().st_size for r in FILES)
    print(f"[max] wrote {len(FILES)} SVG files ({total / 1024:.0f} KB) + character.json to {OUT}")
