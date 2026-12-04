"""Download the ComfyUI models needed by the CPU Actions mode.

Downloads only the cpu_actions models (SDXL checkpoint, IP-Adapter Plus,
CLIP vision encoder). Existing files are kept. Uses huggingface_hub when
available, otherwise streams the standard Hugging Face resolve URL.
"""
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from image_generation.model_manager import REQUIRED_MODELS

MIN_SIZES = {"animagine-xl-3.1.safetensors": 6_000_000_000,
             "ip-adapter-plus_sdxl_vit-h.safetensors": 500_000_000,
             "CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors": 2_000_000_000}


def download_one(spec: dict, comfy_dir: Path) -> Path:
    dest = comfy_dir / spec["install_dir"] / spec["file"]
    dest.parent.mkdir(parents=True, exist_ok=True)
    minimum = MIN_SIZES.get(spec["file"], 1_000_000)
    if dest.exists() and dest.stat().st_size >= minimum:
        print(f"keep existing {dest} ({dest.stat().st_size} bytes)")
        return dest
    dl = spec["download"]
    print(f"downloading {dl['repo_id']}/{dl['filename']} -> {dest}")
    try:
        from huggingface_hub import hf_hub_download
        cached = hf_hub_download(repo_id=dl["repo_id"], filename=dl["filename"])
        shutil.copy2(cached, dest)
    except ImportError:
        import requests
        url = f"https://huggingface.co/{dl['repo_id']}/resolve/main/{dl['filename']}"
        with requests.get(url, stream=True, timeout=120) as r:
            r.raise_for_status()
            with open(dest, "wb") as f:
                for chunk in r.iter_content(chunk_size=8 * 1024 * 1024):
                    f.write(chunk)
    size = dest.stat().st_size
    if size < minimum:
        raise RuntimeError(f"downloaded file too small: {dest} ({size} bytes)")
    print(f"done {dest} ({size} bytes)")
    return dest


def main():
    comfy_dir = Path(sys.argv[1] if len(sys.argv) > 1 else "ComfyUI")
    for spec in REQUIRED_MODELS:
        if spec.get("download", {}).get("cpu_actions"):
            download_one(spec, comfy_dir)
    print("all CPU ComfyUI models ready")


if __name__ == "__main__":
    main()
