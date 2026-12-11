"""Render close-up review images for the anime faces with various expressions."""
import os
import sys
import math

sys.path.append(os.path.join(os.path.dirname(__file__), "_build", "raw"))
os.chdir(os.path.dirname(__file__))

import bpy
from mathutils import Vector

OUT_DIR = os.path.join(os.path.dirname(__file__), "_build", "review")
os.makedirs(OUT_DIR, exist_ok=True)


def set_expression(obj, **weights):
    if not obj.data.shape_keys:
        return
    for kb in obj.data.shape_keys.key_blocks:
        kb.value = 0.0
    for name, value in weights.items():
        if name in obj.data.shape_keys.key_blocks:
            obj.data.shape_keys.key_blocks[name].value = value


def render_face(fid):
    face_obj = bpy.data.objects.get(f"face_{fid:02d}")
    if not face_obj:
        raise RuntimeError(f"face_{fid:02d} not found in scene")
    sc = bpy.context.scene
    cam = bpy.data.objects.new(f"cam_{fid}", bpy.data.cameras.new(f"cam_{fid}"))
    cam.location = Vector((0, -0.62, face_obj.location.z + 0.05))
    cam.rotation_euler = (math.radians(90), 0, 0)
    sc.collection.objects.link(cam)
    sc.camera = cam
    sc.render.resolution_x = sc.render.resolution_y = 1024
    sc.render.film_transparent = True
    sc.view_settings.view_transform = "AgX"
    sc.cycles.samples = 32
    sc.cycles.use_denoising = True
    sc.render.image_settings.file_format = "PNG"

    shots = {
        "normal": {},
        "blink": {"eyeClose_L": 1.0, "eyeClose_R": 1.0},
        "smile": {"eyeSmile_L": 1.0, "eyeSmile_R": 1.0, "mouthSmile": 1.0},
        "surprise": {"eyeWide_L": 1.0, "eyeWide_R": 1.0, "browUp": 1.0, "mouthO": 1.0},
    }
    for label, weights in shots.items():
        set_expression(face_obj, **weights)
        sc.render.filepath = os.path.join(OUT_DIR, f"face_{fid:02d}_{label}.png")
        bpy.ops.render.render(write_still=True)
        print(f"[render] {sc.render.filepath}")


if __name__ == "__main__":
    for fid in (1, 2):
        render_face(fid)
