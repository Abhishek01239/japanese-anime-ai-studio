# Cartoon engine architecture

How the stickman Shorts engine becomes a 2D cutout-puppet cartoon engine
without a second animation engine. Owner: the orchestrator (C0). Contracts:
[SHARED_INTERFACES §14](SHARED_INTERFACES.md#14-cartoon-puppet-engine-c-program),
[CHARACTER_ASSET_SCHEMA](CHARACTER_ASSET_SCHEMA.md). Plan:
[IMPLEMENTATION_ROADMAP](IMPLEMENTATION_ROADMAP.md). Tasks:
[AGENT_TASK_BOARD](AGENT_TASK_BOARD.md) (C-tasks).

## 1. Target

- **Video:** 1080 × 1920, 30 fps, 55–60 s (1,800 frames for 60 s), libx264 and
  AAC at -14 LUFS. All of this is unchanged from today.
- **Characters:** fully illustrated, drawn as cutout puppets, with front,
  three-quarter and side views.
- **Acting:** phoneme-accurate lip-sync, facial expressions and hand gestures.
- **Look:** ink-and-paint finish, secondary motion and smear frames.
- **Cost:** rendered on free GitHub Actions CPU runners, no paid services and
  no GPU.

## 2. What exists and is kept (inspected)

| System | Where | Kept as is | Notes |
|---|---|---|---|
| Story → timeline (five acts, comic timing, exact frames) | `shorts/stories.py`, `skit.py`, `timeline.py`, `story_schema.py` | yes | The cartoon style changes no story field in v1. An optional `characters[].asset` is added in P3. |
| Skeleton, IK/FK, gait, state blending | `animation/rig2d/rig.py` (`Pose`, `Character.solve`), `ik.py`, `gait.py`, `actions.py` (`Performer`), `states.py` | yes | `solve(pose)` returns 15 joints plus angles: the bones the puppets hang on. |
| Character design from a profile | `animation/rig2d/design.py` | yes | Still used by stick figures. Cartoon characters take their design from their package. |
| Camera, scene graph, layers, sets, props, VFX, captions | `shorts/camera.py`, `scene_graph.py`, `layers.py`, `sets.py`, `props.py`, `effects.py`, `captions.py` | yes | Props attach to the cartoon hand's `grip` point through `anchor()`. |
| Frame composition | `shorts/director.py` (`_draw_char` scales the canvas to rig units, then calls `character.draw(canvas, pose)`) | extended | It chooses the figure class by style and passes a `DrawContext`. |
| Voices | `audio/tts_engine.py` (kokoro-onnx 0.6.1, pinned in `requirements/render.lock`) | extended | `Kokoro.create_timed()` returns real per-phoneme timings (checked: "You TRICKED me!" gives `j 0.058–0.083 s`, `u …`). They are written next to each line's WAV. |
| Mouth today | `stage.voice_envelope` (RMS per frame) and `Performer.mouth` (guesses one of a/o/e/m from letters) | kept for stick figures | Cartoon lip-sync uses the phoneme timings, and falls back to the envelope. |
| Audio mix, encode, shards, validation, CI | `audio/shorts_mixer.py`, `shorts/render.py`, `scripts/ci/*`, `.github/workflows/generate-video.yml`, `scripts/qa/validate_render.py` | yes | One new workflow input: `style`. |
| Drawing library | skia-python 144 | yes | `skia.SVGDOM` exists. Our own importer is still used (§5). |

Facts that shape the design:

1. **Frames render independently.** Shards, retries and parallel batches mean
   frames are drawn in any order, so the renderer carries no state between
   frames. Secondary motion and smears read motion history by sampling poses
   at earlier times (`DrawContext.pose_at`), never by storing it.
2. **The rig is in units** (standing height about 930), and the director scales
   the canvas to those units. Puppet art is drawn in the same units, so
   nothing else changes scale.
3. **Measured cost.** Drawing 60 SVG parts (two characters × 30) per frame at
   1080 × 1920 takes about 9 ms on one core with skia (a `Picture` per part, or
   `SVGDOM` straight). Today's whole frame takes about 30 ms per core, so the
   puppets fit the budget.

## 3. Design

```
story ─► timeline ─► Performer (actions, gait, blends) ─► Pose(t)
                                                          │
                       Character.solve(pose) ─► joints ───┤   (unchanged rig)
                                                          ▼
          CartoonCharacter(Character).draw(canvas, pose, ctx)          [C2]
            ├─ choose view from |turn| (hysteresis), mirror when facing left
            ├─ for each part in z order: transform = pivot on joint, rotate to bone
            │     ├─ secondary.chain_angles(...)   hair / cloth swing      [C5]
            │     └─ smear.stretch(...)            fast-limb smears        [C5]
            ├─ hands: acting.hand_shapes(...) → hand art at wrist           [C5]
            ├─ face: face.draw_face(...)  eyes, pupils, brows, mouth        [C3]
            │     └─ lipsync.viseme_at(track, t)  from Kokoro phoneme times [C3]
            └─ every SVG part drawn by inkpaint.PartArt.draw(...)           [C4]
                  (imported once: SVG subset → skia paths → tapered ink,
                   cel shade, boil variants, far-side tint → skia.Picture)
                                                          ▼
director (style switch, DrawContext, speech tracks) ─► scene graph ─► frame   [C6]
```

### 3.1 Character package (C1 makes, C2 loads)
`assets/cartoon/<id>/character.json` plus SVG parts, per
[CHARACTER_ASSET_SCHEMA](CHARACTER_ASSET_SCHEMA.md). One package holds three
views (full part sets), seven hand shapes, and per view seven eye states, five
brow states and 17 mouth shapes (10 visemes and 7 expressions). The art is
original and written as SVG text, by hand or from a script under
`scripts/cartoon/art/`. The SVG files are what gets committed.

### 3.2 Rigging (C2)
`CartoonCharacter` subclasses `rig.Character`, so `solve()`, IK, gait and
every action keep working. Proportions come from the package. `draw()` does
four things:

- picks the view with `VIEW_EDGES` and `VIEW_HYSTERESIS` (a stateless
  hysteresis: it compares `turn` at `t` and at `t − 1/fps` via `ctx.pose_at`);
- mirrors the figure for left facing and swaps the l/r art;
- places each part with the pivot and aim from `interfaces.BONES`;
- sorts parts by z, near and far side included.

It also implements `anchor()` for props, bubbles and VFX.

### 3.3 Face and lip-sync (C3)
- **Phoneme timings.** `audio/phoneme_timing.py` wraps `Kokoro.create_timed`
  and writes `<line>.phonemes.json`.
- **Visemes.** `lipsync.py` maps Kokoro's phonemes to the 10 visemes. It holds
  each mouth at least 2 frames, drops 1-frame flickers, and closes on M/B/P.
  It builds a `LipSyncTrack` per line and gives `viseme_at(track, t)`. With no
  timings (espeak, silence, or a cached old WAV) it falls back to
  `voice_envelope` plus the text guess.
- **Face.** `face.py` maps `Pose.emotion` to eye, brow and expression-mouth
  states, adds the blink (`Pose.blink`) and pupils (`eye_x`/`eye_y`), and
  draws the face at the package's `*_at` points.

### 3.4 Ink and paint (C4)
`svg_import.py` parses the v1 SVG subset into skia paths, each tagged with its
role (`fill`, `shade`, `highlight`, `ink`, `detail`). `inkpaint.py` turns them
into a `PartArt`:

- `ink` strokes become tapered filled outlines;
- 3 line-boil variants are baked (each cel is held 2 frames, so boil runs at
  12 drawings/s);
- the far-side limbs get a darker tint (`style.far_tint`);
- palette swaps are applied.

Everything is baked to `skia.Picture` once per process, so drawing a part
each frame is just a matrix and `drawPicture`.

### 3.5 Secondary motion, acting and props (C5)
- **Secondary motion.** `secondary.py` runs damped springs for the package's
  chains (hair, scarf, clothing) over a short sampled past window: 0.6 s at
  fps steps, through `pose_at`. It's deterministic and stateless, and returns
  angle offsets per part.
- **Smears.** `smear.py` stretches a fast limb along its motion, up to
  `smear.max_stretch` above `smear.min_speed`, and can add a motion streak on
  the frames between drawings.
- **Acting.** `acting.py` picks hand shapes from the current action, emotion
  and speech: point while accusing, wave on greet, fist when angry, grip when
  holding, beat gestures while talking.
- **Props.** `props_bridge.py` maps the existing prop system's grip and hold
  points to the hand art's `grip` point, so props stay in the hand in all
  views.

### 3.6 Integration and performance (C6)
- **Director.**
  - The `style` switch: `stick` (default, unchanged) or `cartoon`.
  - In cartoon style, each cast member loads `assets/cartoon/<id>`. In v1 the
    id is the name in lower case, and an optional `characters[].asset` comes
    in P3. A member with no package falls back to the stick figure with a log
    line.
  - Builds the `DrawContext`, including a `LipSyncTrack` for the line being
    spoken.
- **Voices.** The TTS hook writes the phoneme sidecar.
- **Run options.** `--style` on `run_agents.py` and `render_video.py`, and the
  workflow input.
- **Previews.** `scripts/cartoon/preview_character.py` makes the turnaround,
  expression, viseme and hand sheets plus a 10 s test clip.
- **Benchmarks.** `scripts/cartoon/benchmark.py`.

### 3.7 QA (C7)
- **Probes** (`qa/cartoon_probes.py`): parts stay attached at their joints
  (pivot to joint distance), no gaps at bent joints, a view changes at most
  once per turn, the mouth shape matches the phoneme timeline (MBP closes),
  no frozen face while speaking, and frame time stays within budget.
- **Review sheets** (`scripts/qa/cartoon_review.py`) for review by eye.
- **Release gate:** `scripts/qa/validate_render.py`, unchanged.

## 4. Ownership (C program)

No two agents own the same file. Files in the old (stickman) program that the C
program must edit are listed with their old owner, and each edit gets an X-row
on the board.

| Agent | Owns (new files unless marked) |
|---|---|
| **C0 Orchestrator** | `docs/CARTOON_ENGINE_ARCHITECTURE.md`, `docs/CHARACTER_ASSET_SCHEMA.md`, `docs/IMPLEMENTATION_ROADMAP.md`, `docs/CARTOON_AGENT_PROMPTS.md`, `docs/SHARED_INTERFACES.md` §14, `docs/AGENT_TASK_BOARD.md` (C section), `animation/cartoon/__init__.py`, `animation/cartoon/interfaces.py`, `schemas/character.schema.json`, `tests/test_cartoon_interfaces.py` |
| **C1 Artwork and SVG assets** | `assets/cartoon/**`, `scripts/cartoon/art/**`, `docs/cartoon/ART_GUIDE.md`, `tests/test_cartoon_art.py` |
| **C2 Rigging and animation** | `animation/cartoon/assets.py`, `animation/cartoon/puppet.py`, `animation/cartoon/views.py`, `animation/cartoon/motion.py`, `scripts/cartoon/check_character.py`, `scripts/cartoon/rig_preview.py`, `tests/test_cartoon_rig.py` |
| **C3 Facial animation and lip-sync** | `animation/cartoon/face.py`, `animation/cartoon/lipsync.py`, `audio/phoneme_timing.py`, `tests/test_cartoon_face.py`, `tests/test_lipsync.py` |
| **C4 Ink, paint and rendering** | `animation/cartoon/svg_import.py`, `animation/cartoon/inkpaint.py`, `tests/test_cartoon_inkpaint.py` |
| **C5 Secondary motion, acting and props** | `animation/cartoon/secondary.py`, `animation/cartoon/smear.py`, `animation/cartoon/acting.py`, `animation/cartoon/props_bridge.py`, `tests/test_cartoon_motion.py` |
| **C6 Integration and performance** | `scripts/cartoon/preview_character.py`, `scripts/cartoon/benchmark.py`, `tests/test_cartoon_integration.py`. Existing files: `shorts/director.py` (style switch, context), plus X-rows for `audio/tts_engine.py` (sidecar hook, old Agent 4), `scripts/run_agents.py` and `scripts/render_video.py` (`--style`), `.github/workflows/generate-video.yml` and `scripts/ci/plan_render.py` (`style` input, old Agent 6), and in P3 `shorts/story_schema.py` and `schemas/story.schema.json` (`characters[].asset`, old Agent 2) |
| **C7 QA and visual quality** | `qa/cartoon_probes.py`, `scripts/qa/cartoon_review.py`, `tests/test_cartoon_qa.py`, `docs/CARTOON_QA_PLAN.md`, `docs/qa/cartoon/**` |

The C program changes no file in `animation/rig2d/*`. If a rig change is
needed (for example a new `Pose` field), C2 asks C0. C0 changes the contract
first, then hands the edit over as an X-row.

## 5. Decisions and why

| Decision | Chosen | Rejected and why |
|---|---|---|
| Character art format | SVG parts (vector, diffable text, resolution-free at 1080p and any camera zoom) | PNG cut-outs: blur when the camera zooms, and need art tools. Procedural skia drawing (today's `rig.Character`): can't reach an illustrated look or be edited by artists. |
| SVG import | Our own subset importer to skia paths (C4) | `skia.SVGDOM` alone: draws fine, but can't taper ink, bake boil variants or tint per role. It stays useful to C7 as a cross-check renderer. |
| Animation | The existing rig drives the parts (cutout puppet) | A new engine or Blender Grease Pencil: would throw away the working gait, IK, actions and timeline, and is slow on CPU. |
| Views | 3 replacement views chosen by `abs(turn)`, with a dead band | Mesh-warping one view: looks rubbery, and is costly on CPU. |
| Lip-sync | Kokoro `create_timed` phoneme timings → Preston Blair visemes | Rhubarb or other analysers: an extra binary, and less exact than the TTS's own timings. |
| Secondary motion | A stateless spring over sampled poses | A spring that keeps state between frames: breaks with sharded, out-of-order rendering. |

## 6. Performance budget

| Item | Budget (1 core, 1080 × 1920) | Measured |
|---|---|---|
| One cartoon character (about 35 parts, face, hands) | ≤ 12 ms per frame | parts alone: about 4.5 ms per 30 parts |
| Whole frame with 2 characters | ≤ 2 × today's stickman frame | today: 1,800 frames in about 60 s with 4 workers |
| Package load and bake (once per process) | ≤ 3 s per character | — |
| Production on a GitHub runner (4 cores, 1 shard) | ≤ 10 min for 1,800 frames, the whole job ≤ 20 min | — |

C6 measures each row with `scripts/cartoon/benchmark.py` and records the
numbers on the board.

## 7. Risks

| Risk | Mitigation |
|---|---|
| Art volume: about 150 SVG files per character | C1 generates them from a parametric script, one design system with shared shapes, so a second character is mostly palette and shape parameters. |
| View switches pop | The dead band; C5 adds an anticipation squash or a smear across the switch frame. Classical animation also cuts between drawings. |
| Joints open at extreme bends | Overlap caps (schema §6) and a C7 probe for joint gaps. |
| Kokoro timings drift from the trimmed audio | C3 checks the timings against the WAV onset and lines up the first voiced phoneme. |
| CI time grows | Baked Pictures, the benchmark gate, and shards (1–4) still available. |
| Look drifts from the brief | Gate G1: one character approved by the user before any expansion. |
