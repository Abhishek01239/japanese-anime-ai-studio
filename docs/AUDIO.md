# Audio

How the soundtrack of a Short is made (Agent 4). The contract is in
`SHARED_INTERFACES.md` §10; asset rules are in `assets/sfx/README.md`.

## Pipeline

```
story sfx ──────────────┐
choreography cues ──────┤  (munch on each bite, impact on a landing)
audio/cues.py rules ────┤  footsteps on foot plants, shock, anger, grabs, punchlines …
                        ▼
              timeline sound events (name, t, volume)
                        │  SfxLibrary.resolve: file → approved CC0 download → procedural
                        ▼
      FFmpeg graph: atrim · asetrate · volume · adelay → FX bus
                    dialogue: highpass · acompressor · adelay → FX bus
                    music: aloop · atrim · volume(dB, fades, automation) → sidechaincompress
                    ducked music + FX ─ amix ─ alimiter → pre-master
                        │
      master: loudnorm pass 1 → linear loudnorm, or gain + 4× oversampled limiter
                        ▼
              48 kHz stereo WAV, −14 LUFS, ≤ −1.5 dBTP → muxed as AAC with the video
```

All of it runs on free CPU runners. Nothing needs a network unless an
approved CC0 download is configured.

## Sounds and fallbacks

- `assets/sfx/manifest.json` lists 28 events. It sets each one's volume,
  speed, delay, start offset, pitch variation and ducking, plus a fallback,
  licence and source.
- No recorded files are committed yet, so every event plays its procedural
  sound. `audio/sfx_synth.py` synthesises these from the event name with
  numpy; they need no licence and are reproducible.
- To add a recording, use a CC0 or public-domain file only, and put it at
  the event's `path` (see `assets/sfx/README.md`).

```bash
python scripts/sfx_assets.py validate      # every event playable, licences OK
python scripts/sfx_assets.py all           # fetch approved files, generate fallbacks, validate, attribution
```

`assets/sfx/ATTRIBUTION.md` is generated from the manifest and the download
provenance.

## Automatic cues

`audio/cues.py` adds the sounds a story did not write. They come from what
happens on screen:

| What | Sound | When |
|---|---|---|
| walk, run | `step` | every foot plant (the gait plants a foot each half stride of travel) and on arrival |
| sneak, tiptoe | `step_sneak` | the same |
| run | `whoosh` | start |
| shock | `gasp` | 0.05 s in |
| angry | `anger_steam` | 0.15 s in |
| laugh | `laughter` | 0.1 s in |
| jump, fall, celebrate | `jump`, `fall`, `pop` | start |
| grab (prop attach) | `pop` | the frame the hand closes |
| open a box | `click` | the open event |
| throw or drop | `whoosh`, then `thud` on landing | detach, detach + flight |
| impact, anger, exclaim effects | `impact`, `anger_steam`, `pop` | effect start |
| punch camera or delayed punchline | `vine_boom` | on the punchline word |

Rules:
- A cue is skipped near a sound of the same family, so authored sounds
  always win. For example, a story's `footstep_sneak` pattern replaces the
  per-step sounds for that walk.
- Added booms and impacts also shake the camera.
- To turn the automatic cues off, pass `Short(..., auto_cues=False)`.
- `Short.cue_sheet` records why each automatic sound is there.

## Mix and master

| Setting | Value | Where |
|---|---|---|
| Music bed | −20 dB (−21 for suspense), looped with `aloop`, fades 0.6 s | manifest `music`, `mix.music_db` |
| Ducking | keyed by SFX with `duck: true` plus dialogue; ratio 8, attack 15 ms, release 350 ms, never deeper than 9 dB | `mix.duck` |
| Not ducking | footsteps, steps, clicks, pops, snore, the suspense sting | event `duck: false` |
| Loudness | −14 LUFS integrated, within 0.5 LU | `mix.target_lufs`, `tolerance_lu` |
| True peak | −1.5 dBTP before AAC (≈ −1.3 after) | `mix.true_peak_db` |

Mastering:
- It uses two-pass linear loudnorm when it can.
- A comedy Short with sparse, loud effects usually has a loudness range
  (16–25 LU) that is too wide for linear mode. Plain loudnorm then switches
  to dynamic mode and misses the target; one 23 s clip came out at
  −15.4 LUFS.
- In that case the mixer applies the exact gain and then a limiter at 4×
  oversampling, which catches true peaks. It measures again and corrects
  the gain, up to three rounds.

## Example

```bash
python scripts/audio_example.py --out output/audio_example          # mix, stems, cue sheet, report
python scripts/audio_example.py --video                             # plus the preview video
```

Measured on the scene example (23.25 s, preview):

| Measure | Value |
|---|---|
| Integrated loudness | −14.1 LUFS |
| True peak | −1.8 dBTP |
| Sounds | 13, of which 8 automatic |
| Music level | 15.6 dB under the program |
| Ducking | median 8.5 dB at ducking events |
| Sync | worst onset error 2.5 ms on 9 isolated sounds (a video frame is 66.7 ms) |
| Silent stretches | none |

The three templates measured −14.0 / −14.0 / −13.9 LUFS before encoding,
with true peak at −1.8 dBTP or lower and no silent stretches.

## Fixed in this pass

The music used to stop after the last ducking sound, and every earlier
render was affected. The cause: `sidechaincompress` ends its output when
its key input ends, and padding the key with `apad` after `amix` did not
prevent that. The key bus now starts from a full-length silent
`anullsrc`. `tests/test_audio_pipeline.py::test_music_survives_many_ducking_sounds`
guards against a regression.

## Known limits

- All 28 sounds are procedural until CC0 recordings are added; no download
  source is configured.
- The automatic cue offsets are fixed per action. They are not measured from
  the rig's pose (for example, the exact frame a fall lands is the
  choreographer's 0.45 s).
- The onset check measures isolated sounds only; overlapping sounds are
  checked for presence, not exact onset.
