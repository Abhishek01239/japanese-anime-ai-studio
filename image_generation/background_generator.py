"""Background generation: ComfyUI when available, layered procedural
anime backgrounds otherwise. Backgrounds are produced as parallax layers
(far / mid / near) so the animator can move them at different speeds.
Reusable backgrounds are cached by location key.
"""
from __future__ import annotations

import hashlib
import random
from pathlib import Path

from PIL import Image, ImageDraw

from characters.character_extractor import slugify


def location_key(scene: dict) -> str:
    text = f"{scene.get('location','')} {scene.get('background','')}".lower()
    for key in ["classroom", "school", "station", "forest", "mountain", "bedroom",
                "restaurant", "street", "city", "future", "fantasy", "beach", "park"]:
        if key in text:
            return key
    return "park"


def _sky(w, h, top, bottom):
    img = Image.new("RGBA", (w, h))
    d = ImageDraw.Draw(img)
    for y in range(h):
        f = y / max(h - 1, 1)
        d.line([(0, y), (w, y)], fill=tuple(int(top[i] + (bottom[i] - top[i]) * f) for i in range(3)) + (255,))
    return img


def _draw_far(key, w, h, rng):
    if key in ("station", "forest"):
        img = _sky(w, h, (25, 30, 70), (90, 70, 120))
        d = ImageDraw.Draw(img)
        for _ in range(140):
            x, y = rng.randrange(w), rng.randrange(h // 2)
            d.ellipse([x, y, x + 3, y + 3], fill=(255, 255, 230, 255))
        d.ellipse([w - 220, 60, w - 120, 160], fill=(245, 240, 210, 255))
    elif key in ("classroom", "bedroom", "restaurant"):
        img = _sky(w, h, (240, 225, 195), (215, 190, 160))
        d = ImageDraw.Draw(img)
        for i in range(3):
            x = 80 + i * (w // 3)
            d.rectangle([x, int(h * 0.15), x + w // 4, int(h * 0.5)], fill=(170, 210, 240, 255), outline=(90, 70, 50, 255), width=6)
    elif key in ("city", "future", "street"):
        img = _sky(w, h, (90, 150, 230), (200, 225, 250))
        d = ImageDraw.Draw(img)
        for _ in range(16):
            bw, bh = rng.randrange(60, 150), rng.randrange(h // 4, h // 2)
            x = rng.randrange(w)
            d.rectangle([x, h - bh, x + bw, h], fill=(120, 140, 175, 255))
    else:
        img = _sky(w, h, (80, 160, 240), (190, 230, 255))
        d = ImageDraw.Draw(img)
        for _ in range(8):
            x, y = rng.randrange(w), rng.randrange(40, h // 3)
            d.ellipse([x, y, x + 180, y + 46], fill=(255, 255, 255, 230))
    return img


def _draw_mid(key, w, h, rng):
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    ground_y = int(h * 0.72)
    if key in ("classroom", "bedroom", "restaurant"):
        d.rectangle([0, ground_y, w, h], fill=(170, 130, 90, 255))
        for i in range(4):
            x = 60 + i * (w // 4)
            d.rectangle([x, ground_y - 60, x + 150, ground_y], fill=(140, 100, 65, 255))
    elif key == "school":
        d.rectangle([w // 4, h // 4, 3 * w // 4, ground_y], fill=(245, 240, 225, 255), outline=(80, 70, 60, 255), width=5)
        d.polygon([(w // 4 - 30, h // 4), (3 * w // 4 + 30, h // 4), (w // 2, h // 8)], fill=(170, 80, 70, 255))
        for r in range(2):
            for c in range(5):
                x = w // 4 + 40 + c * (w // 10)
                y = h // 4 + int(h * 0.08) + r * int(h * 0.22)
                d.rectangle([x, y, x + 60, y + int(h * 0.16)], fill=(160, 205, 240, 255), outline=(80, 70, 60, 255), width=3)
        d.rectangle([0, ground_y, w, h], fill=(150, 190, 120, 255))
    elif key == "station":
        d.rectangle([0, ground_y, w, h], fill=(70, 70, 85, 255))
        d.rectangle([w // 5, h // 3, 4 * w // 5, ground_y], fill=(95, 85, 105, 255))
        d.rectangle([w // 5, h // 3, 4 * w // 5, h // 3 + 26], fill=(60, 55, 75, 255))
        for i in range(5):
            x = w // 5 + 50 + i * (w // 8)
            wy0 = h // 3 + int(h * 0.1)
            wy1 = max(wy0 + 20, ground_y - int(h * 0.08))
            d.rectangle([x, wy0, x + 60, wy1], fill=(250, 220, 150, 255))
    elif key in ("forest", "park", "mountain", "fantasy"):
        if key == "mountain":
            d.polygon([(0, ground_y), (w // 3, h // 6), (2 * w // 3, ground_y)], fill=(110, 130, 160, 255))
            d.polygon([(w // 3, ground_y), (2 * w // 3, h // 5), (w, ground_y)], fill=(95, 115, 145, 255))
        for _ in range(10):
            x = rng.randrange(w)
            th = rng.randrange(h // 4, h // 2)
            d.rectangle([x, ground_y - th // 2, x + 16, ground_y], fill=(95, 65, 40, 255))
            d.ellipse([x - 55, ground_y - th, x + 70, ground_y - th // 3], fill=(70, 150, 80, 255))
        d.rectangle([0, ground_y, w, h], fill=(120, 180, 105, 255))
    else:
        d.rectangle([0, ground_y, w, h], fill=(130, 130, 140, 255))
        for i in range(6):
            x = i * (w // 5)
            d.rectangle([x, ground_y + 30, x + 90, ground_y + 44], fill=(240, 240, 240, 255))
    return img


def _draw_near(key, w, h, rng):
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    ground_y = int(h * 0.72)
    d.rectangle([0, int(h * 0.9), w, h], fill=(60, 55, 60, 90))
    if key in ("forest", "park", "school"):
        for _ in range(14):
            x = rng.randrange(w)
            y = ground_y + rng.randrange(0, 40)
            d.ellipse([x, y, x + 46, y + 26], fill=(90, 170, 90, 200))
    if key == "station":
        for x in range(0, w, 90):
            d.rectangle([x, int(h * 0.86), x + 50, int(h * 0.86) + 10], fill=(40, 40, 45, 255))
    return img


def generate_background(scene: dict, out_dir: str | Path, width: int, height: int,
                        comfy_client=None, settings=None) -> dict:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    key = location_key(scene)
    cache_key = slugify(f"{key}-{scene.get('background','')[:40]}") or key
    layer_paths = {name: out_dir / f"{cache_key}_{name}.png" for name in ("far", "mid", "near")}
    if all(p.exists() for p in layer_paths.values()):
        return {"key": key, "layers": {k: str(v) for k, v in layer_paths.items()},
                "source": "cache", "reused": True}
    source = "procedural_cpu"
    if comfy_client is not None and comfy_client.is_available() and settings is not None:
        try:
            from image_generation.workflow_manager import build_txt2img_workflow
            from PIL import Image as PILImage
            import io
            seed = int(hashlib.sha256(cache_key.encode()).hexdigest()[:8], 16) % (2 ** 31)
            cpu_mode = getattr(settings, "comfyui_mode", "external") == "cpu_actions"
            gen_w = 768 if cpu_mode else min(width, 1344)
            gen_h = 432 if cpu_mode else min(height, 768)
            wf = build_txt2img_workflow(
                f"{settings.visual_style}, anime background art, {scene.get('background','')}, "
                "no characters, detailed environment",
                "people, characters, text, watermark", settings.image_model,
                seed, width=gen_w, height=gen_h,
                steps=getattr(settings, "comfyui_steps", 28))
            imgs = comfy_client.run_workflow(
                wf, timeout_seconds=getattr(settings, "comfyui_timeout_seconds", 3600))
            if imgs:
                far = PILImage.open(io.BytesIO(imgs[0])).convert("RGBA").resize((width, height))
                far.save(layer_paths["far"])
                source = "comfyui"
        except Exception:
            source = "procedural_cpu"
    rng = random.Random(hashlib.sha256(cache_key.encode()).hexdigest())
    if source != "comfyui":
        _draw_far(key, width, height, rng).save(layer_paths["far"])
    _draw_mid(key, width, height, rng).save(layer_paths["mid"])
    _draw_near(key, width, height, rng).save(layer_paths["near"])
    return {"key": key, "layers": {k: str(v) for k, v in layer_paths.items()},
            "source": source, "reused": False}
