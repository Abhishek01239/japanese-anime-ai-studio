"""SVG v1 subset importer (C4).

Parses exactly the subset in docs/CHARACTER_ASSET_SCHEMA.md §5 into skia paths
tagged with their role, so `inkpaint.bake` can treat ink, shading and fills
differently (skia's own SVG renderer can draw the file, but cannot taper its
lines, bake line-boil or tint by role).

- Elements: svg, g, path, circle, ellipse, rect, polygon, polyline, line.
- Path commands: M L H V C S Q T Z, absolute and relative (no arcs).
- Transforms: translate, rotate (with optional centre), scale, matrix, nested.
- Paint: none, or a palette colour written #rrggbb (lowercase).
- Roles from `class`: fill (default), shade, highlight, ink, detail.

Anything else raises `SvgSubsetError(name, element, reason)`. Parsing uses the
stdlib `xml.etree` on documents that contain no DTD (DOCTYPE and ENTITY are
refused before parsing), so no external entity is ever resolved.
"""
from __future__ import annotations

import hashlib
import math
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

import skia

ROLES = ("fill", "shade", "highlight", "ink", "detail")
ELEMENTS = ("svg", "g", "path", "circle", "ellipse", "rect", "polygon", "polyline", "line")
ATTRS = {"viewBox", "d", "points", "cx", "cy", "r", "rx", "ry", "x", "y", "width", "height",
         "x1", "y1", "x2", "y2", "fill", "stroke", "stroke-width", "stroke-linecap",
         "stroke-linejoin", "opacity", "fill-opacity", "transform", "id", "class",
         "xmlns", "version"}
CAPS = {"butt": skia.Paint.kButt_Cap, "round": skia.Paint.kRound_Cap, "square": skia.Paint.kSquare_Cap}
JOINS = {"miter": skia.Paint.kMiter_Join, "round": skia.Paint.kRound_Join, "bevel": skia.Paint.kBevel_Join}
SVG_NS = "{http://www.w3.org/2000/svg}"


class SvgSubsetError(ValueError):
    def __init__(self, name: str, element: str, reason: str):
        self.name, self.element, self.reason = name, element, reason
        super().__init__(f"{name}: <{element}> {reason}")


@dataclass
class Shape:
    role: str
    path: skia.Path                 # already in the document's coordinates
    fill: str | None                # palette key
    stroke: str | None              # palette key
    width: float = 0.0              # stroke width in document units
    cap: str = "butt"
    join: str = "miter"
    opacity: float = 1.0
    index: int = 0                  # document order
    element: str = "path"


@dataclass
class SvgArt:
    name: str
    view_box: skia.Rect
    shapes: list[Shape] = field(default_factory=list)
    source_hash: str = ""           # sha1 of the file bytes (bake cache key)


# --------------------------------------------------------------------- numbers
_NUM = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_TOK = re.compile(r"([MmLlHhVvCcSsQqTtZzAa])|([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)|([\s,]+)|(.)")


def _f(el, key, default=0.0, name="", tag=""):
    v = el.get(key)
    if v is None:
        return default
    m = _NUM.fullmatch(v.strip())
    if not m:
        raise SvgSubsetError(name, tag, f"{key}={v!r} is not a number")
    return float(v)


def _numbers(text: str) -> list[float]:
    return [float(x) for x in _NUM.findall(text or "")]


# --------------------------------------------------------------------- transforms
_TF = re.compile(r"\s*(translate|rotate|scale|matrix|skewX|skewY)\s*\(([^)]*)\)\s*,?")


def parse_transform(text: str | None, name: str = "", tag: str = "") -> skia.Matrix:
    m = skia.Matrix()
    if not text:
        return m
    pos = 0
    text = text.strip()
    while pos < len(text):
        g = _TF.match(text, pos)
        if not g:
            raise SvgSubsetError(name, tag, f"transform {text!r} is not in the subset")
        kind, args = g.group(1), _numbers(g.group(2))
        pos = g.end()
        t = skia.Matrix()
        if kind == "translate" and len(args) in (1, 2):
            t.setTranslate(args[0], args[1] if len(args) > 1 else 0.0)
        elif kind == "scale" and len(args) in (1, 2):
            t.setScale(args[0], args[1] if len(args) > 1 else args[0])
        elif kind == "rotate" and len(args) in (1, 3):
            if len(args) == 3:
                t.setRotate(args[0], args[1], args[2])
            else:
                t.setRotate(args[0])
        elif kind == "matrix" and len(args) == 6:
            a, b, c, d, e, f_ = args
            t.setAll(a, c, e, b, d, f_, 0, 0, 1)
        else:
            raise SvgSubsetError(name, tag, f"transform {kind}({g.group(2)}) is not in the subset")
        m.preConcat(t)
    return m


def matrix_scale(m: skia.Matrix) -> float:
    det = m.getScaleX() * m.getScaleY() - m.getSkewX() * m.getSkewY()
    return math.sqrt(abs(det)) or 1.0


# --------------------------------------------------------------------- path data
def parse_path_data(d: str, name: str = "", tag: str = "path") -> skia.Path:
    toks: list = []
    for cmd, num, _ws, bad in _TOK.findall(d or ""):
        if cmd:
            if cmd in "Aa":
                raise SvgSubsetError(name, tag, "arc commands (A) are not in the subset")
            toks.append(cmd)
        elif num:
            toks.append(float(num))
        elif bad:
            raise SvgSubsetError(name, tag, f"bad path data near {bad!r}")
    p = skia.Path()
    i, cmd = 0, None
    cx = cy = sx = sy = 0.0
    last_c = last_q = None           # reflection points for S / T

    def take(n):
        nonlocal i
        if i + n > len(toks) or any(isinstance(t, str) for t in toks[i:i + n]):
            raise SvgSubsetError(name, tag, f"path command {cmd} is missing numbers")
        v = toks[i:i + n]
        i += n
        return v

    while i < len(toks):
        if isinstance(toks[i], str):
            cmd = toks[i]
            i += 1
        elif cmd is None:
            raise SvgSubsetError(name, tag, "path data does not start with a command")
        rel = cmd.islower()
        c = cmd.upper()
        ox, oy = (cx, cy) if rel else (0.0, 0.0)
        if c == "Z":
            p.close()
            cx, cy = sx, sy
            last_c = last_q = None
            continue
        if c == "M":
            x, y = take(2)
            cx, cy = ox + x, oy + y
            sx, sy = cx, cy
            p.moveTo(cx, cy)
            cmd = "l" if rel else "L"            # extra pairs are line-tos
            last_c = last_q = None
        elif c == "L":
            x, y = take(2)
            cx, cy = ox + x, oy + y
            p.lineTo(cx, cy)
            last_c = last_q = None
        elif c == "H":
            (x,) = take(1)
            cx = ox + x
            p.lineTo(cx, cy)
            last_c = last_q = None
        elif c == "V":
            (y,) = take(1)
            cy = oy + y
            p.lineTo(cx, cy)
            last_c = last_q = None
        elif c == "C":
            x1, y1, x2, y2, x, y = take(6)
            p.cubicTo(ox + x1, oy + y1, ox + x2, oy + y2, ox + x, oy + y)
            last_c = (ox + x2, oy + y2)
            cx, cy = ox + x, oy + y
            last_q = None
        elif c == "S":
            x2, y2, x, y = take(4)
            x1, y1 = (2 * cx - last_c[0], 2 * cy - last_c[1]) if last_c else (cx, cy)
            p.cubicTo(x1, y1, ox + x2, oy + y2, ox + x, oy + y)
            last_c = (ox + x2, oy + y2)
            cx, cy = ox + x, oy + y
            last_q = None
        elif c == "Q":
            x1, y1, x, y = take(4)
            p.quadTo(ox + x1, oy + y1, ox + x, oy + y)
            last_q = (ox + x1, oy + y1)
            cx, cy = ox + x, oy + y
            last_c = None
        elif c == "T":
            x, y = take(2)
            x1, y1 = (2 * cx - last_q[0], 2 * cy - last_q[1]) if last_q else (cx, cy)
            p.quadTo(x1, y1, ox + x, oy + y)
            last_q = (x1, y1)
            cx, cy = ox + x, oy + y
            last_c = None
    return p


# --------------------------------------------------------------------- shapes
def _shape_path(el, tag: str, name: str) -> skia.Path:
    f = lambda k, d=0.0: _f(el, k, d, name, tag)  # noqa: E731
    p = skia.Path()
    if tag == "path":
        return parse_path_data(el.get("d", ""), name, tag)
    if tag == "circle":
        p.addCircle(f("cx"), f("cy"), f("r"))
    elif tag == "ellipse":
        cx, cy, rx, ry = f("cx"), f("cy"), f("rx"), f("ry")
        p.addOval(skia.Rect.MakeLTRB(cx - rx, cy - ry, cx + rx, cy + ry))
    elif tag == "rect":
        r = skia.Rect.MakeXYWH(f("x"), f("y"), f("width"), f("height"))
        rx, ry = el.get("rx"), el.get("ry")
        if rx is not None or ry is not None:
            rxv = f("rx", f("ry")) if rx is not None else f("ry")
            ryv = f("ry", rxv) if ry is not None else rxv
            p.addRRect(skia.RRect.MakeRectXY(r, rxv, ryv))
        else:
            p.addRect(r)
    elif tag in ("polygon", "polyline"):
        pts = _numbers(el.get("points", ""))
        if len(pts) < 4 or len(pts) % 2:
            raise SvgSubsetError(name, tag, "points needs at least two x,y pairs")
        p.moveTo(pts[0], pts[1])
        for k in range(2, len(pts), 2):
            p.lineTo(pts[k], pts[k + 1])
        if tag == "polygon":
            p.close()
    elif tag == "line":
        p.moveTo(f("x1"), f("y1"))
        p.lineTo(f("x2"), f("y2"))
    return p


def _paint_key(value, palette_rev, name, tag, attr):
    if value is None or value == "none":
        return None
    if not re.fullmatch(r"#[0-9a-f]{6}", value):
        raise SvgSubsetError(name, tag, f"{attr}={value!r} must be none or a lowercase #rrggbb palette colour")
    if value not in palette_rev:
        raise SvgSubsetError(name, tag, f"{attr}={value} is not a palette colour")
    return palette_rev[value]


def parse_svg(data: bytes, palette: dict[str, str], name: str = "art.svg") -> SvgArt:
    text = data.decode("utf-8") if isinstance(data, (bytes, bytearray)) else str(data)
    if re.search(r"<!DOCTYPE|<!ENTITY", text, re.I):
        raise SvgSubsetError(name, "svg", "DTDs and entities are not allowed")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as e:
        raise SvgSubsetError(name, "svg", f"is not well-formed XML ({e})") from None
    palette_rev: dict[str, str] = {}
    for k, v in palette.items():
        palette_rev.setdefault(str(v).lower(), k)
    if _tag(root) != "svg":
        raise SvgSubsetError(name, _tag(root), "the root element must be <svg>")
    vb = _numbers(root.get("viewBox", ""))
    if len(vb) != 4 or vb[2] <= 0 or vb[3] <= 0:
        raise SvgSubsetError(name, "svg", "needs a viewBox with a positive size")
    art = SvgArt(name, skia.Rect.MakeXYWH(*vb), source_hash=hashlib.sha1(text.encode()).hexdigest())
    _walk(root, skia.Matrix(), 1.0, art, palette_rev, name, inherited={})
    return art


def _tag(el) -> str:
    t = el.tag
    if isinstance(t, str) and t.startswith(SVG_NS):
        return t[len(SVG_NS):]
    if isinstance(t, str) and t.startswith("{"):
        return t                         # foreign namespace: rejected below
    return t if isinstance(t, str) else "?"


INHERIT = ("fill", "stroke", "stroke-width", "stroke-linecap", "stroke-linejoin", "class")


def _walk(el, matrix, opacity, art, palette_rev, name, inherited):
    tag = _tag(el)
    if tag not in ELEMENTS:
        raise SvgSubsetError(name, tag, "is not in the subset")
    for k in el.attrib:
        local = k.split("}")[-1] if k.startswith("{") else k
        if local not in ATTRS or (k.startswith("{") and "xlink" in k):
            raise SvgSubsetError(name, tag, f"attribute {local!r} is not in the subset")
    if (el.text or "").strip():
        raise SvgSubsetError(name, tag, "text content is not allowed")
    m = skia.Matrix()
    m.setConcat(matrix, skia.Matrix())
    if tag != "svg":
        m.preConcat(parse_transform(el.get("transform"), name, tag))
    elif el.get("transform"):
        raise SvgSubsetError(name, tag, "transform on <svg> is not in the subset")
    op = opacity * _f(el, "opacity", 1.0, name, tag)
    attrs = dict(inherited)
    for k in INHERIT:
        if el.get(k) is not None:
            attrs[k] = el.get(k)
    if tag in ("svg", "g"):
        for child in el:
            _walk(child, m, op, art, palette_rev, name, attrs)
        return
    if len(el):
        raise SvgSubsetError(name, tag, "shapes cannot have child elements")
    role = attrs.get("class", "fill").strip() or "fill"
    if role not in ROLES:
        raise SvgSubsetError(name, tag, f"class {role!r} is not a role ({', '.join(ROLES)})")
    if "fill" not in attrs and tag != "line":
        raise SvgSubsetError(name, tag, "needs a fill (none or a palette colour); "
                                        "SVG's implicit black is not a palette colour")
    fill = _paint_key(attrs.get("fill"), palette_rev, name, tag, "fill")
    stroke = _paint_key(attrs.get("stroke"), palette_rev, name, tag, "stroke")
    cap = attrs.get("stroke-linecap", "butt")
    join = attrs.get("stroke-linejoin", "miter")
    if cap not in CAPS or join not in JOINS:
        raise SvgSubsetError(name, tag, f"stroke-linecap/linejoin {cap}/{join} is not in the subset")
    width = float(attrs.get("stroke-width", 1.0)) * matrix_scale(m)
    path = _shape_path(el, tag, name)
    path.transform(m)
    art.shapes.append(Shape(role, path, fill, stroke, width, cap, join,
                            op * _f(el, "fill-opacity", 1.0, name, tag),
                            len(art.shapes), tag))
