# Guide for AI agents

## You were given only this link? Start now

The person wants an anime episode made with this repo. Do not stop to explain
the repo or ask for setup; do this:

1. Clone it (skip if you are already inside it):

   ```bash
   git clone https://github.com/Abhishek01239/japanese-anime-ai-studio.git
   ```

   ```bash
   cd japanese-anime-ai-studio
   ```

2. Story: if the person gave a story or an idea, write it as story JSON in
   `stories/<name>.json` (schema below; you are the writer, no API key needed)
   and check it with `python scripts/validate_story.py stories/<name>.json`.
   If they gave nothing, write a short original story yourself the same way.
3. Run everything with one command. It installs what is missing, picks the
   best quality this machine can do, and prints the path of the MP4:

   ```bash
   python animate.py --story-file stories/<name>.json
   ```

   - With an NVIDIA GPU it makes the full quality automatically: SDXL anime
     characters and backgrounds, and every shot redrawn as AI anime motion
     (AnimateDiff).
   - Without one it makes a quick preview in minutes. `--quality full` gives
     the same full quality on a CPU too, but takes many hours (about 4–5 minutes
     per 2 seconds of animation on 4 cores); if it stops, run the same
     command with `--resume`.
   - If `KAGGLE_USERNAME` and `KAGGLE_KEY` are set, the AnimateDiff step runs
     on a free Kaggle GPU instead.
4. Give the person the MP4 (`data/production/<episode>/output/*.mp4`).

No terminal or code execution (a chat-only assistant)? You cannot run the
pipeline yourself. Write the story JSON for the person instead, and tell them
to paste it into the **story** box of Actions → Anime Production → Run
workflow in their own copy (fork) of this repo.

## Details

The rest of this page covers the other ways to run it, and the story format.

## What the pipeline does

story → screenplay → storyboard shots → characters (SDXL anime model, with
expressions and blinks) → painted backgrounds → voices (Kokoro TTS) →
animation (AnimateDiff on a free Kaggle GPU, or a CPU animator) → final MP4
with music and subtitles.

You give it the **story**. Everything after that is automatic.

## The quickest way: give the workflow the story

1. The repo owner adds these repository secrets once (Settings → Secrets and
   variables → Actions). Ask them to; never ask anyone to paste a key into a chat:
   - `GROQ_API_KEY` (free at console.groq.com): needed only if you pass the story
     as **plain text**. Not needed for story JSON.
   - `KAGGLE_USERNAME` and `KAGGLE_KEY` (free at kaggle.com → Settings → API):
     real AnimateDiff motion on a free GPU. Without them the CPU animator is used.
2. Start the **Anime Production** workflow (`.github/workflows/anime.yml`) with:
   - `story`: the story, as plain text or as story JSON, **or**
   - `story_file`: the path of a story file you committed, e.g. `stories/my_story.json`.

   With the GitHub CLI:

   ```bash
   gh workflow run anime.yml -f story_file=stories/my_story.json
   ```

   or through the REST API:
   `POST /repos/{owner}/{repo}/actions/workflows/anime.yml/dispatches` with
   `{"ref": "main", "inputs": {"story_file": "stories/my_story.json"}}`.
3. Wait. A free CPU runner takes hours (characters are the slow part). A run
   that hits the 6-hour limit saves its work and starts the next run by itself;
   finished steps are never redone.
4. Download the artifact named `anime-episode` (or `anime-episode-resumed` from
   a resumed run). It holds `data/production/<episode>/output/*.mp4` and the
   production log.

## Writing the story yourself (recommended)

Story JSON skips Groq entirely, and gives you full control. Write it to
`stories/<name>.json`, check it, commit it, then run with `story_file`.

```bash
python scripts/validate_story.py stories/my_story.json
```

Exit code 0 means the pipeline accepts it. A complete example is in
`stories/example_story.json`.

### Schema

```json
{
  "title": "string",
  "synopsis": "string",
  "genre": "string",
  "characters": [
    {
      "name": "string (unique)",
      "age": 16,
      "gender_presentation": "female | male | ...",
      "personality": "string",
      "voice_characteristics": "string",
      "appearance": {
        "hair_style": "string",   "hair_color": "string",
        "eye_color": "string",    "skin_tone": "string",
        "clothing": "string",
        "height": "optional",     "facial_features": "optional",
        "accessories": "optional", "special_features": "optional"
      }
    }
  ],
  "scenes": [
    {
      "scene_number": 1,
      "location": "string",
      "description": "what happens, in one or two sentences",
      "background": "the place to paint, with no people in it",
      "camera": "e.g. wide shot, slow push in",
      "duration_seconds": 10,
      "movements": ["optional strings"],
      "sound_effects": ["optional strings"],
      "effects": ["optional strings"],
      "dialogue": [
        {"speaker": "a character name or Narrator", "text": "string", "emotion": "happy"}
      ]
    }
  ]
}
```

Required: `title`, `synopsis`, `genre`, `characters`, `scenes`; for each
character `name`, `age`, `personality`, `appearance` with `hair_style`,
`hair_color`, `eye_color`, `skin_tone`, `clothing`; for each scene
`scene_number` (unique), `location`, `description`, `dialogue`, `camera`,
`duration_seconds` (> 0); for each line `speaker`, `text` (not empty),
`emotion`. Every `speaker` must be a character name or `Narrator`.

### Tips for a good result

- **Emotions** the animator draws: `happy`, `excited`, `warm`, `sad`, `angry`,
  `surprised`, `shocked`, `scared`, `curious`, `determined`, `calm`, `neutral`.
  Other words still work for the voice but show a neutral face.
- **Appearance**: be concrete and visual (colours, hair shape, one outfit).
  It is used for every shot, so keep it the same across the story.
- **Length**: the episode is as long as the scenes' `duration_seconds` (a scene
  grows if its dialogue needs longer). 4 to 8 scenes of 8 to 15 seconds each
  render in a reasonable time. Each new character adds about an hour on a CPU
  runner, so 2 or 3 characters is best.
- **Backgrounds**: describe a place, not people ("rainy neon street at night").
- **Dialogue** is spoken in English by Kokoro TTS. Keep lines short.
- Original characters only: no characters, names or worlds from existing
  anime, games or films.

## Plain-text stories

Pass any story, in any language, as plain text (`story` input, `--story`, or a
`.txt` file). With `GROQ_API_KEY` set, it is turned into story JSON that keeps
your characters, events and ending. Without the key the run stops with a
message saying to write JSON instead.

## Running locally

Python 3.11, ffmpeg, then:

```bash
pip install -r requirements.txt
```

```bash
python main.py --story-file stories/example_story.json
```

Without a running ComfyUI server the images are quick procedural placeholders,
which is good for checking a story end to end in minutes. Start ComfyUI (see
README.md) for real anime images. `--story "..."` takes the story inline.
The video lands in `data/production/<episode>/output/`.

## Good to know

- A given story is a standalone episode: it does not continue or change the
  repo's ongoing original series, and finishing it does not start another
  episode automatically.
- Do not change `config/production_config.json` to run a story; inputs and
  flags are enough.
- Tests: `python -m pytest -q`.

## Stickman comedy Shorts

`python make_short.py` makes a vertical 1080x1920 stickman Short end to end:
Groq writes a skit (a built-in skit is used without `GROQ_API_KEY`), the
skit is acted by stick figures, and the MP4 lands in
`data/shorts/<key>/<key>.mp4`. About real time on any CPU.

    python make_short.py --idea "when the wifi goes down" --count 3
    python make_short.py --skit-file my_skit.json

A skit is JSON (see `SCHEMA_HINT` in `shorts/skit.py` for every allowed value):

```json
{"title": "Before Coffee vs After Coffee", "location": "coffee shop",
 "characters": [{"name": "Sam", "look": ""}, {"name": "Barista", "look": "apron"}],
 "beats": [
   {"seconds": 3, "caption": "POV: Monday, before coffee", "camera": "wide",
    "effect": "none", "sfx": "footsteps",
    "actions": [{"who": "Sam", "do": "walk", "emotion": "tired", "to": "center"}]},
   {"seconds": 1.5, "caption": "", "camera": "close", "focus": "Sam", "sfx": "slurp",
    "actions": [{"who": "Sam", "do": "drink", "emotion": "tired", "prop": "mug"}]},
   {"seconds": 1, "caption": "After coffee:", "camera": "punch", "focus": "Sam",
    "effect": "speed_lines", "sfx": "boing",
    "actions": [{"who": "Sam", "do": "shock", "emotion": "hyper"}]}]}
```

The GitHub Actions workflow **Stickman Shorts** (`.github/workflows/shorts.yml`)
makes three Shorts a day and uploads them as the `stickman-shorts` artifact.

## 60-second production Shorts engine

The stickman pipeline can also make **55–60 s production Shorts**:
1080×1920, 30 fps, 1,800 frames, H.264 (`-preset medium -crf 20`, yuv420p,
`+faststart`), AAC audio normalised to −14 LUFS. Each story has five acts:

| act | time | purpose |
|---|---|---|
| `hook` | 0–5 s | an instant visual hook and a strong reaction |
| `escalation` | 5–35 s | the conflict grows, with several gags and camera changes |
| `subplot` | 35–48 s | the sneaky subplot: a secondary action that someone notices (`twist` is accepted too) |
| `climax` | 48–55 s | the punchline: punch zoom, impact sound |
| `outro` | 55–60 s | ends on the opening framing so the video loops |

### Commands

```bash
python scripts/render_video.py --mode preview                      # 540x960, 15 fps quick check
python scripts/render_video.py --mode production                   # 1080x1920, 30 fps, 55-60 s
python scripts/render_video.py --mode production --template gift_swap --workers 4
python scripts/render_video.py --mode production --story my_story.json
python scripts/render_video.py --mode production --idea "monday mornings"   # needs GROQ_API_KEY
python scripts/render_video.py --mode production --voices          # speak lines with local TTS
python scripts/render_video.py --mode preview --seconds 10         # only the first 10 s (fast iteration)
python scripts/render_video.py --mode production --start 20 --seconds 5   # a full-quality slice
python scripts/benchmark_render.py                                 # renderer stage timings
python scripts/validate_video.py output/youtube_short.mp4 --frames 1800 --loudness
python scripts/qa/validate_render.py output/youtube_short.mp4 --mode production   # QA: decode every frame, R128, sync
python scripts/qa/run_probes.py                                    # QA: motion/scene/story probes (docs/QA_TEST_PLAN.md)
python scripts/validate_short_story.py my_story.json               # schema + timeline checks, pacing
python scripts/validate_short_story.py --template pizza_heist --timeline events.json
python scripts/scene_example.py --out output/scene_example          # scene/camera example + layout report
python scripts/sfx_assets.py validate                               # every sound playable, licences OK
python scripts/audio_example.py --out output/audio_example          # example mix + measured audio report
python make_short.py --mode production --template last_slice
```

`scripts/render_video.py` writes these files to `--out` (default `output/`):
- `youtube_short.mp4` (rename it with `--name`)
- `youtube_short.json` (metadata: timeline, sounds, effects, audio stats)
- `story.json` (the cleaned story)
- `validation.json` (the ffprobe and loudness report)
- `render.log`

It exits with code 1 if validation fails. `make_short.py` writes to
`data/shorts/<key>/`.

Built-in templates are in `shorts/stories.py`: `last_slice` (two friends
fight over the last slice of pizza), `gift_swap` and `pizza_heist` (one has
pizza, the other pretends not to care, steals a slice and is caught; it uses
every comic timing device). Without a template,
story file or idea, `last_slice` is used.

### Story schema (production)

The skit schema above still works, and these fields are added. The full
prompt is `SCHEMA_HINT` in `shorts/skit.py`, and `shorts.skit._clean`
drops anything outside the vocabulary.

```json
{"title": "The Last Slice of Pizza #shorts", "location": "kitchen",
 "music": {"beds": [{"mood": "funny", "start": 0, "end": 35},
                    {"mood": "suspense", "start": 35, "end": 48}]},
 "characters": [{"name": "Max", "look": "cap", "home": "left", "depth": "main"},
                {"name": "Zoe", "look": "long hair", "home": "right"}],
 "props": [{"id": "table", "kind": "table", "at": "center"},
           {"id": "box", "kind": "pizza_box", "on": "table"},
           {"id": "slice", "kind": "pizza_slice", "in": "box"}],
 "beats": [
   {"act": "hook", "seconds": 2, "camera": "establish", "transition": "smooth",
    "caption": "*ONE* slice left...", "caption_style": "pop",
    "sfx": [{"name": "pop", "at": 0.05}],
    "vfx": [{"kind": "exclaim", "who": "Max", "at": 0.0, "seconds": 1.0}],
    "actions": [{"who": "Max", "do": "idle", "emotion": "curious"}]},
   {"act": "subplot", "seconds": 3, "camera": "medium", "focus": "Max", "timing": ["anticipation"],
    "actions": [{"who": "Max", "do": "grab", "emotion": "joyful", "target": "slice"}]},
   {"act": "climax", "seconds": 3, "camera": "punch", "timing": ["delayed_punchline"],
    "caption": "Whole. *slice.*", "sfx": [{"name": "vine_boom", "on": "punchline"}],
    "actions": [{"who": "Zoe", "do": "shock"}]}]}
```

Field values:
- **`characters[].home`**: a spot. **`depth`**: `rear`, `main` (the default) or `front`, which picks the draw layer.
- **`props[]`**: `kind` is one of table, chair, pizza_box, pizza_slice, cup, phone, laptop, gift_box, door, food or plate. Place a prop with `at` (a spot), `on` (another prop) or `in` (another prop; it is hidden until the parent is opened).
- **`beats[].act`**: hook, escalation, subplot, climax or outro, in that order (`twist` means subplot).
- **`beats[].timing`**: comic timing devices: anticipation, pause, hold, fast, delayed_punchline, interrupt, callback (with `"callback": <earlier beat index>`). See `docs/STORY_TIMELINE.md`.
- **`caption_style`**: pop, bounce, shake, slide, typewriter, emphasis or fade. Wrap one word in `*asterisks*` to emphasise it.
- **`camera`**: wide, establish, medium, close, punch, reaction, follow or pan.
- **`transition`**: smooth, cut or whip.
- **`sfx`**: a list of `{name, at, volume}`. Names come from `assets/sfx/manifest.json`.
- **`vfx`**: a list of `{kind, who, at, seconds, anchor, scale, rotation, opacity, layer}` (only `kind` and `at` are needed). Kinds are exclaim, question, anger, steam, sweat, motion_lines, speed_lines, crumbs, dust, impact, stars, hearts, zzz, symbols, explosion and flash. The anchor is head, hand, mouth, feet, body, screen or world. `layer` is front, behind (under the characters) or screen.
- **`actions[].target`**: the prop id for reach, grab, open, eat or drop.
- **`to`**: a spot, a prop id or a character, for walk, run, sneak or tiptoe.
- **`at`**: seconds into the beat before the action starts.
- **Spots**: left, center, right, far_left, far_right, offscreen_left and offscreen_right.

Interactions are physical, in `shorts/choreo.py`:
- A character walks into reach first.
- They reach with arm IK, crouching for things on the floor.
- The prop is attached to the fist when the hand closes and moves with the wrist.
- Bites remove pieces and throw crumbs.
- A drop or a fall while holding something throws the prop on an arc to the floor.
- Props never teleport.
- Sounds the story did not write are added from what happens on screen: footsteps on every foot plant, a pop when a hand closes on a prop, a gasp on shock, steam on anger, a boom on a punchline. A story's own `sfx` always win. See `docs/AUDIO.md`.
- Characters never stand inside furniture: after reaching over a table they step back out. The workflow's framing check runs the layout audit (`shorts/spatial.py`). See `docs/SCENE_CAMERA.md`.

`shorts.timeline.compile_story` rejects stories with these problems:
- negative times or invalid durations;
- overlapping actions for one character;
- unknown characters, props or places;
- events outside the video;
- in production mode, a total outside 55–60 s. Beat lengths are fitted into that window first.

### GitHub Actions

`.github/workflows/generate-video.yml` is run manually (workflow_dispatch)
with `mode: preview|production`, `template: last_slice|gift_swap|pizza_heist|groq`,
optional `preview_seconds` (render only the first N seconds of a preview),
`shards` (1–4 runners; 1 is usually fastest) and `voices`. A plan job freezes
the story; then one runner runs the agent team below (or N matrix runners
each render a frame range, and a join job puts them together). Every path
validates with ffprobe and uploads the MP4, render metadata, story,
validation report, log, agent board and contact sheet as the artifact
**`youtube-shorts-video`** (kept 14 days). `shorts.yml` runs the same team
every day (with voices). Actions are pinned to commit SHAs and the Shorts
workflows install the hash-locked `requirements/render.lock`. MP4s are never
committed. See `docs/DEVOPS.md`.

### The agent team (free, inside the workflow)

`python scripts/run_agents.py` runs the team in `agents/team.py`. Everything
is free: the agents are Python, and the two creative ones use the free Groq
API when `GROQ_API_KEY` is set (otherwise a built-in story is used).

| Agent | Job in the workflow |
|---|---|
| 2 Story writer | Groq drafts a 60 s five-act story (or loads a template or your JSON) |
| 2 Story critic | validates it; with Groq, reviews comedy, animatability and prop continuity and sends it back for up to 2 revisions |
| 8 Integration | compiles timeline, choreography and camera |
| 1 Animation · 3 Scene & camera · 4 Audio | check the compiled scene **in parallel**: no joint jumps or teleporting props, nobody frozen; focus character in frame, captions readable; every sound resolves |
| 5 Rendering | parallel render, mix, mux |
| 7 QA | ffprobe validation, loudness, contact sheet |
| 0 Orchestrator | final acceptance; writes `agent_board.md` (also shown on the run's summary page) |

Problems an agent finds mark it `BLOCKED` on the board but the video is still
made; `--strict` fails the run instead. A video that fails ffprobe validation
always fails the run.

### Claude Code agents (for changing the code)

`.claude/agents/` holds the engineering agents that Claude Code uses when
someone works on this repo: `master-orchestrator` (Agent 0),
`animation-engineer` (Agent 1), `story-timeline-engineer` (Agent 2) and
`scene-camera-engineer` (Agent 3), `audio-engineer` (Agent 4) and
`rendering-engineer` (Agent 5), `devops-engineer` (Agent 6) and
`qa-engineer` (Agent 7) and `integration-engineer` (Agent 8, integration and release; its last release is in `docs/FINAL_RELEASE_REPORT.md`). The workflow agents load these briefs as their LLM system
prompts, so both teams follow the same rules. Ownership and contracts:
`docs/AGENT_ARCHITECTURE.md`, `docs/SHARED_INTERFACES.md`.
