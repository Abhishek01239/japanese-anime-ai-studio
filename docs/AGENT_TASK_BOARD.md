# Agent task board

The orchestrator maintains this board (see `.claude/agents/master-orchestrator.md`).

Statuses: `NOT_STARTED` · `IN_PROGRESS` · `BLOCKED` · `REVIEW_REQUIRED` · `TESTING` · `COMPLETED`

The status column records reality only:
- `COMPLETED` needs passing tests or a validated render on a recorded commit.
- Commit is `—` until the work is committed.

Contract version: SHARED_INTERFACES 2.0. Development branch: `claude/optimistic-allen-b2d5fc`.

## Cartoon program (C): stickman to studio-style 2D cutout cartoon

Plan: [IMPLEMENTATION_ROADMAP.md](IMPLEMENTATION_ROADMAP.md). Design: [CARTOON_ENGINE_ARCHITECTURE.md](CARTOON_ENGINE_ARCHITECTURE.md). Contracts: [SHARED_INTERFACES §14](SHARED_INTERFACES.md), [CHARACTER_ASSET_SCHEMA.md](CHARACTER_ASSET_SCHEMA.md). Agent prompts: [CARTOON_AGENT_PROMPTS.md](CARTOON_AGENT_PROMPTS.md).

The C agents are numbered C0–C7 so they don't clash with the stickman program's Agents 0–8 below. File ownership for the C program is the table in CARTOON_ENGINE_ARCHITECTURE §4. Any edit to an old-program file still gets an X-row.

| # | Agent | Status of brief |
|---|---|---|
| C0 | Master Architect and Orchestrator | active |
| C1 | Character Artwork and SVG Assets | prompt written |
| C2 | Character Rigging and Animation | first deliverable in review |
| C3 | Facial Animation and Lip-Sync | first deliverable in review |
| C4 | Ink, Paint and Character Rendering | first deliverable in review |
| C5 | Secondary Motion, Acting and Props | first deliverable in review |
| C6 | Integration and Performance | first deliverable in review (C6a) |
| C7 | QA and Visual Quality Control | first review done: production NOT approved (see docs/qa/cartoon/C7_REVIEW.md) |

| ID | Task | Owner | Depends on | Status | Evidence / notes | Commit |
|---|---|---|---|---|---|---|
| C-P0 | Contracts: architecture, asset schema, roadmap, prompts, SHARED_INTERFACES 2.0 §14, `interfaces.py`, `character.schema.json`, interface tests | C0 | — | COMPLETED | `tests/test_cartoon_interfaces.py` 6 passed; whole suite green (see commit) | this commit |
| C1a | Max, front view: every part, 7 hands, face (7 eyes, 5 brows, 17 mouths), `character.json` (front art copied into the other views for now), `LICENSE.md`, ART_GUIDE | C1 | C-P0 | REVIEW_REQUIRED | Done with all three views at the user's request (C1b folded in). 149 SVGs from `scripts/cartoon/art/max.py`; `tests/test_cartoon_art.py` 301 passed; preview `scripts/cartoon/art/preview_sheet.py` (rig-assembled turnaround + poses). Awaiting gate G1 (user approves Max) | C1 commit |
| C4a | SVG subset importer, `PartArt` bake (tapered ink, boil, far tint), stub first | C4 | C-P0 | REVIEW_REQUIRED | `svg_import.py` (full v1 subset, `SvgSubsetError`, no DTDs), `inkpaint.py` (Bézier tapered ink with shadow-side weight, 3 boil drawings held 2 frames, cel shade, highlight fade, key-light glow on big fills, far tint and thinner far ink, Pictures + disk cache `.cache/cartoon_ink`). The loader picks it up automatically. `tests/test_cartoon_inkpaint.py` 36 passed. Whole Max at 1080x1920, one core: 17.35 ms/frame vs 9.92 ms flat SVG; the 6 ms target for 35 parts is not met (flat drawing alone is ~9 ms). Preview `scripts/cartoon/ink_preview.py`; details `docs/cartoon/INK_PAINT.md` | C4 commit |
| C3a | `phoneme_timing.py` sidecar, `PHONEME_VISEME`, `LipSyncTrack`, `viseme_at`, fallback; face stub | C3 | C-P0 | REVIEW_REQUIRED | Real Kokoro timings (`Kokoro.create_timed`) through `audio/phoneme_timing.py` (`synthesize_line`: same Kokoro instance, voice, speed and ffmpeg chain as `TTSEngine`, plus `<line>.phonemes.json`; onset check). `animation/cartoon/lipsync.py`: misaki IPA to 10 visemes (8 mouth families), merge, 2-frame hold, M/B/P kept, vowel priority, pauses, transition stretch, brow beats, multi-speaker `speech_for`, envelope fallback only with no sidecar. `tests/test_lipsync.py` 48 passed. The sidecar hook is not yet in `TTSEngine.synthesize` (C6a X-row) | C3 commit |
| C5a | Stubs: `secondary`, `smear`, `acting`, `props_bridge` (neutral defaults) | C5 | C-P0 | COMPLETED | Superseded: the full modules landed directly (C5b) | C5 commit |
| C7a | `docs/CARTOON_QA_PLAN.md`, probe skeleton, review-sheet tool | C7 | C-P0 | REVIEW_REQUIRED | `qa/cartoon_probes.py` (13 probes), `scripts/qa/cartoon_review.py` (review clips, 1080x1920 QA render, validation, 8 sheets), `tests/test_cartoon_qa.py` 8 passed, `docs/CARTOON_QA_PLAN.md` (severity, limits, gates G1-G5) | C7 commit |
| C2a | Loader and validator, `check_character.py`, `CartoonCharacter` front view (parts on bones, z order, hands, `anchor`) | C2 | C1a, C4a | REVIEW_REQUIRED | All three views done (C2b folded in). `assets.py` (validate, flat-art stand-in until C4's `inkpaint` lands), `puppet.py`, `views.py`, `motion.py` (`CartoonPerformer`: sit, throw, raise, turn, side-view squat; hair/cap/hand overlap springs), `check_character.py`; `tests/test_cartoon_rig.py` 33 passed; previews from `scripts/cartoon/rig_preview.py`. Found a rig2d bug for Agent 1: `Performer.pose` raises UnboundLocalError when a beat's `blend_in` > `MAX_BLEND` (0.7 s) | C2 commit |
| C3b | `face.py` on the front view: expressions, blink, pupils, visemes | C3 | C1a, C4a, C3a | REVIEW_REQUIRED | `animation/cartoon/face.py`: 9 expressions (neutral, happy, sad, angry, surprised, confused, scared, excited, suspicious; rig names aliased), blink override, squint, pupil look/bias/tremble, brow lift and speech beats, viseme over expression mouth; `puppet.py` draws through it. `tests/test_cartoon_face.py` 25 passed. Preview `scripts/cartoon/lipsync_preview.py` (10 s, voiced). No squint eye art: squint uses `half` | C3 commit |
| C6a | Director `style="cartoon"`, `DrawContext`, speech tracks, TTS sidecar hook (X-row), `--style` options (X-row), `preview_character.py`, `benchmark.py` | C6 | C2a, C3b | REVIEW_REQUIRED | `shorts/director.py`: `Short(style="stick"\|"cartoon")`; packaged cast become `CartoonCharacter` driven by C5's `ActingPerformer` (same beats; **contract row to add, C0**), others stay stick with the log line; `DrawContext` per figure and frame with the `LipSyncTrack` of the line being spoken; held props on `grip_point`; mouth anchor from the face. The sidecar hook is in the director (cartoon style calls `synthesize_line`), so `audio/tts_engine.py` is unchanged. Stick style byte-identical: 12 frame hashes before = after. `--style` on `render_video.py`, `run_agents.py`, `plan_render.py` and the workflow (X24-X26). `preview_character.py max`: 4 sheets plus a 10 s voiced clip (40 Kokoro phonemes, -14.1 LUFS, validate_render ok). `benchmark.py`: figure 14.95 ms (budget 12, **over**, C6c), 2-cartoon frame 1.67x stick (ok), load 0.12 s (ok). `tests/test_cartoon_integration.py` 12 passed. See `docs/cartoon/INTEGRATION.md` | C6a commit |
| C7b | Front-view prototype review: probes plus review sheets; C0 review | C7 | C6a | REVIEW_REQUIRED | Run early on C1-C5 output (C6a not started). `docs/qa/cartoon/C7_REVIEW.md`: G1 conditional, G2 rejected, G3 conditional, G4 rejected, G5 blocked. Re-review: Q2, Q3 and Q4 fixed (pickup plants the feet and ends with a settle step; loudness parses silence, X23; the preview has a -14.1 LUFS soundtrack and a 1080x1920 render that passes validate_render). G2 passes; still open: Q1 CRITICAL (C6: no cartoon production path); 8 MEDIUM, 4 LOW | C7 commit |
| C1b | Max `three_quarter` and `side` views | C1 | C7b | REVIEW_REQUIRED | Delivered with C1a (user asked for all three views at once); C7b review still due | C1 commit |
| C2b | View switching with dead band, mirroring, l/r art swap | C2 | C1b | REVIEW_REQUIRED | Delivered with C2a: hysteresis, cross-fade only while turning, local flip with l/r art and z swap | C2 commit |
| C3c | Face in every view | C3 | C1b | REVIEW_REQUIRED | Delivered with C3b: front, three-quarter and side draw from the package anchors (tested in all three) | C3 commit |
| C6b | Full Max preview (turnaround, turn-in-place, 20 s voiced acting clip, 1080p stills) and benchmark | C6 | C2b, C3c | NOT_STARTED | | — |
| C7c | Max review, then **gate G1: user approval** before any expansion | C7, C0 | C6b | NOT_STARTED | | — |
| C5b | Secondary chains, smears, hand acting, props bridge | C5 | G1 | REVIEW_REQUIRED | `secondary.py` (stateless springs: hair, cap, `clothing_*`, hands; inertia incl. stage move, gravity, flick, clamps), `smear.py` (arms/head/legs/turn, at most 3 frames in a row), `acting.py` (`hand_shapes`; `ActingPerformer`: notice, pause, react, take, pickup, inspect, drop, catch, gesture, carry; head overlap, forearm follow-through, settle, breath, saccades), `props_bridge.py` (`grip_point`, `PropTrack`: pickup, carry, drop, throw, catch, place, jiggle). `tests/test_cartoon_motion.py` 82 passed. 10 s scene `scripts/cartoon/acting_preview.py`: box held 0.0 units from the grip, 8/300 smear frames, 32.7 ms/frame at 1280x720. Max has no clothing layers: C1 to split a shirt hem / sleeves if wanted. Details `docs/cartoon/ACTING.md` | C5 commit |
| C4b | Ink polish: line weight by depth, shade and rim tuning | C4 | G1 | IN_PROGRESS | Far-side ink 0.85x and shadow-side line weight landed with C4a; rim light and boil strength still to set with C0 after G1 | C4 commit |
| C6c | Performance to the architecture §6 budget, shared bake cache | C6 | C5b | NOT_STARTED | | — |
| C7d | Motion probes (determinism, smear limits, grips in every view, frame budget), then **gate G2** (cookie_chase preview with cartoon Max) | C7, C0 | C5b, C6c | NOT_STARTED | | — |
| C1c | Zoe plus a parametric character template | C1 | G2 | NOT_STARTED | | — |
| C6d | `characters[].asset` story field (X-row, old Agent 2), whole cast in cartoon style | C6 | C1c | NOT_STARTED | | — |
| C7e | Cast checks, then **gate G3: user approval** | C7, C0 | C6d | NOT_STARTED | | — |
| C6e | Workflow `style` input (X-row, old Agent 6), Actions production render 1080×1920 / 30 fps / 1,800 frames, voiced | C6 | G3 | IN_PROGRESS | The `style` input is done with C6a (X26); the Actions production render is still to run | — |
| C7f | Release validation (`validate_render.py`, cartoon probes), then **gate G4** | C7, C0 | C6e | NOT_STARTED | | — |

## Agents

| # | Agent | Agent file | Status of brief |
|---|---|---|---|
| 0 | Master Orchestrator | `.claude/agents/master-orchestrator.md` | written |
| 1 | Animation Engineer | `.claude/agents/animation-engineer.md` | written |
| 2 | Story and Timeline Engineer | `.claude/agents/story-timeline-engineer.md` | written |
| 3 | Scene and Camera Engineer | `.claude/agents/scene-camera-engineer.md` | written |
| 4 | Audio Engineer | `.claude/agents/audio-engineer.md` | written |
| 5 | Rendering Engineer | `.claude/agents/rendering-engineer.md` | written |
| 6 | DevOps Engineer | `.claude/agents/devops-engineer.md` | written |
| 7 | QA Engineer | `.claude/agents/qa-engineer.md` | written |
| 8 | Integration Engineer | `.claude/agents/integration-engineer.md` | written |

## Tasks

| ID | Task | Owner | Depends on | Status | Evidence / notes | Commit |
|---|---|---|---|---|---|---|
| T00 | Repo audit and upgrade plan | 0 | — | REVIEW_REQUIRED | `docs/VIDEO_ENGINE_UPGRADE_PLAN.md` | df1759e |
| T01 | Architecture, contracts, task board | 0 | T00 | COMPLETED | `docs/AGENT_ARCHITECTURE.md`, `docs/SHARED_INTERFACES.md`, this file | df1759e |
| A01 | Easing, spring, smooth damp | 1 | — | REVIEW_REQUIRED | `animation/easing.py` | df1759e |
| A02 | Arm IK (two-bone) in the rig | 1 | A01 | REVIEW_REQUIRED | `animation/rig2d/ik.py`, `rig.py`; checked by hand: wrist within ~20 units of the target | df1759e |
| A03 | 22 animation states, transitions and blending | 1 | A01 | REVIEW_REQUIRED | `states.py`, `actions.py` | df1759e |
| A04 | Idle life, squash and stretch, tiptoe/sneak gaits, crouch for low targets | 1 | A03 | REVIEW_REQUIRED | `actions.py`, `gait.py` | df1759e |
| A05 | Fix torso lean direction (body leaned backward when walking) | 1 | — | REVIEW_REQUIRED | `rig.py`: `vec(180 − lean)`; seen fixed in frames | df1759e |
| S01 | 60 s timeline, event compiler, validation | 2 | — | REVIEW_REQUIRED | `shorts/timeline.py` | df1759e |
| S02 | Story templates (last_slice, gift_swap) | 2 | S01 | REVIEW_REQUIRED | `shorts/stories.py`; both compile to 55–60 s | df1759e |
| S03 | Extended schema and 60 s, 5-act Groq prompt | 2 | S01 | REVIEW_REQUIRED | `shorts/skit.py` | df1759e |
| C01 | 9-layer draw order, stage rules | 3 | — | REVIEW_REQUIRED | `shorts/layers.py` | df1759e |
| C02 | World props and interaction continuity | 3 | C01, A02 | REVIEW_REQUIRED | `shorts/props.py`, `shorts/choreo.py`; in frames, the slice goes box → hand → mouth → floor → hand | df1759e |
| C03 | Timeline camera, transitions, shakes, framing extents | 3 | S01 | REVIEW_REQUIRED | `shorts/camera.py`; last framing tweak (getting up beside a crouch) not yet re-rendered | df1759e |
| C04 | Comic VFX | 3 | S01 | REVIEW_REQUIRED | `shorts/effects.py` | df1759e |
| C05 | Animated captions and speech bubbles | 3 | S01 | REVIEW_REQUIRED | `shorts/captions.py` | df1759e |
| U01 | SFX manifest, library, fallback chain | 4 | — | REVIEW_REQUIRED | `assets/sfx/manifest.json`, `audio/sfx_library.py`; every sound is procedural (no CC0 files or sources configured) | df1759e |
| U02 | FFmpeg mixer: ducking, limiter, two-pass loudnorm | 4 | U01 | REVIEW_REQUIRED | `audio/shorts_mixer.py`; 60 s render measured −13.9 LUFS, TP −1.5 dBTP | df1759e |
| U03 | `assets/sfx/README.md` | 4 | U01 | REVIEW_REQUIRED | written by the docs helper | df1759e |
| R01 | Parallel batch renderer, retries, concat, mux | 5 | — | REVIEW_REQUIRED | `shorts/render.py`; production 1,800 frames in 80 s on 4 workers | df1759e |
| R02 | ffprobe validator and CLI scripts | 5 | R01 | REVIEW_REQUIRED | `shorts/validate.py`, `scripts/render_video.py`, `scripts/validate_video.py` | df1759e |
| R03 | Scheduler: usable CPUs (affinity, cgroup) capped by memory, batch plan proven to cover each frame once, progress with ETA, retries, dead-worker pool rebuild, cleanup on failure | 5 | R01 | TESTING | `shorts/render.py`; tests inject raised and crashed batches | a946076 |
| R04 | Frame validation: bookkeeping, per-segment ffprobe, PNG backend (`frame_%06d.png`) with numbering/size/integrity checks | 5 | R01 | TESTING | identical decoded pixels from 1 worker, 3 workers and the PNG backend | a946076 |
| R05 | Encoder and output checks: preview veryfast/23, production medium/20 High; audio range matches the video; `check()` adds AAC 48 kHz stereo, A/V drift ≤ 1.5 frames, MP4 container, tags | 5 | R02 | TESTING | 1 s full-size slice: 30 frames, High, 30/1, evenly spaced timestamps | a946076 |
| R06 | Partial renders and CLI options (`--start/--seconds/--backend/--batch-size/--max-memory-mb/--preset/--crf/--retries`) | 5 | R02 | TESTING | `scripts/render_video.py` | a946076 |
| R07 | Benchmarks, tests, docs | 5 | R03–R06 | TESTING | `scripts/benchmark_render.py`, `tests/test_renderer.py` (12 tests), `docs/RENDERING.md`; production 23.5 frames/s on 4 CPUs (2.8× sequential), whole video ≈ 85 s projected | a946076 |
| D01 | `generate-video.yml` workflow | 6 | R02 | REVIEW_REQUIRED | YAML parses; **never run on GitHub** | df1759e |
| D02 | `test.yml` installs pytest; `shorts.yml` uses production mode | 6 | — | REVIEW_REQUIRED | YAML parses; never run on GitHub | df1759e |
| Q01 | Engine test suite (animation, scene, audio, render) | 7 | all | TESTING | 54 new tests in `tests/test_engine_*.py`; full suite 151 passed, 1 skipped, 2 xfail (the bugs below) | df1759e |
| A06 | **Bug:** held slice jumped ~300 px in one frame at 50.63 s (chew → shock) | 1 | Q01 | COMPLETED | `_keep_hold` keeps carrying hands on their hold point; reach weights clamped; choreo keeps facing while eating and holds the prop while walking (**cross-ownership edit to Agent 3's `shorts/choreo.py`, approved by the orchestrator: three small changes, recorded here for Agent 3 to review**). Expected-failure marker removed; `test_slice_never_teleports` passes | bfc40c8 |
| A07 | Joint limit in two-bone IK (`min_angle`), interior angle helpers | 1 | A02 | TESTING | `ik.py`; `JointConstraintTest` | bfc40c8 |
| A08 | Transition blending scaled to limb travel, soft-start curve, smooth hold release and fade-in | 1 | A03 | TESTING | `actions.py`; `TransitionTest` (neighbouring states ≤ 260 units/frame) | bfc40c8 |
| A09 | Full-closure blinks, anticipation dips, head follow-through | 1 | A04 | TESTING | `actions.py`; `IdleLifeTest`, `PhysicsTest` | bfc40c8 |
| A10 | Animation tests, docs, agent brief, state showcase example | 1 | A07–A09 | TESTING | `tests/test_animation_rig.py` (18 tests), `docs/ANIMATION_ENGINE.md`, `animation/examples/state_showcase.json`: preview render 810 frames, validation OK | bfc40c8 |
| S04 | **Bug:** `validate()` raised TypeError on a non-numeric `seconds` instead of reporting it | 2 | Q01 | COMPLETED | `timeline._f()` safe numbers; the xfail on `test_non_numeric_duration_reported` removed and it passes | cceebb2 |
| S05 | Five-act 60 s structure with the sneaky subplot act; act aliases (twist → subplot); act order checked | 2 | S01 | TESTING | `timeline.ACTS`, `ACT_ALIASES`, `Timeline.acts`; all 3 templates land each act within 2.5 s of its window | cceebb2 |
| S06 | Event-driven timeline: actions (with resolved animation states), interactions, transitions, camera keys, `events()` with frame indices, `to_json()` | 2 | S05 | TESTING | sorted, deterministic (tested at 15 and 30 fps); pizza_heist gives 177 events | cceebb2 |
| S07 | Comic timing devices: anticipation, pause, hold, fast, delayed punchline, interrupt, callback; `pacing_report()` | 2 | S06 | TESTING | each device tested; `fit_duration` never shrinks holds or stretches fast beats; gift_swap retimed (monotonous-pacing warning gone) | cceebb2 |
| S08 | Word-level caption timing (`WordTiming`, per style, delayed punchline with `"on": "punchline"` sounds) | 2 | S06 | TESTING | "Whole." 51.99 s, "slice." 52.72 s with vine_boom; renderer reads `ev.words` (see X02) | cceebb2 |
| S09 | Story JSON Schema + full validation (negative times, durations, references, states, outside beat, simultaneous actions) and `scripts/validate_short_story.py` | 2 | S06 | TESTING | `shorts/story_schema.py`, `schemas/story.schema.json`; `jsonschema` added to requirements.txt; every rejection category tested | cceebb2 |
| S10 | Executable example `pizza_heist` (stolen slice, caught, exaggerated reaction) + tests + `docs/STORY_TIMELINE.md` | 2 | S05–S09 | TESTING | 59.74 s, 1,792 frames; local preview via run_agents: 896 frames, −14.3 LUFS, all workflow agents COMPLETED; `tests/test_story_timeline.py` 28 pass | cceebb2 |
| X02 | **Cross-owner edit (by Agent 2, in Agent 3's file):** `shorts/captions.py` draws words at their `ev.words` times; delayed words wait instead of stopping the reveal | 3 | S08 | COMPLETED | reviewed by Agent 3: kept as is; captions render in the scene graph's CAPTIONS layer | cceebb2 |
| X03 | **Cross-owner edit (by Agent 2, in Agent 1's files):** limb pops found by the motion check after retiming: jump arm swing eased (0.22 s up, 0.32 s down), fall flail fades in, `_align_fk` makes IK and FK agree during blends, blend length measures the carried prop, released IK fades early | 1 | S07 | REVIEW_REQUIRED | `animation/rig2d/actions.py`; motion check now passes on all 4 stories (worst 201–299 px/frame, limit 300); rig tests 18 pass | cceebb2 |
| X04 | **Orchestrator edits:** the critic runs `check_story` + `pacing_report`; an invalid `--story` file stops the run (exit 1); audio bed count fix; framing check skips the transition settle window | 0 | S09 | TESTING | `agents/team.py`; tested with a bad story file (exit 1, every problem listed) | cceebb2 |
| C06 | Scene graph: nodes with transform and opacity, world/screen space, strict layer order; frames built from it | 3 | C01 | TESTING | `shorts/scene_graph.py`, `Short.build_graph`; `tests/test_scene_camera.py` | dbc1bc2 |
| C07 | Animated background decorations (clock, TV, motes, clouds) on layer 1 | 3 | C06 | TESTING | `shorts/decor.py` | dbc1bc2 |
| C08 | Spatial layout: furniture obstacles, step-out after reaching, layout audit wired into the framing check | 3 | C01 | TESTING | `shorts/layers.py`, `shorts/choreo.py`, `shorts/spatial.py`; furniture overlap 783/1006/711 frames → 0 on the 3 templates | dbc1bc2 |
| C09 | Prop metadata (PropSpec, grip points), verbs, move tween, lift, consume when eaten up | 3 | C02 | TESTING | `shorts/props.py`; slice now consumed in last_slice and pizza_heist | dbc1bc2 |
| C10 | Camera keyframes, micro shake, face protection, distance-aware smooth transitions, keyframe export | 3 | C03 | TESTING | `shorts/camera.py` | dbc1bc2 |
| C11 | VFX layers (front / behind / screen) and per-effect scale, rotation, opacity from stories | 3 | C04, X05 | TESTING | `shorts/effects.py` | dbc1bc2 |
| C12 | Example scene + script (reach, grab, hold, chew, crumbs, shock, zooms, comic VFX) | 3 | C06–C11 | TESTING | `shorts/examples/pizza_table_scene.json`, `scripts/scene_example.py`; preview rendered (349 frames, 23.25 s) | dbc1bc2 |
| X05 | **Cross-owner edit (by Agent 3, in Agent 2's files):** `VfxEvent.layer`; `_clean` and the schema keep a VFX `anchor, layer, scale, rotation, opacity` | 2 | C11 | REVIEW_REQUIRED | `shorts/timeline.py`, `shorts/skit.py`, `shorts/story_schema.py`, `schemas/story.schema.json` (regenerated) | dbc1bc2 |
| U04 | **Bug fix:** music went silent after the last ducking sound (sidechain ended with its key) | 4 | U02 | TESTING | `audio/shorts_mixer.py`: full-length silent key base; regression test; last_slice had 10 silent stretches, now none | 5269ccf |
| U05 | Manifest v2 (delay, duck, category, source, mix block), strict validation, `validate/missing/fetch/generate/attribution`, `scripts/sfx_assets.py`, `ATTRIBUTION.md` | 4 | U01 | TESTING | `assets/sfx/manifest.json`, `audio/sfx_library.py`; 28 events, all procedural, validate OK | 5269ccf |
| U06 | Mixer: configurable ducking keyed by important sounds only with a capped depth, bed volume automation, per-event delay, stems | 4 | U02 | TESTING | `audio/shorts_mixer.py`; measured duck 8.5 dB median (cap 9), automation within 0.6 dB | 5269ccf |
| U07 | Mastering that reaches the target: linear loudnorm or gain + 4× oversampled true-peak limiter, verified | 4 | U02 | TESTING | example went −15.4 → −14.1 LUFS; templates −14.0 / −14.0 / −13.9 LUFS, TP ≤ −1.8 dBTP | 5269ccf |
| U08 | Timeline cue engine: footsteps on foot plants, actions, prop events, VFX, punchlines; one rule table | 4 | S01, C09 | TESTING | `audio/cues.py`; 13–22 automatic cues per story; steps verified on planted feet | 5269ccf |
| U09 | Example audio mix and measured report; tests; docs | 4 | U04–U08 | TESTING | `scripts/audio_example.py`, `audio/analysis.py`, `tests/test_audio_pipeline.py` (23 pass), `docs/AUDIO.md`; sync error ≤ 2.5 ms | 5269ccf |
| X06 | **Cross-owner edit (by Agent 4, in Agent 3/8's file):** `Short(auto_cues=True)` appends audio cues and their camera shakes; `soundtrack()` uses the manifest mix block and can write stems | 3 | U08 | REVIEW_REQUIRED | `shorts/director.py` | 5269ccf |
| X07 | **Cross-owner edit (by Agent 4, in the orchestrator's file):** the workflow audio check runs `SfxLibrary.validate()` and reports automatic cues | 0 | U05 | REVIEW_REQUIRED | `agents/team.py` | 5269ccf |
| A11 | Sit pose (characters at a table stand today) | 1 | — | NOT_STARTED | requested by Agent 2 for table scenes | — |
| D03 | `generate-video.yml` v2: plan job (frozen story), single-runner render or shards matrix + join, preview_seconds, voices, summaries, debug artifacts, timeouts on every job | 6 | R03–R07 | TESTING | actionlint + shellcheck clean; sharded path simulated with the same commands (896 frames, −14.1 LUFS); **not yet run on GitHub** (file not on main, so it cannot be dispatched) | 9861042 |
| D04 | Shared setup action: hash-locked `requirements/render.lock` (CPython 3.11), FFmpeg version/encoder/filter checks, import check, disk check; pip cache keyed on the lock | 6 | — | TESTING | lock installs with `--require-hashes` in a fresh 3.11 venv; 52 tests pass there | 9861042 |
| D05 | Security: every action pinned to a commit SHA, `persist-credentials: false`, inputs via env only (fixed injection in `anime.yml` and `resume.yml`), Groq key scoped to one step | 6 | — | TESTING | `tests/test_workflows.py` enforces it | 9861042 |
| D06 | CI scripts `scripts/ci/plan_render.py`, `join_shards.py`, `summary.py`; tests; `docs/DEVOPS.md` | 6 | D03 | TESTING | `tests/test_workflows.py` (11 tests, incl. a plan → 2 shards → join round trip) | 9861042 |
| X08 | **Cross-owner edit (by Agent 6, in Agent 5's file):** `_batches` folds a final batch shorter than `MIN_TAIL` frames into the previous one (a 1–7 frame segment has no B-frame delay; joined, ffprobe reported 13.75 fps instead of 15) | 5 | R03 | REVIEW_REQUIRED | `shorts/render.py`, test in `tests/test_renderer.py` | 9861042 |
| X09 | **For Agent 2/8:** the compiled `story.json` (`short.skit`) written by `run_agents.py` / `render_video.py` does not always validate when loaded again (a sound moved onto a delayed punchline can land past its beat's end); the CI plan works around it by freezing the critic's story | 2 | — | TESTING | not reproduced on the 3 templates after the timing fixes; guarded by `test_compiled_story_round_trips` | e5e8374 |
| Q01 | **Defect for Agent 1 (MEDIUM):** limbs snap in one frame (9–14 per template), mostly when foot IK engages/releases and when an elbow flips its bend side in a turn; see `docs/QA_REPORT.md` | 1 | — | FIXED (X10, X11) | `scripts/qa/run_probes.py` "no joint pops"; strict xfail `test_no_joint_pops` | a13f091 |
| Q02 | **Defect for Agent 3 (HIGH, blocks release):** last_slice 35.87–35.90 s the camera jumps 785 px to another framing for 2 frames inside a smooth wide shot (focus walking off stage) | 3 | — | FIXED (X12) | `camera.at()` frames 1075–1078; seen in the production MP4; strict xfail `test_camera_smooth` | a13f091 |
| Q03 | **Defect for Agent 3 (MEDIUM):** "smooth" transitions move 130–230 px per frame | 3 | — | FIXED (X13) | probe "smooth camera" | a13f091 |
| Q04 | **Defect for Agent 3 (LOW):** head VFX "!" drawn over the caption (last_slice 4.0 s) | 3 | — | TODO | production frames 119–123 | a13f091 |
| Q05 | **Defect for Agent 3 (LOW):** caption wraps one orphan word (gift_swap opening) | 3 | — | TODO | preview contact sheet | a13f091 |
| X10 | **Cross-owner edit (by Agent 8, in Agent 1's files):** `Pose.feet_w` blends legs between planted feet and posed angles (knee bends on the way); `FEET_BLEND` 0.3 s; talk gestures from the resting arm; reach FK aligned after blends | 1 | Q01 | REVIEW_REQUIRED | `animation/rig2d/rig.py`, `actions.py`; rig tests 18 pass; joint pops 0 on 3 templates | e5e8374 |
| X11 | **Cross-owner edit (by Agent 8, in Agent 1's file):** arm IK swings the elbow between its two answers (`ELBOW_SWAP`) instead of flipping | 1 | Q01 | REVIEW_REQUIRED | `animation/rig2d/rig.py`; `test_arm_ik_elbow_never_flips` | e5e8374 |
| X12 | **Cross-owner edit (by Agent 8, in Agent 3's file):** wide shots glide (`REFRAME` 0.8 s) when the on-stage cast changes | 3 | Q02 | REVIEW_REQUIRED | `shorts/camera.py`; `test_camera_never_jumps_inside_a_shot` | e5e8374 |
| X13 | **Cross-owner edit (by Agent 8, in Agent 3's file + own director):** zoom-aware smooth duration (`SMOOTH_MAX` 1.3, ≤ 0.7 × shot); director eases framing widths between beats (`EXTENT_BLEND` 0.4 s) | 3 | Q03 | REVIEW_REQUIRED | `shorts/camera.py`, `shorts/director.py`; smooth camera ≤ 133 px/frame | e5e8374 |
| X14 | **Cross-owner edit (by Agent 8, in QA's files):** camera probe limit = contract 4,000 px/s; blending foot not "planted"; off-stage joints ignored; strict xfails removed | 7 | Q01–Q03 | REVIEW_REQUIRED | `qa/probes.py`, `tests/test_qa_release.py` | e5e8374 |
| X15 | **Cross-owner edit (by Agent 8, in Agent 2's file):** `fit_duration` ends with `_trim_to`: a leftover of at most 2 % (rounding to 3 decimals) is shared among beats with slack, never holds or voice time; with Kokoro voices last_slice was 60.01 s and the GitHub run stopped (run 51316418636) | 2 | — | REVIEW_REQUIRED | `shorts/timeline.py`; `test_voiced_story_fits_production_length`, `test_fit_duration_trims_rounding_leftover`; voiced last_slice now 1,800 frames, 7/7 lines spoken | 5127699 |
| X16 | **Cross-owner edit (by Agent 8, in Agent 1's files):** turnaround pops fixed: knee fold blends over \|turn\| 0.1–0.3, `_ik_legs` blends the two mirrored IK answers (`TURN_LEGS` 0.25, `_bend_lerp`), arm IK swaps the elbow through a straight arm (`ELBOW_SWAP` 140), blends last ≥ \|Δturn\|/`TURN_SPEED`, carried hand dips while turning (`HOLD_DIP`), free-arm hold fade runs its full length | 1 | — | REVIEW_REQUIRED | `animation/rig2d/rig.py`, `actions.py`; probes: no joint pops on all 4 templates | this commit |
| X17 | **Cross-owner edit (by Agent 8, in Agent 3's files):** camera `_tidy` (no half-cut neighbours: two-shot or slide, once per shot); bubbles 58 px, 640 px wrap, whole line at once; new `cookie` prop with bites | 3 | — | REVIEW_REQUIRED | `shorts/camera.py`, `captions.py`, `props.py`; `tests/test_scene_camera.py` passes | this commit |
| X18 | **Cross-owner edit (by Agent 8, in Agent 2's files):** new action story `cookie_chase` (chase across and off the stage, trick, fall, eat, callbacks); `cookie` in `WORLD_PROPS`; schema regenerated; `fit_duration` always lands on the target; full-length previews fitted like production | 2 | — | REVIEW_REQUIRED | `shorts/stories.py`, `skit.py`, `timeline.py`, `schemas/story.schema.json`; five-act and layout tests pass | this commit |
| X19 | **Cross-owner edit (by Agent 8, in Agent 4's file):** livelier Kokoro delivery: emotion speeds 0.88–1.12 (cap 1.18 kept) | 4 | — | REVIEW_REQUIRED | `audio/tts_engine.py`; `tests/test_audio_quality.py` passes | this commit |
| X20 | **Cross-owner edit (by Agent 8, in QA's files):** overlap probe skips frames where a character is off stage; probe runner covers `cookie_chase` | QA | — | REVIEW_REQUIRED | `qa/probes.py`, `scripts/qa/run_probes.py`; all probes pass, 4 templates | this commit |
| X21 | **Cross-owner edit (by Agent 8, in Agent 6's files):** `cookie_chase` added to the workflow's template choices (now the default) and to the planner allow-list; DEVOPS table updated | 6 | — | REVIEW_REQUIRED | `.github/workflows/generate-video.yml`, `scripts/ci/plan_render.py`, `docs/DEVOPS.md`; actionlint clean; seam test `test_every_story_template_can_be_rendered_from_actions` | this commit |
| X22 | **Cross-owner edit (by C5, in C2's file):** `animation/cartoon/puppet.py` calls `secondary.chain_angles` and `smear.smear_for` once per frame (`motion_state`), applies smears to parts, hands, face and the whole figure; `draw_hand` uses the same. Bug fix: `part_matrix(extra)` rotated un-flipped parts the wrong way (overlap led the bone on right-facing shots); `extra` is now rig degrees either way | C2 | C5b | REVIEW_REQUIRED | cartoon rig, face, art, ink and motion tests pass | C5 commit |
| X23 | **Cross-owner edit (fixing C7 finding Q3, in Agent 4's file):** `audio/shorts_mixer.loudness` parses `-inf` (digital silence) instead of crashing, and names the missing field if ebur128 changes its summary. `validate_render.py` unchanged | 4 | C7b | REVIEW_REQUIRED | `tests/test_audio_pipeline.py::test_loudness_of_digital_silence` | C7 fixes commit |
| X24 | **Cross-owner edit (by C6, in the orchestrator's files):** `scripts/run_agents.py --style stick\|cartoon` (default stick), passed through `agents/team.run_team(style=)` to `Short` | 0 | C6a | REVIEW_REQUIRED | `tests/test_cartoon_integration.py::test_style_option_on_every_entry_point`; workflow agent tests pass | C6a commit |
| X25 | **Cross-owner edit (by C6, in Agent 5's file):** `scripts/render_video.py --style stick\|cartoon` (default stick) passed to `Short` | 5 | C6a | REVIEW_REQUIRED | `test_render_video_passes_the_style` | C6a commit |
| X26 | **Cross-owner edit (by C6, in Agent 6's files):** workflow input `style` (choice stick/cartoon, default stick) in env `STYLE`, passed as `--style "$STYLE"` to the planner, the partial preview, the team render and every shard; `plan_render.py --style` (recorded in `plan.json`) | 6 | C6a | REVIEW_REQUIRED | `.github/workflows/generate-video.yml`, `scripts/ci/plan_render.py`; `tests/test_workflows.py` and `test_style_option_on_every_entry_point` pass | C6a commit |
| I03 | Integration review and seam tests: story round trip, timeline → every module, coordinates, leg/elbow/camera/extent continuity | 8 | all | DONE | `tests/test_integration_release.py` 14 pass | e5e8374 |
| Q06 | QA: independent probes `qa/probes.py`, `scripts/qa/run_probes.py`, FFprobe/FFmpeg validator `scripts/qa/validate_render.py`, `tests/test_qa_release.py`, `docs/QA_TEST_PLAN.md`, `docs/QA_REPORT.md` + `docs/qa/` reports, brief | 7 | — | DONE | 59 pass + 6 strict xfails; production render validated (1,800 frames, −14.0 LUFS, −1.7 dBTP, sync ≤17 ms); release **not approved** (Q02) | a13f091 |
| I01 | Director rewrite composing all modules | 8 | A*, S*, C*, U*, R01 | REVIEW_REQUIRED | `shorts/director.py`; `make_short.py --mode` | df1759e |
| I02 | AGENTS.md / README.md / plan status | 8 | I01 | REVIEW_REQUIRED | written by the docs helper; mentions agent files not written yet | df1759e |
| W01 | Free workflow agent team: Groq writer + critic loop, parallel motion/scene/audio checks, render, QA, board on the job summary; wired into `generate-video.yml` and `shorts.yml` | 0 | all | TESTING | `agents/`, `scripts/run_agents.py`, `tests/test_workflow_agents.py` (7 pass, Groq stubbed); local preview runs OK (last_slice 900 frames −13.9 LUFS; fallback gift_swap 885 frames −14.0 LUFS). **Real Groq calls and the GitHub run not yet tried** | — |
| REL1 | Freeze commit, run the full suite, preview, QA, production render, validate, deliver | 8 | all | DONE (artifact upload waits for merge to `main`) | frozen `e5e8374`; 362 pass; 3 previews + production pass validation; `docs/FINAL_RELEASE_REPORT.md` | e5e8374 |

## Renders so far

Release renders (commit `e5e8374`) are in `docs/FINAL_RELEASE_REPORT.md`. The older ones below used uncommitted code:

| What | Result |
|---|---|
| Preview, last_slice | 540×960, 15 fps, 900 frames, 60.0 s, h264 + aac, −13.9 LUFS, TP −1.5 dBTP, faststart, validation OK, 21 s wall clock |
| Production, last_slice | 1080×1920, 30 fps, 1,800 frames, 60.0 s, h264 yuv420p + aac 48 kHz, −13.9 LUFS, TP −1.5 dBTP, faststart, validation OK, 80 s wall clock |

## Deliverable reports

(Agents paste their reports here, using the template in `AGENT_ARCHITECTURE.md`.)

### Agent 2: Story and Timeline Architect

- **Built:** five-act 60 s structure with the sneaky subplot; event-driven timeline with exact frames; seven comic timing devices; word-level captions; JSON Schema plus semantic validation; the `pizza_heist` example; `scripts/validate_short_story.py`; `docs/STORY_TIMELINE.md`; brief `.claude/agents/story-timeline-engineer.md`.
- **Contract:** SHARED_INTERFACES 1.1 → 1.2 (old act names still accepted).
- **Evidence:** `tests/test_story_timeline.py` 28 pass; full suite passes; local previews of all 3 templates and the state showcase pass every workflow agent (motion, framing, audio, QA).
- **Outside my files:** X02 (captions), X03 (rig limb pops the motion check found), X04 (workflow critic). Each is listed for its owner to review.
- **Not done:** real Groq stories are untested; no sit pose (A11). (The half-eaten slice was fixed by Agent 3, C09.)

### Agent 3: Scene and Camera Engineer

- **Built:** scene graph with strict layer order (C06); animated decor (C07); collision-aware layout and the layout audit (C08); prop metadata and verbs (C09); camera keyframes, micro shake, face protection, distance-aware transitions (C10); VFX layers and story transforms (C11); the example scene (C12); `docs/SCENE_CAMERA.md`; brief `.claude/agents/scene-camera-engineer.md`.
- **Contract:** SHARED_INTERFACES 1.2 → 1.3.
- **Evidence:** `tests/test_scene_camera.py` 31 pass; full suite passes; local previews of all 3 templates and the state showcase pass every workflow agent; layout audit: 0 furniture-overlap frames (was 783 / 1006 / 711), min gap 483–515 px, feet within 12 px of the floor.
- **Outside my files:** X05 (timeline / skit / schema VFX fields), listed for Agent 2. Reviewed X02 (captions).
- **Not done:** no sit pose (A11); the audit samples at 10 fps.

### Agent 4: Audio Engineer and FFmpeg Sound Designer

- **Built:** manifest v2 with strict validation, asset validator, CC0-only fetch, procedural fallback generation and attribution (U05); configurable ducking, automation, delays, stems (U06); mastering that reliably reaches −14 LUFS (U07); timeline cue engine (U08); example mix with a measured report, tests and docs (U09); brief `.claude/agents/audio-engineer.md`.
- **Fixed:** the music stopped after the last ducking sound in every earlier render (U04).
- **Contract:** SHARED_INTERFACES 1.3 → 1.4.
- **Evidence:** `tests/test_audio_pipeline.py` 23 pass; full suite passes; local previews of all 3 templates and the state showcase pass every workflow agent (final AAC −13.9 to −14.1 LUFS).
- **Outside my files:** X06 (director wiring), X07 (workflow audio check).
- **Not done:** no CC0 recordings or download sources configured (every sound is procedural); cue offsets are per-action constants, not measured from the pose.

### Agent 5: Video Rendering and Performance Engineer

- **Built:** CPU- and memory-aware scheduler with a proven batch plan, retries and dead-worker recovery (R03); frame/segment/PNG validation (R04); preview fast encode and stricter MP4 checks (R05); partial renders and CLI options (R06); benchmark script, tests and docs (R07); brief `.claude/agents/rendering-engineer.md`.
- **Contract:** SHARED_INTERFACES 1.4 → 1.5 (additive; old calls unchanged).
- **Evidence:** `tests/test_renderer.py` 12 pass and `tests/test_engine_render.py` 3 pass; full suite passes; benchmark (4 CPUs, 1080×1920): draw 80 ms/frame, sequential 8.4 frames/s, 4 workers 23.5 frames/s, mux 0.26 s per 4 s, encoder 140 MB per 1-thread process.
- **Outside my files:** none.
- **Not done:** no complete 1,800-frame production render (waits for integration approval, as the brief asks); memory estimate calibrated on one story.

### Agent 7: QA and Video Quality Engineer

- **Built:** independent probes over the built Short (`qa/probes.py`: bone lengths, joint pops, frozen, foot slide, floor contact, blinks, breathing, z-order, held props, prop continuity, overlap, framing, camera speed, story structure, event frames, references, captions, sound-in-beat); `scripts/qa/run_probes.py`; `scripts/qa/validate_render.py` (ffprobe + every frame decoded + R128 + clipping + silences + measured sound onsets); `tests/test_qa_release.py`; `docs/QA_TEST_PLAN.md`; `docs/QA_REPORT.md` with `docs/qa/` reports; brief `.claude/agents/qa-engineer.md`.
- **Evidence:** production render last_slice validated (1080×1920, 30 fps, 1,800 frames, H.264 High yuv420p, AAC 48 kHz, faststart, −14.0 LUFS, −1.7 dBTP, 0 clipped, worst sound onset 17 ms); pizza_heist and gift_swap previews validated; frames inspected by eye; full suite passes.
- **Defects filed:** Q01 (Agent 1), Q02–Q05 (Agent 3); X09 still open (Agent 2). No other agent's file was edited.
- **Release:** **not approved**: Q02 (HIGH) is open.

### Agent 6: GitHub Actions and DevOps Engineer

- **Built:** `generate-video.yml` v2 with a plan job, a single-runner path and a shards matrix + join path (D03); shared setup action with hash-locked dependencies and FFmpeg/import/disk checks (D04); SHA pins, least privilege, env-only inputs (D05); CI scripts, tests and docs (D06); brief `.claude/agents/devops-engineer.md`.
- **Contract:** SHARED_INTERFACES 1.5 → 1.6 (§13 CI interface).
- **Evidence:** actionlint 1.7.12 + shellcheck: no findings on all 6 workflows; `tests/test_workflows.py` 11 pass; full suite passes; lock verified on CPython 3.11; sharded preview simulated end to end.
- **Outside my files:** X08 (renderer tail batch fix); X09 reported to Agent 2.
- **Not done:** no GitHub-hosted run of `generate-video.yml` or `shorts.yml` (they are not on main, so GitHub cannot dispatch them yet); `test.yml` runs on this branch's pushes.

### Agent 8: Senior Integration and Release Engineer

- **Built:** integration review of Agents 1–7; fixes for the release blockers at the module seams (X10–X14); seam tests `tests/test_integration_release.py`; release run; `docs/FINAL_RELEASE_REPORT.md`; brief `.claude/agents/integration-engineer.md`.
- **Contract:** SHARED_INTERFACES 1.6 → 1.7.
- **Evidence:** frozen commit `e5e8374`; full suite 362 passed, 1 skipped; probes 19/19 on 3 templates; 3 previews and the production MP4 pass `validate_render.py` (1,800 frames, 1080×1920, 30 fps, −14.0 LUFS, −1.7 dBTP, sync ≤ 17 ms).
- **Outside my files:** X10, X11 (Agent 1), X12, X13 (Agent 3), X14 (QA). Each waits for its owner's review.
- **Not done:** the GitHub Actions artifact (the workflow can only be dispatched after a merge to `main`, which the owner must approve); Q04, Q05 (LOW) stay open.
