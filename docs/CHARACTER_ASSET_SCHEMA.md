# Character asset schema (`cartoon-character/1`)

The one format every cartoon agent reads and writes. Machine form:
[`schemas/character.schema.json`](../schemas/character.schema.json). Names
(views, bones, parts, hands, eyes, brows, mouths) come from
[`animation/cartoon/interfaces.py`](../animation/cartoon/interfaces.py);
`tests/test_cartoon_interfaces.py` keeps the three in step. Owner: the
orchestrator. A change is a contract change (SHARED_INTERFACES §14 version bump
plus a board row).

## 1. Package layout

One folder per character, under `assets/cartoon/`. That is a separate root from
`assets/characters/`, which the old anime pipeline reads for reference PNGs.

```
assets/cartoon/<id>/
  character.json              the manifest (this document)
  LICENSE.md                  who made the art and under which licence
  views/<view>/<part>.svg     body parts, clothing and hair, one file per part
  face/<view>/eyes_<state>.svg
  face/<view>/pupil.svg
  face/<view>/brows_<state>.svg
  face/<view>/mouth_<shape>.svg
  hands/<view>/<shape>.svg
```

- `<view>` is one of `front`, `three_quarter` or `side`.
- Paths in `character.json` are relative to the package folder. They use only
  lowercase letters, digits, `_` and `/`, and end in `.svg`.
- Generated review images (turnaround sheet, expression sheet, viseme sheet)
  go to `output/cartoon/<id>/`. They are never committed into the package.
- If the art is produced by a script, the script lives at
  `scripts/cartoon/art/<id>.py` and the SVG files it writes are committed. The
  SVG files are the source of truth for the renderer.

## 2. Units and coordinates

- **1 SVG user unit = 1 rig unit.** Every file needs a `viewBox`. `width` and
  `height` are ignored.
- The rig's standing height is about 930 units: a `head_r` of 118 gives a
  236-unit head. Draw at that scale.
- Axes follow SVG and the rig: x to the right, y down.
- **Angles use the rig's convention** (`rig.vec`): 0 = down, +90 = screen
  right, 180 = up. The angle of a direction (dx, dy) is `atan2(dx, dy)`.
- **Pivot and aim.** `interfaces.BONES` gives each bone a pivot joint and an aim
  (two joints). The part's `pivot` (in its own file's coordinates) sits on the
  pivot joint, and the part turns to the aim direction:

  | Bone | Pivot on | Aims along |
  |---|---|---|
  | `torso`, `pelvis` | pelvis | pelvis → neck base |
  | `neck` | neck base | neck base → head |
  | `head` | head centre | neck base → head |
  | `l_upper_arm` | shoulder | shoulder → elbow |
  | `l_forearm` | elbow | elbow → wrist |
  | `l_hand` | wrist | elbow → wrist |
  | `l_thigh` | hip | hip → knee |
  | `l_shin` | knee | knee → ankle |
  | `l_foot` | ankle | stays level |

- **`rest_angle`** is the direction the bone points in the art. The defaults
  are in `interfaces.REST_ANGLE`: 0 (hanging down) for limbs and hands, 180
  (pointing up) for pelvis, torso, neck and head. Draw limbs hanging and the
  body upright, and you never need to set it. The part is rotated by
  `angle - rest_angle`. Skia rotates the other way, so the renderer calls
  `canvas.rotate(-(angle - rest_angle))`.
- `stretch: true` lets the renderer scale the part along its bone. Only smear
  frames use it. Bone lengths are constant, so normal art never needs it.
- **Proportions.** The `proportions` block overrides `rig.Character` fields
  (`thigh`, `shin`, `torso`, `neck`, `head_r`, `upper_arm`, `forearm`,
  `shoulder_w`, `hip_w`). Art must match these lengths: a thigh drawn 205 units
  long for `thigh: 205`.

## 3. Views and facing

- **Three views.** Each view is a complete set of parts, chosen from
  `|Pose.turn|`:

  | `abs(turn)` | View |
  |---|---|
  | below 0.22 | `front` |
  | 0.22 to 0.62 | `three_quarter` |
  | 0.62 and above | `side` |

  There is a ±0.04 dead band at each boundary, so a figure sitting on a
  boundary doesn't flicker between views (`VIEW_EDGES`, `VIEW_HYSTERESIS`).
- **Facing.** `three_quarter` and `side` art is drawn **facing screen right**.
  Facing right, the rig's `r_*` limbs are the far side (behind the body).
  A figure facing left uses the same art mirrored about x = 0. The renderer
  swaps the `l_*` and `r_*` art at the same time, so the near limbs stay in
  front.
- **Front art.** `front` art faces the viewer. `l_*` is screen left.
- **`z`** orders parts inside a view: -100 is the back, 100 the front. Suggested
  values:

  | Part | z |
  |---|---|
  | far arm | -60 |
  | `hair_back` | -40 |
  | far leg | -30 |
  | near leg | -20 |
  | pelvis | -10 |
  | torso | 0 |
  | clothing | 5 to 20 |
  | neck | 25 |
  | head | 30 |
  | face | head z + 1 (fixed) |
  | `hair_front` | 40 |
  | near arm | 60 |

  `hand_z` sets each hand's z (default: the z of its forearm, plus 1).

## 4. `character.json`

```json
{
  "schema": "cartoon-character/1",
  "id": "max",
  "name": "Max",
  "version": "0.1.0",
  "license": "original-repo",
  "authors": ["japanese-anime-ai-studio contributors"],
  "proportions": {"head_r": 118, "torso": 290, "thigh": 205, "shin": 195},
  "palette": {"outline": "#261e28", "skin": "#f8d6be", "skin_shadow": "#e3b49a",
              "cap": "#2f6fd6", "cap_shadow": "#2356ad"},
  "style": {"line_width": 7, "taper": 0.6, "boil": 0.8, "far_tint": 0.18},
  "views": {
    "front": {"parts": {
      "torso": {"file": "views/front/torso.svg", "pivot": [60, 300], "bone": "torso",
                "z": 0},
      "l_upper_arm": {"file": "views/front/l_upper_arm.svg", "pivot": [20, 18],
                      "bone": "l_upper_arm", "z": 60}
    }},
    "three_quarter": {"parts": {}},
    "side": {"parts": {}}
  },
  "face": {"front": {"eyes_at": [0, -10], "brows_at": [0, -58], "mouth_at": [0, 52],
                     "eyes": {"open": {"file": "face/front/eyes_open.svg", "pivot": [80, 30]}},
                     "pupils": {"art": {"file": "face/front/pupil.svg", "pivot": [8, 8]},
                                "at": [[-38, 0], [38, 0]], "range": [10, 7]},
                     "brows": {}, "mouths": {}}},
  "hands": {"open": {"front": {"file": "hands/front/open.svg", "pivot": [20, 6],
                               "grip": [22, 40]}}},
  "secondary": [{"name": "hair", "parts": ["hair_back"], "stiffness": 0.55,
                 "damping": 0.4, "gravity": 900, "max_angle": 18}],
  "smear": {"enabled": true, "max_stretch": 1.7, "min_speed": 2600}
}
```

(Abridged. The real file lists every required item in every view.)

**Required items:**

- **Parts, in every view:** `head`, `torso`, both upper arms, forearms, thighs,
  shins and feet.
- **Optional parts:** `pelvis`, `neck`, `ears`, and any `hair_*`, `clothing_*`
  or `accessory_*`.
- **Hands, every shape in every view:** `open`, `relaxed`, `fist`, `point`,
  `grip`, `thumbs_up`, `wave`.
  - Art is drawn for the **right** hand. The left hand is mirrored.
  - `grip` is where a held prop's grip point attaches.
  - `rest_angle` is the direction the fingers point (default 0, hanging down).
- **Face, in every view.** The `*_at` points are relative to the head pivot,
  and each face item's `pivot` goes on its `*_at` point.
  - **Eyes:** `open`, `half`, `closed`, `happy`, `angry`, `sad`, `surprised`.
    One file holds both eyes. Pupils are separate: one or two `at` points, and
    they move by up to `range` × `Pose.eye_x` / `eye_y`. Pupils are drawn only
    for `open`, `half` and `surprised` eyes.
  - **Brows:** `neutral`, `raised`, `angry`, `sad`, `worried`.
  - **Speech mouths:** `rest`, `MBP`, `AI`, `E`, `O`, `U`, `FV`, `L`, `WQ`,
    `etc`.
  - **Expression mouths:** `smile`, `grin`, `frown`, `open_smile`, `shout`,
    `smirk`, `wavy`.
- **Secondary motion** (optional, at most 8 chains). Each chain is a list of
  `hair_*`, `clothing_*`, `accessory_*` or `ears` parts that swing around their
  own pivots, root first. It has `stiffness` and `damping` (0..1), `gravity`
  (units/s²) and `max_angle` (degrees).
- **Smear** (optional): `max_stretch` (1 to 2.5) is how far a limb may stretch
  along its motion, and smears start at `min_speed` (rig units/s).

## 5. SVG subset (v1)

The renderer imports SVG itself, so it can taper lines and bake line-boil
variants. Only this subset is accepted. The loader rejects anything else with a
message naming the file and the element.

- **Elements:** `svg`, `g`, `path`, `circle`, `ellipse`, `rect`, `polygon`,
  `polyline`, `line`.
- **Path commands:** `M L H V C S Q T Z`, absolute or relative. **No arcs
  (`A`).** Convert arcs to curves.
- **Attributes:** `viewBox`, `d`, `points`, `cx cy r rx ry x y width height x1 y1
  x2 y2`, `fill`, `stroke`, `stroke-width`, `stroke-linecap`,
  `stroke-linejoin`, `opacity`, `fill-opacity`, `transform` (`translate`,
  `rotate`, `scale` or `matrix`), `id`, `class`.
- **Paint:** `none`, or a hex colour that is a value in `palette`, written
  exactly as `#rrggbb` in lowercase. A colour variant of a character is a
  second palette, never edited SVG.
- **Paint order:** SVG document order. Later elements cover earlier ones. The
  role below only chooses how an element is treated, never when it is drawn.
- **Roles, set with `class`:**

  | Class | Use |
  |---|---|
  | `fill` | flat colour |
  | `shade` | cel shadow shape |
  | `highlight` | light shape |
  | `ink` | outline, stroked. The renderer tapers it and may boil it. |
  | `detail` | inner lines: folds, nails, seams |

  An element without a class counts as `fill`.
- **Not allowed:** text, images, gradients, filters, masks, clipPath, `<use>`,
  CSS (`style` attributes and `<style>` blocks), scripts, external
  references, and anything animated.
- **Size:** at most 64 KB per file and 4 MB per package.

## 6. Art rules

- **Original designs only.** No characters, logos or styles copied from an
  existing show, game or brand. The licence and authors go in `LICENSE.md` and
  `character.json`.
- **Joint overlap.** Every limb segment is drawn with a round overlap cap
  around its pivot: a circle of at least the limb's half-width. Bent joints
  must never open a gap.
- **Cel shadow.** One shadow shape per part, lit from the top left, using the
  palette's `*_shadow` colours.
- **Outline.** One closed `ink` outline per part, `line_width` wide (default
  7). Inner `detail` lines are about 0.6 × that.
- **Face items** are centred on their pivot, and every mouth shape fits inside
  the same 140 × 100 unit box (front view), so mouths swap without jumping.
- **Side views** show one eye and a profile mouth. The far eye in
  `three_quarter` view is narrower.

## 7. Validation

`animation/cartoon/assets.py` (C2) loads a package and checks all of this:

1. The JSON Schema (`jsonschema`, draft 2020-12).
2. Every referenced file exists and is in the SVG subset, uses only palette
   colours, and stays under the size limits.
3. Every chain's parts exist in all three views.
4. Pivots lie inside their file's `viewBox`.

`python scripts/cartoon/check_character.py assets/cartoon/<id>` (C2) prints
every problem and exits 1 if there is any.
