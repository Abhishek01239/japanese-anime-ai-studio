"""Build ComfyUI API-format workflows: SDXL txt2img, IP-Adapter, ControlNet.

These are real ComfyUI node graphs. They require the named custom nodes /
models to be installed in the ComfyUI server (see model_manager).
"""
from __future__ import annotations


def _base_nodes(checkpoint, positive, negative, seed, width, height, steps=28, cfg=7.0):
    return {
        "4": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": checkpoint}},
        "6": {"class_type": "CLIPTextEncode", "inputs": {"text": positive, "clip": ["4", 1]}},
        "7": {"class_type": "CLIPTextEncode", "inputs": {"text": negative, "clip": ["4", 1]}},
        "5": {"class_type": "EmptyLatentImage",
              "inputs": {"width": width, "height": height, "batch_size": 1}},
        "3": {"class_type": "KSampler",
              "inputs": {"seed": seed, "steps": steps, "cfg": cfg,
                         "sampler_name": "dpmpp_2m", "scheduler": "karras",
                         "denoise": 1.0, "model": ["4", 0],
                         "positive": ["6", 0], "negative": ["7", 0], "latent_image": ["5", 0]}},
        "8": {"class_type": "VAEDecode", "inputs": {"samples": ["3", 0], "vae": ["4", 2]}},
        "9": {"class_type": "SaveImage",
              "inputs": {"filename_prefix": "anime_studio", "images": ["8", 0]}},
    }


def build_txt2img_workflow(positive, negative, checkpoint, seed, width=832, height=1216,
                           steps=28, cfg=7.0):
    return _base_nodes(checkpoint, positive, negative, seed, width, height, steps=steps, cfg=cfg)


def build_ipadapter_workflow(positive, negative, checkpoint, reference_image,
                             seed, width=832, height=1216, weight=0.85, steps=28, cfg=7.0):
    wf = _base_nodes(checkpoint, positive, negative, seed, width, height, steps=steps, cfg=cfg)
    wf["10"] = {"class_type": "LoadImage", "inputs": {"image": reference_image}}
    wf["11"] = {"class_type": "IPAdapterModelLoader",
                "inputs": {"ipadapter_file": "ip-adapter-plus_sdxl_vit-h.safetensors"}}
    wf["12"] = {"class_type": "CLIPVisionLoader",
                "inputs": {"clip_name": "CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors"}}
    wf["13"] = {"class_type": "IPAdapterAdvanced",
                "inputs": {"model": ["4", 0], "ipadapter": ["11", 0],
                           "image": ["10", 0], "weight": weight,
                           "weight_type": "linear", "combine_embeds": "concat",
                           "start_at": 0.0, "end_at": 1.0, "embeds_scaling": "V only",
                           "clip_vision": ["12", 0]}}
    wf["3"]["inputs"]["model"] = ["13", 0]
    return wf


def build_controlnet_pose_workflow(positive, negative, checkpoint, pose_image,
                                   seed, width=832, height=1216, strength=0.8):
    wf = _base_nodes(checkpoint, positive, negative, seed, width, height)
    wf["10"] = {"class_type": "LoadImage", "inputs": {"image": pose_image}}
    wf["11"] = {"class_type": "ControlNetLoader",
                "inputs": {"control_net_name": "controlnet-openpose-sdxl-1.0.safetensors"}}
    wf["12"] = {"class_type": "ControlNetApplyAdvanced",
                "inputs": {"positive": ["6", 0], "negative": ["7", 0],
                           "control_net": ["11", 0], "image": ["10", 0],
                           "strength": strength, "start_percent": 0.0, "end_percent": 1.0}}
    wf["3"]["inputs"]["positive"] = ["12", 0]
    wf["3"]["inputs"]["negative"] = ["12", 1]
    return wf


def validate_workflow(wf: dict) -> tuple[bool, list[str]]:
    errors = []
    if not isinstance(wf, dict) or not wf:
        return False, ["workflow is empty"]
    for node_id, node in wf.items():
        if "class_type" not in node:
            errors.append(f"node {node_id} missing class_type")
        if "inputs" not in node:
            errors.append(f"node {node_id} missing inputs")
        for key, val in (node.get("inputs") or {}).items():
            if isinstance(val, list) and len(val) == 2 and isinstance(val[1], int):
                if str(val[0]) not in wf:
                    errors.append(f"node {node_id} input {key} links to missing node {val[0]}")
    types = {n.get("class_type") for n in wf.values()}
    for required in ["KSampler", "SaveImage", "CheckpointLoaderSimple"]:
        if required not in types:
            errors.append(f"workflow missing {required}")
    return (not errors), errors
