# Ink and paint (C4)

How cartoon characters get their drawn-and-painted look. The code is
`animation/cartoon/svg_import.py` and `animation/cartoon/inkpaint.py`; the
contract is SHARED_INTERFACES §14.2. Agent 1's SVG files are never changed:
everything here happens when the art is loaded.

## Pipeline

```
part.svg ──parse_svg──▶ SvgArt (skia paths + role + palette key, document order)
         ──bake──────▶ PartArt: 3 boil drawings as skia.Pictures (+ far set, lazily)
         ──draw──────▶ canvas.drawPicture(drawing (frame // 2) % 3)
```

`animation/cartoon/assets.py` (C2) bakes each file the first time the rig asks
for it, so a render only bakes what it shows. The puppet (C2) already places,
layers and mirrors parts; ink and paint draws each part in its own coordinates.

## Ink

| Feature | How |
|---|---|
| Consistent outline | every `ink` line uses the package `style.line_width` (7) |
| Variable weight | heavier on the side facing away from the key light (top left), lighter on the lit side (±30 %) |
| Taper | open ends thin to `1 - style.taper` (0.45 of the width) over up to 4 line widths; long straight runs thin by up to 17 % |
| Round joins and caps | round discs at corners and ends |
| Smooth curves | each side of a line is a Bézier curve through offset points every 6 units |
| Hand-drawn feel | 3 boil drawings, each held 2 frames: a slow wobble of the centre line (≤ `style.boil` × 0.5 units) and ±4 % width |
| Stable in motion | drawings are baked in the part's own coordinates and move rigidly with it; only the boil changes, every 2 frames |
| Inner lines | `detail` lines taper at both ends, never boil |

## Paint

| Role | Treatment |
|---|---|
| `fill` | flat palette colour; fills larger than 60 units get a soft white glow from the lit edge that fades to nothing 60 % of the way across |
| `shade` | flat cel shadow. It is part of the same SVG, so it stays attached to its body part |
| `highlight` | fades to 55 % from its lit end to its far end |
| far side | `draw(far=True)`: colours darkened by `style.far_tint`, ink 0.85x as thick, for depth separation |

Paint order is SVG document order (later elements cover earlier ones); roles
only pick the treatment.

## Compositing

The puppet does the layering: parts in z order, the hands, then the face on the
head. Body, head, hair, clothing and face layers are all separate SVGs, and
each one is ink-and-painted on its own. Every part is drawn with anti-aliasing
and fully transparent outside its shapes, so it composites over any background
(see `composite.png` from the preview). Opacity in the SVG (`opacity`,
`fill-opacity`) is kept.

## Performance

Measured by `scripts/cartoon/ink_preview.py` (`output/cartoon/ink/perf.json`).
The scene is Max walking in the front and side views, about 1000 px tall at
1080x1920, on one core:

| | plain SVG drawing (before) | ink and paint |
|---|---|---|
| draw, 1080x1920 | 9.9 ms/frame | 17.4 ms/frame |
| draw, 540x960 | 5.9 ms/frame | 9.4 ms/frame |
| bake, whole package (159 files), first run | — | 1.9 s |
| bake, from the disk cache | — | 0.09 s |

- **Baked once, replayed as vectors.** Every drawing is a `skia.Picture`, so
  a frame is one `drawPicture` per part, at any scale and angle, on the CPU.
  No GPU is needed.
- **Disk cache.** Baked Pictures are saved to `.cache/cartoon_ink/`, keyed by
  a hash of the SVG bytes, the palette, the style and `INK_VERSION`. Render
  shards and retries load them instead of baking again. Set
  `CARTOON_INK_CACHE=0` to turn it off, or point the variable at another
  folder. Writes are atomic, so parallel shards are safe.
- **What it costs.** The ink takes about the same time as skia's own stroke
  (Bézier sides keep the edge count low). The glow on large fills takes
  about 5 ms.
- **Image cache (off).** `CARTOON_RASTER=1` draws parts from images cached
  per scale step. On skia's CPU backend, rotated image draws are slower than
  replaying the vectors (21.9 ms against 16.6 ms here), so this stays off.
- **The 6 ms target is not met.** The C4 prompt's budget was 35 parts in 6 ms
  at 1080x1920. Skia's plain SVG drawing of the same character already takes
  about 9 ms. `tests/test_cartoon_inkpaint.py` holds ink and paint to at most
  2.5 times the flat cost on the same machine. For C6: shards run frames in
  parallel, so a 60 s Short at 30 fps adds about 15 s of character drawing per
  character in total.

## Preview

```bash
python scripts/cartoon/ink_preview.py
```

Writes to `output/cartoon/ink/`:

- `before_after.png`, `closeups.png`, `boil.png` and `composite.png`;
- `ink_walk.mp4` (4 s);
- `perf.json`.
