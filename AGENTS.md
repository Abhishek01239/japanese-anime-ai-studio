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
