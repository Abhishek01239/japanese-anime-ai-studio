"""Blender 2.5D anime scene builder (runs inside Blender's Python).

Usage: blender --background --python build_scene.py -- params.json
params.json: {width, height, fps, frames, output_dir, background_far,
              characters: [{name, sprite, x, action}], camera: {...}}
Builds textured planes for background and characters, keyframes walk/bob
motion and a camera dolly, then renders PNG frames.
"""
import json
import math
import os
import sys

import bpy


def clear_scene():
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def make_textured_plane(name, image_path, location, scale):
    bpy.ops.mesh.primitive_plane_add(size=2, location=location)
    obj = bpy.context.active_object
    obj.name = name
    obj.scale = scale
    obj.rotation_euler = (math.radians(90), 0, 0)
    mat = bpy.data.materials.new(name + "_mat")
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    tex = mat.node_tree.nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(image_path)
    mat.node_tree.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    mat.node_tree.links.new(tex.outputs["Alpha"], bsdf.inputs["Alpha"])
    try:
        mat.blend_method = "BLEND"
    except Exception:
        pass
    obj.data.materials.append(mat)
    return obj


def main():
    argv = sys.argv[sys.argv.index("--") + 1:]
    params = json.loads(open(argv[0]).read())
    clear_scene()
    scene = bpy.context.scene
    try:
        scene.render.engine = "BLENDER_EEVEE_NEXT"
    except Exception:
        try:
            scene.render.engine = "BLENDER_EEVEE"
        except Exception:
            scene.render.engine = "BLENDER_WORKBENCH"
    scene.render.resolution_x = params["width"]
    scene.render.resolution_y = params["height"]
    scene.render.fps = params["fps"]
    scene.frame_start = 1
    scene.frame_end = params["frames"]
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = os.path.join(params["output_dir"], "frame_")
    scene.render.film_transparent = False

    make_textured_plane("background", params["background_far"], (0, 6, 2.2), (7, 4, 1))
    for ch in params["characters"]:
        obj = make_textured_plane("char_" + ch["name"], ch["sprite"],
                                  (ch.get("x", 0), 0, 1.35), (1.1, 1.65, 1))
        action = ch.get("action", "idle")
        for f in range(1, params["frames"] + 1, 6):
            t = f / max(params["frames"], 1)
            bob = abs(math.sin(f / 3.0)) * 0.06 if action in ("walk", "run") else math.sin(f / 6.0) * 0.02
            x = ch.get("x", 0) + (t * 2.4 - 1.2 if action in ("walk", "run") else 0)
            obj.location = (x, 0, 1.35 + bob)
            obj.keyframe_insert(data_path="location", frame=f)
    bpy.ops.object.camera_add(location=(0, -7.5, 1.8))
    cam = bpy.context.active_object
    cam.rotation_euler = (math.radians(88), 0, 0)
    scene.camera = cam
    zoom = params.get("camera", {}).get("zoom", 0.5)
    for f in (1, params["frames"]):
        t = 0.0 if f == 1 else 1.0
        cam.location = (0, -7.5 + zoom * t, 1.8)
        cam.keyframe_insert(data_path="location", frame=f)
    bpy.ops.object.light_add(type="SUN", location=(3, -4, 8))
    bpy.ops.render.render(animation=True)


if __name__ == "__main__":
    main()
