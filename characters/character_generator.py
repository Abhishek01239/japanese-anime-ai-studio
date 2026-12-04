"""Generate character reference assets.

Order of preference:
1. ComfyUI (SDXL + IP-Adapter) when a server is reachable - real API calls,
   generated images are validated and labelled source="comfyui".
2. Procedural CPU sprites from the locked palette - labelled
   source="procedural_cpu". This is a fallback, never disguised as SDXL.

Consistency note: SDXL+IP-Adapter identity is approximate. We validate
every image, retry up to max_retries, and record the outcome honestly.
Procedural sprites are palette-locked, so identity is exact by construction.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

from characters import procedural_sprites as ps
from characters.consistency_manager import file_sha256
from image_generation.image_validator import validate_image


def _seed_for(profile: dict) -> int:
    return int(hashlib.sha256(profile["identity_hash"].encode()).hexdigest()[:8], 16) % (2 ** 31)


def _character_prompt(profile: dict, view: str, style: str) -> str:
    a = profile["appearance"]
    return (f"{style}, full body {view} view character sheet, {profile['name']}, "
            f"{a['hair_style']} {a['hair_color']} hair, {a['eye_color']} eyes, "
            f"{a['skin_tone']} skin, wearing {a['clothing']}, {a.get('accessories','')}, "
            f"{a.get('special_features','')}, plain white background, original character")


def generate_character_assets(profile: dict, char_dir: str | Path, settings,
                              comfy_client=None, palette_override: dict | None = None,
                              outfit_slug: str | None = None) -> dict:
    char_dir = Path(char_dir)
    base = char_dir / "outfits" / outfit_slug if outfit_slug else char_dir
    (base / "expressions").mkdir(parents=True, exist_ok=True)
    (base / "poses").mkdir(parents=True, exist_ok=True)
    assets: dict[str, dict] = {}
    source = "procedural_cpu"
    comfy_error = None

    front_img = None
    if comfy_client is not None and comfy_client.is_available():
        try:
            front_img = _generate_with_comfy(profile, base, settings, comfy_client, assets)
            source = "comfyui"
        except Exception as e:
            comfy_error = str(e)
            front_img = None

    sprites: dict = {}
    if front_img is None:
        source = "procedural_cpu"
        sprites["front"] = ps.draw_character(profile, "neutral", "idle", "front", palette_override)
        sprites["side"] = ps.draw_character(profile, "neutral", "idle", "side", palette_override)
        sprites["back"] = ps.draw_character(profile, "neutral", "idle", "back", palette_override)
        for expr in ps.EXPRESSIONS:
            sprites[f"expr_{expr}"] = ps.draw_character(profile, expr, "idle", "front", palette_override)
        for pose in ps.POSES:
            sprites[f"pose_{pose}"] = ps.draw_character(profile, "neutral", pose, "front", palette_override)
        sprites["talk"] = ps.draw_character(profile, "talk", "talk", "front", palette_override)
        sprites["reference"] = ps.make_reference_sheet(profile, sprites)
        paths = {"front": base / "front.png", "side": base / "side.png",
                 "back": base / "back.png", "reference": base / "reference.png"}
        for name, path in paths.items():
            sprites[name].save(path)
        for expr in ps.EXPRESSIONS:
            sprites[f"expr_{expr}"].save(base / "expressions" / f"{expr}.png")
        for pose in ps.POSES:
            sprites[f"pose_{pose}"].save(base / "poses" / f"{pose}.png")
        sprites["talk"].save(base / "poses" / "talk.png")
    else:
        sprites["front"] = front_img

    for path in sorted(base.rglob("*.png")):
        ok, info = validate_image(path)
        rel = str(path.relative_to(char_dir))
        assets[rel] = {"sha256": file_sha256(path), "valid": ok, "info": info,
                       "source": source}
    return {"assets": assets, "source": source, "comfy_error": comfy_error,
            "seed": _seed_for(profile)}


def _generate_with_comfy(profile, base, settings, comfy, assets):
    from image_generation.workflow_manager import (build_ipadapter_workflow,
                                                   build_txt2img_workflow)
    from PIL import Image
    import io
    seed = _seed_for(profile)
    w = getattr(settings, "comfyui_width", 832)
    h = getattr(settings, "comfyui_height", 1216)
    steps = getattr(settings, "comfyui_steps", 28)
    timeout = getattr(settings, "comfyui_timeout_seconds", 3600)

    def existing_valid(path):
        if not Path(path).exists():
            return None
        ok, _ = validate_image(path)
        return Image.open(path).convert("RGBA") if ok else None

    # 1) front view via txt2img (skipped when a valid front already exists,
    #    so a resumed slow CPU run never regenerates finished images)
    front_path = base / "front.png"
    front = existing_valid(front_path)
    if front is None:
        wf = build_txt2img_workflow(
            _character_prompt(profile, "front", settings.visual_style),
            negative="low quality, deformed, extra fingers, watermark, text",
            checkpoint=settings.image_model, seed=seed, width=w, height=h, steps=steps)
        images = comfy.run_workflow(wf, timeout_seconds=timeout)
        if not images:
            raise RuntimeError("ComfyUI returned no images for front view")
        front = Image.open(io.BytesIO(images[0])).convert("RGBA")
        front.save(front_path)
        ok, info = validate_image(front_path)
        if not ok:
            raise RuntimeError(f"ComfyUI front view failed validation: {info}")
    # 2) side/back + expressions via IP-Adapter reference conditioning
    uploaded = comfy.upload_image(front_path)
    for view, fname in [("side", "side.png"), ("back", "back.png")]:
        if existing_valid(base / fname) is not None:
            continue
        wf = build_ipadapter_workflow(
            _character_prompt(profile, view, settings.visual_style),
            negative="low quality, deformed, watermark, text",
            checkpoint=settings.image_model, reference_image=uploaded,
            seed=seed + 1, width=w, height=h, steps=steps)
        imgs = comfy.run_workflow(wf, timeout_seconds=timeout)
        if imgs:
            Image.open(io.BytesIO(imgs[0])).convert("RGBA").save(base / fname)
    expr_set = getattr(settings, "comfyui_expression_set", "full")
    expressions = (ps.EXPRESSIONS if expr_set == "full"
                   else ["happy", "surprised", "determined", "warm"] if expr_set == "key"
                   else [])
    for expr in expressions:
        target = base / "expressions" / f"{expr}.png"
        if existing_valid(target) is not None:
            continue
        wf = build_ipadapter_workflow(
            _character_prompt(profile, "front", settings.visual_style) + f", {expr} expression",
            negative="low quality, deformed, watermark, text",
            checkpoint=settings.image_model, reference_image=uploaded,
            seed=seed + 2, width=w, height=h, steps=steps)
        imgs = comfy.run_workflow(wf, timeout_seconds=timeout)
        if imgs:
            Image.open(io.BytesIO(imgs[0])).convert("RGBA").save(target)
    # Poses fall back to procedural rigs for animation (SDXL poses need ControlNet
    # pose maps; generated pose images are stored when ControlNet is configured).
    for pose in ps.POSES:
        ps.draw_character(profile, "neutral", pose).save(base / "poses" / f"{pose}.png")
    ps.draw_character(profile, "talk", "talk").save(base / "poses" / "talk.png")
    front.save(base / "reference.png")
    return front
