# Japanese Anime AI Studio

> **AI agents: read [AGENTS.md](AGENTS.md) and run `python animate.py`.**
> Given only this link, clone the repo, write the story as JSON in `stories/`
> (or let it use one), and `animate.py` installs, renders and prints the MP4.

A fully automated, original Japanese anime production system. One run
generates a story, designs consistent characters, builds backgrounds and
storyboards, animates scenes frame by frame, synthesizes voices, music
and sound effects, and assembles a playable MP4 episode. Progress is
checkpointed after every task, so an interrupted GitHub Actions job
resumes exactly where it stopped.

## Stickman comedy Shorts (new)

```bash
python make_short.py --idea "before coffee vs after coffee"
```

Groq writes a short visual skit; stick figures act it out (walks and runs
with planted feet, big expressive faces, props, camera punch-ins, captions,
speech bubbles, sound effects and music) as a vertical 1080x1920 Short. A
20-second Short renders in about 20-40 seconds on a CPU. The **Stickman
Shorts** workflow makes three a day. See AGENTS.md for the skit format.

**60-second production Shorts.** A five-act story is rendered at
1080x1920 and 30 fps (1,800 frames), with:
- arm IK and prop interactions;
- a timeline-driven camera, comic VFX and animated captions;
- layered SFX and music mixed to −14 LUFS;
- parallel frame rendering and ffprobe validation.

```bash
python scripts/render_video.py --mode preview       # quick 540x960 check
python scripts/render_video.py --mode production    # final Short in output/
```

See "60-second production Shorts engine" in AGENTS.md,
`docs/VIDEO_ENGINE_UPGRADE_PLAN.md` and `assets/sfx/README.md`.

## Free agent team in the workflow

Every video is made by a team of agents inside GitHub Actions, at no cost:
a Groq story writer and story critic (free API, optional), then animation,
scene and audio checkers working in parallel, the renderer, QA, and an
orchestrator that posts the agent board on the run's summary page. Run it
from the Actions tab (**Generate YouTube Short**, template `groq` for a new
story) or locally:

```bash
python scripts/run_agents.py --mode preview --template last_slice
```

Details: AGENTS.md › "The agent team".

## Honest capability statement

- **CPU-first.** GitHub `ubuntu-latest` runners have **no GPU**. The
  default pipeline therefore renders with a CPU frame animator and
  palette-locked procedural anime character sprites. Character identity
  (hair, eyes, skin, outfit colours) is exact by construction.
- **ComfyUI/SDXL is supported, not faked.** Character and background
  generation use real SDXL + IP-Adapter + ControlNet workflows, every
  image is validated, and assets are labelled `source="comfyui"`. SDXL
  identity with IP-Adapter is approximate, never guaranteed. Two modes:
  `external` calls a GPU ComfyUI server via `COMFYUI_URL` (fast), and
  `cpu_actions` runs ComfyUI with `--cpu` inside the GitHub Actions job
  (the default workflow choice, user-approved despite being very slow:
  reduced steps/resolution, key expressions only, finished images are
  never regenerated, and checkpoint-resume plus the asset cache carry
  progress across jobs). SDXL on CPU takes minutes per image, so one
  episode can span several resumed runs; Supabase storage is strongly
  recommended so generated assets persist reliably between runners.
- **Blender** is an optional animation backend (`animation_backend:
  blender`) that builds 2.5D textured-plane scenes and renders them
  headless. **OpenToonz** support exports an importable scene package
  and renders when its binary is installed.
- **Series arcs:** every story is planned to end in **10-12 episodes**.
  The finale resolves the arc; the next production starts a new story.
- **Voices:** Kokoro-82M is the production voice route, with distinct
  persistent voices for narrator, girl, boy, woman, man, elders, monster,
  villain, ghost and animal characters. Piper TTS is only an emergency
  fallback. espeak-ng is a real
  but robotic fallback. Timed silence is only a last resort and is
  always reported in the production log.
- **No service is claimed connected without a check.** Run
  `python scripts/check_services.py` for real status.

## Free anime characters on GitHub Actions (CPU)

The default Actions route costs nothing: no GPU, no paid API. Per character:

1. **One full-body image.** Either Animagine XL 3.1 (anime SDXL) draws it from
   the story's character description (832×1216, 20 steps), or the pipeline
   uses your own drawing from `assets/characters/` (see below).
2. **Anime upscale.** RealESRGAN x4plus anime 6B (18 MB) sharpens line art so
   close-ups stay crisp.
3. **Cutout.** isnet-anime (ONNX, CPU) removes the background. On a
   multi-view character sheet, the tallest (standing) figure is kept.
4. **Face edits only.** An anime face detector (lbpcascade_animeface) finds
   the face, which is refined and then repainted into expressions (happy,
   surprised, determined, sad, angry), closed eyes and an open mouth. The
   eye and mouth masks are measured from the drawn face (skin outline, lash
   line, chin) rather than guessed from the detector box. Before each edit
   the target shapes are roughly drawn onto the face (closed lids, smiles,
   open mouths, slanted lids) and the model redraws them in style, so
   expressions read strongly; a blink that still comes out open falls back
   to the drawn closed lids. Set `comfyui_expression_guides` to false to
   turn this off. Only the masked
   face pixels change, so the body is identical in every frame
   and the character can never drift off-model mid-shot.
5. **Animation.** The CPU animator shows the expression for each line,
   opens the mouth from the loudness of the voice track (on twos, like
   anime), blinks each character on their own irregular schedule, adds a
   breathing loop, and frames shots from the detected face size
   (close-up = head and shoulders, medium = waist up).

Everything generated is saved under `data/production/characters/<slug>/`
and cached between runs, so each character is drawn **once** and reused in
every later episode. An interrupted job resumes from the last finished
image.

**Your own character designs.** Put a drawing at
`assets/characters/<slug>.png` (`.webp`/`.jpg` also work), where the slug is
the character's name in lower case with hyphens. A full-body front view on
white works best; a whole character sheet is fine too. See
`assets/characters/README.md`.

**Memory.** SDXL in fp32 needs about 14 GB of RAM on CPU, which a 16 GB runner
cannot spare. ComfyUI therefore keeps weights in bf16 and computes in fp32
(same image quality, about 8 GB steady). The setup script adds 8 GB of swap
for the brief spike while the model loads, and ComfyUI's models are unloaded
before animation starts.

**Time and minutes.** Measured on a 4-CPU/16 GB machine (the same size as
`ubuntu-latest`): about 38 s per SDXL step at 832×1216, so roughly 13 minutes
for the full-body image plus about 3 minutes per face edit. Expect around 40
minutes of CPU per new character; reused characters cost nothing. GitHub
gives unlimited Actions minutes to **public** repositories but only 2,000
minutes a month to private repositories on the free plan, so a private repo
should keep `comfyui_expression_set` at `key` (or `none`) and may want fewer
new characters per episode.

**What it cannot do on CPU.** There is no free CPU route to AI video
(image-to-video) or to training a per-character LoRA. Bodies are still
images, so walking is shown waist-up with a bob rather than with leg
animation, and pointing/waving gestures are not drawn for these characters.

## Real anime motion (AnimateDiff), on a GPU or on the CPU

Every shot is turned into real AI anime animation with AnimateDiff, video to
video:

1. The CPU animator renders the shot with the episode's own characters and
   backgrounds, framed and timed by the storyboard (walks, gestures, talking,
   blinks, camera moves). Shots longer than 5 seconds are split.
2. AnimateDiff with the anime checkpoint MeinaMix redraws all those frames
   as one coherent anime clip: one clean screencap style, no pasted-cutout
   look, natural in-between motion in hair, cloth and faces. Because it
   redraws the shot's own frames, characters, outfits and layout cannot
   drift (`ai_motion_strength`, default 0.55, sets how much it may redraw).
3. The clips are smoothed to the output frame rate, upscaled and cut to the
   dialogue timing. Voices, music and subtitles are added as before.

**Where it runs.** With `KAGGLE_USERNAME` and `KAGGLE_KEY` set it runs on a
free Kaggle GPU (fast, full 20-step quality). Without them it runs on the
machine itself, **CPU included**, in a fast mode (Hyper-SD speed LoRA: a few
steps instead of 20, at 512x288, then upscaled). On a 4-core GitHub runner
that is about 4–5 minutes per 2 seconds of animation, so a 1-minute episode
needs about 2.5 hours of animation and spreads over a few chained workflow
runs; each finished shot is saved at once and the next run continues with
the rest. On an NVIDIA GPU the local mode is many times faster.
Set `local_animatediff` to false for the quick CPU puppet animator only.

Kaggle setup (optional, once):

1. Create a free account at kaggle.com and verify your phone number
   (Settings → Phone verification; GPU kernels need it).
2. Kaggle → Settings → API → **Create New Token**. It downloads
   `kaggle.json` with your username and key.
3. In this repo: Settings → Secrets and variables → Actions → add
   `KAGGLE_USERNAME` and `KAGGLE_KEY` with those two values.

`animation_backend` is `kaggle` in `config/production_config.json`: Kaggle
when set up, else local AnimateDiff. If both fail, the CPU puppet animator
is used, so an episode is never lost.

Honest limits: this is AI-redrawn motion, not hand-drawn key animation.
The big movements are the ones the CPU animator gives the shot (it moves
whole characters, it does not draw new poses); AnimateDiff adds the anime
look and the fine motion. Expect slight flicker, the occasional odd hand,
and mouths without exact lip sync. The CPU mode is a bit softer than the
GPU mode (smaller size, fewer steps).

## Continuous production

Runs chain into each other with no gaps:

- An unfinished episode (6-hour job limit, runtime budget) starts a resume
  run as soon as the current run ends.
- A finished episode immediately starts the **next episode** (new story,
  next part of the series), so the channel keeps producing on its own.
  This needs `GROQ_API_KEY`; without it every episode would be the same
  demo story, so nothing is started.
- To pause it, add the repository variable `ANIME_CONTINUOUS` = `false`
  (Settings → Secrets and variables → Actions → Variables). Delete it, or
  set it to `true`, to resume. The weekly schedule stays as a safety net.

## Give this repo to an AI (any story, from scratch)

Paste the link to this repo into any AI agent that can run code (Claude Code,
Codex, Cursor, Devin, ...), with or without a story. [AGENTS.md](AGENTS.md)
tells it what to do: write the story as JSON in `stories/`, then run
`python animate.py --story-file stories/<name>.json`, which installs what is
missing, renders, and prints the path of the MP4. A chat-only assistant that
cannot run code can still write the story JSON for you to paste into the
workflow's **story** box.

You can also start the workflow by hand: Actions → Anime Production → Run
workflow, and paste a story into the **story** box (plain text needs
`GROQ_API_KEY`; story JSON needs no key). Locally:
`python main.py --story-file stories/example_story.json`.

A given story is a standalone episode; it leaves the ongoing original series
alone and does not start another episode when it finishes.

## Quick start (demo, no keys)

```bash
pip install -r requirements.txt
# system tools: ffmpeg (required), espeak-ng (optional voice fallback)
python main.py --demo --width 640 --height 360 --fps 12
```

Output: `data/production/demo-episode/output/demo-episode.mp4`
(production log: `data/production/demo-episode/production.log`).

## Production run

1. Create the Supabase project and run `database/schema.sql` in the
   Supabase SQL editor. This creates all tables, indexes and the six
   private Storage buckets (`characters`, `backgrounds`, `scenes`,
   `audio`, `animation`, `final_videos`). RLS is enabled with no public
   policies; only the service-role key (server-side in Actions) works.
2. Add GitHub Secrets (Settings → Secrets and variables → Actions):
   `GROQ_API_KEY`, `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`, and
   optionally `COMFYUI_URL`, `YOUTUBE_CLIENT_ID`,
   `YOUTUBE_CLIENT_SECRET`, `YOUTUBE_REFRESH_TOKEN`.
   `GITHUB_TOKEN` is provided by Actions automatically.
3. Start an episode: Actions → **Anime Production** → Run workflow
   (choose genre, or tick demo). Locally: `python main.py`.
4. Watch progress in the run log and in
   `data/production/<episode>/production.log`; the final MP4 is
   uploaded as the `anime-episode` artifact and to Supabase
   `final_videos` when configured.

## How automatic resume works

- Every stage runs as an idempotent task keyed by a hash of its inputs.
  A task is skipped only when the checkpoint says it completed **and**
  every output file still matches its recorded SHA-256.
- Animation renders in 240-frame chunks; finished chunks are kept.
- The checkpoint (`checkpoint.json`, mirrored to Supabase
  `production_checkpoints`) records stage, completed/pending scenes,
  per-task status, retries and hashes after each task.
- At the runtime budget (default **5h30m**, safely below the 6h job
  limit) the run finishes its current chunk, saves the checkpoint,
  marks itself `resumable` and exits.
- Continuous chain: the last step of both `anime.yml` and `resume.yml`
  (`Chain next run if episode unfinished`, `if: always()`) runs
  `scripts/chain_resume.py`. It dispatches `resume.yml` immediately
  when the checkpoint is `resumable` or `in_progress` -- including
  after a hard 6h timeout, where the orchestrator never gets a chance
  to dispatch. It does nothing for a `completed` or `failed` episode,
  and stops after `max_resume_dispatches` (10). The next run waits on
  the shared `anime-production` concurrency group until this job's
  cache save finishes, then resumes from where the last run stopped.
- The cache saves the whole `data/production` directory (checkpoint,
  story, audio, scenes, output -- `tmp/` excluded), because a task is
  only skipped when its output file still exists with a matching hash.
  Caching only the checkpoint made a resumed run redo finished scenes.
- `resume.yml` also runs every 6 hours as a safety net and picks the
  latest resumable episode from Supabase. Concurrency groups prevent
  duplicate simultaneous productions.

## Configuration

Edit `config/production_config.json`: genre, visual style, episode
duration, resolution (1920×1080 or 1080×1920), fps, scene count,
animation backend/complexity, voice language, volumes, retries,
checkpoint interval, runtime limit, `auto_publish`.

## Models (ComfyUI path)

In `cpu_actions` mode the workflow installs ComfyUI and CPU PyTorch, and
downloads the SDXL checkpoint and the anime upscaler automatically
(`scripts/setup_comfyui_cpu.sh` + `scripts/download_comfyui_models.py`).
The cutout and face-detection models come from
`scripts/download_aux_models.py`. All of them are cached between runs.
IP-Adapter and CLIP vision are only needed for the optional side/back
turnaround (`comfyui_turnaround: true`, plus `COMFYUI_TURNAROUND=1` for the
downloader). For an external GPU server, download into your ComfyUI
installation (verify each licence before commercial use):

| File | Source | Folder |
|---|---|---|
| `animagine-xl-3.1.safetensors` | https://huggingface.co/cagliostrolab/animagine-xl-3.1 | `models/checkpoints/` |
| `ip-adapter-plus_sdxl_vit-h.safetensors` | https://huggingface.co/h94/IP-Adapter | `models/ipadapter/` |
| `CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors` | https://huggingface.co/h94/IP-Adapter | `models/clip_vision/` |
| `RealESRGAN_x4plus_anime_6B.pth` | https://github.com/xinntao/Real-ESRGAN/releases | `models/upscale_models/` |
| `controlnet-openpose-sdxl-1.0.safetensors` | https://huggingface.co/thibaud/controlnet-openpose-sdxl-1.0 | `models/controlnet/` |

Custom node: ComfyUI_IPAdapter_plus
(https://github.com/cubiq/ComfyUI_IPAdapter_plus).
Kokoro voices are installed from `requirements.txt` (`kokoro-onnx` +
`soundfile`); the Kokoro model files download automatically on first use.
Piper voices: `pip install piper-tts`, then download a voice `.onnx`
+ `.onnx.json` from https://huggingface.co/rhasspy/piper-voices into
`models/piper/`.

## Project structure

```
engine/            orchestrator, checkpoint manager, task manager, CLI
story/             Groq story generation, validation, screenplay, storyboard
characters/        extraction, persistent manager, generation, consistency, outfits
image_generation/  ComfyUI client, workflow builders, models, backgrounds
animation/         CPU scene animator, Blender backend + bpy script, OpenToonz
audio/             Piper/espeak TTS, voices, synthesized music/SFX, mixer
video_editor/      FFmpeg assembly, ASS subtitles, YouTube publisher
database/          Supabase REST client, schema.sql, storage manager
config/            settings + production_config.json
tests/             unittest suite (unit + demo end-to-end + Blender)
.github/workflows/ anime.yml, resume.yml, cleanup.yml, test.yml
```

## Implemented / tested / pending

| Feature | Status |
|---|---|
| Story JSON generation + validation (Groq client) | Implemented; parsing unit-tested with a fake HTTP layer. **Live Groq call pending** your `GROQ_API_KEY` in Secrets. |
| Demo story + full pipeline without keys | Implemented and tested end-to-end (playable MP4). |
| Character extraction, identity lock, reuse, outfits | Implemented and unit-tested. |
| Procedural CPU character sheets (front/side/back, expressions, poses) | Implemented and tested. |
| ComfyUI SDXL/IP-Adapter/ControlNet workflows | Implemented; workflow graphs unit-tested. CPU-in-Actions mode added (setup script + model downloader + workflow steps). **Live generation pending** the first Actions run after the repo exists. |
| Backgrounds (procedural layers / ComfyUI) | Implemented and tested (procedural). |
| CPU animation (parallax, walk cycles, blink, lip movement, particles, camera) | Implemented and tested. |
| Storyboard shots (wide / medium / close-up cuts timed to the dialogue audio) | Implemented and tested in the CPU animator; the Blender backend still renders one continuous shot per scene. |
| Blender backend | Implemented; tested where Blender is installed (skipped in CI). |
| OpenToonz | Package export implemented; render pending an OpenToonz install. |
| Kokoro TTS character voices | Implemented with distinct persistent girl/boy/woman/man/elder/monster/villain/ghost/animal/narrator voices; Piper/espeak remain fallbacks. Voice cleanup uses Kokoro native speed only (no harsh pitch shifting), 48 kHz resampling, compression, music ducking and limiting to prevent cracking/clipping. |
| 10-12 episode story arcs | Implemented; finale resolves the arc and the next run starts a new series. |
| Piper TTS | Emergency fallback only; tested path is espeak-ng/silence until Piper + a voice model are installed. |
| Music/SFX synthesis, mixing, subtitles, FFmpeg assembly | Implemented and tested. |
| Supabase schema + REST client + storage | Implemented; **live connection pending** your project URL/key. Local storage fallback is used and labelled until then. |
| Checkpoint/resume, retries, duplicate prevention | Implemented and unit-tested. |
| GitHub Actions workflows | Included; run after the workflow files are on GitHub (see repo notes). |
| YouTube publishing | Implemented (resumable upload, private by default); **pending** OAuth credentials. Use `scripts/youtube_oauth.py --print-url` to create the channel sign-in link, then store the refresh token as a GitHub Secret. |

## Known limitations

- Procedural sprites are stylized 2D anime, not studio-painted frames.
  For higher fidelity, run the ComfyUI path on a GPU and/or the
  Blender backend.
- Full-episode CPU rendering at 1920×1080/24fps is slow; that is why
  rendering is chunked and resumable. Lower the resolution/fps in
  config for faster turnaround.
- Mouth movement follows the loudness of each voice line (open/closed on
  twos), not phoneme-accurate mouth shapes.
- Face edits come from an SDXL model and can occasionally miss (for example
  a half-closed blink). Delete the file under
  `data/production/characters/<slug>/sdxl/` and that one image is redrawn
  on the next run.
- Original characters and stories only. Never use copyrighted anime
  characters, soundtracks or voice recordings. Verify model/asset
  licences before commercial use.
