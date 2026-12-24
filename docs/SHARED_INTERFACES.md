# Shared interfaces

Contract version **2.0**, written from the code as it is now. Every agent
codes against these definitions. Only the orchestrator changes them: edit
this file, bump the version, list the affected modules, and add follow-up
tasks to `AGENT_TASK_BOARD.md`.

Changes in 2.0 (C0, cartoon program): new §14, the cartoon puppet engine. It adds the module contracts of the C agents, the character package format (`cartoon-character/1`, `schemas/character.schema.json`, `docs/CHARACTER_ASSET_SCHEMA.md`), `animation/cartoon/interfaces.py` (views, bones in rig angle convention, parts, hands, eyes, brows, visemes, `DrawContext`, `LipSyncTrack`), and the Kokoro phoneme sidecar (`kokoro-phonemes/1`). §1–13 are unchanged: the stickman path is still the default. Affects: new `animation/cartoon/*`, `audio/phoneme_timing.py`, `assets/cartoon/*`; later (with X-rows) `shorts/director.py`, `audio/tts_engine.py`, the `--style` options and the workflow input.

Changes in 1.1 (Agent 1): `ik.two_bone(..., min_angle=12)` joint limit; transition blend time is derived from limb travel (`Performer._blend_for`); carrying hands keep `hold_at` through non-IK states; blinks are fully shut for ≥ 0.07 s. Affects: `shorts/choreo.py` (it now passes `hold_at`/`side` on walk and hold beats while carrying).

Changes in 1.8 (Agent 8, quality overhaul): new prop kind `cookie` (hand-held, consumable, grip (0, −48), draws bite holes from `eaten`); new built-in story `cookie_chase`, the workflow default. Rig: knee fold blends across |turn| 0.1–0.3; planted legs blend the left- and right-facing IK answers near turn 0 (`TURN_LEGS` 0.25, `_bend_lerp`); arm IK swaps the elbow through a straightened arm (`ELBOW_SWAP` 140); a state blend lasts at least |Δturn| / `TURN_SPEED` (5.0) at the curve's peak; a carried hand dips (`HOLD_DIP` 110) as it crosses the body; a free arm fades onto a hold over the full `HOLD_FADE`. Camera (§8): medium / close / reaction / punch shots tidy their framing once per shot (`_tidy`): a medium shot widens into a two-shot when both fit at zoom ≥ `TWO_SHOT_MIN`, otherwise the shot slides up to `TIDY_MAX` (0.3) of the frame so a neighbour is never cut in half. Bubbles: 58 px text, 640 px wrap, the whole line at once; a bubble is skipped while its speaker's head is out of frame. Timeline: `fit_duration` always finishes on the target (60 s) with `_trim_to`; a full-length preview is fitted like production. QA: the overlap probe skips frames where either character is off stage. Voices: speaking cast is age 16 (young Kokoro voices); emotion speeds 0.88–1.12. Affects: `animation/rig2d/rig.py`, `actions.py`, `shorts/camera.py`, `captions.py`, `props.py`, `skit.py`, `stories.py`, `timeline.py`, `audio/tts_engine.py`, `qa/probes.py`, `scripts/qa/run_probes.py`, `scripts/ci/plan_render.py`, `.github/workflows/generate-video.yml` (X16–X21).

Changes in 1.7 (Agent 8, integration): `Pose.feet_w` (default 1.0): 1 = feet planted by IK, 0 = posed leg angles, between = blended legs (`lerp_pose` blends it; a pose without feet counts as 0); `FEET_BLEND` = 0.3 s minimum blend when foot mode changes; arm IK picks the elbow side continuously (`ELBOW_SWAP` 60 units). Camera (§8): wide / establish / pan shots glide over `REFRAME` = 0.8 s when the on-stage cast changes; smooth transition length counts the zoom, `SMOOTH_MAX` = 1.3 s and at most 0.7 × the shot; framing widths ease between beats over 0.4 s (director). QA's camera limit is the contract's 4,000 px/s (133.3 px/frame at 30 fps). Affects: `animation/rig2d/rig.py`, `actions.py`, `shorts/camera.py`, `shorts/director.py`, `qa/probes.py` (X10–X14).

Changes in 1.6 (Agent 6): CI interface (§13): `scripts/ci/plan_render.py` freezes the story and writes `plan.json` with contiguous shards; shards render with `render_video.py --story --start --seconds --name shard_NN`; `scripts/ci/join_shards.py` joins them with one soundtrack. `shorts.render._batches` folds a final batch shorter than `MIN_TAIL` (8) frames into the previous one (a few-frame segment has no B-frame delay, and joined it skewed ffprobe's average frame rate). Shorts workflows install `requirements/render.lock` (hashed, CPython 3.11). Affects: `shorts/render.py` (cross-owner edit, X08).

Changes in 1.5 (Agent 5): the preview encodes with `-preset veryfast -crf 23` (production keeps medium / 20); `render_short` gains `backend` (`segments` | `frames`), `start` / `seconds` (partial renders), `preset` / `crf`, `max_memory_mb`, `validate` and a test hook `inject`; workers come from the usable CPUs (affinity, cgroup quota) capped by memory; batches are proven to cover every frame once; a dead worker rebuilds the pool with half the workers; every segment or PNG is validated before the join, and the MP4 after the mux; failures raise `RenderError` (a `RuntimeError`); temp files are removed on failure too. `check()` also checks AAC 48 kHz stereo, audio/video duration within 1.5 frames, the MP4 container, and reports `av_drift`, `brand`, `tags`. `<out>.json` gains a `render` block (timings, retries, memory peaks) and `validation`. Affects: nobody's code (the old call `render_short(short, out, workers=…)` works unchanged).

Changes in 1.4 (Agent 4): manifest v2 (`delay`, `duck`, `category`, `source` per event; a `mix` block for music level, ducking and loudness); `SfxLibrary.validate / missing / generate_fallbacks / fetch / attribution / mix_config`; mixer `DuckConfig` (key bus = ducking SFX + dialogue, depth capped), `Bed.automation`, stems, and a master stage that falls back from linear loudnorm to gain + an oversampled true-peak limiter; `audio/cues.py` adds timeline-driven sounds (foot plants, actions, props, effects, punchlines) after choreography, with matching camera shakes. **Fixed:** the music stopped after the last ducking sound (the sidechain ended with its key). Affects: `shorts/director.py` (`auto_cues=True`, `cue_sheet`, `soundtrack(stems_dir=)`), `agents/team.py` (audio check validates the library).

Changes in 1.3 (Agent 3): frames are built as a `SceneGraph` of `SceneNode`s (transform + opacity, world or screen space) instead of a flat `DrawList`; layer 1 now holds animated decorations (`shorts/decor.py`); `Stage.obstacles` makes furniture collision-aware; `shorts/spatial.audit` is the layout check; props have `PropSpec` metadata (grip point, verbs, held angle), a rest `rotation`, `PropWorld.interact(verb, ...)` and `phase()`; food eaten up is consumed; the camera has `CameraKey` keyframes, micro shake, face protection and distance-aware smooth transitions (0.42–1.0 s); `VfxEvent.layer` (front / behind / screen) and stories may set a VFX `anchor, scale, rotation, opacity, layer`. Affects: `shorts/timeline.py` (VfxEvent.layer), `shorts/skit.py` and `shorts/story_schema.py` (VFX fields kept), `agents/team.py` (the framing check runs the layout audit).

Changes in 1.2 (Agent 2): the third act is `subplot` (the sneaky subplot); `twist`, `sneak`, `intro`, `ending`, `punchline` are accepted aliases. Beats take `timing` (comic timing devices) and `callback`; sfx/vfx take `"on": "punchline"`. The timeline gains `actions`, `transitions`, `acts`, word-level caption timing (`CaptionEvent.words`), `events()`, `camera_keys()`, `to_json()` and `pacing_report()`. A JSON Schema lives in `schemas/story.schema.json` (`shorts/story_schema.py`). Affects: `shorts/captions.py` (it now reads `ev.words`), `agents/team.py` (the critic runs the schema and pacing checks).

## 1. Video targets

| | Production | Preview |
|---|---|---|
| Size | 1080 × 1920 (9:16) | 540 × 960 |
| Frame rate | 30 fps (constant) | 15 fps |
| Duration | 55–60 s, target 60 s (60 s = 1,800 frames) | whatever the story needs (not range-checked) |
| Video | H.264 (libx264 `-preset medium -crf 20`), yuv420p, High profile | H.264 `-preset veryfast -crf 23`, yuv420p, High |
| Audio | AAC 192 kb/s, 48 kHz stereo | same |
| Loudness | −14 LUFS integrated (accept −15.5 to −12.5), true peak ≤ −1 dBTP (mixer aims for −1.5) | same |
| Container | MP4, `+faststart` (moov before mdat) | same |

These are defined in `shorts/render.py` (`MODES`, with `preset` and `crf` per mode),
`audio/shorts_mixer.py` (`TARGET_I`, `TARGET_TP`, `SR`),
`shorts/timeline.py` (`PRODUCTION_RANGE`, `TARGET_SECONDS`) and
`shorts/validate.py` (`check()` defaults).

**Frame index.** Frame `i` shows time `t = i / fps`. Event times convert to
frames with `timeline.frame(t, fps) = round(t * fps)`. Frames run from 0 to
`frames − 1`, where `frames = round(duration * fps)`.

## 2. Coordinate systems

All lengths are floats, and y points down everywhere.

| Space | Origin | Units | Used by |
|---|---|---|---|
| **Logical screen** | top-left of a 1080×1920 frame | logical px | captions, bubbles, overlays, screen VFX. Output is scaled by `k = width / 1080` |
| **World** | top-left of the set image, `BW = 1.9·1080`, `BH = 1.1·1920` | world px | character x, props, world VFX, camera |
| **Character local** | between the hips at standing height | character units (stick figure ≈ 932 tall) | `Pose`, IK targets, `Character.solve` joints |

- **Ground line:** `ground = BH·FLOOR_LINE + BH·(1−FLOOR_LINE)·0.3`, in world px.
- **Character local → world:** a figure at world x `X` with scale `sc` and squash `s` maps local `(lx, ly)` to
  `wx = X + sc·lx/√s`, `wy = ground + sc·s·(ly − (thigh + shin + 12))`
  (`Short.to_world`).
- **Camera → screen:** `sx = (wx − cx)·zoom + 540 + shake_x`, `sy = (wy − cy)·zoom + 960 + shake_y`.
- **Angles:** limb angles use `vec(a, L) = (sin a, cos a)·L`, where 0° points down. `Pose.lean` greater than 0 tilts the torso toward screen right. `Pose.turn` greater than 0 faces screen right.
- **Facing:** `fd = +1` means facing screen right and `fd = −1` means facing screen left. The near (front) hand is `"l"` when `fd > 0` and `"r"` otherwise.

## 3. Story format (input)

This is a JSON object. `shorts/skit.py:_clean` normalizes it and
`shorts/timeline.py:validate` checks it. The machine-readable schema is
`schemas/story.schema.json` (`shorts/story_schema.check_story` runs it plus
`validate`); the LLM prompt version is `skit.SCHEMA_HINT`. Required keys are
marked ★. Check a file with `python scripts/validate_short_story.py my.json`.

```jsonc
{
  "title": "…",                    // ★ ≤ 90 chars
  "location": "kitchen",           // one of skit.LOCATIONS (fallback: living room set)
  "music": {"beds": [{"mood": "funny|suspense|chill", "start": 0, "end": 35, "volume_db": -20}]},
  "characters": [                  // ★ 1–3
    {"name": "Max", "look": "cap", "home": "left|center|right|…", "depth": "rear|main|front"}],
  "props": [                       // world props (props.PROP_KINDS)
    {"id": "table", "kind": "table", "at": "center"},
    {"id": "box",   "kind": "pizza_box", "on": "table"},
    {"id": "slice", "kind": "pizza_slice", "in": "box"}],
  "beats": [{                      // ★ 1–40, played in order
    "act": "hook|escalation|subplot|climax|outro",   // twist → subplot
    "seconds": 2.5,                // ★ > 0 (cleaned to 0.4–8)
    "timing": ["anticipation|pause|hold|fast|delayed_punchline|interrupt|callback"],
    "callback": 3,                 // with "callback": index of an earlier beat to echo
    "camera": "wide|establish|medium|close|punch|reaction|follow|pan",
    "focus": "Max", "transition": "smooth|cut|whip",
    "caption": "*ONE* slice left…", "caption_style": "pop|bounce|shake|slide|typewriter|emphasis|fade",
    "sfx": [{"name": "vine_boom", "at": 0.0, "volume": 1.0}],   // or "on": "punchline"
    "vfx": [{"kind": "exclaim", "who": "Max", "at": 0.0, "seconds": 0.9, "anchor": "head",
             "scale": 1.0, "rotation": 0, "opacity": 1.0, "layer": "front|behind|screen"}],
    "actions": [{"who": "Max", "do": "grab", "emotion": "joyful",
                 "target": "slice", "to": "table", "at": 0.0, "seconds": 1.2, "say": "…"}]
  }]
}
```

**Five-act structure** (`timeline.ACT_WINDOWS`): hook 0–5 s, escalation 5–35 s, subplot 35–48 s, climax 48–55 s, outro 55–60 s (it should end on the opening framing so it loops). Acts must appear in this order.

**Comic timing** (`timeline.apply_comic_timing`, run first by `compile_story`, idempotent): `anticipation` +0.25 s wind-up before the actions; `pause` +0.4 s reaction pause before actions, caption and sounds; `hold` +0.6 s and never shortened by fitting; `fast` ×0.75 with a cut and never stretched; `delayed_punchline` holds the last caption word 0.6 s; `interrupt` ×0.7, next beat cuts in, record scratch; `callback` repeats an earlier beat's camera, caption style and sounds.

**Validation errors.** `validate()` returns a list of problem strings, and `compile_story` raises `TimelineError(problems)` if the list is not empty. It reports:
- no title or characters, duplicate names or duplicate prop ids
- no beats, a beat that is not an object, or an invalid duration (≤ 0, not a number)
- an unknown act, or acts out of order; unknown camera, transition, caption style, timing device; a callback that does not point to an earlier beat
- an unknown focus, actor, `target`, `to` place, VFX character, or prop `on` / `in` reference; walking to oneself
- an unknown action / animation state (`animation.rig2d.states.resolve`), VFX kind or sound name
- negative `at`, SFX or VFX times; an action that starts after its beat ends or runs past it; sounds or VFX after the beat ends
- overlapping actions for the same character; two characters handling the same prop at once
- in production mode, a total duration outside 55–60 s
- a sound, VFX, caption, caption word or voice line outside the video

## 4. Timeline (compiled)

`shorts/timeline.py`, produced by `compile_story(story, fps, lines, mode, duration_range)`.
All times are in seconds from the start of the video.

| Dataclass | Fields |
|---|---|
| `Timeline` | `title, fps, duration, beats` (cleaned beats plus `start` / `end`), `shots, captions, sounds, vfx, lines, music`; property `frames` |
| `Shot` | `start, end, kind` (camera name), `focus, transition` |
| `CaptionEvent` | `text, start, end, style, words` (list of `WordTiming(text, start, end, emphasis)`) |
| `ActionEvent` | `who, action, state` (resolved animation state), `start, end, emotion, to, target, say, beat` |
| `TransitionEvent` | `t, kind` (smooth, cut, whip), `from_shot, to_shot` |
| `SoundEvent` | `name, t, volume=1.0, speed=1.0` |
| `VfxEvent` | `kind, start, end, who="", anchor="head"` (one of head, hand, mouth, feet, body, screen, world), `pos=None` (world px), `scale, rotation` (degrees), `opacity, ease, seed` |
| `Line` | `who, text, start, end, wav=""` (an empty `wav` means a bubble only, with a synthetic mouth flap) |

`Timeline` also has `actions, transitions, acts` (`{act: (start, end)}`), `camera_keys()` (one key per shot), `events()` (every event as a dict with `type, start, end, start_frame, end_frame`, sorted, deterministic) and `to_json()`. `pacing_report(tl)` returns beat statistics and warnings (monotonous beats, acts off their windows, a soft climax).

Voice lines are passed to `compile_story` as `{(beat_index, who): {"seconds", "wav", "text"}}`. A beat is never shorter than its line plus 0.5 s. In production, `fit_duration` scales beat lengths (0.7–1.6×) to land inside 55–60 s.

## 5. Characters and animation events

`animation/rig2d/`

- **Character:** `StickFigure(Design(name), look="cap glasses …")`. Proportions in units: thigh 185, shin 175, torso 250, neck 10, head_r 150, upper_arm 150, forearm 140. Scale is `sc = 0.47·1920 / standing_height` (0.42 with 3 characters), with ±5 % per name.
- **`Pose`** (`rig.py`) is a per-frame pose:
  - limb angles: `l_arm, l_fore, r_arm, r_fore, l_leg, l_shin, r_leg, r_shin`
  - body: `lean, head, turn, look, lift, breath, squash`
  - face: `emotion, blink, mouth, viseme, eye_x, eye_y`
  - planted feet: `l_foot / r_foot` with `hip_drop`
  - arm IK: `l_reach / r_reach` target in character-local units, with weight `l_reach_w / r_reach_w` from 0 (FK) to 1 (IK)
- **`Beat`** (`actions.py`) is an animation event for one character: `start, end, action, emotion, speaking, text, x_from, x_to` (world px), `facing` (−1 to 1), `look_at, target, hold_at, mouth_at` (character units), `side` ("l" / "r"), `blend_in` (s), `ease` (an easing name).
- **`Performer(name, beats, seed, envelope, fps, scale, leg)`**:
  - `pose(t, speaker_x)` returns `(Pose, x)`
  - `x_at(t)` returns the world x
  - `squash_at(t)` returns the vertical stretch, within 1 ± 0.16; draw x scaled by 1/√s about the feet
  - `beat_at(t)` returns the index of the current beat
- **Actions:** `skit.ACTIONS`. Moving actions are `MOVING = {walk, run, sneak, tiptoe}`, and IK actions are `TARGET_ACTIONS = {reach, grab, hold, chew}`.
- **States:** `states.STATES` covers the 22 required state names. `resolve(name)` gives the entry time, easing, impact and whether the state moves.
- **Motion rules** (details in `docs/ANIMATION_ENGINE.md`): a carrying hand keeps `Beat.hold_at` through any non-IK action; transitions never move a joint more than ~260 units per 30 fps frame; a planted foot slides < 4 world px per stance.
- **Easing names** (`easing.EASINGS`): `linear, ease_in_cubic, ease_out_cubic, ease_in_out_cubic, ease_out_back, ease_in_back, ease_out_elastic, ease_out_bounce, smoothstep`, plus camelCase aliases. Also `spring(t, stiffness, damping, mass)`, `spring_impulse`, `smooth_damp`, `cubic_bezier`. All of these are deterministic and depend only on time, not on frame rate.

## 6. Scene graph

`shorts/scene_graph.py`, `shorts/layers.py`, `shorts/decor.py`, `shorts/spatial.py`

- **Draw order:** layers in strict order, then `z`, then insertion order:
  `0 BACKGROUND · 1 BG_DECOR · 2 FURNITURE (props) · 3 REAR · 4 MAIN · 5 FRONT (characters by depth) · 6 VFX · 7 CAPTIONS (captions + bubbles) · 8 OVERLAY (vignette)`.
  A held prop is drawn in its holder's layer, just above the holder. `behind` VFX are drawn at the top of layer 2 (under the characters).
- **`SceneNode(name, layer, draw, z, space, x, y, rotation, scale, opacity, visible, children)`**: `space` is `world` (drawn through the camera) or `screen`; the transform is applied around the node origin; children inherit it.
- **`SceneGraph`**: `node(name, layer, draw, **kw)`, `add(node)`, `ordered()`, `order()`, `layer_of(name)`, `in_layer(layer)`, `render(canvas, view)`. **`View(cx, cy, zoom, shake_x, shake_y)`** with `apply`, `to_screen`, `to_world`.
- **`Short.build_graph(t) → (graph, view)`**; `Short.frame(c, t)` renders it; `Short.draw_order(t)` = `graph.order()`. (`layers.DrawList` remains for old callers.)
- **Decor** (`Decor(location, world_w, world_h, seed)`): per set, a ticking wall clock, a flickering TV, dust motes or drifting clouds, placed on free wall space; pure functions of time.
- **`Stage(world_w, world_h, frame_w, frame_h, ground, body_w, margin=0.04, gap=0.30, obstacles=[])`**:
  - `spot(name)`: left, center, right, far_left, far_right, offscreen_left, offscreen_right
  - `min_gap = max(0.3·frame_w, 1.08·body_w)`; `body_half` (torso and legs)
  - `clamp_on_screen(x)` keeps the safe margins
  - `obstacles`: `(id, left, right)` of furniture on the floor (set by the choreographer); `blocked(x)`, `clear_of_furniture(x, prefer)`
  - `free_spot(target, taken, start, avoid_furniture=False)` returns the nearest free place without walking through anyone (and, if asked, outside furniture)
- **Layout audit** `spatial.audit(short, fps=10) → LayoutReport` with `problems()` and `summary()`: characters closer than half `min_gap`; feet more than 24 px off the floor while standing; standing inside furniture (allowed while reaching / grabbing over its edge); the focus face cut by the frame edge after the camera settles; a body cut off in a wide shot.

## 7. Prop interactions

`shorts/props.py` and `shorts/choreo.py`

- **`Prop`:**
  - `id, kind` (one of `PROP_KINDS`: table, chair, pizza_box, pizza_slice, cup, phone, laptop, gift_box, door, food, plate)
  - `x, y` (world px, bottom centre), `scale` (world px per unit), `layer`, `rotation` (rest, degrees)
  - `parent` / `inside`: sits on a parent, or is hidden inside it until it is opened
  - `events`, `bites_to_finish`; `.spec` (`PropSpec`) and `.meta()`
- **`PropSpec(size, grip, holdable, consumable, surface, z, held_angle, verbs)`** in `PROP_SPECS`: `grip` is the point the fist holds in drawing units (cup: its handle); a held prop is drawn so its grip sits on the rig's wrist (`Short.hand`, the point Agent 1's `hold_at` carries).
- **`PropEvent(t, kind, who, side, pos, dur, spin)`**, where kind is one of:
  - `place` (with `dur > 0`: slides there with ease_in_out_cubic)
  - `open` / `close` (with `dur`)
  - `attach` (to a hand; settles into the fist over max(0.15 s, `dur`))
  - `detach` (flies over `dur` to `pos`, turning `spin` degrees)
  - `bite`
  - `consume`
- **Verbs** `PropWorld.interact(verb, id, t, who, side, pos, dur, spin)`: approach, reach (no event), grab (attach), lift (attach, 0.3 s settle), hold (checks the holder), move (place with a slide), release (gentle detach), drop (detach with a flight), consume. Verbs a kind does not support raise `ValueError`.
- **`PropWorld.state(id, t, hand)`** returns `PropState(x, y, rotation, owner, side, open, bites, visible, held, eaten)`. It is a pure function of `t`. **`phase(id, t)`**: inside, resting, moving, opening, held, flying, consumed.
- **Hand function:** `hand(who, side, t) → (world x, world y, facing)`, supplied by `Short.hand`.
- **Continuity rules:**
  - A prop never teleports. An attach blends from its resting place into the fist.
  - A detach always flies on an arc and lands with `ease_out_bounce`.
  - Before any grab, the choreographer walks the character within reach; it may lean in over a table's edge, then steps back out before its next static action.
  - Low targets make the character crouch.
- **Event sequence in a story:** approach (`walk to=<prop>`), reach / open, grab (attach at 47 % of the beat), hold, move (walking while holding), release / drop / fall (detach), consume (`eat`: one bite every 1.6 s with munch and crumbs; food that is never put down after its last bite is finished by that bite; otherwise it disappears after 4).

## 8. Camera

`shorts/camera.py`

- **`CameraPath(timeline, stage, char_box, positions, seed)`**:
  - `.shakes = [ShakeTrigger(t, amount_px, decay)]`
  - `.extent(name, t) → (left, right)` gives half-widths, used for framing
  - `.head(name, t) → (x, y, r)` world head, used for face protection and key focus
  - `.keys = [CameraKey(t, cx, cy, zoom, focus, ease)]`: explicit keyframes (fields left None follow the shot); `Short(..., camera_keys=[...])`
  - `.build()` pre-computes every frame
  - `.at(t) → (cx, cy, zoom, shake_x, shake_y)`; `.keyframes(step=None)` exports the path; `.transition_dur(shot_index)`
- **Shot kinds and framing:**
  - `wide`: fits the characters on screen, 0.91 ≤ zoom ≤ 1.08, slow drift
  - `establish`: push-in
  - `pan`: sweep
  - `follow`: smooth-damp at 0.35 s
  - `medium`: 1.45×
  - `close`: 2.05×
  - `reaction`: spring to 2.0×
  - `punch`: fast spring to 2.2×
  - every framing is shifted (not zoomed) to keep the focus face, or in wide shots every face, inside the frame with a 3 % margin
- **Transitions:**
  - `smooth`: ease_in_out_cubic over 0.42–1.0 s, long enough that the peak speed stays under 4,000 screen px/s
  - `whip`: 0.18 s ease_out_back; punch shots also use 0.18 s
  - `cut`: instant
  - keyframes take over from the shot framing and hand back over 0.4 s (ease_in_out_cubic)
- **Shakes:** deterministic seeded noise with an exponential decay, triggered by punch shots, impact or vine_boom sounds, and falls; plus a micro handheld drift on punch (2.2 px), reaction (1.6 px) and close (0.9 px) shots.
- **Determinism:** the camera depends only on time, so parallel workers agree.

## 9. VFX and captions

- **VFX kinds** (`effects.KINDS`): exclaim, question, anger, steam, sweat, motion_lines, speed_lines, crumbs, dust, impact, stars, hearts, zzz, symbols, explosion/boom, flash.
  - Pop-in uses `ease` over 0.18 s, and fade-out over the last 0.25 s; `opacity` scales the alpha; `scale` and `rotation` transform the effect around its anchor.
  - Layer (`effects.effect_layer(ev)`): the event's `layer` (front, behind, screen), else the kind's default (dust: behind; speed_lines, explosion/boom, flash: screen; others: front).
  - `Effects.draw(canvas, ev, t, x, y, unit_radius, facing, screen)`.
- **Captions** (`captions.CaptionRenderer.draw(canvas, ev, t, avoid_rects)`):
  - Inter Black (or DejaVu Sans Bold), white with a dark outline.
  - `*word*` marks emphasis in yellow.
  - Words appear at their `ev.words` times (word-level timing from `timeline.word_timings`), styled as in §3; a delayed punchline word waits for its time.
  - Placement: the top safe zone (y ≥ 250), or the bottom zone (bottom ≤ 1500) when the caption would cover the focus face. Side margin 70.
- **Bubbles:** `BubbleRenderer.draw(canvas, x, y, text, start, end, t)` pops in and reveals words as the line plays.

## 10. Audio events

`assets/sfx/manifest.json`, `audio/sfx_library.py`, `audio/shorts_mixer.py`, `audio/cues.py`, `audio/analysis.py`

- **Event names** are the keys of the manifest's `events`:
  - required: whoosh, pop, footstep_sneak, munch, vine_boom, record_scratch, anger_steam, sad_trombone, impact, jump, fall, notification, laughter, transition
  - single footfalls (automatic footsteps): step, step_sneak
  - extra and legacy: suspense, footsteps, slurp, crash, gasp, drumroll, click, snore, boing, thud, ding, laugh
- **Manifest entry:** `path, volume, speed, delay` (s added to every trigger), `start_offset, pitch_variation` (± semitones, seeded), `duck` (pushes the music down), `category`, `fallback` (`procedural:<name>` or `event:<name>`), `license, source, description`, and an optional `download {url, sha256, license, source}`. Unknown fields, negative times, bad fallbacks and fallback loops are rejected.
- **Mix block:** `music_db` (−20; keep −18…−22), `music_fade`, `duck {enabled, threshold, ratio, attack_ms, release_ms, max_depth_db}`, `voice_gain`, `target_lufs` (−14), `true_peak_db` (−1.5), `lra`, `tolerance_lu`.
- **`SfxLibrary`:**
  - `resolve(name) → Resolved(name, file, entry, origin)`, where origin is `manifest | asset_dir | download | procedural`
  - `music(mood, seed) → (loop file, volume dB)`; `mix_config()`
  - `validate() → {ok, problems, warnings, events}`, `missing()`, `generate_fallbacks()`, `fetch()` (approved CC0 downloads only), `attribution()` (markdown)
  - CLI: `scripts/sfx_assets.py validate|missing|fetch|generate|attribution|all`
- **Mixer** (`audio/shorts_mixer.py`):
  - inputs: `Trigger(file, t, volume, speed, offset, duck, name)` and `Bed(file, start, end, volume_db, fade, automation=[(t, dB)])`
  - `mix(triggers, voices, beds, duration, out_wav, work, mix_cfg=None, stems_dir=None)` writes 48 kHz stereo PCM of exactly `duration` and returns `{method, measured, rounds, final{integrated, true_peak, lra}, duck, ...}`; with `stems_dir` it also writes `music.wav` (ducked) and `fx.wav`
  - ducking: `sidechaincompress` keyed by the SFX with `duck: true` plus all dialogue; the depth never exceeds `max_depth_db` (set through the filter's `mix`)
  - mastering: linear two-pass loudnorm when the range and the peak allow, else exact gain + a 4× oversampled limiter, measured again until within `tolerance_lu`
  - `triggers_from_events(sounds, library, seed)`; helpers `loudness`, `measure`, `silences`, `probe_duration`
- **Cues** (`audio/cues.py`): `build_cues(tl, performers, world, stage, duration) → CueSheet` with `entries` (`CueEntry(name, t, volume, reason, who)`) and `events()`. The rule tables `ACTION_CUES`, `STEP_CUES`, `PROP_CUES`, `VFX_CUES` and `PUNCHLINE_CUE` hold every automatic sound and its offset. Footsteps fall on foot plants (every half stride of travel). A cue is skipped near an existing sound of the same family (`FAMILY`, 0.35 s; 0.6 s for punchline booms). `Short(..., auto_cues=True)` appends them to `tl.sounds`; `Short.cue_sheet` keeps the reasons.
- **Measurements** (`audio/analysis.py`): `read`, `window_db`, `duck_depths`, `onset`, `level_report`.

## 11. Rendering interface

- **Facade:** `Short(story, settings=None, work_dir, width, height, fps, voices, mode, duration_range, log)` builds everything. Its methods:
  - `frame(canvas, t)` draws one frame (pure in `t`)
  - `soundtrack(path) → stats`
  - `render(out_path, workers) → Path`
  - `metadata() → dict`
- **`shorts.render.render_short(short, out, workers=None, retries=2, per_batch=None, keep_temp=False, log=print, metadata=None, backend="segments", start=0.0, seconds=None, preset=None, crf=None, max_memory_mb=None, validate=True)`:**
  1. Mixes the soundtrack.
  2. Plans contiguous batches over frames `[round(start·fps), +round(seconds·fps))` (default: all) and proves they cover each frame once (`check_plan`).
  3. Picks workers with `plan_workers`: the request, else the usable CPUs (`cpu_count()`: affinity and cgroup quota, or `RENDER_WORKERS`), capped so `worker_memory_mb` × workers fits 80 % of the available memory.
  4. Forks the workers. `segments`: each pipes raw RGBA into its own x264 segment. `frames`: each writes `frame_%06d.png` to disk.
  5. Retries a failed batch up to `retries` times; a dead worker rebuilds the pool with half the workers.
  6. Validates the frame bookkeeping and every segment or PNG, concatenates with `-c copy`, muxes the matching audio range in AAC with `+faststart`, validates the MP4 with `check()`, and writes `<out>.json` (metadata, `render` block, `validation`).
  7. Cleans up its temporary files, on failure too. Raises `RenderError` on failure.
- **Helpers:** `MODES`, `encoder_mode(w, h, fps)`, `cpu_count()`, `available_memory_mb()`, `worker_memory_mb(w, h, backend, threads)`, `plan_workers(...)`, `_batches(n, workers, per_batch, start)`, `check_plan(batches, first, last)`, `validate_frames(folder, first, last, w, h)`, `validate_segment(path, frames, w, h)`, `png_size(path)`.
- **`shorts.validate.check(path, width, height, fps, frames, min_seconds, max_seconds, loudness)`** returns `{ok, problems[], width, height, fps, frames` (counted packets), `duration, video_duration, audio_duration, av_drift, video_codec, pix_fmt, audio_codec, sample_rate, channels, atoms, brand, tags, loudness}`.
- **Command line:**
  - `python scripts/render_video.py --mode preview|production [--template NAME | --story FILE | --idea TEXT] [--out DIR] [--workers N] [--voices] [--start S] [--seconds S] [--backend segments|frames] [--batch-size N] [--max-memory-mb MB] [--preset P] [--crf N] [--retries N] [--keep-temp]`
  - `python scripts/validate_video.py FILE [--mode …] [--frames N] [--loudness]`
  - `python scripts/benchmark_render.py [--mode …] [--template NAME] [--start S] [--seconds S] [--workers N …] [--out DIR]`

## 12. Error handling

- **Story problems:** `TimelineError(problems: list[str])`. Callers print the list. `write_skit` falls back to a built-in story when the LLM's story fails validation.
- **Manifest problems:** `ManifestError`. A missing or broken sound file is never fatal: the fallback chain goes on to the procedural sound and logs why.
- **FFmpeg failures:** `RuntimeError` carrying the last lines of stderr, from `shorts_mixer._run`, or `shorts.render.RenderError` (a `RuntimeError`) from a render batch, frame validation, the mux or output validation. A render batch is retried, then fails the whole render.
- **Optional features** (TTS voices, Groq, the Inter font) degrade with a log line, never silently: bubbles only, built-in story, DejaVu Sans Bold.
- **Entry points:** they exit with code 1 when rendering or validation fails, and `validation.json` lists the problems. Never report success without a passing `check()`.
- **Logs:** `[module] message` lines. `scripts/render_video.py` mirrors them to `<out>/render.log`.

## 13. CI interface (Agent 6)

- **`scripts/ci/plan_render.py --mode M --template T [--idea TEXT] [--shards 1-4] [--preview-seconds S] [--voices true|false] --out plan`:**
  - writes `plan/story.json`: the critic's story, which every later job compiles again;
  - writes `plan/plan.json`: `{mode, width, height, fps, duration, frames, full_frames, partial, title, shards: [{index, name, start_frame, end_frame, start, seconds}]}`;
  - with `GITHUB_OUTPUT`, also writes `matrix`, `frames`, `duration` and `shards`.
  Shards are contiguous, cover `0 … frames-1` once, and hold at least 2 s each. `start` and `seconds` are exact multiples of 1/fps.
- **Shard render:** `python scripts/render_video.py --mode M --story plan/story.json --start <start> --seconds <seconds> --name <name> --out shards`. It writes `shards/<name>.mp4` and `.json` (whose `render.start_frame` / `end_frame` must equal the plan).
- **`scripts/ci/join_shards.py --plan plan --shards shards --out output`:**
  - re-checks the shards;
  - mixes the soundtrack once and joins with `-c copy`;
  - writes `youtube_short.mp4`, `.json` and `validation.json`;
  - exits 1 on any problem.
- **`scripts/ci/summary.py --out output`:** writes the job summary and `::error::` annotations.
- **Artifact:** `youtube-shorts-video` holds `youtube_short.mp4`, `youtube_short.json`, `story.json`, `validation.json`, `render.log` (plus the agent board and contact sheet).

## 14. Cartoon puppet engine (C program)

The design is in [CARTOON_ENGINE_ARCHITECTURE.md](CARTOON_ENGINE_ARCHITECTURE.md),
the package format in [CHARACTER_ASSET_SCHEMA.md](CHARACTER_ASSET_SCHEMA.md), and
the names in `animation/cartoon/interfaces.py`. Never redefine those names: import
them. All coordinates are rig units (the director has already scaled the canvas),
and all angles use the rig convention (0 = down, +90 = screen right, 180 = up).

### 14.1 Determinism and state
- A frame's pixels depend only on (package, `Pose`, `DrawContext`). Nothing is
  stored between frames. Shards, retries and parallel workers render frames in
  any order.
- Motion history (springs, smears, view hysteresis) is read through
  `ctx.pose_at(t - k/fps)`, then `figure.solve()`. Windows are at most 0.6 s.
- Caches may hold only things that are the same for every frame: parsed SVG,
  baked `skia.Picture`s, the loaded package. Key them by the package path and
  the file modification time.

### 14.2 Module contracts
| Module (owner) | Contract |
|---|---|
| `animation/cartoon/svg_import.py` (C4) | `parse_svg(data: bytes, palette: dict[str, str], name: str) -> SvgArt`. `SvgArt.view_box: skia.Rect`; `SvgArt.shapes: list[Shape]`, where each shape has role (`fill`, `shade`, `highlight`, `ink`, `detail`), `path: skia.Path`, fill and stroke (palette key or None), `width`, `cap`, `join` and `opacity`. Anything outside the v1 subset raises `SvgSubsetError(name, element, reason)`. |
| `animation/cartoon/inkpaint.py` (C4) | `bake(art: SvgArt, palette: dict[str, str], style: dict) -> PartArt`. `PartArt.bounds: skia.Rect`. `PartArt.draw(canvas, frame: int, far: bool = False)` draws in the art's own coordinates. The line-boil variant is `(frame // 2) % 3` (`BOIL_HOLD` = 2, `BOIL_VARIANTS` = 3; boil 0 means a single variant). `far` applies `style.far_tint`. Elements are painted in SVG document order; the role only selects the treatment (taper and boil for `ink`). |
| `animation/cartoon/assets.py` (C2) | `load_character(path) -> CharacterPackage`. It validates the schema, the SVG subset, palette colours, pivots and chains, and raises `CartoonAssetError` listing every problem. `validate(path) -> list[str]`. `CharacterPackage.manifest: dict`; `CharacterPackage.art(view, kind, name) -> PartArt`, with kind one of `part`, `hand`, `eyes`, `brows`, `mouth` or `pupil`. |
| `animation/cartoon/puppet.py` (C2) | `CartoonCharacter(Character)`, built as `CartoonCharacter(package, design=None)`. `solve()` is inherited unchanged, with proportions from the package. `draw(canvas, pose, ctx=None)` works with `ctx=None` (no motion history: front hysteresis off, no springs or smears). `view_for(pose, ctx) -> (view, mirrored)`. `anchor(name, joints) -> (x, y)` for `head_top`, `mouth`, `l_grip`, `r_grip` and `feet`. Order inside `draw`: the view, then the parts in z order (with `secondary` offsets and `smear` stretches), the hands at `hand_z`, and the face at head z + 1. |
| `animation/cartoon/face.py` (C3) | `face_state(pose, ctx) -> FaceState(eyes, brows, mouth, pupil: (x, y))`, using names from `EYE_STATES`, `BROW_STATES`, `VISEMES` and `MOUTH_EXPRESSIONS`. Blinks (`pose.blink` above 0.5 means `closed`, above 0.2 means `half`) override the eye state. While speaking, the viseme overrides the expression mouth. `draw_face(canvas, package, view, state, frame)`: the canvas is already at the head pivot and turned with the head. |
| `animation/cartoon/lipsync.py` (C3) | `PHONEME_VISEME: dict[str, str]` covers every Kokoro en-us and en-gb phoneme. Stress and length marks and spaces map to "no change". `load_track(who, start, end, wav_path, text) -> LipSyncTrack` reads the sidecar; with no sidecar it builds a track from the WAV envelope and the text. `viseme_at(track, t) -> (viseme, openness 0..1)`: a mouth is held at least 2 frames (at 30 fps), and M/B/P always close fully for at least 1 frame. |
| `audio/phoneme_timing.py` (C3) | `synthesize_timed(kokoro, text, voice, speed, lang) -> (samples, rate, timings)` and `write_sidecar(wav_path, timings, meta)`, which writes `<wav stem>.phonemes.json` = `{"schema": "kokoro-phonemes/1", "voice", "speed", "lang", "text", "offset", "timings": [[phoneme, start, end], ...]}`, times in seconds from the start of the final WAV. `read_sidecar(wav_path) -> tuple[PhonemeTiming, ...] or None`. |
| `animation/cartoon/secondary.py` (C5) | `chain_angles(package, view, ctx, joints_at) -> dict[part, degrees]`. `joints_at(t)` returns solved joints. The springs are damped and clamped to `max_angle`. |
| `animation/cartoon/smear.py` (C5) | `smear_for(package, ctx, joints_at) -> dict[part, (stretch, angle)]`, with stretch between 1 and `smear.max_stretch`. It is empty below `smear.min_speed` or when smears are disabled. |
| `animation/cartoon/acting.py` (C5) | `hand_shapes(pose, ctx) -> (l_shape, r_shape)` from `HAND_SHAPES`. The default is `POSE_HAND_TO_SHAPE[pose.l_hand]`, otherwise `relaxed`. |
| `animation/cartoon/props_bridge.py` (C5) | `grip_point(figure, joints, side) -> (x, y)`: the hand art's `grip` transformed to rig units. The director uses it in place of the wrist for held props in cartoon style. |
| `shorts/director.py` (C6) | `Short(..., style="stick" or "cartoon")`. In cartoon style each cast member gets `CartoonCharacter(load_character("assets/cartoon/<id>"))`; a missing package falls back to `StickFigure` with the log line `[cartoon] no package for <name>; stick figure`. Each frame, every cartoon figure gets `DrawContext(t, fps, who, pose_at, speech, seed)`. |

### 14.3 First-commit stubs
So that C2 can call the other modules on day one, C3, C4 and C5 each land a first
commit with the signatures above, returning neutral defaults:

- C3: eyes `open`, brows `neutral`, mouth `rest`, and an empty track.
- C4: shapes drawn flat, with no taper and no boil.
- C5: no chain offsets, no smears, and the default hand shapes.

### 14.4 Errors
- A broken package (schema, subset, colours or missing files) raises
  `CartoonAssetError`, and the render fails loudly.
- Missing optional data degrades with a log line, never silently: no phoneme
  sidecar means envelope lip-sync, and a missing package means a stick figure
  (P1–P2 only).

