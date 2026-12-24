"""Preview sheet of a cartoon character package (C1 review tool).

    python scripts/cartoon/art/preview_sheet.py assets/cartoon/max [--out output/cartoon/max]

It writes:
- `sheet.png`: the turnaround (front, three-quarter, side) assembled on the
  real rig skeleton (`rig.Character.solve` with the package proportions), action
  poses, and every hand, eye, brow and mouth asset in all three views;
- `parts.png`: every body part laid out on its own, with its pivot marked.

This tool only previews the art: each SVG is drawn with skia.SVGDOM and placed
with the shared contract (`interfaces.BONES`, `bone_angle`, `REST_ANGLE`). It is
not the production puppet renderer (C2) or the ink-and-paint pass (C4).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import skia

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from animation.cartoon.interfaces import BONES, REST_ANGLE, bone_angle  # noqa: E402
from animation.rig2d.design import Design  # noqa: E402
from animation.rig2d.rig import Character, Pose  # noqa: E402

VIEW_TURN = {"front": 0.0, "three_quarter": 0.45, "side": 0.8}
BG = skia.Color(246, 244, 238)
LABEL = skia.Color(60, 54, 70)


class Pkg:
    def __init__(self, root: Path):
        self.root = root
        self.m = json.loads((root / "character.json").read_text())
        self._dom = {}

    def draw(self, canvas, rel, pivot=(0, 0)):
        if rel not in self._dom:
            text = (self.root / rel).read_bytes()
            vb = [float(v) for v in re.search(rb'viewBox="([^"]+)"', text).group(1).split()]
            dom = skia.SVGDOM.MakeFromStream(skia.MemoryStream(text))
            dom.setContainerSize(skia.Size(vb[2], vb[3]))
            self._dom[rel] = (dom, vb)
        dom, vb = self._dom[rel]
        canvas.save()
        canvas.translate(vb[0] - pivot[0], vb[1] - pivot[1])
        dom.render(canvas)
        canvas.restore()

    def figure(self):
        return Character(Design(name=self.m["name"]), **self.m.get("proportions", {}))


def save_png(surf, path, height=None):
    """skia's N32 pixels are BGRA on little-endian machines: reorder to RGB."""
    from PIL import Image
    a = surf.makeImageSnapshot().toarray()
    if surf.imageInfo().colorType() == skia.kBGRA_8888_ColorType:
        a = a[:, :, [2, 1, 0, 3]]
    Image.fromarray(a[:height, :, :3]).save(path)


def text(canvas, s, x, y, size=26, color=LABEL):
    font = skia.Font(skia.Typeface("DejaVu Sans", skia.FontStyle.Bold()), size)
    canvas.drawString(s, x, y, font, skia.Paint(Color=color, AntiAlias=True))


def assemble(canvas, pkg: Pkg, view: str, pose: Pose, hand=("relaxed", "relaxed"),
             eyes="open", brows="neutral", mouth="smile"):
    """Draw the figure in rig units around the pelvis, facing right for turned views."""
    fig = pkg.figure()
    j = fig.solve(pose)
    v = pkg.m["views"][view]
    items = [(p["z"], "part", name, p) for name, p in v["parts"].items()]
    hz = v.get("hand_z", {})
    for side, shape in zip("lr", hand):
        items.append((hz.get(side, v["parts"][f"{side}_forearm"]["z"] + 1), "hand", side, shape))
    items.append((v["parts"]["head"]["z"] + 0.5, "face", "face", None))
    for z, kind, name, data in sorted(items, key=lambda it: it[0]):
        if kind == "part":
            bone = data["bone"]
            pivot_joint = BONES[bone][0]
            ang = bone_angle(j, bone)
            rest = data.get("rest_angle", REST_ANGLE[bone])
            canvas.save()
            canvas.translate(*j[pivot_joint])
            if ang is not None:
                canvas.rotate(-(ang - rest))
            pkg.draw(canvas, data["file"], data["pivot"])
            canvas.restore()
        elif kind == "hand":
            art = pkg.m["hands"][data][view]
            bone = f"{name}_hand"
            ang = bone_angle(j, bone)
            canvas.save()
            canvas.translate(*j[BONES[bone][0]])
            canvas.rotate(-(ang - art.get("rest_angle", REST_ANGLE[bone])))
            if name == "l" and view == "front":
                canvas.scale(-1, 1)            # left hand = right-hand art mirrored
            pkg.draw(canvas, art["file"], art["pivot"])
            canvas.restore()
        else:
            f = pkg.m["face"][view]
            ang = bone_angle(j, "head")
            canvas.save()
            canvas.translate(*j["head"])
            canvas.rotate(-(ang - REST_ANGLE["head"]))
            for key, state, at in (("eyes", eyes, "eyes_at"), ("brows", brows, "brows_at"),
                                   ("mouths", mouth, "mouth_at")):
                canvas.save()
                canvas.translate(*f[at])
                pkg.draw(canvas, f[key][state]["file"], f[key][state]["pivot"])
                if key == "eyes" and state in ("open", "half", "surprised"):
                    for px, py in f["pupils"]["at"]:
                        canvas.save()
                        canvas.translate(px, py)
                        pkg.draw(canvas, f["pupils"]["art"]["file"], f["pupils"]["art"]["pivot"])
                        canvas.restore()
                canvas.restore()
            canvas.restore()
    return j


def ground(canvas, fig, x0, x1):
    y = fig.thigh + fig.shin + 12
    canvas.drawLine(x0, y, x1, y, skia.Paint(Color=skia.Color(200, 194, 182), StrokeWidth=4))


def sheet(pkg: Pkg, out: Path):
    W = 3600
    sections = []
    fig = pkg.figure()

    poses = [
        ("neutral", Pose(), ("relaxed", "relaxed"), "open", "neutral", "smile"),
        ("wave / talk", Pose(r_arm=150, r_fore=35, l_arm=20, l_fore=40, emotion="happy"),
         ("relaxed", "wave"), "happy", "raised", "open_smile"),
        ("point / angry", Pose(r_arm=88, r_fore=4, l_arm=30, l_fore=70, lean=4),
         ("fist", "point"), "angry", "angry", "shout"),
        ("stride", Pose(l_leg=-24, l_shin=30, r_leg=26, r_shin=4, l_arm=-22, l_fore=30,
                        r_arm=24, r_fore=36), ("fist", "fist"), "surprised", "worried", "O"),
    ]
    H = 1500 + len(poses) * 0 + 3 * 1160 + 2 * 520 + 120
    surf = skia.Surface(W, H)
    c = surf.getCanvas()
    c.clear(BG)
    text(c, f"{pkg.m['name']}: cartoon-character/1 package preview (C1)", 60, 70, 46)
    text(c, "turnaround on the rig skeleton (front | three-quarter | side) and action poses", 60, 115, 28)

    # turnaround + poses: one row per view, columns = poses
    y = 180
    scale = 0.62
    for view in ("front", "three_quarter", "side"):
        text(c, view.replace("_", "-"), 60, y + 40, 34)
        for i, (name, pose, hand, eyes, brows, mouth) in enumerate(poses):
            p = pose.copy(turn=VIEW_TURN[view])
            cx = 420 + i * 820
            c.save()
            c.translate(cx, y + 760)
            c.scale(scale, scale)
            ground(c, fig, -330, 330)
            assemble(c, pkg, view, p, hand, eyes, brows, mouth)
            c.restore()
            if view == "front":
                text(c, name, cx - 80, y + 20, 26)
        y += 1000

    # face grids
    def grid(title, kind, names, cell, sc, y):
        text(c, title, 60, y + 30, 32)
        for r, view in enumerate(("front", "three_quarter", "side")):
            text(c, view.replace("_", "-"), 60, y + 90 + r * cell + cell / 2, 22)
            for i, n in enumerate(names):
                cx, cy = 360 + i * cell, y + 70 + r * cell + cell / 2
                c.drawRect(skia.Rect.MakeXYWH(cx - cell / 2 + 6, cy - cell / 2 + 6, cell - 12, cell - 12),
                           skia.Paint(Color=skia.Color(255, 253, 248)))
                c.save()
                c.translate(cx, cy)
                c.scale(sc, sc)
                if kind == "hands":
                    art = pkg.m["hands"][n][view]
                    c.translate(0, -45)
                    pkg.draw(c, art["file"], art["pivot"])
                    g = art["grip"]
                    c.drawCircle(g[0] - art["pivot"][0], g[1] - art["pivot"][1], 4,
                                 skia.Paint(Color=skia.Color(40, 170, 90), AntiAlias=True))
                else:
                    f = pkg.m["face"][view]
                    art = f[kind][n]
                    pkg.draw(c, art["file"], art["pivot"])
                    if kind == "eyes" and n in ("open", "half", "surprised"):
                        for px, py in f["pupils"]["at"]:
                            c.save()
                            c.translate(px, py)
                            pkg.draw(c, f["pupils"]["art"]["file"], f["pupils"]["art"]["pivot"])
                            c.restore()
                c.restore()
                if r == 0:
                    text(c, n, cx - cell / 2 + 12, y + 64, 20)
        return y + 90 + 3 * cell

    y = grid("hands (right-hand art; green dot = grip point)", "hands",
             list(pkg.m["hands"]), 220, 1.6, y)
    y = grid("eyes (pupils drawn for open / half / surprised)", "eyes",
             list(pkg.m["face"]["front"]["eyes"]), 220, 1.6, y)
    y = grid("brows", "brows", list(pkg.m["face"]["front"]["brows"]), 200, 1.6, y)
    names = list(pkg.m["face"]["front"]["mouths"])
    y = grid("mouths: visemes (rest MBP AI E O U FV L WQ etc) and expressions", "mouths",
             names, 180, 1.3, y)
    save_png(surf, out / "sheet.png", int(y) + 40)


def parts_sheet(pkg: Pkg, out: Path):
    W, cell = 3600, 300
    views = ("front", "three_quarter", "side")
    rows = []
    for v in views:
        seen, items = set(), []
        for name, p in pkg.m["views"][v]["parts"].items():
            if p["file"] not in seen:
                seen.add(p["file"])
                items.append((name, p))
        rows.append((v, items))
    per = 11
    H = 120 + sum((len(it) + per - 1) // per for _, it in rows) * (cell + 40) + len(rows) * 60
    surf = skia.Surface(W, H)
    c = surf.getCanvas()
    c.clear(BG)
    text(c, f"{pkg.m['name']}: body parts (red cross = pivot, the joint it sits on)", 60, 70, 40)
    y = 120
    for v, items in rows:
        text(c, v.replace("_", "-"), 60, y + 30, 30)
        y += 50
        for i, (name, p) in enumerate(items):
            col, row = i % per, i // per
            cx, cy = 200 + col * cell, y + row * (cell + 40) + cell / 2
            c.save()
            c.translate(cx, cy)
            sc = 0.75 if name in ("torso", "head", "hair_back", "hair_front", "accessory_cap") else 1.0
            c.scale(sc, sc)
            if name in ("torso", "pelvis", "neck"):
                c.translate(0, 120 if name == "torso" else 0)
            elif name not in ("head", "hair_back", "hair_front", "accessory_cap") and "foot" not in name:
                c.translate(0, -90)
            pkg.draw(c, p["file"], p["pivot"])
            red = skia.Paint(Color=skia.Color(220, 40, 40), StrokeWidth=3, AntiAlias=True)
            c.drawLine(-10, 0, 10, 0, red)
            c.drawLine(0, -10, 0, 10, red)
            c.restore()
            text(c, p["file"].split("/")[-1], cx - cell / 2 + 20, cy + cell / 2 + 20, 18)
        y += ((len(items) + per - 1) // per) * (cell + 40)
    save_png(surf, out / "parts.png")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("package")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    root = Path(a.package).resolve()
    pkg = Pkg(root)
    out = Path(a.out) if a.out else ROOT / "output" / "cartoon" / pkg.m["id"]
    out.mkdir(parents=True, exist_ok=True)
    sheet(pkg, out)
    parts_sheet(pkg, out)
    print(f"[preview] {out / 'sheet.png'}\n[preview] {out / 'parts.png'}")


if __name__ == "__main__":
    main()
