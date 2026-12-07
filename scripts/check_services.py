"""Report real service/tool status. Never fabricates success."""
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from animation.blender_engine import BlenderEngine
from config.settings import load_settings
from database.supabase_client import SupabaseClient
from audio.tts_engine import TTSEngine
from image_generation.comfyui_client import ComfyUIClient
from video_editor.youtube_publisher import YouTubePublisher


def main():
    s = load_settings()
    print(f"Groq API key configured: {bool(s.groq_api_key)}")
    from animation.kaggle_backend import kaggle_configured
    print(f"Animation backend: {s.animation_backend}; Kaggle GPU credentials configured: "
          f"{kaggle_configured()} (without them the CPU animator is used)")
    ok, msg = SupabaseClient(s.supabase_url, s.supabase_service_role_key).health_check()
    print(f"Supabase configured: {s.supabase_configured}; health: {ok} ({msg})")
    print(f"ComfyUI mode: {s.comfyui_mode}; reachable at {s.comfyui_url}: "
          f"{ComfyUIClient(s.comfyui_url).is_available()}")
    blender = BlenderEngine(s)
    print(f"Blender: {blender.version()}")
    print(f"ffmpeg: {bool(shutil.which('ffmpeg'))}, ffprobe: {bool(shutil.which('ffprobe'))}")
    tts = TTSEngine(s.piper_voice_dir, provider=s.tts_provider,
                    kokoro_model_dir=s.kokoro_model_dir)
    print(f"TTS provider: {s.tts_provider}; detected backend: {tts.backend}")
    print(f"piper: {bool(shutil.which('piper'))}, espeak-ng: {bool(shutil.which('espeak-ng'))}")
    print(f"Series episodes per story: {s.series_min_episodes}-{s.series_max_episodes}")
    print(f"YouTube configured: {YouTubePublisher().configured()}; auto_publish: {s.auto_publish}; privacy: {s.youtube_privacy}")
    print(f"GPU detected: {s.gpu_available} (GitHub ubuntu runners have no GPU)")


if __name__ == "__main__":
    main()
