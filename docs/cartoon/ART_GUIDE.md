# Cartoon art guide (C1)

How the character packages in `assets/cartoon/` are made, so new characters
match Max. The contract itself is `docs/CHARACTER_ASSET_SCHEMA.md`.

## Pipeline

- Art is **generated, not hand-edited**: `scripts/cartoon/art/<id>.py` writes
  the whole package. Edit the script and run it again:
  `python scripts/cartoon/art/max.py`.
- `scripts/cartoon/art/shapes.py` is the toolkit: ellipses, Catmull-Rom
  `smooth` outlines, `capsule` limbs, path booleans (`union`, `inter`, `diff`
  via skia), and `Art.region(...)`, which turns one shape into its fill, cel
  shadow, highlight and ink.
- Preview: `python scripts/cartoon/art/preview_sheet.py assets/cartoon/max`
  writes `output/cartoon/max/sheet.png` (the turnaround and poses assembled on
  the real rig, plus hand and face grids) and `parts.png` (every part with its
  pivot).
- Tests: `tests/test_cartoon_art.py` checks schema, SVG subset, palette-only
  colours, pivots and that the generator output is reproducible.

## Look

- Light from the top left. One cel shadow per region (shape minus itself moved
  toward the light), one soft highlight, no gradients.
- Ink `#2b2233`, 7 units on silhouettes, 4–5 on inner shapes, 3 on creases.
- Every shading layer is trimmed to what stays visible under later regions, so
  a part looks the same whatever order a renderer paints its roles.
- Joints hide under fabric or overlap: the shorts pass below the knee, the
  sleeve covers the shoulder, and the forearm and shin have no ink on their top
  cap so the elbow and knee read as one limb.
- Cartoon proportions: head radius 132 against a 913-unit figure (about 3.5
  heads), short limbs, hands drawn 1.2× life size.

## Conventions used for Max

- Every file has its pivot at (0, 0); `pivot` in `character.json` is `[0, 0]`.
- Turned views face right; r_* limbs are the far side and sit behind the torso.
- Hands are right hands; the left is the mirror. Three-quarter and side hands
  are the front art narrowed (0.84 and 0.62).
- Face items are centred on their anchor; mouths fit the 140×100 box.
