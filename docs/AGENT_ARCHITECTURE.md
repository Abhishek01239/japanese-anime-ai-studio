# Agent architecture

How the AI agent team builds and maintains the 60-second stickman Shorts
engine. The orchestrator's brief is `.claude/agents/master-orchestrator.md`.
The shared contracts are in `docs/SHARED_INTERFACES.md`. Live task status
is on `docs/AGENT_TASK_BOARD.md`.

## Team

```
                         ┌──────────────────────────┐
                         │ 0 Master Orchestrator    │  architecture, contracts,
                         │   (docs/, task board)    │  delegation, acceptance
                         └────────────┬─────────────┘
        ┌──────────────┬──────────────┼──────────────┬──────────────┐
        ▼              ▼              ▼              ▼              ▼
 1 Animation    2 Story &       3 Scene &       4 Audio        6 DevOps
   Engineer       Timeline        Camera          Engineer       Engineer
        │              │              │              │              │
        └──────────────┴──────┬───────┴──────────────┘              │
                              ▼                                     │
                     8 Integration Engineer  ◄──────────────────────┘
                     (director, entry points)
                              │
                              ▼
                     5 Rendering Engineer ──► 7 QA Engineer ──► orchestrator sign-off
```

## Two teams, one set of roles

| | Claude Code agents | Workflow agents |
|---|---|---|
| Where | `.claude/agents/*.md`, used by Claude Code on this repo | `agents/` (Python), run by `scripts/run_agents.py` in GitHub Actions |
| Job | change and improve the code | make each video and check it |
| Cost | the person's Claude Code plan | free: Python plus the free Groq API (optional) |
| Link | write the briefs | load the same briefs as LLM system prompts |

Workflow pipeline: story writer → story critic (revise loop) → integration →
animation ∥ scene & camera ∥ audio checks → rendering → QA → orchestrator.
`agents/`, `scripts/run_agents.py` and `tests/test_workflow_agents.py` are
owned by the orchestrator (0).

## Ownership

Each file has exactly one owner. Other agents may read it, code against its
contract and propose changes on the board, but they do not edit it.

| Agent | Owns (writes) | Main contract it provides |
|---|---|---|
| 0 Orchestrator | `docs/VIDEO_ENGINE_UPGRADE_PLAN.md`, `docs/AGENT_ARCHITECTURE.md`, `docs/SHARED_INTERFACES.md`, `docs/AGENT_TASK_BOARD.md`, `.claude/agents/*.md` | all contracts, versioning |
| 1 Animation | `animation/easing.py`, `animation/rig2d/rig.py`, `ik.py`, `gait.py`, `actions.py`, `states.py`, `stick.py`, `design.py` | `Pose`, `Beat`, `Performer.pose / x_at / squash_at`, easing names |
| 2 Story & Timeline | `shorts/timeline.py`, `shorts/stories.py`, `shorts/skit.py`, `scripts/validate_short_story.py` | story JSON schema, `Timeline` + event dataclasses, `validate()` |
| 3 Scene & Camera | `shorts/layers.py`, `shorts/props.py`, `shorts/choreo.py`, `shorts/camera.py`, `shorts/effects.py`, `shorts/captions.py`, `shorts/sets.py` | `Layer`, `Stage`, `PropWorld`, `CameraPath.at`, VFX kinds, caption styles |
| 4 Audio | `audio/sfx_library.py`, `audio/sfx_synth.py`, `audio/shorts_mixer.py`, `assets/sfx/**`, `shorts/sfx.py` (legacy) | SFX event names, `SfxLibrary.resolve / music`, `mix()` |
| 5 Rendering | `shorts/render.py`, `shorts/validate.py`, `scripts/render_video.py`, `scripts/validate_video.py` | `render_short()`, `MODES`, `check()` report |
| 6 DevOps | `.github/workflows/*.yml`, `requirements*.txt`, `.gitignore` | workflow inputs, artifact `youtube-shorts-video` |
| 7 QA | `tests/**` | the test suite, QA reports on the board |
| 8 Integration | `shorts/director.py`, `make_short.py`, `AGENTS.md`, `README.md`, `CLAUDE.md` | the `Short` facade (`frame`, `render`, `soundtrack`, `metadata`) |

The long-form anime pipeline (`main.py`, `story/`, `video/`, `characters/`,
`pipeline/`, `audio/audio_mixer.py` and so on) is out of scope for this team
unless the orchestrator assigns a task there.

## Dependency graph (code)

```
animation/easing ─► rig2d/ik ─► rig2d/rig ─► rig2d/stick
                         rig2d/gait ─┐   rig2d/states ─┐
                                     ▼                 ▼
                                rig2d/actions (Beat, Performer)
shorts/skit ─► shorts/timeline ◄── shorts/stories
                     │
shorts/layers ─┐     ▼
shorts/props ──┼─► shorts/choreo ─► shorts/camera
               │     │                 │
shorts/effects ┴─────┴──────┬──────────┘  shorts/captions  shorts/sets
                            ▼
                     shorts/director (Short)
audio/sfx_synth ─► audio/sfx_library ─► audio/shorts_mixer ─┘
                            │
                     shorts/render ─► shorts/validate
                            │
          scripts/render_video.py · make_short.py · .github/workflows
```

An agent may begin as soon as the contracts it consumes are documented.
Until a dependency lands, it tests against a mock:

| Consumer | Mock it may use |
|---|---|
| Scene & Camera | a hand-built `Timeline` with 2 beats; `Performer` with idle beats |
| Audio | a list of `SoundEvent`s; a 1 s silent WAV as a voice line |
| Rendering | a `Short` built from a 2-beat story at 270×480, 10 fps |
| DevOps | `scripts/render_video.py --mode preview` (already runnable) |
| QA | the frozen commit recorded on the board |

## Workflow

1. **Plan.** The orchestrator inspects the repo, updates the plan, writes tasks on the board (owner, files, dependencies, acceptance test).
2. **Branch.** Each agent works in its own worktree or `agent/<role>-<topic>` branch, started from the last integrated commit.
3. **Build.** The agent changes only files it owns, adds or updates tests, and runs `python -m pytest -q` with the exit code checked.
4. **Report.** The agent posts its deliverable report (template below) and sets the task to `REVIEW_REQUIRED`.
5. **Review and merge.** The orchestrator reviews the diff against the contracts, merges onto the designated development branch, and sets `TESTING`.
6. **QA.** The QA agent runs the suite and the preview render on the merged commit, then sets `COMPLETED` or files defects.
7. **Release.** Freeze a commit, render the production video, validate it, upload it (see the orchestrator's brief, step 6).

### Deliverable report template

```
Task: <id> — <title>
Agent: <role>          Branch/worktree: <name>      Commit: <hash>
Files created:   ...
Files modified:  ...
Features:        ...
Dependencies:    <task ids / contracts relied on>
Tests run:       <exact commands>
Results:         <pass/fail counts, exit codes>
Known issues:    ...
```
