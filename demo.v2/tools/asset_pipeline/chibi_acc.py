"""Chibi accessories: ribbon / cat ears (head), round glasses / muffler (face・body).

Built in the chibi head space from the head info of chibi_head.build_head_face (same space as the hair),
then scaled with the head (HEAD_SCALE about the chin) in build_chibi.py. The main colour is MAT_Accessory
(recoloured by accessory_color in the app); the inside of the cat ears is MAT_AccessoryInner (fixed pink).
Coordinates: Blender metres, Z up, character faces -Y (its left is +X).
"""
from __future__ import annotations

import math

import numpy as np
from mathutils import Vector

import bl
from build_assets import bvh_from

HEAD = "mixamorig:Head"
RIBBON_SCALE = 1.3


def _norm(v):
    v = np.asarray(v, float)
    return v / (np.linalg.norm(v) + 1e-12)


def hair_point(info, th, zn, extra=0.0):
    """Point and outward normal on the hair cap ellipsoid (+extra), at azimuth th (0 = front, + = left) and
    normalised height zn (-1 chin … 1 crown)."""
    C = info["center"] + np.array([0.0, 0.008, 0.010])
    ra = np.array([info["a"] + 0.020 + extra, info["b"] + 0.022 + extra, info["c"] + 0.018 + extra])
    la = math.asin(max(-1.0, min(1.0, zn)))
    d = np.array([math.cos(la) * math.sin(th), -math.cos(la) * math.cos(th), math.sin(la)])
    p = C + d * ra
    n = _norm((p - C) / (ra * ra))
    return p, n


class Builder:
    """Collects quads / tris with per-vertex normals, a material per face and a bone weight set."""

    def __init__(self):
        self.V, self.N, self.F, self.M, self.Wt = [], [], [], [], []

    def grid(self, P, N, mat, wts, closed_u=True, cap0=None, cap1=None):
        """P, N: (nv, nu, 3) rows along v, columns around u."""
        nv, nu = P.shape[:2]
        off = len(self.V)
        self.V += list(P.reshape(-1, 3))
        self.N += list(N.reshape(-1, 3))
        self.Wt += [wts] * (nv * nu)
        cols = nu if closed_u else nu - 1
        for i in range(nv - 1):
            for j in range(cols):
                j1 = (j + 1) % nu
                self.F.append((off + i * nu + j, off + i * nu + j1, off + (i + 1) * nu + j1, off + (i + 1) * nu + j))
                self.M.append(mat)
        for row, cap, sgn in ((0, cap0, -1), (nv - 1, cap1, 1)):
            if cap is None:
                continue
            ci = len(self.V)
            self.V.append(P[row].mean(0))
            self.N.append(_norm(cap) if np.ndim(cap) else _norm(P[row].mean(0) - P[max(0, min(nv - 1, row - sgn))].mean(0)))
            self.Wt.append(wts)
            for j in range(nu):
                j1 = (j + 1) % nu
                self.F.append((ci, off + row * nu + j, off + row * nu + j1))
                self.M.append(mat)

    def tube(self, path, radius, mat, wts, closed=False, k=10, flat=1.0, up=None):
        """Sweep an ellipse (radius, radius × flat along `up`) along a polyline."""
        path = np.asarray(path, float)
        n = len(path)
        P, N = [], []
        for i in range(n):
            if closed:
                t = path[(i + 1) % n] - path[(i - 1) % n]
            else:
                t = path[min(i + 1, n - 1)] - path[max(i - 1, 0)]
            t = _norm(t)
            u0 = np.array(up if up is not None else [0, 0, 1.0])
            if abs(t @ _norm(u0)) > 0.95:
                u0 = np.array([0, 1.0, 0])
            a = _norm(np.cross(t, u0))
            b = np.cross(a, t)
            r = radius(i / max(n - 1, 1)) if callable(radius) else radius
            ring, nr = [], []
            for j in range(k):
                ph = 2 * math.pi * j / k
                ring.append(path[i] + a * math.cos(ph) * r + b * math.sin(ph) * r * flat)
                nr.append(_norm(a * math.cos(ph) * flat + b * math.sin(ph)))
            P.append(ring); N.append(nr)
        P, N = np.array(P), np.array(N)
        if closed:
            P = np.concatenate([P, P[:1]]); N = np.concatenate([N, N[:1]])
            self.grid(P, N, mat, wts)
        else:
            self.grid(P, N, mat, wts, cap0=-(path[1] - path[0]), cap1=path[-1] - path[-2])

    def ellipsoid(self, c, axes, frame, mat, wts, nu=16, nv=10, shape=None):
        """frame: (3,3) rows = local x, y, z directions; shape(s, phi) -> (rx, ry, rz) scale override."""
        P, N = [], []
        for i in range(nv + 1):
            la = -math.pi / 2 + math.pi * i / nv
            row, nr = [], []
            for j in range(nu):
                lo = 2 * math.pi * j / nu
                d = np.array([math.cos(la) * math.cos(lo), math.cos(la) * math.sin(lo), math.sin(la)])
                ax = np.array(axes, float)
                p = d * ax
                row.append(c + p @ frame)
                nr.append(_norm((d / ax) @ frame))
            P.append(row); N.append(nr)
        self.grid(np.array(P), np.array(N), mat, wts)

    def mesh(self, name, mats, bone_names):
        W = {b: np.array([w.get(b, 0.0) for w in self.Wt]) for b in bone_names}
        return bl.make_mesh(name, np.array(self.V), self.F, self.M, mats, weights=W, normals=np.array(self.N))


def _frame(n, hint_up=(0, 0, 1.0)):
    """Tangent frame on a surface: u = sideways (horizontal), v = up along the surface, n = out."""
    n = _norm(n)
    u = _norm(np.cross(np.array(hint_up), n))
    v = np.cross(n, u)
    return u, v, n


# ----------------------------------------------------------------- head
def build_ribbon(info, bone_names, name="acc_head_110"):
    """Big bow on the upper left side of the head."""
    B = Builder()
    w = {HEAD: 1.0}
    p, n = hair_point(info, 0.80, 0.55, extra=0.018)
    u, v, n = _frame(n)
    # tilt the bow a little (top towards the back)
    ang = math.radians(-18)
    u, v = u * math.cos(ang) + v * math.sin(ang), -u * math.sin(ang) + v * math.cos(ang)
    L = 0.058
    for side in (-1, 1):
        axis = _norm(u * side * math.cos(math.radians(14)) + v * math.sin(math.radians(14)))
        h_dir = _norm(np.cross(n, axis)) * side
        nu, ns = 14, 14
        P, N = [], []
        for i in range(ns + 1):
            s = i / ns
            # wing: pinched at the knot, wide and round at the outer end
            H = 0.006 + 0.026 * min(1.0, s / 0.7) ** 0.8
            if s > 0.7:
                H *= math.sqrt(max(0.0, 1 - ((s - 0.7) / 0.3) ** 2)) * 0.85 + 0.15 * (1 - (s - 0.7) / 0.3)
            T = 0.005 + 0.010 * math.sin(math.pi * min(s, 0.95)) ** 0.7
            row, nr = [], []
            for j in range(nu):
                ph = 2 * math.pi * j / nu
                c = p + axis * (0.006 + L * s)
                q = c + h_dir * math.cos(ph) * H + n * math.sin(ph) * T
                row.append(q)
                nr.append(_norm(h_dir * math.cos(ph) * T + n * math.sin(ph) * H + axis * (s - 0.5) * 0.3))
            P.append(row); N.append(nr)
        P, N = np.array(P), np.array(N)
        B.grid(P, N, "MAT_Accessory", w, cap0=-axis, cap1=axis)
    # knot
    B.ellipsoid(p + n * 0.002, (0.011, 0.012, 0.010), np.array([u, v, n]), "MAT_Accessory", w)
    # tails: two strips hanging down and outwards, with a V-notch at the end
    for side in (-1, 1):
        d = _norm(-v * math.cos(math.radians(24)) + u * side * math.sin(math.radians(24)))
        side_dir = _norm(np.cross(n, d))
        ns = 8
        path = [p + d * (0.008 + 0.046 * t) + n * (0.002 - 0.006 * t ** 2) for t in np.linspace(0, 1, ns)]
        P, N = [], []
        for i, q in enumerate(path):
            t = i / (ns - 1)
            wdt = 0.0075 + 0.003 * t
            row = []
            for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                row.append(q + side_dir * sx * wdt + n * sy * 0.0018)
            P.append(row)
            N.append([_norm(side_dir * sx * 0.3 + n * sy) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))])
        P, N = np.array(P), np.array(N)
        B.grid(P, N, "MAT_Accessory", w, cap0=-d, cap1=d)
    # signature part: drawn 1.3 × (spec: 120–150 %), grown about the knot
    B.V = [p + (q - p) * RIBBON_SCALE for q in B.V]
    M = {"MAT_Accessory": bl.pbr_material("MAT_Accessory", base_color=(0.90, 0.22, 0.38), roughness=0.55)}
    return B.mesh(name, M, bone_names)


def build_cat_ears(info, bone_names, name="acc_head_111"):
    B = Builder()
    w = {HEAD: 1.0}
    for side in (-1, 1):
        p, n = hair_point(info, side * 0.60, 0.70, extra=0.006)
        up = np.array([0, 0, 1.0])
        axis = _norm(n * 0.45 + up * 0.89)
        # front of the ear: the character's forward (−Y) projected off the axis
        f = np.array([0, -1.0, 0])
        f = _norm(f - (f @ axis) * axis)
        s_dir = _norm(np.cross(axis, f))
        Hh = 0.088

        def ear(width, depth, height, shift, s0, mat):
            ns, nu = 12, 16
            P, N = [], []
            for i in range(ns + 1):
                s = s0 + (1 - s0) * i / ns
                wdt = width * (1 - s) ** 0.85 + 0.002
                dep = depth * (1 - s) ** 0.8 + 0.0015
                row, nr = [], []
                for j in range(nu):
                    ph = 2 * math.pi * j / nu
                    c = p + axis * (height * s) + f * shift * (1 - s)
                    row.append(c + s_dir * math.cos(ph) * wdt + f * math.sin(ph) * dep)
                    nr.append(_norm(s_dir * math.cos(ph) * dep + f * math.sin(ph) * wdt + axis * 0.35 * wdt / max(width, 1e-3)))
                P.append(row); N.append(nr)
            B.grid(np.array(P), np.array(N), mat, w, cap0=-axis, cap1=axis)
        ear(0.044, 0.017, Hh, 0.0, 0.0, "MAT_Accessory")
        ear(0.029, 0.007, Hh * 0.80, 0.0135, 0.10, "MAT_AccessoryInner")
    M = {"MAT_Accessory": bl.pbr_material("MAT_Accessory", base_color=(0.95, 0.94, 0.93), roughness=0.8),
         "MAT_AccessoryInner": bl.pbr_material("MAT_AccessoryInner", base_color=(1.0, 0.70, 0.76), roughness=0.8)}
    return B.mesh(name, M, bone_names)


# ----------------------------------------------------------------- face / body
def build_round_glasses(info, bone_names, name="acc_face_112"):
    B = Builder()
    w = {HEAD: 1.0}
    bvh = bvh_from(info["Vh"], info["Fh"])
    R = 0.047
    rings = {}
    for side in (-1, 1):
        x = side * info["eye_x"]
        o = np.array([x, info["center"][1] - 0.5, info["eye_z"]])
        hit, nrm, _, _ = bvh.ray_cast(Vector(o), Vector((0, 1, 0)))
        hp, hn = np.array(hit), _norm(np.array(nrm))
        nn = _norm(hn * 0.35 + np.array([0, -1.0, 0]) * 0.65)
        c = hp + nn * 0.020
        u = _norm(np.cross(np.array([0, 0, 1.0]), nn))
        v = np.cross(nn, u)
        ring = [c + (u * math.cos(a) + v * math.sin(a)) * R for a in np.linspace(0, 2 * math.pi, 40, endpoint=False)]
        B.tube(ring, 0.0024, "MAT_Accessory", w, closed=True, k=8, up=nn)
        rings[side] = (c, u, v, nn)
    # bridge: a small arch between the inner edges
    cl, ul, vl, _ = rings[1]
    cr, ur, vr, _ = rings[-1]
    a = cl + _norm(cr - cl) * R * 0.98 + vl * R * 0.15   # inner edges of the rings, a little above centre
    b = cr + _norm(cl - cr) * R * 0.98 + vr * R * 0.15
    mid = (a + b) / 2 + np.array([0, -0.004, 0.006])
    br = [a + (mid - a) * t * 2 if t <= 0.5 else mid + (b - mid) * (t - 0.5) * 2 for t in np.linspace(0, 1, 9)]
    br = [q + np.array([0, 0, 0.004]) * math.sin(math.pi * t) for q, t in zip(br, np.linspace(0, 1, 9))]
    B.tube(br, 0.0020, "MAT_Accessory", w, k=8)
    # temples: from the outer edge back along the side of the head (under the side hair)
    C, ax, by = info["center"], info["a"], info["b"]
    for side in (-1, 1):
        c, u, v, nn = rings[side]
        outer = c + _norm(np.array([side, 0, 0]) - (np.array([side, 0, 0]) @ nn) * nn) * R
        pts = [outer]
        for th in np.linspace(0.95, 1.75, 7):
            pts.append(np.array([side * (ax + 0.006) * math.sin(th), C[1] - (by + 0.006) * math.cos(th), info["eye_z"] + 0.004]))
        B.tube(pts, 0.0018, "MAT_Accessory", w, k=6)
    M = {"MAT_Accessory": bl.pbr_material("MAT_Accessory", base_color=(0.30, 0.17, 0.10), roughness=0.4)}
    return B.mesh(name, M, bone_names)


def build_muffler(neck_c, ring_r, z_ring, chest_front, bone_names, name="acc_body_113"):
    """Puffy scarf around the neck / collar + one hanging end on the left of the chest.
    neck_c: (x, y) of the neck axis; ring_r(angle) -> radius of the ring centre line at that azimuth
    (0 = front, + = left); chest_front(x, z) -> front-most y of the body there."""
    B = Builder()
    w = {"mixamorig:Spine2": 1.0}
    ring = [np.array([neck_c[0] + ring_r(a) * math.sin(a), neck_c[1] - ring_r(a) * math.cos(a), z_ring + 0.003 * math.cos(a)])
            for a in np.linspace(0, 2 * math.pi, 40, endpoint=False)]
    B.tube(ring, 0.010, "MAT_Accessory", w, closed=True, k=12, flat=1.6, up=(0, 0, 1))   # folded band: taller than thick
    R0 = ring_r(0.6)
    # hanging end: starts at the front-left of the ring and falls over the chest
    x0 = neck_c[0] + R0 * 0.55
    path = []
    for t in np.linspace(0, 1, 9):
        z = z_ring - 0.008 - 0.090 * t
        x = x0 + 0.010 * t
        y = min(chest_front(x, z) - 0.008, neck_c[1] - R0 * math.cos(0.6) - 0.010)
        path.append(np.array([x, y, z]))
    P, N = [], []
    for i, q in enumerate(path):
        t = i / (len(path) - 1)
        d = path[min(i + 1, len(path) - 1)] - path[max(i - 1, 0)]
        d = _norm(d)
        side = _norm(np.cross(d, np.array([0, -1.0, 0])))
        out = _norm(np.cross(side, d))
        wdt = 0.017 + 0.002 * t
        th = 0.0055
        row = [q + side * sx * wdt + out * sy * th for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        P.append(row)
        N.append([_norm(side * sx * 0.4 + out * sy) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))])
    B.grid(np.array(P), np.array(N), "MAT_Accessory", w, cap0=-(path[1] - path[0]), cap1=path[-1] - path[-2])
    # fringe at the end: 5 short tassels
    end = path[-1]
    d = _norm(path[-1] - path[-2])
    side = _norm(np.cross(d, np.array([0, -1.0, 0])))
    for k in range(5):
        a = end + side * (k / 4 - 0.5) * 0.026
        B.tube([a, a + d * 0.006, a + d * 0.013], lambda s: 0.0026 * (1 - 0.6 * s), "MAT_Accessory", w, k=6)
    M = {"MAT_Accessory": bl.pbr_material("MAT_Accessory", base_color=(0.85, 0.30, 0.28), roughness=0.9)}
    return B.mesh(name, M, bone_names)
