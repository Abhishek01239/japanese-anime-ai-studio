"""C4: SVG subset importer and ink-and-paint baking."""
from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

skia = pytest.importorskip("skia")
np = pytest.importorskip("numpy")

from animation.cartoon import inkpaint as IP  # noqa: E402
from animation.cartoon.svg_import import SvgSubsetError, parse_svg  # noqa: E402

PAL = {"outline": "#2b2233", "skin": "#f6cfae", "skin_shadow": "#e2a684", "skin_highlight": "#fde6d2",
       "shirt": "#ffb427"}
STYLE = {"line_width": 7, "taper": 0.55, "boil": 0.7, "far_tint": 0.16}
MAX = ROOT / "assets" / "cartoon" / "max"


@pytest.fixture(autouse=True)
def _no_disk_cache(monkeypatch):
    monkeypatch.setattr(IP, "CACHE_DIR", None)


def svg(body: str, vb="0 0 200 200") -> bytes:
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{vb}">{body}</svg>'.encode()


def render(art, frame=0, far=False, size=(200, 200), scale=1.0, offset=(0, 0)):
    surf = skia.Surface(*size)
    c = surf.getCanvas()
    c.clear(skia.ColorTRANSPARENT)
    c.translate(*offset)
    c.scale(scale, scale)
    art.draw(c, frame, far)
    return surf.makeImageSnapshot().toarray()        # BGRA or RGBA, alpha last


def alpha_bbox(a, thr=40):
    ys, xs = np.nonzero(a[:, :, 3] > thr)
    return xs.min(), ys.min(), xs.max(), ys.max()


# ------------------------------------------------------------------ importer
EVERY = svg(
    '<g transform="translate(10 5) rotate(10 50 50) scale(1.1)">'
    '<path class="fill" d="M10 10 L40 10 l0 20 H10 v-5 h5 V10 Z" fill="#f6cfae"/>'
    '<path class="shade" d="M50 50 C60 40 70 40 80 50 S100 60 110 50 Q120 40 130 50 T150 50 '
    'c5 5 5 10 0 15 s-10 5 -15 0 q-5 -5 0 -10 t10 0 z" fill="#e2a684"/>'
    '<circle class="highlight" cx="30" cy="80" r="10" fill="#fde6d2"/>'
    '<ellipse cx="60" cy="90" rx="12" ry="6" fill="#ffb427" opacity="0.8" fill-opacity="0.5"/>'
    '<rect x="5" y="120" width="30" height="20" rx="4" fill="#ffb427"/>'
    '<polygon points="100,100 120,110 110,130" fill="#f6cfae"/>'
    '<polyline class="detail" points="10,150 20,160 30,150" fill="none" stroke="#2b2233" stroke-width="3"/>'
    '<line class="ink" x1="40" y1="170" x2="90" y2="170" stroke="#2b2233" stroke-width="7" '
    'stroke-linecap="round" stroke-linejoin="round"/>'
    '<g transform="matrix(1 0 0 1 5 5)"><path class="ink" d="M150 150 L170 170" fill="none" '
    'stroke="#2b2233" stroke-width="7" stroke-linecap="square"/></g>'
    '</g>')


def test_every_subset_element_parses():
    art = parse_svg(EVERY, PAL, "every.svg")
    tags = [s.element for s in art.shapes]
    assert tags == ["path", "path", "circle", "ellipse", "rect", "polygon", "polyline", "line", "path"]
    roles = [s.role for s in art.shapes]
    assert roles[:4] == ["fill", "shade", "highlight", "fill"] and roles[6:8] == ["detail", "ink"]
    assert art.shapes[0].fill == "skin" and art.shapes[7].stroke == "outline"
    assert art.shapes[3].opacity == pytest.approx(0.4)
    assert art.shapes[7].width == pytest.approx(7 * 1.1, rel=1e-3)       # scaled by the transform
    assert [s.index for s in art.shapes] == list(range(9))               # document order kept
    assert all(not s.path.isEmpty() for s in art.shapes)
    assert art.source_hash


def test_relative_and_absolute_paths_agree():
    a = parse_svg(svg('<path d="M10 10 L50 10 L50 40 Z" fill="#ffb427"/>'), PAL, "a").shapes[0].path
    b = parse_svg(svg('<path d="m10 10 l40 0 l0 30 z" fill="#ffb427"/>'), PAL, "b").shapes[0].path
    assert a.getBounds() == b.getBounds()
    c = parse_svg(svg('<path d="M10 10 50 10 50 40Z" fill="#ffb427"/>'), PAL, "c").shapes[0].path
    assert c.getBounds() == a.getBounds()                                  # implicit line-tos


@pytest.mark.parametrize("body,reason", [
    ('<text x="0" y="0" fill="#ffb427">hi</text>', "not in the subset"),
    ('<image x="0" y="0" width="5" height="5"/>', "not in the subset"),
    ('<path d="M0 0 A5 5 0 0 1 10 10" fill="#ffb427"/>', "arc"),
    ('<linearGradient id="g"/>', "not in the subset"),
    ('<path d="M0 0 L5 5" fill="#ffb427" style="fill:red"/>', "style"),
    ('<path d="M0 0 L5 5 Z" fill="#123456"/>', "not a palette colour"),
    ('<path d="M0 0 L5 5 Z" fill="#FFB427"/>', "lowercase"),
    ('<path d="M0 0 L5 5 Z" fill="red"/>', "lowercase"),
    ('<path d="M0 0 L5 5 Z"/>', "needs a fill"),
    ('<use href="#a"/>', "not in the subset"),
    ('<clipPath id="c"/>', "not in the subset"),
    ('<filter id="f"/>', "not in the subset"),
    ('<style>path{fill:red}</style>', "not in the subset"),
    ('<script>x()</script>', "not in the subset"),
    ('<path class="glow" d="M0 0 L5 5 Z" fill="#ffb427"/>', "not a role"),
    ('<g transform="skewX(10)"><path d="M0 0 L5 5 Z" fill="#ffb427"/></g>', "transform"),
    ('<path d="M0 0 L5" fill="#ffb427"/>', "missing numbers"),
])
def test_forbidden_input_raises(body, reason):
    with pytest.raises(SvgSubsetError) as e:
        parse_svg(svg(body), PAL, "bad.svg")
    assert reason in str(e.value) and "bad.svg" in str(e.value)


def test_dtd_and_entities_refused():
    data = b'<?xml version="1.0"?><!DOCTYPE svg [<!ENTITY x SYSTEM "file:///etc/passwd">]>' + svg("")
    with pytest.raises(SvgSubsetError):
        parse_svg(data, PAL, "dtd.svg")


def test_bounds_match_skia_svg_renderer():
    """Cross-check: our import draws where skia's own SVG renderer does (±1 px)."""
    body = ('<g transform="translate(20 10) rotate(15 80 80)">'
            '<path d="M20 30 C60 0 120 10 150 60 S140 150 90 160 Q40 165 30 120 T20 30 Z" fill="#ffb427"/>'
            '<ellipse cx="90" cy="90" rx="30" ry="15" fill="#f6cfae"/>'
            '<rect x="40" y="140" width="40" height="20" rx="5" fill="#e2a684"/></g>')
    data = svg(body)
    dom = skia.SVGDOM.MakeFromStream(skia.MemoryStream(data))
    dom.setContainerSize(skia.Size(200, 200))
    surf = skia.Surface(200, 200)
    surf.getCanvas().clear(skia.ColorTRANSPARENT)
    dom.render(surf.getCanvas())
    ref = alpha_bbox(surf.makeImageSnapshot().toarray())
    ours = alpha_bbox(render(IP.bake(parse_svg(data, PAL, "x"), PAL, STYLE)))
    assert all(abs(a - b) <= 1 for a, b in zip(ref, ours)), (ref, ours)


# ------------------------------------------------------------------ baking
LINE = svg('<path class="ink" d="M20 100 L180 100" fill="none" stroke="#2b2233" stroke-width="12" '
           'stroke-linecap="round"/>')
RING = svg('<circle class="ink" cx="100" cy="100" r="60" fill="none" stroke="#2b2233" stroke-width="10"/>')


def _col_thickness(a, x):
    return int((a[:, x, 3] > 128).sum())


def test_ink_tapers_toward_open_ends():
    art = IP.bake(parse_svg(LINE, PAL, "line.svg"), PAL, {**STYLE, "boil": 0})
    a = render(art)
    mid, end = _col_thickness(a, 100), _col_thickness(a, 24)
    assert mid >= 11 and end <= mid * 0.75, (mid, end)


def test_ink_is_heavier_on_the_shadow_side():
    """Key light from the top left: the bottom-right of an outline is the heavy side."""
    art = IP.bake(parse_svg(RING, PAL, "ring.svg"), PAL, {**STYLE, "boil": 0})
    a = render(art)
    top = int((a[:60, 100, 3] > 128).sum())
    bottom = int((a[140:, 100, 3] > 128).sum())
    assert bottom > top + 2, (top, bottom)


def test_ink_is_closed_and_hole_free():
    art = IP.bake(parse_svg(RING, PAL, "ring.svg"), PAL, STYLE)
    a = render(art)
    assert a[100, 100, 3] == 0                          # inside stays empty
    for ang in range(0, 360, 10):                       # the ring is unbroken
        import math
        x = int(100 + 60 * math.cos(math.radians(ang)))
        y = int(100 + 60 * math.sin(math.radians(ang)))
        assert a[y, x, 3] > 200, ang


def test_boil_variants_are_held_two_frames_and_differ():
    art = IP.bake(parse_svg(RING, PAL, "ring.svg"), PAL, STYLE)
    assert art.n_variants == IP.BOIL_VARIANTS == 3 and IP.BOIL_HOLD == 2
    frames = [render(art, f) for f in range(8)]
    for f in range(0, 8, 2):
        assert np.array_equal(frames[f], frames[f + 1])                  # held 2 frames
    assert not np.array_equal(frames[0], frames[2]) and not np.array_equal(frames[2], frames[4])
    assert np.array_equal(frames[0], frames[6])                          # (frame // 2) % 3
    # the wobble is subtle: outlines move by about a pixel, never more than ~2
    d = np.abs(frames[0][:, :, 3].astype(int) - frames[2][:, :, 3].astype(int))
    assert d.max() > 0 and (d > 128).sum() < 0.25 * (frames[0][:, :, 3] > 128).sum()


def test_no_boil_means_one_drawing():
    art = IP.bake(parse_svg(RING, PAL, "ring.svg"), PAL, {**STYLE, "boil": 0})
    assert art.n_variants == 1
    assert np.array_equal(render(art, 0), render(art, 5))


def test_bake_and_draw_are_deterministic():
    a = render(IP.bake(parse_svg(EVERY, PAL, "every.svg"), PAL, STYLE), 3, False, scale=1.3)
    b = render(IP.bake(parse_svg(EVERY, PAL, "every.svg"), PAL, STYLE), 3, False, scale=1.3)
    assert np.array_equal(a, b)


def test_document_order_is_paint_order():
    """A fill after an ink line covers it (sleeve over arm), whatever the roles."""
    data = svg('<path class="ink" d="M20 100 L180 100" fill="none" stroke="#2b2233" stroke-width="10"/>'
               '<rect x="80" y="80" width="40" height="40" fill="#ffb427"/>')
    a = render(IP.bake(parse_svg(data, PAL, "o.svg"), PAL, {**STYLE, "boil": 0}))
    px = a[100, 100]
    rgb = sorted(int(v) for v in px[:3])
    assert rgb[-1] > 200                                # shirt orange on top, not dark ink


def test_far_side_is_darker_and_thinner():
    data = svg('<rect x="40" y="40" width="120" height="120" fill="#ffb427"/>'
               '<path class="ink" d="M40 180 L160 180" fill="none" stroke="#2b2233" stroke-width="10"/>')
    art = IP.bake(parse_svg(data, PAL, "far.svg"), PAL, {**STYLE, "boil": 0})
    near, far = render(art), render(art, far=True)
    assert far[100, 100, :3].astype(int).sum() < near[100, 100, :3].astype(int).sum()
    assert _col_thickness(far, 100) < _col_thickness(near, 100) + 0
    assert (far[160:, 100, 3] > 128).sum() < (near[160:, 100, 3] > 128).sum()


def test_big_fills_glow_toward_the_key_light():
    data = svg('<rect x="20" y="20" width="160" height="160" fill="#ffb427"/>')
    a = render(IP.bake(parse_svg(data, PAL, "g.svg"), PAL, STYLE)).astype(int)
    lit, dark = a[30, 30, :3].sum(), a[170, 170, :3].sum()
    assert lit > dark + 6                       # lighter at the top left
    assert np.array_equal(a[150, 150, :3], a[170, 170, :3])   # no glow edge: plain colour beyond reach


def test_bounds_cover_the_drawing():
    art = IP.bake(parse_svg(EVERY, PAL, "every.svg"), PAL, STYLE)
    a = render(art, size=(260, 260))
    x0, y0, x1, y1 = alpha_bbox(a, 1)
    b = art.bounds
    assert b.left() <= x0 and b.top() <= y0 and b.right() >= x1 and b.bottom() >= y1


def test_disk_cache_round_trip(tmp_path, monkeypatch):
    monkeypatch.setattr(IP, "CACHE_DIR", str(tmp_path))
    first = IP.bake(parse_svg(EVERY, PAL, "every.svg"), PAL, STYLE)
    assert len(list(tmp_path.glob("*.skp3"))) == 1
    again = IP.bake(parse_svg(EVERY, PAL, "every.svg"), PAL, STYLE)
    assert again.stats.get("disk") == 1
    for f in (0, 2, 4):
        assert np.array_equal(render(first, f), render(again, f))
    assert again.bounds == first.bounds
    # a different style is a different entry
    IP.bake(parse_svg(EVERY, PAL, "every.svg"), PAL, {**STYLE, "taper": 0.2})
    assert len(list(tmp_path.glob("*.skp3"))) == 2


def test_raster_cache_matches_vectors_closely(monkeypatch):
    art = IP.bake(parse_svg(EVERY, PAL, "every.svg"), PAL, STYLE)
    vec = render(art, scale=1.2).astype(int)
    monkeypatch.setattr(IP, "RASTER", True)
    ras = render(art, scale=1.2).astype(int)
    assert art.stats["raster"] == 1
    assert np.abs(vec - ras).mean() < 2.0


# ------------------------------------------------------------------ the character
@pytest.mark.skipif(not (MAX / "character.json").exists(), reason="Max package missing")
def test_package_uses_ink_and_paint():
    from animation.cartoon.assets import load_character
    pkg = load_character(MAX)
    art = pkg.art("front", "part", "head")
    assert isinstance(art, IP.PartArt) and art.n_variants == 3


@pytest.mark.skipif(not (MAX / "character.json").exists(), reason="Max package missing")
def test_whole_package_bakes():
    import json
    m = json.loads((MAX / "character.json").read_text())
    n = 0
    for f in sorted(MAX.rglob("*.svg")):
        art = IP.bake(parse_svg(f.read_bytes(), m["palette"], f.name), m["palette"], m["style"])
        assert not art.bounds.isEmpty()
        n += 1
    assert n >= 140


@pytest.mark.skipif(not (MAX / "character.json").exists(), reason="Max package missing")
def test_frame_cost_close_to_flat_svg():
    """Ink and paint draws a whole walking Max at 1080x1920 within 2.5x the cost
    of skia's plain SVG drawing of the same art (both measured here, so the
    bound holds on any machine)."""
    import animation.cartoon.assets as A
    from animation.cartoon.interfaces import DrawContext
    from animation.cartoon.motion import CartoonPerformer
    from animation.cartoon.puppet import CartoonCharacter
    from animation.rig2d.actions import Beat

    def cost(pkg):
        ch = CartoonCharacter(pkg)
        perf = CartoonPerformer("max", [Beat(0, 3, "walk", "happy", x_from=-50, x_to=50)],
                                fps=30, scale=1.0, leg=335.0)
        surf = skia.Surface(1080, 1920)
        c = surf.getCanvas()

        def frame(i):
            t = i / 30
            pose, _ = perf.pose(t)
            c.clear(skia.ColorWHITE)
            c.save()
            c.translate(540, 1700)
            c.scale(1.05, 1.05)
            c.translate(0, -(ch.thigh + ch.shin + 12))
            ch.draw(c, pose, DrawContext(t, 30, "max", lambda q: perf.pose(max(0, q))[0]))
            c.restore()
            surf.flushAndSubmit()
        for i in range(12):
            frame(i)
        t0 = time.perf_counter()
        for i in range(12, 42):
            frame(i)
        return (time.perf_counter() - t0) / 30

    ink = cost(A.CharacterPackage(MAX, A.load_character(MAX).manifest))
    orig = A._bake
    try:
        A._bake = lambda data, pal, st, name: A._FlatArt(data, name)
        flat = cost(A.CharacterPackage(MAX, A.load_character(MAX).manifest))
    finally:
        A._bake = orig
    print(f"flat {flat * 1000:.1f} ms, ink and paint {ink * 1000:.1f} ms per frame")
    assert ink <= 2.5 * flat + 0.002
