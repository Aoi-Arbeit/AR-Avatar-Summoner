"""Details added on the finished body mesh of the later outfits (outfits.py), in both pipelines:

  sailor(obj, bones)     sailor collar (square flap on the back, lapels down to the V) + scarf bow at the V
  tracksuit(obj, bones)  zip down the front, stand collar, white stripes down the sleeves and trouser legs
  overalls(obj, bones)   shoulder straps over to the back waistband + two buttons on the bib

They are built on the body as it finally is (after the chibi re-proportioning / smoothing), by casting rays on
the garment surface, so they fit any proportions. Every new vertex copies the bone weights (and vertex colour)
of the nearest body vertex, so the details move with the cloth under them. Everything is a closed volume:
the toon material draws front faces only.
Sizes are given relative to the torso length L (neck - hips): the same code fits the adult and the chibi.
Coordinates: Blender metres, Z up, the character faces -Y (left = +X).
"""
from __future__ import annotations

import math
import re

import bmesh
import mathutils
import mathutils.kdtree
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

import bl

P = "mixamorig:"
L_ADULT = 0.51   # neck - hips of the adult base: the sizes below were set at that scale


def _base(name):
    return re.sub(r"\.\d+$", "", name)


def _norm(v):
    v = np.asarray(v, float)
    return v / (np.linalg.norm(v) + 1e-12)


class Detailer:
    """Adds closed meshes to `obj` (bmesh), weights / colours copied from the nearest original vertex."""

    def __init__(self, obj, bones):
        self.obj, self.me = obj, obj.data
        self.bones = bones
        self.bm = bmesh.new()
        self.bm.from_mesh(self.me)
        self.bm.verts.ensure_lookup_table()
        self.bm.faces.ensure_lookup_table()
        self.deform = self.bm.verts.layers.deform.verify()
        self.vcol = list(self.bm.verts.layers.float_color.values()) + list(self.bm.verts.layers.color.values())
        self.lcol = list(self.bm.loops.layers.float_color.values()) + list(self.bm.loops.layers.color.values())
        self.uvs = list(self.bm.loops.layers.uv.values())
        self.orig = list(self.bm.verts)
        self.kd = mathutils.kdtree.KDTree(len(self.orig))
        for i, v in enumerate(self.orig):
            self.kd.insert(v.co, i)
        self.kd.balance()
        self.new_faces = []
        b = lambda n: np.array(bones[P + n]["head"], float)
        self.neck, self.hips, self.sp2 = b("Neck"), b("Hips"), b("Spine2")
        self.L = float(self.neck[2] - self.hips[2])
        self.s = self.L / L_ADULT

    # ------------------------------------------------------------ materials / surfaces
    def mat(self, name, color=None, roughness=0.6, metallic=0.0):
        """index of the material `name` on the mesh; created (plain PBR, own colour) when missing"""
        for i, m in enumerate(self.me.materials):
            if m and _base(m.name) == name:
                return i
        self.me.materials.append(bl.pbr_material(name, base_color=color, roughness=roughness, metallic=metallic))
        return len(self.me.materials) - 1

    def bvh(self, names):
        """BVH of the faces whose material is one of `names` (original faces only)"""
        ok = {i for i, m in enumerate(self.me.materials) if m and _base(m.name) in names}
        V = [v.co.copy() for v in self.orig]
        F = [[v.index for v in f.verts] for f in self.bm.faces if f.material_index in ok]
        return BVHTree.FromPolygons(V, F)

    def verts_of(self, names):
        ok = {i for i, m in enumerate(self.me.materials) if m and _base(m.name) in names}
        idx = {v.index for f in self.bm.faces if f.material_index in ok for v in f.verts}
        return np.array([tuple(self.orig[i].co) for i in sorted(idx)]) if idx else np.zeros((0, 3))

    @staticmethod
    def cast(bvh, origin, direction):
        hit, nrm, _, _ = bvh.ray_cast(Vector(tuple(origin)), Vector(tuple(_norm(direction))))
        if hit is None:
            return None, None
        n = _norm(np.array(nrm))
        if n @ _norm(direction) > 0:   # facing away from the ray: flip (winding of the garment shell)
            n = -n
        return np.array(hit), n

    # ------------------------------------------------------------ geometry
    def add(self, V, F, mat):
        vs = []
        for p in V:
            v = self.bm.verts.new(tuple(p))
            _, i, _ = self.kd.find(Vector(tuple(p)))
            ref = self.orig[i]
            for g, w in ref[self.deform].items():
                v[self.deform][g] = w
            for layer in self.vcol:
                v[layer] = ref[layer]
            vs.append(v)
        for f in F:
            try:
                face = self.bm.faces.new([vs[i] for i in f])
            except ValueError:   # duplicate face
                continue
            face.material_index = mat
            face.smooth = True
            for lp in face.loops:
                co = lp.vert.co
                for layer in self.uvs:
                    lp[layer].uv = ((co.x + co.y) / (0.05 * self.s), co.z / (0.05 * self.s))
                ref_loops = self.orig[self.kd.find(co)[1]].link_loops
                for layer in self.lcol:
                    if ref_loops:
                        lp[layer] = ref_loops[0][layer]
            self.new_faces.append(face)

    def finish(self, label):
        bmesh.ops.recalc_face_normals(self.bm, faces=self.new_faces)
        self.bm.to_mesh(self.me)
        self.bm.free()
        self.me.update()
        print(f"[details] {self.obj.name}: {label} ({len(self.new_faces)} faces)")


def slab(Pg, Ng, mask, t0, t1):
    """Closed slab over the masked cells of a surface grid: layers at offsets t0 / t1 along the normals,
    joined along the outline. Pg, Ng: (n, m, 3); mask: (n, m) per grid point (a cell needs all 4 corners)."""
    n, m = mask.shape
    cells = [(i, j) for i in range(n - 1) for j in range(m - 1)
             if mask[i, j] and mask[i + 1, j] and mask[i + 1, j + 1] and mask[i, j + 1]]
    vid = {}
    V = []

    def v(i, j, layer):
        k = (i, j, layer)
        if k not in vid:
            vid[k] = len(V)
            V.append(Pg[i, j] + Ng[i, j] * (t1 if layer else t0))
        return vid[k]
    F = []
    edges = {}
    for i, j in cells:
        q = [(i, j), (i, j + 1), (i + 1, j + 1), (i + 1, j)]
        F.append(tuple(v(a, b, 1) for a, b in q))
        F.append(tuple(v(a, b, 0) for a, b in reversed(q)))
        for k in range(4):
            e = (q[k], q[(k + 1) % 4])
            key = tuple(sorted(e))
            edges[key] = None if key in edges else e
    for e in edges.values():
        if e is None:
            continue
        (a, b), (c, d) = e
        F.append((v(a, b, 1), v(a, b, 0), v(c, d, 0), v(c, d, 1)))
    return np.array(V), F


def ribbon(path, normals, width, t0, t1):
    """Closed flat strip along a surface path (points + outward normals), `width` across."""
    path, normals = np.asarray(path), np.asarray(normals)
    n = len(path)
    Pg = np.zeros((n, 3, 3))
    Ng = np.zeros((n, 3, 3))
    for i in range(n):
        t = _norm(path[min(i + 1, n - 1)] - path[max(i - 1, 0)])
        side = _norm(np.cross(normals[i], t))
        for j, u in enumerate((-0.5, 0.0, 0.5)):
            Pg[i, j] = path[i] + side * u * width
            Ng[i, j] = normals[i]
    return slab(Pg, Ng, np.ones((n, 3), bool), t0, t1)


def tube(path, r, flat=1.0, up=(0, -1.0, 0), k=8):
    """closed tube along a polyline (ellipse r × r·flat, the flat axis along `up` projected off the path)"""
    path = np.asarray(path, float)
    n = len(path)
    V, F = [], []
    for i in range(n):
        t = _norm(path[min(i + 1, n - 1)] - path[max(i - 1, 0)])
        a = _norm(np.cross(t, up))
        b = np.cross(a, t)
        for j in range(k):
            ph = 2 * math.pi * j / k
            V.append(path[i] + a * math.cos(ph) * r + b * math.sin(ph) * r * flat)
    for i in range(n - 1):
        for j in range(k):
            j1 = (j + 1) % k
            F.append((i * k + j, i * k + j1, (i + 1) * k + j1, (i + 1) * k + j))
    for row, sgn in ((0, -1), (n - 1, 1)):
        c = len(V)
        V.append(path[row])
        for j in range(k):
            j1 = (j + 1) % k
            F.append((c, row * k + j1, row * k + j) if sgn < 0 else (c, row * k + j, row * k + j1))
    return np.array(V), F


def ellipsoid(c, axes, frame, nu=14, nv=8):
    V, F = [], []
    for i in range(nv + 1):
        la = -math.pi / 2 + math.pi * i / nv
        for j in range(nu):
            lo = 2 * math.pi * j / nu
            d = np.array([math.cos(la) * math.cos(lo), math.cos(la) * math.sin(lo), math.sin(la)])
            V.append(c + (d * np.asarray(axes)) @ frame)
    for i in range(nv):
        for j in range(nu):
            j1 = (j + 1) % nu
            F.append((i * nu + j, i * nu + j1, (i + 1) * nu + j1, (i + 1) * nu + j))
    return np.array(V), F


def _arc_hits(D, bvh, x, center_yz, thetas):
    """rays in the plane x = const, from outside towards (y, z) = center_yz, at angles θ
    (0 = from above, + = from the back, − = from the front). Returns [(θ, point, normal)]."""
    out = []
    for th in thetas:
        d = np.array([0.0, math.sin(th), math.cos(th)])
        o = np.array([x, center_yz[0], center_yz[1]]) + d * 2.0 * D.L
        p, nn = D.cast(bvh, o, -d)
        out.append((th, p, nn))
    return out


# ================================================================ sailor uniform
def sailor(obj, bones):
    D = Detailer(obj, bones)
    L, s = D.L, D.s
    top_i = D.mat("MAT_Top")                       # the white line on the collar (follows top_color)
    collar_i = D.mat("MAT_Bottom")                 # navy like the skirt (follows bottom_color)
    scarf_i = D.mat("MAT_Scarf", (0.80, 0.10, 0.14), roughness=0.55)
    bvh = D.bvh({"MAT_Top"})
    arm_x = abs(bones[P + "LeftArm"]["head"][0] - D.neck[0])
    z_neck = D.neck[2]
    z_v = z_neck - 0.30 * L                          # V tip
    z_back = z_neck - 0.34 * L                       # bottom edge of the square back flap
    r_open = 0.12 * L                                # V half-width at the neck
    band = 0.15 * L                                  # lapel width
    W = min(0.85 * arm_x, r_open + band)             # half-width of the back flap
    xo = lambda z: r_open * float(np.clip((z - z_v) / (z_neck - z_v), 0, 1))
    xs = np.linspace(-W, W, 41)
    ths = np.radians(np.linspace(-150, 170, 109))
    n, m = len(xs), len(ths)
    Pg, Ng = np.zeros((n, m, 3)), np.zeros((n, m, 3))
    mask = np.zeros((n, m), bool)
    for i, x in enumerate(xs):
        for j, (th, p, nn) in enumerate(_arc_hits(D, bvh, x, (D.sp2[1], D.sp2[2]), ths)):
            if p is None:
                continue
            Pg[i, j], Ng[i, j] = p, nn
            if th < 0 and p[1] < D.neck[1]:      # front: lapel band beside the V
                mask[i, j] = p[2] >= z_v and xo(p[2]) <= abs(x) <= xo(p[2]) + band
            else:
                mask[i, j] = p[2] >= z_back
    t_top = 0.0040 * s
    V, F = slab(Pg, Ng, mask, -0.0005 * s, t_top)
    D.add(V, F, collar_i)
    # white line a quarter band inside the outer edge: up the lapel, over the shoulder, across the back
    inset = 0.25 * band
    for sx in (-1, 1):
        path, nrm = [], []
        for z in np.linspace(z_v + 0.03 * L, z_neck - 0.01 * L, 14):          # lapel (follows the V)
            x = sx * (xo(z) + band - inset)
            p, nn = D.cast(bvh, np.array([x, D.neck[1] - 2 * L, z]), np.array([0, 1.0, 0]))
            if p is not None:
                path.append(p); nrm.append(nn)
        xl = sx * (W - inset)
        for th, p, nn in _arc_hits(D, bvh, xl, (D.sp2[1], D.sp2[2]), np.radians(np.linspace(-60, 175, 50))):
            if p is not None and (p[1] >= D.neck[1] or th >= 0) and p[2] >= z_back + inset:   # shoulder → back
                if not path or p[2] > z_back + inset:
                    path.append(p); nrm.append(nn)
        for x in np.linspace(xl, 0.0, 10)[1:]:                                  # along the bottom of the flap
            p, nn = D.cast(bvh, np.array([x, D.neck[1] + 2 * L, z_back + inset]), np.array([0, -1.0, 0]))
            if p is not None:
                path.append(p); nrm.append(nn)
        if len(path) > 2:
            V, F = ribbon(np.array(path) + np.array(nrm) * t_top, nrm, 0.10 * band, -0.0003 * s, 0.0009 * s)
            D.add(V, F, top_i)
    # scarf bow at the V tip
    p, nn = D.cast(bvh, np.array([0.0, D.neck[1] - 2 * L, z_v + 0.015 * L]), np.array([0, 1.0, 0]))
    if p is not None:
        c = p + nn * 0.012 * s
        u = np.array([1.0, 0, 0])
        w = _norm(np.cross(nn, u))           # up along the chest
        fr = np.array([u, w, nn])
        V, F = ellipsoid(c, np.array([0.020, 0.014, 0.010]) * s, fr)
        D.add(V, F, scarf_i)
        for sx in (-1, 1):                    # two loops of the bow
            V, F = ellipsoid(c + u * sx * 0.032 * s + w * 0.004 * s, np.array([0.030, 0.019, 0.008]) * s,
                             np.array([_norm(u * sx * 0.95 + w * 0.3), w, nn]))
            D.add(V, F, scarf_i)
        for sx in (-1, 1):                    # two tails hanging down
            path = [c + (u * sx * (0.006 + 0.020 * t) - w * (0.006 + 0.075 * t)) * s + nn * (-0.004 * t * s)
                    for t in np.linspace(0, 1, 8)]
            V, F = tube(path, 0.010 * s, flat=0.35, up=nn)
            D.add(V, F, scarf_i)
    D.finish("sailor collar + scarf")


# ================================================================ tracksuit
def tracksuit(obj, bones):
    D = Detailer(obj, bones)
    L, s = D.L, D.s
    top_i = D.mat("MAT_Top")
    zip_i = D.mat("MAT_Zip", (0.86, 0.86, 0.88), roughness=0.3, metallic=0.6)
    stripe_i = D.mat("MAT_Stripe", (0.96, 0.96, 0.96), roughness=0.7)
    btop = D.bvh({"MAT_Top"})
    bbot = D.bvh({"MAT_Bottom"})
    T = D.verts_of({"MAT_Top"})
    B = D.verts_of({"MAT_Bottom"})
    # --- zip: front centre from the hem up to the neckline
    mid = T[np.abs(T[:, 0]) < 0.02 * L]
    z0, z1 = mid[:, 2].min() + 0.02 * L, mid[:, 2].max() - 0.015 * L
    path = []
    for z in np.linspace(z0, z1, 24):
        p, nn = D.cast(btop, np.array([0.0, D.neck[1] - 2 * L, z]), np.array([0, 1.0, 0]))
        if p is not None and p[1] < D.neck[1]:
            path.append(p + nn * 0.0020 * s)
    if len(path) > 2:
        V, F = tube(path, 0.0042 * s, flat=0.45)
        D.add(V, F, zip_i)
        top = path[-1]
        V, F = ellipsoid(top - np.array([0, 0, 0.012 * L]) + np.array([0, -0.003 * s, 0]),
                         np.array([0.004, 0.002, 0.009]) * s, np.eye(3))
        D.add(V, F, zip_i)
    # --- stand collar: an upright band round the neckline
    zc = z1 - 0.005 * L
    ring = []
    for a in np.linspace(0, 2 * math.pi, 40, endpoint=False):
        d = np.array([math.sin(a), -math.cos(a), 0.0])
        p, nn = D.cast(btop, np.array([D.neck[0], D.neck[1], zc]) + d * 2 * L, -d)
        ring.append(p if p is not None else np.array([D.neck[0], D.neck[1], zc]) + d * 0.1 * L)
    ring = np.array(ring)
    c = ring.mean(0)
    K = 8
    V, F = [], []
    for i, q in enumerate(ring):
        o = _norm(np.array([q[0] - c[0], q[1] - c[1], 0.0]))
        for j in range(K):
            ph = 2 * math.pi * j / K
            V.append(q + o * (0.004 * s + 0.004 * s * math.cos(ph)) + np.array([0, 0, 0.022 * L]) * (0.5 + 0.5 * math.sin(ph)))
    nr = len(ring)
    for i in range(nr):
        for j in range(K):
            i1, j1 = (i + 1) % nr, (j + 1) % K
            F.append((i * K + j, i * K + j1, i1 * K + j1, i1 * K + j))
    D.add(np.array(V), F, top_i)
    # --- stripes down the outside of the trouser legs
    for sx in (-1, 1):
        leg = B[B[:, 0] * sx > 0.02 * L]
        za, zb = leg[:, 2].max() - 0.03 * L, leg[:, 2].min() + 0.025 * L
        zs, ys = [], []
        for z in np.linspace(za, zb, 40):
            row = leg[np.abs(leg[:, 2] - z) < 0.02 * L]
            if len(row):
                zs.append(z); ys.append(row[:, 1].mean())
        # the row centres jitter with the mesh: smooth them so the stripe runs straight down the leg
        ys = np.convolve(np.pad(ys, 4, mode="edge"), np.ones(9) / 9, mode="valid") if len(ys) > 2 else ys
        path, nrm = [], []
        for z, y in zip(zs, ys):
            p, nn = D.cast(bbot, np.array([sx * 2 * L, y, z]), np.array([-sx, 0, 0.0]))
            if p is not None:
                path.append(p); nrm.append(nn)
        if len(path) > 2:
            V, F = ribbon(path, nrm, 0.022 * s, -0.0004 * s, 0.0022 * s)
            D.add(V, F, stripe_i)
    # --- stripes along the top of the sleeves (shoulder → wrist)
    for side, sx in (("Left", 1), ("Right", -1)):
        a0 = np.array(bones[P + side + "Arm"]["head"]); a1 = np.array(bones[P + side + "ForeArm"]["head"])
        a2 = np.array(bones[P + side + "Hand"]["head"])
        path, nrm = [], []
        for t in np.linspace(0.12, 1.93, 40):
            q = a0 + (a1 - a0) * t if t <= 1 else a1 + (a2 - a1) * (t - 1)
            dirb = _norm(a1 - a0 if t <= 1 else a2 - a1)
            out = np.array([sx, 0.0, 1.0])
            out = _norm(out - (out @ dirb) * dirb)
            p, nn = D.cast(btop, q + out * 2 * L, -out)
            if p is not None:
                path.append(p); nrm.append(nn)
        if len(path) > 2:
            V, F = ribbon(path, nrm, 0.020 * s, -0.0004 * s, 0.0022 * s)
            D.add(V, F, stripe_i)
    D.finish("tracksuit zip / collar / stripes")


# ================================================================ overalls
def overalls(obj, bones):
    D = Detailer(obj, bones)
    L, s = D.L, D.s
    bot_i = D.mat("MAT_Bottom")
    metal_i = D.mat("MAT_Metal", (0.92, 0.74, 0.36), roughness=0.3, metallic=1.0)
    bvh = D.bvh({"MAT_Top", "MAT_Bottom"})
    B = D.verts_of({"MAT_Bottom"})
    front_b = B[B[:, 1] < D.sp2[1]]
    z_bib = front_b[:, 2].max()                      # top edge of the bib
    bib_row = front_b[np.abs(front_b[:, 2] - (z_bib - 0.03 * L)) < 0.02 * L]
    half = np.abs(bib_row[:, 0]).max() if len(bib_row) else 0.1 * L
    back_b = B[B[:, 1] > D.sp2[1]]
    # hem binding round the bib (up one side, across the top, down the other) and the waistline
    side = front_b[np.abs(front_b[:, 0]) > half + 0.04 * L]
    z_w = np.percentile(side[:, 2], 98) if len(side) else D.hips[2] + 0.1 * L
    path, nrm = [], []
    corners = [(-half, z_w), (-half, z_bib), (half, z_bib), (half, z_w)]
    for (xa, za), (xb, zb) in zip(corners[:-1], corners[1:]):
        for t in np.linspace(0, 1, 16)[(1 if path else 0):]:
            x, z = xa + (xb - xa) * t, za + (zb - za) * t
            x -= np.sign(x) * 0.008 * L if abs(xb - xa) < 1e-6 else 0.0   # sides: centre on the edge
            z -= 0.008 * L if abs(zb - za) < 1e-6 else 0.0
            p, nn = D.cast(bvh, np.array([x, D.neck[1] - 2 * L, z]), np.array([0, 1.0, 0]))
            if p is not None:
                path.append(p); nrm.append(nn)
    if len(path) > 2:
        V, F = ribbon(path, nrm, 0.055 * L, -0.0004 * s, 0.0030 * s)
        D.add(V, F, bot_i)
    hc = np.array([D.hips[0], D.hips[1]])
    path, nrm = [], []
    for a in np.linspace(0, 2 * math.pi, 73):
        d = np.array([math.sin(a), -math.cos(a), 0.0])
        o = np.array([hc[0], hc[1], z_w - 0.012 * L]) + d * 2 * L
        p, nn = D.cast(bvh, o, -d)
        if p is not None:
            path.append(p); nrm.append(nn)
    if len(path) > 2:
        V, F = ribbon(path, nrm, 0.05 * L, -0.0004 * s, 0.0028 * s)
        D.add(V, F, bot_i)
    for sx in (-1, 1):
        x = sx * half * 0.62
        col = back_b[np.abs(back_b[:, 0] - x) < 0.03 * L]
        z_wb = col[:, 2].max() if len(col) else D.hips[2] + 0.1 * L   # top of the back waistband
        path, nrm = [], []
        for th, p, nn in _arc_hits(D, bvh, x, (D.sp2[1], D.sp2[2]), np.radians(np.linspace(-100, 178, 120))):
            if p is None:
                continue
            front = th < 0 and p[1] < D.sp2[1]
            if (front and p[2] >= z_bib - 0.02 * L) or (not front and p[2] >= z_wb - 0.01 * L):
                path.append(p); nrm.append(nn)
        if len(path) > 2:
            V, F = ribbon(path, nrm, 0.075 * L, -0.0004 * s, 0.0035 * s)
            D.add(V, F, bot_i)
            # button where the strap meets the bib
            p, nn = path[0], nrm[0]
            u = np.array([1.0, 0, 0]); w = _norm(np.cross(nn, u))
            V, F = ellipsoid(p + nn * 0.006 * s - w * 0.01 * L, np.array([0.009, 0.009, 0.004]) * s, np.array([u, w, nn]))
            D.add(V, F, metal_i)
    D.finish("overall straps + buttons")


DETAILS = {7: sailor, 8: tracksuit, 9: overalls}
