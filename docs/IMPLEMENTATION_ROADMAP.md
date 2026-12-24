# Implementation roadmap: cartoon puppet engine

Phases, their order and the gates between them. Owner: the orchestrator (C0).
Tasks and live status: [AGENT_TASK_BOARD](AGENT_TASK_BOARD.md) (C-rows).
Design: [CARTOON_ENGINE_ARCHITECTURE](CARTOON_ENGINE_ARCHITECTURE.md).

**Rules for every phase:**

- An agent edits only the files it owns. Each delivery reports its changed
  files, the tests it ran (with their output), and preview images or renders.
- Nothing is `COMPLETED` without passing tests on a recorded commit. Visual
  features also need a preview render reviewed by C7 and C0.
- The existing stickman path stays the default and keeps passing the whole
  test suite at every step.
- No cast expansion before gate G1 (the user approves the first character).

## P0: Contracts (C0)

- **Deliverables:**
  - the architecture, asset schema, roadmap and agent prompts docs;
  - SHARED_INTERFACES §14;
  - the C rows on the board;
  - `animation/cartoon/interfaces.py`;
  - `schemas/character.schema.json`;
  - `tests/test_cartoon_interfaces.py`.
- **Exit:** the interface tests pass and the whole suite stays green. Done in
  this commit.

## P1: First character prototype, front view first ("Max")

| Step | Agent | Work | Depends on |
|---|---|---|---|
| 1a | C1 | Max, **front view**: all body parts, 7 hands, the face (7 eyes, 5 brows, 17 mouths), `character.json` with three views (front art copied into `three_quarter` and `side` for now, so the package validates). | P0 |
| 1b | C4 | SVG subset importer, tapered ink, boil variants, far tint, `PartArt`, all on a test fixture SVG. | P0 |
| 1c | C3 | `audio/phoneme_timing.py` (sidecar), phoneme → viseme map, `LipSyncTrack`, `viseme_at`, fallback. Tested on real Kokoro output. | P0 |
| 1d | C7 | Cartoon QA plan, probe skeleton, review-sheet tool. | P0 |
| 2 | C2 | Loader and validator, `check_character.py`, `CartoonCharacter` (front view): parts on bones, z order, hands placed, `anchor()`. | 1a, 1b |
| 3 | C3 | `face.py` on the front view: expressions, blink, pupils, visemes. | 1a, 1b, 1c |
| 4 | C6 | `--style cartoon` in the director, a `DrawContext` with speech tracks, the TTS sidecar hook, `preview_character.py` (sheets plus a 10 s test clip: idle, walk, talk with Kokoro, point, fist, wave). | 2, 3 |
| 5 | C7 | Probes and review of the preview. C0 reviews too. | 4 |
| 6 | C1 | `three_quarter` and `side` views of Max. | 5 (front style accepted by C0) |
| 7 | C2 and C3 | View switching with the dead band, mirroring, and the face in every view. | 6 |
| 8 | C6 and C7 | Full Max preview: turnaround, a turn-in-place clip, and a 20 s acting clip at 540 × 960 15 fps plus 1080 × 1920 stills. Benchmark. | 7 |

**Gate G1 (user approval).** The user sees:

- the turnaround sheet (front, three-quarter, side);
- the expression, viseme and hand sheets;
- the 20 s voiced acting clip;
- the benchmark numbers.

Only on the user's approval does P2 start. Requested changes loop back to
steps 6–8.

## P2: Acting polish (still Max only)

| Step | Agent | Work |
|---|---|---|
| 9 | C5 | Secondary chains (hair, clothing), smear frames, hand-shape acting rules, the props bridge (cookie, cup and the rest stay in the hand in every view). |
| 10 | C4 | Polish: line weight by depth and size, rim and shade tuning, boil strength. |
| 11 | C6 | Performance work to meet the §6 budget. Cache sharing across render workers. |
| 12 | C7 | Probes for chains (no state between frames: same frame twice gives the same pixels), smear limits, prop grip in all views, frame-time budget. |

**Gate G2:** a preview of a full story (`cookie_chase`, 540 × 960, 15 fps)
with Max in cartoon style, and every other cast member falling back to a stick
figure. QA passes, and C0 approves.

## P3: Cast expansion

| Step | Agent | Work |
|---|---|---|
| 13 | C1 | The second character, Zoe, from the same design system: new shapes and palette, every view. Then a parametric template, so new characters come from the script. |
| 14 | C6 | Optional story field `characters[].asset` (X-row in the old Agent 2's files). Cartoon style uses packages for the whole cast, and production fails loudly if a package is missing. |
| 15 | C7 | Cast-level checks: relative heights, palette contrast between characters, consistent line weight. |

**Gate G3:** a full cast preview, approved by the user.

## P4: Production

| Step | Agent | Work |
|---|---|---|
| 16 | C6 | Workflow input `style` (default `cartoon` once G3 is passed), planner support, docs (AGENTS.md, README, DEVOPS.md through their owners). |
| 17 | C6 | GitHub Actions production run: 1080 × 1920, 30 fps, 1,800 frames, voiced. |
| 18 | C7 | `validate_render.py` (frames, timestamps, codecs, -14 LUFS, sync), cartoon probes, contact sheet. Release recommendation. |
| 19 | C0 | Final acceptance, release report, merge request to the user. |

**Gate G4 (release):** validation passes, the probes pass, and the user
receives the video.

## Order at a glance

```
P0 ─► (C1 front art ║ C4 ink/import ║ C3 phonemes ║ C7 plan)
        └──────────────┬───────────────┘
                     C2 puppet ─► C3 face ─► C6 wire + preview ─► C7/C0 review
                                                                     │
        C1 3/4 + side ─► C2/C3 views ─► C6/C7 full preview ─► ■ G1 user
        ─► P2 (C5 ║ C4 ║ C6 ║ C7) ─► ■ G2 ─► P3 cast ─► ■ G3 user ─► P4 ─► ■ G4
```
