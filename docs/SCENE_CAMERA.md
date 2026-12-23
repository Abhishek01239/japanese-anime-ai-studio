# Scene and camera

How a frame is composed (Agent 3). The contract is in
`SHARED_INTERFACES.md` §6–§9; this page explains how the parts work together.

## Frame pipeline

`Short.frame(canvas, t)` calls `Short.build_graph(t)`, which returns a
`SceneGraph` and a `View` (camera centre, zoom, shake), then renders it.

| Layer | Nodes | Space |
|---|---|---|
| 0 BACKGROUND | `set` (painted room, cached image) | world |
| 1 BG_DECOR | `decor:clock`, `decor:tv`, `decor:motes`, `decor:clouds` | world |
| 2 FURNITURE | `prop:<id>` (z from `PropSpec.z`; things on things draw above), `behind` VFX (dust) | world |
| 3–5 REAR / MAIN / FRONT | `char:<name>` by depth, each followed by `held:<prop>` | world |
| 6 VFX | `vfx:<kind>` (front), screen effects (speed lines, flash, boom) | world / screen |
| 7 CAPTIONS | `caption`, `bubble:<who>` | screen |
| 8 OVERLAY | `vignette` | screen |

Nodes sort by (layer, z, insertion order), so the order is the same in every
worker. `Short.draw_order(t)` lists it for tests.

## Spatial layout

- The choreographer turns floor furniture into `Stage.obstacles`.
- Standing spots come from `Stage.free_spot(..., avoid_furniture=True)`.
- A character who walked up to the table to reach or grab steps back out
  before their next static beat longer than 0.9 s.
- `spatial.audit(short)` measures spacing, ground offset, furniture overlap,
  face cuts and body cuts in wide shots. All three templates and the example
  report no problems (measured at 10 fps; see the test).

## Props

- Each kind has a `PropSpec`: size, grip point, holdable, consumable, surface,
  z, held angle and verbs.
- `PropWorld.interact(verb, …)` turns a verb into events: grab/lift → attach,
  move → place with a slide, release/drop → detach with a flight, consume.
- A grabbed prop settles from where it rests into the fist (0.15 s, 0.3 s for
  lift), then follows `Short.hand` every frame, drawn so its grip point sits on
  the wrist.
- Food eaten to its last bite and never put down is consumed by that bite.

## Camera

- Every shot kind gives a framing (`CameraPath._target`).
- `_protect` then shifts it so the focus face (every face in wide shots) keeps
  a 3 % margin.
- Transitions:
  - smooth transitions ease_in_out_cubic over 0.42–1.0 s, scaled with the
    on-screen distance;
  - punch and whip take 0.18 s;
  - cuts are instant.
- `CameraKey`s override the shot framing for the time they cover, blending in
  and out over 0.4 s.
- Shakes come from punch shots, impact sounds and falls, plus a small
  handheld drift on punch, reaction and close shots.

## Example scene

```bash
python scripts/scene_example.py --out output/scene_example
```

This renders `shorts/examples/pizza_table_scene.json` (23 s, two stickmen,
table, box, slice). The scene shows:

- opening the box;
- reaching for the slice, then grabbing and holding it;
- chewing with crumbs;
- a punch zoom on Zoe's anger (impact, anger veins, symbols);
- a reaction zoom on Max's shock (sweat, question mark);
- stars at the end;
- an explicit keyframed push-in.

The script writes the video, a contact sheet and `scene_report.json` (layout
audit, camera keyframes, slice phases, draw order).

## Known limits

- Characters stand at tables; there is no sit pose yet (A11, Agent 1).
- The layout audit samples at 10 fps; a cut shorter than 0.1 s could slip
  through.
- Decor is placed by fixed fractions per room, not measured against painted
  furniture.
