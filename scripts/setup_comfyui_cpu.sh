#!/usr/bin/env bash
# Install and start ComfyUI in CPU mode inside a GitHub Actions job.
# This is intentionally slow (user-approved): SDXL on CPU takes minutes
# per image. The automation checkpoints between tasks and resumes.
set -euo pipefail

COMFY_DIR="${COMFYUI_DIR:-ComfyUI}"
echo "== disk before setup =="
df -h . | tail -1

if [ ! -d "$COMFY_DIR/.git" ]; then
  echo "cloning ComfyUI"
  git clone --depth 1 https://github.com/Comfy-Org/ComfyUI.git "$COMFY_DIR.tmp"
  mkdir -p "$COMFY_DIR"
  cp -a "$COMFY_DIR.tmp/." "$COMFY_DIR/"
  rm -rf "$COMFY_DIR.tmp"
fi

if [ ! -d "$COMFY_DIR/custom_nodes/ComfyUI_IPAdapter_plus/.git" ]; then
  echo "cloning ComfyUI_IPAdapter_plus"
  git clone --depth 1 https://github.com/cubiq/ComfyUI_IPAdapter_plus.git \
    "$COMFY_DIR/custom_nodes/ComfyUI_IPAdapter_plus"
fi

# Loading SDXL briefly peaks near 14 GB (file copy + converted weights) before
# settling around 8 GB. Extra swap on the runner's spare disk absorbs that
# spike so the 16 GB runner never kills ComfyUI. Free; GitHub runners only.
if [ "${GITHUB_ACTIONS:-}" = "true" ] && [ ! -f /mnt/anime-swap ]; then
  echo "adding 8 GB swap for the model-load memory spike"
  sudo fallocate -l 8G /mnt/anime-swap && sudo chmod 600 /mnt/anime-swap \
    && sudo mkswap /mnt/anime-swap >/dev/null && sudo swapon /mnt/anime-swap \
    || echo "could not add swap (continuing)"
  free -h | head -3
fi

echo "installing CPU PyTorch and ComfyUI dependencies"
python -m pip install --upgrade pip
python -m pip install torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cpu
python -m pip install -r "$COMFY_DIR/requirements.txt" huggingface_hub

echo "downloading models"
python scripts/download_comfyui_models.py "$COMFY_DIR"

echo "starting ComfyUI in CPU mode"
cd "$COMFY_DIR"
# SDXL in fp32 needs ~14 GB of RAM on CPU, which a 16 GB runner cannot spare.
# Keep weights in bf16 (ComfyUI casts each layer to fp32 for the maths on
# CPU), roughly halving model memory. Override with COMFYUI_EXTRA_ARGS.
EXTRA_ARGS="${COMFYUI_EXTRA_ARGS:---bf16-unet --bf16-text-enc}"
# shellcheck disable=SC2086
nohup python main.py --cpu $EXTRA_ARGS --listen 127.0.0.1 --port 8188 > comfyui.log 2>&1 &
echo $! > comfyui.pid
cd - >/dev/null

echo "waiting for ComfyUI /system_stats"
for i in $(seq 1 60); do
  if curl -sf http://127.0.0.1:8188/system_stats >/dev/null; then
    echo "ComfyUI CPU server is up"
    curl -s http://127.0.0.1:8188/system_stats | head -c 500 || true
    echo
    exit 0
  fi
  sleep 10
done

echo "ComfyUI did not start in time; last log lines:"
tail -50 "$COMFY_DIR/comfyui.log" || true
exit 1
