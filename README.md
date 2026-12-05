# Japanese Anime AI Studio

A fully automated, original Japanese anime production system. One run
generates a story, designs consistent characters, builds backgrounds and
storyboards, animates scenes frame by frame, synthesizes voices, music
and sound effects, and assembles a playable MP4 episode. Progress is
checkpointed after every task, so an interrupted GitHub Actions job
resumes exactly where it stopped.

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
  marks itself `resumable`, dispatches `resume.yml` via the GitHub API
  (guarded by `max_resume_dispatches` against loops), and exits.
- `resume.yml` also runs every 6 hours as a safety net and picks the
  latest resumable episode from Supabase. Concurrency groups prevent
  duplicate simultaneous productions.

## Configuration

Edit `config/production_config.json`: genre, visual style, episode
duration, resolution (1920×1080 or 1080×1920), fps, scene count,
animation backend/complexity, voice language, volumes, retries,
checkpoint interval, runtime limit, `auto_publish`.

## Models (ComfyUI path)

In `cpu_actions` mode the workflow installs ComfyUI, the IP-Adapter
custom node, CPU PyTorch, and downloads the checkpoint, IP-Adapter and
CLIP vision models automatically (`scripts/setup_comfyui_cpu.sh` +
`scripts/download_comfyui_models.py`), caching the checkpoint between
runs. For an external GPU server, download into your ComfyUI
installation (verify each licence before commercial use):

| File | Source | Folder |
|---|---|---|
| `animagine-xl-3.1.safetensors` | https://huggingface.co/cagliostrolab/animagine-xl-3.1 | `models/checkpoints/` |
| `ip-adapter-plus_sdxl_vit-h.safetensors` | https://huggingface.co/h94/IP-Adapter | `models/ipadapter/` |
| `CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors` | https://huggingface.co/h94/IP-Adapter | `models/clip_vision/` |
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
- Mouth movement is amplitude-style (talk pose alternation), not
  phoneme-accurate lip-sync.
- Original characters and stories only. Never use copyrighted anime
  characters, soundtracks or voice recordings. Verify model/asset
  licences before commercial use.
