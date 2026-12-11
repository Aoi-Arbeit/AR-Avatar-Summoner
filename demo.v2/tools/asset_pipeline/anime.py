"""Anime / VTuber-style parts: stylised head, decal-plate face with expression morphs,
lock-based hair with spring-bone chains.

Face features are thin "plates" projected onto the smooth head surface:
  eye white / iris / highlight / eyeline, brows, mouth line / mouth interior, blush, nose mark.
Expressions are shape keys on those plates (eyes close/smile/wide/angry/sad, brows, mouth A-I-U-E-O, smile...).
Gaze is done at runtime by offsetting the iris/highlight texture (clipped by the eye outline geometry).
"""
from __future__ import annotations

import math

import numpy as np
from mathutils import Vector

from build_assets import (Base, adjacency, bvh_from, laplacian_smooth, remap_faces, smoothstep,
                          vertex_normals)
import bl

# ============================================================== head stylisation
HEAD_SCALE = 1.10


def anime_deform(base: Base):
    """Smooth the realistic facial relief away and push the head toward anime proportions.
    The neck seam ring and the torso stay untouched (falloff above the seam)."""
    V = base.V
    head = [f[0] for f in base.head_faces]
    hv = np.array(sorted({i for f in head for i in f}))
    w = smoothstep(base.seam_zmax + 0.004, base.seam_zmax + 0.05, V[:, 2])
    nb = adjacency(len(V), head)
    Vs = laplacian_smooth(V, nb, hv, 70, 0.5, taubin=True)
    V1 = V.copy()
    V1[hv] = V[hv] + w[hv, None] * (Vs[hv] - V[hv])
    hc = V1[hv].mean(0)
    piv = np.array([0.0, hc[1], base.seam_zmax + 0.01])
    V2 = V1 + w[:, None] * ((piv + (V1 - piv) * HEAD_SCALE) - V1)
    # jaw taper → small pointed chin
    eyes = np.concatenate([base.bm.groups["helper-l-eye"], base.bm.groups["helper-r-eye"]])
    ze = V2[eyes, 2].mean()
    front = smoothstep(hc[1] + 0.03, hc[1] - 0.04, V2[:, 1])
    chin = V2[hv][np.abs(V2[hv, 0]) < 0.01]
    chin_z = chin[chin[:, 1] < hc[1] - 0.03][:, 2].min()
    t = np.clip((ze - V2[:, 2]) / (ze - chin_z), 0, 1) ** 1.3
    V2[:, 0] *= 1 - 0.17 * t * front * w
    # slightly flatter, rounder face front (anime faces are shallow)
    zone = np.clip((V2[:, 2] - chin_z) / (ze + 0.05 - chin_z), 0, 1) * (1 - np.clip((V2[:, 2] - ze - 0.03) / 0.04, 0, 1))
    V2[:, 1] += 0.010 * front * zone * w * np.clip((hc[1] - 0.04 - V2[:, 1]) / 0.06, 0, 1)
    base.V = V2
    base.N0 = vertex_normals(V2, [f[0] for f in base.body_faces])
    base.anime_w = w
    hv_all = hv
    hc2 = V2[hv_all].mean(0)
    base.head_center = hc2
    base.chin_z = V2[hv][np.abs(V2[hv, 0]) < 0.01]
    cz = base.chin_z
    base.chin_z = cz[cz[:, 1] < hc2[1] - 0.03][:, 2].min()
    # anime eye layout (big eyes, slightly below the mid line of the head)
    eye_z = V2[eyes, 2].mean() - 0.002
    base.anime = dict(eye_z=eye_z, eye_x=0.031 * HEAD_SCALE, W=0.0335, H=0.0255)
    base.eye_c = {"l": np.array([base.anime["eye_x"], 0, eye_z]), "r": np.array([-base.anime["eye_x"], 0, eye_z])}
    # fill eye_c y from the surface
    bvh = bvh_from(V2, head)
    for s in "lr":
        c = base.eye_c[s]
        hit, n, _, _ = bvh.ray_cast(Vector((c[0], -0.6, c[2])), Vector((0, 1, 0)))
        base.eye_c[s] = np.array([c[0], hit[1] + 0.012, c[2]])
    print(f"[anime] head scaled x{HEAD_SCALE}, eyes at z={eye_z:.3f}, chin z={base.chin_z:.3f}")


# ============================================================== projection helpers
class Projector:
    def __init__(self, V, faces):
        self.bvh = bvh_from(V, faces)

    def __call__(self, x, z, off):
        hit, n, _, _ = self.bvh.ray_cast(Vector((x, -0.6, z)), Vector((0, 1, 0)))
        if hit is None:
            loc, n, _, _ = self.bvh.find_nearest(Vector((x, -0.2, z)))
            hit = loc
        p = np.array(hit)
        n = np.array(n)
        if n[1] > 0:
            n = -n
        return p + n * off, n


def grid_faces(ns, nt, base=0):
    F = []
    for i in range(ns - 1):
        for j in range(nt - 1):
            a = base + i * nt + j
            F.append((a, a + nt, a + nt + 1, a + 1))
    return F


# ============================================================== eye shape
def eye_curves(style):
    """Return functions upper(s), lower(s) in metres (0 at lower corner line), s: 0 inner → 1 outer."""
    if style == 1:      # soft round, slightly droopy (tare-me)
        zi, zo = 0.0045, 0.0050
        up_amp, up_pk, lo_amp = 0.0210, 0.48, 0.0050
    else:               # cool, upturned outer corner (tsuri-me)
        zi, zo = 0.0035, 0.0105
        up_amp, up_pk, lo_amp = 0.0150, 0.42, 0.0040

    def base_line(s):
        return zi + (zo - zi) * s

    def bump(s, pk, p):
        # skewed sine bump peaking at pk
        s = np.clip(s, 0, 1)
        x = np.where(s < pk, s / pk * 0.5, 0.5 + (s - pk) / (1 - pk) * 0.5)
        return np.sin(np.pi * x) ** p

    def upper(s):
        return base_line(s) + up_amp * bump(s, up_pk, 0.55)

    def lower(s):
        return base_line(s) - lo_amp * bump(s, 0.58, 0.9)

    return upper, lower


def eye_morph_curves(style, upper, lower):
    """Shape-key curve pairs (upper', lower')."""
    def closed(s):
        return lower(s) + 0.22 * (upper(s) - lower(s)) - 0.0012 * np.sin(np.pi * np.clip(s, 0, 1))

    def arch(s):
        c = 0.5 * (lower(0) + lower(1)) + 0.002
        return c + 0.0065 * np.sin(np.pi * np.clip(s, 0, 1)) ** 1.2

    return {
        "Close": (closed, closed),
        "Smile": (arch, arch),
        "Wide": (lambda s: upper(s) + 0.22 * (upper(s) - lower(s)) * np.sin(np.pi * np.clip(s, 0, 1)), lower),
        "Angry": (lambda s: upper(s) - 0.0065 * np.clip(1 - s / 0.6, 0, 1) - 0.0015, lambda s: lower(s) + 0.001),
        "Sad": (lambda s: upper(s) - 0.0045 * np.clip((s - 0.35) / 0.65, 0, 1) - 0.001, lower),
        "Half": (lambda s: lower(s) + 0.55 * (upper(s) - lower(s)), lower),
    }


# ============================================================== textures (RGBA float, row 0 = top)
def _ellipse(u, v, cu, cv, ru, rv):
    return ((u - cu) / ru) ** 2 + ((v - cv) / rv) ** 2


def tex_eyewhite(n=256):
    v = 1 - (np.arange(n)[:, None] + 0.5) / n
    sh = np.clip((v - 0.55) / 0.45, 0, 1) ** 1.5
    rgb = np.stack([0.99 - 0.20 * sh, 0.985 - 0.20 * sh, 1.0 - 0.14 * sh], -1) * np.ones((n, n, 1))
    return np.concatenate([rgb, np.ones((n, n, 1))], -1)


def tex_iris(style, W, H, n=512):
    u = (np.arange(n)[None, :] + 0.5) / n * np.ones((n, 1))
    v = 1 - (np.arange(n)[:, None] + 0.5) / n * np.ones((1, n))
    cu, cv = 0.5, 0.44
    ru = (0.0098 if style == 1 else 0.0086) / W
    rv = (0.0118 if style == 1 else 0.0104) / H
    e = _ellipse(u, v, cu, cv, ru, rv)
    inside = e <= 1
    r = np.sqrt(e)
    grad = np.clip((v - (cv - rv)) / (2 * rv), 0, 1)        # 0 bottom → 1 top
    base = 0.98 - 0.70 * grad ** 1.2                          # bright bottom, dark top
    th = np.arctan2((v - cv) / rv, (u - cu) / ru)
    streak = 0.5 + 0.5 * np.sin(th * 23) * np.sin(th * 7 + 1.3)
    base = base * (0.9 + 0.1 * streak * (r > 0.45))
    ring = np.clip((r - 0.80) / 0.2, 0, 1)
    base = base * (1 - 0.65 * ring)
    pe = _ellipse(u, v, cu, cv + 0.02, ru * 0.42, rv * 0.40)
    pupil = np.clip((1.15 - pe) / 0.3, 0, 1)
    base = base * (1 - 0.82 * pupil)
    # lower inner glow crescent
    cres = np.clip(1 - _ellipse(u, v, cu, cv - rv * 0.55, ru * 0.55, rv * 0.22), 0, 1)
    base = np.clip(base + 0.25 * cres * (1 - pupil), 0, 1)
    a = np.clip((1 - e) / 0.06, 0, 1)
    rgb = np.stack([base] * 3, -1)
    return np.concatenate([rgb, a[..., None]], -1)


def tex_highlight(style, W, H, n=512):
    u = (np.arange(n)[None, :] + 0.5) / n * np.ones((n, 1))
    v = 1 - (np.arange(n)[:, None] + 0.5) / n * np.ones((1, n))
    cu, cv = 0.5, 0.44
    big = _ellipse(u, v, cu - 0.0040 / W, cv + 0.0052 / H, 0.0026 / W, 0.0032 / H)
    small = _ellipse(u, v, cu + 0.0042 / W, cv - 0.0055 / H, 0.0011 / W, 0.0011 / H)
    a = np.maximum(np.clip((1 - big) / 0.15, 0, 1), np.clip((1 - small) / 0.25, 0, 1) * 0.9)
    if style == 2:
        line = _ellipse(u, v, cu + 0.0005 / W, cv + 0.0060 / H, 0.0040 / W, 0.0007 / H)
        a = np.maximum(a, np.clip((1 - line) / 0.3, 0, 1) * 0.55)
    rgb = np.ones((n, n, 3))
    return np.concatenate([rgb, a[..., None]], -1)


def tex_eyeline(n_u=512, n_v=256, rng=None):
    """Atlas rows (v from top): [0,0.5) upper lash band, [0.5,0.75) lower line, [0.75,1] double-lid line."""
    rng = rng or np.random.default_rng(3)
    A = np.zeros((n_v, n_u))
    u = (np.arange(n_u)[None, :] + 0.5) / n_u
    vv = (np.arange(n_v)[:, None] + 0.5) / n_v      # 0 top
    # upper band: band-local b in [0,1] (0 = top of band = outer edge, 1 = bottom = lid edge)
    b = vv / 0.5
    core = np.clip(1 - np.abs(b - 0.72) / 0.22, 0, 1) ** 0.6
    A = np.where(vv < 0.5, core, A)
    # lash spikes rising from the core, denser toward the outer end
    for k in range(26):
        cu = rng.uniform(0.25, 1.0) ** 0.6
        h = rng.uniform(0.25, 0.55) * (0.5 + cu)
        wid = 0.012
        lean = 0.05 * cu
        spike = np.clip(1 - np.abs(u - cu - lean * (0.55 - b)) / (wid * np.clip((b - (0.55 - h)) / h, 0, 1) + 1e-4), 0, 1)
        spike *= (b < 0.62) & (b > 0.55 - h)
        A = np.where(vv < 0.5, np.maximum(A, spike), A)
    fade_ends = np.clip(u / 0.06, 0, 1) * np.clip((1 - u) / 0.04, 0, 1)
    A[: n_v // 2] *= fade_ends
    # lower line
    b2 = (vv - 0.5) / 0.25
    low = np.clip(1 - np.abs(b2 - 0.5) / 0.3, 0, 1) * np.clip((u - 0.05) / 0.4, 0, 1) * np.clip((1 - u) / 0.1, 0, 1)
    A = np.where((vv >= 0.5) & (vv < 0.75), low * 0.85, A)
    b3 = (vv - 0.75) / 0.25
    fut = np.clip(1 - np.abs(b3 - 0.5) / 0.35, 0, 1) * np.sin(np.pi * u) ** 0.7 * 0.55
    A = np.where(vv >= 0.75, fut, A)
    rgb = np.ones((n_v, n_u, 3))
    return np.concatenate([rgb, A[..., None]], -1)


def tex_soft_band(n_u=256, n_v=64, end_fade=0.15, core=0.55):
    u = (np.arange(n_u)[None, :] + 0.5) / n_u
    v = (np.arange(n_v)[:, None] + 0.5) / n_v
    a = np.clip(1 - np.abs(v - 0.5) / core, 0, 1) ** 0.5 * np.clip(u / end_fade, 0, 1) * np.clip((1 - u) / end_fade, 0, 1)
    return np.concatenate([np.ones((n_v, n_u, 3)), a[..., None]], -1)


def tex_mouth(n=128):
    v = 1 - (np.arange(n)[:, None] + 0.5) / n * np.ones((1, n))
    u = (np.arange(n)[None, :] + 0.5) / n * np.ones((n, 1))
    base = np.stack([0.42 + 0.0 * v, 0.10 + 0.0 * v, 0.12 + 0.0 * v], -1)
    tongue = np.clip(1 - _ellipse(u, v, 0.5, 0.05, 0.38, 0.32), 0, 1) ** 0.5
    base = base * (1 - tongue[..., None]) + np.array([0.86, 0.42, 0.42]) * tongue[..., None]
    teeth = (v > 0.86).astype(float) * np.clip(np.sin(np.pi * u) * 1.6, 0, 1)
    base = base * (1 - teeth[..., None]) + np.array([0.98, 0.97, 0.96]) * teeth[..., None]
    return np.concatenate([base, np.ones((n, n, 1))], -1)


def tex_blush(n_u=256, n_v=128):
    u = (np.arange(n_u)[None, :] + 0.5) / n_u
    v = (np.arange(n_v)[:, None] + 0.5) / n_v
    e = _ellipse(u, v, 0.5, 0.5, 0.48, 0.45)
    soft = np.clip(1 - e, 0, 1) ** 1.2 * 0.55
    hatch = (np.abs(((u * 6 + v * 2.2) % 1.0) - 0.5) < 0.06) * (e < 0.55) * 0.5
    a = np.clip(soft + hatch, 0, 0.8)
    rgb = np.stack([np.full_like(a, 1.0), np.full_like(a, 0.55), np.full_like(a, 0.58)], -1)
    return np.concatenate([rgb, a[..., None]], -1)


def tex_nose(n=64):
    u = (np.arange(n)[None, :] + 0.5) / n
    v = 1 - (np.arange(n)[:, None] + 0.5) / n
    d = np.abs(u - 0.5 - 0.18 * (v - 0.5)) + 0.0
    a = np.clip(1 - d / 0.07, 0, 1) * np.clip(1 - np.abs(v - 0.45) / 0.35, 0, 1) * 0.5
    return np.concatenate([np.ones((n, n, 3)) * 0.6, a[..., None]], -1)


# ============================================================== face part
def build_face_anime(base: Base, fid: int):
    V = base.V
    head = base.head_faces
    hfaces, used, m = remap_faces([f[0] for f in head])
    verts = V[used].copy()
    # toon-friendly normals: blend toward an ellipsoid around the head centre (no nose / cheek blotches)
    Nfull = vertex_normals(V, [f[0] for f in base.body_faces])
    hc = base.head_center
    ell = (V - hc) * np.array([1.0, 0.85, 0.9])
    ell /= np.linalg.norm(ell, axis=1, keepdims=True)
    face_zone = smoothstep(hc[1] - 0.0, hc[1] - 0.06, V[:, 1]) * base.anime_w
    Nb = Nfull * (1 - 0.65 * face_zone[:, None]) + ell * (0.65 * face_zone[:, None])
    normals = Nb[used]
    uv = base.uv_corners(head)
    W_head = base.weights_for(used)

    allV = [verts]; allN = [normals]; allF = list(hfaces); allM = ["MAT_Skin"] * len(hfaces); allUV = list(uv)
    allW = {b: [w] for b, w in W_head.items()}
    keys: dict[str, list] = {}

    def add(Vp, Fp, mat, UVp, Np, morphs=None):
        off = sum(len(a) for a in allV)
        allV.append(np.asarray(Vp)); allN.append(np.asarray(Np))
        allF.extend([tuple(i + off for i in f) for f in Fp]); allM.extend([mat] * len(Fp)); allUV.extend(UVp)
        for b in allW:
            allW[b].append(np.full(len(Vp), 1.0 if b == "mixamorig:Head" else 0.0))
        morphs = morphs or {}
        for kname in set(list(keys.keys()) + list(morphs.keys())):
            if kname not in keys:
                keys[kname] = [a.copy() for a in allV[:-1]]   # earlier blocks unchanged
            keys[kname].append(np.asarray(morphs.get(kname, Vp)))

    proj = Projector(V, [f[0] for f in head])
    A = base.anime
    W, H = A["W"], A["H"]
    upper, lower = eye_curves(fid)
    mcurves = eye_morph_curves(fid, upper, lower)
    NS, NT = 15, 7
    ss = np.linspace(0, 1, NS)
    tt = np.linspace(0, 1, NT)
    zmin = min(lower(ss).min(), 0.0)
    zmax = upper(ss).max()
    for side in ("l", "r"):
        sx = 1 if side == "l" else -1
        S = "L" if side == "l" else "R"
        ex = A["eye_x"] * sx
        ez0 = A["eye_z"] - (zmax + zmin) / 2

        def to_xz(s, z):
            return ex + sx * (s - 0.5) * W, ez0 + z

        def plate(up, lo, off):
            P, N = [], []
            for s in ss:
                for t in tt:
                    x, z = to_xz(s, lo(s) + t * (up(s) - lo(s)))
                    p, n = proj(x, z, off)
                    P.append(p); N.append(n)
            return np.array(P), np.array(N)

        uvs_box = []
        for s in ss:
            for t in tt:
                x, z = to_xz(s, lower(s) + t * (upper(s) - lower(s)))
                uvs_box.append(((x - (ex - W / 2)) / W, (z - ez0 - zmin) / (zmax - zmin)))
        F = grid_faces(NS, NT)
        UV = [[uvs_box[i] for i in f] for f in F]
        for mat, off in (("MAT_EyeWhite", 0.0006), ("MAT_Eye", 0.0009), ("MAT_EyeHighlight", 0.0012)):
            P, N = plate(upper, lower, off)
            morphs = {f"eye{k}_{S}": plate(cu, cl, off)[0] for k, (cu, cl) in mcurves.items()}
            add(P, F, mat, UV, N, morphs)

        # ---- eyeline band (upper lashes)
        def band(curve, s0, s1, th_fn, inside, off, vrow, n=18, ext=0.0):
            P, N, U = [], [], []
            for k, s in enumerate(np.linspace(s0, s1, n)):
                se = min(max(s, 0), 1)
                z = curve(se)
                if s > 1:           # outer flick continues outward & a little up
                    z = curve(1) + (s - 1) * 0.35 * W * 0.5
                ds = 0.01
                z2 = curve(min(se + ds, 1)) if s <= 1 else z + ds * 0.35 * W * 0.5
                dx = sx * ds * W
                nrm2 = np.array([-(z2 - z), dx]) if sx > 0 else np.array([(z2 - z), -dx])
                nrm2 = nrm2 / (np.linalg.norm(nrm2) + 1e-9)
                if nrm2[1] < 0:
                    nrm2 = -nrm2
                th = th_fn(s)
                x0, z0 = to_xz(s, z)
                for j, f in enumerate((-inside, 1 - inside)):
                    xx = x0 + sx * abs(nrm2[0]) * th * f * np.sign(nrm2[0] * sx + 1e-9) * 0 + nrm2[0] * th * f * sx * 0
                    zz = z0 + nrm2[1] * th * f
                    xx = x0 + (nrm2[0] * th * f if sx > 0 else nrm2[0] * th * f)
                    p, nn = proj(xx, zz, off)
                    P.append(p); N.append(nn)
                    U.append(((s - s0) / (s1 - s0), vrow[0] if j == 1 else vrow[1]))
            Fb = []
            for k in range(n - 1):
                a = 2 * k
                Fb.append((a, a + 2, a + 3, a + 1))
            UVb = [[U[i] for i in f] for f in Fb]
            return np.array(P), Fb, UVb, np.array(N)

        def th_upper(s):
            core = 0.0011 + 0.0022 * np.clip(s, 0, 1) ** 0.8
            if s > 1:
                core *= max(0.0, 1 - (s - 1) / 0.09)
            if s < 0.04:
                core *= 0.5 + 0.5 * s / 0.04
            return core * 2.2   # band includes room for lash spikes
        Pu, Fu, UVu, Nu = band(upper, -0.02, 1.09, th_upper, 0.30, 0.0016, (0.0, 0.5))
        morphs = {}
        for k, (cu, cl) in mcurves.items():
            morphs[f"eye{k}_{S}"] = band(cu, -0.02, 1.09, th_upper, 0.30, 0.0016, (0.0, 0.5))[0]
        add(Pu, Fu, "MAT_EyeLine", UVu, Nu, morphs)
        # lower line
        Pl, Fl, UVl, Nl = band(lower, 0.30, 1.0, lambda s: 0.0011, 0.6, 0.0015, (0.5, 0.75), n=12)
        morphs = {f"eye{k}_{S}": band(cl, 0.30, 1.0, lambda s: 0.0011, 0.6, 0.0015, (0.5, 0.75), n=12)[0]
                  for k, (cu, cl) in mcurves.items()}
        add(Pl, Fl, "MAT_EyeLine", UVl, Nl, morphs)
        # double eyelid line
        def futae(cu):
            return lambda s: cu(s) + 0.0032 + 0.0008 * np.sin(np.pi * np.clip(s, 0, 1))
        Pf, Ff, UVf, Nf = band(futae(upper), 0.22, 0.92, lambda s: 0.0009, 0.5, 0.0014, (0.75, 1.0), n=12)
        morphs = {f"eye{k}_{S}": band(futae(cu), 0.22, 0.92, lambda s: 0.0009, 0.5, 0.0014, (0.75, 1.0), n=12)[0]
                  for k, (cu, cl) in mcurves.items()}
        add(Pf, Ff, "MAT_EyeLine", UVf, Nf, morphs)

        # ---- brow
        def brow_curve(dy_in=0.0, dy_out=0.0, lift=0.0):
            def f(s):
                base_z = zmax + 0.0075 + (0.0035 if fid == 1 else 0.0050) * np.sin(np.pi * np.clip(s * 0.9, 0, 1)) - 0.002 * s
                return base_z + lift + dy_in * (1 - s) + dy_out * s
            return f

        def th_brow(s):
            return 0.0026 * (1 - 0.6 * np.clip(s, 0, 1)) + 0.0005
        bc = brow_curve()
        Pb, Fb_, UVb, Nb_ = band(bc, -0.05, 1.02, th_brow, 0.5, 0.0013, (0.0, 1.0), n=14)
        morphs = {
            "browUp": band(brow_curve(lift=0.0045), -0.05, 1.02, th_brow, 0.5, 0.0013, (0, 1), n=14)[0],
            "browAngry": band(brow_curve(dy_in=-0.0040, dy_out=0.0015), -0.05, 1.02, th_brow, 0.5, 0.0013, (0, 1), n=14)[0],
            "browSad": band(brow_curve(dy_in=0.0040, dy_out=-0.0015), -0.05, 1.02, th_brow, 0.5, 0.0013, (0, 1), n=14)[0],
            "browDown": band(brow_curve(lift=-0.0025), -0.05, 1.02, th_brow, 0.5, 0.0013, (0, 1), n=14)[0],
        }
        add(Pb, Fb_, "MAT_Brow", UVb, Nb_, morphs)

        # ---- blush (static, opacity animated at runtime)
        bxc, bzc = ex + sx * 0.004, ez0 + zmin - 0.0085
        P, N, UVs = [], [], []
        nu_, nv_ = 6, 4
        for i in range(nu_):
            for j in range(nv_):
                x = bxc + (i / (nu_ - 1) - 0.5) * 0.026
                z = bzc + (j / (nv_ - 1) - 0.5) * 0.011
                p, n = proj(x, z, 0.0008)
                P.append(p); N.append(n); UVs.append((i / (nu_ - 1), j / (nv_ - 1)))
        Fbl = grid_faces(nu_, nv_)
        add(np.array(P), Fbl, "MAT_Blush", [[UVs[i] for i in f] for f in Fbl], np.array(N))

    # ---- nose mark
    zn = A["eye_z"] - 0.36 * (A["eye_z"] - base.chin_z)
    P, N, UVs = [], [], []
    for i in range(3):
        for j in range(3):
            x = 0.0012 + (i / 2 - 0.5) * 0.0045
            z = zn + (j / 2 - 0.5) * 0.0055
            p, n = proj(x, z, 0.0007)
            P.append(p); N.append(n); UVs.append((i / 2, j / 2))
    Fn = grid_faces(3, 3)
    add(np.array(P), Fn, "MAT_Nose", [[UVs[i] for i in f] for f in Fn], np.array(N))

    # ---- mouth: interior plate (collapsed at rest) + line band
    zm = A["eye_z"] - 0.66 * (A["eye_z"] - base.chin_z)
    Wm = 0.0125 if fid == 1 else 0.0115

    def mouth_shape(width=1.0, open_h=0.0, smile=0.0, round_=0.0):
        def top(s):
            x = (s - 0.5) * 2
            return zm + smile * (x ** 2) * 0.0026 - 0.0003 * (1 - x ** 2) + 0.0002 * round_ * (1 - x ** 2)
        def bot(s):
            x = (s - 0.5) * 2
            prof = (1 - x ** 2) ** (0.6 if round_ < 0.5 else 0.35)
            return top(s) - max(open_h, 0.00012) * prof
        return top, bot, Wm * width

    MS, MT = 11, 4
    ms_ = np.linspace(0, 1, MS)
    mt_ = np.linspace(0, 1, MT)

    def mouth_plate(top, bot, wid, off=0.0010):
        P, N = [], []
        for s in ms_:
            for t in mt_:
                x = (s - 0.5) * wid
                z = top(s) + t * (bot(s) - top(s))
                p, n = proj(x, z, off)
                P.append(p); N.append(n)
        return np.array(P), np.array(N)

    shapes = {
        "mouthA": dict(width=1.10, open_h=0.0105),
        "mouthI": dict(width=1.35, open_h=0.0032, smile=0.25),
        "mouthU": dict(width=0.62, open_h=0.0055, round_=1.0),
        "mouthE": dict(width=1.22, open_h=0.0060, smile=0.1),
        "mouthO": dict(width=0.80, open_h=0.0090, round_=1.0),
        "mouthSmile": dict(width=1.18, smile=0.9),
        "mouthFrown": dict(width=0.95, smile=-0.7),
    }
    top0, bot0, w0 = mouth_shape()
    Pm, Nm = mouth_plate(top0, bot0, w0)
    Fm = grid_faces(MS, MT)
    UVm = [[(ms_[i // MT], 1 - mt_[i % MT]) for i in f] for f in Fm]
    add(Pm, Fm, "MAT_Mouth", UVm, Nm, {k: mouth_plate(*mouth_shape(**kw))[0] for k, kw in shapes.items()})

    def mouth_line(top, wid):
        P, N, U = [], [], []
        for k, s in enumerate(np.linspace(0, 1, 13)):
            x = (s - 0.5) * wid
            z = top(s)
            th = 0.00085 * (0.35 + 0.65 * math.sin(math.pi * s))
            for j, f in enumerate((-0.5, 0.5)):
                p, n = proj(x, z + th * f, 0.0013)
                P.append(p); N.append(n); U.append((s, float(j)))
        Fl = [(2 * k, 2 * k + 2, 2 * k + 3, 2 * k + 1) for k in range(12)]
        return np.array(P), Fl, [[U[i] for i in f] for f in Fl], np.array(N)
    Pl, Fl, UVl, Nl = mouth_line(top0, w0)
    add(Pl, Fl, "MAT_MouthLine", UVl, Nl, {k: mouth_line(*mouth_shape(**kw)[0::2])[0] for k, kw in shapes.items()})

    Vall = np.concatenate(allV)
    Nall = np.concatenate(allN)
    Wall = {b: np.concatenate(v) for b, v in allW.items()}
    shape_keys = {k: np.concatenate(v) for k, v in keys.items()}
    for k, arr in shape_keys.items():
        assert arr.shape == Vall.shape, (k, arr.shape, Vall.shape)

    # ---- materials (textures are bright; colours set as factors)
    imgs = {
        "white": bl.image_from_array(f"tex_eyewhite_{fid}", tex_eyewhite()),
        "iris": bl.image_from_array(f"tex_iris_{fid}", tex_iris(fid, W, H), alpha=True),
        "hl": bl.image_from_array(f"tex_highlight_{fid}", tex_highlight(fid, W, H), alpha=True),
        "line": bl.image_from_array(f"tex_eyeline_{fid}", tex_eyeline(), alpha=True),
        "brow": bl.image_from_array(f"tex_brow_{fid}", tex_soft_band(256, 64, 0.2, 0.6), alpha=True),
        "mouth": bl.image_from_array(f"tex_mouth_{fid}", tex_mouth()),
        "mline": bl.image_from_array(f"tex_mouthline_{fid}", tex_soft_band(256, 32, 0.25, 0.6), alpha=True),
        "blush": bl.image_from_array(f"tex_blush_{fid}", tex_blush(), alpha=True),
        "nose": bl.image_from_array(f"tex_nose_{fid}", tex_nose(), alpha=True),
    }
    M = {
        "MAT_Skin": bl.pbr_material("MAT_Skin", base_color=SKIN, roughness=0.8),
        "MAT_EyeWhite": bl.pbr_material("MAT_EyeWhite", albedo=imgs["white"], roughness=0.9),
        "MAT_Eye": bl.pbr_material("MAT_Eye", base_color=(0.45, 0.24, 0.14), albedo=imgs["iris"], alpha_from_albedo=True),
        "MAT_EyeHighlight": bl.pbr_material("MAT_EyeHighlight", albedo=imgs["hl"], alpha_from_albedo=True),
        "MAT_EyeLine": bl.pbr_material("MAT_EyeLine", base_color=(0.06, 0.035, 0.03), albedo=imgs["line"], alpha_from_albedo=True),
        "MAT_Brow": bl.pbr_material("MAT_Brow", base_color=(0.12, 0.07, 0.05), albedo=imgs["brow"], alpha_from_albedo=True),
        "MAT_Mouth": bl.pbr_material("MAT_Mouth", albedo=imgs["mouth"]),
        "MAT_MouthLine": bl.pbr_material("MAT_MouthLine", base_color=(0.25, 0.08, 0.07), albedo=imgs["mline"], alpha_from_albedo=True),
        "MAT_Blush": bl.pbr_material("MAT_Blush", albedo=imgs["blush"], alpha_from_albedo=True),
        "MAT_Nose": bl.pbr_material("MAT_Nose", base_color=(0.7, 0.35, 0.3), albedo=imgs["nose"], alpha_from_albedo=True),
    }
    obj = bl.make_mesh(f"face_{fid:02d}", Vall, allF, allM, M, uv_per_corner=allUV, weights=Wall, normals=Nall)
    # shape keys
    obj.shape_key_add(name="Basis", from_mix=False)
    for k in sorted(shape_keys):
        sk = obj.shape_key_add(name=k, from_mix=False)
        sk.data.foreach_set("co", shape_keys[k].astype(np.float32).ravel())
    return obj


SKIN = (1.0, 0.80, 0.70)


# ============================================================== hair (solid locks)
def simulate_locks(base: Base, style, rng):
    V = base.V
    head = [f[0] for f in base.head_faces]
    hv = np.array(sorted({i for f in head for i in f}))
    hc = base.head_center.copy()
    top_z = V[hv, 2].max()
    ze = base.anime["eye_z"]
    chin_z = base.chin_z
    neck_z = base.bone("Neck")["head"][2]
    bvh_head = bvh_from(V + base.N0 * 0.0015, head)
    torso_f = [f[0] for f in base.torso_faces]
    bvh_body = bvh_from(V + base.N0 * 0.028, torso_f)

    def hairline(p):
        az = abs(math.degrees(math.atan2(p[0] - hc[0], -(p[1] - hc[1]))))
        tab = [(0, 0.052), (30, 0.048), (55, 0.040), (75, 0.030), (95, 0.010), (125, -0.03), (150, -0.052), (180, -0.06)]
        for (a0, z0), (a1, z1) in zip(tab, tab[1:]):
            if az <= a1:
                return ze + z0 + (z1 - z0) * (az - a0) / (a1 - a0)
        return ze - 0.06

    tris = []
    for f in head:
        p = V[list(f)]
        c = p.mean(0)
        nrm = np.cross(p[1] - p[0], p[2] - p[0])
        if c[2] < hairline(c) or np.linalg.norm(c - hc) < 0.075 or nrm.dot(c - hc) <= 0:
            continue
        tris.append((p, np.linalg.norm(nrm)))
    areas = np.array([a for _, a in tris])
    cfg = {"bob": dict(n=120, end=chin_z + 0.004, step=0.016, w=(0.022, 0.034)),
           "long": dict(n=125, end=base.bone("Spine1")["head"][2] - 0.01, step=0.024, w=(0.026, 0.04))}[style]
    picks = rng.choice(len(tris), size=cfg["n"], p=areas / areas.sum())
    crown = np.array([hc[0], hc[1] + 0.035, top_z - 0.012])
    locks = []
    down = np.array([0, 0, -1.0])
    for pi in picks:
        p, _ = tris[pi]
        a, b = rng.uniform(0, 1, 2)
        if a + b > 1:
            a, b = 1 - a, 1 - b
        root = p[0] + a * (p[1] - p[0]) + b * (p[2] - p[0])
        loc, nrm, _, _ = bvh_head.find_nearest(Vector(root))
        root = np.array(loc); n = np.array(nrm)
        rel = root - hc
        az = abs(math.degrees(math.atan2(rel[0], -rel[1])))
        side = np.sign(rel[0]) if abs(rel[0]) > 0.003 else rng.choice([-1, 1])
        bang = az < 40 and root[2] > ze + 0.03 and root[1] < crown[1] - 0.04
        layer = rng.uniform(0.003, 0.016)
        if bang:
            d = np.array([rel[0] * 2.0 + side * 0.05, -1.0, -0.6])
            end = ze + 0.012 + rng.uniform(-0.004, 0.004) + 0.010 * min(1, abs(rel[0]) / 0.045)
            g = 0.32
        else:
            if root[1] < crown[1] - 0.01:
                a_ = np.array([side, 0.0, 0.0])
            else:
                a_ = np.array([rel[0], root[1] - crown[1], 0.0]); a_ /= np.linalg.norm(a_) + 1e-9
            d = a_ * 0.75 + down
            end = cfg["end"] + rng.uniform(-0.012, 0.012)
            if style == "bob":
                end -= 0.012 * np.clip(-rel[1] / 0.07, 0, 1)
            g = 0.2
        fb = -1.0 if (style == "long" and az < 50 and rng.uniform() < 0.45) else 1.0
        d = d - n * d.dot(n)
        if d[2] > -0.25:
            d[2] = -0.25
        pts = [root - n * 0.002]
        cur = root.copy()
        for it in range(80):
            d = d + down * (g if not (style == "long" and cur[2] < neck_z + 0.02) else 1.5)
            d /= np.linalg.norm(d)
            nxt = cur + d * cfg["step"]
            grow = min(1.0, len(pts) / 4.0)
            off = 0.004 + layer * grow
            loc, nn, _, dist = bvh_head.find_nearest(Vector(nxt))
            if loc is not None:
                loc = np.array(loc); nn = np.array(nn)
                if (nxt - loc).dot(nn) < off and dist < 0.07:
                    nxt = loc + nn * off
            if nxt[2] < ze + 0.012 and nxt[2] > (chin_z - 0.03 if style == "bob" else chin_z - 0.06) and nxt[1] < hc[1] + 0.01 and not bang:
                fw = 0.078 + layer * 0.6
                if abs(nxt[0] - hc[0]) < fw:
                    nxt[0] = hc[0] + side * fw
            rr = np.array([nxt[0] - hc[0], nxt[1] - hc[1]])
            if np.linalg.norm(rr) > 0.16 and (style == "bob" or nxt[2] > neck_z + 0.03):
                nxt[:2] = hc[:2] + rr / np.linalg.norm(rr) * 0.16
            if style == "bob" and nxt[2] < ze:
                rl = np.linalg.norm(rr)
                minr = 0.08 + layer * 0.9
                if rl < minr:
                    nxt[:2] = hc[:2] + rr / (rl + 1e-9) * minr
            if style == "long" and nxt[2] < neck_z + 0.03:
                ax2 = np.array([0.0, base.bone("Spine2")["head"][1]])
                for _k in range(4):
                    loc, nn, _, dist = bvh_body.find_nearest(Vector(nxt))
                    if loc is None:
                        break
                    loc = np.array(loc); nn = np.array(nn)
                    pen = 0.003 + layer * 0.4 - (nxt - loc).dot(nn)
                    if pen <= 0:
                        break
                    radv = np.array([nn[0] * 0.25, nn[1] + fb * 0.8]); radv /= np.linalg.norm(radv) + 1e-9
                    nxt[:2] += radv * (pen + 0.001)
                if fb < 0 and abs(nxt[0]) < 0.10:
                    nxt[0] = side * 0.10
            if len(pts) > 3 and nxt[2] > cur[2] - 0.002:
                nxt[2] = cur[2] - 0.002
            d = (nxt - cur) / (np.linalg.norm(nxt - cur) + 1e-9)
            cur = nxt
            pts.append(cur.copy())
            if cur[2] < end:
                break
        pts = np.array(pts)
        if len(pts) < 3:
            continue
        if style == "bob" and not bang:
            m_ = len(pts)
            for i in range(int(m_ * 0.65), m_):
                t = (i - m_ * 0.65) / (m_ * 0.35)
                rr = pts[i, :2] - hc[:2]
                pts[i, :2] -= rr / (np.linalg.norm(rr) + 1e-9) * 0.012 * t * t
        locks.append(dict(pts=pts, bang=bang, width=rng.uniform(*cfg["w"]) * (0.8 if bang else 1.0),
                          az=math.atan2(rel[0], -rel[1]), side=side, layer=layer))
    return locks


def hair_chains(base: Base, hid, locks, n_sectors, nbones):
    """Group locks by azimuth and create a bone chain per group from the mean path."""
    groups = {}
    for k, L in enumerate(locks):
        if L["bang"]:
            key = ("bang", int(np.clip((L["pts"][0][0] + 0.06) / 0.04, 0, 2)))
        else:
            sec = int(((L["az"] + math.pi) / (2 * math.pi)) * n_sectors) % n_sectors
            key = ("sec", sec)
        groups.setdefault(key, []).append(k)
    bones, chains, lock_chain = {}, [], {}
    for gi, (key, ids) in enumerate(sorted(groups.items())):
        nb = 2 if key[0] == "bang" else nbones
        # resample each lock (from f=0.2 to 1) and average
        samples = []
        for k in ids:
            P = locks[k]["pts"]
            seg = np.linalg.norm(np.diff(P, axis=0), axis=1)
            cum = np.concatenate([[0], np.cumsum(seg)])
            L = cum[-1]
            fs = np.linspace(0.2, 1.0, nb + 1)
            samples.append(np.array([P[np.searchsorted(cum, f * L, side="right") - 1] for f in fs]))
        path = np.mean(samples, axis=0)
        names = []
        for j in range(nb):
            name = f"hair{hid:02d}_{key[0]}{key[1]}_{j}"
            parent = "mixamorig:Head" if j == 0 else names[-1]
            bones[name] = dict(head=path[j], tail=path[j + 1], roll=0.0, parent=parent, connect=j > 0)
            names.append(name)
        end = f"hair{hid:02d}_{key[0]}{key[1]}_end"
        bones[end] = dict(head=path[nb], tail=path[nb] + (path[nb] - path[nb - 1]) * 0.3, roll=0.0, parent=names[-1], connect=True)
        chains.append(names + [end])
        for k in ids:
            lock_chain[k] = (gi, names, nb)
    return bones, chains, lock_chain


def build_hair_anime(base: Base, hid, locks, lock_chain, chains):
    R = 6
    V, F, UV, N = [], [], [], []
    W = {b: [] for b in base.bone_names}
    extra_bones = sorted({b for c in chains for b in c})
    for b in extra_bones:
        W[b] = []
    hc = base.head_center
    bvh = bvh_from(base.V, [f[0] for f in base.head_faces])
    for k, L in enumerate(locks):
        P = L["pts"]
        K = len(P)
        seg = np.linalg.norm(np.diff(P, axis=0), axis=1)
        cum = np.concatenate([[0], np.cumsum(seg)])
        fpos = cum / max(cum[-1], 1e-6)
        gi, names, nb = lock_chain[k]
        base_i = len(V)
        w0, th0 = L["width"] / 2, 0.0035 + L["layer"] * 0.15
        for i in range(K):
            t = P[min(i + 1, K - 1)] - P[max(i - 1, 0)]
            t /= np.linalg.norm(t) + 1e-9
            loc, nn, _, _ = bvh.find_nearest(Vector(P[i]))
            out = np.array(nn) if nn is not None else (P[i] - hc)
            out = out - t * out.dot(t)
            out /= np.linalg.norm(out) + 1e-9
            sd = np.cross(t, out)
            f = fpos[i]
            taper = (1 - f ** 1.8) * (0.55 + 0.45 * min(1, f / 0.12 + 0.5))
            a = max(w0 * taper, 0.0006)
            bth = max(th0 * (1 - f ** 1.5), 0.0005)
            for r in range(R):
                ph = 2 * math.pi * r / R
                pos = P[i] + sd * a * math.cos(ph) + out * bth * math.sin(ph) * (1.0 if math.sin(ph) > 0 else 0.6)
                V.append(pos)
                nrm = sd * math.cos(ph) * 0.6 + out * (math.sin(ph) + 0.6)
                N.append(nrm / (np.linalg.norm(nrm) + 1e-9))
            # weights along the chain
            ws = {}
            if f < 0.2:
                hw = 1 - smoothstep(0.08, 0.2, f)
                ws["mixamorig:Head"] = hw
                ws[names[0]] = 1 - hw
            else:
                x = (f - 0.2) / 0.8 * nb
                j0 = min(int(x), nb - 1)
                fr = min(x - j0, 1.0)
                ws[names[j0]] = 1 - fr
                if j0 + 1 < nb:
                    ws[names[j0 + 1]] = fr
                else:
                    ws[names[j0]] = 1.0
            for b in W:
                W[b].extend([ws.get(b, 0.0)] * R)
        for i in range(K - 1):
            for r in range(R):
                r1 = (r + 1) % R
                a0 = base_i + i * R
                F.append((a0 + r, a0 + r1, a0 + R + r1, a0 + R + r))
                UV.append([(r / R, fpos[i]), ((r + 1) / R, fpos[i]), ((r + 1) / R, fpos[i + 1]), (r / R, fpos[i + 1])])
    # scalp cap
    V0 = base.V
    ze = base.anime["eye_z"]
    head = [f[0] for f in base.head_faces]

    def outer(p):
        c = p.mean(0)
        nrm = np.cross(p[1] - p[0], p[2] - p[0])
        return np.linalg.norm(c - hc) > 0.075 and nrm.dot(c - hc) > 0
    def hairline(p):
        az = abs(math.degrees(math.atan2(p[0] - hc[0], -(p[1] - hc[1]))))
        tab = [(0, 0.058), (30, 0.054), (55, 0.046), (75, 0.036), (95, 0.016), (125, -0.024), (150, -0.046), (180, -0.054)]
        for (a0, z0), (a1, z1) in zip(tab, tab[1:]):
            if az <= a1:
                return ze + z0 + (z1 - z0) * (az - a0) / (a1 - a0)
        return ze - 0.054
    cap = [f for f in head if V0[list(f), 2].mean() > hairline(V0[list(f)].mean(0)) and outer(V0[list(f)])]
    Fc, used, m = remap_faces(cap)
    Pc = V0[used] + base.N0[used] * 0.0045
    off = len(V)
    V.extend(list(Pc)); N.extend(list(base.N0[used]))
    F.extend([tuple(i + off for i in f) for f in Fc])
    UV.extend([[(0.5, 0.05)] * len(f) for f in Fc])
    for b in W:
        W[b].extend([1.0 if b == "mixamorig:Head" else 0.0] * len(Pc))
    V = np.array(V); N = np.array(N)
    Wd = {b: np.array(v) for b, v in W.items()}
    img = bl.image_from_array(f"tex_hairlock_{hid}", tex_hair_lock())
    mat = bl.pbr_material("MAT_Hair", base_color=(0.16, 0.10, 0.08), albedo=img, roughness=0.6)
    obj = bl.make_mesh(f"hair_{hid:02d}", V, F, ["MAT_Hair"] * len(F), {"MAT_Hair": mat}, uv_per_corner=UV, weights=Wd, normals=N)
    # spring-bone metadata used by the runtime hair physics
    metadata = {
        "vrmSpringBone": {
            "chains": chains,
            "stiffness": 0.28,
            "drag": 0.18,
            "gravity": 0.04,
            "hitRadius": 0.012,
        }
    }
    return obj, metadata


def tex_hair_lock(n_u=128, n_v=256):
    """Bright, mostly flat (toon) with a few strand lines and darker roots/tips."""
    rng = np.random.default_rng(11)
    u = (np.arange(n_u)[None, :] + 0.5) / n_u
    v = (np.arange(n_v)[:, None] + 0.5) / n_v     # v=0 top row = tip? row0 = v=1 in glTF → root at bottom of image
    base = np.ones((n_v, n_u)) * 0.92
    for _ in range(9):
        cu = rng.uniform(0, 1)
        base -= 0.10 * np.exp(-((((u - cu + 0.5) % 1) - 0.5) / 0.012) ** 2)
    shade = 0.82 + 0.18 * np.clip(1 - np.abs(v - 0.55) / 0.55, 0, 1)
    img = np.clip(base * shade, 0, 1)
    return np.stack([img] * 3, -1)
