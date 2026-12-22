"""End-to-end anime episode production orchestration.

Stages: story -> characters -> backgrounds -> storyboard -> audio ->
animation -> assembly -> (optional) publish. Every stage is a
checkpointed idempotent task. When the runtime budget (default 5h30m,
safely below the 6h GitHub Actions limit) is reached, the run saves its
checkpoint, marks itself resumable and exits gracefully. Chaining the
next run is NOT done here: the workflow's final step
(``scripts/chain_resume.py``, ``if: always()``) dispatches resume.yml,
so the chain also fires when the job is killed by the 6h limit and a
second dispatch cannot happen.
"""
from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path

from animation.blender_engine import BlenderEngine, BlenderUnavailable
from animation.local_animatediff import LocalShots
from animation.kaggle_backend import (KaggleShots, KaggleUnavailable, kaggle_configured,
                                      shot_clip_to_scene_part, split_shots)
from animation.scene_animator import ResumeNeeded, SceneAnimator
from audio.audio_mixer import mix_scene_audio
from audio.sound_effects import make_music, make_sfx
from audio.tts_engine import TTSEngine
from audio.voice_manager import VoiceManager, assign_voice
from characters.character_extractor import extract_characters, slugify
from characters.character_generator import PIPELINE_VERSION as CHARACTER_PIPELINE
from characters.character_generator import generate_character_assets
from characters.character_manager import CharacterManager
from characters.consistency_manager import verify_assets
from characters.outfit_manager import OutfitManager
from database.storage_manager import StorageManager
from database.supabase_client import SupabaseClient
from engine.checkpoint_manager import CheckpointManager
from engine.task_manager import TaskManager, task_key
from image_generation.background_generator import BACKGROUND_VERSION, generate_background
from image_generation.comfyui_client import ComfyUIClient
from story.screenplay import build_screenplay
from story.series_manager import SeriesManager
from story.story_generator import generate_story
from story.storyboard import build_storyboard, time_shots
from video_editor.subtitle_generator import write_ass
from video_editor.video_assembler import assemble_episode


class Orchestrator:
    def __init__(self, settings, episode_key: str):
        self.s = settings
        self.episode_key = episode_key
        self.start = time.time()
        self.root = Path(settings.work_dir)
        self.ep_dir = self.root / episode_key
        for sub in ["story", "backgrounds", "audio", "scenes", "output", "tmp"]:
            (self.ep_dir / sub).mkdir(parents=True, exist_ok=True)
        self.log_path = self.ep_dir / "production.log"
        self.supabase = SupabaseClient(settings.supabase_url, settings.supabase_service_role_key)
        self.storage = StorageManager(self.root / "storage", self.supabase)
        self.cp = CheckpointManager(settings.work_dir, episode_key, self.supabase)
        self.tasks = TaskManager(self.cp, max_retries=settings.max_retries)
        self.cm = CharacterManager(self.root / "characters", self.supabase)
        self.comfy = (None if settings.comfyui_mode == "off"
                      else ComfyUIClient(settings.comfyui_url))
        self.series = SeriesManager(self.root, self.storage, self.supabase)
        self.tts = TTSEngine(settings.piper_voice_dir, provider=settings.tts_provider,
                             kokoro_model_dir=settings.kokoro_model_dir)
        self.voices = VoiceManager(self.tts)
        self.result: dict = {"episode_key": episode_key, "status": "in_progress",
                             "storage_backend": self.storage.backend,
                             "tts_backend": self.tts.backend,
                             "gpu_available": settings.gpu_available,
                             "comfyui_mode": settings.comfyui_mode,
                             "comfyui_available": bool(self.comfy and self.comfy.is_available())}

    # ---------- helpers ----------
    def log(self, msg: str):
        line = f"[{time.strftime('%H:%M:%S')}] {msg}"
        print(line, flush=True)
        with open(self.log_path, "a", encoding="utf-8") as f:
            f.write(line + "\n")

    def should_stop(self) -> bool:
        return (time.time() - self.start) > self.s.runtime_limit_seconds

    def _db_asset(self, stored: dict, source: str, metadata: dict | None = None):
        if self.supabase.is_configured():
            try:
                self.supabase.upsert("generated_assets", {
                    "bucket": stored["bucket"], "path": stored["path"],
                    "uri": stored["uri"], "sha256": stored["sha256"],
                    "size_bytes": stored["size_bytes"], "source": source,
                    "metadata": metadata or {}}, on_conflict="bucket,path")
            except Exception as e:
                self.log(f"asset metadata mirror failed (non-fatal): {e}")

    # ---------- stages ----------
    def stage_story(self) -> dict:
        story_path = self.ep_dir / "story" / "story.json"
        # resumed runs carry only the episode key, hence the "story-" check
        standalone = bool(self.s.story_input.strip()) or self.episode_key.startswith("story-")
        if standalone:
            # a story someone gave stands alone: it never takes a slot of the
            # ongoing original series
            plan = {"series_id": f"standalone-{self.episode_key}", "episode_number": 1,
                    "planned_episodes": 1, "is_finale": True}
        else:
            plan = self.series.plan_episode(self.episode_key, self.s.genre, self.s)
        self.result["series"] = {k: plan[k] for k in
                                 ("series_id", "episode_number", "planned_episodes", "is_finale")}
        self.log(f"series: episode {plan['episode_number']} of {plan['planned_episodes']}"
                 + (" (finale)" if plan["is_finale"] else ""))

        def make():
            if standalone and not self.s.story_input.strip():
                raise RuntimeError(f"{self.episode_key} is a given-story episode but its "
                                   "story.json is gone and no story was passed again")
            existing = [{"name": c["name"], "appearance": c["appearance"]}
                        for c in self.cm.list_characters()]
            story = generate_story(
                self.s, existing,
                series_context="" if standalone else self.series.prompt_context(plan))
            story["series"] = {k: plan[k] for k in
                               ("series_id", "episode_number", "planned_episodes", "is_finale")}
            if not standalone:
                self.series.record_story_plan(plan, story)
            story_path.write_text(json.dumps(story, indent=2, ensure_ascii=False),
                                  encoding="utf-8")
            return story

        tid = task_key("story", self.episode_key + self.s.genre + plan["series_id"])
        story, skipped = self.tasks.run(tid, make, outputs=[str(story_path)])
        if skipped:
            story = json.loads(story_path.read_text(encoding="utf-8"))
            self.log("story: reused from checkpoint")
        else:
            self.log(f"story: generated '{story['title']}' (source={story.get('source')})")
        screenplay = build_screenplay(story)
        (self.ep_dir / "story" / "screenplay.json").write_text(
            json.dumps(screenplay, indent=2, ensure_ascii=False), encoding="utf-8")
        self.result["title"] = story["title"]
        self.result["story_source"] = story.get("source")
        if self.supabase.is_configured():
            try:
                self.supabase.upsert("episodes", {
                    "episode_key": self.episode_key, "title": story["title"],
                    "genre": story["genre"], "status": "in_progress",
                    "series_id": plan["series_id"],
                    "episode_number": plan["episode_number"],
                    "planned_episodes": plan["planned_episodes"],
                    "story": story, "config": self.s.public_dict()},
                    on_conflict="episode_key")
            except Exception as e:
                self.log(f"episode mirror failed (non-fatal): {e}")
        return screenplay

    def _restore_character_from_db(self, slug: str):
        if self.cm.exists(slug) or not self.supabase.is_configured():
            return
        try:
            rows = self.supabase.select("characters", {"slug": slug}, limit=1)
            if not rows:
                return
            profile = rows[0]["profile"]
            self.cm.save(profile)
            for rel in (profile.get("assets") or {}):
                dest = self.cm.char_dir(slug) / rel
                if not dest.exists():
                    self.storage.get_file("characters", f"{slug}/{rel}", dest)
            self.log(f"character {slug}: restored from Supabase")
        except Exception as e:
            self.log(f"character restore failed for {slug} (will regenerate): {e}")

    def stage_characters(self, screenplay) -> dict:
        profiles = {}
        outfits = OutfitManager(self.cm)
        for extracted in extract_characters(screenplay):
            self._restore_character_from_db(extracted["slug"])
            profile, created = self.cm.get_or_create(extracted)
            voice = assign_voice(profile)
            if profile.get("voice_profile") != voice:
                profile["voice_profile"] = voice
                self.cm.save(profile)
            char_dir = self.cm.char_dir(profile["slug"])
            front = char_dir / "front.png"

            def make_assets(profile=profile, char_dir=char_dir):
                # Reuse finished assets restored from cache/Supabase: a resumed
                # slow CPU run must never regenerate completed ComfyUI images.
                # Assets from an older pipeline, or procedural fallbacks made while
                # ComfyUI was down, are upgraded (finished SDXL images are reused).
                if profile.get("assets"):
                    ok, _ = verify_assets(profile, char_dir)
                    current = profile.get("asset_pipeline") == CHARACTER_PIPELINE
                    upgradable = (profile.get("asset_source") == "procedural_cpu"
                                  and self.result["comfyui_available"])
                    if ok and current and not upgradable and (char_dir / "front.png").exists():
                        self.log(f"character {profile['name']}: existing assets verified, "
                                 "generation skipped")
                        return {"assets": profile["assets"],
                                "source": profile.get("asset_source", "cache")}
                gen = generate_character_assets(profile, char_dir, self.s, self.comfy,
                                                should_stop=self.should_stop,
                                                log=lambda m, n=profile["name"]: self.log(
                                                    f"character {n}: {m}"))
                profile["assets"] = gen["assets"]
                profile["asset_source"] = gen["source"]
                profile["asset_pipeline"] = gen["pipeline"]
                if gen.get("rig"):
                    rig = gen["rig"]
                    self.log(f"character {profile['name']}: {gen['source']} cutout "
                             f"(front: {rig.get('front_source')}, "
                             f"background removal: {rig.get('cutout_method')}, "
                             f"face: {rig.get('face_method', 'n/a')})")
                if gen.get("comfy_error"):
                    self.log(f"character {profile['name']}: ComfyUI failed "
                             f"({gen['comfy_error'][:120]}); procedural fallback used")
                self.cm.save(profile)
                for rel in gen["assets"]:
                    stored = self.storage.put_file("characters", char_dir / rel,
                                                   f"{profile['slug']}/{rel}")
                    self._db_asset(stored, gen["source"], {"character": profile["slug"]})
                return gen

            if self.s.animation_backend == "rig2d":
                # drawn as a vector rig from the profile: no images to generate
                self.log(f"character {profile['name']}: 2D rig built from the profile")
                worn = dict(profile)
                clothing = extracted["appearance"].get("clothing")
                if clothing:      # same person, this episode's outfit
                    worn["appearance"] = {**profile.get("appearance", {}), "clothing": clothing}
                profiles[profile["name"]] = {"profile": worn, "dir": char_dir}
                continue
            tid = task_key("character", f"{profile['identity_hash']}-{CHARACTER_PIPELINE}")
            _, skipped = self.tasks.run(tid, make_assets, outputs=[str(front)])
            if skipped:
                profile = self.cm.load(profile["slug"]) or profile
                self.log(f"character {profile['name']}: reused existing reference")
            else:
                self.log(f"character {profile['name']}: {'created' if created else 'updated'} "
                         f"reference assets")
            # outfit variant if the story's clothing differs from the base outfit
            story_clothing = extracted["appearance"].get("clothing", "")
            if story_clothing and story_clothing != profile["appearance"].get("clothing"):
                outfit = outfits.get_or_create_outfit(profile, story_clothing, story_clothing)
                outfit_front = char_dir / "outfits" / outfit["slug"] / "front.png"
                if not outfit_front.exists():
                    # Outfit variants are not used by the animator yet, so they stay
                    # procedural instead of spending CPU hours on SDXL renders.
                    generate_character_assets(profile, char_dir, self.s, None,
                                              palette_override=outfit["palette_override"],
                                              outfit_slug=outfit["slug"])
                    self.log(f"character {profile['name']}: outfit variant '{outfit['name']}'")
            profiles[profile["name"]] = {"profile": profile, "dir": char_dir}
        return profiles

    def stage_backgrounds(self, screenplay) -> dict:
        backgrounds = {}
        if self.s.animation_backend == "rig2d" and self.s.art_style == "paper":
            # paper cut-out scenery is built by the renderer itself
            for scene in screenplay["scenes"]:
                backgrounds[scene["scene_number"]] = {"key": "paper", "layers": {},
                                                      "source": "paper"}
            self.log("backgrounds: paper cut-out scenery (built while rendering)")
            return backgrounds
        for scene in screenplay["scenes"]:
            bg_dir = self.ep_dir / "backgrounds"

            def make(scene=scene):
                return generate_background(scene, bg_dir, self.s.width, self.s.height,
                                           self.comfy, self.s)

            tid = task_key("background", f"{self.episode_key}-{scene['scene_number']}-"
                                         f"{BACKGROUND_VERSION}")
            bg, skipped = self.tasks.run(tid, make)
            if skipped or bg is None:
                bg = generate_background(scene, bg_dir, self.s.width, self.s.height,
                                         self.comfy, self.s)
            backgrounds[scene["scene_number"]] = bg
            self.log(f"background scene {scene['scene_number']}: {bg['key']} "
                     f"({'reused ' if bg.get('reused') else ''}{bg['source']})"
                     + (f" - ComfyUI failed: {bg['error']}" if bg.get("error") else ""))
        return backgrounds

    def stage_storyboard(self, screenplay) -> list:
        path = self.ep_dir / "story" / "storyboard.json"

        def make():
            boards = build_storyboard(screenplay)
            path.write_text(json.dumps(boards, indent=2), encoding="utf-8")
            return boards

        boards, skipped = self.tasks.run(task_key("storyboard", f"{self.episode_key}-shots-v2"),
                                         make, outputs=[str(path)])
        if skipped:
            boards = json.loads(path.read_text(encoding="utf-8"))
        return boards

    def stage_audio(self, screenplay, profiles) -> dict:
        audio = {}
        music = make_music(self.ep_dir / "audio", seconds=60,
                           mood="calm" if self.s.genre == "romance" else "adventure")
        plain_profiles = {name: info["profile"] for name, info in profiles.items()}
        for scene in screenplay["scenes"]:
            n = scene["scene_number"]
            out_wav = self.ep_dir / "audio" / f"scene{n}_mix.wav"
            timeline_path = self.ep_dir / "audio" / f"scene{n}_timeline.json"

            def make(scene=scene, out_wav=out_wav, timeline_path=timeline_path):
                synth = self.voices.synthesize_scene(scene, plain_profiles,
                                                     self.ep_dir / "audio")
                duration = max(scene["duration_seconds"], synth["duration_seconds"] + 0.6)
                sfx = []
                for name in scene.get("sound_effects") or []:
                    sfx.append((str(make_sfx(name, self.ep_dir / "audio")), 0.3))
                mix_scene_audio(synth["dialogue_wav"], str(music), sfx, out_wav,
                                music_volume=self.s.music_volume,
                                dialogue_volume=self.s.dialogue_volume,
                                sfx_volume=self.s.sfx_volume, target_duration=duration)
                timeline_path.write_text(json.dumps(
                    {"timeline": synth["timeline"], "duration": duration}, indent=2),
                    encoding="utf-8")
                return synth

            _, skipped = self.tasks.run(
                task_key("audio", f"{self.episode_key}-{n}-{self.s.audio_pipeline_version}"),
                make, outputs=[str(out_wav), str(timeline_path)])
            data = json.loads(timeline_path.read_text(encoding="utf-8"))
            audio[n] = {"wav": str(out_wav), "timeline": data["timeline"],
                        "duration": data["duration"]}
            self.log(f"audio scene {n}: {data['duration']:.1f}s ({self.tts.backend})"
                     + (" [reused]" if skipped else ""))
        return audio

    def stage_animation(self, screenplay, profiles, backgrounds, audio,
                        boards: list | None = None) -> list:
        videos = []
        blender = BlenderEngine(self.s)
        boards_by_scene = {b["scene_number"]: b for b in (boards or [])}
        plans = []
        for scene in screenplay["scenes"]:
            n = scene["scene_number"]
            scene = dict(scene)
            scene["duration_seconds"] = audio[n]["duration"]
            board = boards_by_scene.get(n)
            # cuts land on the real dialogue timing, not the estimated split
            shots = (time_shots(board["shots"], audio[n]["timeline"], audio[n]["duration"])
                     if board else None)
            if shots:
                shots_path = self.ep_dir / "story" / f"scene{n}_shots.json"
                shots_path.parent.mkdir(parents=True, exist_ok=True)
                shots_path.write_text(json.dumps(shots, indent=2), encoding="utf-8")
            plans.append((n, scene, shots))

        if self.s.animation_backend == "rig2d":
            return self._rig2d_scenes(plans, profiles, backgrounds, audio,
                                      screenplay.get("title", ""))
        clips = self._ai_clips(plans, profiles, backgrounds, audio)

        for n, scene, shots in plans:
            out = self.ep_dir / "scenes" / f"scene{n}.mp4"
            sub_shots = split_shots(shots, n) if shots else []
            scene_clips = {s["id"]: clips[s["id"]] for s in sub_shots if s["id"] in clips}

            def make(scene=scene, out=out, n=n, shots=shots, sub_shots=sub_shots,
                     scene_clips=scene_clips):
                backend = self.s.animation_backend
                if backend == "blender":
                    try:
                        return blender.render_scene(scene, profiles, backgrounds[n],
                                                    out, self.ep_dir / "tmp",
                                                    audio[n]["duration"])
                    except BlenderUnavailable as e:
                        self.log(f"scene {n}: Blender unavailable ({e}); CPU animator used")
                animator = SceneAnimator(self.s, profiles, backgrounds[n])
                if scene_clips:
                    return self._scene_from_clips(animator, scene, audio[n], shots,
                                                  sub_shots, scene_clips, out)

                def on_chunk(done, total):
                    self.cp.data.setdefault("animation_progress", {})[str(n)] = {
                        "frames_done": done, "frames_total": total}
                    self.cp.save()

                return animator.render_scene(scene, audio[n]["timeline"], out,
                                             self.ep_dir / "tmp" / f"scene{n}",
                                             on_chunk=on_chunk,
                                             should_stop=self.should_stop,
                                             shots=shots)

            clip_key = ",".join(sorted(scene_clips))
            _, skipped = self.tasks.run(
                task_key("animation", f"{self.episode_key}-{n}-{self.s.audio_pipeline_version}-"
                         f"{audio[n]['duration']:.3f}-{json.dumps(shots, sort_keys=True)}-"
                         f"{clip_key}"),
                make, outputs=[str(out)])
            self.cp.mark_scene(n, True)
            videos.append(str(out))
            kind = (f"AI motion {len(scene_clips)}/{len(sub_shots)} shots" if scene_clips
                    else "CPU animator")
            self.log(f"animation scene {n}: done ({kind})" + (" [reused]" if skipped else ""))
            if self.should_stop():
                raise ResumeNeeded("runtime budget reached between scenes")
        return videos

    def _rig2d_scenes(self, plans, profiles, backgrounds, audio, title="") -> list:
        """Rigged 2D cartoon: every scene acted and rendered by animation/rig2d."""
        from animation.rig2d import RIG_VERSION
        from animation.rig2d.stage import Stage
        videos = []
        for n, scene, shots in plans:
            out = self.ep_dir / "scenes" / f"scene{n}.mp4"

            if n == plans[0][0] and title:
                scene = {**scene, "title_card": title}

            def make(scene=scene, n=n, shots=shots, out=out):
                stage = Stage(self.s, profiles, backgrounds[n], scene, audio[n]["timeline"],
                              audio[n]["duration"], shots)
                return stage.render(out)

            t0 = time.time()
            _, skipped = self.tasks.run(
                task_key("animation", f"{self.episode_key}-{n}-rig2d-{RIG_VERSION}-{self.s.art_style}-"
                         f"{self.s.width}x{self.s.height}@{self.s.fps}-"
                         f"{audio[n]['duration']:.3f}-{json.dumps(shots, sort_keys=True)}"),
                make, outputs=[str(out)])
            self.cp.mark_scene(n, True)
            videos.append(str(out))
            self.log(f"animation scene {n}: 2D rig" + (" [reused]" if skipped else
                                                        f" rendered in {time.time() - t0:.0f}s"))
            if self.should_stop():
                raise ResumeNeeded("runtime budget reached between scenes")
        return videos

    def _ai_clips(self, plans, profiles, backgrounds, audio) -> dict:
        """AnimateDiff clips: on a free Kaggle GPU when set up, else on this machine.

        Returns {} (the CPU puppet animator is used) for the cpu backend or
        when both routes are unavailable."""
        backend = self.s.animation_backend
        if backend not in ("kaggle", "local"):
            return {}
        jobs = []
        for n, scene, shots in plans:
            if not shots:
                continue
            jobs.append({"scene": scene, "timeline": audio[n]["timeline"],
                         "duration": audio[n]["duration"], "shots": shots,
                         "sub_shots": split_shots(shots, n), "profiles": profiles,
                         "animator": SceneAnimator(self.s, profiles, backgrounds[n])})
        if backend == "kaggle":
            if not kaggle_configured():
                self.log("animation: Kaggle credentials not set (KAGGLE_USERNAME/KAGGLE_KEY)")
            else:
                try:
                    clips = KaggleShots(self.s, self.ep_dir, self.cp, self.log).run(
                        jobs, should_stop=self.should_stop)
                    if clips:
                        return clips
                except ResumeNeeded:
                    raise
                except (KaggleUnavailable, Exception) as e:  # never lose the episode
                    self.log(f"animation: Kaggle failed ({str(e)[:300]})")
        if not self.s.local_animatediff or self.s.demo_mode:
            # demo mode is the quick no-download check: puppet animator only
            self.log("animation: using the CPU animator")
            return {}
        self.log("animation: AnimateDiff on this machine (slow on a CPU; resumes across runs)")
        try:
            return LocalShots(self.s, self.ep_dir, self.cp, self.log).run(
                jobs, seconds_left=lambda: self.s.runtime_limit_seconds
                - (time.time() - self.start))
        except ResumeNeeded:
            raise
        except Exception as e:
            self.log(f"animation: local AnimateDiff failed ({str(e)[:300]}); "
                     "using the CPU animator")
            return {}

    def _scene_from_clips(self, animator, scene, scene_audio, shots, sub_shots, clips,
                          out: Path) -> Path:
        """Cut AI clips to the shot timing; shots without a clip use the CPU animator."""
        work = self.ep_dir / "tmp" / f"scene{scene['scene_number']}_ai"
        work.mkdir(parents=True, exist_ok=True)
        fps = self.s.fps
        duration = scene_audio["duration"]
        parts = []
        for i, sub in enumerate(sub_shots):
            seconds = (duration - sub["start_seconds"] if i == len(sub_shots) - 1
                       else sub["duration_seconds"])
            part = work / f"part{i:03d}.mp4"
            if sub["id"] in clips:
                shot_clip_to_scene_part(clips[sub["id"]], seconds, self.s, part)
            else:
                start = int(round(sub["start_seconds"] * fps))
                end = start + max(1, int(round(seconds * fps)))
                animator._render_chunk(scene, scene_audio["timeline"], duration,
                                       start, end, part, shots)
            parts.append(part)
        list_file = work / "parts.txt"
        list_file.write_text("".join(f"file '{p.resolve()}'\n" for p in parts),
                             encoding="utf-8")
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0",
                        "-i", str(list_file), "-c:v", "libx264", "-pix_fmt", "yuv420p",
                        "-r", str(fps), "-t", f"{duration:.3f}", str(out)], check=True)
        return out

    def stage_assembly(self, screenplay, audio, videos) -> dict:
        out = self.ep_dir / "output" / f"{self.episode_key}.mp4"
        subs = self.ep_dir / "output" / "subtitles.ass"
        scene_timelines = []
        offset = 0.0
        for scene in screenplay["scenes"]:
            n = scene["scene_number"]
            scene_timelines.append({"offset": offset, "timeline": audio[n]["timeline"]})
            offset += audio[n]["duration"]
        write_ass(scene_timelines, subs, self.s.width, self.s.height)

        def make():
            info = assemble_episode(videos, [audio[s["scene_number"]]["wav"]
                                             for s in screenplay["scenes"]],
                                    str(subs), out, fps=self.s.fps)
            return info

        info, skipped = self.tasks.run(
            task_key("assembly", f"{self.episode_key}-{self.s.audio_pipeline_version}"),
            make, outputs=[str(out)])
        if skipped:
            from video_editor.ffmpeg_engine import video_info
            info = video_info(str(out))
        stored = self.storage.put_file("final_videos", out, f"{self.episode_key}.mp4")
        self._db_asset(stored, "render", {"episode": self.episode_key})
        self.log(f"assembly: final MP4 {info}")
        return {"path": str(out), "info": info, "storage": stored}

    def stage_publish(self, final: dict, title: str) -> dict | None:
        if not self.s.auto_publish:
            return None
        from video_editor.youtube_publisher import YouTubePublisher
        pub = YouTubePublisher()
        if not pub.configured():
            self.log("publish: auto_publish on but YouTube credentials missing; skipped")
            return {"published": False, "reason": "credentials missing"}
        result = pub.upload(final["path"], title,
                            "Original anime episode generated by Japanese Anime AI Studio.",
                            privacy=self.s.youtube_privacy)
        self.log(f"publish: uploaded {result['url']} ({self.s.youtube_privacy})")
        return {"published": True, **result}

    # ---------- main run ----------
    def run(self) -> dict:
        self.log(f"episode {self.episode_key}: start "
                 f"(demo={self.s.demo_mode}, storage={self.storage.backend}, "
                 f"tts={self.tts.backend}, comfyui={self.result['comfyui_available']}, "
                 f"gpu={self.s.gpu_available})")
        try:
            self.cp.set_stage("story")
            screenplay = self.stage_story()
            if self.should_stop():
                raise ResumeNeeded("runtime budget reached after story")
            self.cp.set_stage("characters")
            profiles = self.stage_characters(screenplay)
            self.cp.set_stage("backgrounds")
            backgrounds = self.stage_backgrounds(screenplay)
            if self.result["comfyui_available"] and self.comfy.free_memory():
                # image generation is done: give its RAM back to rendering
                self.log("ComfyUI models unloaded to free RAM for animation")
            self.cp.set_stage("storyboard")
            boards = self.stage_storyboard(screenplay)
            self.cp.set_stage("audio")
            audio = self.stage_audio(screenplay, profiles)
            self.cp.set_stage("animation")
            videos = self.stage_animation(screenplay, profiles, backgrounds, audio, boards)
            self.cp.set_stage("assembly")
            final = self.stage_assembly(screenplay, audio, videos)
            publish = self.stage_publish(final, screenplay["title"])
            series_result = self.series.complete_episode(
                self.episode_key, screenplay, final["storage"]["uri"])
            self.result["series_result"] = series_result
            if series_result.get("series_completed"):
                self.log("series: arc completed; next production will start a new story")
            self.cp.set_stage("completed", status="completed")
            self.result.update({"status": "completed", "final_video": final["path"],
                                "video_info": final["info"], "publish": publish})
            if self.supabase.is_configured():
                try:
                    self.supabase.upsert("episodes", {
                        "episode_key": self.episode_key, "status": "completed",
                        "final_video_uri": final["storage"]["uri"]},
                        on_conflict="episode_key")
                except Exception:
                    pass
            self.log(f"episode {self.episode_key}: completed -> {final['path']}")
        except ResumeNeeded as e:
            self.cp.set_stage(self.cp.data.get("stage", "animation"), status="resumable")
            # No dispatch here: scripts/chain_resume.py (workflow step,
            # if: always()) dispatches the next run, including after a
            # hard 6h timeout that never reaches this handler.
            dispatch = {"dispatched": False,
                        "reason": "chained by workflow step scripts/chain_resume.py"}
            self.result.update({"status": "resumable", "reason": str(e), "resume": dispatch})
            self.log(f"episode {self.episode_key}: resumable ({e}); resume dispatch: {dispatch}")
        except Exception as e:
            self.cp.set_stage(self.cp.data.get("stage", "unknown"), status="failed")
            self.result.update({"status": "failed", "error": str(e)})
            self.log(f"episode {self.episode_key}: FAILED: {e}")
            raise
        return self.result
