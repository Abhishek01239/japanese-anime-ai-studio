# Rendering (Agent 5)

How a built `Short` becomes a validated MP4, how fast that is on a free
GitHub runner (4 CPUs, 16 GB), and how to render part of a video while
you iterate.

## Modes

| | Production | Preview |
|---|---|---|
| Size | 1080 × 1920 | 540 × 960 |
| Frame rate | 30 fps | 15 fps |
| Length | 55–60 s (60 s = 1,800 frames) | the story's length, or `--seconds` |
| Video | libx264 `-preset medium -crf 20`, High, yuv420p | libx264 `-preset veryfast -crf 23` (fast encode) |
| Audio | AAC 192 kb/s, 48 kHz stereo | same |
| Container | MP4, `+faststart` | same |

Both modes build the same `Short`: the same timeline, choreography, camera
and sounds. Only the frame size, frame rate and encoder speed change, so a
preview shows exactly what the production video will do (a preview frame at
time *t* is the production frame at *t*, at half the size).
`shorts.render.encoder_mode(w, h, fps)` picks the encoder settings, and
`--preset` / `--crf` override them.

## Pipeline (`shorts/render.py`)

1. **Soundtrack:** `short.soundtrack()` mixes and masters the WAV (Agent 4's
   mixer) once, in the parent process.
2. **Plan:**
   - `_batches()` splits the frame range into contiguous batches (about 3 per
     worker, at least 10 frames each);
   - `check_plan()` proves they cover every frame exactly once.
3. **Workers:** `plan_workers()` takes the request (or the usable CPUs: the
   affinity mask, capped by the cgroup CPU quota), then caps it so the
   estimated memory per worker fits in 80 % of the available memory (or
   `--max-memory-mb`).
4. **Render:** workers are forked, so they share the built `Short`
   copy-on-write and nothing is pickled. Two backends:
   - **`segments`** (default): a worker draws each frame with skia and pipes
     raw RGBA into its own libx264 process. No frame is kept in RAM or written
     to disk as an image.
   - **`frames`**: a worker writes `frame_000000.png …` files to disk. They are
     validated, then encoded in one ffmpeg pass. Use it to inspect individual
     frames, or when an encoder per worker would not fit in memory.
5. **Recovery:**
   - a batch that raises is retried (default 2 retries); its partial output is
     deleted first;
   - if a worker process dies (for example killed when out of memory), the
     pool is rebuilt with half the workers;
   - after the last retry the render stops with `RenderError`.
6. **Frame validation:** the renderer checks
   - that the frame indices collected from every batch equal `range(first, last)`
     (none missing, none duplicated);
   - every segment with ffprobe (frame count, size, codec);
   - or, for the `frames` backend, every PNG (numbering, a complete PNG,
     size).
7. **Mux:**
   - segments are joined with the concat demuxer (`-c copy`, no re-encode);
   - the audio is trimmed to the same range (`-ss/-t`) and encoded as AAC;
   - `-t` ends both streams at `frames / fps`;
   - `+faststart`, title and comment tags are added.
   - Frame timestamps come straight from the constant input rate. No `-vsync`,
     `-r` resampling or `-copyts` is used.
8. **Output validation:** `shorts.validate.check()` checks
   - size, fps, exact frame count (packets counted);
   - H.264 + yuv420p, AAC 48 kHz stereo;
   - audio and video durations within 1.5 frames of each other;
   - an MP4 container, moov before mdat.
   A failure raises `RenderError`.
9. **Clean-up:** the temporary folder is removed, on success or failure
   (unless `keep_temp`). `<out>.json` records the timings, retries, memory
   peaks and the validation report.

Every frame is a pure function of its time, so the output does not depend
on the worker count or backend. The tests decode lossless renders made with
1 worker, 3 workers and the frames backend, and get identical pixels.

## Command line

```bash
python scripts/render_video.py --mode preview                          # full preview
python scripts/render_video.py --mode preview --seconds 10             # first 10 s only
python scripts/render_video.py --mode production --start 20 --seconds 5   # 5 s at full quality
python scripts/render_video.py --mode production --workers 2 --max-memory-mb 4000
python scripts/render_video.py --backend frames --keep-temp            # keep the PNG frames
python scripts/render_video.py --mode production --out output/ --name my_short
python scripts/benchmark_render.py                                     # stage timings (3 s slice)
python scripts/validate_video.py output/youtube_short.mp4 --frames 1800 --loudness
```

`render_video.py` options:
- `--workers`, `--batch-size`, `--retries`;
- `--backend segments|frames`;
- `--start` / `--seconds` (a partial render skips the 55–60 s and loudness
  checks);
- `--preset` / `--crf`, `--max-memory-mb`, `--keep-temp`;
- the story options `--template`, `--story`, `--idea`, `--voices`.

Progress lines look like `[render] 600/1792 frames (33%), 23.1 frames/s, ETA 51s`.

## Benchmarks

Measured in the development container: 4 CPUs (the same as the free GitHub
runner), with `scripts/benchmark_render.py` on `pizza_heist` (59.7 s,
1,792 frames).

**Production (1080 × 1920, 30 fps), 4 s slice:**

| Stage | Result |
|---|---|
| Build the Short | 0.23 s |
| Draw only (skia, 1 process) | 80.5 ms/frame |
| Encode only (medium, crf 20, 1 thread) | 17.7 frames/s |
| Audio mix + master (whole 59.7 s) | 4.2 s |
| Sequential render (1 worker) | 8.4 frames/s |
| Parallel render, 2 workers | 15.1 frames/s |
| Parallel render, 4 workers | 23.5 frames/s (2.8× sequential) |
| Join + mux | 0.26 s per 4 s of video |
| Encoder peak memory | 140 MB per encoder at 1 thread (207 at 2, 336 at 4) |
| Worker peak memory | about 90 MB own memory (measured in a real render) |
| **Projected whole video** | **about 85 s** |

**Preview (540 × 960, 15 fps), 10 s slice:**
- draw: 24.9 ms/frame;
- encode (veryfast): 86 frames/s on 1 thread;
- renders: 1 worker 35 frames/s, 4 workers 82 frames/s;
- whole video: about 19 s.

Drawing is the bottleneck: about 80 ms of skia work per production frame,
against 56 ms to encode it on one thread. The previous batch size (30 frames
minimum) left workers idle at the end of short renders; it is now 10.

The benchmark worker memory column (about 350 MB) is inflated, because the
benchmark's parent keeps 30 sample frames that every fork shares. In a real
render a worker's own peak is about 90 MB.

## Not done

- No complete 1,800-frame production render was run here: the brief asks for
  that only after integration approval. Production settings are checked on
  1 s and 4 s full-size slices.
- The worker memory estimate (`worker_memory_mb`) is calibrated on one story.
  A busier scene may need `--max-memory-mb`.
