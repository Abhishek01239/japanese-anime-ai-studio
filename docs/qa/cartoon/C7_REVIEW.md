# C7 review: cartoon engine after C0–C5

**Reviewer:** C7 (independent; no engine file was changed).
**Commit reviewed:** the C5 commit on `claude/optimistic-allen-b2d5fc`.
**Method:** I ran `scripts/qa/cartoon_review.py` on three review clips:

- the 10 s acting scene;
- a turn, walk and run clip;
- C3's four voiced lines.

The review used 13 probes, a 1080×1920 / 30 fps QA render of the acting scene,
`validate_render.py` on every MP4, and eight sheets reviewed by eye
(`docs/qa/cartoon/c7/`).

## Re-review after the blocking fixes

Re-run of `scripts/qa/cartoon_review.py` after the fixes for Q2, Q3 and Q4.

| ID | Was | Now |
|---|---|---|
| Q2 | HIGH: feet skate 135 px in the pickup | **Fixed.** C5 `pickup` now plants the feet by IK where the previous beat left them; the squat is a hip drop over bent knees. After the lift, a settle step (one lifted foot, then the other) moves the feet onto the idle stance. Worst slide in the acting scene: **23 px**, all of it in beat blends owned by C2 (Q5). The new test `test_pickup_with_a_rig_keeps_the_feet_planted` checks the feet stay planted, that every moving foot is lifted, and that the feet end on the idle stance. |
| Q3 | HIGH: `validate_render` crashes on silent audio | **Fixed** (board X23). `shorts_mixer.loudness` parses `-inf`, so a silent track is reported as `MEDIUM silences`. New test `test_loudness_of_digital_silence`. |
| Q4 | HIGH: the 10 s preview is silent and 1280×720 | **Fixed.** `acting_preview.py` now mixes a soundtrack through the Shorts mixer: footsteps on the solved foot plants (checked within a frame of the heel contacts), pop, whoosh, gasp, the grip click, jiggle boings and the take's boom, plus ducked music. Measured **−14.1 LUFS, −1.8 dBTP, no clipping**. `--portrait` also writes `acting_scene_1080x1920.mp4`, which **passes `validate_render.py --mode production --partial --frames 300` with no issues**: 1080×1920, h264 High, yuv420p, 30/1, 300 frames, 10.000 s, faststart, AAC, A/V drift 0.0 s. |
| Q1 | CRITICAL: no cartoon path in the production pipeline | **Open** (C6). The preview script now produces a valid voiced 1080×1920 file. The director, renderer and workflow still cannot. |

| Gate | Status now |
|---|---|
| G1 | Conditional: user approval needed. Q10 and Q11 are open (MEDIUM). |
| G2 | **Passes on the acting scene: no HIGH defects left.** Q5, Q6 and Q9 are open (MEDIUM). |
| G3 | Conditional: user approval needed. Q7 and Q8 are open (MEDIUM). |
| G4 | **Still rejected.** Only Q1 remains, but it is critical: the file has to come from the production pipeline, not a preview script. |
| G5 | Blocked by Q1. |

**Production is still not approved:** 1 critical defect (Q1) is open; there are
no high-severity defects left.

## Verdict (first review)

| Gate | Status | Why |
|---|---|---|
| G1: first character art | **Conditional.** No critical or high defects. | Two MEDIUM art notes (Q10, Q11). The user has not approved Max yet. |
| G2: rigging and movement | **Rejected** | HIGH: the feet skate during the pickup (Q2) |
| G3: face and lip-sync | **Conditional.** No critical or high defects. | Two MEDIUM timing notes (Q7, Q8). The user has not approved yet. |
| G4: full 10 s preview | **Rejected** | CRITICAL: the pipeline has no cartoon 1080×1920 path (Q1). HIGH: the preview is silent and 1280×720 (Q4), and the validator crashes on silence (Q3). |
| G5: full-length production | **Blocked** | Needs G4 and C6e |

**Production is not approved.** 1 critical and 3 high-severity defects are open.

## Test results

The full suite: 897 passed, 1 skipped (before this review), plus
`tests/test_cartoon_qa.py`, 8 passed. The engine's own tests all pass. The
defects below are the ones those tests do not look for.

| Probe | Clip | Result | Limit |
|---|---|---|---|
| Parts attached (all views, flipped) | rig | **pass**, 0.0 units | ≤ 1 |
| Far arm behind the torso | rig | **pass** | 0 |
| Joint gaps (alpha at 11 joints) | acting, turn | **pass**, coverage 1.0 | ≥ 0.9 |
| View flicker | acting, turn | **pass** (12 view changes, none reverting) | 0 reverts in 0.3 s |
| Held prop on the grip | acting | **pass**, 0.0 px | ≤ 1 px |
| Smears | acting | **pass**: 8 frames (2.7 %), longest run 3 | 3 in a row, 10 % |
| Smears | turn | **fail**: longest run 4 (frames 192–195) | 3 |
| Foot sliding | acting | **fail**: 135 px (pickup 6.0–8.6 s) | 6 px |
| Foot sliding | turn | **fail**: 55 px (run stop 8.7 s), 36 px (turning in place) | 6 px |
| Lip-sync M/B/P | lipsync | **pass**, 6 of 6 | all |
| Mouth minimum hold | lipsync | **fail**: 2 closures held 1 frame | 2 frames |
| Face alive while speaking | lipsync | **fail**: 0.5 s frozen at 3.63 s | 0 |
| Determinism | acting, turn | **pass**: identical in reverse order | 0 px |
| Picture blips (encoded) | 1080×1920 render | **pass** | 0 |
| In frame | 1080×1920 render | **pass**, 100 % | 100 % |

## Technical checks

| File | Result |
|---|---|
| `output/qa/cartoon/acting_1080x1920.mp4` (QA render) | Passes on: 1080×1920; h264 High; yuv420p; 30/1 constant frame rate; 300 frames; 10.000 s; timestamps evenly spaced from 0; faststart (moov before mdat); AAC. Audio is silence muxed in by QA, so validate_render crashed (Q3). 2.6 MB, 2.1 Mb/s. |
| `output/cartoon/acting/acting_scene.mp4` (C5 preview) | Wrong size (1280×720) and **no audio stream** |
| `output/cartoon/lipsync/lipsync_preview.mp4` (C3 preview) | Wrong size (1280×720). The rest passes: 302 frames, A/V drift −19 ms, no clipping, true peak −3.3 dBTP. Loudness is **−20.4 LUFS mono**, not −14 (Q12). |

No missing or corrupted frames were found in any file (frames decoded =
frames encoded). No asset failed to load and no rendering errors were logged.

## Performance

| Measure | Value |
|---|---|
| Figure only at 1080×1920 scale, ink and paint, springs and smears | 24–39 ms/frame, depending on the run |
| Full QA frame at 1080×1920 (background, prop, figure, snapshot, pipe to ffmpeg) | 55–58 ms/frame |
| 1,800-frame Short at that rate, one core | about 1 min 45 s |

The budget is 150 ms. Performance is not a risk.

## Defects

| ID | Severity | Owner | Where | Defect | Required fix |
|---|---|---|---|---|---|
| Q1 | **CRITICAL** | C6 | Pipeline | Nothing in the production pipeline renders the cartoon style at 1080×1920 / 30 fps with a voiced mix. The C6 rows on the board are not started. Every preview so far is a 1280×720 script output, so G4 and G5 cannot be judged on real output. | C6a/C6e: a `style: cartoon` path through the director and renderer. G4 must then be re-run on its output. |
| Q2 | **HIGH** | C5 | Acting, 6.0–8.6 s, `crops_legs.jpg` | **Foot skating in the pickup.** Stage x stays at 40, but both feet travel about 90 units forward into the squat, then slide about 130 units back during the lift while planted (left ankle x 132 → 36 → 0 at y = 335). That is 135 px at 1080×1920. | Keep the feet planted through `pickup` and `side_squat` (bend the knees, move the pelvis), or make the move an explicit step with the foot lifted. Then re-run probe 10. |
| Q3 | **HIGH** | Agent 4 | `audio/shorts_mixer.py: loudness` | `validate_render.py` crashes on a digitally silent track: the ebur128 summary has no numeric peak, so `re.search(...).group` fails on None. Any silent or near-silent preview cannot be validated. | Parse `-inf` and treat it as silence, then report it as a finding. Add a test with a silent AAC track. |
| Q4 | **HIGH** | C5, C6 | `acting_preview.py` | The 10 s acting preview has no audio (no footsteps, no reaction sound, no music) and is 1280×720. G4 needs audio synced to the action. | Render the G4 preview through the C6 path, with SFX cues for footsteps, grab and take. |
| Q5 | MEDIUM | C2 | Turn clip 0–4.2 s and 8.7 s; acting 2.7 s and 4.6 s | Feet slide 26–55 px when turning in place, stopping from a run and blending walk → notice. The stance changes without a step. | Plant the feet across beat blends and view turns: use IK to the last foot plant, or add a step. |
| Q6 | MEDIUM | C5 | Turn clip frames 192–195 (6.4–6.5 s) | The figure is smeared for **4 frames in a row**. The whole-figure turn smear (192–194) overlaps the leg smears (193–195). Each group stays within 3, but the viewer sees 4. | Apply the 3-frame cap to the figure as a whole, or suppress leg smears during the turn smear. |
| Q7 | MEDIUM | C3 | Lipsync 2.83 s and 8.33 s | Two M/B/P closures are held for **1 frame** (`CLOSE_MIN` = 1/30 s). At 30 fps a 1-frame closure reads as a flicker. | Hold closures for at least 2 frames (borrow the frame from the neighbouring vowel). |
| Q8 | MEDIUM | C3 | Lipsync 3.63 s, line 2 ("Hmm. Was it you…") | The mouth stays on `etc` for 0.5 s while the line is still playing. The face looks frozen on the word. | Break long `etc` runs with the phoneme detail, or add a small jaw drift. |
| Q9 | MEDIUM | C2 | Acting 0.67 s, 2.0 s, 5.33 s; `contact_1080x1920.jpg` | **The walk's forward arm swings up to horizontal.** On the tiptoe it reads as reaching rather than walking. | Limit the walk's forward swing to about 35–45° (a tiptoe can keep the arms close). |
| Q10 | MEDIUM | C1 | `turnaround.jpg` 2.5 s, `walk_cycle.jpg` | **The side-view torso reads almost front-on** (chest stripe level, both sleeves visible) while the head is in full profile. Walking side-on, Max looks twisted at the neck. | Narrow the side torso, angle the stripe and hide most of the far sleeve. Or accept it as a style cheat (C0 decision, then the user at G1). |
| Q11 | MEDIUM | C1, C3 | Three-quarter and side heads (`mouths.jpg` 2.86 s, `run_cycle.jpg`) | A dark vertical stroke between the ear and the eye reads as a stray mark (a misplaced brow?). It is on every non-front frame. | Confirm the intent (a sideburn?). If it is a sideburn, draw it in hair colour and shape; otherwise remove it. |
| Q12 | LOW | C3 | Lipsync preview audio | −20.4 LUFS, mono. This is acceptable in a preview only because the production mixer normalises. | Nothing for C3; C6's production mix must hit −14 LUFS. |
| Q13 | LOW | C2 | Turn clip 3.33–3.40 s | The 180° turn shows the front view for 2 frames and the three-quarter for 3. It reads as a snap, which is acceptable, but with no anticipation. | Add a blink or a head lead on fast turns. |
| Q14 | LOW | C5 | Acting 8.0 s | `inspect` holds the box at waist height, half hidden by the hand. The beat does not read as looking at the box. | Raise `hold_at` toward chest or face height and turn the box toward the camera. |
| Q15 | LOW | C5 | QA render captions | The preview captions are 22 px, tiny at 1080×1920. Preview tool only. | Scale the caption font with the frame height. |

## Checked by eye and found OK

- **Proportions and appearance:** consistent in every frame of every sheet.
- **Joints:** no gaps and no broken bends at shoulders, elbows, wrists, hips, knees or ankles (`crops_arms.jpg`, `crops_legs.jpg`).
- **Hands:** placement is right, and the prop sits in the fingers at contact, while held, during the jiggle and during the take.
- **Expressions:** the double take, startle, surprise and curiosity read clearly. The eyes are clean and blinks fully close.
- **Line, shadow and colour:** ink weight, cel shading, ground shadow and palette are consistent from frame to frame. There is no flicker (probe 9).
- **Layering:** the far arm stays behind, hands are over the prop, and there are no clipping errors.
- **Animation:** anticipation and overshoot are present in notice, react and take. Hair and hands follow through, and the smears are brief and placed on fast moves.
- **Run cycle:** good contact, passing and flight poses; strong forward lean; arms pumping opposite to the legs.

**Not reviewed:** character interactions (only one character exists, which is
C1c's work) and audio quality in context (no voiced cartoon scene exists
beyond C3's lines).

## Evidence

| Sheet | Shows |
|---|---|
| `c7/contact_1080x1920.jpg` | The acting scene, every 0.67 s, from the QA render |
| `c7/key_poses.jpg` | Notice, react, reach, grip, inspect and take |
| `c7/turnaround.jpg` | Front, three-quarter, side and mirrored side, walk, run |
| `c7/walk_cycle.jpg`, `c7/run_cycle.jpg` | The cycles, frame by frame |
| `c7/crops_arms.jpg`, `c7/crops_legs.jpg` | Joint close-ups |
| `c7/mouths.jpg` | M/B/P closures and open vowels |
| `output/qa/cartoon/cartoon_review.json` | Every probe value and every validation result (not committed; regenerate it with the script) |

## Re-review

After Q1–Q4 are fixed, run:

```bash
python scripts/qa/cartoon_review.py
```

Then repeat G2 and G4 on the C6 output.
