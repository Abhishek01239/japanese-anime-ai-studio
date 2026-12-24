# Cartoon integration (C6)

How a story becomes a cartoon render, and what it costs.

## Using it

```
python scripts/render_video.py --template cookie_chase --style cartoon --voices
python scripts/run_agents.py --template cookie_chase --style cartoon
```

In Actions, set the **style** input of *Generate video* to `cartoon`. The
default stays `stick`, and the stick style draws byte-for-byte what it drew
before C6. `tests/test_cartoon_integration.py` checks this against frame hashes
recorded before the change.

## What `style="cartoon"` does (`shorts/director.py`)

- **Cast.** Each cast member whose package exists at `assets/cartoon/<name lower>`
  becomes `CartoonCharacter(load_character(...))`. Anyone else stays a stick
  figure, with the log line `[cartoon] no package for <name>; stick figure`.
  Today only Max has a package, so in `cookie_chase` Max is a cartoon and Zoe a
  stick figure. The director already reads a `characters[].asset` key, but
  `skit._clean` drops it until C6d adds the field to the story schema.
- **Acting.** Cartoon figures are driven by C5's `ActingPerformer`. It is built
  from the same beats as the stick `Performer`, so timing, positions and blocking
  are identical. It adds acting beats, planted-feet squats, springs and grips,
  and is given the figure (`rig`) and the hands that hold props (`grips`, from
  the prop events).
- **DrawContext.** Every cartoon figure gets
  `DrawContext(t, fps, who, pose_at, speech, seed)` on every frame:
  - `pose_at` samples the performer, for springs and smears;
  - `speech` is the `LipSyncTrack` of the line being spoken at `t`, otherwise
    None;
  - `seed` is stable per name;
  - `extras["x_at"]` gives stage position in rig units.
- **Voices.** In cartoon style each line is spoken through
  `audio.phoneme_timing.synthesize_line`. With Kokoro this writes the phoneme
  sidecar (`<line>.phonemes.json`). Other backends write no sidecar, and the
  track then falls back to the WAV envelope. A line without a voice keeps the
  rig's mouth flaps. The stick style calls `TTSEngine.synthesize` exactly as
  before. The hook sits in the director, so `audio/tts_engine.py` is unchanged.
- **Anchors.** A held prop sits on the hand art's grip
  (`props_bridge.grip_point`), and the `mouth` VFX anchor is the face's mouth.
  Bubbles, the head and the feet use the rig joints, as before.
- **Motion smear.** The stick figure's ghost on runs is skipped, because C5's
  smears replace it.

## Previews

`python scripts/cartoon/preview_character.py max` writes to
`output/cartoon/max/`:

- the turnaround, expression, viseme and hand sheets, all drawn by the
  production puppet;
- `test_clip.mp4`, a 10 s clip at 540×960 and 15 fps with idle, walk, a spoken
  Kokoro line, point, fist and wave, rendered by `Short(style="cartoon")` and
  the normal renderer.

Copies of the sheets are in `docs/cartoon/c6/`.

The 2026-12 run of the clip:

- 150 frames, 10.00 s;
- soundtrack −14.1 LUFS, −1.8 dBTP;
- 1 speech track with 40 Kokoro phonemes;
- `validate_render` (preview, partial) passes with no issues.

## Benchmark (`scripts/cartoon/benchmark.py`)

All rows are measured in one process at 1080×1920 on `cookie_chase`, over 40
frames spread across the story.

| Item | Budget (§6) | Measured | |
|---|---|---|---|
| One cartoon character | ≤ 12 ms | 14.95 ms (p95 18.9) | **over**: C6c |
| Whole frame, 2 cartoon characters | ≤ 2 × stick frame | 1.67 × (82.4 vs 49.3 ms) | ok |
| Package load and bake | ≤ 3 s | 0.12 s | ok |
| Production on a 4-core runner | ≤ 10 min | about 0.8 min (estimate) | ok |

- A whole frame with one cartoon figure (Max) and Zoe as a stick figure costs
  66.1 ms.
- The runner row is an estimate from the measured frame cost, plus 25 % for
  encoding and audio. C6e replaces it with a real Actions run.
- One figure is 25 % over its 12 ms budget. That optimisation is task C6c: a
  bake cache shared across workers, and pictures recorded once per part
  drawing.
