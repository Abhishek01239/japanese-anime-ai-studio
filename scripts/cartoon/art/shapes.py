"""Shape toolkit for writing cartoon character SVGs (C1, authoring only).

Shapes are skia paths built from cubic curves (no arcs, no conics), combined
with skia path operations, and written as SVG in the v1 subset of
docs/CHARACTER_ASSET_SCHEMA.md §5.

`Art` collects layers. Each region is a filled shape with an optional cel
shadow (lit from the top left), a highlight and an ink outline. Before writing,
every region is trimmed to the part that stays visible under the regions drawn
after it, so the file looks the same whatever order a renderer draws its roles.
"""
from __future__ import annotations

import math
from functools import reduce

import skia

K = 0.5523          # cubic circle constant
LIGHT = (-1.0, -0.8)  # direction the light comes FROM (top left)


# -- primitives -------------------------------------------------------------------------
def ellipse(cx, cy, rx, ry=None):
    ry = rx if ry is None else ry
    p = skia.Path()
    p.moveTo(cx + rx, cy)
    p.cubicTo(cx + rx, cy + K * ry, cx + K * rx, cy + ry, cx, cy + ry)
    p.cubicTo(cx - K * rx, cy + ry, cx - rx, cy + K * ry, cx - rx, cy)
    p.cubicTo(cx - rx, cy - K * ry, cx - K * rx, cy - ry, cx, cy - ry)
    p.cubicTo(cx + K * rx, cy - ry, cx + rx, cy - K * ry, cx + rx, cy)
    p.close()
    return p


def smooth(pts, closed=True, t=1 / 6):
    """Catmull-Rom spline through the points, as cubics."""
    n = len(pts)
    p = skia.Path()
    p.moveTo(*pts[0])
    for i in range(n if closed else n - 1):
        p0 = pts[(i - 1) % n] if closed else pts[max(i - 1, 0)]
        p1, p2 = pts[i], pts[(i + 1) % n]
        p3 = pts[(i + 2) % n] if closed else pts[min(i + 2, n - 1)]
        c1 = (p1[0] + (p2[0] - p0[0]) * t, p1[1] + (p2[1] - p0[1]) * t)
        c2 = (p2[0] - (p3[0] - p1[0]) * t, p2[1] - (p3[1] - p1[1]) * t)
        p.cubicTo(*c1, *c2, *p2)
    if closed:
        p.close()
    return p


def poly(pts):
    p = skia.Path()
    p.moveTo(*pts[0])
    for q in pts[1:]:
        p.lineTo(*q)
    p.close()
    return p


def rect(x0, y0, x1, y1):
    return poly([(x0, y0), (x1, y0), (x1, y1), (x0, y1)])


def capsule(a, ra, b, rb):
    """Two circles joined by their outer tangents (a limb segment)."""
    (ax, ay), (bx, by) = a, b
    ang = math.atan2(by - ay, bx - ax) + math.pi / 2
    nx, ny = math.cos(ang), math.sin(ang)
    quad = poly([(ax + nx * ra, ay + ny * ra), (bx + nx * rb, by + ny * rb),
                 (bx - nx * rb, by - ny * rb), (ax - nx * ra, ay - ny * ra)])
    return union(ellipse(ax, ay, ra), ellipse(bx, by, rb), quad)


def limb_ink(a, ra, b, rb):
    """Open outline of a capsule without its top cap: the parent segment shows
    through there, so the joint has no ring (classic cutout joint)."""
    (ax, ay), (bx, by) = a, b
    L = math.hypot(bx - ax, by - ay) or 1.0
    dx, dy = (bx - ax) / L, (by - ay) / L
    nx, ny = -dy, dx
    p = skia.Path()
    p.moveTo(ax + nx * ra, ay + ny * ra)
    p.lineTo(bx + nx * rb, by + ny * rb)
    p.cubicTo(bx + nx * rb + dx * rb * K, by + ny * rb + dy * rb * K,
              bx + dx * rb + nx * rb * K, by + dy * rb + ny * rb * K, bx + dx * rb, by + dy * rb)
    p.cubicTo(bx + dx * rb - nx * rb * K, by + dy * rb - ny * rb * K,
              bx - nx * rb + dx * rb * K, by - ny * rb + dy * rb * K, bx - nx * rb, by - ny * rb)
    p.lineTo(ax - nx * ra, ay - ny * ra)
    return p


def arc_pts(cx, cy, rx, ry, a0, a1, n=12):
    """Points on an ellipse from angle a0 to a1 (degrees, 0 = +x, 90 = +y)."""
    return [(cx + rx * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
             cy + ry * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]


# -- operations ---------------------------------------------------------------------------
def _op(a, b, kind):
    r = skia.Op(a, b, kind)
    return r if r is not None else skia.Path()


def union(*ps):
    return reduce(lambda a, b: _op(a, b, skia.PathOp.kUnion_PathOp), ps)


def inter(a, b):
    return _op(a, b, skia.PathOp.kIntersect_PathOp)


def diff(a, b):
    return _op(a, b, skia.PathOp.kDifference_PathOp)


def xf(p, dx=0.0, dy=0.0, sx=1.0, sy=1.0, rot=0.0, about=(0.0, 0.0)):
    """Scale and rotate (degrees, screen clockwise) about a point, then move."""
    m = skia.Matrix()
    m.setTranslate(-about[0], -about[1])
    m.postScale(sx, sy)
    m.postRotate(rot)
    m.postTranslate(about[0] + dx, about[1] + dy)
    q = skia.Path(p)
    q.transform(m)
    return q


def mirror(p):
    return xf(p, sx=-1.0)


def center(p):
    b = p.computeTightBounds()
    return ((b.left() + b.right()) / 2, (b.top() + b.bottom()) / 2)


def is_empty(p):
    b = p.computeTightBounds()
    return p.countVerbs() < 2 or b.width() < 0.05 or b.height() < 0.05


# -- SVG writing ------------------------------------------------------------------------------
def _f(v):
    s = f"{v:.1f}"
    return "0" if s in ("-0.0", "0.0") else s.rstrip("0").rstrip(".")


def d_of(p):
    out = []
    for verb, pts in p:
        if verb == skia.Path.kMove_Verb:
            out.append(f"M{_f(pts[0].x())} {_f(pts[0].y())}")
        elif verb == skia.Path.kLine_Verb:
            out.append(f"L{_f(pts[1].x())} {_f(pts[1].y())}")
        elif verb == skia.Path.kQuad_Verb:
            out.append(f"Q{_f(pts[1].x())} {_f(pts[1].y())} {_f(pts[2].x())} {_f(pts[2].y())}")
        elif verb == skia.Path.kCubic_Verb:
            out.append("C" + " ".join(f"{_f(q.x())} {_f(q.y())}" for q in pts[1:4]))
        elif verb == skia.Path.kClose_Verb:
            out.append("Z")
        elif verb == skia.Path.kConic_Verb:
            raise ValueError("conic in path: build shapes from cubics only")
    return "".join(out)


class Art:
    """Layers of one SVG file, in drawing order."""

    def __init__(self, palette: dict, ink: str, ink_w: float = 7.0):
        self.pal, self.ink, self.ink_w = palette, ink, ink_w
        self.items: list = []

    def region(self, shape, base, shade=None, hi=None, sd=12.0, hd=9.0, hi_k=0.86,
               ink=True, ink_w=None, extra_shade=None, ink_path=None):
        """Filled shape. `sd` = cel-shadow depth on the side away from the light;
        `hd` = highlight width on the lit side; `extra_shade` = more shadow shapes
        (clipped to the region)."""
        self.items.append(("region", shape, base, shade, hi, sd, hd, hi_k, ink,
                           ink_w if ink_w is not None else self.ink_w, extra_shade, ink_path))
        return self

    def line(self, pts_or_path, width=4.0, color=None, closed=False, role="detail"):
        p = pts_or_path if isinstance(pts_or_path, skia.Path) else smooth(pts_or_path, closed=closed)
        self.items.append(("line", p, color or self.ink, width, role))
        return self

    def _layers(self):
        """[(role, path, fill, stroke, width)] with every region trimmed to what
        is visible under the regions after it."""
        regions = [it for it in self.items if it[0] == "region"]
        out = []
        for idx, it in enumerate(self.items):
            if it[0] == "line":
                _, p, col, w, role = it
                out.append((role, p, None, col, w))
                continue
            _, shape, base, shade, hi, sd, hd, hi_k, ink, ink_w, extra, ink_path = it
            later = [r[1] for r in regions[regions.index(it) + 1:] if r[2] != "none"]
            vis = diff(shape, union(*later)) if later else shape
            if is_empty(vis):
                continue
            if base != "none":
                out.append(("fill", vis, base, None, 0))
            if shade:
                lx, ly = LIGHT
                n = math.hypot(lx, ly)
                lit = xf(shape, dx=lx / n * sd, dy=ly / n * sd)
                s = diff(vis, lit)
                for e in (extra or []):
                    s = union(s, inter(vis, e))
                if not is_empty(s):
                    out.append(("shade", s, shade, None, 0))
            if hi:
                cx, cy = center(shape)
                core = xf(shape, sx=hi_k, sy=hi_k, about=(cx, cy))
                lx, ly = LIGHT
                n = math.hypot(lx, ly)
                h = inter(diff(core, xf(core, dx=-lx / n * hd, dy=-ly / n * hd)), vis)
                if not is_empty(h):
                    out.append(("highlight", h, hi, None, 0))
            if ink:
                out.append(("ink", ink_path if ink_path is not None else vis, None, self.ink, ink_w))
        return out

    def svg(self, pad=8.0):
        layers = self._layers()
        bounds = None
        for role, p, *_rest in layers:
            b = p.computeTightBounds()
            bounds = b if bounds is None else skia.Rect.MakeLTRB(
                min(bounds.left(), b.left()), min(bounds.top(), b.top()),
                max(bounds.right(), b.right()), max(bounds.bottom(), b.bottom()))
        x0, y0 = math.floor(bounds.left() - pad), math.floor(bounds.top() - pad)
        x1, y1 = math.ceil(bounds.right() + pad), math.ceil(bounds.bottom() + pad)
        x0, y0, x1, y1 = min(x0, -2), min(y0, -2), max(x1, 2), max(y1, 2)   # pivot (0,0) inside
        lines = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x0} {y0} {x1 - x0} {y1 - y0}">']
        for role, p, fill, stroke, w in layers:
            d = d_of(p)
            if not d:
                continue
            if stroke is None:
                lines.append(f'  <path class="{role}" d="{d}" fill="{fill}"/>')
            else:
                lines.append(f'  <path class="{role}" d="{d}" fill="none" stroke="{stroke}" '
                             f'stroke-width="{_f(w)}" stroke-linecap="round" stroke-linejoin="round"/>')
        lines.append("</svg>")
        return "\n".join(lines) + "\n", (x0, y0, x1 - x0, y1 - y0)
