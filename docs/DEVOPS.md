# DevOps: GitHub Actions (Agent 6)

How the Shorts are rendered on free GitHub-hosted runners (ubuntu-latest:
4 CPUs, 16 GB RAM, about 14 GB free disk, a 6-hour job limit).

## What the project needs

The project is **Python only**, so the workflow installs only Python
packages and FFmpeg:
- **No Node:** there is no `package.json`, so no npm install and no npm cache.
- **No browser:** nothing uses Playwright or Chrome.
- **Rendering:** skia-python draws the frames, and FFmpeg encodes and mixes.

| Need | Source |
|---|---|
| Python 3.11 | `actions/setup-python` |
| Render packages | `requirements/render.lock`: generated from `requirements/render.in` by `uv pip compile` for CPython 3.11 on x86-64 Linux, every package pinned and SHA-256 hashed, installed with `pip --require-hashes` |
| FFmpeg 6.1 (libx264, AAC, loudnorm, sidechaincompress …) | Ubuntu's signed apt repository |
| Fonts | apt: `fonts-inter`, `fonts-dejavu-core` |
| `espeak-ng` | apt, for the optional voices |
| Voice model files (optional) | downloaded by `audio/tts_engine.py` on first use (data files, not executables), then cached |

`requirements.txt` still serves the anime pipeline and `test.yml`. The
Shorts workflows install only the lock.

To update the lock:

```bash
uv pip compile requirements/render.in --python-version 3.11 \
  --python-platform x86_64-manylinux_2_28 --generate-hashes -o requirements/render.lock
```

## Shared setup: `.github/actions/setup-render`

A composite action used by every Shorts job. It:
1. sets up Python 3.11 with the pip cache keyed on `requirements/render.lock`;
2. installs FFmpeg, fonts and espeak-ng with apt;
3. **checks FFmpeg:** version 5 or newer, the libx264 and AAC encoders, and
   every audio filter the mixer uses;
4. installs the lock with `--require-hashes`;
5. **checks imports** (skia, numpy, PIL, requests, jsonschema, soundfile,
   kokoro_onnx, onnxruntime, pytest) and prints their versions;
6. **checks disk space** (fails under 5 GB free) and prints the CPU and
   memory figures.

## `generate-video.yml`

Run it from Actions → **Generate YouTube Short** → Run workflow.

### Inputs

| Input | Values | Meaning |
|---|---|---|
| `mode` | `production` (default), `preview` | production: 1080×1920, 30 fps, the whole 55–60 s story (60 s = 1,800 frames). preview: 540×960, 15 fps, fast encode |
| `template` | `cookie_chase` (default), `last_slice`, `gift_swap`, `pizza_heist`, `groq` | a built-in story, or the free Groq writer + critic (`GROQ_API_KEY` secret) |
| `idea` | text | only with `groq`: what the story is about |
| `preview_seconds` | blank or 1–60 | only with `preview`: render just the first N seconds |
| `shards` | `1` (default) – `4` | runners to split the frames over |
| `voices` | true / false | speak the lines with the local TTS (shards = 1 only) |

### Jobs

```
plan ──► render                (shards = 1)
     └─► shard × N ──► join    (shards = 2-4)
```

- **plan** (`scripts/ci/plan_render.py`):
  - checks the inputs;
  - writes the story once (a template, or Groq with the critic);
  - freezes it as `plan/story.json`, so every later job draws the same video;
  - checks it with `scripts/validate_short_story.py`;
  - splits frames `0 … frames-1` into contiguous shards.
  The shards are proven to cover every frame exactly once (Agent 5's
  `check_plan`), and each has at least 2 s of video. `plan.json` and the
  matrix go to the next jobs. Only this step receives `GROQ_API_KEY`, and
  only when `template = groq`.
- **render** (shards = 1):
  - runs the quick engine tests;
  - runs the agent team (`scripts/run_agents.py --story plan/story.json`):
    motion, scene and audio checks, then Agent 5's renderer with one process
    per CPU, then QA and a contact sheet;
  - a partial preview (`preview_seconds`) uses `scripts/render_video.py
    --seconds N` instead;
  - then `scripts/validate_video.py` checks the exact frame count, and the
    loudness for a full render.
- **shard** (a matrix, one job per frame range): `render_video.py --story
  plan/story.json --start S --seconds N --name shard_NN`. `S` and `N` are
  exact multiples of 1/fps, so shard *k* renders frames
  `[start_frame, end_frame)` exactly. Only the validated shard MP4 and its
  JSON (a few MB) are uploaded, kept for 1 day.
- **join** (`scripts/ci/join_shards.py`):
  - checks every shard: present, its recorded frame range equal to the plan,
    contiguous, and passing `check()`;
  - mixes the full soundtrack once (no AAC seams);
  - joins the video streams with the concat demuxer (`-c copy`) and muxes
    AAC, cut to `frames / fps`, with `+faststart`;
  - validates the result.

**Shards: when to use them.** One runner renders a whole production video
in about 1.5 minutes (Agent 5's benchmark, 4 processes, `docs/RENDERING.md`).
Each extra runner costs 1–2 minutes of setup, plus an upload and download,
so `shards = 1` is the fastest for today's stories. Sharding pays off only
for heavier scenes, or when a runner has fewer CPUs.

### Reliability

| Check | Where |
|---|---|
| Timeouts | every job and every long step has `timeout-minutes` (plan 20, render 75, shard 45, join 20) |
| Dependencies | hash-locked install, then an import check |
| FFmpeg | version ≥ 5, libx264, AAC, mixer filters |
| Disk | fails under 5 GB free |
| Progress | the renderer prints `[render] 600/1792 frames (33%), 23.1 frames/s, ETA 51s`; `PYTHONUNBUFFERED=1` streams it live |
| Frames | the renderer checks every batch (frame indices, count, size) and the plan; join re-checks the shards |
| MP4 | `check()`: size, fps, exact frame count, H.264 yuv420p, AAC 48 kHz stereo, A/V drift ≤ 1.5 frames, MP4 container, faststart, 55–60 s and −14 LUFS for full production |
| Failure report | `scripts/ci/summary.py` writes a job summary table, and every problem becomes an `::error::` annotation |
| Debug artifacts | `youtube-shorts-debug` / `shard-N-debug` on failure: logs, validation report, story and plan (5 days) |

### Artifacts

| Name | Contents | Kept |
|---|---|---|
| **`youtube-shorts-video`** | `youtube_short.mp4`, `youtube_short.json` (render metadata, audio stats, validation), `story.json`, `validation.json`, `render.log`, agent board, contact sheet | 14 days |
| `render-plan` | `story.json`, `plan.json`, the writer/critic board | 3 days |
| `shard-N` | one shard MP4 + JSON (sharded runs only) | 1 day |
| `youtube-shorts-debug` | logs on failure | 5 days |

### Caches

| Cache | Key |
|---|---|
| pip downloads | `requirements/render.lock` (by `setup-python`) |
| Generated sound effects (`data/sfx_cache`) | hash of `assets/sfx/manifest.json` + `audio/sfx_synth.py` |
| Voice model files (`models/kokoro`) | `kokoro-model-files-v1.1` (the model release in `audio/tts_engine.py`) |

Frames, segments and videos are never cached. The renderer's temporary
folder is deleted on success and on failure.

### Security

- **Actions pinned to commit SHAs** with the version as a comment:
  - checkout v4.2.2, setup-python v5.3.0, cache v4.2.0;
  - upload-artifact v4.4.3, download-artifact v4.1.8.
  The SHAs were read from each release page's commit link.
- **Least privilege:**
  - `permissions: contents: read` (the anime workflows add `actions: write`
    to chain runs);
  - checkout with `persist-credentials: false`;
  - no job pushes.
- **No inline interpolation:**
  - inputs (`idea`, `preview_seconds`, …) and matrix values reach shell
    scripts only through `env:`;
  - `plan_render.py` validates them: template list, shards 1–4, a numeric
    duration, idea ≤ 300 characters.
  - The same fix was applied to `anime.yml` (`episode_key` was pasted into
    the script) and to `resume.yml`.
- **Secrets:** `GROQ_API_KEY` is only in the plan step, and only for
  `template = groq`.
- **Downloads:**
  - Python packages are hash-checked;
  - FFmpeg comes from apt;
  - the voice model files are data (ONNX weights) from the model's GitHub
    release;
  - no executable is downloaded.
- **Videos are never committed:** they live only in artifacts.

## Other workflows

- `shorts.yml` (daily Shorts with voices): uses the same setup action and
  lock; actions pinned.
- `test.yml` (every push):
  - runs the full test suite, including `tests/test_workflows.py`;
  - parses every workflow file.
- `anime.yml`, `resume.yml`, `cleanup.yml`: actions pinned, credentials not
  persisted, inputs moved to `env:`.

## Validation results

These were run in the development container (no GitHub-hosted run of
`generate-video.yml` yet):

- **actionlint 1.7.12 with shellcheck:** no findings on all 6 workflows.
  The one finding (unquoted `$ARGS` in `anime.yml`) was fixed.
- **`tests/test_workflows.py`** (11 tests) checks:
  - workflows parse, actions are SHA-pinned, permissions are read-only,
    inputs never appear inside `run:`, checkout drops credentials;
  - the inputs and jobs, the artifact name and contents, retention, cache
    keys, that the commands and flags exist, that the lock is hashed;
  - the plan (shards cover every frame, a preview duration, bad inputs
    rejected);
  - a full plan → 2 shards → join round trip, and a missing shard caught.
- **The lock** installs with `--require-hashes` into a fresh CPython 3.11
  venv. The engine, render and workflow-agent tests pass there (52), and a
  preview render validates.
- **The sharded path, simulated with the same commands:**
  - plan → 3 shards → join of the full `pizza_heist` preview: 896 frames,
    timestamps exactly 1/15 s apart, −14.1 LUFS, A/V drift −0.3 ms;
  - the three production templates each freeze to a story that rebuilds
    to the same length (1,792 / 1,800 / 1,799 frames).
- **Found and fixed while testing:**
  - The renderer could make a final batch of 1–7 frames. libx264 encodes
    such a segment without B-frame delay, the join then has a decode
    timestamp jump, and ffprobe reported 13.75 fps instead of 15. Batches
    now fold a short tail into the previous one (`shorts.render.MIN_TAIL`;
    a cross-owner edit in Agent 5's file).
  - The compiled `story.json` that `run_agents.py` writes does not always
    validate when loaded again. The planner therefore freezes the critic's
    story, not the compiled one.

**Not yet run on GitHub:** `generate-video.yml` and `shorts.yml` exist only
on this branch. GitHub lists a manually-run workflow only once the file is
on the default branch, so they can be dispatched after the merge to main.
`test.yml` runs on every push to this branch.
