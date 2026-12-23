# Sound effects

`manifest.json` lists every sound event the Shorts engine can play. The
story's `sfx` entries and the automatic cues (munch, impact, dust and so
on) refer to these names. `audio/sfx_library.py` turns a name into a
playable file, and `audio/shorts_mixer.py` mixes the files into the
soundtrack.

**Current state:** no recorded files and no download URLs are configured.
Every event currently resolves to a **procedural** sound that
`audio/sfx_synth.py` synthesises with numpy. Procedural sounds need no
licence, and the same name and seed always give the same sound.

## Manifest fields

Top level:

| field | meaning |
|---|---|
| `version` | manifest format version (2) |
| `sample_rate` | 48000 |
| `asset_dirs` | folders searched for `<event>.wav/.ogg/.flac/.mp3` (`assets/sfx/files`, `data/sfx_cache/downloads`) |
| `cache_dir` | where generated and downloaded sounds go (`data/sfx_cache`, not committed) |
| `allowed_licenses` | licences a download may have: `CC0-1.0`, `public-domain` |
| `approved_sources` | hosts that downloads may come from, as `[{"host": "example.org"}]`; empty by default |
| `music` | per-mood music beds: `path`, `volume_db` (about −20 dB), `license` |
| `mix` | `music_db`, `music_fade`, `duck {enabled, threshold, ratio, attack_ms, release_ms, max_depth_db}`, `voice_gain`, `target_lufs`, `true_peak_db`, `lra`, `tolerance_lu` |
| `events` | the sound events, see below |

Each entry in `events`:

| field | meaning |
|---|---|
| `path` | file to use, relative to the repo (`assets/sfx/files/<event>.wav`) |
| `volume` | gain (linear, > 0) |
| `speed` | playback speed (> 0; this also changes the pitch) |
| `delay` | seconds added to every trigger of the event (≥ 0) |
| `start_offset` | seconds trimmed from the start of the file |
| `pitch_variation` | ± semitones of random pitch per trigger (seeded, reproducible; 0–12) |
| `duck` | `true` if the sound pushes the music down (footsteps, clicks and pops do not) |
| `category` | movement, motion, eating, reaction, impact, punchline, ui, transition, ambience |
| `fallback` | `procedural:<name>` (synthesise) or `event:<other>` (reuse another event) |
| `license` | licence of the file at `path` |
| `source` | where the file came from (page URL), or `procedural: audio/sfx_synth.py` |
| `description` | what it sounds like |
| `download` | optional: `{"url", "sha256", "license", "source"}` for an approved download |

These events are required: whoosh, pop, footstep_sneak, munch, vine_boom,
record_scratch, anger_steam, sad_trombone, impact, jump, fall, notification,
laughter and transition. Older names are kept too: boing, thud, ding and
laugh point to the new events, and footsteps, slurp, crash, gasp, drumroll,
click, snore and suspense are synthesised directly. `step` and `step_sneak` are
single footfalls that the automatic cues place on each foot plant.

Unknown fields, negative times, bad fallbacks and fallback loops are
rejected when the manifest is loaded.

## Commands

```bash
python scripts/sfx_assets.py validate      # exit 1 on a problem (unplayable event, bad licence)
python scripts/sfx_assets.py missing       # events with no recorded file
python scripts/sfx_assets.py fetch         # approved CC0 downloads only
python scripts/sfx_assets.py generate      # procedural fallbacks for missing files
python scripts/sfx_assets.py attribution   # writes assets/sfx/ATTRIBUTION.md
```

## Fallback chain

`SfxLibrary.resolve(name)` takes the first of these that works:

1. **Manifest path.** The file at `path` is used if it exists and
   `ffprobe` finds an audio stream with a positive duration.
2. **Asset directories.** A file named `<event>.<ext>` in any folder listed
   in `asset_dirs`.
3. **Approved download.** This is tried only if the entry has a
   `download` block with `url`, `sha256` and `license`, and all of these
   hold:
   - the URL is https;
   - its host is in `approved_sources`;
   - the licence is in `allowed_licenses`.

   The file must match its SHA-256 and pass `ffprobe`. It is saved under
   `data/sfx_cache/downloads/`, and its URL, checksum, licence, source and
   fetch date are recorded in `data/sfx_cache/provenance.json`. Anything
   else is refused and logged. Nothing is ever downloaded silently.
4. **Fallback.** Either another event (`event:<name>`) or a procedural
   sound (`procedural:<name>`). Generated sounds are cached at
   `data/sfx_cache/procedural/<name>.wav`.

`python scripts/sfx_assets.py validate` prints how many events resolved to
each origin: `manifest`, `asset_dir`, `download` or `procedural`.

## Adding a recorded sound (CC0 or public domain only)

1. Check that the file is CC0-1.0 or public domain. Do not add sounds that
   are copyrighted, carry an attribution requirement you can't meet, or
   have an unknown licence.
2. Save it as `assets/sfx/files/<event>.wav` (or `.ogg`, `.flac`, `.mp3`),
   or set the event's `path` to the file.
3. Update the event's `license` and `source` (the page you got it from).
4. Run `python scripts/sfx_assets.py all`. The event should now say
   `manifest`, and `ATTRIBUTION.md` lists it.

## Configuring an approved download

```json
"approved_sources": [{"host": "sounds.example.org"}],
"events": {
  "vine_boom": {
    "path": "assets/sfx/files/vine_boom.wav", "volume": 1.0, "speed": 1.0,
    "start_offset": 0.0, "pitch_variation": 0.0, "fallback": "procedural:vine_boom",
    "license": "CC0-1.0",
    "download": {"url": "https://sounds.example.org/boom.wav",
                 "sha256": "<sha256 of the exact file>",
                 "license": "CC0-1.0", "source": "https://sounds.example.org/page"}
  }
}
```

Downloads are used only when no local file exists, and a download that is
refused or fails falls back to the procedural sound.

## Music

Music beds come from the `music` paths when those files exist. Otherwise
`sfx_synth.music_loop(mood)` generates a seamless loop (moods: `funny`,
`suspense`, `chill`). The mixer loops it with `aloop`, cuts it with
`atrim`, sets it to about −20 dB and ducks it under effects and dialogue
with `sidechaincompress` (keyed only by sounds with `duck: true` and by
dialogue, never deeper than `mix.duck.max_depth_db`). The master aims for
−14 LUFS integrated and −1.5 dBTP before the AAC encode: two-pass linear
`loudnorm` when it can reach the target, otherwise exact gain plus an
oversampled true-peak limiter, measured again. See `docs/AUDIO.md`.
