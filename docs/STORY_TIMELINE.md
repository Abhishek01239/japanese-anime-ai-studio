# Story and timeline engine

Owner: Agent 2 (Story and Timeline Architect). Contract: `docs/SHARED_INTERFACES.md` §3–4 (v1.2).

A story is JSON data. The engine cleans it, checks it, applies comic timing,
fits it to 55–60 s and compiles it into a timeline of events with exact frame
numbers. The existing director (`shorts/director.py`) plays that timeline:
the choreography reads the actions, the camera reads the shots and
transitions, the caption renderer reads the word times, and the mixer reads
the sounds.

```
story.json ──_clean──► check_story (schema + validate) ──► apply_comic_timing
           ──► fit_duration (55–60 s) ──► build_events ──► Timeline
                                                          ├─ shots / transitions / camera_keys()
                                                          ├─ actions (who, state, start, end)
                                                          ├─ captions (+ words)
                                                          ├─ sounds, vfx, lines, music
                                                          └─ events() / to_json() / pacing_report()
```

## Files

| File | What it does |
|---|---|
| `shorts/timeline.py` | Acts, comic timing, duration fitting, word timing, event compiler, `validate()`, `pacing_report()` |
| `shorts/skit.py` | `_clean()` normalises any story (LLM or hand-written) to the vocabulary; `SCHEMA_HINT` is the LLM prompt |
| `shorts/stories.py` | Templates: `last_slice`, `gift_swap`, `pizza_heist` |
| `shorts/story_schema.py` | JSON Schema (`story_schema()`), `check_story()`, `write_schema()` |
| `schemas/story.schema.json` | The generated schema (JSON Schema draft-07), for editors and other tools |
| `scripts/validate_short_story.py` | CLI: problems, timing summary, act spans, pacing warnings, event export |
| `tests/test_story_timeline.py` | 27 tests: structure, events, validation, comic timing, captions, executable example |

## The 60-second structure

| Act | Window | Job |
|---|---|---|
| `hook` | 0–5 s | instant visual hook and a strong reaction |
| `escalation` | 5–35 s | the conflict grows: several gags and camera changes |
| `subplot` | 35–48 s | the sneaky subplot: a secondary action that someone notices |
| `climax` | 48–55 s | the punchline: punch zoom, impact sound |
| `outro` | 55–60 s | ends on the opening framing and caption, so the loop is seamless |

Acts must appear in this order. Old names are aliases: `twist`, `sneak` and
`sneaky_subplot` mean `subplot`; `intro` means hook; `punchline` means
climax; `ending` means outro. `Timeline.acts` gives each act's real span, and
`pacing_report()` warns when one is more than 4 s off its window.

## Comic timing

Put devices on a beat with `"timing": [...]`. `apply_comic_timing` runs once
(it marks the beat), before the duration is fitted.

| Device | Effect |
|---|---|
| `anticipation` | actions start 0.25 s later (a wind-up); the beat grows by 0.25 s |
| `pause` | a 0.4 s reaction pause before actions, caption, sounds and VFX |
| `hold` | +0.6 s on the funniest moment; `fit_duration` never shortens it |
| `fast` | ×0.75 and a hard cut in; never stretched |
| `delayed_punchline` | the last caption word waits 0.6 s; sounds and VFX with `"on": "punchline"` land with it |
| `interrupt` | ×0.7, the next beat cuts in, and a record scratch plays (unless the beat has its own sounds) |
| `callback` | with `"callback": <earlier beat index>`: repeats that beat's camera, caption style and sounds |

## Events and frames

Every event has `start`/`end` in seconds and `start_frame`/`end_frame` with
`frame = round(t * fps)`. `Timeline.events()` returns them all, sorted by
frame and then by kind, and the output is identical for identical input (a
test checks this).

Event types: `scene`, `beat` (with its act), `camera`, `transition`,
`action`, `interaction` (an action with a prop `target` or a place `to`),
`caption` (with its word times), `sound`, `vfx`. Act spans are in
`Timeline.acts`.

Real output for `pizza_heist` at 30 fps (177 events):

```json
{"type": "action", "who": "Zoe", "action": "think", "state": "think", "start": 12.65, "end": 15.45,
 "emotion": "scared", "to": "", "target": "", "start_frame": 380, "end_frame": 464}
```

Export the table with `python scripts/validate_short_story.py --template pizza_heist --timeline events.json`.

## Word-level captions

`word_timings(text, start, end, style, punchline_delay)` gives each word a
`WordTiming(text, start, end, emphasis)`. `*word*` marks emphasis (the stars
are removed).

| Style | Word timing |
|---|---|
| pop, bounce, shake, fade | one word every min(0.13 s, 0.6 s / words) |
| typewriter | 0.035 s per character, so long words take longer |
| emphasis, slide | all words land together |
| any + `delayed_punchline` | the last word waits an extra 0.6 s |

`shorts/captions.py` draws each word at its time (pop, bounce, shake, slide
and typewriter animate per word). In `pizza_heist`, "Whole." appears at 51.99 s
and "slice." at 52.72 s, with `vine_boom` at the same moment.

## Validation

`check_story(story)` runs the JSON Schema (when `jsonschema` is installed)
and then `timeline.validate()`. Both report every problem, never just the
first. The validator rejects:

- negative timestamps (action `at`, sfx and vfx times)
- invalid durations (≤ 0, text, booleans, missing)
- missing references: characters, props, places, the focus, prop `on`/`in` parents
- unknown actions or animation states (checked against `animation/rig2d/states.py`)
- events outside their beat: an action starting after the beat ends or running past it, sounds and VFX after the end
- incompatible simultaneous actions: two overlapping actions for one character, or two characters handling one prop at once
- unknown acts, acts out of order, unknown cameras, transitions, caption styles, timing devices, sounds, VFX kinds, and callbacks that do not point back
- in production, a total outside 55–60 s; any event outside the video

The workflow critic (`agents/team.py`) runs `check_story` and
`pacing_report` on every story: a generated story is revised or replaced, and
an invalid story file stops the run with exit code 1 and the list of problems.

## The example story: `pizza_heist`

Two stickmen at a table. Max has the pizza and pretends he isn't guarding it.
Zoe pretends not to care, sneaks over, steals a slice, is caught, and the
climax is a delayed punchline. It uses all seven timing devices and six
caption styles (every animated one: pop, bounce, shake, slide, typewriter, emphasis). It compiles to 59.74 s (1,792 frames) with no pacing
warnings.

```
hook         0.00- 1.60                      Pizza night.
hook         1.60- 3.65 anticipation         *PIZZA* night.
hook         3.65- 5.25 pause                ...not that I care.
escalation   7.85-10.45 hold                 Sure, Zoe.
escalation  26.60-28.14 interrupt            !
escalation  31.34-33.74 callback             Back to the phone.
subplot     35.54-38.54                      Operation: *Slice*
subplot     45.79-48.79 hold                 Wait.
climax      48.79-50.14 fast                 WHERE'S MY SLICE?!
climax      51.94-54.94 delayed_punchline    *Whole.* slice.
outro       57.54-59.74 callback             Pizza night.
```

Run it:

```bash
python scripts/validate_short_story.py --template pizza_heist
python scripts/run_agents.py --mode preview --template pizza_heist --out output/heist
python scripts/render_video.py --mode production --template pizza_heist
```

The local preview (540×960, 15 fps) gave 896 frames, 59.73 s and −14.3 LUFS,
and every workflow agent passed (motion, framing, audio, QA).

## Known limits

- There is no sit pose in the rig, so the characters stand at the table (a task for Agent 1).
- Zoe takes two bites, so part of the slice is still visible at the end. Bite count is a choreography and props decision (Agent 3).
- Durations are fitted by scaling beat lengths (0.7–1.6×), so act boundaries can drift up to about 1 s from their windows.
- Production-length runs with real Groq-written stories have not been tried yet. The critic loop is only tested with a stubbed LLM.
