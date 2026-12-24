# Cartoon QA plan (C7)

The independent check that the cartoon engine looks professional, not just
that its tests pass. C7 measures and looks. It never edits another agent's
files: each defect goes to its owner, through C0, with a severity.

## Tools

| Tool | Purpose |
|---|---|
| `qa/cartoon_probes.py` | Probes over a `Clip`: one figure, its poses and its stage x over time |
| `scripts/qa/cartoon_review.py` | Builds the review clips and runs every probe. Renders a 1080×1920 / 30 fps QA cut, validates the MP4s and writes the sheets (`docs/qa/cartoon/c7/`) and `output/qa/cartoon/cartoon_review.json`. |
| `scripts/qa/validate_render.py` | Container, video, timing, audio, loudness and sync checks (shared with the stickman program) |
| `tests/test_cartoon_qa.py` | Each probe passes clean input and catches a planted defect |

Run the full review (about 3 minutes on one CPU):

```bash
python scripts/qa/cartoon_review.py
```

## Severity

| Severity | Meaning | Gate effect |
|---|---|---|
| CRITICAL | Output is wrong or missing (no video, corrupt file, broken rig, wrong size or frame count in production) | Blocks every gate it touches |
| HIGH | A viewer notices at normal speed (foot skating, parts detached, out-of-sync mouth, a crash in the pipeline) | Blocks the gate and production |
| MEDIUM | A careful viewer or an animator notices (short pops, a 1-frame mouth, weak profile) | Must be fixed or accepted by C0 before G4 |
| LOW | Polish | Tracked |

No gate passes, and production is never approved, while a CRITICAL or HIGH
defect is open.

## Probes and limits

| # | Probe | Limit | Severity |
|---|---|---|---|
| 1 | Each part's pivot sits on its joint, in all views, flipped or not | ≤ 1 unit | CRITICAL |
| 2 | Joint gaps: alpha coverage around elbows, knees, shoulders, hips, wrists and neck | ≥ 0.9 | HIGH |
| 3 | View flicker: no view reverts within 0.3 s | 0 | HIGH |
| 4 | The far arm and hand are behind the torso in turned views | 0 | HIGH |
| 5 | Lip-sync: MBP within 1 frame of every M/B/P | all | HIGH |
| 5b | No mouth shape held for under 2 frames | 0 | MEDIUM |
| 6 | Face alive: the mouth changes within every 0.5 s of speech | 0 | HIGH |
| 7 | Determinism: frames rendered forwards and backwards are identical | 0 px | CRITICAL |
| 8 | Frame budget: the figure at 1080×1920, one core | ≤ 150 ms | MEDIUM |
| 9 | Picture blips: one-frame pops in the encoded video | 0 | HIGH |
| 10 | Foot sliding: a planted foot drifts along the ground | ≤ 6 px at 1080×1920 | MEDIUM; HIGH when over 50 px |
| 11 | In frame: the figure inside 1080×1920 with 4 % side margins | 100 % | MEDIUM |
| 12 | Smears: at most 3 frames in a row on the figure, under 10 % of frames | — | MEDIUM |
| 13 | A held prop sits on the grip point | ≤ 1 px | HIGH |

## Looked at by eye, at every gate

Every frame sheet and clip is reviewed by eye for the following:

- proportions and consistency of the character;
- joint alignment and natural bends;
- three-quarter and side views, and turning;
- hand placement and prop contact;
- expressions and lip-sync timing;
- outline, shadow and colour consistency;
- layering, clipping, glitches and flicker;
- walk and run cycles;
- anticipation, follow-through, secondary motion and smears;
- interactions between characters.

## Gates

| Gate | Passes when | Evidence |
|---|---|---|
| G1: first character art | Probes 1, 2 and 4 pass. The turnaround sheet has no MEDIUM or worse defect, or C0 accepted it. **The user approves Max.** | Turnaround, crops |
| G2: rigging and movement | Probes 1–4 and 10–13 pass. Walk, run and turn sheets reviewed. No HIGH defect. | Walk, run, turnaround and contact sheets |
| G3: face and lip-sync | Probes 5, 5b and 6 pass on voiced lines. Mouth close-ups reviewed. **The user approves.** | Mouth sheet, lipsync clip |
| G4: 10 s preview | Made by the engine's own pipeline at 1080×1920 / 30 fps / 300 frames, with audio. `validate_render.py --mode production --partial --frames 300` passes. Probe 9 passes. No HIGH defect. | MP4, contact sheet |
| G5: full-length production | `validate_render.py --mode production --frames 1800` passes (−14 LUFS ±1, true peak ≤ −1 dBTP, A/V drift ≤ 1 frame, faststart). Every probe passes on the full Short. No CRITICAL or HIGH defect. | Actions artifact |
