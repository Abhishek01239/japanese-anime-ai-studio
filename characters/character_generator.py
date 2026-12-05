"""Generate character assets for animation.

Order of preference:
1. ComfyUI (SDXL anime checkpoint) - the free GitHub Actions CPU route.
   One full-body image is made per character (or taken from a supplied
   reference), upscaled with an anime ESRGAN, and cut out from its
   background. Every expression, blink and mouth shape is then made by
   repainting only the face of that same image (masked img2img). The body
   is pixel-identical in every frame, so switching expressions never
   jitters and the character always stays on-model. Labelled
   source="comfyui".
2. A supplied reference image without ComfyUI - the drawing is cut out
   and used as-is (no expression variants). Labelled source="reference".
3. Procedural CPU sprites from the locked palette - labelled
   source="procedural_cpu". A fallback, never disguised as SDXL.

Reference images: put a full-body front view (or a whole character sheet;
the tallest figure is picked) at assets/characters/<slug>.png|.jpg|.webp
or assets/characters/<slug>/front.<ext>. It replaces the txt2img step.

Every ComfyUI result is saved under <character>/sdxl/ and reused on the
next run, so a slow CPU job interrupted by the runtime budget never
redoes finished images.
"""
from __future__ import annotations

import hashlib
import io
import json
import shutil
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from characters import procedural_sprites as ps
from characters.consistency_manager import file_sha256
from engine.task_manager import ResumeNeeded
from image_generation.image_validator import validate_image

PIPELINE_VERSION = "cutout-v5"
REFERENCE_EXTS = (".png", ".webp", ".jpg", ".jpeg")
MAX_SPRITE_HEIGHT = 2400

QUALITY_TAGS = "masterpiece, best quality, very aesthetic, absurdres"
NEGATIVE = ("nsfw, lowres, bad anatomy, bad hands, text, error, missing fingers, extra digit, "
            "fewer digits, cropped, worst quality, low quality, normal quality, jpeg artifacts, "
            "signature, watermark, username, blurry, artist name, 3d, realistic, "
            "symbol-shaped pupils")
FULL_BODY_NEGATIVE = NEGATIVE + ", multiple views, character sheet, out of frame, close-up"

# expression -> (prompt tags, face region repainted, denoise)
# Only the eyes and mouth are repainted, so the face shape and outline stay
# locked; the strength is high enough for SDXL to visibly change them.
EXPRESSION_EDITS = {
    "happy": ("smile, open mouth, happy", "features", 0.78),
    "surprised": ("surprised, wide-eyed, open mouth", "features", 0.78),
    "determined": ("serious, v-shaped eyebrows, closed mouth", "features", 0.78),
    "sad": ("sad, frown, teary eyes", "features", 0.78),
    "angry": ("angry, v-shaped eyebrows, clenched teeth", "features", 0.78),
    "curious": ("curious, raised eyebrows, parted lips", "features", 0.72),
    "warm": ("gentle smile, closed mouth", "features", 0.68),
}
KEY_EXPRESSIONS = ["happy", "surprised", "determined", "sad", "angry"]
# overlays animate on top of any expression: eyes for blinks, mouth for speech
OVERLAY_EDITS = {
    "eyes_closed": ("closed eyes, closed mouth", "eyes", 0.92),
    "mouth_open": ("open mouth, talking", "mouth", 0.85),
}
# extra negatives that push an edit away from the neutral face it starts from
EDIT_NEGATIVES = {"eyes_closed": "open eyes", "mouth_open": "closed mouth"}
# Guided edits start from rough shapes drawn onto the face (face_guides), so
# a lower strength keeps those shapes while redrawing them in style; the
# weighted tags keep the sampler from drifting back to the neutral face.
GUIDED_EDITS = {
    "happy": ("(smile:1.3), (open mouth:1.2), (closed eyes:1.2), happy, ^_^", 0.6),
    "surprised": ("(surprised:1.3), (wide-eyed:1.2), (open mouth:1.2), small pupils", 0.6),
    "determined": ("(serious:1.3), (v-shaped eyebrows:1.2), half-closed eyes, closed mouth",
                   0.58),
    "sad": ("(sad:1.3), (frown:1.2), downturned eyes, (tears:1.1)", 0.6),
    "angry": ("(angry:1.3), (v-shaped eyebrows:1.3), (open mouth:1.2), clenched teeth, glaring",
              0.6),
    "curious": ("(curious:1.2), raised eyebrows, parted lips", 0.55),
    "warm": ("(gentle smile:1.2), closed eyes, closed mouth", 0.55),
    "eyes_closed": ("(closed eyes:1.4), closed mouth, sleeping", 0.5),
    "mouth_open": ("(open mouth:1.4), talking", 0.55),
}
# a blink whose eye area is less skin than this is redone from the guide
BLINK_CLOSED_SCORE = 0.75
STILL_POSES = ["idle", "walk_a", "walk_b", "run", "point", "wave"]


def _seed_for(profile: dict) -> int:
    return int(hashlib.sha256(profile["identity_hash"].encode()).hexdigest()[:8], 16) % (2 ** 31)


def _subject_tag(profile: dict) -> str:
    g = (profile.get("gender_presentation") or "").lower()
    if any(w in g for w in ("female", "girl", "woman")):
        return "1girl"
    if any(w in g for w in ("male", "boy", "man")):
        return "1boy"
    return "1other"


def _appearance_tags(profile: dict) -> str:
    a = profile["appearance"]
    parts = [f"{a.get('hair_color', '')} hair", a.get("hair_style", ""),
             f"{a.get('eye_color', '')} eyes", f"{a.get('skin_tone', '')} skin",
             a.get("clothing", ""), a.get("accessories", ""), a.get("special_features", "")]
    return ", ".join(p.strip() for p in parts if p and p.strip() not in ("hair", "eyes", "skin"))


def _character_prompt(profile: dict, view: str, style: str) -> str:
    """Full-body prompt in the Danbooru-tag style anime SDXL checkpoints expect.

    The character's name is left out on purpose: names can pull the model
    toward existing copyrighted characters.
    """
    return (f"{_subject_tag(profile)}, solo, original character, full body, standing, "
            f"{view} view, looking at viewer, arms at sides, {_appearance_tags(profile)}, "
            f"white background, simple background, {style}, {QUALITY_TAGS}")


def _face_prompt(profile: dict, expression_tags: str, style: str) -> str:
    return (f"{_subject_tag(profile)}, solo, portrait, face focus, looking at viewer, "
            f"{_appearance_tags(profile)}, {expression_tags}, {style}, {QUALITY_TAGS}")


def find_reference_image(profile: dict, settings) -> Path | None:
    root = Path(getattr(settings, "character_reference_dir", "assets/characters"))
    slug = profile["slug"]
    for ext in REFERENCE_EXTS:
        for candidate in (root / f"{slug}{ext}", root / slug / f"front{ext}"):
            if candidate.exists():
                return candidate
    return None


def generate_character_assets(profile: dict, char_dir: str | Path, settings,
                              comfy_client=None, palette_override: dict | None = None,
                              outfit_slug: str | None = None, should_stop=None,
                              log=None) -> dict:
    char_dir = Path(char_dir)
    base = char_dir / "outfits" / outfit_slug if outfit_slug else char_dir
    (base / "expressions").mkdir(parents=True, exist_ok=True)
    (base / "poses").mkdir(parents=True, exist_ok=True)
    assets: dict[str, dict] = {}
    comfy_error = None
    reference = None if outfit_slug else find_reference_image(profile, settings)
    rig = None

    if comfy_client is not None and comfy_client.is_available():
        try:
            rig = _generate_with_comfy(profile, base, settings, comfy_client, reference,
                                       should_stop, log)
        except ResumeNeeded:
            raise
        except Exception as e:
            comfy_error = str(e)
            rig = None
    if rig is None and reference is not None:
        try:
            rig = _generate_from_reference(profile, base, settings, reference)
        except Exception as e:
            comfy_error = (comfy_error + "; " if comfy_error else "") + f"reference: {e}"
            rig = None

    if rig is not None:
        source = rig["source"]
    else:
        source = "procedural_cpu"
        _generate_procedural(profile, base, palette_override)

    for path in sorted(base.rglob("*.png")):
        if "sdxl" in path.relative_to(base).parts:
            continue  # working files, not animation assets
        ok, info = validate_image(path)
        rel = str(path.relative_to(char_dir))
        assets[rel] = {"sha256": file_sha256(path), "valid": ok, "info": info,
                       "source": source}
    return {"assets": assets, "source": source, "comfy_error": comfy_error,
            "seed": _seed_for(profile), "rig": rig, "pipeline": PIPELINE_VERSION}


# --------------------------------------------------------------------------
# procedural fallback

def _generate_procedural(profile, base, palette_override):
    sprites = {"front": ps.draw_character(profile, "neutral", "idle", "front", palette_override),
               "side": ps.draw_character(profile, "neutral", "idle", "side", palette_override),
               "back": ps.draw_character(profile, "neutral", "idle", "back", palette_override)}
    for expr in ps.EXPRESSIONS:
        sprites[f"expr_{expr}"] = ps.draw_character(profile, expr, "idle", "front", palette_override)
    for pose in ps.POSES:
        sprites[f"pose_{pose}"] = ps.draw_character(profile, "neutral", pose, "front", palette_override)
    sprites["talk"] = ps.draw_character(profile, "talk", "talk", "front", palette_override)
    sprites["reference"] = ps.make_reference_sheet(profile, sprites)
    for name in ("front", "side", "back", "reference"):
        sprites[name].save(base / f"{name}.png")
    for expr in ps.EXPRESSIONS:
        sprites[f"expr_{expr}"].save(base / "expressions" / f"{expr}.png")
    for pose in ps.POSES:
        sprites[f"pose_{pose}"].save(base / "poses" / f"{pose}.png")
    sprites["talk"].save(base / "poses" / "talk.png")
    rig_path = base / "rig.json"
    if rig_path.exists():
        rig_path.unlink()


# --------------------------------------------------------------------------
# shared image helpers

def _valid(path: Path) -> Image.Image | None:
    if not path.exists():
        return None
    ok, _ = validate_image(path)
    return Image.open(path).convert("RGBA") if ok else None


def _on_white(img: Image.Image) -> Image.Image:
    white = Image.new("RGBA", img.size, (255, 255, 255, 255))
    white.alpha_composite(img.convert("RGBA"))
    return white


def _cap_height(img: Image.Image, limit: int = MAX_SPRITE_HEIGHT) -> Image.Image:
    if img.height <= limit:
        return img
    return img.resize((round(img.width * limit / img.height), limit), Image.LANCZOS)


def _prepare_cutout(img: Image.Image, settings) -> tuple[Image.Image, str]:
    from image_generation.background_removal import largest_figure, remove_background
    cut, method = remove_background(img, getattr(settings, "rembg_model_dir", "models/rembg"),
                                    download=getattr(settings, "download_helper_models", True))
    return largest_figure(cut), method


def _write_still_body(base: Path, body: Image.Image):
    body.save(base / "front.png")
    body.save(base / "expressions" / "neutral.png")
    for pose in STILL_POSES:
        body.save(base / "poses" / f"{pose}.png")


def _reference_sheet(profile: dict, body: Image.Image, faces: dict[str, Image.Image]) -> Image.Image:
    sheet = Image.new("RGBA", (1600, 1000), (250, 248, 245, 255))
    d = ImageDraw.Draw(sheet)
    d.text((24, 16), f"{profile['name']} - character reference", fill=(30, 25, 35, 255))
    thumb = body.copy()
    thumb.thumbnail((520, 940), Image.LANCZOS)
    sheet.alpha_composite(thumb, (24, 44))
    x, y = 580, 44
    for name, face in faces.items():
        f = face.convert("RGBA").resize((220, 220), Image.LANCZOS)
        sheet.alpha_composite(f, (x, y))
        d.text((x + 4, y + 224), name, fill=(30, 25, 35, 255))
        x += 240
        if x > 1600 - 240:
            x, y = 580, y + 250
    return sheet


# --------------------------------------------------------------------------
# reference image without ComfyUI

def _generate_from_reference(profile, base, settings, reference: Path) -> dict:
    body, method = _prepare_cutout(Image.open(reference), settings)
    body = _cap_height(body)
    _write_still_body(base, body)
    _reference_sheet(profile, body, {}).save(base / "reference.png")
    rig = {"kind": "cutout", "source": "reference", "pipeline": PIPELINE_VERSION,
           "walk_cycle": False, "overlays": {}, "cutout_method": method,
           "front_source": str(reference)}
    (base / "rig.json").write_text(json.dumps(rig, indent=2), encoding="utf-8")
    return rig


# --------------------------------------------------------------------------
# ComfyUI pipeline

class _Comfy:
    """Runs one ComfyUI job at a time, checking the runtime budget first."""

    def __init__(self, client, settings, should_stop, log):
        self.client = client
        self.timeout = getattr(settings, "comfyui_timeout_seconds", 3600)
        self.should_stop = should_stop
        self.log = log or (lambda msg: None)

    def image(self, workflow: dict, label: str) -> Image.Image:
        if self.should_stop is not None and self.should_stop():
            raise ResumeNeeded(f"runtime budget reached before ComfyUI job '{label}'")
        self.log(f"ComfyUI: {label}")
        images = self.client.run_workflow(workflow, timeout_seconds=self.timeout)
        if not images:
            raise RuntimeError(f"ComfyUI returned no image for {label}")
        return Image.open(io.BytesIO(images[0])).convert("RGBA")


def _generate_with_comfy(profile, base, settings, client, reference, should_stop, log) -> dict:
    from image_generation.face_guides import eyes_closed_score, paint_guide
    from image_generation.face_regions import (detect_face, face_crop_box, face_geometry,
                                               feature_masks, region_mask)
    from image_generation.workflow_manager import (build_face_edit_workflow,
                                                   build_txt2img_workflow,
                                                   build_upscale_workflow)
    comfy = _Comfy(client, settings, should_stop, log)
    work = base / "sdxl"
    work.mkdir(parents=True, exist_ok=True)
    seed = _seed_for(profile)
    style = settings.visual_style
    steps = getattr(settings, "comfyui_steps", 28)
    ckpt = settings.image_model

    # 1) one full-body front image: supplied reference, legacy SDXL front, or txt2img
    raw_path = work / "raw_front.png"
    front_source = "cache"
    if _valid(raw_path) is None:
        legacy = base / "front.png"
        if reference is not None:
            body, _ = _prepare_cutout(Image.open(reference), settings)
            _on_white(body).save(raw_path)
            front_source = str(reference)
        elif (legacy.exists() and not (base / "rig.json").exists()
              and _valid(legacy) is not None and _is_sdxl_front(base)):
            shutil.copy2(legacy, raw_path)  # reuse an earlier CPU-hours SDXL render
            front_source = "legacy_sdxl"
        else:
            wf = build_txt2img_workflow(
                _character_prompt(profile, "front", style), FULL_BODY_NEGATIVE, ckpt, seed,
                width=getattr(settings, "comfyui_width", 832),
                height=getattr(settings, "comfyui_height", 1216), steps=steps)
            comfy.image(wf, f"{profile['name']} full body").save(raw_path)
            front_source = "txt2img"
        ok, info = validate_image(raw_path)
        if not ok:
            raw_path.unlink()
            raise RuntimeError(f"front image failed validation: {info}")

    # 2) anime ESRGAN upscale (sharper lines for close-ups); optional
    up_path = work / "upscaled.png"
    if _valid(up_path) is None:
        upscaled = None
        if getattr(settings, "comfyui_upscale", True):
            try:
                name = client.upload_image(raw_path)
                upscaled = comfy.image(build_upscale_workflow(
                    name, getattr(settings, "comfyui_upscale_model",
                                  "RealESRGAN_x4plus_anime_6B.pth")), "anime upscale")
            except ResumeNeeded:
                raise
            except Exception as e:
                comfy.log(f"upscale skipped ({str(e)[:120]})")
        (upscaled or Image.open(raw_path).convert("RGBA")).save(up_path)

    # 3) cut out from the background; the white version feeds face edits
    cut_path = work / "cutout.png"
    rig_meta_path = work / "cutout.json"
    if _valid(cut_path) is None or not rig_meta_path.exists():
        body, method = _prepare_cutout(Image.open(up_path), settings)
        _cap_height(body).save(cut_path)
        rig_meta_path.write_text(json.dumps({"cutout_method": method}), encoding="utf-8")
    cutout = Image.open(cut_path).convert("RGBA")
    cutout_method = json.loads(rig_meta_path.read_text(encoding="utf-8"))["cutout_method"]
    white = _on_white(cutout)
    alpha = cutout.getchannel("A")

    # 4) face region and its square crop (the face is repainted at face_size)
    face, face_method = detect_face(cutout, getattr(settings, "face_model_dir",
                                                    "models/face_detect"),
                                    download=getattr(settings, "download_helper_models", True))
    crop = face_crop_box(face, cutout.size)
    side = crop[2] - crop[0]
    size = getattr(settings, "comfyui_face_size", 640)
    face_steps = getattr(settings, "comfyui_face_steps", 12)
    offset = (crop[0], crop[1])

    # eye/mouth masks measured from the face (skin outline, lash line, chin);
    # fixed fractions of the detector box when the face cannot be measured
    geom = face_geometry(cutout, face)
    measured = feature_masks(cutout, face, geom=geom)
    guided = geom is not None and bool(geom["eyes"]) and getattr(
        settings, "comfyui_expression_guides", True)
    comfy.log(f"face masks: {'measured' if measured else 'box fractions'}"
              f"{', guided edits' if guided else ''}")

    def crop_mask(region: str) -> Image.Image:
        if measured is not None and region in measured:
            return measured[region].crop(crop)
        return region_mask((side, side), face, region, offset=offset)

    def run_face_edit(target: Path, source: Image.Image, tags: str, region: str,
                      denoise: float, label: str, negative: str = NEGATIVE) -> Image.Image:
        found = _valid(target)
        if found is not None:
            return found
        src_path = work / f"_upload_{target.stem}.png"
        mask_path = work / f"_upload_{target.stem}_mask.png"
        source.convert("RGB").resize((size, size), Image.LANCZOS).save(src_path)
        mask = refine_mask if region == "refine" else crop_mask(region)
        mask.resize((size, size), Image.LANCZOS).convert("RGB").save(mask_path)
        wf = build_face_edit_workflow(
            _face_prompt(profile, tags, style), negative, ckpt,
            client.upload_image(src_path), client.upload_image(mask_path),
            seed, denoise=denoise, steps=face_steps)
        out = comfy.image(wf, f"{profile['name']} {label}")
        out.save(target)
        src_path.unlink(missing_ok=True)
        mask_path.unlink(missing_ok=True)
        return out.convert("RGBA")

    # refinement repaints the face and inner hair, not the outer silhouette
    refine_mask = Image.new("L", (side, side), 0)
    inset = side * 0.12
    ImageDraw.Draw(refine_mask).ellipse([inset, inset, side - inset, side - inset], fill=255)
    refine_mask = refine_mask.filter(ImageFilter.GaussianBlur(side * 0.05))

    face_src = white.crop(crop)
    neutral_face = run_face_edit(work / "face_neutral.png", face_src,
                                 "closed mouth, calm", "refine", 0.35, "face detail")
    neutral_white = _paste(white, neutral_face, crop, refine_mask)
    neutral_body = _with_alpha(neutral_white, alpha)
    neutral_crop = neutral_white.crop(crop)
    if guided:  # measure the refined face the guides are drawn on
        geom = face_geometry(neutral_body, face) or geom

    expr_set = getattr(settings, "comfyui_expression_set", "key")
    expressions = (list(EXPRESSION_EDITS) if expr_set == "full"
                   else KEY_EXPRESSIONS if expr_set == "key" else [])
    faces = {"neutral": neutral_face}
    guides = {}

    def edit(name: str, tags: str, region: str, denoise: float, label: str,
             negative: str = NEGATIVE) -> Image.Image:
        if not guided:
            return run_face_edit(work / f"face_{name}.png", neutral_crop, tags, region,
                                 denoise, label, negative)
        # start from the rough shapes drawn onto the face (see face_guides)
        guides[name] = paint_guide(neutral_white, geom, name).crop(crop)
        g_tags, g_denoise = GUIDED_EDITS[name]
        return run_face_edit(work / f"face_{name}_guided.png", guides[name], g_tags, region,
                             g_denoise, label, negative)

    for expr in expressions:
        tags, region, denoise = EXPRESSION_EDITS[expr]
        faces[expr] = edit(expr, tags, region, denoise, f"{expr} expression")
    overlays = {}
    for name, (tags, region, denoise) in OVERLAY_EDITS.items():
        faces[name] = edit(name, tags, region, denoise, name.replace("_", " "),
                           negative=f"{EDIT_NEGATIVES[name]}, {NEGATIVE}")
    if guided:
        # a blink must read as fully shut: if the sampler reopened the eyes,
        # use the drawn closed lids instead
        test = _paste(neutral_white, faces["eyes_closed"], crop, crop_mask("eyes"))
        score = eyes_closed_score(_with_alpha(test, alpha), geom)
        if score < BLINK_CLOSED_SCORE:
            comfy.log(f"blink came out open (score {score:.2f}); using the drawn lids")
            faces["eyes_closed"] = guides["eyes_closed"].convert("RGBA")

    # 5) assemble animation assets (cheap; rebuilt every run from cached crops)
    _write_still_body(base, neutral_body)
    for expr in expressions:
        tags, region, _ = EXPRESSION_EDITS[expr]
        img = _with_alpha(_paste(neutral_white, faces[expr], crop, crop_mask(region)), alpha)
        img.save(base / "expressions" / f"{expr}.png")
    (base / "overlays").mkdir(exist_ok=True)
    for name, (_, region, _) in OVERLAY_EDITS.items():
        layer = Image.new("RGBA", neutral_body.size, (0, 0, 0, 0))
        patch = faces[name].convert("RGBA").resize((side, side), Image.LANCZOS)
        m = Image.fromarray(_min_alpha(crop_mask(region), alpha.crop(crop)))
        patch.putalpha(m)
        layer.paste(patch, crop[:2])
        layer.save(base / "overlays" / f"{name}.png")
        overlays[name] = f"overlays/{name}.png"
    blink = neutral_body.copy()
    blink.alpha_composite(Image.open(base / "overlays" / "eyes_closed.png").convert("RGBA"))
    blink.save(base / "expressions" / "blink.png")
    talk = neutral_body.copy()
    talk.alpha_composite(Image.open(base / "overlays" / "mouth_open.png").convert("RGBA"))
    talk.save(base / "expressions" / "talk.png")
    talk.save(base / "poses" / "talk.png")
    if getattr(settings, "comfyui_turnaround", False):
        _turnaround(profile, base, settings, client, comfy, seed)
    _reference_sheet(profile, neutral_body, faces).save(base / "reference.png")

    rig = {"kind": "cutout", "source": "comfyui", "pipeline": PIPELINE_VERSION,
           "walk_cycle": False, "overlays": overlays, "face_box": list(face),
           "face_method": face_method, "cutout_method": cutout_method,
           "expressions": ["neutral"] + expressions, "front_source": front_source}
    (base / "rig.json").write_text(json.dumps(rig, indent=2), encoding="utf-8")
    return rig


def _is_sdxl_front(base: Path) -> bool:
    """A pre-cutout SDXL front from the old pipeline (opaque, not procedural size)."""
    with Image.open(base / "front.png") as img:
        return img.size != (ps.W, ps.H)


def _paste(base: Image.Image, patch: Image.Image, box, mask: Image.Image) -> Image.Image:
    out = base.copy()
    w, h = box[2] - box[0], box[3] - box[1]
    out.paste(patch.convert("RGBA").resize((w, h), Image.LANCZOS), box[:2],
              mask.resize((w, h), Image.LANCZOS))
    return out


def _min_alpha(a: Image.Image, b: Image.Image):
    import numpy as np
    return np.minimum(np.asarray(a.convert("L")), np.asarray(b.convert("L")))


def _with_alpha(img: Image.Image, alpha: Image.Image) -> Image.Image:
    out = img.convert("RGBA")
    out.putalpha(alpha)
    return out


def _turnaround(profile, base, settings, client, comfy, seed):
    """Optional side/back views via IP-Adapter (needs the IP-Adapter models)."""
    from image_generation.workflow_manager import build_ipadapter_workflow
    uploaded = client.upload_image(base / "sdxl" / "raw_front.png")
    for view in ("side", "back"):
        target = base / "sdxl" / f"raw_{view}.png"
        if _valid(target) is None:
            try:
                wf = build_ipadapter_workflow(
                    _character_prompt(profile, view, settings.visual_style), FULL_BODY_NEGATIVE,
                    settings.image_model, uploaded, seed + 1,
                    width=getattr(settings, "comfyui_width", 832),
                    height=getattr(settings, "comfyui_height", 1216),
                    steps=getattr(settings, "comfyui_steps", 28))
                comfy.image(wf, f"{profile['name']} {view} view").save(target)
            except ResumeNeeded:
                raise
            except Exception as e:
                comfy.log(f"{view} view skipped ({str(e)[:120]})")
                continue
        cut, _ = _prepare_cutout(Image.open(target), settings)
        _cap_height(cut).save(base / f"{view}.png")
