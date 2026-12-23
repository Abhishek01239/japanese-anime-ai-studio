# QA report (Agent 7)

Code under test: commit `7a7c8bf` (the engine after Agent 6), with only
QA's own files added (no engine module changed). Date: 2026-12-23.
Everything below was run locally in this session on CPU; nothing here comes
from a GitHub-hosted run.

## What was run

| Run | Result |
|---|---|
| `scripts/qa/run_probes.py` on pizza_heist, last_slice, gift_swap | 17 of 19 probes pass on all three; **no joint pops** and **smooth camera** fail on all three ([probes.md](qa/probes.md)) |
| Production render, last_slice (`run_agents.py --mode production`) | 1,800 frames in 104 s (19.3 frames/s, 0 retries); the agent board accepted it |
| `validate_render.py` on that production MP4 | **PASS** ([report](qa/last_slice_production.qa.md)); 1 blip to review (a comic jolt, see V1) |
| Preview renders, pizza_heist and gift_swap | 896 and 900 frames, 19 s each |
| `validate_render.py` on both previews | **PASS** ([pizza_heist](qa/pizza_heist_preview.qa.md), [gift_swap](qa/gift_swap_preview.qa.md)) |
| `tests/test_qa_release.py` | 59 passed, 6 xfailed (the xfails are Q01 and Q02/Q03 below) |
| Full suite `pytest tests/` | 342 passed, 1 skipped, 6 xfailed, rc 0 (208 s) |

## FFprobe validation, measured

| | last_slice production | pizza_heist preview | gift_swap preview |
|---|---|---|---|
| Size, rate | 1080×1920, 30/30 fps | 540×960, 15/15 fps | 540×960, 15/15 fps |
| Frames (packets = decoded) | 1,800 = 1,800 | 896 = 896 | 900 = 900 |
| Timestamp step | 0.033333–0.033334 s | 0.066666–0.066667 s | same |
| Codec | H.264 High, yuv420p, level 4.0 | H.264 High, yuv420p | H.264 High, yuv420p |
| Audio | AAC 48 kHz stereo 192 kb/s | same | same |
| Duration video / audio | 60.000 / 60.000 s | 59.733 / 59.733 s | 60.000 / 60.000 s |
| Faststart (moov before mdat) | yes | yes | yes |
| Integrated loudness | −14.0 LUFS | −14.1 LUFS | −13.9 LUFS |
| True peak | −1.7 dBTP | −2.2 dBTP | −1.7 dBTP |
| Clipped samples | 0 | 0 | 0 |
| Silences > 1.5 s | none | none | none |
| Black frames | 0 | 0 | 0 |
| Longest unchanged picture | 0.2 s | 0.0 s | 0.0 s |
| Sound onsets measured / worst / median error | 12 / 17 ms / 6.5 ms | 10 / 18 ms / 6 ms | 11 / 66 ms / 6 ms (66 ms = 1 preview frame) |
| File size | 16.7 MB (2.2 Mb/s) | 6.1 MB | - |

## Probe results, measured

| Probe | pizza_heist | last_slice | gift_swap |
|---|---|---|---|
| Bone lengths (max variation) | 0.0 % | 0.0 % | 0.0 % |
| Joint pops | **12** | **14** | **9** |
| Longest frozen stretch | 0.0 s | 0.0 s | 0.0 s |
| Planted-foot slide | 3.1 px | 3.5 px | 3.7 px |
| Blinks (fully closed) / longest gap | Max 19, Zoe 20 / 4.7 s | Max 19, Zoe 20 / 4.7 s | Sam 23, Lia 19 / 6.5 s |
| Breathing period | 3.5–3.6 s | 3.5–3.6 s | 3.6 s |
| Held prop distance from hand | 0.0 px | 0.0 px | 0.0 px |
| Largest prop step outside throws | ≤90 px | ≤90 px | ≤90 px |
| Closest two characters | 515 px | 498 px | 484 px |
| Focus in frame after moves settle | 100 % | 100 % | 100 % |
| Fastest camera move (px/frame) | **228** | **785** | **713** |
| Duration / acts / events / references / captions / sounds-in-beats | pass | pass | pass |

## Visual inspection (by eye)

Looked at: the production contact sheet, the gift_swap preview contact sheet,
and full-resolution frames at 4.0 s, 5.1 s, 34–37 s, 44 s, 45.8 s and 31.2 s.

- **Good:** proportions stay constant; outlines clean; floor, counter, shelves
  and clock stay consistent between shots; the pizza box and the slice stay on
  the table until grabbed, then in the hand; captions are bold, outlined and
  readable at phone size; speech bubbles ("Fine. Nobody eats it.") readable;
  expressions read (shock, smug, angry); the comic beats land (the stare-off,
  the fall with the slice flying, the final bite).
- **V1 (not a defect):** 4.03 s, the validator flagged a picture blip; frames
  119–123 show Zoe's shock jolt with the "!" at 2.2× zoom. Intended.
- **V2 (not a defect):** 35.0–37.5 s, "Truce." over an empty table: the story
  sends both characters `offscreen_left` / `offscreen_right`. Intended; the
  focus probe now exempts story exits.
- **V3 (not a defect):** 31.2–31.7 s, micro camera shake on the stare-off.
  Intended.
- Defects seen by eye are Q02, Q04, Q05 below.

## Defects

| ID | Severity | Owner | Summary | Status |
|---|---|---|---|---|
| Q01 | MEDIUM | Agent 1 (animation/rig2d) | Limbs snap in one frame: 9–14 pops per template | OPEN |
| Q02 | HIGH | Agent 3 (shorts/camera.py) | Camera jumps to another framing for 2 frames inside a shot | OPEN |
| Q03 | MEDIUM | Agent 3 (shorts/camera.py) | Smooth transitions move up to ~230 px per frame | OPEN |
| Q04 | LOW | Agent 3 (shorts/effects.py, captions.py) | The "!" reaction VFX covers the caption | OPEN |
| Q05 | LOW | Agent 3 (shorts/captions.py) | Caption wraps a single word ("it") onto its own line | OPEN |
| X09 | MEDIUM | Agent 2 (shorts/skit.py) | Compiled `story.json` does not always re-validate (reported by Agent 6) | OPEN, confirmed still listed |

### Q01: one-frame limb snaps (MEDIUM, Agent 1)

- **Reproduce:** `python scripts/qa/run_probes.py`, probe "no joint pops".
- **Expected:** a joint moves at most a little more than its neighbours'
  steps (no single-frame jump).
- **Actual:** 35 pops across the three templates, 90–228 px in one frame at
  30 fps. 22 of them happen the frame foot IK engages or releases (e.g.
  pizza_heist Max 2.53 s: the left knee jumps 165 px when `l_foot` goes from
  set to `None` as the reach starts; last_slice Max 35.13 s 143 px when a
  walk plants). Others are an elbow flipping its bend side while the
  character turns (pizza_heist Zoe 43.43 s, 222 px: `bend_sign` + → − while
  `turn` crosses 0.6), and arm gestures that change pose in one frame
  (talk/listen, e.g. gift_swap Sam 11.10 s, 172 px).
- **Seen by eye:** last_slice 45.80–45.87 s, Max's hand jumps off the slice
  tip for a frame during the grab. In close shots the leg snaps are off
  screen.
- **Suggested fix:** blend foot IK in and out over 3–4 frames (weight, not
  on/off); keep the elbow on the same side through a turn (hysteresis on the
  bend sign); ease arm-gesture keys instead of switching.
- **Verify:** `tests/test_qa_release.py::test_no_joint_pops` goes XPASS.

### Q02: camera glitch mid-shot (HIGH, Agent 3)

- **Reproduce:** last_slice, `short.camera.at(t)` for frames 1072–1081.
- **Expected:** inside the wide shot 35.0–37.5 s (transition "smooth"), the
  camera moves continuously.
- **Actual:** frames 1075 → 1076 jump from (cx 1038, cy 1068, zoom 0.92) to
  (494, 1234, 1.09) for two frames, then to (1026, 1145, 0.99). The whole
  picture jumps 785 px. Seen in the production MP4: frames 1076–1077 show a
  close framing of Max between two empty-table frames.
  `test_smooth_transitions_have_no_jumps` does not catch it because it is not
  at a shot transition; it seems to happen when the focus character (Max)
  leaves the stage.
- **Suggested fix:** when the tracked focus goes off stage, hold the last
  framing (or pan to the shot's other subject) instead of re-solving framing
  from the off-stage position; add a per-frame continuity test inside shots.
- **Verify:** `test_camera_smooth[last_slice]` stops failing at 35.87 s.

### Q03: very fast "smooth" transitions (MEDIUM, Agent 3)

- **Reproduce:** probe "smooth camera" (frame corners, on-screen px per frame).
- **Actual:** 8 moves per template above 70 px/frame, typically 130–230 px/frame
  over 0.4–0.6 s transitions (pizza_heist 1.73–1.90 s up to 193 px;
  last_slice 22.80–23.03 s up to 229 px). They read as snap zooms rather than
  smooth moves.
- **Suggested fix:** lengthen transitions that move far (duration from the
  distance), or call them whips on purpose.
- **Verify:** probe "smooth camera" passes on the templates.

### Q04: VFX over the caption (LOW, Agent 3)

- **Actual:** last_slice 3.9–4.1 s, the red "!" over Zoe's head sits on top of
  the caption "ONE slice left…" (production frames 119–123).
- **Suggested fix:** keep head VFX out of the caption box (captions already
  avoid the focus face; VFX should avoid the caption).

### Q05: caption orphan word (LOW, Agent 3)

- **Actual:** gift_swap opening caption "A gift with no name on it" wraps with
  "it" alone on line two.
- **Suggested fix:** balance the lines when wrapping.

## Release recommendation (Agent 7, commit a13f091; superseded below)

**Not approved for production release.** Gate status:

| Gate | Status |
|---|---|
| No CRITICAL defects | yes |
| No HIGH defects | **no: Q02 is open** |
| Automated tests pass | yes (xfails are only the listed defects) |
| Preview inspected | yes |
| MP4 validation | yes (production and both previews pass) |

The file format, timing, frame count and audio meet every target, and the
motion is clean apart from Q01–Q03. Fix Q02 (and ideally Q01 and Q03), then
re-run `run_probes.py`, render, `validate_render.py`, and look at the frames
again before approval.

## Integration re-test (commit e5e8374)

Re-run after Agent 8's integration fixes (X10–X13), on a clean tree.

| Check | Result |
|---|---|
| Full suite | 362 passed, 1 skipped, 0 xfail |
| Probes | 19 / 19 pass on all 3 templates; joint pops 0 / 0 / 0; fastest camera 126 / 117 / 133 px per frame (limit 133.3) |
| Previews (540×960, 15 fps, full length) | 3 / 3 pass `validate_render.py --mode preview` (`docs/qa/*_preview.qa.md`) |
| Production (last_slice) | pass: 1,800 frames, 1080×1920, 30 fps, h264 + aac, −14.0 LUFS, −1.7 dBTP, sync ≤ 17 ms (`docs/qa/last_slice_production.qa.md`) |
| By eye | last_slice 35.8 s: wide shot now glides as Max walks off (Q02 gone); pizza_heist 2.3 s walk into reach: legs bend through, no snap; 4.03 s blip is the intended shock jolt |

| Defect | Status |
|---|---|
| Q01 | **fixed** (X10, X11) |
| Q02 | **fixed** (X12) |
| Q03 | **fixed** (X13) |
| Q04, Q05 | open, LOW |

**Approved for production release**: no CRITICAL or HIGH defect, tests
pass, previews inspected, MP4 validation passes.
