# Final release report

Written by Agent 8 (Senior Integration and Release Engineer). Every number
below was measured on the frozen commit; nothing here is copied from an
earlier run.

## Summary

| Item | Value |
|---|---|
| Release commit (frozen, clean tree) | `e5e83747e166943e05d52c2938dac0ddf02b4e05` |
| Branch | `claude/optimistic-allen-b2d5fc` |
| Merged to `main` | yes, with the owner's approval: PR #1, merge commit `b07b43e` |
| Story rendered | `last_slice` template ("The Last Slice of Pizza") |
| QA recommendation | **approved** for production (see `docs/QA_REPORT.md`, "Integration re-test") |
| Production render | 1,800 frames in 81 s render / 91 s end to end, 4 CPU container, 0 retries |
| Production MP4 | `youtube_short.mp4`, 16.91 MB, SHA-256 `398ed38eda6088318df0ed806f815c4e9872ad29e82f77944355853fafdbfd98` |
| GitHub Actions artifact | production run dispatched after the merge (run 51312939347); its result is not recorded here |

## Output specification, measured (`scripts/qa/validate_render.py --mode production`)

| Target | Measured | |
|---|---|---|
| 1080×1920 | 1080×1920 | pass |
| 30 fps | r_frame_rate 30, avg 30.0, packet step 0.03333 s | pass |
| 1,800 frames | 1,800 packets, 1,800 decoded frames | pass |
| 55–60 s | 60.0 s | pass |
| H.264 yuv420p | h264 High, level 4.0, yuv420p | pass |
| AAC | aac, 48 kHz, stereo, 192 kb/s | pass |
| −14 LUFS | −14.0 LUFS integrated | pass |
| ≤ −1 dBTP | −1.7 dBTP, 0 clipped samples, no silences | pass |
| A/V sync | audio and video both 60.0 s (drift 0.0 s); 12 isolated sound onsets measured against their timeline events: median 6.5 ms, worst 17 ms | pass |
| faststart | moov before mdat (validator check) | pass |
| picture | 0 black frames, longest still 0.4 s; 1 blip to review at 4.03 s, looked at: the intended "shock" jolt | pass |

The renderer's own `check()` and `scripts/validate_video.py --loudness`
passed on the same file.

## Modules integrated

Story (Agent 2) → timeline → animation (Agent 1) / props and camera
(Agent 3) / captions / sound cues (Agent 4) → director (Agent 8) → renderer
and encoder (Agent 5) → mixer and loudness (Agent 4) → MP4 validation
(Agents 5 and 7) → workflows (Agent 6).

| Seam | Checked by |
|---|---|
| Story JSON → timeline: the compiled story re-validates (X09) | `tests/test_integration_release.py::test_compiled_story_round_trips` (3 templates) |
| Timeline → performers, prop world, camera, captions, sounds | `test_timeline_drives_every_module` |
| Character-local → world coordinates (contract §2) | `test_coordinate_convention` |
| Renderer → mixer → FFmpeg | production and preview renders above |
| DevOps → CLI and validation | `tests/test_workflows.py`, `actionlint` (0 findings) |

## Integration fixes (this release)

The QA report blocked release on Q02 (HIGH) with Q01/Q03 open. Fixed at the
seams, each recorded on the task board for its owner to review:

| Task | Owner | Fix |
|---|---|---|
| X10 | Agent 1 | `Pose.feet_w`: the legs blend between planted feet and posed angles, bending the knee on the way, instead of snapping when a walk starts or stops; changing foot mode takes ≥ 0.3 s (`FEET_BLEND`); talk gestures start and end on the resting arm; reach FK stays aligned after a blend |
| X11 | Agent 1 | arm IK swings the elbow between its two answers (`ELBOW_SWAP`) instead of flipping sides when a carried hand crosses the body |
| X12 | Agent 3 | a wide shot glides 0.8 s to its new framing when someone walks on or off stage (Q02, was a 785 px jump for 2 frames) |
| X13 | Agents 3 / 8 | smooth transitions count the zoom in their length (≤ 1.3 s, ≤ 70 % of the shot); the director eases framing widths between beats |
| QA probes | Agent 7 | camera limit set to the contract's 4,000 px/s; a foot being blended is not "planted"; joint pops off stage are ignored |

Result: joint pops 12 / 14 / 9 → 0 / 0 / 0; fastest smooth camera move
228 / 785 / 713 → 126 / 117 / 133 px per frame (limit 133.3) on
pizza_heist / last_slice / gift_swap.

## Tests (commit `e5e8374`)

| Check | Result |
|---|---|
| `python -m pytest -q tests/` | **362 passed, 1 skipped, 0 failed, 0 xfail** (184 s) |
| `tests/test_workflows.py` with actionlint/shellcheck | passed (7 skips are checks that need tools only CI has) |
| `actionlint .github/workflows/*.yml` | 0 findings |
| `scripts/qa/run_probes.py` | 19 / 19 probes pass on all 3 templates (`docs/qa/probes.md`) |

## Preview (QA input)

All three templates rendered at 540×960, 15 fps, full length, and passed
`validate_render.py --mode preview`:

| Template | Frames | Render | Loudness | Peak | Worst sync |
|---|---|---|---|---|---|
| last_slice | 900 | 17 s | −14.0 LUFS | −1.7 dBTP | 17 ms |
| pizza_heist | 897 | 15 s | −14.1 LUFS | −2.2 dBTP | 18 ms |
| gift_swap | 900 | 15 s | −13.9 LUFS | −1.7 dBTP | 66 ms |

Looked at by eye: contact sheets, the walk-off at 35.8 s (now a glide), the
walk-to-reach at pizza_heist 2.3 s, the grab at 45.8 s.

## Artifact

The brief asks for the MP4 to be uploaded through GitHub Actions. That has
**not happened**: `generate-video.yml` exists only on this branch, and
GitHub can dispatch a workflow only from the default branch. Once the owner
merges the branch to `main`, run **Actions → Generate YouTube Short → Run
workflow** (mode `production`); it uploads the artifact
`youtube-shorts-video` (MP4, story, validation, agent board, contact sheet;
14-day retention). After the merge, the production run 51312939347 was started; whether it succeeded is not claimed here. Check the run page for the `youtube-shorts-video` artifact.

The validated MP4 from this release was produced in the integration
container and handed to the owner directly.

## Branches merged

`claude/optimistic-allen-b2d5fc` → `main` (PR #1, `b07b43e`), approved by the owner. Before that, all agents worked on `claude/optimistic-allen-b2d5fc`; there were no
other branches to merge, no conflicts and no force-pushes.

## Remaining limitations

- Q04 (LOW): the head "!" effect can be drawn over the caption (last_slice 4.0 s).
- Q05 (LOW): a caption can wrap one orphan word (gift_swap opening).
- gift_swap has one sound onset 66 ms from its event (preview); within the 80 ms limit.
- LLM-written stories (Groq) and the hosted GitHub run are untested here; templates were used.
- The cross-owner fixes X10–X13 are waiting for their owners' review.
