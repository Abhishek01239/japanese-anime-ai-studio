"""Load and validate a cartoon character package (C2).

    pkg = load_character("assets/cartoon/max")
    pkg.art("side", "part", "l_thigh").draw(canvas, frame)

`load_character` validates the package (schema, files, SVG subset, palette
colours, pivots) and raises `CartoonAssetError` listing every problem. Art is
baked by C4's `inkpaint.bake` when that module exists; until then each SVG is
drawn flat with skia's own SVG renderer (the first-commit stub of
SHARED_INTERFACES §14.3: no taper, no boil). Either way `PartArt.draw(canvas,
frame, far=False)` draws in the art's own coordinates, so the rig code never
changes when C4 lands.

Caches hold only per-package data (parsed and recorded art), keyed by the
package path and the manifest's modification time (§14.1).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import skia

from animation.cartoon.interfaces import SCHEMA_ID

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "schemas" / "character.schema.json"
MAX_FILE = 64 * 1024
MAX_PACKAGE = 4 * 1024 * 1024
ALLOWED_TAGS = {"svg", "g", "path", "circle", "ellipse", "rect", "polygon", "polyline", "line"}
ROLES = {"fill", "shade", "highlight", "ink", "detail"}
KINDS = ("part", "hand", "eyes", "brows", "mouth", "pupil")


class CartoonAssetError(ValueError):
    def __init__(self, path, problems):
        self.problems = list(problems)
        super().__init__(f"{path}: {len(self.problems)} problem(s):\n  - " + "\n  - ".join(self.problems))


def _view_box(text: str):
    m = re.search(r'viewBox="([^"]+)"', text)
    if not m:
        return None
    v = [float(x) for x in m.group(1).replace(",", " ").split()]
    return v if len(v) == 4 else None


def art_entries(m: dict):
    """Every (where, entry) art reference in a manifest; entry has file and pivot."""
    for vn, v in m.get("views", {}).items():
        for pn, p in v.get("parts", {}).items():
            yield f"views.{vn}.{pn}", p
    for vn, f in m.get("face", {}).items():
        for key in ("eyes", "brows", "mouths"):
            for n, a in f.get(key, {}).items():
                yield f"face.{vn}.{key}.{n}", a
        if "pupils" in f:
            yield f"face.{vn}.pupils", f["pupils"]["art"]
    for shape, views in m.get("hands", {}).items():
        for vn, a in views.items():
            yield f"hands.{shape}.{vn}", a


def validate(path) -> list[str]:
    """Every problem in a package (empty list = valid)."""
    root = Path(path)
    probs: list[str] = []
    mf = root / "character.json"
    if not mf.is_file():
        return [f"missing {mf}"]
    try:
        m = json.loads(mf.read_text())
    except json.JSONDecodeError as e:
        return [f"character.json is not JSON: {e}"]
    try:
        import jsonschema
        schema = json.loads(SCHEMA_PATH.read_text())
        for err in sorted(jsonschema.Draft202012Validator(schema).iter_errors(m), key=str):
            loc = "/".join(str(x) for x in err.absolute_path) or "(root)"
            probs.append(f"schema at {loc}: {err.message}")
    except ImportError:                       # pragma: no cover - jsonschema is in the lock
        if m.get("schema") != SCHEMA_ID:
            probs.append(f"schema must be {SCHEMA_ID}")
    palette = set(m.get("palette", {}).values())
    total, seen = 0, set()
    for where, e in art_entries(m):
        rel = e.get("file", "")
        f = root / rel
        if not f.is_file():
            probs.append(f"{where}: missing file {rel}")
            continue
        if rel in seen:
            continue
        seen.add(rel)
        text = f.read_text()
        size = len(text.encode())
        total += size
        if size > MAX_FILE:
            probs.append(f"{rel}: {size} bytes > 64 KB")
        vb = _view_box(text)
        if vb is None:
            probs.append(f"{rel}: no viewBox")
        else:
            px, py = e.get("pivot", [0, 0])
            if not (vb[0] <= px <= vb[0] + vb[2] and vb[1] <= py <= vb[1] + vb[3]):
                probs.append(f"{rel}: pivot {px},{py} outside the viewBox")
        bad = set(re.findall(r"<([a-zA-Z]+)[\s>/]", text)) - ALLOWED_TAGS
        if bad:
            probs.append(f"{rel}: elements outside the subset: {sorted(bad)}")
        for token in ("<style", "style=", "Gradient", "<text", "url(", "<image"):
            if token in text:
                probs.append(f"{rel}: forbidden {token!r}")
        for col in re.findall(r'(?:fill|stroke)="([^"]+)"', text):
            if col != "none" and col not in palette:
                probs.append(f"{rel}: colour {col} not in the palette")
                break
        for cls in re.findall(r'class="([^"]+)"', text):
            if cls not in ROLES:
                probs.append(f"{rel}: unknown role {cls!r}")
                break
        for d in re.findall(r' d="([^"]+)"', text):
            if re.search(r"[Aa]", d):
                probs.append(f"{rel}: arc command in a path")
                break
    if total > MAX_PACKAGE:
        probs.append(f"package art is {total} bytes > 4 MB")
    return probs


class _FlatArt:
    """Stand-in for C4's PartArt: the SVG recorded once into a skia.Picture."""

    def __init__(self, data: bytes, name: str):
        vb = _view_box(data.decode())
        dom = skia.SVGDOM.MakeFromStream(skia.MemoryStream(data))
        if dom is None:
            raise CartoonAssetError(name, ["skia could not parse the SVG"])
        dom.setContainerSize(skia.Size(vb[2], vb[3]))
        self.bounds = skia.Rect.MakeXYWH(*vb)
        rec = skia.PictureRecorder()
        c = rec.beginRecording(self.bounds)
        c.translate(vb[0], vb[1])
        dom.render(c)
        self._pic = rec.finishRecordingAsPicture()
        self._far = None

    def draw(self, canvas, frame: int = 0, far: bool = False):
        if far and self._far is not None:
            canvas.drawPicture(self._pic, None, self._far)
        else:
            canvas.drawPicture(self._pic)

    def set_far_tint(self, k: float):
        if k > 0:
            m = [1 - k, 0, 0, 0, 0, 0, 1 - k, 0, 0, 0, 0, 0, 1 - k, 0, 0, 0, 0, 0, 1, 0]
            self._far = skia.Paint(ColorFilter=skia.ColorFilters.Matrix(m))


def _bake(data: bytes, palette: dict, style: dict, name: str):
    try:
        from animation.cartoon import inkpaint, svg_import      # C4, when it lands
    except ImportError:
        art = _FlatArt(data, name)
        art.set_far_tint(float(style.get("far_tint", 0.0)))
        return art
    return inkpaint.bake(svg_import.parse_svg(data, palette, name), palette, style)


@dataclass
class CharacterPackage:
    root: Path
    manifest: dict
    _arts: dict = field(default_factory=dict, repr=False)

    @property
    def id(self) -> str:
        return self.manifest["id"]

    def entry(self, view: str, kind: str, name: str) -> dict:
        m = self.manifest
        if kind == "part":
            return m["views"][view]["parts"][name]
        if kind == "hand":
            return m["hands"][name][view]
        if kind == "pupil":
            return m["face"][view]["pupils"]["art"]
        key = {"eyes": "eyes", "brows": "brows", "mouth": "mouths"}[kind]
        return m["face"][view][key][name]

    def art(self, view: str, kind: str, name: str):
        """PartArt for one item; drawn in its own coordinates (pivot not applied)."""
        e = self.entry(view, kind, name)
        rel = e["file"]
        if rel not in self._arts:
            self._arts[rel] = _bake((self.root / rel).read_bytes(), self.manifest["palette"],
                                    self.manifest.get("style", {}), rel)
        return self._arts[rel]

    def has(self, view: str, kind: str, name: str) -> bool:
        try:
            self.entry(view, kind, name)
            return True
        except KeyError:
            return False


_CACHE: dict = {}


def load_character(path) -> CharacterPackage:
    root = Path(path).resolve()
    mf = root / "character.json"
    key = (str(root), mf.stat().st_mtime_ns if mf.exists() else 0)
    if key not in _CACHE:
        probs = validate(root)
        if probs:
            raise CartoonAssetError(root, probs)
        _CACHE[key] = CharacterPackage(root, json.loads(mf.read_text()))
    return _CACHE[key]
