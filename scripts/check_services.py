"""Report real service/tool status. Never fabricates success."""
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from animation.blender_engine import BlenderEngine
from config.settings import load_settings
from database.supabase_client import SupabaseClient
from image_generation.comfyui_client import ComfyUIClient


def main():
    s = load_settings()
    print(f"Groq API key configured: {bool(s.groq_api_key)}")
    ok, msg = SupabaseClient(s.supabase_url, s.supabase_service_role_key).health_check()
    print(f"Supabase configured: {s.supabase_configured}; health: {ok} ({msg})")
    print(f"ComfyUI mode: {s.comfyui_mode}; reachable at {s.comfyui_url}: "
          f"{ComfyUIClient(s.comfyui_url).is_available()}")
    blender = BlenderEngine(s)
    print(f"Blender: {blender.version()}")
    print(f"ffmpeg: {bool(shutil.which('ffmpeg'))}, ffprobe: {bool(shutil.which('ffprobe'))}")
    print(f"piper: {bool(shutil.which('piper'))}, espeak-ng: {bool(shutil.which('espeak-ng'))}")
    print(f"GPU detected: {s.gpu_available} (GitHub ubuntu runners have no GPU)")


if __name__ == "__main__":
    main()
