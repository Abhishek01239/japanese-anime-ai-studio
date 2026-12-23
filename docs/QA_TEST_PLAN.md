# QA test plan (Agent 7)

QA reviews the other agents' work on its own: it measures the built Short
and the rendered MP4 through public hooks and decoded output, and never
approves work because another agent's own test says so. Results go to
[`QA_REPORT.md`](QA_REPORT.md); defects go to their owners on
[`AGENT_TASK_BOARD.md`](AGENT_TASK_BOARD.md) (Q-tasks). QA does not edit
modules other agents own.

## Tools

| Tool | What it does | Time |
|---|---|---|
| `qa/probes.py` | Samples every frame of a built Short at 30 fps (joints in rig units and world pixels, props, camera, timeline) and runs the probes below. Read-only. | ~1 s per story |
| `scripts/qa/run_probes.py [--template T] [--story file.json] [--report dir]` | Runs the probes on the three templates or any story; table + `probes.json` / `probes.md`; exit 1 on a CRITICAL/HIGH failure | ~3 s |
| `scripts/qa/validate_render.py video.mp4 --mode production\|preview [--partial] [--frames N] [--report dir]` | FFprobe/FFmpeg validation of the file itself (below); `<name>.qa.json` / `.qa.md`; exit 1 on a CRITICAL/HIGH issue | ~40 s for 1,800 frames |
| `tests/test_qa_release.py` | The probes on all templates as pytest checks, known defects as strict xfails, plus unit tests showing each probe and validator check can fail | ~5 s |

## Severity

| Class | Meaning | Examples |
|---|---|---|
| CRITICAL | The video is unusable | render failure, corrupt or empty file, missing frames, uneven timestamps |
| HIGH | Technically wrong output | stretched/detached limbs, frozen character, prop leaves the hand, audio desync over one frame, wrong size/rate/codec, loudness off target, clipping, camera glitch mid-shot |
| MEDIUM | Visible glitch or timing problem | one-frame limb snaps, very fast camera moves, framing cuts the focus, caption too short to read, overlapping bubbles, foot slide |
| LOW | Style | caption wrapping, breathing rate, a caption over a background prop |

## Test matrix

Columns: who checks it (the owner's own tests stay; QA adds an independent
measurement), how, and the pass limit.

### Animation (owner Agent 1)

| Requirement | Owner's tests | QA check | Limit |
|---|---|---|---|
| Easing endpoints, springs settle, smooth damp | `test_spring_settles`, `test_spring_impulse_dies`, `test_smooth_damp_frame_rate_independent` | relies on owner tests (pure maths) | - |
| IK/FK, joint limits | `test_elbow_never_folds_past_limit`, `test_rig_limbs_keep_length_in_every_state` | probe **bone lengths constant**: thigh, shin, upper arm, forearm on every frame of every template | ≤1 % variation |
| Disconnected limbs, teleports | - | probe **no joint pops**: a step > 90 px that is > 2.5× its neighbours (fast motion is not a pop) | none |
| Frozen characters | - | probe **no frozen characters**: some joint, breath, blink or mouth changes | at most 1 s still |
| Walk / sneak foot planting | `test_walk_*` | probe **planted feet do not slide** (world x drift of a planted ankle during walk/run/sneak/tiptoe) | ≤6 px |
| Feet on the floor | - | probe **feet on the floor** for grounded actions | ≤30 px for >0.5 s |
| Blinking | `test_blinks_close_fully` | probe **blinking**: eyes reach 1.0, gap between blinks | ≤7 s |
| Idle breathing | - | probe **idle breathing**: visible range, period | 1.5–8 s |
| State transitions, squash/stretch | `test_state_changes_are_continuous`, `test_squash_bounded_and_rests`, `test_landing_squash_is_bounded_and_settles` | joint pops probe covers transitions; owner tests cover squash bounds | - |
| Determinism | `test_same_seed_same_frames_any_order`, `test_frames_are_deterministic` | relies on owner tests | - |

### Scene and camera (owner Agent 3)

| Requirement | Owner's tests | QA check | Limit |
|---|---|---|---|
| Z-order | `test_strict_layer_order_*` | probe **z-index order** on 60 frames of the real scene graph | monotonic |
| Object attachment | `test_held_prop_follows_hand` | probe **held props stay in hand** (prop vs. `Short.hand`), every frame, after the 0.15 s settle | ≤3 px |
| Prop continuity | `test_props_never_jump_in_the_templates` | probe **prop continuity**: no jump outside throws, no vanishing unless eaten | ≤90 px/frame |
| Overlap, boundaries | `test_no_walking_through` | probe **characters do not overlap** (pelvis distance) and **focus character in frame** after each move settles (head; whole body in wider shots; exits to `offscreen_*` exempt) | ≥70 px; ≥97 % of frames |
| Camera transitions | `test_smooth_transitions_have_no_jumps` | probe **smooth camera**: largest on-screen displacement of the frame centre and corners per frame, cuts, whips and the punch snap excluded | ≤70 px/frame |
| VFX timing, missing assets | `test_missing_assets_*` | probe **event timestamps and frames** (VFX start inside the video); visual review for VFX placement | - |

### Story and timeline (owner Agent 2)

| Requirement | Owner's tests | QA check | Limit |
|---|---|---|---|
| 55–60 s | `test_production_is_1800_frames_at_60s` | probe **duration 55-60 s**; validator measures the file | 55–60 s |
| Five beats | `test_twist_is_an_alias_for_the_sneaky_subplot` | probe **five narrative acts**: names, contiguous, end at the video's end | exact |
| Timestamps, frame conversion | `test_frame_conversion`, `test_event_table_is_sorted_with_exact_frames` | probe **event timestamps and frames**: every sound, VFX, caption, shot inside the video, frame = round(t·fps) | exact |
| No missing references | `test_rejects_missing_references` | probe **no missing references**: every sound in the SFX manifest, every actor exists | none |
| Caption sync | `test_every_caption_has_words_inside_it` | probe **caption timing**: inside the video, ordered words, ≥0.25 s per word (min 0.8 s), no two speakers' bubbles overlapping | - |
| Sound trigger sync | `test_grab_pop_is_on_the_attach_event` | probe **sound triggers inside beats**; validator measures the actual onsets in the decoded audio | ≤1 frame |

### Audio (owner Agent 4), measured on the MP4

| Requirement | QA check (validator) | Limit |
|---|---|---|
| Manifest, missing-asset fallback | owner tests `test_missing_assets_are_detected_and_still_play`, `test_alias_fallback`; probe **no missing references** | - |
| Music looping, ducking, many sounds | owner tests `test_music_loops_for_the_whole_video`, `test_ducking_depth_and_release`, `test_music_survives_many_ducking_sounds`; validator **silences** (>1.5 s under −50 dBFS) | none |
| Loudness | EBU R128 integrated (ffmpeg `loudnorm` analysis) | −14 ±1 LUFS |
| True peak | EBU R128 true peak | ≤ −1.0 dBTP |
| Clipping | decoded stereo samples with \|x\| ≥ 0.999 | 0 |
| A/V sync | stream durations, and the onset of every isolated timeline sound found in the decoded mix by envelope cross-correlation with the sound's own file | drift ≤1.5 frames; onset ≤1 frame |

### Rendering (owner Agent 5), measured on the MP4

| Requirement | QA check (validator) | Limit |
|---|---|---|
| 1080×1920 / 540×960 | ffprobe width × height | exact for the mode |
| 30 / 15 fps | `r_frame_rate` and `avg_frame_rate`; every packet timestamp exactly 1/fps apart | exact |
| 1,800 production frames | packets counted, and frames decoded, equal the expected count | exact |
| H.264, yuv420p, AAC 48 kHz stereo, MP4 | ffprobe codec, pixel format, sample rate, channels, container | exact |
| Faststart | `moov` atom before `mdat` | yes |
| Duration | stream duration in 55–60 s (production, full render) | 55–60 s |
| No black or frozen picture | every frame decoded at 108×192 grey: black (<8 luma), unchanged stretches, blips that snap back within 3 frames (to review by eye) | 0 black; still ≤2 s |

### Visual QA (by eye)

For every release candidate: the contact sheet, then full-resolution frames at
each flagged time and at each act. Checked: proportions, cropping, subtitle and
bubble readability, overlap, background consistency, prop continuity, smoothness,
camera, comic timing, transitions. Observations go to the report as seen.

## Release gate

Production is approved only when **all** of these hold:

1. No open CRITICAL defect.
2. No open HIGH defect.
3. `pytest tests/` passes (xfails only for defects listed in the report).
4. A preview has been rendered and inspected by eye.
5. `validate_render.py` passes on the production MP4.

## How to run

```bash
python scripts/qa/run_probes.py --report qa_out/
```

```bash
python scripts/run_agents.py --mode production --template last_slice --out qa_out/prod
```

```bash
python scripts/qa/validate_render.py qa_out/prod/youtube_short.mp4 --mode production --report qa_out/
```

```bash
python -m pytest -q tests/test_qa_release.py
```
