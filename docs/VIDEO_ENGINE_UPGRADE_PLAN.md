# Stickman Shorts video engine: audit and upgrade plan

This document records what the repository's Shorts pipeline looked like before
the upgrade (audited from the code, not from memory), the problems found, and
the architecture that replaced it. It is the plan the implementation follows.

## 1. Existing architecture (audit)

The repository is a Python project (no Node). It has two video products:

| Product | Entry point | Engine |
|---|---|---|
| Anime / cartoon *episodes* (minutes long, landscape) | `main.py` → `engine/orchestrator.py` | ComfyUI / Kaggle / `animation/rig2d/stage.py` |
| Stickman *Shorts* (vertical, the subject of this upgrade) | `make_short.py` | `shorts/director.py` |

The Shorts pipeline before the upgrade:

```
make_short.py
  └─ shorts/skit.py      write_skit(): Groq JSON (or a built-in skit) → _clean()
  └─ shorts/director.py  Short(skit)
        ├─ _voice_lines()   Kokoro/Piper TTS per "say" line (audio/tts_engine.py)
        ├─ _time_beats()    beat start times, stretched to fit voice lines
        ├─ _choreograph()   beats → animation.rig2d.actions.Beat per character
        ├─ shorts/sets.py   paint_set(): one static cel-shaded background image
        ├─ frame(t)         camera, characters, effects, caption, bubbles (skia)
        ├─ soundtrack()     numpy mix of shorts/sfx.py synths + music + voices
        └─ render()         one process, frames piped to one ffmpeg (rawvideo → x264)
```

Animation layer (`animation/rig2d/`):

* `rig.py` – `Pose` (angles per joint, lift, squash, emotion, blink, mouth…),
  `Character.solve()` forward kinematics for arms/legs, two-bone **leg IK**
  (`_ik_legs`) for planted feet, `lerp_pose()`.
* `stick.py` – `StickFigure(Character)`: brush-stroke limbs, cel-shaded head,
  faces, hand props drawn at the wrist.
* `gait.py` – distance-driven walk/run cycles (stance/swing, no foot sliding).
* `actions.py` – `Performer`: per-character beats → `Pose` at time *t*
  (≈35 actions, blinks, breathing, lip-sync from a voice envelope, 0.32 s
  cross-fade with overshoot between beats).

### Audit by area

1. **Structure** – Shorts code is four files in `shorts/`; `director.py` (554
   lines) mixes choreography, camera, effects, captions, audio and encoding.
2. **Entry point** – `make_short.py` (`--idea`, `--count`, `--skit-file`,
   `--no-voices`). No mode / resolution / fps options.
3. **Renderer** – skia raster surface, single process, frames streamed to one
   ffmpeg (`-preset veryfast -crf 19`).
4. **Characters** – good base: FK arms, IK legs, brush limbs. **No arm IK**:
   hands cannot reach a point in the world, so "take" is a canned arm swing
   and props appear in the hand.
5. **Interpolation** – smoothstep (`ease`), `back_out`, a speed ramp
   (`travel`). No reusable easing library, no springs, no damping.
6. **Schema** – skit = title, location, characters, beats (`seconds` 0.8–6,
   caption, camera ∈ {wide, medium, close, punch}, focus, effect, sfx, actions).
   `_clean()` caps 14 beats × 6 s; the prompt asks for **15–30 s**; built-in
   skits are 12–17 s. No absolute timestamps, no validation beyond clamping.
7. **Captions** – one serif line in a white rounded box at a fixed position;
   no animation, no word timing, can cover faces.
8. **Audio** – numpy synthesis, music + SFX + voices summed, crude ×0.6 duck,
   peak-normalised to 0.95. **No loudness normalisation** (level varies per
   Short), mono 44.1 kHz, no limiter, no manifest, no real SFX assets.
9. **SFX/music assets** – none in the repo; all synthesised in `shorts/sfx.py`
   (14 names). `.gitignore` ignores `*.wav`.
10. **FFmpeg** – single pass, `veryfast/crf 19`, `-shortest` (can trim the last
    frames), AAC 160k, `+faststart`. No post-render validation.
11. **Dependencies** – `skia-python`, `numpy`, Kokoro TTS; system `ffmpeg`,
    `libegl1`, `espeak-ng`. Inter (bold sans) is not installed on runners.
12. **Workflows** – `shorts.yml` (daily, 3 Shorts, 60 min timeout, unpinned
    `@v4` actions); `test.yml` runs `unittest discover` but **does not install
    pytest**, while `tests/test_rig2d.py` and `tests/test_shorts.py` import
    pytest → those modules error in CI.
13. **Caching / parallelism** – Kokoro models cached; rendering is serial
    (one core of the 4-vCPU runner).
14. **Artifacts** – `stickman-shorts` artifact with MP4 + skit JSON.
15. **Tests** – `test_shorts.py`: skit cleaning, no foot sliding, a tiny
    render. Nothing checks duration, fps, loudness, faststart or frame counts.

### Problems found

* **15–30 s ceiling**: prompt, `_clean()` (`seconds ≤ 6`, ≤ 14 beats) and
  built-ins all assume short skits; nothing targets 55–60 s / 1,800 frames.
* **Animation**: no arm IK → hands never touch anything; props teleport into
  hands; camera hard-cuts on every shot change; squash/stretch only inside a
  few hand-written actions; no sneak/tiptoe/reach/grab/chew/fall states.
* **Scene**: draw order is "focus last, then x"; no layers, no props in the
  world, no table/chair; overlap avoidance only at walk targets.
* **Captions**: static serif box; not synced to words; may cover heads.
* **Audio**: no LUFS normalisation (YouTube expects ≈ −14 LUFS), no true-peak
  limiting, crude ducking, mono, music not loop-aware.
* **Performance**: serial rendering; 1,800 frames at 1080×1920 on one core
  plus `-preset medium` would be several minutes and grows with complexity.
* **Encoding**: `-shortest` can drop frames; no ffprobe validation.
* **CI**: pytest missing in `test.yml`; actions not pinned; no preview mode.

## 2. Proposed architecture

Keep the existing language, packages and authoring format (the skit), and
add focused modules instead of growing `director.py`:

```
animation/
  easing.py              easing curves, cubic-bezier, spring, smooth-damp (pure, deterministic)
  rig2d/ik.py            two-bone IK solver (arms; legs already use it)
  rig2d/rig.py           + arm IK targets in Pose (reach/point/hold), solved in Character.solve
  rig2d/gait.py          + sneak / tiptoe gait styles
  rig2d/states.py        animation-state registry: 22 states, entry/exit, easing, blending,
                         idle life (breath, blink, gaze, weight shift), squash impulses
  rig2d/actions.py       Performer uses states.py + squash springs
shorts/
  timeline.py            60 s story schema → absolute, frame-indexed Timeline + validation
  stories.py             reusable 5-act templates (hook/escalation/subplot/climax/outro)
  props.py               world props (table, chair, pizza box/slice, cup, phone, door, gift,
                         laptop, food) with state + ownership; interaction compiler
                         (approach→reach→grab→lift→hold→consume/release/drop)
  layers.py              strict 9-layer draw order + spatial layout (safe margins,
                         separation, edge-crop prevention)
  camera.py              keyframed camera (easeInOutCubic), follow (smooth-damp),
                         reaction/punchline zoom, deterministic shake
  effects.py             timeline VFX (!, ?, anger, sweat, motion/speed lines, crumbs,
                         dust, impact, stars, symbols, explosion) with start/end/ease/layer
  captions.py            bold outlined word-timed captions: pop/bounce/shake/slide/
                         typewriter/emphasis/fade; face-aware placement
  director.py            composes the above into frames (no audio/encoding inside)
  render.py              preview/production config, parallel batch renderer, retries,
                         segment concat, final mux
  validate.py            ffprobe-based output validation (dims, fps, frames, codecs,
                         duration, faststart, loudness)
audio/
  sfx_library.py         assets/sfx/manifest.json loader, validator, approved-source
                         downloader (CC0/PD only, sha256-verified), procedural fallback
  shorts_mixer.py        FFmpeg layered mixer: adelay/volume/amix, music aloop, sidechain
                         ducking, limiter, two-pass loudnorm to −14 LUFS / −1 dBTP
assets/sfx/manifest.json, assets/sfx/README.md
scripts/render_video.py  CLI: --mode preview|production
scripts/validate_video.py
.github/workflows/generate-video.yml
```

`audio/` already holds episode audio (`audio_mixer.py`, TTS); the Shorts mixer
sits beside it instead of in a new top-level package.

## 3. Rendering workflow

1. Story: Groq (60 s, five acts) → or a template from `shorts/stories.py` → or a file.
2. `timeline.compile()` normalises the skit, expands interactions into
   sub-events, assigns absolute times, fits the total to 55–60 s (production),
   converts every event to frame indices and **validates** it.
3. TTS runs once in the parent process (voice lines need their real lengths
   before timing is final).
4. `render.py` splits frames `[0, N)` into contiguous batches. A process pool
   (`os.cpu_count()` / `--workers`) builds the deterministic `Short` once per
   worker; each batch is rendered and encoded straight to an H.264 segment
   (`libx264 -preset medium -crf 20 -pix_fmt yuv420p`, fixed GOP). No PNG
   frame dumps → bounded memory and disk. Failed batches are retried.
5. Segments are concatenated (`-c copy`), muxed with the mastered AAC audio,
   `-t` exact duration, `+faststart`, metadata.
6. `validate.py` checks the file with ffprobe; render metadata JSON is written.

Determinism: all randomness is seeded from the story title; camera follow is
pre-integrated for every frame before rendering, so workers agree.

## 4. Audio workflow

Events (sfx triggers, dialogue lines, music) come from the timeline. Each SFX
resolves through the manifest: local file → configured asset dirs → approved
CC0/public-domain download (only if a URL, licence and sha256 are configured)
→ procedural synthesis. The FFmpeg graph: per-event `atempo/volume/adelay`,
`amix` of SFX + dialogue (the *key*), music `aloop` + `atrim` at ≈ −20 dBFS,
`sidechaincompress` keyed by the SFX/dialogue bus, `amix`, `alimiter`, then
two-pass `loudnorm` (I = −14, TP = −1, LRA = 11) at 48 kHz stereo.

## 5. CI/CD

`generate-video.yml`: `workflow_dispatch` (mode preview|production, idea,
workers) + daily schedule; pinned action versions; least privilege; pip and
model caches; ffmpeg version + disk checks; tests of the engine; render with
progress logs; ffprobe validation; artifact `youtube-shorts-video` (MP4,
render metadata, logs) with 14-day retention; 90-minute job timeout.
`test.yml` installs pytest and runs the whole suite with it.

## 6. Implementation stages

1. Easing/spring/damp library, arm IK, states, squash impulses.
2. Props + interactions, layers + spatial rules.
3. Camera keyframes + VFX timeline.
4. Timeline schema, validation, 5-act templates, Groq prompt.
5. Captions.
6. SFX manifest + fallback + FFmpeg mixer + loudness.
7. Parallel renderer, preview/production modes, validation.
8. Workflows, tests, full 60 s render, docs.

## 7. Testing strategy

Unit tests (unittest style so both `pytest` and `unittest` collect them):
easing endpoints/overshoot, spring settling, smooth-damp frame-rate
independence, IK reach/length preservation, state blending, squash volume,
idle motion, walk continuity; layer ordering, safe bounds, separation,
prop continuity (no per-frame jumps), timeline validation errors, camera
continuity; manifest parsing, fallback, licence refusal, multi-SFX mix,
music loop, ducking, loudness; batch partitioning, frame determinism,
preview render validated with ffprobe. One full production render is run
and validated by hand (too slow for every CI run; the workflow does it).

## 8. Performance

* ~1,800 frames × (scene draw ≈ 25–40 ms + x264 medium) → parallel batches on
  4 cores; target < 10 minutes on a GitHub runner.
* Backgrounds are painted once per worker; the camera only transforms them.
* Segments avoid storing 1,800 PNGs (≈ 6 GB raw); memory per worker ≈ 150 MB.
* Preview mode (540×960 @ 15 fps) renders the same timeline at ¼ the pixels
  and ½ the frames for quick checks.

## 9. Implementation status

What exists in the code now, with the fallbacks and limits that apply.

| phase | status | notes |
|---|---|---|
| 1 audit and plan | done | this document |
| 2 animation | done | `animation/easing.py`: the cubic, back, elastic and bounce easings, cubic-bezier, closed-form spring, spring impulse and smooth-damp. `rig2d/ik.py`: two-bone IK. `rig2d/states.py`: 22 states with entry times and easings. `actions.py`: reach, grab, hold, chew, fall, recover, listen and confused poses, idle life (weight shift and eye darts), and squash/stretch kicks drawn with x scaled by 1/√s. A sign bug in `rig.py` made the torso lean the wrong way (backwards when walking) and is fixed. |
| 3 scene graph | done | `shorts/layers.py`: 9-layer `DrawList` and `Stage` (spots, safe margins, minimum gap, never walking through someone). `shorts/props.py`: 11 prop kinds and a time-pure state machine (place, open, attach, detach with a flight arc and bounce, bite, consume). `shorts/choreo.py`: walk-to-reach, IK grab, crouch, bites and drops. |
| 4 camera and VFX | done | `shorts/camera.py`: pre-computed per-frame path with shot framings, smooth, cut and whip transitions, spring punch and reaction zooms, smooth-damp follow, seeded decaying shakes, and wide shots that fit everyone's extents. `shorts/effects.py`: 17 effect kinds, each with an envelope. |
| 5 timeline | done | `shorts/timeline.py`: compile, fit to 55–60 s, events and validation. `shorts/stories.py`: two 60 s templates (`last_slice`, `gift_swap`). |
| 6 captions | done | `shorts/captions.py`: word-timed styles, `*emphasis*`, placement that avoids faces, and bubbles that pop in and reveal words. Limitation: it uses Inter Black only if that font is installed (`fonts-inter`), otherwise DejaVu Sans Bold. |
| 7 audio | done, with fallback | `audio/sfx_library.py`: manifest, ffprobe check, guarded download and procedural fallback. `audio/shorts_mixer.py`: FFmpeg graph with amix, adelay, atrim, asetrate, aloop, sidechaincompress, alimiter and two-pass loudnorm. Limitation: no recorded or CC0 files and no approved download sources are configured, so every sound is a procedural fallback from `audio/sfx_synth.py`. Voices are optional and need the local TTS models (Kokoro or Piper); without them, lines are shown as bubbles with mouth flaps. |
| 8 rendering | done | `shorts/render.py`: forked workers render contiguous batches into H.264 segments, with retries and progress logs, then a concat copy, an AAC mux with faststart, and cleanup. Modes: preview 540×960 at 15 fps, production 1080×1920 at 30 fps. `shorts/validate.py`: size, fps, exact packet count, h264 and yuv420p, aac, duration, moov before mdat, and EBU R128 loudness. |
| 9 workflow | added in this change | `generate-video.yml` with the `youtube-shorts-video` artifact. A successful run on GitHub has not been checked from here. |
| 10–11 tests and example | see the test suite and the final report | Measured: a preview render of the 60 s `last_slice` story took 21 s wall clock on a 4-core container (900 frames), and validation passed. |
