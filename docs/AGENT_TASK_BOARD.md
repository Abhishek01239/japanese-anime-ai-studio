# Agent task board

The orchestrator maintains this board (see `.claude/agents/master-orchestrator.md`).

Statuses: `NOT_STARTED` · `IN_PROGRESS` · `BLOCKED` · `REVIEW_REQUIRED` · `TESTING` · `COMPLETED`

The status column records reality only:
- `COMPLETED` needs passing tests or a validated render on a recorded commit.
- Commit is `—` until the work is committed.

Contract version: SHARED_INTERFACES 1.1. Development branch: `claude/optimistic-allen-b2d5fc`.

## Agents

| # | Agent | Agent file | Status of brief |
|---|---|---|---|
| 0 | Master Orchestrator | `.claude/agents/master-orchestrator.md` | written |
| 1 | Animation Engineer | `.claude/agents/animation-engineer.md` | written |
| 2 | Story and Timeline Engineer | `.claude/agents/story-timeline-engineer.md` | waiting for the user's prompt |
| 3 | Scene and Camera Engineer | `.claude/agents/scene-camera-engineer.md` | waiting for the user's prompt |
| 4 | Audio Engineer | `.claude/agents/audio-engineer.md` | waiting for the user's prompt |
| 5 | Rendering Engineer | `.claude/agents/rendering-engineer.md` | waiting for the user's prompt |
| 6 | DevOps Engineer | `.claude/agents/devops-engineer.md` | waiting for the user's prompt |
| 7 | QA Engineer | `.claude/agents/qa-engineer.md` | waiting for the user's prompt |
| 8 | Integration Engineer | `.claude/agents/integration-engineer.md` | waiting for the user's prompt |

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
| S02 | Story templates (last_slice, gift_swap) | 2 | S01 | REVIEW_REQUIRED | `shorts/stories.py`; both compile to 60.0 s | df1759e |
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
| D01 | `generate-video.yml` workflow | 6 | R02 | REVIEW_REQUIRED | YAML parses; **never run on GitHub** | df1759e |
| D02 | `test.yml` installs pytest; `shorts.yml` uses production mode | 6 | — | REVIEW_REQUIRED | YAML parses; never run on GitHub | df1759e |
| Q01 | Engine test suite (animation, scene, audio, render) | 7 | all | TESTING | 54 new tests in `tests/test_engine_*.py`; full suite 151 passed, 1 skipped, 2 xfail (the bugs below) | df1759e |
| A06 | **Bug:** held slice jumped ~300 px in one frame at 50.63 s (chew → shock) | 1 | Q01 | COMPLETED | `_keep_hold` keeps carrying hands on their hold point; reach weights clamped; choreo keeps facing while eating and holds the prop while walking (**cross-ownership edit to Agent 3's `shorts/choreo.py`, approved by the orchestrator: three small changes, recorded here for Agent 3 to review**). Expected-failure marker removed; `test_slice_never_teleports` passes | bfc40c8 |
| A07 | Joint limit in two-bone IK (`min_angle`), interior angle helpers | 1 | A02 | TESTING | `ik.py`; `JointConstraintTest` | bfc40c8 |
| A08 | Transition blending scaled to limb travel, soft-start curve, smooth hold release and fade-in | 1 | A03 | TESTING | `actions.py`; `TransitionTest` (neighbouring states ≤ 260 units/frame) | bfc40c8 |
| A09 | Full-closure blinks, anticipation dips, head follow-through | 1 | A04 | TESTING | `actions.py`; `IdleLifeTest`, `PhysicsTest` | bfc40c8 |
| A10 | Animation tests, docs, agent brief, state showcase example | 1 | A07–A09 | TESTING | `tests/test_animation_rig.py` (18 tests), `docs/ANIMATION_ENGINE.md`, `animation/examples/state_showcase.json`: preview render 810 frames, validation OK | bfc40c8 |
| S04 | **Bug:** `validate()` raises TypeError on a non-numeric `seconds` (timeline.py ~253) instead of reporting it | 2 | Q01 | NOT_STARTED | xfail `test_engine_scene.py::TimelineValidationTest::test_non_numeric_duration_reported` | — |
| I01 | Director rewrite composing all modules | 8 | A*, S*, C*, U*, R01 | REVIEW_REQUIRED | `shorts/director.py`; `make_short.py --mode` | df1759e |
| I02 | AGENTS.md / README.md / plan status | 8 | I01 | REVIEW_REQUIRED | written by the docs helper; mentions agent files not written yet | df1759e |
| W01 | Free workflow agent team: Groq writer + critic loop, parallel motion/scene/audio checks, render, QA, board on the job summary; wired into `generate-video.yml` and `shorts.yml` | 0 | all | TESTING | `agents/`, `scripts/run_agents.py`, `tests/test_workflow_agents.py` (7 pass, Groq stubbed); local preview runs OK (last_slice 900 frames −13.9 LUFS; fallback gift_swap 885 frames −14.0 LUFS). **Real Groq calls and the GitHub run not yet tried** | — |
| REL1 | Freeze commit, run the full suite, preview, QA, production render, validate, deliver | 0 | all | NOT_STARTED | the local renders so far used uncommitted code, so they don't count as a release | — |

## Renders so far (uncommitted working tree, not a release)

| What | Result |
|---|---|
| Preview, last_slice | 540×960, 15 fps, 900 frames, 60.0 s, h264 + aac, −13.9 LUFS, TP −1.5 dBTP, faststart, validation OK, 21 s wall clock |
| Production, last_slice | 1080×1920, 30 fps, 1,800 frames, 60.0 s, h264 yuv420p + aac 48 kHz, −13.9 LUFS, TP −1.5 dBTP, faststart, validation OK, 80 s wall clock |

## Deliverable reports

(Agents paste their reports here, using the template in `AGENT_ARCHITECTURE.md`.)
