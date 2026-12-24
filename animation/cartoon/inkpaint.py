"""Ink and paint for cartoon SVG parts (C4).

`bake(art, palette, style) -> PartArt` turns one parsed SVG (`svg_import`)
into recorded skia Pictures, so drawing a part each frame is one matrix and
one `drawPicture`. Nothing is rasterized ahead of time: the Pictures replay as
vectors at whatever scale and angle the rig needs, on the CPU.

Paint order is the SVG document order; the `class` role only picks how an
element is treated:

| role        | treatment                                                        |
|-------------|------------------------------------------------------------------|
| `fill`      | flat palette colour; big ones get a soft key-light glow on top   |
| `shade`     | flat cel shadow (it stays attached: it is part of the same art)  |
| `highlight` | light shape that fades away from the key light                   |
| `ink`       | tapered, pressure-weighted outline, line-boiled                  |
| `detail`    | thin inner line, tapered at its ends, no boil                    |

Ink. A stroke becomes a filled shape whose width varies along the line:
- open ends taper to `1 - style.taper` of the width (pen lifting off);
- long straight runs thin a little, curves keep full weight;
- the side facing away from the key light (top left) is heavier, the lit
  side lighter: the classic shadow-side line weight;
- joins and caps are round, corners get round joins.
Line boil: `BOIL_VARIANTS` drawings with a slow, seeded wobble of at most
`style.boil` × 0.5 units on the ink centre line and ±4 % on its width,
each held `BOIL_HOLD` frames (12 drawings/s at 24-30 fps). With boil 0 there
is one drawing. The wobble is low-frequency, so lines breathe instead of
crawling, and closed outlines join seamlessly.

Far side (`draw(..., far=True)`): colours darkened by `style.far_tint` and
ink `FAR_LINE` × thinner, baked lazily the first time a far part is drawn.
Everything is deterministic (seeds from the file name, never `hash()`).
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import random
from collections import OrderedDict
import zlib

import skia

from animation.cartoon.svg_import import CAPS, JOINS, SvgArt

BOIL_HOLD = 2
BOIL_VARIANTS = 3
KEY_LIGHT = (-0.6, -0.8)        # unit vector toward the light: top left
STEP = 1.5                      # ink analysis step (document units)
SPLINE_STEP = 6.0               # spacing of the Bézier points on each side of a line
CORNER_SPLIT_DEG = 25.0         # a turn this sharp between samples is a corner (round join)
GRADIENT = 0.14                 # key-light glow on big fills: white at this alpha at the lit edge
GLOW_REACH = 0.6                # ...fading to nothing this far across the shape
HIGHLIGHT_MIN = 12.0            # highlights smaller than this (bbox diagonal) stay flat
GRADIENT_MIN = 60.0             # fills smaller than this (bbox diagonal) get no glow
HIGHLIGHT_FADE = 0.55           # highlight alpha at its far (shadow) end
SHADOW_WEIGHT = 0.30            # ink heavier/lighter by this share on shadow/lit side
STRAIGHT_THIN = 0.30            # long straight runs thin by up to taper × this
CORNER_DEG = 6.0                # turns sharper than this get a round join
BOIL_AMP = 0.5                  # wobble = style.boil × this (units)
BOIL_WIDTH = 0.04
FAR_LINE = 0.85
INK_VERSION = "c4-2"            # bump when baking changes: old disk cache entries are ignored
# Image cache of parts (off by default): measured slower than replaying the
# vectors on skia's CPU backend, because rotated bilinear image draws are costly
RASTER = os.environ.get("CARTOON_RASTER", "") not in ("", "0")
# Disk cache of baked Pictures, so every render process (shards, retries) skips
# the bake. Set CARTOON_INK_CACHE=0 to turn it off, or to a folder to move it.
_cache_env = os.environ.get("CARTOON_INK_CACHE", "")
CACHE_DIR = None if _cache_env == "0" else (
    _cache_env or os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                               ".cache", "cartoon_ink"))
RASTER_STEPS = 8                # raster scales per doubling (≤ 9 % resample)
RASTER_MAX = 4096               # largest cached image side (px); bigger draws as vectors
RASTER_KEEP = 24                # cached images per part (LRU)
SIMPLIFY = True                 # merge fallback quads into one outline
DETAIL_TAPER = 0.8              # detail lines taper this share of style.taper


def _rgb(hex_: str):
    h = hex_.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _color(hex_: str, alpha: float = 1.0, darken: float = 0.0, mix=None):
    r, g, b = _rgb(hex_)
    if mix is not None:                       # (target rgb, amount)
        (tr, tg, tb), k = mix
        r, g, b = r + (tr - r) * k, g + (tg - g) * k, b + (tb - b) * k
    if darken:                                # far side: same hue, darker
        r, g, b = r * (1 - darken), g * (1 - darken), b * (1 - darken)
    c = lambda v: max(0, min(255, int(round(v))))  # noqa: E731
    return skia.Color(c(r), c(g), c(b), c(alpha * 255))


def _smooth(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


# ------------------------------------------------------------------ ink geometry
def _contours(path: skia.Path):
    pm = skia.PathMeasure(path, False, 1.0)
    while True:
        L = pm.getLength()
        if L > 1e-3:
            n = max(2, int(math.ceil(L / STEP)))
            pts, tans = [], []
            for k in range(n + 1):
                p, t = pm.getPosTan(L * k / n)
                pts.append((p.fX, p.fY))
                tl = math.hypot(t.fX, t.fY) or 1.0
                tans.append((t.fX / tl, t.fY / tl))
            yield pts, tans, L, pm.isClosed()
        if not pm.nextContour():
            break


def _straightness(tans, closed: bool, step: float):
    """0 on curves .. 1 on long straight runs (turn rate smoothed over ~24 units)."""
    n = len(tans)
    turn = [0.0] * n
    for k in range(1, n):
        a, b = tans[k - 1], tans[k]
        turn[k] = abs(math.atan2(a[0] * b[1] - a[1] * b[0], a[0] * b[0] + a[1] * b[1]))
    if closed and n > 1:
        turn[0] = turn[-1]
    win = max(1, int(12 / step))
    out = []
    for k in range(n):
        lo, hi = k - win, k + win + 1
        if closed:
            s = sum(turn[i % n] for i in range(lo, hi))
        else:
            s = sum(turn[max(0, lo):min(n, hi)])
        rate = s / (step * (hi - lo))                   # radians per unit
        out.append(1.0 - _smooth(rate * 30.0))          # radius ≲ 30 units counts as a curve
    return out


def _noise(rng: random.Random, L: float, closed: bool):
    """Smooth periodic noise along a line, two octaves, amplitude ≈ 1."""
    waves = []
    for lam, amp in ((90.0, 0.7), (41.0, 0.3)):
        if closed:
            cycles = max(1, round(L / lam))
            lam = L / cycles
        waves.append((2 * math.pi / lam, rng.uniform(0, 2 * math.pi), amp))
    return lambda s: sum(a * math.sin(w * s + ph) for w, ph, a in waves)


def _spline(path: skia.Path, pts, closed: bool, start: bool = True):
    """Catmull-Rom curve through pts as cubics (moveTo first when start)."""
    n = len(pts)
    if start:
        path.moveTo(*pts[0])
    if n == 1:
        return
    last = n if closed else n - 1
    for i in range(last):
        p1, p2 = pts[i], pts[(i + 1) % n]
        if closed:
            p0, p3 = pts[(i - 1) % n], pts[(i + 2) % n]
        else:
            p0 = pts[i - 1] if i > 0 else p1
            p3 = pts[i + 2] if i + 2 < n else p2
        path.cubicTo(p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6,
                     p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6, p2[0], p2[1])


def _area(pts) -> float:
    return 0.5 * sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1]
                     for i in range(len(pts)))


def _disc(x: float, y: float, r: float):
    """A round cap/join as 8 points (spline-smoothed into a circle), positive area."""
    return [(x + r * math.cos(a), y + r * math.sin(a)) for a in (k * math.pi / 4 for k in range(8))]


def _subsample(idx_from: int, idx_to: int, k: int):
    out = list(range(idx_from, idx_to, k))
    if not out or out[-1] != idx_to:
        out.append(idx_to)
    return out


def ink_outline(path: skia.Path, width: float, *, taper: float, centre, cap: str = "round",
                boil: float = 0.0, seed: int = 0, shadow: float = SHADOW_WEIGHT,
                straight_thin: float = STRAIGHT_THIN) -> list:
    """A stroke as filled, variable-width shapes (see module notes).

    Returns paths to fill with the ink colour. Normally one path: each side of
    the line is a smooth Bézier curve through offset points every
    ~SPLINE_STEP units (few edges, cheap to rasterize), every piece and round
    cap wound the same way so overlaps union under the winding rule. Lines
    that bend tighter than their own half-width (rare: tiny details) are
    built from short overlapping quads instead, as a separate path."""
    main = skia.Path()
    main.setFillType(skia.PathFillType.kWinding)
    extra = []
    lx, ly = KEY_LIGHT
    for ci, (pts, tans, L, closed) in enumerate(_contours(path)):
        n = len(pts)
        step = L / max(1, n - 1)
        straight = _straightness(tans, closed, step)
        rng = random.Random(seed * 7919 + ci)
        wob = _noise(rng, L, closed) if boil > 0 else None
        wwob = _noise(rng, L, closed) if boil > 0 else None
        tl = min(L * 0.32, width * 4.0)
        # one outward side per line (a per-point choice would flip mid-line and
        # make the shadow-side weight jump): closed outlines around their own
        # centre, open lines on the side facing away from the part's centre
        cx, cy = ((sum(p[0] for p in pts) / n, sum(p[1] for p in pts) / n) if closed else centre)
        side = sum((p[0] - cx) * -t[1] + (p[1] - cy) * t[0] for p, t in zip(pts, tans))
        out_sign = 1.0 if side >= 0 else -1.0
        left, right, mids, radii, turns = [], [], [], [], []
        for k in range(n):
            s = L * k / max(1, n - 1)
            (px, py), (tx, ty) = pts[k], tans[k]
            nx, ny = -ty, tx                                   # left normal
            f = 1.0 - straight_thin * taper * straight[k]
            if not closed:
                f *= (1.0 - taper) + taper * _smooth(min(s, L - s) / max(tl, 1e-6))
            sx, sy = nx * out_sign, ny * out_sign              # outward
            f *= 1.0 - shadow * (sx * lx + sy * ly)            # away from light: heavier
            if wob is not None:
                f *= 1.0 + BOIL_WIDTH * wwob(s)
                d = BOIL_AMP * boil * wob(s)
                px, py = px + nx * d, py + ny * d
            h = max(0.25, width * f * 0.5)
            mids.append((px, py))
            radii.append(h)
            left.append((px + nx * h, py + ny * h))
            right.append((px - nx * h, py - ny * h))
        for k in range(n):
            a = tans[k - 1] if k > 0 else (tans[-2] if closed and n > 2 else tans[0])
            b = tans[k]
            turns.append(math.acos(max(-1.0, min(1.0, a[0] * b[0] + a[1] * b[1]))))
        # tight bends (inner side would fold over itself): overlapping quads
        if any(t / step * radii[k] > 0.8 and t < math.radians(CORNER_SPLIT_DEG)
               for k, t in enumerate(turns)):
            extra.append(_quads(left, right, mids, radii, tans, closed, cap))
            continue
        corners = [k for k in range(1, n - 1) if turns[k] > math.radians(CORNER_SPLIT_DEG)]
        if closed and not corners:
            sub = _subsample(0, n - 1, max(1, int(round(SPLINE_STEP / step))))[:-1]  # last == first
            ring_l = [left[i] for i in sub]
            ring_r = [right[i] for i in sub]
            outer, inner = (ring_l, ring_r) if abs(_area(ring_l)) > abs(_area(ring_r)) else (ring_r, ring_l)
            if _area(outer) < 0:
                outer = outer[::-1]
            if _area(inner) > 0:
                inner = inner[::-1]
            _spline(main, outer, True)
            main.close()
            _spline(main, inner, True)
            main.close()
            continue
        bounds = [0] + corners + [n - 1]
        for a, b in zip(bounds, bounds[1:]):
            sub = _subsample(a, b, max(1, int(round(SPLINE_STEP / step))))
            side_l = [left[i] for i in sub]
            side_r = [right[i] for i in sub][::-1]
            if _area(side_l + side_r) < 0:
                side_l, side_r = [right[i] for i in sub], [left[i] for i in sub][::-1]
            _spline(main, side_l, False)
            main.lineTo(*side_r[0])
            _spline(main, side_r, False, start=False)
            main.close()
        caps = list(corners)
        if closed:
            caps.append(0)
        elif cap == "round":
            caps += [0, n - 1]
        for k in caps:
            _spline(main, _disc(mids[k][0], mids[k][1], radii[k] * 0.995), True)
            main.close()
        if not closed and cap == "square":
            for k, sgn in ((0, -1), (n - 1, 1)):
                tx, ty = tans[k]
                mx, my = mids[k]
                r = radii[k]
                ex, ey = mx + sgn * tx * r, my + sgn * ty * r
                q = [(mx - ty * r, my + tx * r), (ex - ty * r, ey + tx * r),
                     (ex + ty * r, ey - tx * r), (mx + ty * r, my - tx * r)]
                if _area(q) < 0:
                    q = q[::-1]
                main.moveTo(*q[0])
                for p in q[1:]:
                    main.lineTo(*p)
                main.close()
    return ([main] if not main.isEmpty() else []) + [p for p in extra if not p.isEmpty()]


def _quads(left, right, mids, radii, tans, closed, cap) -> skia.Path:
    out = skia.Path()
    out.setFillType(skia.PathFillType.kWinding)
    n = len(mids)
    for k in range(n - 1):
        q = [left[k], left[k + 1], right[k + 1], right[k]]
        if _area(q) < 0:
            q = q[::-1]
        out.addPoly([skia.Point(*p) for p in q], True)
    for k in range(n):
        if k in (0, n - 1) and not closed and cap != "round":
            continue
        if k in (0, n - 1) or k % 2 == 0:
            d = _disc(mids[k][0], mids[k][1], radii[k])
            out.addPoly([skia.Point(*p) for p in d], True)
    if SIMPLIFY:
        try:
            s = skia.Simplify(out)
            if s is not None and not s.isEmpty():
                return s
        except RuntimeError:
            pass
    return out


# ------------------------------------------------------------------ baking
class PartArt:
    """Baked art for one SVG file. `draw` replays a Picture in the art's own coordinates."""

    def __init__(self, art: SvgArt, palette: dict, style: dict):
        self.name = art.name
        self._art, self._palette, self._style = art, dict(palette), dict(style or {})
        self.boil = float(self._style.get("boil", 0.0))
        self.n_variants = BOIL_VARIANTS if self.boil > 0 else 1
        self._seed = zlib.crc32(art.name.encode())
        self._centre = self._centre_of(art)
        self._detail = {}
        self._glows = {}
        self.bounds = skia.Rect.MakeEmpty()
        self.stats = {"raster": 0, "hit": 0, "vector": 0}
        self._near = self._load_or_record(far=False)
        self._far = None
        self._rasters: OrderedDict = OrderedDict()

    @staticmethod
    def _centre_of(art):
        r = None
        for s in art.shapes:
            if s.role in ("fill", "shade") and s.fill is not None:
                b = s.path.getBounds()
                r = b if r is None else skia.Rect.MakeLTRB(min(r.left(), b.left()), min(r.top(), b.top()),
                                                            max(r.right(), b.right()), max(r.bottom(), b.bottom()))
        if r is None:
            r = art.view_box
        return (r.centerX(), r.centerY())

    def variant(self, frame: int) -> int:
        return (frame // BOIL_HOLD) % self.n_variants

    def draw(self, canvas, frame: int = 0, far: bool = False):
        pics = self._near
        if far and float(self._style.get("far_tint", 0.0)) > 0:
            if self._far is None:
                self._far = self._load_or_record(far=True)
            pics = self._far
        v = self.variant(frame)
        if RASTER and self._draw_raster(canvas, pics, v, far):
            return
        self.stats["vector"] += 1
        canvas.drawPicture(pics[v])

    def _draw_raster(self, canvas, pics, v, far) -> bool:
        """Draw a cached image of the part made at (just above) the canvas scale.

        The image is the Picture rasterized once per (drawing, far, scale step);
        rotation, mirroring, translation and small squash are applied when it is
        drawn, with bilinear sampling. Pixels depend only on the key, never on
        which frames came before, so shards stay identical."""
        m = canvas.getTotalMatrix()
        if m.hasPerspective():
            return False
        sx = math.hypot(m.getScaleX(), m.getSkewY())
        sy = math.hypot(m.getSkewX(), m.getScaleY())
        s = max(sx, sy)
        if s <= 1e-3:
            return True
        step = math.ceil(math.log2(s) * RASTER_STEPS - 1e-6)
        rs = 2.0 ** (step / RASTER_STEPS)
        b = self.bounds
        w, h = int(math.ceil(b.width() * rs)) + 4, int(math.ceil(b.height() * rs)) + 4
        if w > RASTER_MAX or h > RASTER_MAX:
            return False
        key = (v, far, step)
        img = self._rasters.get(key)
        if img is None:
            surf = skia.Surface.MakeRasterN32Premul(w, h)
            c = surf.getCanvas()
            c.clear(skia.ColorTRANSPARENT)
            c.translate(2, 2)
            c.scale(rs, rs)
            c.translate(-b.left(), -b.top())
            c.drawPicture(pics[v])
            img = surf.makeImageSnapshot()
            self._rasters[key] = img
            self.stats["raster"] += 1
            while len(self._rasters) > RASTER_KEEP:
                self._rasters.popitem(last=False)
        else:
            self._rasters.move_to_end(key)
            self.stats["hit"] += 1
        canvas.save()
        canvas.translate(b.left(), b.top())
        canvas.scale(1.0 / rs, 1.0 / rs)
        canvas.drawImage(img, -2, -2, skia.SamplingOptions(skia.FilterMode.kLinear))
        canvas.restore()
        return True

    def picture(self, frame: int = 0, far: bool = False) -> skia.Picture:
        if far:
            self.draw(skia.Canvas(skia.Bitmap()), frame, True)   # bakes lazily
            return (self._far or self._near)[self.variant(frame)]
        return self._near[self.variant(frame)]

    # -- disk cache
    def _cache_path(self, far: bool):
        if not CACHE_DIR or not self._art.source_hash:
            return None
        key = json.dumps([INK_VERSION, self._art.source_hash, self.name, sorted(self._palette.items()),
                          sorted((k, str(v)) for k, v in self._style.items()), far], sort_keys=True)
        return os.path.join(CACHE_DIR, hashlib.sha1(key.encode()).hexdigest() + ".skp3")

    def _load_or_record(self, far: bool):
        path = self._cache_path(far)
        if path and os.path.exists(path):
            try:
                with open(path, "rb") as fh:
                    head = json.loads(fh.readline())
                    pics = [skia.Picture.MakeFromData(skia.Data.MakeWithCopy(fh.read(n))) for n in head["sizes"]]
                if len(pics) == self.n_variants and all(p is not None for p in pics):
                    if not far:
                        self.bounds = skia.Rect.MakeLTRB(*head["bounds"])
                    self.stats["disk"] = self.stats.get("disk", 0) + 1
                    return pics
            except (OSError, ValueError, KeyError):
                pass                                    # unreadable entry: bake again
        pics = [self._record(v, far=far) for v in range(self.n_variants)]
        if path:
            try:
                os.makedirs(os.path.dirname(path), exist_ok=True)
                blobs = [bytes(p.serialize()) for p in pics]
                b = self.bounds
                tmp = f"{path}.{os.getpid()}.tmp"
                with open(tmp, "wb") as fh:
                    fh.write((json.dumps({"sizes": [len(x) for x in blobs],
                                          "bounds": [b.left(), b.top(), b.right(), b.bottom()]}) + "\n").encode())
                    for x in blobs:
                        fh.write(x)
                os.replace(tmp, path)                   # atomic: parallel shards never see half a file
            except OSError:
                pass
        return pics

    # -- recording
    def _paths(self, v: int, far: bool):
        """[(path, paint)] for variant v, in document order."""
        st, pal = self._style, self._palette
        lw_style = float(st.get("line_width", 7.0))
        taper = float(st.get("taper", 0.0))
        dark = float(st.get("far_tint", 0.0)) if far else 0.0
        line_k = FAR_LINE if far else 1.0
        out = []
        for s in self._art.shapes:
            op = s.opacity
            if s.fill is not None:
                out.append((s.path, self._fill_paint(s, pal[s.fill], op, dark)))
                if s.role == "fill":
                    glow = self._glow(s, op, dark)
                    if glow is not None:
                        out.append(glow)
            if s.stroke is None or s.width <= 0:
                continue
            col = _color(pal[s.stroke], op, dark)
            if s.role == "ink":
                w = (s.width or lw_style) * line_k
                geo = ink_outline(s.path, w, taper=taper, centre=self._centre, cap=s.cap,
                                  boil=self.boil, seed=self._seed * 31 + s.index * 1009 + v)
                out += [(g, skia.Paint(Color=col, AntiAlias=True)) for g in geo]
            elif s.role == "detail":
                key = (s.index, far)
                if key not in self._detail:
                    self._detail[key] = ink_outline(s.path, s.width * line_k, taper=taper * DETAIL_TAPER,
                                  centre=self._centre, cap=s.cap, shadow=0.0, straight_thin=0.0)
                out += [(g, skia.Paint(Color=col, AntiAlias=True)) for g in self._detail[key]]
            else:                                               # plain stroke
                p = skia.Paint(Color=col, AntiAlias=True, Style=skia.Paint.kStroke_Style,
                               StrokeWidth=s.width * line_k)
                p.setStrokeCap(CAPS[s.cap])
                p.setStrokeJoin(JOINS[s.join])
                out.append((s.path, p))
        return out

    def _fill_paint(self, s, hex_, op, dark):
        p = skia.Paint(AntiAlias=True)
        b = s.path.getBounds()
        diag = math.hypot(b.width(), b.height())
        lx, ly = KEY_LIGHT
        half = diag * 0.5
        if s.role == "highlight" and diag >= HIGHLIGHT_MIN:
            p0 = skia.Point(b.centerX() + lx * half, b.centerY() + ly * half)   # lit end
            p1 = skia.Point(b.centerX() - lx * half, b.centerY() - ly * half)
            c0 = _color(hex_, op, dark)
            c1 = _color(hex_, op * HIGHLIGHT_FADE, dark)
            p.setShader(skia.GradientShader.MakeLinear([p0, p1], [c0, c1]))
        else:
            p.setColor(_color(hex_, op, dark))
        return p

    def _glow(self, s, op, dark):
        """Key-light glow over a big fill: white fading from the lit edge to nothing.

        Only the lit part of the shape is covered (the shape cut by a line
        across the light, where the glow reaches zero), so the costly gradient
        touches about half the pixels and leaves no edge."""
        if s.index not in self._glows:
            b = s.path.getBounds()
            if math.hypot(b.width(), b.height()) < GRADIENT_MIN:
                self._glows[s.index] = None
            else:
                ux, uy = -KEY_LIGHT[0], -KEY_LIGHT[1]            # toward the shadow side
                corners = [(b.left(), b.top()), (b.right(), b.top()), (b.left(), b.bottom()),
                           (b.right(), b.bottom())]
                proj = [x * ux + y * uy for x, y in corners]
                p_min, p_max = min(proj), max(proj)
                p_zero = p_min + GLOW_REACH * (p_max - p_min)
                vx, vy = -uy, ux
                far = (p_max - p_min) * 2 + 10
                a0, a1 = p_min - 10, p_zero
                quad = skia.Path()
                quad.addPoly([skia.Point(ux * a0 + vx * far, uy * a0 + vy * far),
                              skia.Point(ux * a1 + vx * far, uy * a1 + vy * far),
                              skia.Point(ux * a1 - vx * far, uy * a1 - vy * far),
                              skia.Point(ux * a0 - vx * far, uy * a0 - vy * far)], True)
                try:
                    cut = skia.Op(s.path, quad, skia.PathOp.kIntersect_PathOp)
                except RuntimeError:
                    cut = None
                self._glows[s.index] = None if cut is None or cut.isEmpty() else (
                    cut, (ux * p_min, uy * p_min), (ux * p_zero, uy * p_zero))
        g = self._glows[s.index]
        if g is None:
            return None
        cut, a, z = g
        k = GRADIENT * op * (1 - dark)
        paint = skia.Paint(AntiAlias=True)
        paint.setShader(skia.GradientShader.MakeLinear(
            [skia.Point(*a), skia.Point(*z)],
            [skia.Color(255, 255, 255, int(round(255 * k))), skia.Color(255, 255, 255, 0)]))
        return cut, paint

    def _record(self, v: int, far: bool) -> skia.Picture:
        items = self._paths(v, far)
        r = None
        for path, paint in items:
            b = path.getBounds()
            if paint.getStyle() == skia.Paint.kStroke_Style:
                b = b.makeOutset(paint.getStrokeWidth(), paint.getStrokeWidth())
            r = b if r is None else skia.Rect.MakeLTRB(min(r.left(), b.left()), min(r.top(), b.top()),
                                                        max(r.right(), b.right()), max(r.bottom(), b.bottom()))
        if r is None:
            r = self._art.view_box
        r = r.makeOutset(1, 1)
        if not far:
            self.bounds = r if self.bounds.isEmpty() else skia.Rect.MakeLTRB(
                min(self.bounds.left(), r.left()), min(self.bounds.top(), r.top()),
                max(self.bounds.right(), r.right()), max(self.bounds.bottom(), r.bottom()))
        rec = skia.PictureRecorder()
        c = rec.beginRecording(r)
        for path, paint in items:
            c.drawPath(path, paint)
        return rec.finishRecordingAsPicture()


def bake(art: SvgArt, palette: dict[str, str], style: dict) -> PartArt:
    return PartArt(art, palette, style)
