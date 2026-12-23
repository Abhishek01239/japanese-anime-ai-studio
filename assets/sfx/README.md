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
| `version` | manifest format version (1) |
| `sample_rate` | 48000 |
| `asset_dirs` | folders searched for `<event>.wav/.ogg/.flac/.mp3` (`assets/sfx/files`, `data/sfx_cache/downloads`) |
| `cache_dir` | where generated and downloaded sounds go (`data/sfx_cache`, not committed) |
| `allowed_licenses` | licences a download may have: `CC0-1.0`, `public-domain` |
| `approved_sources` | hosts that downloads may come from, as `[{"host": "example.org"}]`; empty by default |
| `music` | per-mood music beds: `path`, `volume_db` (about −20 dB), `license` |
| `events` | the sound events, see below |

Each entry in `events`:

| field | meaning |
|---|---|
| `path` | file to use, relative to the repo (`assets/sfx/files/<event>.wav`) |
| `volume` | gain (linear, > 0) |
| `speed` | playback speed (> 0; this also changes the pitch) |
| `start_offset` | seconds trimmed from the start of the file |
| `pitch_variation` | ± semitones of random pitch per trigger (seeded, reproducible) |
| `fallback` | `procedural:<name>` (synthesise) or `event:<other>` (reuse another event) |
| `license` | licence of the file at `path` |
| `description` | what it sounds like |
| `download` | optional: `{"url", "sha256", "license", "source"}` for an approved download |

These events are required: whoosh, pop, footstep_sneak, munch, vine_boom,
record_scratch, anger_steam, sad_trombone, impact, jump, fall, notification,
laughter and transition. Older names are kept too: boing, thud, ding and
laugh point to the new events, and footsteps, slurp, crash, gasp, drumroll,
click, snore and suspense are synthesised directly.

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

`python -c "from audio.sfx_library import SfxLibrary; print(SfxLibrary().report())"`
prints the origin each event resolved to: `manifest`, `asset_dir`,
`download` or `procedural`.

## Adding a recorded sound (CC0 or public domain only)

1. Check that the file is CC0-1.0 or public domain. Do not add sounds that
   are copyrighted, carry an attribution requirement you can't meet, or
   have an unknown licence.
2. Save it as `assets/sfx/files/<event>.wav` (or `.ogg`, `.flac`, `.mp3`),
   or set the event's `path` to the file.
3. Update the event's `license`, and put the source page in `description`.
4. Run the report command above. The event should now say `manifest` or
   `asset_dir`.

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
with `sidechaincompress`. Then it applies `alimiter` and a two-pass
`loudnorm`, aiming for −14 LUFS integrated and −1.5 dBTP before the AAC
encode.
