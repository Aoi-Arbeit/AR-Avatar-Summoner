"""Quick Cycles preview renders of combinations in a .blend (dev tool)."""
import math
import sys

import bpy
from mathutils import Vector


def setup(blend, show, out, views=("front", "q34"), res=640, cam_target=None, dist=None, samples=24):
    bpy.ops.wm.open_mainfile(filepath=blend)
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.samples = samples
    sc.cycles.use_denoising = True
    sc.render.resolution_x = res
    sc.render.resolution_y = int(res * 1.25)
    sc.view_settings.view_transform = "AgX"
    for o in bpy.data.objects:
        if o.type == "MESH":
            o.hide_render = o.name not in show
    w = bpy.data.worlds.new("w")
    w.use_nodes = True
    bg = w.node_tree.nodes["Background"]
    bg.inputs[0].default_value = (0.6, 0.62, 0.66, 1)
    bg.inputs[1].default_value = 0.35
    sc.world = w
    for n, loc, en, size in (("key", (-1.2, -2.0, 2.4), 160, 1.2), ("rim", (1.5, 1.5, 2.2), 140, 1.0), ("fill", (2, -1.5, 1.2), 40, 2)):
        L = bpy.data.lights.new(n, "AREA")
        L.energy = en
        L.size = size
        o = bpy.data.objects.new(n, L)
        sc.collection.objects.link(o)
        o.location = loc
        d = Vector((0, 0, 1.2)) - o.location
        o.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()
    cam = bpy.data.cameras.new("cam")
    cam.lens = 85
    co = bpy.data.objects.new("cam", cam)
    sc.collection.objects.link(co)
    sc.camera = co
    tgt = Vector(cam_target or (0, 0, 0.95))
    for v in views:
        dd = dist or 5.2
        if v == "top":
            co.location = tgt + Vector((0, -0.25 * dd, dd))
        else:
            ang = {"front": 0, "q34": 35, "side": 90, "back": 180, "q34b": 145}[v]
            co.location = tgt + Vector((math.sin(math.radians(ang)) * dd, -math.cos(math.radians(ang)) * dd, 0.05))
        co.rotation_euler = (tgt - co.location).to_track_quat("-Z", "Y").to_euler()
        sc.render.filepath = f"{out}_{v}.png"
        bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    a = sys.argv[1:]
    blend, out = a[0], a[1]
    show = a[2].split(",")
    views = a[3].split(",") if len(a) > 3 else ["front", "q34"]
    tgt = tuple(map(float, a[4].split(","))) if len(a) > 4 else None
    dist = float(a[5]) if len(a) > 5 else None
    setup(blend, show, out, views, cam_target=tgt, dist=dist)
