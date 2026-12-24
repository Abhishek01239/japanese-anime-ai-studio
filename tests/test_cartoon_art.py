"""C1: the Max character package follows the cartoon-character/1 contract."""
from __future__ import annotations

import json
import re
from pathlib import Path

import jsonschema
import pytest

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "assets" / "cartoon" / "max"
SCHEMA = json.loads((ROOT / "schemas" / "character.schema.json").read_text())
M = json.loads((PKG / "character.json").read_text())

ALLOWED_TAGS = {"svg", "g", "path", "circle", "ellipse", "rect", "polygon", "polyline", "line"}
ROLES = {"fill", "shade", "highlight", "ink", "detail"}


def _arts():
    """Every (file, pivot) the manifest names."""
    for v in M["views"].values():
        for p in v["parts"].values():
            yield p["file"], p["pivot"]
    for f in M["face"].values():
        for key in ("eyes", "brows", "mouths"):
            for a in f[key].values():
                yield a["file"], a["pivot"]
        yield f["pupils"]["art"]["file"], f["pupils"]["art"]["pivot"]
    for shape in M["hands"].values():
        for a in shape.values():
            yield a["file"], a["pivot"]


FILES = sorted({f for f, _ in _arts()})


def test_manifest_validates():
    jsonschema.validate(M, SCHEMA)


def test_all_svgs_listed_and_present():
    on_disk = sorted(str(p.relative_to(PKG)) for p in PKG.rglob("*.svg"))
    assert on_disk == FILES
    total = sum((PKG / f).stat().st_size for f in FILES)
    assert total <= 4 * 1024 * 1024


@pytest.mark.parametrize("rel", FILES)
def test_svg_subset(rel):
    text = (PKG / rel).read_text()
    assert len(text.encode()) <= 64 * 1024
    assert re.search(r'viewBox="[-\d. ]+"', text)
    tags = set(re.findall(r"<([a-zA-Z]+)[\s>/]", text))
    assert tags <= ALLOWED_TAGS, tags - ALLOWED_TAGS
    for bad in ("<style", "style=", "Gradient", "<text", "url(", "<image"):
        assert bad not in text
    palette = set(M["palette"].values())
    for col in re.findall(r'(?:fill|stroke)="([^"]+)"', text):
        assert col == "none" or col in palette, col
    for cls in re.findall(r'class="([^"]+)"', text):
        assert cls in ROLES
    for d in re.findall(r' d="([^"]+)"', text):
        assert not re.search(r"[Aa]", d), "arc commands are not in the subset"


@pytest.mark.parametrize("rel,pivot", sorted({(f, tuple(p)) for f, p in _arts()}))
def test_pivot_inside_viewbox(rel, pivot):
    x, y, w, h = map(float, re.search(r'viewBox="([^"]+)"', (PKG / rel).read_text()).group(1).split())
    assert x <= pivot[0] <= x + w and y <= pivot[1] <= y + h


def test_generator_is_deterministic(tmp_path, monkeypatch):
    import sys
    sys.path.insert(0, str(ROOT / "scripts" / "cartoon" / "art"))
    import max as gen
    monkeypatch.setattr(gen, "OUT", tmp_path / "max")
    gen.build()
    assert json.loads((tmp_path / "max" / "character.json").read_text()) == M
    for rel in FILES[::9]:
        assert (tmp_path / "max" / rel).read_text() == (PKG / rel).read_text()
