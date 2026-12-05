"""Model inventory for ComfyUI. Downloads are explicit, never automatic
in CI (SDXL weights are several GB and CPU runners cannot use them well).

cpu_actions (the free GitHub Actions route) downloads only the SDXL anime
checkpoint and the small anime upscaler. IP-Adapter/CLIP vision are only
needed for the optional side/back turnaround (comfyui_turnaround).
Verify each model's licence before commercial use.
"""
from __future__ import annotations

from pathlib import Path

REQUIRED_MODELS = [
    {"file": "animagine-xl-3.1.safetensors", "kind": "checkpoint (anime SDXL)",
     "source": "https://huggingface.co/cagliostrolab/animagine-xl-3.1",
     "install_dir": "models/checkpoints",
     "licence_note": "Check the model card licence before commercial use.",
     "download": {"repo_id": "cagliostrolab/animagine-xl-3.1",
                  "filename": "animagine-xl-3.1.safetensors", "cpu_actions": True}},
    {"file": "ip-adapter-plus_sdxl_vit-h.safetensors", "kind": "IP-Adapter SDXL",
     "source": "https://huggingface.co/h94/IP-Adapter",
     "install_dir": "models/ipadapter",
     "licence_note": "Apache-2.0 per model card; verify before use.",
     "download": {"repo_id": "h94/IP-Adapter",
                  "filename": "sdxl_models/ip-adapter-plus_sdxl_vit-h.safetensors",
                  "cpu_actions": False}},
    {"file": "CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors", "kind": "CLIP vision encoder",
     "source": "https://huggingface.co/h94/IP-Adapter",
     "install_dir": "models/clip_vision",
     "licence_note": "Verify licence on the model card.",
     "download": {"repo_id": "h94/IP-Adapter",
                  "filename": "models/image_encoder/model.safetensors",
                  "cpu_actions": False}},
    {"file": "RealESRGAN_x4plus_anime_6B.pth", "kind": "anime ESRGAN upscaler (18 MB)",
     "source": "https://github.com/xinntao/Real-ESRGAN",
     "install_dir": "models/upscale_models",
     "licence_note": "BSD-3-Clause per the Real-ESRGAN repository.",
     "download": {"url": "https://github.com/xinntao/Real-ESRGAN/releases/download/"
                         "v0.2.2.4/RealESRGAN_x4plus_anime_6B.pth",
                  "cpu_actions": True}},
    {"file": "controlnet-openpose-sdxl-1.0.safetensors", "kind": "ControlNet OpenPose SDXL",
     "source": "https://huggingface.co/thibaud/controlnet-openpose-sdxl-1.0",
     "install_dir": "models/controlnet",
     "licence_note": "Verify licence on the model card.",
     "download": {"repo_id": "thibaud/controlnet-openpose-sdxl-1.0",
                  "filename": "controlnet-openpose-sdxl-1.0.safetensors",
                  "cpu_actions": False}},
]

CUSTOM_NODES = [
    {"name": "ComfyUI_IPAdapter_plus",
     "source": "https://github.com/cubiq/ComfyUI_IPAdapter_plus"},
]


def check_models(comfyui_dir: str | Path) -> list[dict]:
    base = Path(comfyui_dir)
    out = []
    for m in REQUIRED_MODELS:
        p = base / m["install_dir"] / m["file"]
        out.append({**m, "present": p.exists(), "path": str(p)})
    return out


def model_instructions() -> str:
    lines = ["Install ComfyUI, then download these models into your ComfyUI folder:"]
    for m in REQUIRED_MODELS:
        lines.append(f"- {m['file']} ({m['kind']}) from {m['source']} -> {m['install_dir']}/")
    lines.append("Custom nodes:")
    for n in CUSTOM_NODES:
        lines.append(f"- {n['name']}: {n['source']}")
    lines.append("SDXL on a CPU-only GitHub runner is very slow. The cpu_actions mode "
                 "runs ComfyUI with --cpu inside the job anyway (user-approved), with "
                 "reduced steps/resolution and checkpoint-resume; a GPU ComfyUI server "
                 "via COMFYUI_URL remains the fast option.")
    return "\n".join(lines)
