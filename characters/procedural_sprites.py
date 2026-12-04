"""CPU procedural anime character sprites.

This is the honest CPU fallback used when no ComfyUI/GPU backend is
available. Characters are drawn from their locked profile palette with
bold outlines and cel shading, so identity (hair, eyes, skin, outfit
colours) is identical in every scene and episode. It does not claim to
be SDXL output; assets are labelled source="procedural_cpu".
"""
from __future__ import annotations

from PIL import Image, ImageDraw

W, H = 512, 768
SS = 2  # supersample factor
OUTLINE = (30, 25, 35, 255)
EXPRESSIONS = ["neutral", "happy", "surprised", "determined", "curious", "warm", "blink", "talk"]
POSES = ["idle", "walk_a", "walk_b", "run", "point", "wave", "talk"]


def _c(rgb, a=255):
    return (int(rgb[0]), int(rgb[1]), int(rgb[2]), a)


def _shade(rgb, f):
    return tuple(max(0, min(255, int(v * f))) for v in rgb)


def draw_character(profile: dict, expression: str = "neutral", pose: str = "idle",
                   view: str = "front", palette_override: dict | None = None) -> Image.Image:
    pal = dict(profile["palette"])
    if palette_override:
        pal.update(palette_override)
    hair, eyes, skin = pal["hair"], pal["eyes"], pal["skin"]
    prim, sec, accent = pal["outfit_primary"], pal["outfit_secondary"], pal["accent"]
    style = (profile["appearance"].get("hair_style") or "spiky").lower()
    clothing = (profile["appearance"].get("clothing") or "").lower()

    img = Image.new("RGBA", (W * SS, H * SS), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    def P(x, y):
        return (x * SS, y * SS)

    def box(x0, y0, x1, y1):
        return [x0 * SS, y0 * SS, x1 * SS, y1 * SS]

    def line(pts, fill, width):
        d.line([P(x, y) for x, y in pts], fill=fill, width=width * SS, joint="curve")

    def poly(pts, fill, outline=OUTLINE, width=5):
        d.polygon([P(x, y) for x, y in pts], fill=fill)
        if outline:
            d.line([P(x, y) for x, y in pts] + [P(*pts[0])], fill=outline, width=width * SS, joint="curve")

    def ell(b, fill, outline=OUTLINE, width=5):
        d.ellipse(box(*b), fill=fill, outline=outline, width=width * SS)

    cx = W // 2
    bob = {"walk_a": -6, "walk_b": 2, "run": -8}.get(pose, 0)
    hip_y = 470 + bob
    shoulder_y = 300 + bob

    # --- legs (pose dependent) ---
    leg_dx = {"walk_a": (40, -36), "walk_b": (-36, 40), "run": (58, -52)}.get(pose, (30, -30))
    for i, dx in enumerate(leg_dx):
        knee = (cx + dx * 0.6, hip_y + 90)
        foot = (cx + dx, hip_y + 205)
        line([(cx + (20 if i == 0 else -20), hip_y), knee, foot], _c(_shade(prim, 0.55)), 20)
        ell([foot[0] - 20, foot[1] - 8, foot[0] + 26, foot[1] + 14], _c(accent))

    # --- torso / outfit ---
    poly([(cx - 78, shoulder_y), (cx + 78, shoulder_y), (cx + 62, hip_y + 12),
          (cx - 62, hip_y + 12)], _c(prim))
    poly([(cx - 78, shoulder_y), (cx, shoulder_y), (cx, hip_y + 12),
          (cx - 62, hip_y + 12)], _c(_shade(prim, 0.9)), outline=None)
    poly([(cx - 30, shoulder_y), (cx + 30, shoulder_y), (cx, shoulder_y + 52)], _c(sec))
    if "skirt" in clothing:
        poly([(cx - 66, hip_y - 6), (cx + 66, hip_y - 6), (cx + 92, hip_y + 58),
              (cx - 92, hip_y + 58)], _c(accent))
    if "scarf" in clothing:
        poly([(cx - 44, shoulder_y - 6), (cx + 44, shoulder_y - 6),
              (cx + 30, shoulder_y + 26), (cx - 30, shoulder_y + 26)], _c(accent))
        poly([(cx + 18, shoulder_y + 20), (cx + 44, shoulder_y + 20),
              (cx + 52, shoulder_y + 86), (cx + 24, shoulder_y + 86)], _c(_shade(accent, 0.85)))

    # --- arms (pose dependent) ---
    arm_defs = {
        "idle": [((cx - 74, shoulder_y + 14), (cx - 108, shoulder_y + 92), (cx - 100, shoulder_y + 158)),
                 ((cx + 74, shoulder_y + 14), (cx + 108, shoulder_y + 92), (cx + 100, shoulder_y + 158))],
        "walk_a": [((cx - 74, shoulder_y + 14), (cx - 112, shoulder_y + 84), (cx - 92, shoulder_y + 142)),
                   ((cx + 74, shoulder_y + 14), (cx + 104, shoulder_y + 88), (cx + 122, shoulder_y + 146))],
        "walk_b": [((cx - 74, shoulder_y + 14), (cx - 104, shoulder_y + 88), (cx - 122, shoulder_y + 146)),
                   ((cx + 74, shoulder_y + 14), (cx + 112, shoulder_y + 84), (cx + 92, shoulder_y + 142))],
        "run": [((cx - 74, shoulder_y + 14), (cx - 118, shoulder_y + 66), (cx - 96, shoulder_y + 108)),
                ((cx + 74, shoulder_y + 14), (cx + 116, shoulder_y + 70), (cx + 96, shoulder_y + 110))],
        "point": [((cx - 74, shoulder_y + 14), (cx - 108, shoulder_y + 92), (cx - 100, shoulder_y + 158)),
                  ((cx + 74, shoulder_y + 14), (cx + 140, shoulder_y + 6), (cx + 196, shoulder_y - 4))],
        "wave": [((cx - 74, shoulder_y + 14), (cx - 108, shoulder_y + 92), (cx - 100, shoulder_y + 158)),
                 ((cx + 74, shoulder_y + 14), (cx + 124, shoulder_y - 52), (cx + 140, shoulder_y - 122))],
        "talk": [((cx - 74, shoulder_y + 14), (cx - 116, shoulder_y + 76), (cx - 84, shoulder_y + 118)),
                 ((cx + 74, shoulder_y + 14), (cx + 116, shoulder_y + 76), (cx + 84, shoulder_y + 118))],
    }
    for sh, el, ha in arm_defs.get(pose, arm_defs["idle"]):
        line([sh, el], _c(prim), 30)
        line([el, ha], _c(skin), 22)
        ell([ha[0] - 13, ha[1] - 13, ha[0] + 13, ha[1] + 13], _c(skin))

    # --- head ---
    head_cy = 196 + bob
    if view == "back":
        ell([cx - 92, head_cy - 96, cx + 92, head_cy + 104], _c(hair))
        poly([(cx - 92, head_cy + 20), (cx + 92, head_cy + 20), (cx + 70, head_cy + 150),
              (cx - 70, head_cy + 150)], _c(_shade(hair, 0.85)))
    else:
        face = [(cx - 84, head_cy - 62), (cx + 84, head_cy - 62), (cx + 78, head_cy + 44),
                (cx + 34, head_cy + 92), (cx, head_cy + 104), (cx - 34, head_cy + 92),
                (cx - 78, head_cy + 44)]
        poly(face, _c(skin))
        # hair: spiky top
        spikes = [(cx - 96, head_cy - 40), (cx - 88, head_cy - 118), (cx - 52, head_cy - 84),
                  (cx - 38, head_cy - 140), (cx - 8, head_cy - 92), (cx + 14, head_cy - 146),
                  (cx + 34, head_cy - 90), (cx + 62, head_cy - 132), (cx + 74, head_cy - 82),
                  (cx + 98, head_cy - 108), (cx + 94, head_cy - 34), (cx + 60, head_cy - 62),
                  (cx + 28, head_cy - 38), (cx - 6, head_cy - 64), (cx - 38, head_cy - 40),
                  (cx - 66, head_cy - 62)]
        poly(spikes, _c(hair))
        line([(cx - 40, head_cy - 96), (cx - 10, head_cy - 112), (cx + 22, head_cy - 100)],
             _c(_shade(hair, 1.35)), 7)
        if "twin" in style or "long" in style:
            for sgn in (-1, 1):
                poly([(cx + sgn * 84, head_cy - 60), (cx + sgn * 122, head_cy - 20),
                      (cx + sgn * 112, head_cy + 190), (cx + sgn * 78, head_cy + 210),
                      (cx + sgn * 70, head_cy + 40)], _c(_shade(hair, 0.92)))
        if "ponytail" in style:
            poly([(cx + 70, head_cy - 96), (cx + 128, head_cy - 40), (cx + 118, head_cy + 170),
                  (cx + 82, head_cy + 150), (cx + 66, head_cy - 20)], _c(_shade(hair, 0.92)))
        if "bun" in style:
            ell([cx - 26, head_cy - 168, cx + 26, head_cy - 116], _c(hair))

        eye_y = head_cy + 6
        eye_dx = 40 if view == "front" else 26
        eyes_to_draw = [cx - eye_dx, cx + eye_dx] if view == "front" else [cx + 18]
        for ex in eyes_to_draw:
            if expression in ("blink", "happy"):
                d.arc(box(ex - 22, eye_y - 10, ex + 22, eye_y + 18), start=200, end=340,
                      fill=OUTLINE, width=6 * SS)
            else:
                ell([ex - 20, eye_y - 26, ex + 20, eye_y + 26], (255, 255, 255, 255))
                ell([ex - 13, eye_y - 20, ex + 13, eye_y + 22], _c(eyes), outline=None)
                ell([ex - 13, eye_y - 20, ex + 13, eye_y + 2], _c(_shade(eyes, 0.6)), outline=None)
                ell([ex - 6, eye_y - 8, ex + 6, eye_y + 12], (20, 18, 25, 255), outline=None)
                ell([ex - 9, eye_y - 14, ex - 1, eye_y - 4], (255, 255, 255, 255), outline=None)
                ell([ex + 3, eye_y + 8, ex + 9, eye_y + 14], (255, 255, 255, 220), outline=None)
                d.arc(box(ex - 22, eye_y - 30, ex + 22, eye_y + 16), start=180, end=360,
                      fill=OUTLINE, width=7 * SS)
        brow_dy = {"surprised": -16, "determined": 8}.get(expression, -4)
        for ex in eyes_to_draw:
            if expression == "determined":
                line([(ex - 20, eye_y - 44 + brow_dy), (ex + 18, eye_y - 34 + brow_dy)], OUTLINE, 6)
            else:
                d.arc(box(ex - 20, eye_y - 52 + brow_dy, ex + 20, eye_y - 26 + brow_dy),
                      start=200, end=340, fill=OUTLINE, width=5 * SS)
        line([(cx + (4 if view == "side" else 0), eye_y + 30), (cx - 2, eye_y + 40)], _c(_shade(skin, 0.8)), 4)
        my = head_cy + 62
        if expression == "talk":
            ell([cx - 12, my - 8, cx + 12, my + 16], (120, 45, 55, 255))
        elif expression == "surprised":
            ell([cx - 9, my - 6, cx + 9, my + 12], (120, 45, 55, 255))
        elif expression in ("happy", "warm"):
            d.arc(box(cx - 20, my - 12, cx + 20, my + 14), start=15, end=165, fill=OUTLINE, width=6 * SS)
        elif expression == "determined":
            line([(cx - 14, my + 4), (cx + 14, my + 4)], OUTLINE, 6)
        else:
            d.arc(box(cx - 14, my - 8, cx + 14, my + 10), start=20, end=160, fill=OUTLINE, width=5 * SS)
        for bx in (cx - 62, cx + 62):
            ell([bx - 16, head_cy + 34, bx + 16, head_cy + 52], (245, 160, 160, 110), outline=None)
    return img.resize((W, H), Image.LANCZOS)


def make_reference_sheet(profile: dict, sprites: dict) -> Image.Image:
    """sprites: name -> PIL image. Compose a labelled reference sheet."""
    sheet = Image.new("RGBA", (1400, 1000), (250, 248, 245, 255))
    d = ImageDraw.Draw(sheet)
    d.text((30, 20), f"{profile['name']} - character reference (procedural CPU)", fill=(30, 25, 35, 255))
    order = ["front", "side", "back", "expr_happy", "expr_surprised", "pose_walk_a", "pose_point"]
    x, y = 30, 70
    for name in order:
        if name not in sprites:
            continue
        thumb = sprites[name].resize((300, 450), Image.LANCZOS)
        sheet.alpha_composite(thumb, (x, y))
        d.text((x + 6, y + 456), name, fill=(30, 25, 35, 255))
        x += 320
        if x > 1100:
            x, y = 30, y + 500
    return sheet
