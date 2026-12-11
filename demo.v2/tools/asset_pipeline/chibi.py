"""Chibi ("ちびキャラ") style: ~2 heads tall (mini character), big round head, short chubby limbs, anime eyes,
clumpy hair.

How it is built (see build_chibi.py):
  1. The clothed body is built with the normal pipeline at adult scale (build_body), then
     re-proportioned with per-bone transforms (scale about each joint — along the bone by `s`,
     across it by `s × girth` — blended by the skin weights). Every bone keeps its
     direction and roll, so the shared animations still fit.
  2. Head, face plates and hair are built in the chibi space (designed at HEAD_H) and bound 100 % to
     Head, then scaled by HEAD_SCALE about the chin.
Coordinates: Blender metres, Z up, character faces -Y.
"""
from __future__ import annotations

import math

import numpy as np

# ------------------------------------------------------------------ proportions
# Design spec (2頭身ミニキャラ デザイン仕様書), in head heights H (chin → crown):
#   whole ≈ 2.0 (here ≈ 2.06), head 1 : 1.05–1.1 (wider than tall), neck 0–0.05 (hardly any),
#   torso shoulder → crotch 0.55–0.6, legs crotch → floor 0.4–0.45 (short, thick),
#   arm shoulder → finger tips 0.45–0.5 (tips at the hips), shoulder width 50–60 % of the head width.
# Lengths are scale factors of the adult base body; thickness across a bone = length scale × GIRTH,
# so short limbs get a large GIRTH to stay chubby rather than stick-like.
TORSO = 0.46      # hips / spine / shoulders → torso ≈ 0.55 H
NECK = 0.10       # neck + head bones (spec: almost no neck)
ARM = 0.30        # upper arm → fingers → ≈ 0.47 H, finger tips at the hips
LEG = 0.172       # thigh → ankle → legs ≈ 0.41 H
FOOT = 0.30       # foot / toes along the bone (feet stay long enough to stand on)
GIRTH = {"torso": 1.03, "neck": 1.0, "arm": 2.0, "leg": 3.1, "foot": 1.5}   # arms / legs ≈ 1.35 × the first spec build
GIRTH_BONE = {"Hips": 1.35}   # wider pelvis: legs stand further apart, torso widens towards the hem (onigiri)
SHORTS_HEM = 0.16        # shorts end above the knee (adult scale): short legs
SKIRT_HEM = 0.22        # skirt / one-piece hem above the knee at adult scale (base default 0.07 / 0.04):
SKIRT_HEM_DRESS = 0.23  # with the short chibi legs this ends around the knee
HEAD_H = 0.33     # chin → crown (m) the head is designed at
HEAD_SCALE = 1.1  # final head size = HEAD_H × HEAD_SCALE
HEAD_W = 0.353    # cheek width (m): head ≈ 1 : 1.07 (wider than tall)
HEAD_D = 0.31     # depth (m): close to the width so the head reads round at 3/4 view too

SKIN = (1.0, 0.80, 0.70)


def bone_group(name: str) -> str:
    n = name.replace("mixamorig:", "")
    if any(k in n for k in ("Foot", "Toe")):
        return "foot"
    if any(k in n for k in ("UpLeg", "Leg")):
        return "leg"
    if n in ("Neck", "Head", "HeadTop_End"):
        return "neck"
    if n.startswith(("LeftArm", "RightArm", "LeftForeArm", "RightForeArm", "LeftHand", "RightHand")):
        return "arm"
    return "torso"


def bone_scale(name: str) -> float:
    return {"leg": LEG, "arm": ARM, "torso": TORSO, "neck": NECK, "foot": FOOT}[bone_group(name)]


def xf(t: dict, x: np.ndarray) -> np.ndarray:
    """Per-bone transform: scale about the joint, `s` along the bone axis and `s*g` across it."""
    d = np.atleast_2d(x) - t["h"]
    along = (d @ t["u"])[:, None] * t["u"]
    return t["nh"] + t["s"] * (along + t["g"] * (d - along))


def proportion_bones(bones: dict):
    """Return (new_bones, transforms) where transforms[name] = dict(h, nh, s, u, g) (see xf)."""
    order, seen = [], set()

    def visit(n):
        if n in seen:
            return
        p = bones[n]["parent"]
        if p:
            visit(p)
        seen.add(n)
        order.append(n)
    for n in bones:
        visit(n)
    T = {}
    for n in order:
        b = bones[n]
        s = bone_scale(n)
        h = np.asarray(b["head"], float)
        u = np.asarray(b["tail"], float) - h
        u = u / (np.linalg.norm(u) + 1e-12)
        p = b["parent"]
        if p is None:
            nh = h * np.array([1.0, TORSO, 1.0])     # x=0, z solved later (feet on the ground)
        else:
            nh = xf(T[p], h)[0]
        T[n] = dict(h=h, nh=nh, s=s, u=u, g=GIRTH_BONE.get(n.replace("mixamorig:", ""), GIRTH[bone_group(n)]))
    new = {}
    for n, b in bones.items():
        t = T[n]
        new[n] = dict(b, head=t["nh"], tail=t["nh"] + t["s"] * (np.asarray(b["tail"], float) - t["h"]))
    return new, T


def apply_proportions(obj, T: dict):
    """Linear-blend the per-bone similarity transforms into the mesh (uses the object's vertex groups)."""
    me = obj.data
    nv = len(me.vertices)
    co = np.empty(nv * 3)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    out = np.zeros_like(co)
    wsum = np.zeros(nv)
    gname = {g.index: g.name for g in obj.vertex_groups}
    for v in me.vertices:
        for g in v.groups:
            n = gname[g.group]
            if n not in T or g.weight <= 0:
                continue
            out[v.index] += g.weight * xf(T[n], co[v.index])[0]
            wsum[v.index] += g.weight
    miss = wsum < 1e-6
    out[~miss] /= wsum[~miss, None]
    out[miss] = co[miss] * TORSO
    me.vertices.foreach_set("co", out.ravel())
    me.update()
    return out


def shift_all(bones: dict, objs, dz: float):
    for b in bones.values():
        b["head"] = b["head"] + np.array([0, 0, dz])
        b["tail"] = b["tail"] + np.array([0, 0, dz])
    for o in objs:
        co = np.empty(len(o.data.vertices) * 3)
        o.data.vertices.foreach_get("co", co)
        co = co.reshape(-1, 3)
        co[:, 2] += dz
        o.data.vertices.foreach_set("co", co.ravel())
        o.data.update()


def trim_collar_skin(obj, neck_center, z_lo, z_hi, r_keep, r_max=0.09):
    """Delete skin faces that poke out through the blouse collar beside the neck (they show as flaps
    under the big chibi head). Keeps the neck itself (within r_keep of the neck axis)."""
    import bmesh
    me = obj.data
    skin = {i for i, m in enumerate(me.materials) if m and m.name.startswith("MAT_Skin")}
    bm = bmesh.new()
    bm.from_mesh(me)
    kill = []
    for f in bm.faces:
        if f.material_index not in skin:
            continue
        c = f.calc_center_median()
        r = math.hypot(c.x - neck_center[0], c.y - neck_center[1])
        if z_lo < c.z < z_hi and r_keep <= r < r_max:
            kill.append(f)
    bmesh.ops.delete(bm, geom=kill, context="FACES")
    bm.to_mesh(me)
    bm.free()
    me.update()
    print(f"[chibi] collar: removed {len(kill)} skin faces")


def scale_about(obj, anchor, k: float):
    """Uniformly scale a mesh (and all its shape keys) about `anchor`."""
    def tr(data):
        co = np.empty(len(data) * 3)
        data.foreach_get("co", co)
        co = (co.reshape(-1, 3) - anchor) * k + anchor
        data.foreach_set("co", co.ravel())
    tr(obj.data.vertices)
    if obj.data.shape_keys:
        for kb in obj.data.shape_keys.key_blocks:
            tr(kb.data)
    obj.data.update()
