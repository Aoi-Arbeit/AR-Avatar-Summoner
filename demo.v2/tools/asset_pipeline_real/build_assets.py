"""Build all .glb assets for AR Avatar Summoner (demo).

Run:  MPFB_DATA=<path to mpfb2/src/mpfb/data> python3 build_assets.py --out <dir> [--preview]
Requires Blender as a Python module (pip install bpy).
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(__file__))
import mhcore as mc  # noqa: E402

# later outfits / accessories are shared with the chibi pipeline (pure-Python modules only)
sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "asset_pipeline"))
import outfits  # noqa: E402
import outfit_details  # noqa: E402  (uses the bl of this pipeline: this folder is first on sys.path)
import textures as T  # noqa: E402

import bpy  # noqa: E402
import bl  # noqa: E402
from mathutils import Vector  # noqa: E402
from mathutils.bvhtree import BVHTree  # noqa: E402

RNG = np.random.default_rng(7)

# ============================================================== configuration
MACRO = {
    "macrodetails/asian-female-young": 0.6,
    "macrodetails/caucasian-female-young": 0.35,
    "macrodetails/african-female-young": 0.05,
    "macrodetails/height/female-young-averagemuscle-averageweight-maxheight": 0.08,
    "macrodetails/proportions/female-young-averagemuscle-averageweight-idealproportions": 0.6,
    "breast/female-young-averagemuscle-averageweight-averagecup-maxfirmness": 0.35,
    "torso/torso-scale-depth-decr": 0.15,
    "hip/hip-scale-horiz-decr": 0.05,
    "stomach/stomach-pregnant-decr": 0.25,
    "neck/neck-scale-horiz-decr": 0.25,
    "neck/neck-scale-depth-decr": 0.2,
}

# Face variants only use facial-feature targets so the skull / scalp stays identical
FACES = {
    1: dict(label="ナチュラル", targets={
        "eyes/l-eye-scale-incr": 0.18, "eyes/r-eye-scale-incr": 0.18,
        "eyes/l-eye-height2-incr": 0.25, "eyes/r-eye-height2-incr": 0.25,
        "nose/nose-scale-horiz-decr": 0.25, "nose/nose-width1-decr": 0.2,
        "nose/nose-point-width-decr": 0.3,
        "mouth/mouth-scale-horiz-decr": 0.15, "mouth/mouth-upperlip-volume-incr": 0.2,
        "mouth/mouth-lowerlip-volume-incr": 0.25,
        "chin/chin-width-decr": 0.3, "chin/chin-prominent-incr": 0.1,
        "cheek/l-cheek-volume-incr": 0.15, "cheek/r-cheek-volume-incr": 0.15,
        "cheek/l-cheek-bones-decr": 0.2, "cheek/r-cheek-bones-decr": 0.2,
    }),
    2: dict(label="クール", targets={
        "eyes/l-eye-corner1-up": 0.35, "eyes/r-eye-corner1-up": 0.35,
        "eyes/l-eye-height2-decr": 0.15, "eyes/r-eye-height2-decr": 0.15,
        "eyes/l-eye-eyefold-angle-up": 0.3, "eyes/r-eye-eyefold-angle-up": 0.3,
        "nose/nose-scale-vert-incr": 0.25, "nose/nose-point-width-decr": 0.4,
        "nose/nose-nostrils-width-decr": 0.3, "nose/nose-hump-incr": 0.15,
        "mouth/mouth-scale-horiz-incr": 0.1, "mouth/mouth-upperlip-height-decr": 0.15,
        "chin/chin-prominent-incr": 0.35, "chin/chin-width-decr": 0.1,
        "cheek/l-cheek-bones-incr": 0.35, "cheek/r-cheek-bones-incr": 0.35,
        "cheek/l-cheek-inner-decr": 0.25, "cheek/r-cheek-inner-decr": 0.25,
        "eyebrows/eyebrows-angle-up": 0.3,
    }),
}

# "B" realism pass: shared facial structure added to every face variant — a fuller brow ridge (eyes
# look deeper-set), a lid crease, a defined cupid's bow / philtrum and
# a hint of nasolabial folds (the original faces were smooth and doll-like).
REAL_STRUCTURE = {
    # (pushing the eyes in opened a dark gap under the lower lid → depth comes from the brow ridge instead)
    "eyes/l-eye-eyefold-concave": 0.25, "eyes/r-eye-eyefold-concave": 0.25,
    "eyebrows/eyebrows-trans-forward": 0.40,
    "mouth/mouth-cupidsbow-incr": 0.40, "mouth/mouth-philtrum-volume-incr": 0.35,
    "mouth/mouth-laugh-lines-in": 0.20,
    "nose/nose-flaring-incr": 0.10,
}
for _f in FACES.values():
    for _k, _v in REAL_STRUCTURE.items():
        _f["targets"][_k] = _f["targets"].get(_k, 0.0) + _v

DEFAULT_SKIN = (0.74, 0.55, 0.47)    # baseColorFactor of MAT_Skin (part's own colour)


# ============================================================== geometry utils
def vertex_normals(V, faces):
    n = np.zeros_like(V)
    for f in faces:
        p = V[list(f)]
        c = np.zeros(3)
        for i in range(1, len(f) - 1):
            c += np.cross(p[i] - p[0], p[i + 1] - p[0])
        for i in f:
            n[i] += c
    return n / (np.linalg.norm(n, axis=1, keepdims=True) + 1e-12)


def smoothstep(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def adjacency(nv, faces):
    nb = [set() for _ in range(nv)]
    for f in faces:
        for i in range(len(f)):
            a, b = f[i], f[(i + 1) % len(f)]
            nb[a].add(b)
            nb[b].add(a)
    return [np.array(sorted(s)) for s in nb]


def laplacian_smooth(V, nb, idx, iters, lam=0.5, pinned=None, taubin=False):
    V = V.copy()
    idx = np.array(idx)
    pinned = set() if pinned is None else set(pinned)
    mov = np.array([i for i in idx if i not in pinned and len(nb[i])])
    for k in range(iters):
        avg = np.array([V[nb[i]].mean(0) for i in mov])
        f = (-lam - 0.03) if (taubin and k % 2) else lam
        V[mov] += f * (avg - V[mov])
    return V


def bvh_from(V, faces):
    return BVHTree.FromPolygons([tuple(map(float, v)) for v in V], [tuple(f) for f in faces])


def remap_faces(faces, keep_verts=None):
    used = sorted({i for f in faces for i in f}) if keep_verts is None else keep_verts
    m = {o: n for n, o in enumerate(used)}
    return [tuple(m[i] for i in f) for f in faces], np.array(used), m


# ============================================================== base model
class Base:
    def __init__(self):
        self.bm = mc.load_basemesh()
        self.raw = mc.load_raw_mh_verts()
        mh = mc.apply_targets(self.raw, MACRO)
        self.mh = mh
        V = mc.mh_to_blender(mh)
        self.ground = V[self.bm.groups["body"], 2].min()
        V[:, 2] -= self.ground
        self.V = V
        self.bones = mc.compute_bones(V, self.bm.groups)
        self.bone_names = list(self.bones.keys())
        W = mc.load_weights()
        N = len(V)
        self.W = {b: np.zeros(N) for b in self.bone_names}
        for b, lst in W.items():
            if b in self.W:
                for i, w in lst:
                    self.W[b][i] = w
        tot = sum(self.W.values())
        tot[tot == 0] = 1
        for b in self.W:
            self.W[b] /= tot
        self.body_faces = [f for f in self.bm.faces if f[2] == "body"]
        zn = self.bones["mixamorig:Neck"]["head"][2]
        zh = self.bones["mixamorig:Head"]["head"][2]
        self.z_cut = zn + 0.45 * (zh - zn)
        self.head_faces, self.torso_faces = [], []
        for f in self.body_faces:
            (self.head_faces if V[list(f[0]), 2].mean() > self.z_cut else self.torso_faces).append(f)
        hv = {i for f in self.head_faces for i in f[0]}
        tv = {i for f in self.torso_faces for i in f[0]}
        self.seam = np.array(sorted(hv & tv))
        self.seam_zmax = V[self.seam, 2].max()
        self.N0 = vertex_normals(V, [f[0] for f in self.body_faces])
        self.eye_c = {s: V[self.bm.groups[f"helper-{s}-eye"]].mean(0) for s in "lr"}
        print(f"[base] height={V[self.bm.groups['body'],2].max():.3f}m  z_cut={self.z_cut:.3f} seam verts={len(self.seam)}")

    def face_variant_verts(self, fid):
        w = smoothstep(self.seam_zmax + 0.004, self.seam_zmax + 0.045, mc.mh_to_blender(self.raw)[:, 2] - self.ground)
        mh = mc.apply_targets(self.mh, FACES[fid]["targets"], vertex_weight=w)
        V = mc.mh_to_blender(mh)
        V[:, 2] -= self.ground
        V[self.seam] = self.V[self.seam]  # guarantee identical seam
        return V

    def weights_for(self, orig_idx):
        return {b: w[orig_idx] for b, w in self.W.items()}

    def uv_corners(self, faces):
        return [[tuple(self.bm.uvs[t]) for t in f[1]] for f in faces]

    def bone(self, name):
        return self.bones["mixamorig:" + name]


# ============================================================== materials
class Mats:
    def __init__(self):
        self.cache = {}
        self.fabric_imgs = {}

    def fabric(self, kind, strength):
        if kind not in self.fabric_imgs:
            alb, h = T.fabric(kind, 512)
            a = bl.image_from_array(f"tex_{kind}_albedo", alb)
            n = bl.image_from_u8(f"tex_{kind}_normal", T.height_to_normal(h, strength))
            self.fabric_imgs[kind] = (a, n)
        return self.fabric_imgs[kind]

    def cloth(self, name, kind, color, rough, strength=3.0, nstr=1.0, sheen=0.0):
        key = (name, kind, color)
        if key not in self.cache:
            a, n = self.fabric(kind, strength)
            self.cache[key] = bl.pbr_material(name, base_color=color, albedo=a, normal=n,
                                              normal_strength=nstr, roughness=rough, sheen=sheen)
        return self.cache[key]


# ============================================================== skin baking
def skin_bake(obj, part, outdir, size, face=False):
    """Bake procedural skin maps (albedo / normal / ORM) into obj's UVMap."""
    tex = os.path.join(mc.DATA, "textures")

    def mask(nt, fname, x=-900, y=0):
        img = bpy.data.images.load(os.path.join(tex, fname), check_existing=True)
        img.colorspace_settings.name = "Non-Color"
        tn = nt.nodes.new("ShaderNodeTexImage")
        tn.image = img
        uv = nt.nodes.new("ShaderNodeUVMap")
        uv.uv_map = "orig"
        nt.links.new(uv.outputs[0], tn.inputs[0])
        return tn.outputs["Color"]

    def obj_coord(nt):
        tc = nt.nodes.new("ShaderNodeTexCoord")
        return tc.outputs["Object"]

    def noise(nt, scale, detail=3.0, rough=0.55):
        n = nt.nodes.new("ShaderNodeTexNoise")
        n.inputs["Scale"].default_value = scale
        n.inputs["Detail"].default_value = detail
        n.inputs["Roughness"].default_value = rough
        nt.links.new(obj_coord(nt), n.inputs["Vector"])
        return n.outputs["Fac"]

    def math(nt, op, a, b=None, clamp=False):
        m = nt.nodes.new("ShaderNodeMath")
        m.operation = op
        m.use_clamp = clamp
        for i, s in enumerate([a, b]):
            if s is None:
                continue
            if isinstance(s, (int, float)):
                m.inputs[i].default_value = s
            else:
                nt.links.new(s, m.inputs[i])
        return m.outputs[0]

    def mix(nt, fac, c1, c2):
        m = nt.nodes.new("ShaderNodeMix")
        m.data_type = "RGBA"
        if isinstance(fac, (int, float)):
            m.inputs["Factor"].default_value = fac
        else:
            nt.links.new(fac, m.inputs["Factor"])
        for sock, c in ((6, c1), (7, c2)):
            if isinstance(c, tuple):
                m.inputs[sock].default_value = (*c, 1)
            else:
                nt.links.new(c, m.inputs[sock])
        return m.outputs[2]

    def albedo(nt):
        mott = noise(nt, 18.0, 4.0)
        mott2 = noise(nt, 120.0, 2.0)
        lips = mask(nt, "mpfb_lips.jpg")
        cheeks = mask(nt, "mpfb_face.jpg")
        ears = mask(nt, "mpfb_ears.jpg")
        lids = mask(nt, "mpfb_eyelids.jpg")
        nails = mask(nt, "mpfb_fingernails.jpg")
        base = mix(nt, math(nt, "MULTIPLY", mott, 1.0), (0.965, 0.955, 0.95), (0.995, 0.97, 0.965))
        base = mix(nt, math(nt, "MULTIPLY", mott2, 0.35), base, (0.93, 0.90, 0.90))
        c = mix(nt, math(nt, "MULTIPLY", cheeks, 0.40), base, (1.0, 0.74, 0.72))
        c = mix(nt, math(nt, "MULTIPLY", ears, 0.35), c, (1.0, 0.80, 0.78))
        c = mix(nt, math(nt, "MULTIPLY", lids, 0.6), c, (0.80, 0.68, 0.68))
        c = mix(nt, math(nt, "MULTIPLY", nails, 0.65), c, (1.0, 0.86, 0.86))
        c = mix(nt, math(nt, "POWER", lips, 0.7, clamp=True), c, (0.88, 0.46, 0.47))
        return c

    def rough(nt):
        lips = mask(nt, "mpfb_lips.jpg")
        nails = mask(nt, "mpfb_fingernails.jpg")
        n = noise(nt, 40.0, 2.0)
        r = math(nt, "ADD", math(nt, "MULTIPLY", n, 0.12), 0.48 if face else 0.55)
        r = math(nt, "SUBTRACT", r, math(nt, "MULTIPLY", lips, 0.22))
        r = math(nt, "SUBTRACT", r, math(nt, "MULTIPLY", nails, 0.3), clamp=True)
        cr = nt.nodes.new("ShaderNodeCombineColor")
        cr.inputs[0].default_value = 1.0
        nt.links.new(r, cr.inputs[1])
        cr.inputs[2].default_value = 0.0
        return cr.outputs[0]

    def height(nt):
        pores = nt.nodes.new("ShaderNodeTexVoronoi")
        pores.inputs["Scale"].default_value = 900.0 if face else 500.0
        nt.links.new(obj_coord(nt), pores.inputs["Vector"])
        micro = noise(nt, 1600.0 if face else 900.0, 2.0)
        lips = mask(nt, "mpfb_lips.jpg")
        lipl = nt.nodes.new("ShaderNodeTexWave")
        lipl.wave_type = "BANDS"
        lipl.bands_direction = "X"
        lipl.inputs["Scale"].default_value = 260.0
        lipl.inputs["Distortion"].default_value = 3.0
        nt.links.new(obj_coord(nt), lipl.inputs["Vector"])
        h = math(nt, "ADD", math(nt, "MULTIPLY", pores.outputs["Distance"], 0.6), math(nt, "MULTIPLY", micro, 0.4))
        h = math(nt, "ADD", h, math(nt, "MULTIPLY", math(nt, "MULTIPLY", lipl.outputs["Fac"], lips), 0.5))
        return h

    imgs = {}
    fill = {"albedo": (0.97, 0.95, 0.94, 1), "normal": (0.5, 0.5, 1.0, 1), "orm": (1.0, 0.55, 0.0, 1)}
    for kind in ("albedo", "normal", "orm"):
        img = bpy.data.images.new(f"{part}_skin_{kind}", size, size, alpha=False)
        img.generated_color = fill[kind]
        if kind != "albedo":
            img.colorspace_settings.name = "Non-Color"
        imgs[kind] = img
    bl.bake_emit(obj, albedo, imgs["albedo"])
    bl.bake_emit(obj, rough, imgs["orm"])
    bl.bake_normal(obj, height, imgs["normal"], strength=0.25 if face else 0.15)
    for img in imgs.values():
        img.pack()
    return imgs


def skin_material(imgs, name="MAT_Skin"):
    return bl.pbr_material(name, base_color=(1, 1, 1), albedo=imgs["albedo"], normal=imgs["normal"],
                           normal_strength=1.0, roughness=0.5, roughness_img=imgs["orm"], specular=0.5,
                           sheen=0.0)


def set_default_factor(mat, color):
    """Base colour factor (multiplied by texture). glTF exporter writes the Mix-node colour as factor."""
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    nt = mat.node_tree
    tex = [n for n in nt.nodes if n.type == "TEX_IMAGE" and n.label == "albedo"][0]
    mixn = nt.nodes.new("ShaderNodeMix")
    mixn.data_type = "RGBA"
    mixn.blend_type = "MULTIPLY"
    mixn.inputs["Factor"].default_value = 1.0
    mixn.inputs[7].default_value = (*color, 1)
    nt.links.new(tex.outputs["Color"], mixn.inputs[6])
    nt.links.new(mixn.outputs[2], bsdf.inputs["Base Color"])


def _uv_snapshot(me, layer="UVMap"):
    d = np.zeros(len(me.loops) * 2, np.float32)
    me.uv_layers[layer].data.foreach_get("uv", d)
    return d


def _uv_restore(me, snap, face_mask, layer="UVMap"):
    cur = _uv_snapshot(me, layer).reshape(-1, 2)
    old = snap.reshape(-1, 2)
    for p in me.polygons:
        if not face_mask[p.index]:
            for li in p.loop_indices:
                cur[li] = old[li]
    me.uv_layers[layer].data.foreach_set("uv", cur.ravel())


def pack_skin_uv(obj, face_mask):
    bl.select_only([obj])
    me = obj.data
    snap = _uv_snapshot(me)
    me.uv_layers["UVMap"].active = True
    bpy.ops.object.mode_set(mode="EDIT")
    import bmesh
    bm = bmesh.from_edit_mesh(me)
    bm.faces.ensure_lookup_table()
    for f in bm.faces:
        f.select = bool(face_mask[f.index])
    bmesh.update_edit_mesh(me)
    bpy.ops.uv.select_all(action="SELECT")
    bpy.ops.uv.average_islands_scale()
    bpy.ops.uv.pack_islands(margin=0.006, rotate=True)
    bpy.ops.object.mode_set(mode="OBJECT")
    _uv_restore(me, snap, face_mask)


def duplicate_faces_obj(obj, face_mask, name):
    """Copy of obj with only masked faces (for baking)."""
    import bmesh
    me = obj.data.copy()
    o = bl.link(bpy.data.objects.new(name, me))
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.faces.ensure_lookup_table()
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if not face_mask[f.index]], context="FACES")
    bm.to_mesh(me)
    bm.free()
    return o


def apply_ao(obj, ao, lift=0.38, gamma=0.9):
    me = obj.data
    v = lift + (1 - lift) * np.clip(ao, 0, 1) ** gamma
    if "Col" not in me.color_attributes:
        me.color_attributes.new("Col", "FLOAT_COLOR", "POINT")
    ca = me.color_attributes["Col"]
    c = np.ones((len(me.vertices), 4), np.float32)
    c[:, 0] = c[:, 1] = c[:, 2] = v
    ca.data.foreach_set("color", c.ravel())
    if "AO" in me.color_attributes:
        me.color_attributes.remove(me.color_attributes["AO"])
    me.color_attributes.active_color = me.color_attributes["Col"]
    try:
        me.color_attributes.render_color_index = me.color_attributes.active_color_index
    except Exception:
        pass


# ============================================================== FACE part
def eyeball(center, R, side, mats):
    """Procedural eyeball: sclera + concave iris + transparent cornea. Looks to -Y."""
    rings, segs = 16, 20
    th_iris = math.asin(0.48)  # iris radius = 0.48 R
    verts, faces, fm, uvs = [], [], [], []
    # pole at front (-Y). polar angle theta from front axis.
    thetas = [th_iris * (i / 6) for i in range(7)] + \
             [th_iris + (math.pi - th_iris) * (i / (rings - 6)) for i in range(1, rings - 5)]
    grid = []
    for ti, th in enumerate(thetas):
        row = []
        for s in range(segs):
            ph = 2 * math.pi * s / segs
            r = math.sin(th)
            d = math.cos(th)
            if th <= th_iris + 1e-6:
                # flatten iris onto a slightly concave plane
                rr = r / math.sin(th_iris)
                d = math.cos(th_iris) + 0.06 * (1 - rr ** 2) * 0.5 - 0.02
            p = np.array([r * math.cos(ph), -d, r * math.sin(ph)]) * R + center
            row.append(len(verts))
            verts.append(p)
        grid.append(row)
    def uv_of(ti, s, th):
        ph = 2 * math.pi * s / segs
        if th <= th_iris + 1e-6:
            rr = math.sin(th) / math.sin(th_iris)
            return (0.5 + 0.5 * rr * math.cos(ph), 0.5 + 0.5 * rr * math.sin(ph))
        return (s / segs, (th - th_iris) / (math.pi - th_iris))
    # centre vertex
    c_idx = len(verts)
    verts.append(center + np.array([0, -(math.cos(th_iris) + 0.03 - 0.02), 0]) * R)
    for s in range(segs):
        a, b = grid[0][s], grid[0][(s + 1) % segs]
        faces.append((c_idx, b, a)); fm.append("MAT_Eye")
        uvs.append([(0.5, 0.5), uv_of(0, s + 1, 0.0001 if False else thetas[0]), uv_of(0, s, thetas[0])])
    for ti in range(len(thetas) - 1):
        th0, th1 = thetas[ti], thetas[ti + 1]
        mat = "MAT_Eye" if th1 <= th_iris + 1e-6 else "MAT_Sclera"
        for s in range(segs):
            s1 = (s + 1) % segs
            a, b, c, d = grid[ti][s], grid[ti][s1], grid[ti + 1][s1], grid[ti + 1][s]
            faces.append((a, b, c, d)); fm.append(mat)
            if mat == "MAT_Sclera":
                uvs.append([uv_of(ti, s, th0), uv_of(ti, s + 1, th0), uv_of(ti + 1, s + 1, th1), uv_of(ti + 1, s, th1)])
            else:
                uvs.append([uv_of(ti, s, th0), uv_of(ti, s1 if s1 else segs, th0), uv_of(ti + 1, s1 if s1 else segs, th1), uv_of(ti + 1, s, th1)])
    # cornea dome
    base = len(verts)
    cr, cn = 5, segs
    cth = th_iris * 1.25
    crow = []
    for i in range(cr + 1):
        th = cth * i / cr
        row = []
        for s in range(cn):
            ph = 2 * math.pi * s / cn
            bulge = 1.0 + 0.10 * math.cos(th / cth * math.pi / 2) ** 2
            p = np.array([math.sin(th) * math.cos(ph), -math.cos(th) * bulge, math.sin(th) * math.sin(ph)]) * R * 1.012 + center
            row.append(len(verts)); verts.append(p)
        crow.append(row)
    for i in range(cr):
        for s in range(cn):
            s1 = (s + 1) % cn
            faces.append((crow[i][s], crow[i][s1], crow[i + 1][s1], crow[i + 1][s])); fm.append("MAT_Cornea")
            uvs.append([(0.5, 0.5)] * 4)
    V = np.array(verts)
    N = V - center
    N /= np.linalg.norm(N, axis=1, keepdims=True)
    return V, faces, fm, uvs, N


def lash_geometry(base: Base, Vf, side):
    out = []
    # (length = how much of the strand texture is used; B makes the lashes finer via the texture instead)
    for gi, (g, length) in enumerate(((f"helper-{side}-eyelashes-2", 1.0), (f"helper-{side}-eyelashes-1", 0.6))):
        fs = [f[0] for f in base.bm.faces if f[2] == g]
        ids = sorted({i for f in fs for i in f})
        c = base.eye_c[side]
        P = Vf[ids]
        d = np.linalg.norm(P - c, axis=1)
        root = P[d.argmin()]
        x = P[:, 0]
        u = (x - x.min()) / 0.0045
        v = (d - d.min()) / (d.max() - d.min() + 1e-9)
        m = {o: k for k, o in enumerate(ids)}
        faces = [tuple(m[i] for i in f) for f in fs]
        uvs = [[(u[m[i]], v[m[i]] * length) for i in f] for f in fs]
        out.append((P, faces, uvs))
    return out


def brow_cards(Vf, faces_head, eye_c, side, rng):
    """Small hair cards laid on the brow ridge."""
    bvh = bvh_from(Vf, faces_head)
    sx = 1 if side == "l" else -1
    c = eye_c[side]
    verts, faces, uvs, norms = [], [], [], []
    n_cards = 260          # B: twice as many, thinner hairs
    for k in range(n_cards):
        s = rng.uniform(0, 1)  # 0 inner .. 1 outer
        x = c[0] + sx * (-0.013 + 0.040 * s)
        zc = c[2] + 0.0195 + 0.008 * math.sin(min(s, 0.75) / 0.75 * math.pi / 2) - 0.012 * max(0, s - 0.75) / 0.25 * 1.0
        thick = 0.0085 * (1 - s) + 0.0035
        z = zc + rng.uniform(-0.5, 0.5) * thick
        hit, nrm, _, _ = bvh.ray_cast(Vector((x, c[1] - 0.2, z)), Vector((0, 1, 0)))
        if hit is None:
            continue
        p = np.array(hit); n = np.array(nrm)
        # strand direction (in face plane): inner points up, outer sweeps out/down
        ang = (85 - 95 * s) + rng.normal(0, 8)  # degrees from horizontal-outward
        dvec = np.array([sx * math.cos(math.radians(ang)), 0, math.sin(math.radians(ang))])
        dvec = dvec - n * dvec.dot(n)
        dvec /= np.linalg.norm(dvec) + 1e-9
        side_v = np.cross(n, dvec)
        L = rng.uniform(0.006, 0.0095) * (1.1 - 0.3 * s)
        wdt = rng.uniform(0.0013, 0.0019)
        off = n * rng.uniform(0.0003, 0.0012)
        p0 = p + off
        p1 = p0 + dvec * L
        # project tip back to surface
        loc, nn, _, _ = bvh.find_nearest(Vector(p1))
        if loc is not None:
            p1 = np.array(loc) + np.array(nn) * (off.dot(n) + 0.0004)
        b = len(verts)
        verts += [p0 - side_v * wdt / 2, p0 + side_v * wdt / 2, p1 + side_v * wdt / 2, p1 - side_v * wdt / 2]
        faces.append((b, b + 1, b + 2, b + 3))
        norms += [n] * 4
        u0 = rng.integers(0, 4) * 0.25
        uvs.append([(u0, 0), (u0 + 0.25, 0), (u0 + 0.25, 1), (u0, 1)])
    return np.array(verts), faces, uvs, np.array(norms)


def build_face(base: Base, fid, mats, outdir, size, preview=False):
    Vf = base.face_variant_verts(fid)
    head = base.head_faces
    hfaces, used, m = remap_faces([f[0] for f in head])
    Nfull = vertex_normals(Vf, [f[0] for f in base.body_faces])
    verts = Vf[used]
    normals = Nfull[used]
    uv = base.uv_corners(head)
    weights = base.weights_for(used)
    fmats = ["MAT_Skin"] * len(hfaces)
    allV = [verts]; allF = list(hfaces); allM = list(fmats); allUV = list(uv); allN = [normals]
    allW = {b: [w] for b, w in weights.items()}
    orig_uv = list(uv)

    def add(Vp, Fp, Mp, UVp, Np, bone_w):
        off = sum(len(a) for a in allV)
        allV.append(Vp); allN.append(Np)
        allF.extend([tuple(i + off for i in f) for f in Fp]); allM.extend(Mp); allUV.extend(UVp)
        orig_uv.extend([[(0.0, 0.0)] * len(f) for f in Fp])
        for b in allW:
            allW[b].append(np.full(len(Vp), bone_w.get(b, 0.0)))

    hb = {"mixamorig:Head": 1.0}
    for s in "lr":
        e = Vf[base.bm.groups[f"helper-{s}-eye"]]
        c = e.mean(0)
        R = np.linalg.norm(e - c, axis=1).mean() * 0.93
        Ve, Fe, Me, UVe, Ne = eyeball(c + np.array([0, 0.0012, 0]), R, s, mats)
        add(Ve, Fe, Me, UVe, Ne, hb)
        for P, F, UVl in lash_geometry(base, Vf, s):
            add(P, F, ["MAT_Lash"] * len(F), UVl, vertex_normals(P, F) * 0 + np.array([0, -1, 0.3]), hb)
        bc = {k: v for k, v in base.eye_c.items()}
        bc[s] = c
        Pb, Fb, UVb, Nb = brow_cards(Vf, [f[0] for f in head], bc, s, RNG)
        add(Pb, Fb, ["MAT_Brow"] * len(Fb), UVb, Nb, hb)

    V = np.concatenate(allV); N = np.concatenate(allN)
    W = {b: np.concatenate(v) for b, v in allW.items()}

    # ---- materials
    iris = bl.image_from_array("tex_iris", T.iris_texture(512))
    sclera = bl.image_from_array("tex_sclera", T.sclera_texture(512))
    lash = bl.image_from_array("tex_lash", T.strand_texture(256, 256, 36), alpha=True)
    brow = bl.image_from_array("tex_brow", T.brow_texture(128, 256), alpha=True)
    M = {
        "MAT_Skin": bpy.data.materials.new("MAT_Skin"),   # replaced after bake
        "MAT_Eye": bl.pbr_material("MAT_Eye", base_color=(0.42, 0.26, 0.16), albedo=iris, roughness=0.35),
        "MAT_Sclera": bl.pbr_material("MAT_Sclera", albedo=sclera, roughness=0.3),
        "MAT_Cornea": bl.pbr_material("MAT_Cornea", base_color=(1, 1, 1), roughness=0.02, alpha=0.06, specular=1.0),
        "MAT_Lash": bl.pbr_material("MAT_Lash", base_color=(0.07, 0.05, 0.04), albedo=lash, alpha_from_albedo=True, roughness=0.5),
        "MAT_Brow": bl.pbr_material("MAT_Brow", base_color=(0.16, 0.11, 0.08), albedo=brow, alpha_from_albedo=True, roughness=0.6),
    }
    set_default_factor(M["MAT_Eye"], (0.42, 0.26, 0.16)) if False else None
    obj = bl.make_mesh(f"face_{fid:02d}", V, allF, allM, M, uv_per_corner=allUV,
                       extra_uv={"orig": orig_uv}, weights=W, normals=N)
    skin_mask = np.array([mm == "MAT_Skin" for mm in allM])
    pack_skin_uv(obj, skin_mask)
    return obj, skin_mask, Vf


# ============================================================== BODY part
def region_quantities(base: Base):
    W = base.W
    V = base.V
    g = lambda names: sum(W["mixamorig:" + n] for n in names)
    hand = g([n for n in [b.replace("mixamorig:", "") for b in base.bone_names] if "Hand" in n])
    foot = g(["LeftFoot", "RightFoot", "LeftToeBase", "RightToeBase"])
    forearm = g(["LeftForeArm", "RightForeArm"])
    upperarm = g(["LeftArm", "RightArm"])
    shoulder = g(["LeftShoulder", "RightShoulder"])
    leg_low = g(["LeftLeg", "RightLeg"])
    upleg = g(["LeftUpLeg", "RightUpLeg"])
    torso = g(["Spine", "Spine1", "Spine2"])
    hips = g(["Hips"])
    neck = g(["Neck", "Head"])
    # parameter along upper arm (0 shoulder .. 1 elbow)
    t_arm = np.zeros(len(V))
    for s in ("Left", "Right"):
        b = base.bone(f"{s}Arm")
        h, t = b["head"], b["tail"]
        d = t - h
        tt = ((V - h) @ d) / (d @ d)
        side = (V[:, 0] > 0) if s == "Left" else (V[:, 0] < 0)
        t_arm[side] = tt[side]
    return dict(hand=hand, foot=foot, forearm=forearm, upperarm=upperarm, shoulder=shoulder,
                leg_low=leg_low, upleg=upleg, torso=torso, hips=hips, neck=neck, t_arm=t_arm)


def neckline_ok(base, V, R_hole, front_drop, back_drop):
    """True where the garment covers (outside the neck hole)."""
    nb = base.bone("Neck")["head"]
    dx = V[:, 0] - nb[0]
    dy = V[:, 1] - nb[1]
    r = np.sqrt(dx * dx + (dy * 1.15) ** 2)
    front = np.clip(-dy / 0.07, 0, 1)
    zl = nb[2] - front_drop * front - back_drop * (1 - front)
    return (V[:, 2] < zl) | (r > R_hole)


def body_spec(base: Base, bid):
    q = region_quantities(base)
    V = base.V
    z = V[:, 2]
    hips_z = base.bone("Hips")["head"][2]
    knee_z = base.bone("LeftLeg")["head"][2]
    ankle_z = base.bone("LeftFoot")["head"][2]
    lab = np.array(["skin"] * len(V), dtype=object)
    if bid in outfits.SPECS:   # later outfits: outfits.py
        return outfits.body_spec(base, bid, q, neckline_ok)
    if bid == 3:   # sweat + denim + sneakers
        top = neckline_ok(base, V, 0.080, 0.050, 0.012) & (q["hand"] < 0.25) & (z > hips_z - 0.07)
        bottom = (z <= hips_z - 0.07 + 1e-9) & (q["foot"] < 0.35) & (z > ankle_z + 0.012)
        bottom = (z <= hips_z - 0.07 + 1e-9) & (z > ankle_z + 0.035)
        lab[bottom] = "bottom"
        lab[top] = "top"
        lab[(lab == "skin") & (z <= ankle_z + 0.035)] = "sock"
        return lab, dict(top=("jersey", 0.016, "MAT_Top"), bottom=("denim", 0.0065, "MAT_Bottom"),
                         sock=("knit_rib", 0.0025, "MAT_Sock"))
    else:          # blouse + pleated skirt + socks + loafers
        waist_z = base.bone("Spine")["head"][2] + 0.01
        top = neckline_ok(base, V, 0.068, 0.050, 0.010) & (q["hand"] < 0.2) & (z > waist_z - 0.045)
        top &= ~((q["forearm"] > 0.3) | ((q["upperarm"] > 0.4) & (q["t_arm"] > 0.42)))
        lab[top] = "top"
        inner = (z <= waist_z - 0.045) & (z > base.bone("LeftUpLeg")["head"][2] - 0.085) & (lab == "skin") & ((q["hips"] + q["upleg"] + q["torso"]) > 0.5)
        lab[inner] = "inner"
        sock = (z < knee_z - 0.06)
        lab[sock & (lab == "skin")] = "sock"
        return lab, dict(top=("cotton", 0.007, "MAT_Top"), inner=("jersey", 0.003, "MAT_Inner"),
                         sock=("knit_rib", 0.0028, "MAT_Sock"))


def hem_planes(base, bid):
    """(labelA, labelB) -> list of (point, normal) planes the shared boundary is snapped to."""
    hips_z = base.bone("Hips")["head"][2]
    ankle_z = base.bone("LeftFoot")["head"][2]
    knee_z = base.bone("LeftLeg")["head"][2]
    Z = np.array([0, 0, 1.0])
    pl = {}
    def add(a, b, planes):
        pl[(a, b)] = planes; pl[(b, a)] = planes
    if bid in outfits.SPECS:
        return outfits.hem_planes(base, bid)
    wrist = []
    for sd in ("Left", "Right"):
        h = base.bone(f"{sd}Hand")["head"]; fa = base.bone(f"{sd}ForeArm")
        d = fa["tail"] - fa["head"]; d /= np.linalg.norm(d)
        wrist.append((h - d * 0.012, d))
    if bid == 3:
        add("top", "bottom", [(np.array([0, 0, hips_z - 0.07]), Z)])
        add("bottom", "sock", [(np.array([0, 0, ankle_z + 0.035]), Z)])
        add("top", "skin", wrist)
    else:
        waist_z = base.bone("Spine")["head"][2] + 0.01
        arms = []
        for sd in ("Left", "Right"):
            b = base.bone(f"{sd}Arm"); d = b["tail"] - b["head"]
            arms.append((b["head"] + d * 0.42, d / np.linalg.norm(d)))
        add("top", "skin", arms)
        add("top", "inner", [(np.array([0, 0, waist_z - 0.045]), Z)])
        add("inner", "skin", [(np.array([0, 0, base.bone("LeftUpLeg")["head"][2] - 0.085]), Z)])
        add("sock", "skin", [(np.array([0, 0, knee_z - 0.06]), Z)])
    return pl


def drape_offsets(base, V, N, idx, t_base, k=0.35):
    """Radial 'hang' for torso garment: fabric falls from bust/blades instead of following curves."""
    sp = base.bone("Spine1")["head"]
    P = V[idx]
    dx, dy = P[:, 0] - sp[0], P[:, 1] - sp[1]
    th = np.arctan2(dy, dx)
    r = np.sqrt(dx * dx + dy * dy)
    nb_t, nb_z = 48, 60
    zmin, zmax = P[:, 2].min(), P[:, 2].max()
    ti = ((th + np.pi) / (2 * np.pi) * nb_t).astype(int) % nb_t
    zi = np.clip(((P[:, 2] - zmin) / (zmax - zmin + 1e-9) * (nb_z - 1)).astype(int), 0, nb_z - 1)
    grid = np.zeros((nb_t, nb_z))
    np.maximum.at(grid, (ti, zi), r + t_base)
    dz = (zmax - zmin) / (nb_z - 1)
    # propagate downward: r_cloth(z) >= r_cloth(z+1) - k*dz  (only below chest level)
    chest_z = base.bone("Spine2")["head"][2] + 0.03
    for j in range(nb_z - 2, -1, -1):
        zz = zmin + j * dz
        if zz > chest_z:
            continue
        grid[:, j] = np.maximum(grid[:, j], grid[:, j + 1] - k * dz)
    # smooth around
    for _ in range(2):
        grid = (np.roll(grid, 1, 0) + 2 * grid + np.roll(grid, -1, 0)) / 4
    need = grid[ti, zi] - r
    return np.maximum(need, t_base)


def build_body(base: Base, bid, mats: Mats, preview=False):
    lab_v, spec = body_spec(base, bid)
    V0, N0 = base.V, base.N0
    collar = shoe_collar_z(base, bid)
    faces = [f for f in base.torso_faces if V0[list(f[0]), 2].max() > collar - 0.012]
    # face label: majority vote, cloth wins ties
    prio = {"skin": 0, "sock": 1, "inner": 2, "bottom": 3, "top": 4, "shoe": 5}
    flab = []
    for f in faces:
        ls = [lab_v[i] for i in f[0]]
        best = max(set(ls), key=lambda L: (ls.count(L), prio[L]))
        flab.append(best)
    flab = np.array(flab, dtype=object)
    # clean isolated labels (2 passes): a face whose neighbours mostly differ adopts neighbours' label
    edge_faces = {}
    for fi, f in enumerate(faces):
        q = f[0]
        for i in range(len(q)):
            e = tuple(sorted((q[i], q[(i + 1) % len(q)])))
            edge_faces.setdefault(e, []).append(fi)
    fnb = [[] for _ in faces]
    for e, fl in edge_faces.items():
        if len(fl) == 2:
            fnb[fl[0]].append(fl[1]); fnb[fl[1]].append(fl[0])
    for _ in range(3):
        new = flab.copy()
        for fi in range(len(faces)):
            ls = [flab[j] for j in fnb[fi]]
            if ls and ls.count(flab[fi]) <= 1:
                new[fi] = max(set(ls), key=ls.count)
        flab = new

    # --- vertex copies per (orig, label)
    key2new, newpos_orig, newlab = {}, [], []
    nfaces, nmats, nuv, nkind = [], [], [], []
    for fi, f in enumerate(faces):
        L = flab[fi]
        nf = []
        for i in f[0]:
            k = (i, L)
            if k not in key2new:
                key2new[k] = len(newpos_orig)
                newpos_orig.append(i); newlab.append(L)
            nf.append(key2new[k])
        nfaces.append(tuple(nf))
        nmats.append("MAT_Skin" if L == "skin" else spec[L][2])
        nuv.append([tuple(base.bm.uvs[t]) for t in f[1]])
        nkind.append(L)
    orig = np.array(newpos_orig)
    labs = np.array(newlab, dtype=object)

    # --- snap label boundaries to clean hem planes (no staircase hems)
    Vb = V0.copy()
    lab_of = {}
    for (o_, L_) in key2new.keys():
        lab_of.setdefault(o_, set()).add(L_)
    planes = hem_planes(base, bid)
    for o_, Ls in lab_of.items():
        if len(Ls) < 2:
            continue
        Ls = sorted(Ls)
        cand = planes.get((Ls[0], Ls[1]), []) if len(Ls) == 2 else []
        best = None
        for p0, nn in cand:
            dd = (Vb[o_] - p0) @ nn
            if abs(dd) < 0.025 and (best is None or abs(dd) < abs(best[0])):
                best = (dd, nn)
        if best is not None:
            Vb[o_] = Vb[o_] - best[0] * best[1]
    V0 = Vb
    # --- displacement
    P = V0[orig].copy()
    Nn = N0[orig].copy()
    nb_all = adjacency(len(V0), [f[0] for f in faces])
    # garments hide anatomy: smooth base shape under cloth
    qq = region_quantities(base)
    if bid in outfits.SPECS:
        # later outfits: one smoothing for all the cloth, so the copies of a vertex on a cloth/cloth border stay
        # together (the bib edge), and the vertices on a skin border pinned (clean sleeve / neck hems)
        cl = labs != "skin"
        ids = np.unique(orig[cl])
        pin = np.unique(orig[~cl])
        chest = ids[(qq["torso"][ids] + qq["shoulder"][ids] * 0.5) > 0.5]
        Vs2 = laplacian_smooth(V0, nb_all, chest, 60, 0.5, pinned=pin, taubin=True)
        Vs2 = laplacian_smooth(Vs2, nb_all, ids, 8, 0.4, pinned=pin, taubin=True)
        P[cl] = Vs2[orig[cl]]
    for L, it in () if bid in outfits.SPECS else (("top", 60), ("bottom", 10), ("inner", 12)):
        sel = labs == L
        if sel.any():
            ids = np.unique(orig[sel])
            if L == "top":   # heavy (shrink-free) smoothing on the chest/back only, light on sleeves
                chest = ids[(qq["torso"][ids] + qq["shoulder"][ids] * 0.5) > 0.5]
                Vs2 = laplacian_smooth(V0, nb_all, chest, it, 0.5, taubin=True)
                Vs2 = laplacian_smooth(Vs2, nb_all, ids, 6, 0.4, taubin=True)
            else:
                Vs2 = laplacian_smooth(V0, nb_all, ids, it, 0.5, taubin=True)
            P[sel] = Vs2[orig[sel]]
    disp = np.zeros(len(P))
    for L, (kind, t, mat) in spec.items():
        sel = labs == L
        disp[sel] = t
    # torso drape for the top
    q = region_quantities(base)
    tsel = np.nonzero((labs == "top"))[0]
    if len(tsel):
        o = orig[tsel]
        torso_like = (q["torso"][o] + q["hips"][o] + q["shoulder"][o] * 0.5) > 0.55
        ts = tsel[torso_like]
        if len(ts):
            t0 = spec["top"][1]
            disp[ts] = drape_offsets(base, V0, N0, orig[ts], t0, k=0.25 if bid in outfits.LOOSE_TOP else 0.6)
        # sleeves: looser near cuff for sweat
        arm_sel = tsel[~torso_like]
        if bid in outfits.LOOSE_TOP:
            disp[arm_sel] = spec["top"][1] * 0.75
    # blend thickness smoothly across the garment (no steps between torso drape and sleeves)
    nbn = adjacency(len(P), nfaces)
    cloth_idx = np.nonzero(labs != "skin")[0]
    for _ in range(12):
        nd = disp.copy()
        for i in cloth_idx:
            js = [j for j in nbn[i] if labs[j] == labs[i]]
            if js:
                nd[i] = 0.5 * disp[i] + 0.5 * disp[js].mean()
        disp = nd
    # wrinkles: smooth random 3D waves (no visible stripes) + bunching rings at cuffs/hems
    wr = np.random.default_rng(bid)
    dirs = wr.normal(size=(10, 3)); dirs /= np.linalg.norm(dirs, axis=1, keepdims=True)
    freqs = wr.uniform(2 * np.pi / 0.13, 2 * np.pi / 0.06, 10)
    phs = wr.uniform(0, 6.28, 10)
    for L in ("top", "bottom"):
        sel = np.nonzero(labs == L)[0]
        if not len(sel):
            continue
        o = orig[sel]
        p = V0[o]
        w = sum(np.sin(p @ dirs[i] * freqs[i] + phs[i]) for i in range(10)) / np.sqrt(10)
        amp = 0.0016 if L == "top" else 0.0010
        if L == "top":
            ring_w = np.clip((q["forearm"][o] - 0.3) * 2, 0, 1) + np.clip(q["upperarm"][o] * (q["t_arm"][o] > 0.75), 0, 1) * 0.5
        else:
            ring_w = np.clip(q["leg_low"][o] * 1.2, 0, 1) * np.clip((base.bone("LeftLeg")["head"][2] - p[:, 2]) / 0.2, 0, 1) \
                + np.clip(1 - np.abs(p[:, 2] - base.bone("LeftLeg")["head"][2]) / 0.05, 0, 1) * 0.6
        rings = np.sin(p[:, 2] * 2 * np.pi / 0.035 + 3 * np.sin(p[:, 0] * 60) + 2 * np.sin(p[:, 1] * 50))
        disp[sel] += amp * w + 0.0015 * ring_w * rings
    P = P + Nn * disp[:, None]
    # --- hem lips between labels
    lip_faces, lip_mats, lip_uv, lip_kind = [], [], [], []
    edge_owner = {}
    for fi, f in enumerate(nfaces):
        for i in range(len(f)):
            a, b = f[i], f[(i + 1) % len(f)]
            edge_owner[(orig[a], orig[b])] = (fi, a, b)
    for (oa, ob), (fi, a, b) in edge_owner.items():
        if (ob, oa) in edge_owner:
            fj, b2, a2 = edge_owner[(ob, oa)]
            if labs[a] != labs[a2] and fi < fj:
                # higher displacement side owns the lip
                ta = disp[a] + disp[b]
                tb = disp[a2] + disp[b2]
                lip_faces.append((b, a, a2, b2))
                own = labs[a] if ta >= tb else labs[a2]
                lip_mats.append("MAT_Skin" if own == "skin" else spec[own][2])
                lip_uv.append([(0, 0)] * 4)
                lip_kind.append(own)
    nfaces += lip_faces; nmats += lip_mats; nuv += lip_uv; nkind += lip_kind
    # normals: skin uses base normals; cloth recomputed on displaced geometry
    Nout = vertex_normals(P, nfaces)
    skin_v = labs == "skin"
    Nout[skin_v] = N0[orig[skin_v]]
    W = base.weights_for(orig)
    extra = None
    # --- shoes (procedural, replaces the hidden feet)
    sh = build_shoes(base, bid)
    off = len(P)
    P = np.concatenate([P, sh["V"]]); Nout = np.concatenate([Nout, sh["N"]])
    nfaces += [tuple(i + off for i in f) for f in sh["F"]]
    nmats += sh["M"]; nuv += sh["UV"]; nkind += ["shoe"] * len(sh["F"])
    for b in W:
        W[b] = np.concatenate([W[b], sh["W"][b]])
    # --- skirt for body 4
    if bid in outfits.SKIRTS:
        sk = build_skirt(base, dress=outfits.SKIRTS[bid] == "dress")
        off = len(P)
        P = np.concatenate([P, sk["V"]]); Nout = np.concatenate([Nout, sk["N"]])
        nfaces += [tuple(i + off for i in f) for f in sk["F"]]
        nmats += ["MAT_Top" if outfits.SKIRTS[bid] == "dress" else "MAT_Bottom"] * len(sk["F"]); nuv += sk["UV"]; nkind += ["skirt"] * len(sk["F"])
        for b in W:
            W[b] = np.concatenate([W[b], sk["W"][b]])
    # --- materials
    M = {"MAT_Skin": bpy.data.materials.new("MAT_Skin_body")}
    if bid in outfits.SPECS:
        M.update(outfits.materials(bid, mats))
    elif bid == 3:
        M["MAT_Top"] = mats.cloth("MAT_Top", "jersey", (0.80, 0.80, 0.78), 0.85, 3.0, 0.9, sheen=0.3)
        M["MAT_Bottom"] = mats.cloth("MAT_Bottom", "denim", (0.32, 0.42, 0.58), 0.8, 5.0, 1.0)
        M["MAT_Shoes"] = mats.cloth("MAT_Shoes", "leather", (0.92, 0.92, 0.92), 0.55, 4.0, 0.6)
        M["MAT_Sock"] = mats.cloth("MAT_Sock", "knit_rib", (0.9, 0.9, 0.9), 0.9, 3.0, 0.8)
    else:
        M["MAT_Top"] = mats.cloth("MAT_Top", "cotton", (0.95, 0.95, 0.96), 0.75, 3.0, 0.7, sheen=0.2)
        M["MAT_Bottom"] = mats.cloth("MAT_Bottom", "wool", (0.20, 0.24, 0.38), 0.85, 4.0, 0.9, sheen=0.2)
        M["MAT_Inner"] = mats.cloth("MAT_Inner", "jersey", (0.08, 0.08, 0.1), 0.9, 3.0, 0.6)
        M["MAT_Shoes"] = mats.cloth("MAT_Shoes", "leather", (0.12, 0.07, 0.05), 0.32, 4.0, 0.5)
        M["MAT_Sock"] = mats.cloth("MAT_Sock", "knit_rib", (0.12, 0.13, 0.18), 0.9, 3.0, 0.8)
    M["MAT_ShoeSole"] = mats.cloth("MAT_ShoeSole", "rubber", (0.9, 0.88, 0.84) if bid in outfits.SNEAKERS else (0.1, 0.08, 0.07), 0.7, 3.0, 0.5)
    orig_uv = [list(u) for u in nuv]
    obj = bl.make_mesh(f"body_{bid:02d}", P, nfaces, nmats, M, uv_per_corner=nuv, extra_uv={"orig": orig_uv},
                       weights=W, normals=Nout)
    if bid in outfit_details.DETAILS:   # zip / straps … on the finished surface (new faces appended)
        nv0 = len(P)
        outfit_details.DETAILS[bid](obj, base.bones)
        me = obj.data
        vn = np.zeros((len(me.vertices), 3))
        me.vertex_normals.foreach_get("vector", vn.ravel())
        vn[:nv0] = Nout   # keep the hand-made normals of the body, plain ones for the details
        me.normals_split_custom_set_from_vertices([tuple(x) for x in vn])
        nkind += ["detail"] * (len(me.polygons) - len(nkind))
    skin_mask = np.array([k == "skin" for k in nkind])
    cloth_mask = ~skin_mask
    snap = _uv_snapshot(obj.data)
    bl.smart_uv_faces(obj, cloth_mask, scale_m=0.05)
    _uv_restore(obj.data, snap, cloth_mask)
    pack_skin_uv(obj, skin_mask)
    return obj, skin_mask


def shoe_collar_z(base, bid):
    ankle_z = base.bone("LeftFoot")["head"][2]
    return ankle_z + (0.004 if bid in outfits.SNEAKERS else -0.012)


def build_shoes(base: Base, bid):
    from mathutils.kdtree import KDTree
    V0 = base.V
    q = region_quantities(base)
    collar = shoe_collar_z(base, bid)
    sneaker = bid in outfits.SNEAKERS
    side_m, top_m = (0.0085, 0.011) if sneaker else (0.0045, 0.0055)
    sole_h = 0.022 if sneaker else 0.010
    allV, allF, allUV, allM, allN, allW = [], [], [], [], [], {b: [] for b in base.bone_names}
    for sx in (1, -1):
        isbody = np.zeros(len(V0), bool); isbody[base.bm.groups["body"]] = True
        sel = np.nonzero(isbody & ((q["foot"] + q["leg_low"]) > 0.5) & (np.sign(V0[:, 0]) == sx) & (V0[:, 2] < collar + 0.02))[0]
        P = V0[sel]
        low = P[P[:, 2] < 0.05]
        heel_y, toe_y = low[:, 1].max(), low[:, 1].min()
        L = heel_y - toe_y
        y0 = heel_y + 0.008
        y1 = toe_y - (0.022 if sneaker else 0.026)
        ns, K = 30, 20
        rings, centers = [], []
        prev = None
        prof = []
        for i in range(ns + 1):
            t = i / ns
            y = y0 + (y1 - y0) * t
            win = P[(np.abs(P[:, 1] - y) < 0.009) & (P[:, 2] < collar + 0.003)]
            if len(win) < 4:
                win = prev if prev is not None else P[np.argsort(np.abs(P[:, 1] - y))[:12]]
            prev = win
            xmin, xmax = np.percentile(win[:, 0], 3), np.percentile(win[:, 0], 97)
            prof.append([(xmin + xmax) / 2, (xmax - xmin) / 2, np.percentile(win[:, 2], 97)])
        prof = np.array(prof)
        for _ in range(3):
            pp = prof.copy()
            prof[1:-1] = (pp[:-2] + 2 * pp[1:-1] + pp[2:]) / 4
        for i in range(ns + 1):
            t = i / ns
            y = y0 + (y1 - y0) * t
            xc, hw, ztop = prof[i]
            hw = min(hw, 0.05) + side_m
            top = ztop + top_m
            if t < 0.32:
                top = max(top, collar + 0.004)
            if t > 0.80:
                k = (t - 0.80) / 0.20
                f = math.sqrt(max(0.0, 1 - k ** 2))
                hw *= 0.30 + 0.70 * f
                top = sole_h + (top - sole_h) * (0.45 + 0.55 * f)
            if t < 0.08:
                k = 1 - t / 0.08
                hw *= 1 - 0.25 * k ** 2
            top = max(top, sole_h + 0.015)
            ring = []
            for k in range(K):
                ph = 2 * math.pi * k / K
                c, s_ = math.cos(ph), math.sin(ph)
                x = xc + hw * np.sign(c) * abs(c) ** 0.55
                zz = top / 2 + top / 2 * np.sign(s_) * abs(s_) ** (0.5 if s_ > 0 else 0.25)
                if zz < sole_h:
                    x = xc + (x - xc) * 1.06   # sole lip
                ring.append(np.array([x, y, max(zz, 0.0)]))
            rings.append(ring)
            centers.append(np.array([xc, y, top * 0.45]))
        base_i = sum(len(a) for a in allV)
        Vs = [p for r in rings for p in r]
        Ns = [(p - c) / (np.linalg.norm(p - c) + 1e-9) for r, c in zip(rings, centers) for p in r]
        F, UV, M = [], [], []
        for i in range(ns):
            for k in range(K):
                k1 = (k + 1) % K
                f = (i * K + k, i * K + k1, (i + 1) * K + k1, (i + 1) * K + k)
                F.append(f)
                zz = max(Vs[j][2] for j in f)
                M.append("MAT_ShoeSole" if zz <= sole_h + 1e-4 else "MAT_Shoes")
                u0, u1 = k / K * 6, (k + 1) / K * 6
                v0, v1 = i / ns * L / 0.05, (i + 1) / ns * L / 0.05
                if k1 == 0:
                    u1 = 6.0
                UV.append([(u0, v0), (u1, v0), (u1, v1), (u0, v1)])
        # caps
        for ri, (sign, cidx) in enumerate(((1, 0), (-1, ns))):
            c_i = len(Vs)
            Vs.append(np.mean(rings[cidx], axis=0))
            Ns.append(np.array([0, sign * 1.0, 0]))
            for k in range(K):
                k1 = (k + 1) % K
                F.append((c_i, cidx * K + k, cidx * K + k1)); UV.append([(0, 0)] * 3)
                M.append("MAT_Shoes")
        Vs = np.array(Vs); Ns = np.array(Ns)
        allV.append(Vs); allN.append(Ns)
        allF += [tuple(j + base_i for j in f) for f in F]; allUV += UV; allM += M
        kd = KDTree(len(sel))
        for j, vi in enumerate(sel):
            kd.insert(Vector(V0[vi]), j)
        kd.balance()
        nn = [sel[kd.find(Vector(p))[1]] for p in Vs]
        for b in base.bone_names:
            allW[b].append(base.W[b][nn])
    return dict(V=np.concatenate(allV), F=allF, UV=allUV, M=allM, N=np.concatenate(allN),
                W={b: np.concatenate(v) for b, v in allW.items()})


def build_skirt(base: Base, dress=False):
    """Pleated skirt (body 4) or, with dress=True, the softly gathered A-line skirt of the one-piece (body 5)."""
    g = "helper-skirt"
    fs = [f for f in base.bm.faces if f[2] == g]
    V0 = base.V
    knee_z = base.bone("LeftLeg")["head"][2]
    waist_z = base.bone("Spine")["head"][2] + 0.012
    hem_z = knee_z + (0.04 if dress else 0.07)
    fs = [f for f in fs if V0[list(f[0]), 2].mean() > hem_z and V0[list(f[0]), 2].mean() < waist_z + 0.03]
    F, used, m = remap_faces([f[0] for f in fs])
    P = V0[used].copy()
    # pleats: radial sawtooth around body axis, growing downward
    c = base.bone("Hips")["head"]
    dx, dy = P[:, 0] - c[0], P[:, 1] - c[1]
    th = np.arctan2(dy, dx)
    r = np.sqrt(dx * dx + dy * dy)
    depth = np.clip((waist_z - P[:, 2]) / (waist_z - hem_z), 0, 1)
    npl = 28
    saw = np.abs(((th / (2 * np.pi) * npl) % 1.0) - 0.5) * 2  # 0..1 triangle
    flare = 0.010 + 0.05 * depth ** 1.3
    r_new = r + flare + saw * 0.012 * (0.3 + depth)
    if dress:   # soft round gathers instead of sharp pleats, a fuller A-line
        gath = 0.5 + 0.5 * np.cos(th * 16)
        r_new = r + 0.012 + 0.075 * depth ** 1.2 + gath * 0.008 * (0.2 + depth)
    P[:, 0] = c[0] + np.cos(th) * r_new
    P[:, 1] = c[1] + np.sin(th) * r_new
    # snap top ring to waist
    N = vertex_normals(P, F)
    W = base.weights_for(used)
    # soften leg influence so the skirt does not split when walking
    legs = ["mixamorig:LeftUpLeg", "mixamorig:RightUpLeg"]
    for b in legs:
        W[b] = W[b] * 0.55
    W["mixamorig:Hips"] = W["mixamorig:Hips"] + sum(base.weights_for(used)[b] for b in legs) * 0.45
    uv = []
    for f in F:
        uv.append([(th[i] * 0.16 / 0.05 * 1.0, P[i, 2] / 0.05) for i in f])
    # fix uv seam on wrap
    for k, f in enumerate(F):
        us = [u for u, _ in uv[k]]
        if max(us) - min(us) > 1.0:
            uv[k] = [((u + 2 * np.pi * 0.16 / 0.05) if u < 0 else u, v) for u, v in uv[k]]
    return dict(V=P, F=F, N=N, W=W, UV=uv)


# ============================================================== HAIR
def hair_cards(base: Base, style, rng):
    V = base.V
    head = [f[0] for f in base.head_faces]
    # collision proxy: ears flattened (hair flows over them), slightly inflated
    from PIL import Image as _Im
    ear = np.asarray(_Im.open(os.path.join(mc.DATA, "textures", "mpfb_ears.jpg")).convert("L"), np.float32) / 255.0
    hvv = sorted({i for f in head for i in f})
    vuv = {}
    for f in base.head_faces:
        for vi, ti in zip(f[0], f[1]):
            vuv.setdefault(vi, base.bm.uvs[ti])
    H, Wd = ear.shape
    ear_v = [vi for vi in hvv if ear[int((1 - vuv[vi][1]) * (H - 1)), int(vuv[vi][0] * (Wd - 1))] > 0.15]
    nbh = adjacency(len(V), head)
    ear_set = set(ear_v)
    # grow the region a little
    for _ in range(2):
        ear_set |= {j for i in list(ear_set) for j in nbh[i]}
    Vp = laplacian_smooth(V, nbh, sorted(ear_set), 60, 0.6, pinned=None)
    Vp = Vp + base.N0 * 0.0015
    bvh_head = bvh_from(Vp, head)
    # collision proxy for shoulders/back: torso skin inflated by 2.6cm (covers any outfit)
    torso_f = [f[0] for f in base.torso_faces]
    Vi = V + base.N0 * 0.026
    bvh_body = bvh_from(Vi, torso_f)
    hv = np.unique(np.concatenate([np.array(f) for f in head]))
    hc = V[hv].mean(0)
    hc[2] = V[hv, 2].max() - 0.115
    ze = base.eye_c["l"][2]
    top_z = V[hv, 2].max()
    chin_z = V[hv, 2].min() + 0.0
    # hairline as function of azimuth (0 = front)
    def hairline(p):
        az = abs(math.degrees(math.atan2(p[0] - hc[0], -(p[1] - hc[1]))))
        tab = [(0, 0.060), (25, 0.056), (50, 0.046), (70, 0.040), (85, 0.030), (100, 0.004), (125, -0.035), (150, -0.058), (180, -0.066)]
        for (a0, z0), (a1, z1) in zip(tab, tab[1:]):
            if az <= a1:
                return ze + z0 + (z1 - z0) * (az - a0) / (a1 - a0)
        return ze - 0.066
    # candidate root points on head surface
    roots = []
    tri = []
    def outer(p):
        c = p.mean(0)
        nrm = np.cross(p[1] - p[0], p[2] - p[0])
        return np.linalg.norm(c - hc) > 0.075 and nrm.dot(c - hc) > 0   # skip inner-mouth / throat faces
    for f in head:
        p = V[list(f)]
        c = p.mean(0)
        if c[2] < hairline(c) or not outer(p):
            continue
        a = np.linalg.norm(np.cross(p[1] - p[0], p[2] - p[0]))
        tri.append((p, a))
    areas = np.array([a for _, a in tri])
    # B: ~2.2× more, ~half-width cards → finer strands (original: n=430 / 470, width 18–36 mm)
    cfg = dict(bob=dict(n=950, length_z=chin_z - 0.005, step=0.015, layers=(0.004, 0.022)),
               long=dict(n=1050, length_z=base.bone("Spine1")["head"][2] + 0.02, step=0.024, layers=(0.004, 0.02)))[style]
    picks = rng.choice(len(tri), size=cfg["n"], p=areas / areas.sum())
    cards_v, cards_f, cards_uv, cards_w = [], [], [], []
    neck_z = base.bone("Neck")["head"][2]
    for k, pi in enumerate(picks):
        p, _ = tri[pi]
        a, b = rng.uniform(0, 1, 2)
        if a + b > 1:
            a, b = 1 - a, 1 - b
        root = p[0] + a * (p[1] - p[0]) + b * (p[2] - p[0])
        loc, nrm, _, _ = bvh_head.find_nearest(Vector(root))
        root = np.array(loc); n = np.array(nrm)
        layer = rng.uniform(*cfg["layers"])
        rel = root - hc
        crown = np.array([hc[0], hc[1] + 0.035, top_z - 0.012])
        az_r = abs(math.degrees(math.atan2(rel[0], -rel[1])))
        # (B: the bob's bangs cover a wider arc, 62° instead of 42°, so the forehead sides are not bare)
        front = az_r < (62 if style == "bob" else 42) and root[2] > ze + 0.03 and root[1] < crown[1] - 0.04
        if (style == "long" and front) or (style == "bob" and not front and az_r < 62 and root[1] < hc[1]):
            # B: with thin cards, locks that start over the forehead and sweep sideways read as bands across
            # it (the face guard drags them horizontally); the scalp cap and the bangs cover that area
            continue
        side = np.sign(rel[0]) if abs(rel[0]) > 0.003 else rng.choice([-1, 1])
        down = np.array([0, 0, -1.0])
        if front and style == "bob" and (rng.uniform() < 0.9 or True):   # B: all front roots are bangs (the
            # other 10 % went sideways across the forehead — with thin cards they showed as streaks)
            bang = True
            d = np.array([side * 0.10 + rel[0] * 1.5, -1.0, -0.5])
            # B: uneven bang tips, but never below ze+0.015 (there the face guard pushes them sideways → streaks)
            end_z = ze + 0.017 + rng.uniform(0.0, 0.012) + 0.012 * min(1, abs(rel[0]) / 0.05)
            g = 0.30
        else:
            bang = False
            if root[1] < crown[1] - 0.01:
                a_ = np.array([side, 0.0, 0.0])
                if style == "long" and front:
                    # B: sweep to the temple and back quickly (thin locks crossing the forehead read as a band)
                    a_ = np.array([side * 2.6, 1.2, 0.0])
            else:
                a_ = np.array([rel[0], root[1] - crown[1], 0.0])
                a_ /= np.linalg.norm(a_) + 1e-9
            d = a_ * 0.75 + down
            end_z = cfg["length_z"] + rng.uniform(-0.010, 0.010)
            if style == "bob":
                end_z -= 0.014 * np.clip(-rel[1] / 0.07, 0, 1)   # slightly longer in front (A-line)
            g = 0.20
        d = d - n * d.dot(n)
        if d[2] > -0.25:
            d[2] = -0.25
        az_root = abs(math.degrees(math.atan2(rel[0], -rel[1])))
        strand_fb = -1.0 if (az_root < 50 and rng.uniform() < 0.5) else 1.0   # long hair: a few locks in front, rest behind
        d = d - n * d.dot(n)
        d /= np.linalg.norm(d) + 1e-9
        pts = [root + n * 0.001]
        cur = pts[0].copy()
        step = cfg["step"]
        for it in range(90):
            d = d + down * (g if not (style == "long" and cur[2] < neck_z + 0.02) else 1.5)
            d /= np.linalg.norm(d)
            nxt = cur + d * step
            # collide head (layer offset grows with distance from root)
            grow = min(1.0, len(pts) / 6.0)
            off = 0.0015 + layer * grow
            loc, nn, _, dist = bvh_head.find_nearest(Vector(nxt))
            if loc is not None:
                loc = np.array(loc); nn = np.array(nn)
                if (nxt - loc).dot(nn) < off and dist < 0.06:
                    nxt = loc + nn * off
            if style == "long" and nxt[2] < neck_z + 0.03:
                # hang straight; push out radially from the spine axis when touching the body proxy
                ax2 = np.array([0.0, base.bone("Spine2")["head"][1]])
                for _k in range(4):
                    loc, nn, _, dist = bvh_body.find_nearest(Vector(nxt))
                    if loc is None:
                        break
                    loc = np.array(loc); nn = np.array(nn)
                    pen = 0.002 + layer * 0.3 - (nxt - loc).dot(nn)
                    if pen <= 0:
                        break
                    # slide off the shoulders to the front or back (not sideways like a cape)
                    fb = strand_fb
                    rad = np.array([nn[0] * 0.25, nn[1] + fb * 0.8])
                    rad /= np.linalg.norm(rad) + 1e-9
                    nxt[:2] += rad * (pen + 0.001)
            if style == "long" and strand_fb < 0 and nxt[2] < neck_z + 0.02 and abs(nxt[0]) < 0.10:
                nxt[0] = side * 0.10          # front locks rest on the collarbones, clear of the neck/chest centre
            if len(pts) > 3 and nxt[2] > cur[2] - 0.002:
                nxt[2] = cur[2] - 0.002          # after leaving the scalp, hair only falls
            if bang and nxt[2] < end_z:
                # B: end the bang exactly at its tip height (a full step could dip under the face guard,
                # which then dragged the tip sideways into a long horizontal streak)
                k_ = (cur[2] - end_z) / max(cur[2] - nxt[2], 1e-6)
                nxt = cur + (nxt - cur) * k_
            # keep hair out of the face (except bangs, which stop above the brows)
            if nxt[2] < ze + 0.015 and nxt[2] > (chin_z - 0.03 if style == "bob" else chin_z + 0.035) and nxt[1] < hc[1] + 0.01:
                fw = 0.070 + layer * 0.6
                if abs(nxt[0] - hc[0]) < fw:
                    nxt[0] = hc[0] + side * fw
            # never let a strand drift far from the head (no flyaways)
            rr2 = np.array([nxt[0] - hc[0], nxt[1] - hc[1]])
            maxr = 0.150 if style == "bob" else 0.17
            if np.linalg.norm(rr2) > maxr and (style == "bob" or nxt[2] > neck_z + 0.03):
                nxt[:2] = hc[:2] + rr2 / np.linalg.norm(rr2) * maxr
            # bob: keep hair outside the jaw/neck column
            if style == "bob" and nxt[2] < ze:
                rr = np.array([nxt[0] - hc[0], nxt[1] - hc[1]])
                rl = np.linalg.norm(rr)
                minr = 0.072 + layer * 0.9
                if rl < minr:
                    nxt[:2] = hc[:2] + rr / (rl + 1e-9) * minr
            d = (nxt - cur) / (np.linalg.norm(nxt - cur) + 1e-9)
            cur = nxt
            pts.append(cur.copy())
            if cur[2] < end_z:
                break
        pts = np.array(pts)
        if len(pts) < 3:
            continue
        # B: drop any strand that runs sideways in front of the face (thin cards made these visible streaks)
        seg = np.diff(pts, axis=0)
        mid = (pts[1:] + pts[:-1]) / 2
        sideways = (np.abs(seg[:, 0]) > 0.012) & (np.abs(seg[:, 0]) > 1.5 * np.abs(seg[:, 2]))
        in_front = (mid[:, 1] < hc[1] - 0.02) & (mid[:, 2] < ze + 0.07) & (mid[:, 2] > chin_z)
        if not bang and np.any(sideways & in_front):   # (bangs end cleanly at their tip height)
            continue
        # bob: curl tips inward
        if style == "bob" and not front:
            m = len(pts)
            for i in range(int(m * 0.7), m):
                t = (i - m * 0.7) / (m * 0.3)
                rr = pts[i, :2] - hc[:2]
                pts[i, :2] -= rr / (np.linalg.norm(rr) + 1e-9) * 0.010 * t * t
        # build card
        K = len(pts)
        width = rng.uniform(0.009, 0.015) if layer > 0.01 else rng.uniform(0.012, 0.019)
        lane = rng.integers(0, 6)
        u0, u1 = lane * 0.125, lane * 0.125 + 0.125
        if rng.uniform() < 0.5:
            u0, u1 = u1, u0
        base_i = len(cards_v)
        for i in range(K):
            t = pts[min(i + 1, K - 1)] - pts[max(i - 1, 0)]
            t /= np.linalg.norm(t) + 1e-9
            locn, nnn, _, dd = bvh_head.find_nearest(Vector(pts[i]))
            out = np.array(nnn) if nnn is not None else (pts[i] - hc)
            if pts[i][2] < chin_z + 0.04:
                out = out.copy(); out[2] *= 0.3
            out /= np.linalg.norm(out) + 1e-9
            s = np.cross(t, out)
            s /= np.linalg.norm(s) + 1e-9
            w = width * (1 - 0.72 * (i / (K - 1)) ** 1.3)   # B: thinner tips
            cards_v += [pts[i] - s * w / 2, pts[i] + s * w / 2]
            v = 1 - i / (K - 1)
            cards_uv += [(u0, v), (u1, v)]
            zz = pts[i, 2]
            wsp = float(smoothstep(neck_z + 0.04, neck_z - 0.10, zz))
            cards_w += [wsp, wsp]
        for i in range(K - 1):
            a0 = base_i + 2 * i
            cards_f.append((a0, a0 + 1, a0 + 3, a0 + 2))
    Vh = np.array(cards_v)
    UVc = np.array(cards_uv)
    UV = [[tuple(UVc[i]) for i in f] for f in cards_f]
    wsp = np.array(cards_w)
    # scalp cap: head faces above (hairline - 5mm) offset outward
    cap_faces = [f for f in head if V[list(f), 2].mean() > hairline(V[list(f)].mean(0)) + 0.006 and outer(V[list(f)])]
    Fc, used, m = remap_faces(cap_faces)
    Pc = V[used] + base.N0[used] * 0.0028
    capUV = []
    for f in Fc:
        uvs = []
        for i in f:
            p = Pc[i] - hc
            az = math.atan2(p[0], -p[1])
            pol = math.acos(np.clip(p[2] / (np.linalg.norm(p) + 1e-9), -1, 1))
            uvs.append((az * 0.09 / 0.02, -pol * 0.09 / 0.06))
        us = [u for u, _ in uvs]
        if max(us) - min(us) > 5:
            uvs = [((u + 2 * math.pi * 4.5) if u < 0 else u, v) for u, v in uvs]
        capUV.append(uvs)
    return Vh, cards_f, UV, wsp, Pc, Fc, capUV, base.N0[used]


def build_hair(base: Base, hid, style, rng):
    Vh, F, UV, wsp, Pc, Fc, capUV, Nc = hair_cards(base, style, rng)
    atlas = T.hair_atlas(1024, 1024)
    img = bl.image_from_array(f"tex_hair_{hid}", atlas, alpha=True)
    capimg = bl.image_from_array("tex_haircap", atlas[:, 768:, :3])
    Mh = bl.pbr_material("MAT_Hair", base_color=(0.075, 0.05, 0.038), albedo=img, alpha_from_albedo=True, roughness=0.42)
    Mc = bl.pbr_material("MAT_HairCap", base_color=(0.075, 0.05, 0.038), albedo=capimg, roughness=0.6)
    off = len(Vh)
    V = np.concatenate([Vh, Pc])
    faces = list(F) + [tuple(i + off for i in f) for f in Fc]
    mats_ = ["MAT_Hair"] * len(F) + ["MAT_HairCap"] * len(Fc)
    uvs = list(UV) + capUV
    N = np.concatenate([vertex_normals(Vh, F), Nc])
    # card normals: point away from head centre for softer shading
    hc = base.V[np.unique([i for f in base.head_faces for i in f[0]])].mean(0)
    Nh = Vh - hc
    Nh /= np.linalg.norm(Nh, axis=1, keepdims=True)
    N[:off] = Nh
    W = {b: np.zeros(len(V)) for b in base.bone_names}
    W["mixamorig:Head"][:off] = 1 - wsp
    W["mixamorig:Spine2"][:off] = wsp
    W["mixamorig:Head"][off:] = 1.0
    obj = bl.make_mesh(f"hair_{hid:02d}", V, faces, mats_, {"MAT_Hair": Mh, "MAT_HairCap": Mc}, uv_per_corner=uvs,
                       weights=W, normals=N)
    return obj


# ============================================================== ACCESSORIES
def surface_of_revolution(profile, center, axes, segs=40):
    """profile: list of (scale, height). axes: (ax, ay) ellipse radii at scale 1."""
    V, F, UV = [], [], []
    rows = len(profile)
    for i, (s, h) in enumerate(profile):
        for j in range(segs):
            a = 2 * math.pi * j / segs
            V.append(center + np.array([math.cos(a) * axes[0] * s, math.sin(a) * axes[1] * s, h]))
            UV.append((j / segs * 6, i / rows * 3))
    for i in range(rows - 1):
        for j in range(segs):
            j1 = (j + 1) % segs
            F.append((i * segs + j, i * segs + j1, (i + 1) * segs + j1, (i + 1) * segs + j))
    uv = [[UV[k] if not (UV[k][0] == 0 and any(UV[q][0] > 5 for q in f)) else (6.0, UV[k][1]) for k in f] for f in F]
    return np.array(V), F, uv


def head_section(base, z, margin):
    V = base.V
    hv = np.unique([i for f in base.head_faces for i in f[0]])
    P = V[hv]
    sl = P[np.abs(P[:, 2] - z) < 0.006]
    c = np.array([sl[:, 0].mean(), (sl[:, 1].min() + sl[:, 1].max()) / 2])
    ax = (sl[:, 0].max() - sl[:, 0].min()) / 2 + margin
    ay = (sl[:, 1].max() - sl[:, 1].min()) / 2 + margin
    return c, ax, ay


def _unit(v):
    v = np.asarray(v, float)
    return v / (np.linalg.norm(v) + 1e-12)


def objs_bvh(objs):
    """BVH of the rest-pose meshes of Blender objects (no modifiers applied yet at build time)"""
    V, F = [], []
    for o in objs:
        off = len(V)
        V += [tuple(v.co) for v in o.data.vertices]
        F += [tuple(i + off for i in p.vertices) for p in o.data.polygons]
    return BVHTree.FromPolygons(V, F)


def push_outside(V, F, center, bvh, clear, grow=8, rows=None):
    """Move vertices radially (from `center`) just outside the outermost surface of `bvh` (+clear).
    The push is spread to the neighbours (grow passes) so the shell bulges smoothly over the hair.
    rows: optional mask of the vertices allowed to move."""
    V = np.array(V, float)
    d = V - center
    r = np.linalg.norm(d, axis=1)
    d /= r[:, None]
    ext = np.zeros(len(V))
    for i in range(len(V)):   # a small cone of rays per vertex: thin hair cards slip between single rays
        u = _unit(np.cross(d[i], [0.0, 0.0, 1.0]) if abs(d[i][2]) < 0.9 else np.cross(d[i], [1.0, 0.0, 0.0]))
        w = np.cross(d[i], u)
        for du, dw in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1), (0.7, 0.7), (-0.7, 0.7), (0.7, -0.7), (-0.7, -0.7)):
            di = _unit(d[i] + (u * du + w * dw) * 0.07)
            hit, _, _, _ = bvh.ray_cast(Vector(center + di * 0.6), Vector(-di))
            if hit is not None:
                ext[i] = max(ext[i], np.linalg.norm(np.array(hit) - center) + clear - r[i])
    nb = adjacency(len(V), F)
    for _ in range(grow):
        ext = np.maximum(ext, np.array([ext[n].mean() if len(n) else 0.0 for n in nb]))
    if rows is not None:
        ext[~rows] = 0
    return V + d * ext[:, None]


def build_accessory(base: Base, aid, mats: Mats, hairs=(), bodies=()):
    hb = {"mixamorig:Head": 1.0}
    ze = base.eye_c["l"][2]
    if aid == 4:   # beret
        zb = ze + 0.055
        c, ax, ay = head_section(base, zb, 0.013)
        prof = [(1.0, 0.0), (1.0, 0.010), (1.10, 0.020), (1.24, 0.030), (1.27, 0.040), (1.19, 0.052),
                (1.0, 0.062), (0.72, 0.069), (0.38, 0.073), (0.0, 0.074)]
        V, F, UV = surface_of_revolution(prof, np.array([c[0], c[1] + 0.008, zb]), (ax, ay), 48)
        # tilt to the side
        ang = math.radians(9)
        pc = np.array([c[0], c[1], zb])
        R = np.array([[math.cos(ang), 0, -math.sin(ang)], [0, 1, 0], [math.sin(ang), 0, math.cos(ang)]])
        V = (V - pc) @ R.T + pc
        # stalk
        top = V[-1]
        st = []
        for k in range(8):
            a = 2 * math.pi * k / 8
            st.append(top + np.array([math.cos(a) * 0.003, math.sin(a) * 0.003, 0]))
        for k in range(8):
            a = 2 * math.pi * k / 8
            st.append(top + np.array([math.cos(a) * 0.0025, math.sin(a) * 0.0025, 0.012]))
        off = len(V)
        V = np.concatenate([V, np.array(st)])
        F += [(off + k, off + (k + 1) % 8, off + 8 + (k + 1) % 8, off + 8 + k) for k in range(8)]
        UV += [[(0, 0), (1, 0), (1, 1), (0, 1)]] * 8
        mat = mats.cloth("MAT_Accessory", "wool", (0.55, 0.12, 0.14), 0.95, 4.0, 1.0, sheen=0.5)
        fm = ["MAT_Accessory"] * len(F)
        M = {"MAT_Accessory": mat}
        W = {b: np.full(len(V), hb.get(b, 0.0)) for b in base.bone_names}
        return bl.make_mesh("acc_head_04", V, F, fm, M, uv_per_corner=UV, weights=W, normals=None)
    if aid == 6:   # headband (カチューシャ)
        V0 = base.V
        bvh = bvh_from(V0, [f[0] for f in base.head_faces])
        hv = np.unique([i for f in base.head_faces for i in f[0]])
        hc = V0[hv].mean(0)
        yb = hc[1] - 0.01
        path = []
        for k in range(41):
            a = math.radians(-100 + 200 * k / 40)   # from right side over the top to left side
            d = np.array([math.sin(a), 0, math.cos(a)])
            o = np.array([hc[0], yb, hc[2] - 0.01])
            hit, nrm, _, _ = bvh.ray_cast(Vector(o + d * 0.3), Vector(-d))
            if hit is None:
                continue
            path.append(np.array(hit) + d * 0.017)
        path = np.array(path)
        V, F, UV = [], [], []
        wdt, th = 0.010, 0.0032
        for i, p in enumerate(path):
            t = path[min(i + 1, len(path) - 1)] - path[max(i - 1, 0)]
            t /= np.linalg.norm(t)
            outv = p - np.array([hc[0], yb, hc[2] - 0.01]); outv /= np.linalg.norm(outv)
            side = np.cross(t, outv); side /= np.linalg.norm(side)
            for (sx, sy) in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                V.append(p + side * sx * wdt / 2 + outv * sy * th / 2)
        n = len(path)
        for i in range(n - 1):
            for k in range(4):
                k1 = (k + 1) % 4
                F.append((i * 4 + k, i * 4 + k1, (i + 1) * 4 + k1, (i + 1) * 4 + k))
                UV.append([(k / 4, i / 8), ((k + 1) / 4, i / 8), ((k + 1) / 4, (i + 1) / 8), (k / 4, (i + 1) / 8)])
        V = np.array(V)
        mat = mats.cloth("MAT_Accessory", "velvet", (0.12, 0.12, 0.14), 0.35, 2.0, 0.3)
        W = {b: np.full(len(V), hb.get(b, 0.0)) for b in base.bone_names}
        return bl.make_mesh("acc_head_06", V, F, ["MAT_Accessory"] * len(F), {"MAT_Accessory": mat}, uv_per_corner=UV, weights=W)
    if aid == 5:   # choker
        V0 = base.V
        bvh = bvh_from(V0, [f[0] for f in base.body_faces])
        nb = base.bone("Neck")
        zc = nb["head"][2] + 0.032
        o = np.array([nb["head"][0], nb["head"][1] + 0.005, zc])
        V, F, UV = [], [], []
        segs = 40
        hgt = 0.014
        ring = []
        for k in range(segs):
            a = 2 * math.pi * k / segs
            d = np.array([math.cos(a), math.sin(a), 0])
            hit, nrm, _, _ = bvh.ray_cast(Vector(o + d * 0.2), Vector(-d))
            ring.append(np.array(hit) if hit is not None else o + d * 0.05)
        ring = np.array(ring)
        cc = ring.mean(0)
        for row, (dz, outoff) in enumerate(((-hgt / 2, 0.0012), (-hgt / 2, 0.0035), (hgt / 2, 0.0035), (hgt / 2, 0.0012))):
            for k in range(segs):
                d = ring[k] - cc; d[2] = 0; d /= np.linalg.norm(d)
                V.append(ring[k] + d * outoff + np.array([0, 0, dz]))
        for r in range(3):
            for k in range(segs):
                k1 = (k + 1) % segs
                F.append((r * segs + k, r * segs + k1, (r + 1) * segs + k1, (r + 1) * segs + k))
                UV.append([(k / segs * 8, r / 3), ((k + 1) / segs * 8, r / 3), ((k + 1) / segs * 8, (r + 1) / 3), (k / segs * 8, (r + 1) / 3)])
        fm = ["MAT_Accessory"] * len(F)
        # small metal ring pendant at the front
        front = ring[np.argmin(ring[:, 1])] + np.array([0, -0.004, -hgt / 2 - 0.006])
        off = len(V)
        tor = []
        for i in range(16):
            a = 2 * math.pi * i / 16
            for j in range(6):
                b = 2 * math.pi * j / 6
                rr = 0.0045 + 0.0011 * math.cos(b)
                tor.append(front + np.array([math.cos(a) * rr, -0.0011 * math.sin(b), math.sin(a) * rr]))
        V += tor
        for i in range(16):
            for j in range(6):
                i1, j1 = (i + 1) % 16, (j + 1) % 6
                F.append((off + i * 6 + j, off + i1 * 6 + j, off + i1 * 6 + j1, off + i * 6 + j1))
                UV.append([(0, 0)] * 4); fm.append("MAT_Metal")
        V = np.array(V)
        M = {"MAT_Accessory": mats.cloth("MAT_Accessory", "velvet", (0.05, 0.05, 0.06), 0.55, 2.0, 0.4, sheen=0.8),
             "MAT_Metal": bl.pbr_material("MAT_Metal", base_color=(0.95, 0.80, 0.45), roughness=0.22, metallic=1.0)}
        W = {b: np.zeros(len(V)) for b in base.bone_names}
        W["mixamorig:Neck"][:] = 0.7
        W["mixamorig:Spine2"][:] = 0.3
        return bl.make_mesh("acc_body_05", V, F, fm, M, uv_per_corner=UV, weights=W)
    if aid in (13, 14):   # baseball cap / knit beanie, fitted over every hair style
        from outfit_details import slab, ellipsoid
        cap = aid == 13
        zb = ze + (0.026 if cap else 0.022)
        c, ax, ay = head_section(base, zb, 0.012)
        if cap:
            prof = [(1.0, 0.0), (1.0, 0.014), (0.985, 0.034), (0.94, 0.057), (0.85, 0.077), (0.70, 0.094),
                    (0.48, 0.105), (0.22, 0.110), (0.0, 0.111)]
        else:   # folded cuff, then a slightly slouchy dome
            prof = [(1.0, 0.0), (1.045, 0.004), (1.05, 0.030), (1.0, 0.034), (0.99, 0.050), (0.95, 0.072),
                    (0.86, 0.093), (0.70, 0.110), (0.47, 0.121), (0.22, 0.126), (0.0, 0.127)]
        ctr = np.array([c[0], c[1] + 0.006, zb])
        segs = 48
        V, F, UV = surface_of_revolution(prof, ctr, (ax, ay), segs)
        hc = np.array([c[0], c[1] + 0.006, ze - 0.005])
        if hairs:
            V = push_outside(V, F, hc, objs_bvh(list(hairs)), 0.006)
        fm = ["MAT_Accessory"] * len(F)
        # inner lining: the same shell 3 mm in (open bottom seen from below), joined at the rim
        off = len(V)
        Vin = V[:-segs] - (V[:-segs] - hc) / np.linalg.norm(V[:-segs] - hc, axis=1, keepdims=True) * 0.003
        V = np.concatenate([V, Vin])
        nrow = len(prof) - 1
        for i in range(nrow - 1):
            for j in range(segs):
                j1 = (j + 1) % segs
                F.append((off + i * segs + j, off + (i + 1) * segs + j, off + (i + 1) * segs + j1, off + i * segs + j1))
                UV.append([(0, 0)] * 4); fm.append("MAT_Accessory")
        for j in range(segs):   # rim
            j1 = (j + 1) % segs
            F.append((j, off + j, off + j1, j1)); UV.append([(0, 0)] * 4); fm.append("MAT_Accessory")
        M = {}
        V = list(V)
        if cap:
            M["MAT_Accessory"] = mats.cloth("MAT_Accessory", "cotton", (0.78, 0.16, 0.14), 0.8, 3.0, 0.8, sheen=0.2)
            # brim: a curved plate out of the front half of the rim
            rim = np.array(V[:segs])
            angs = np.linspace(-78, 78, 27)
            nr = 7
            Pg, Ng = np.zeros((len(angs), nr, 3)), np.zeros((len(angs), nr, 3))
            for i, a in enumerate(angs):
                a = math.radians(a)
                d = np.array([math.sin(a), -math.cos(a), 0.0])
                j = int(np.argmax((rim - ctr) @ d))
                p0 = rim[j] + np.array([0, 0, 0.002])
                L = 0.082 * math.cos(a) ** 1.6 + 0.002   # visor: long at the front, tapering off at the sides
                for k in range(nr):
                    t = k / (nr - 1)
                    Pg[i, k] = p0 + d * L * t + np.array([0, 0, -0.014 * t * t - 0.006 * t])
                    Ng[i, k] = _unit(np.array([0, 0, 1.0]) + d * (0.35 * t))
            Vb, Fb = slab(Pg, Ng, np.ones((len(angs), nr), bool), -0.002, 0.002)
            o2 = len(V); V += list(Vb)
            F += [tuple(i + o2 for i in f) for f in Fb]
            UV += [[(0, 0)] * len(f) for f in Fb]; fm += ["MAT_Accessory"] * len(Fb)
            top = np.array(V[segs * nrow])   # crown button
            Vt, Ft = ellipsoid(top + np.array([0, 0, 0.002]), (0.007, 0.007, 0.004), np.eye(3))
        else:
            M["MAT_Accessory"] = mats.cloth("MAT_Accessory", "knit_rib", (0.86, 0.80, 0.68), 0.95, 4.0, 1.2, sheen=0.4)
            top = np.array(V[segs * nrow])   # pompom
            Vt, Ft = ellipsoid(top + np.array([0, 0.006, 0.022]), (0.030, 0.030, 0.027), np.eye(3), nu=20, nv=12)
        o2 = len(V); V += list(Vt)
        F += [tuple(i + o2 for i in f) for f in Ft]
        UV += [[(0, 0)] * len(f) for f in Ft]; fm += ["MAT_Accessory"] * len(Ft)
        V = np.array(V)
        W = {b: np.full(len(V), hb.get(b, 0.0)) for b in base.bone_names}
        return bl.make_mesh(f"acc_head_{aid:02d}", V, F, fm, M, uv_per_corner=UV, weights=W)
    if aid == 16:   # necklace: fine chain dipping onto the chest + a pendant
        from outfit_details import ellipsoid
        bvh = objs_bvh(list(bodies)) if bodies else bvh_from(base.V, [f[0] for f in base.body_faces])
        nb = base.bone("Neck")
        sp = base.bone("Spine2")
        zb_, zf_ = nb["head"][2] + 0.012, nb["head"][2] - 0.075
        o = np.array([nb["head"][0], (nb["head"][1] + sp["head"][1]) / 2, 0.0])
        path = []
        segs = 64
        for k in range(segs):
            a = 2 * math.pi * k / segs   # 0 = front (-Y)
            d = np.array([math.sin(a), -math.cos(a), 0.0])
            z = zb_ + (zf_ - zb_) * (0.5 + 0.5 * math.cos(a)) ** 2
            oz = o + np.array([0, 0, z])
            hit, nrm, _, _ = bvh.ray_cast(Vector(oz + d * 0.3), Vector(-d))
            p = np.array(hit) if hit is not None else oz + d * 0.06
            path.append(p + d * 0.0025)
        path = np.array(path)
        # smooth the loop a little (rays across collar bones / fabric folds)
        for _ in range(4):
            path = 0.5 * path + 0.25 * (np.roll(path, 1, 0) + np.roll(path, -1, 0))
        V, F, UV, fm = [], [], [], []
        k6 = 6
        for i in range(segs):
            t = _unit(path[(i + 1) % segs] - path[i - 1])
            a_ = _unit(np.cross(t, [0, 0, 1.0])); b_ = np.cross(t, a_)
            for j in range(k6):
                ph = 2 * math.pi * j / k6
                V.append(path[i] + (a_ * math.cos(ph) + b_ * math.sin(ph)) * 0.0011)
        for i in range(segs):
            i1 = (i + 1) % segs
            for j in range(k6):
                j1 = (j + 1) % k6
                F.append((i * k6 + j, i * k6 + j1, i1 * k6 + j1, i1 * k6 + j)); UV.append([(0, 0)] * 4); fm.append("MAT_Metal")
        front = path[0]
        nf = _unit(np.array([0, -1.0, 0.25]))
        fr = np.array([[1.0, 0, 0], _unit(np.cross(nf, [1.0, 0, 0])), nf])
        for c_, ax_, m_ in ((front + nf * 0.002 - fr[1] * 0.003, (0.0022, 0.0022, 0.0022), "MAT_Metal"),          # bail
                            (front + nf * 0.003 - fr[1] * 0.012, (0.0065, 0.0085, 0.0035), "MAT_Accessory")):   # stone
            Ve, Fe = ellipsoid(c_, ax_, fr, nu=16, nv=8)
            o2 = len(V); V += list(Ve)
            F += [tuple(i + o2 for i in f) for f in Fe]; UV += [[(0, 0)] * len(f) for f in Fe]; fm += [m_] * len(Fe)
        V = np.array(V)
        M = {"MAT_Metal": bl.pbr_material("MAT_Metal", base_color=(0.95, 0.80, 0.45), roughness=0.2, metallic=1.0),
             "MAT_Accessory": bl.pbr_material("MAT_Accessory", base_color=(0.30, 0.55, 0.85), roughness=0.08, coat=1.0, specular=1.0)}
        W = {b: np.zeros(len(V)) for b in base.bone_names}
        wn = np.clip((V[:, 2] - (zf_ + 0.02)) / (zb_ - zf_ - 0.02), 0, 1) * 0.8
        W["mixamorig:Neck"][:] = wn
        W["mixamorig:Spine2"][:] = 1 - wn
        return bl.make_mesh("acc_body_16", V, F, fm, M, uv_per_corner=UV, weights=W)
    if aid in (7, 15):   # glasses / sunglasses
        shade = aid == 15
        V0 = base.V
        hv = np.unique([i for f in base.head_faces for i in f[0]])
        bvh = bvh_from(V0, [f[0] for f in base.head_faces])
        cl, cr = base.eye_c["l"], base.eye_c["r"]
        # cornea front y
        yf = min(cl[1], cr[1]) - 0.0165 - 0.011
        V, F, UV, fm = [], [], [], []
        def tube(path, rad, mat, closed=False, nside=6):
            nonlocal V, F, UV, fm
            base_i = len(V)
            n = len(path)
            for i in range(n):
                t = path[(i + 1) % n] - path[i - 1] if closed else path[min(i + 1, n - 1)] - path[max(i - 1, 0)]
                t /= np.linalg.norm(t) + 1e-9
                a = np.cross(t, [0, 0, 1.0]);
                if np.linalg.norm(a) < 1e-3:
                    a = np.cross(t, [1.0, 0, 0])
                a /= np.linalg.norm(a)
                b = np.cross(t, a)
                for k in range(nside):
                    ang = 2 * math.pi * k / nside
                    V.append(path[i] + (a * math.cos(ang) * 1.6 + b * math.sin(ang)) * rad)
            rng_ = n if closed else n - 1
            for i in range(rng_):
                i1 = (i + 1) % n
                for k in range(nside):
                    k1 = (k + 1) % nside
                    F.append((base_i + i * nside + k, base_i + i * nside + k1, base_i + i1 * nside + k1, base_i + i1 * nside + k))
                    UV.append([(0, 0)] * 4); fm.append(mat)
        rims = []
        for s, c in (("l", cl), ("r", cr)):
            sx = 1 if s == "l" else -1
            cx = c[0] + sx * 0.003
            pts = []
            for k in range(36):
                a = 2 * math.pi * k / 36
                # rounded rectangle via superellipse
                ca, sa = math.cos(a), math.sin(a)
                rx, rz = (0.028, 0.021) if shade else (0.025, 0.0175)
                px = rx * np.sign(ca) * abs(ca) ** 0.6
                pz = rz * np.sign(sa) * abs(sa) ** 0.7
                yy = yf + 0.004 * (sx * px / 0.025 > 0.6) * (sx * px / 0.025 - 0.6) * 2.5  # slight wrap
                pts.append(np.array([cx + px, yy, c[2] - 0.002 + pz]))
            pts = np.array(pts)
            rims.append(pts)
            tube(pts, 0.0017 if shade else 0.0012, "MAT_Accessory", closed=True)
            # lens
            off = len(V)
            V.append(pts.mean(0) + np.array([0, -0.0008, 0]))
            V += list(pts + np.array([0, 0.0002, 0]))
            for k in range(36):
                F.append((off, off + 1 + k, off + 1 + (k + 1) % 36)); UV.append([(0, 0)] * 3); fm.append("MAT_Shade" if shade else "MAT_Lens")
        # bridge
        il = rims[0][np.argmin(rims[0][:, 0])]
        ir = rims[1][np.argmax(rims[1][:, 0])]
        br = np.array([il + (ir - il) * t + np.array([0, -0.002 * math.sin(math.pi * t), 0.004 * math.sin(math.pi * t)]) for t in np.linspace(0, 1, 8)])
        tube(br, 0.0011, "MAT_Accessory")
        # temples to ears
        for k, rim in enumerate(rims):
            sx = 1 if k == 0 else -1
            hinge = rim[np.argmax(rim[:, 0] * sx)]
            path = [hinge]
            for t in np.linspace(0.05, 1, 10):
                y = hinge[1] + t * 0.105
                z = hinge[2] - 0.004 * t
                hit, nrm, _, _ = bvh.ray_cast(Vector((sx * 0.3, y, z)), Vector((-sx, 0, 0)))
                x = (hit[0] + sx * 0.004) if hit is not None else hinge[0]
                x = sx * max(abs(x), abs(hinge[0]) - 0.002)
                path.append(np.array([x, y, z - (0.012 * max(0, t - 0.85) / 0.15)]))
            tube(np.array(path), 0.0011, "MAT_Accessory")
        V = np.array(V)
        if shade:   # opaque dark lenses (MAT_Lens is forced see-through by the app)
            M = {"MAT_Accessory": bl.pbr_material("MAT_Accessory", base_color=(0.03, 0.03, 0.035), roughness=0.2, coat=0.8),
                 "MAT_Shade": bl.pbr_material("MAT_Shade", base_color=(0.015, 0.02, 0.025), roughness=0.3, specular=0.3)}
        else:
            M = {"MAT_Accessory": bl.pbr_material("MAT_Accessory", base_color=(0.15, 0.10, 0.07), roughness=0.25, coat=0.5),
                 "MAT_Lens": bl.pbr_material("MAT_Lens", base_color=(0.9, 0.95, 1.0), roughness=0.02, alpha=0.12, specular=1.0)}
        W = {b: np.full(len(V), hb.get(b, 0.0)) for b in base.bone_names}
        return bl.make_mesh(f"acc_face_{aid:02d}", V, F, fm, M, uv_per_corner=UV, weights=W)
    raise ValueError(aid)


# ============================================================== ANIMATIONS
def build_actions(arm, chibi=False):
    """Bake the motion clips of clips.py (shared by every style; patch_clips.py re-writes them without Blender)."""
    import bpy
    sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "asset_pipeline"))
    from clips import FPS, clip_keys
    arm.animation_data_create()
    bpy.context.scene.render.fps = FPS
    actions = {}
    for name, keys in clip_keys(chibi).items():
        arm.animation_data.action = None
        for f, pose, hips_loc in keys:
            bl.keyframe_pose(arm, None, f + 1, pose, hips_loc=hips_loc)
        arm.animation_data.action.name = name
        arm.animation_data.action.use_fake_user = True
        actions[name] = arm.animation_data.action
    arm.animation_data.action = actions["idle"]
    return actions


# ============================================================== stage 2
def finalize_skin(obj, part, size, face):
    me = obj.data
    names = [m.name for m in me.materials]
    mask = np.array([names[p.material_index].startswith("MAT_Skin") for p in me.polygons])
    tmp = duplicate_faces_obj(obj, mask, f"__bake_{part}")
    tmp.modifiers.clear()
    imgs = skin_bake(tmp, part, None, size, face=face)
    bpy.data.objects.remove(tmp)
    mat = bl.pbr_material("MAT_Skin", base_color=DEFAULT_SKIN, albedo=imgs["albedo"], normal=imgs["normal"],
                          normal_strength=1.0, roughness=0.5, roughness_img=imgs["orm"])
    for i, m in enumerate(me.materials):
        if m.name.startswith("MAT_Skin"):
            me.materials[i] = mat
    return imgs


def render_thumb(obj_names, path, target, dist, angle=20, res=256):
    sc = bpy.context.scene
    keep = {o.name: o.hide_render for o in bpy.data.objects}
    for o in bpy.data.objects:
        if o.type == "MESH":
            o.hide_render = o.name not in obj_names
    cam = bpy.data.objects.get("__thumbcam")
    if cam is None:
        cd = bpy.data.cameras.new("__thumbcam"); cd.lens = 70
        cam = bl.link(bpy.data.objects.new("__thumbcam", cd))
        w = bpy.data.worlds.new("__thumbworld"); w.use_nodes = True
        w.node_tree.nodes["Background"].inputs[0].default_value = (0.86, 0.88, 0.92, 1)
        w.node_tree.nodes["Background"].inputs[1].default_value = 0.9
        sc.world = w
        for n, loc, en in (("__k", (-1.0, -2.0, 2.2), 160), ("__r", (1.4, 1.4, 2.0), 110)):
            L = bpy.data.lights.new(n, "AREA"); L.energy = en; L.size = 1.5
            lo = bl.link(bpy.data.objects.new(n, L)); lo.location = loc
            lo.rotation_euler = (Vector((0, 0, 1.2)) - lo.location).to_track_quat("-Z", "Y").to_euler()
    sc.camera = cam
    t = Vector(target)
    cam.location = t + Vector((math.sin(math.radians(angle)) * dist, -math.cos(math.radians(angle)) * dist, 0.02 * dist))
    cam.rotation_euler = (t - cam.location).to_track_quat("-Z", "Y").to_euler()
    sc.render.resolution_x = sc.render.resolution_y = res
    sc.render.film_transparent = False
    sc.view_settings.view_transform = "AgX"
    sc.cycles.samples = 24
    sc.cycles.use_denoising = True
    sc.render.image_settings.file_format = "WEBP"
    sc.render.image_settings.quality = 82
    sc.render.filepath = path
    bpy.ops.render.render(write_still=True)
    for o in bpy.data.objects:
        if o.name in keep:
            o.hide_render = keep[o.name]


# body file id -> outfit (outfits.py) of the later semi-real bodies
NEW_BODIES = {10: 5, 11: 8, 12: 9}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--size", type=int, default=1024)
    ap.add_argument("--stage1-only", action="store_true")
    ap.add_argument("--no-draco", action="store_true")
    ap.add_argument("--parts", default="", help="comma list (e.g. body_10,acc_head_13): export only these, no base_rig")
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    args = ap.parse_args(argv)
    parts = [p for p in args.parts.split(",") if p]
    os.makedirs(args.out, exist_ok=True)
    os.makedirs(os.path.join(args.out, "thumbs"), exist_ok=True)
    bl.reset_scene()
    base = Base()
    arm = bl.build_armature(base.bones, "Armature")
    mats = Mats()
    built = {}
    for fid in (1, 2):
        obj, skin_mask, Vf = build_face(base, fid, mats, args.out, args.size)
        built[f"face_{fid:02d}"] = obj
    for bid in (3, 4):
        obj, skin_mask = build_body(base, bid, mats)
        built[f"body_{bid:02d}"] = obj
    for key, bid in NEW_BODIES.items():
        if not parts or f"body_{key:02d}" in parts:
            obj, skin_mask = build_body(base, bid, mats)
            obj.name = f"body_{key:02d}"
            built[obj.name] = obj
    built["hair_08"] = build_hair(base, 8, "bob", np.random.default_rng(8))
    built["hair_09"] = build_hair(base, 9, "long", np.random.default_rng(9))
    hairs = (built["hair_08"], built["hair_09"])
    bodies = [o for k, o in built.items() if k.startswith("body")]
    for aid, kind in ((4, "head"), (6, "head"), (5, "body"), (7, "face"),
                      (13, "head"), (14, "head"), (15, "face"), (16, "body")):
        k = f"acc_{kind}_{aid:02d}"
        if aid < 13 or not parts or k in parts:
            built[k] = build_accessory(base, aid, mats, hairs=hairs, bodies=bodies)
    for o in built.values():
        o.parent = arm
        mod = o.modifiers.new("Armature", "ARMATURE")
        mod.object = arm
    if args.stage1_only:
        bpy.ops.wm.save_as_mainfile(filepath=os.path.join(args.out, "_stage1.blend"))
        return
    export = parts or list(built)
    # parts the thumbnails show with the exported ones
    need = set(export) | ({"face_01", "body_03", "hair_08"} if parts else set())
    # ---- skin textures
    for k in [k for k in built if k.startswith(("face", "body")) and k in need]:
        finalize_skin(built[k], k, args.size, face=k.startswith("face"))
        print(f"[bake] skin {k}")
    # ---- vertex AO (each part with sensible occluders)
    occl = {"face_01": [], "face_02": [], "hair_08": ["face_01"], "hair_09": ["face_01", "body_03"]}
    for k, o in built.items():
        if k not in need:
            continue
        oth = [built[x] for x in occl.get(k, ["face_01"] if k.startswith("body") else [])]
        ao = bl.bake_vertex_ao(o, others=oth, samples=40, distance=0.10 if k.startswith("hair") else 0.12)
        lift = 0.55 if k.startswith("hair") else 0.42
        apply_ao(o, ao, lift=lift)
        print(f"[bake] AO {k}")
    # ---- animations on the rig
    actions = build_actions(arm)
    # ---- thumbnails
    head_t = (0, 0, base.eye_c["l"][2] - 0.01)
    for k in export:
        if k.startswith("face"):
            names, tgt, dist = [k], head_t, 0.62
        elif k.startswith("body"):
            names, tgt, dist = [k, "face_01"], (0, 0, 0.82), 3.4
        elif k.startswith("hair"):
            names, tgt, dist = [k, "face_01"], (0, 0, head_t[2] - (0.07 if k == "hair_09" else 0.0)), 0.8 if k == "hair_08" else 1.05
        elif k.startswith("acc_body"):
            dz = 0.03 if k == "acc_body_05" else -0.01
            names, tgt, dist = [k, "face_01", "body_03"], (0, 0, base.bone("Neck")["head"][2] + dz), 0.55
        else:
            names, tgt, dist = [k, "face_01", "hair_08"], head_t, 0.75
        render_thumb(names, os.path.join(args.out, "thumbs", f"{k}.webp"), tgt, dist)
    # ---- export
    arm.animation_data.action = None
    for pb in arm.pose.bones:
        pb.rotation_quaternion = (1, 0, 0, 0); pb.location = (0, 0, 0)
    if not parts:
        bl.export_glb(os.path.join(args.out, "base_rig.glb"), [arm], animations=True, draco=False)
    for k in export:
        o = built[k]
        bl.export_glb(os.path.join(args.out, f"{k}.glb"), [o, arm], animations=False, draco=not args.no_draco)
        print(f"[export] {k}.glb {os.path.getsize(os.path.join(args.out, f'{k}.glb')) / 1024:.0f} KB")
    # ---- metadata for the catalog
    tris = {}
    for k in export:
        o = built[k]
        tris[k] = sum(len(p.vertices) - 2 for p in o.data.polygons)
    json.dump(dict(z_cut=float(base.z_cut), tris=tris, height=float(base.V[base.bm.groups["body"], 2].max()),
                   faces={k: v["label"] for k, v in FACES.items()}),
              open(os.path.join(args.out, "_build_meta.json"), "w"), ensure_ascii=False, indent=1)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(args.out, "_final.blend"))
    print("[done]")


if __name__ == "__main__":
    main()
