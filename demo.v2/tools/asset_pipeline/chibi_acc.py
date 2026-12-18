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

import bl  # noqa: F401  (meshkit builds the meshes)
from build_assets import bvh_from
from meshkit import Builder, _frame, _norm

HEAD = "mixamorig:Head"
RIBBON_SCALE = 1.3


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


def hair_envelope(info, hair_objs, nth=48, nzn=14):
    """Outer surface of the hairstyles, as extra(th, zn): how far beyond the hair_point() ellipsoid the
    outermost hair lies in that direction (rays cast inwards, smoothed). Hats follow it so they sit on the hair."""
    V, F = [], []
    for o in hair_objs:
        co = np.empty(len(o.data.vertices) * 3)
        o.data.vertices.foreach_get("co", co)
        off = len(V)
        V += list(co.reshape(-1, 3))
        F += [tuple(off + i for i in p.vertices) for p in o.data.polygons]
    bvh = bvh_from(np.array(V), F)
    ths = np.linspace(0, 2 * math.pi, nth, endpoint=False)
    zns = np.linspace(0.0, 1.0, nzn)
    E = np.zeros((nth, nzn))
    for i, th in enumerate(ths):
        for j, zn in enumerate(zns):
            p0, n0 = hair_point(info, th, min(zn, 0.999))
            hit, _, _, _ = bvh.ray_cast(Vector(p0 + n0 * 0.3), Vector(-n0))
            E[i, j] = max(0.0, float((np.array(hit) - p0) @ n0)) if hit is not None else 0.0
    for _ in range(3):   # smooth (around and up)
        E = (np.roll(E, 1, 0) + 2 * E + np.roll(E, -1, 0)) / 4
        E[:, 1:-1] = (E[:, :-2] + 2 * E[:, 1:-1] + E[:, 2:]) / 4

    def extra(th, zn):
        x = (th % (2 * math.pi)) / (2 * math.pi) * nth
        i0 = int(x) % nth
        fx = x - int(x)
        y = min(max(zn, 0.0), 1.0) * (nzn - 1)
        j0 = min(int(y), nzn - 2)
        fy = y - j0
        a = E[i0, j0] * (1 - fx) + E[(i0 + 1) % nth, j0] * fx
        b = E[i0, j0 + 1] * (1 - fx) + E[(i0 + 1) % nth, j0 + 1] * fx
        return float(a * (1 - fy) + b * fy)
    return extra

# ----------------------------------------------------------------- later accessories
def _closed_band(B, rows, mat, w):
    """rows: list of cross-section polygons (same point count) along a closed loop → closed tube-like band"""
    P = np.array(rows + rows[:1])
    c = P.mean(axis=(0, 1))
    N = np.array([[_norm(q - c) for q in r] for r in P])
    B.grid(P, N, mat, w, closed_u=True)


def build_cap(info, bone_names, name="acc_head_128", env=lambda th, zn: 0.0):
    """Baseball cap: a dome over the hair (lower at the front), a curved visor and a button on top."""
    B = Builder()
    w = {HEAD: 1.0}
    nu, nv = 32, 10
    for extra, flip in ((0.012, False), (0.004, True)):         # outer / inner shell over the hair, joined at the rim
        P, N = [], []
        for i in range(nv + 1):
            row, nr = [], []
            for j in range(nu):
                th = 2 * math.pi * j / nu
                zn0 = 0.30 + 0.16 * (1 - math.cos(th)) / 2   # rim: low at the front, higher at the back
                zn = zn0 + (0.999 - zn0) * (i / nv) ** 0.9
                p, n = hair_point(info, th, zn, extra=extra + env(th, zn))
                row.append(p); nr.append(-n if flip else n)
            P.append(row); N.append(nr)
        P, N = np.array(P), np.array(N)
        if flip:
            P, N = P[::-1], N[::-1]
        B.grid(P, N, "MAT_Accessory", w)
        if not flip:
            rim_out = P[0]
        else:
            rim_in = P[-1]
    # rim: join outer and inner shells
    B.grid(np.array([rim_in, rim_out]), np.array([[_norm(q - info["center"]) for q in rim_in]] * 2), "MAT_Accessory", w)
    # visor: from the front rim forwards and a little down, curved across
    vis_rows = []
    for th in np.linspace(-1.05, 1.05, 15):
        p, n = hair_point(info, th, 0.30, extra=0.012 + env(th, 0.30))
        fwd = np.array([0.0, -1.0, -0.18])
        reach = 0.085 * math.cos(th * 0.75) ** 0.8
        vis_rows.append([p, p + _norm(fwd) * reach + np.array([0, 0, -0.004])])
    V = np.array(vis_rows)                                      # (15, 2, 3): across × out
    T = 0.0035
    P = np.concatenate([V[:, ::1] + np.array([0, 0, T]), V[:, ::-1] - np.array([0, 0, T])], axis=1)  # loop top → bottom
    N = np.zeros_like(P)
    N[:, :2] = np.array([0, 0, 1.0]); N[:, 2:] = np.array([0, 0, -1.0])
    B.grid(P, N, "MAT_Accessory", w, closed_u=True, cap0=np.array([-1.0, 0, 0]), cap1=np.array([1.0, 0, 0]))
    top, n = hair_point(info, 0.0, 0.999, extra=0.012 + env(0.0, 0.999))
    B.ellipsoid(top + n * 0.002, (0.009, 0.009, 0.005), np.eye(3), "MAT_Accessory", w)
    M = {"MAT_Accessory": bl.pbr_material("MAT_Accessory", base_color=(0.86, 0.22, 0.22), roughness=0.7)}
    return B.mesh(name, M, bone_names)


def build_bunny_ears(info, bone_names, name="acc_head_129"):
    """Long rabbit ears on a thin band: the right one bends over at the tip."""
    B = Builder()
    w = {HEAD: 1.0}
    # head band over the top (left side → right side)
    path = [hair_point(info, th, 0.30 + 0.70 * math.cos(th * 0.5) ** 2, extra=0.010)[0]
            for th in np.linspace(-math.pi / 2, math.pi / 2, 21)]
    B.tube(path, 0.0045, "MAT_Accessory", w, k=8, flat=0.5)
    for side in (-1, 1):
        p, n = hair_point(info, side * 0.42, 0.86, extra=0.008)
        axis = _norm(n * 0.35 + np.array([side * 0.10, 0.08, 0.93]))
        f = np.array([0, -1.0, 0]); f = _norm(f - (f @ axis) * axis)
        sd = _norm(np.cross(axis, f))
        H = 0.17
        bend = 0.75 if side < 0 else 0.0                  # the right ear flops forwards from 55 %
        ns, nu = 16, 14

        def ear(width, depth, height, front, mat):
            P, N = [], []
            for i in range(ns + 1):
                s = i / ns
                a = axis
                c = p + axis * height * min(s, 0.55)
                if s > 0.55:                               # past the bend: continue along a rotated axis
                    ang = bend * (s - 0.55) / 0.45 * 1.4
                    a = _norm(axis * math.cos(ang) + f * math.sin(ang))
                    c = c + a * height * (s - 0.55)
                wd = width * (0.55 + 0.45 * math.sin(math.pi * min(1.0, s * 1.15)) ** 0.6) * (1 - s ** 6) + 0.0015
                dp = depth * (1 - s ** 4) + 0.0012
                fa = _norm(f - (f @ a) * a)
                row, nr = [], []
                for j in range(nu):
                    ph = 2 * math.pi * j / nu
                    row.append(c + fa * front + sd * math.cos(ph) * wd + fa * math.sin(ph) * dp)
                    nr.append(_norm(sd * math.cos(ph) * dp + fa * math.sin(ph) * wd))
                P.append(row); N.append(nr)
            B.grid(np.array(P), np.array(N), mat, w, cap0=-axis, cap1=axis)
        ear(0.030, 0.011, H, 0.0, "MAT_Accessory")
        ear(0.018, 0.004, H * 0.95, 0.008, "MAT_AccessoryInner")
    M = {"MAT_Accessory": bl.pbr_material("MAT_Accessory", base_color=(0.97, 0.96, 0.95), roughness=0.8),
         "MAT_AccessoryInner": bl.pbr_material("MAT_AccessoryInner", base_color=(1.0, 0.70, 0.76), roughness=0.8)}
    return B.mesh(name, M, bone_names)


def build_crown(info, bone_names, name="acc_head_130", env=lambda th, zn: 0.0):
    """Small golden crown sitting tilted on the upper right of the head, five points with jewels."""
    B = Builder()
    w = {HEAD: 1.0}
    p, n = hair_point(info, -0.40, 0.86, extra=env(-0.40, 0.86) - 0.004)
    axis = _norm(n * 0.6 + np.array([0, 0, 1.0]) * 0.4)
    u = _norm(np.cross(axis, np.array([0, -1.0, 0])))
    v = np.cross(axis, u)
    R, h_band, h_spike, T, nseg, spikes = 0.058, 0.024, 0.034, 0.0045, 60, 5
    rows = []
    for k in range(nseg):
        a = 2 * math.pi * k / nseg
        ph = (a / (2 * math.pi) * spikes) % 1.0
        top = h_band + h_spike * (1 - abs(ph - 0.5) * 2) ** 1.5
        d = u * math.cos(a) + v * math.sin(a)
        base = p + d * R
        rows.append([base + d * T, base + d * T + axis * top, base - d * T * 0.2 + axis * top, base - d * T * 0.2])
    _closed_band(B, rows, "MAT_Accessory", w)
    for k in range(spikes):
        a = 2 * math.pi * (k + 0.5) / spikes
        d = u * math.cos(a) + v * math.sin(a)
        B.ellipsoid(p + d * (R + T * 0.5) + axis * (h_band + h_spike + 0.004), (0.0065, 0.0065, 0.0065),
                    np.eye(3), "MAT_AccessoryInner", w, nu=10, nv=6)
        B.ellipsoid(p + d * (R + T * 1.2) + axis * h_band * 0.5, (0.0058, 0.0058, 0.0035),
                    np.array([np.cross(axis, d), axis, d]), "MAT_AccessoryInner", w, nu=10, nv=6)
    M = {"MAT_Accessory": bl.pbr_material("MAT_Accessory", base_color=(0.98, 0.78, 0.26), roughness=0.35, metallic=0.6),
         "MAT_AccessoryInner": bl.pbr_material("MAT_AccessoryInner", base_color=(0.85, 0.12, 0.30), roughness=0.2)}
    return B.mesh(name, M, bone_names)


def build_sunglasses(info, bone_names, name="acc_face_131"):
    """Sunglasses: rounded-square dark lenses in a black frame, a bridge and temples into the hair."""
    B = Builder()
    w = {HEAD: 1.0}
    bvh = bvh_from(info["Vh"], info["Fh"])
    HW, HH = 0.054, 0.042
    rims = {}
    for side in (-1, 1):
        x = side * info["eye_x"]
        o = np.array([x, info["center"][1] - 0.5, info["eye_z"]])
        hit, nrm, _, _ = bvh.ray_cast(Vector(o), Vector((0, 1, 0)))
        hp, hn = np.array(hit), _norm(np.array(nrm))
        nn = _norm(hn * 0.25 + np.array([0, -1.0, 0]) * 0.75)
        c = hp + nn * 0.022
        u = _norm(np.cross(np.array([0, 0, 1.0]), nn))
        v = np.cross(nn, u)
        ring = []
        for a in np.linspace(0, 2 * math.pi, 48, endpoint=False):
            ca, sa = math.cos(a), math.sin(a)
            px = HW * np.sign(ca) * abs(ca) ** 0.55
            pz = HH * np.sign(sa) * abs(sa) ** 0.55 - 0.006 * (sa < 0) * abs(ca)   # slightly narrower at the bottom
            ring.append(c + u * px + v * pz)
        B.tube(ring, 0.0030, "MAT_Accessory", w, closed=True, k=8, up=nn)
        # lens: a thin closed disc
        B.ellipsoid(c, (HW * 0.98, HH * 0.98, 0.0025), np.array([u, v, nn]), "MAT_Shade", w, nu=24, nv=6)
        rims[side] = (c, u, v, nn)
    cl, ul, vl, _ = rims[1]
    cr, ur, vr, _ = rims[-1]
    a = cl - ul * HW * 0.98 + vl * HH * 0.45
    b = cr + ur * HW * 0.98 + vr * HH * 0.45
    B.tube([a + (b - a) * t + np.array([0, -0.002, 0.003]) * math.sin(math.pi * t) for t in np.linspace(0, 1, 9)],
           0.0026, "MAT_Accessory", w, k=8)
    C, ax, by = info["center"], info["a"], info["b"]
    for side in (-1, 1):
        c, u, v, nn = rims[side]
        outer = c + _norm(np.array([side, 0, 0]) - (np.array([side, 0, 0]) @ nn) * nn) * HW + v * HH * 0.45
        pts = [outer] + [np.array([side * (ax + 0.006) * math.sin(th), C[1] - (by + 0.006) * math.cos(th), info["eye_z"] + 0.014])
                         for th in np.linspace(0.95, 1.75, 7)]
        B.tube(pts, 0.0024, "MAT_Accessory", w, k=6)
    M = {"MAT_Accessory": bl.pbr_material("MAT_Accessory", base_color=(0.07, 0.07, 0.08), roughness=0.3),
         "MAT_Shade": bl.pbr_material("MAT_Shade", base_color=(0.10, 0.12, 0.20), roughness=0.1)}
    return B.mesh(name, M, bone_names)


def build_bowtie(neck_c, z, chest_front, bone_names, name="acc_body_132"):
    """Bow tie at the collar front: two puffy loops and a knot, Spine2."""
    B = Builder()
    w = {"mixamorig:Spine2": 1.0}
    y = chest_front(neck_c[0], z) - 0.010
    c = np.array([neck_c[0], y, z])
    fr = np.array([[1.0, 0, 0], [0, 0, 1.0], [0, -1.0, 0]])     # local x across, y up, z out (towards the front)
    B.ellipsoid(c + np.array([0, -0.002, 0]), (0.0085, 0.010, 0.0075), fr, "MAT_Accessory", w)
    for sx in (-1, 1):
        lf = np.array([[sx * 0.97, 0, 0.24], [0, 0, 1.0], [0, -1.0, 0]])
        lf[0] = _norm(lf[0])
        B.ellipsoid(c + np.array([sx * 0.022, 0.001, 0.0]), (0.022, 0.016, 0.0075), lf, "MAT_Accessory", w)
    M = {"MAT_Accessory": bl.pbr_material("MAT_Accessory", base_color=(0.78, 0.12, 0.18), roughness=0.5)}
    return B.mesh(name, M, bone_names)


def build_wings(sp_c, z, back_y, bone_names, name="acc_body_133", span=0.21, height=0.16):
    """Little angel wings on the back: two feathered slabs angled backwards and outwards, Spine2.
    sp_c: (x, y) of the spine axis; back_y(x, z) -> rear-most y of the body there."""
    B = Builder()
    w = {"mixamorig:Spine2": 1.0}
    T = 0.006
    for sx in (-1, 1):
        root = np.array([sp_c[0] + sx * 0.018, back_y(sx * 0.018, z) + 0.006, z])
        out = _norm(np.array([sx * 0.85, 0.52, 0.10]))            # wing plane: out + up
        up = np.array([0, 0, 1.0])
        nrm = _norm(np.cross(out, up)) * sx                       # plane normal
        # outline in (s along `out`, t along `up`): rounded top edge, three feather scallops below
        outline = []
        for a in np.linspace(0, 1, 18):                           # top edge: root → tip, arching up
            outline.append((a, 0.25 + 0.55 * math.sin(math.pi * min(1.0, a * 0.9)) ** 0.7 + 0.2 * a))
        for k, (s0, s1) in enumerate(((1.0, 0.70), (0.70, 0.40), (0.40, 0.05))):   # scallops tip → root
            for b in np.linspace(0, 1, 8)[1:]:
                sv = s0 + (s1 - s0) * b
                low = -0.15 - 0.25 * (1 - k / 3) * math.sin(math.pi * b) - 0.10 * (1 - sv)
                outline.append((sv, low * (0.6 + 0.4 * sv)))
        pts = [root + out * s * span + up * t * height for s, t in outline]
        c = np.mean(pts, axis=0)
        P = np.array([[c + nrm * T / 2, q + nrm * T / 2, q - nrm * T / 2, c - nrm * T / 2] for q in pts + pts[:1]])
        N = np.array([[nrm, _norm(nrm + (q - c) * 3), _norm(-nrm + (q - c) * 3), -nrm] for q in pts + pts[:1]])
        B.grid(P, N, "MAT_Accessory", w, closed_u=False)
    M = {"MAT_Accessory": bl.pbr_material("MAT_Accessory", base_color=(0.98, 0.97, 0.96), roughness=0.75)}
    return B.mesh(name, M, bone_names)
