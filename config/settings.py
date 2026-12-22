"""Production settings: JSON config file + environment overrides.

Secrets are read from the environment only (GitHub Secrets in CI).
Nothing secret is ever written to disk or logs by this module.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import dataclass, field, asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = ROOT / "config" / "production_config.json"

GENRES = ["action", "adventure", "fantasy", "romance", "mystery",
          "horror", "science_fiction", "slice_of_life", "supernatural"]


def detect_gpu() -> bool:
    """True only when a real NVIDIA GPU answers. Never assume GPU access."""
    if not shutil.which("nvidia-smi"):
        return False
    try:
        r = subprocess.run(["nvidia-smi", "-L"], capture_output=True, text=True, timeout=10)
        return r.returncode == 0 and "GPU" in r.stdout
    except Exception:
        return False


@dataclass
class Settings:
    genre: str = "adventure"
    visual_style: str = ("Japanese anime, clean bold outlines, large expressive eyes "
                         "with detailed irises, cel shading, vibrant colours")
    episode_duration_seconds: int = 180
    width: int = 1920
    height: int = 1080
    fps: int = 24
    num_scenes: int = 6
    production_frequency: str = "weekly"
    character_generation_quality: str = "high"   # low | medium | high
    image_model: str = "animagine-xl-3.1.safetensors"
    animation_complexity: str = "medium"         # low | medium | high
    animation_backend: str = "rig2d"             # rig2d | cpu | local | kaggle | blender | opentoonz
    # cartoon: rigged 2D cartoon characters drawn as vectors (rig2d backend);
    # anime: the older SDXL anime character pipeline
    art_style: str = "cartoon"
    voice_language: str = "en"
    music_volume: float = 0.18
    dialogue_volume: float = 1.0
    sfx_volume: float = 0.5
    render_quality: str = "high"
    max_retries: int = 3
    checkpoint_interval_seconds: int = 120
    gpu_available: bool = False
    auto_publish: bool = False
    demo_mode: bool = False
    # Hard safety threshold: stop and checkpoint well before the 6h Actions limit.
    runtime_limit_seconds: int = 5 * 3600 + 30 * 60
    max_resume_dispatches: int = 10
    # start the next episode as soon as one finishes (needs GROQ_API_KEY so each
    # episode gets a new story; stop it with the repo variable ANIME_CONTINUOUS=false)
    continuous_episodes: bool = True
    # A story given by a person or an AI agent (--story / --story-file, or the
    # ANIME_STORY / ANIME_STORY_FILE env): story JSON is used as is, plain
    # text is adapted into story JSON by Groq. Empty = write an original story.
    story_input: str = ""
    groq_model: str = "llama-3.3-70b-versatile"
    comfyui_url: str = "http://127.0.0.1:8188"
    # external = call a GPU ComfyUI server; cpu_actions = ComfyUI runs with
    # --cpu inside the GitHub Actions job (very slow, user-approved);
    # off = never call ComfyUI (procedural fallback only).
    comfyui_mode: str = "external"
    comfyui_steps: int = 28
    comfyui_width: int = 832
    comfyui_height: int = 1216
    comfyui_timeout_seconds: int = 3600
    comfyui_expression_set: str = "full"  # full | key | none
    # Free CPU character pipeline: one full-body image, anime ESRGAN upscale,
    # background removal, then face-only repaints for expressions/blinks/mouths.
    comfyui_face_size: int = 640
    # ComfyUI runs the full step count even at partial denoise, so face edits
    # get their own (lower) step count to keep CPU time down.
    comfyui_face_steps: int = 12
    comfyui_upscale: bool = True
    comfyui_upscale_model: str = "RealESRGAN_x4plus_anime_6B.pth"
    comfyui_turnaround: bool = False  # side/back views via IP-Adapter (extra models)
    # draw rough eye/mouth shapes before each face edit so expressions read strongly
    comfyui_expression_guides: bool = True
    # real anime motion on a free Kaggle GPU (animation_backend "kaggle");
    # needs KAGGLE_USERNAME / KAGGLE_KEY, otherwise the CPU animator is used
    kaggle_dataset_slug: str = "anime-studio-job"
    kaggle_kernel_slug: str = "anime-studio-animate"
    kaggle_base_model: str = "Meina/MeinaMix_V11"
    kaggle_width: int = 768
    kaggle_height: int = 432
    kaggle_fps: int = 8
    kaggle_steps: int = 20
    kaggle_ip_adapter_scale: float = 0.0
    kaggle_max_rounds: int = 2
    kaggle_poll_seconds: int = 60
    # Without a Kaggle GPU, run the same AnimateDiff animation on this machine
    # (CPU included) in a fast few-step mode (Hyper-SD LoRA); episodes then spread over a
    # few chained workflow runs. False = the quick CPU puppet animator instead.
    # how much AnimateDiff may redraw the CPU animator's frames (0-1): higher
    # = more anime motion and detail, lower = closer to the original frames
    ai_motion_strength: float = 0.55
    local_animatediff: bool = True
    local_ad_width: int = 512
    local_ad_height: int = 288
    local_ad_fps: int = 8
    local_ad_steps: int = 8
    local_ad_guidance: float = 1.0
    local_ad_window_seconds: int = 300
    character_reference_dir: str = "assets/characters"
    rembg_model_dir: str = "models/rembg"
    face_model_dir: str = "models/face_detect"
    download_helper_models: bool = True  # False: never fetch cutout/face models
    piper_voice_dir: str = "models/piper"
    tts_provider: str = "kokoro"  # kokoro | piper | espeak-ng | silence
    kokoro_model_dir: str = "models/kokoro"
    audio_pipeline_version: str = "kokoro-normal-v4-fast"
    series_min_episodes: int = 10
    series_max_episodes: int = 12
    youtube_privacy: str = "private"  # private | unlisted | public
    work_dir: str = "data/production"
    extra: dict = field(default_factory=dict)

    # --- secrets / endpoints from environment (never persisted) ---
    @property
    def groq_api_key(self) -> str:
        return os.environ.get("GROQ_API_KEY", "")

    @property
    def supabase_url(self) -> str:
        return os.environ.get("SUPABASE_URL", "")

    @property
    def supabase_service_role_key(self) -> str:
        return os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")

    @property
    def supabase_configured(self) -> bool:
        return bool(self.supabase_url and self.supabase_service_role_key)

    def public_dict(self) -> dict:
        """Config safe to log/store: contains no secrets."""
        return asdict(self)


def read_story_file(path: str | Path) -> str:
    p = Path(path)
    if not p.is_file():
        raise ValueError(f"story file not found: {p}")
    return p.read_text(encoding="utf-8")


def load_settings(config_path: str | Path | None = None, overrides: dict | None = None) -> Settings:
    data: dict = {}
    path = Path(config_path) if config_path else DEFAULT_CONFIG_PATH
    if path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
    known = set(Settings.__dataclass_fields__)
    clean = {k: v for k, v in data.items() if k in known}
    extra = {k: v for k, v in data.items() if k not in known}
    s = Settings(**clean, extra=extra)
    # Environment overrides for CI convenience
    if os.environ.get("ANIME_GENRE"):
        s.genre = os.environ["ANIME_GENRE"]
    if os.environ.get("COMFYUI_URL"):
        s.comfyui_url = os.environ["COMFYUI_URL"]
    if os.environ.get("COMFYUI_MODE"):
        s.comfyui_mode = os.environ["COMFYUI_MODE"]
    if os.environ.get("COMFYUI_STEPS"):
        s.comfyui_steps = int(os.environ["COMFYUI_STEPS"])
    if os.environ.get("COMFYUI_EXPRESSION_SET"):
        s.comfyui_expression_set = os.environ["COMFYUI_EXPRESSION_SET"]
    if os.environ.get("COMFYUI_TIMEOUT_SECONDS"):
        s.comfyui_timeout_seconds = int(os.environ["COMFYUI_TIMEOUT_SECONDS"])
    if os.environ.get("ART_STYLE"):
        s.art_style = os.environ["ART_STYLE"]
    if os.environ.get("ANIMATION_BACKEND"):
        s.animation_backend = os.environ["ANIMATION_BACKEND"]
    if os.environ.get("ANIME_STORY", "").strip():
        s.story_input = os.environ["ANIME_STORY"]
    if os.environ.get("ANIME_STORY_FILE", "").strip():
        s.story_input = read_story_file(os.environ["ANIME_STORY_FILE"].strip())
    if os.environ.get("ANIME_DEMO") == "1":
        s.demo_mode = True
    if os.environ.get("ANIME_TTS_PROVIDER"):
        s.tts_provider = os.environ["ANIME_TTS_PROVIDER"]
    if os.environ.get("KOKORO_MODEL_DIR"):
        s.kokoro_model_dir = os.environ["KOKORO_MODEL_DIR"]
    if os.environ.get("YOUTUBE_AUTO_PUBLISH") == "1":
        s.auto_publish = True
    if os.environ.get("YOUTUBE_PRIVACY"):
        s.youtube_privacy = os.environ["YOUTUBE_PRIVACY"]
    if overrides:
        for k, v in overrides.items():
            if k in known and v is not None:
                setattr(s, k, v)
    if s.genre not in GENRES:
        raise ValueError(f"Unknown genre {s.genre!r}; choose one of {GENRES}")
    if s.width <= 0 or s.height <= 0 or s.fps <= 0:
        raise ValueError("width/height/fps must be positive")
    if s.comfyui_mode not in ("external", "cpu_actions", "off"):
        raise ValueError("comfyui_mode must be external, cpu_actions or off")
    if not 256 <= s.comfyui_face_size <= 1024 or s.comfyui_face_size % 64:
        raise ValueError("comfyui_face_size must be a multiple of 64 between 256 and 1024")
    if s.comfyui_expression_set not in ("full", "key", "none"):
        raise ValueError("comfyui_expression_set must be full, key or none")
    if s.tts_provider not in ("kokoro", "piper", "espeak-ng", "silence"):
        raise ValueError("tts_provider must be kokoro, piper, espeak-ng or silence")
    if not (10 <= s.series_min_episodes <= s.series_max_episodes <= 12):
        raise ValueError("series episode range must stay within 10-12 episodes")
    if s.youtube_privacy not in ("private", "unlisted", "public"):
        raise ValueError("youtube_privacy must be private, unlisted or public")
    s.gpu_available = detect_gpu()
    return s
