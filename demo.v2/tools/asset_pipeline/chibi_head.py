"""Chibi head: round head mesh + anime face plates (with expression shape keys) + clumpy SDF hair.

Everything here is built in the final chibi space and weighted 100 % to mixamorig:Head.
Material names match the anime pipeline so the app's FaceController / toon materials work unchanged.
"""
from __future__ import annotations

import math

import numpy as np

import anime as A
import bl
import chibi
from build_assets import vertex_normals

HEAD = "mixamorig:Head"


# ===================================================================== head mesh
def head_mesh(center, a, b, c, nu=72, nv=48):
    """Round chibi head: wide cranium, soft cheeks, small chin. Returns V, F, N, UV-less."""
    V, F = [], []
    lat = np.linspace(-math.pi / 2, math.pi / 2, nv + 1)[1:-1]
    lon = np.linspace(0, 2 * math.pi, nu, endpoint=False)
    for la in lat:
        for lo in lon:
            V.append((math.cos(la) * math.sin(lo), -math.cos(la) * math.cos(lo), math.sin(la)))
    V = np.array(V)
    bot = len(V)
    top = bot + 1
    V = np.vstack([V, [[0, 0, -1], [0, 0, 1]]])
    nl = len(lat)
    for i in range(nl - 1):
        for j in range(nu):
            p, q = i * nu + j, i * nu + (j + 1) % nu
            F.append((p, q, q + nu, p + nu))
    for j in range(nu):
        F.append((bot, (j + 1) % nu, j))
        F.append((top, (nl - 1) * nu + j, (nl - 1) * nu + (j + 1) % nu))
    x, y, z = V[:, 0], V[:, 1], V[:, 2]
    lower = np.clip(-z, 0, 1)
    front = np.clip(-y, 0, 1)
    X, Y, Z = a * x, b * y, c * z
    # jaw: narrower towards a small, soft chin (front only)
    X *= 1 - 0.24 * lower ** 1.7 * (0.35 + 0.65 * front)   # round, soft jaw
    Y *= 1 - 0.18 * lower ** 2 * front
    Z -= 0.012 * lower ** 3 * front
    # round cheeks just below the eyes
    cheek = np.exp(-((z + 0.38) / 0.22) ** 2) * front ** 1.5
    X += np.sign(x) * 0.010 * cheek * np.abs(x)
    # flatter face front, fuller back of the head
    Y = np.where(y < 0, Y * (1 - 0.10 * front ** 2 * (1 - lower)), Y)   # back not fuller: round from every angle
    P = np.stack([X, Y, Z], 1) + center
    N = vertex_normals(P, F)
    return P, F, N


# ===================================================================== textures
def _uv(n):
    u = (np.arange(n)[None, :] + 0.5) / n * np.ones((n, 1))
    v = 1 - (np.arange(n)[:, None] + 0.5) / n * np.ones((1, n))
    return u, v


def tex_iris_chibi(n=512):
    """Big anime iris: dark top → bright bottom, ring, pupil, glow crescent (grey, tinted by eye_color)."""
    u, v = _uv(n)
    cu, cv, ru, rv = 0.5, 0.45, 0.44, 0.47     # big iris: little white around it (focused look)
    e = A._ellipse(u, v, cu, cv, ru, rv)
    r = np.sqrt(e)
    grad = np.clip((v - (cv - rv)) / (2 * rv), 0, 1)
    base = 1.0 - 0.72 * grad ** 1.1
    th = np.arctan2((v - cv) / rv, (u - cu) / ru)
    streak = 0.5 + 0.5 * np.sin(th * 19) * np.sin(th * 5 + 1.1)
    base *= 0.9 + 0.1 * streak * (r > 0.4)
    base *= 1 - 0.7 * np.clip((r - 0.78) / 0.22, 0, 1)
    pe = A._ellipse(u, v, cu, cv + 0.03, ru * 0.40, rv * 0.40)
    pupil = np.clip((1.12 - pe) / 0.25, 0, 1)
    base *= 1 - 0.8 * pupil
    cres = np.clip(1 - A._ellipse(u, v, cu, cv - rv * 0.55, ru * 0.62, rv * 0.24), 0, 1)
    base = np.clip(base + 0.35 * cres * (1 - pupil), 0, 1)
    a = np.clip((1 - e) / 0.05, 0, 1)
    return np.concatenate([np.stack([base] * 3, -1), a[..., None]], -1)


def tex_highlight_chibi(n=512):
    u, v = _uv(n)
    big = A._ellipse(u, v, 0.36, 0.68, 0.18, 0.165)     # large catch lights (upper left + lower right)
    small = A._ellipse(u, v, 0.64, 0.29, 0.085, 0.075)
    spark = A._ellipse(u, v, 0.70, 0.64, 0.032, 0.03)
    a = np.maximum.reduce([np.clip((1 - big) / 0.12, 0, 1), np.clip((1 - small) / 0.2, 0, 1) * 0.95,
                           np.clip((1 - spark) / 0.3, 0, 1) * 0.8])
    return np.concatenate([np.ones((n, n, 3)), a[..., None]], -1)


def tex_eyeline_chibi(n_u=512, n_v=256):
    """Atlas rows (v from top): [0,0.5) thick upper lid line with a few lashes, [0.5,0.75) lower line."""
    A_ = np.zeros((n_v, n_u))
    u = (np.arange(n_u)[None, :] + 0.5) / n_u
    vv = (np.arange(n_v)[:, None] + 0.5) / n_v
    b = vv / 0.5
    core = np.clip(1 - np.abs(b - 0.68) / 0.26, 0, 1) ** 0.5
    A_ = np.where(vv < 0.5, core, A_)
    for cu, h in ((0.80, 0.38), (0.90, 0.48), (0.97, 0.42)):     # three lashes at the outer corner
        spike = np.clip(1 - np.abs(u - cu - 0.08 * (0.45 - b)) / (0.018 * np.clip((b - (0.45 - h)) / h, 0, 1) + 1e-4), 0, 1)
        spike *= (b < 0.5) & (b > 0.45 - h)
        A_ = np.where(vv < 0.5, np.maximum(A_, spike), A_)
    A_[: n_v // 2] *= np.clip(u / 0.05, 0, 1) * np.clip((1 - u) / 0.03, 0, 1)
    b2 = (vv - 0.5) / 0.25
    low = np.clip(1 - np.abs(b2 - 0.5) / 0.32, 0, 1) * np.clip((u - 0.1) / 0.3, 0, 1) * np.clip((1 - u) / 0.15, 0, 1)
    A_ = np.where((vv >= 0.5) & (vv < 0.75), low * 0.9, A_)
    return np.concatenate([np.ones((n_v, n_u, 3)), A_[..., None]], -1)


# ===================================================================== face
LOCK_R = (1.3, 0.7, 1.05, 1.4, 0.75, 1.15, 0.62)   # thick / thin clump radii (× the base radius), cycled
EMPHASIS = 1.3   # crown tuft (ahoge) size: signature parts are drawn larger than life

# face variants: eye outline / brow / mouth at rest (expression shape keys are built from these)
FACES = {
    # にこにこ: round eyes, outer corners slightly up, small smile
    101: dict(name="face_101", zi=0.012, zo=0.016, up_amp=0.058, up_pk=0.46, up_p=0.55, lo_amp=0.013,
              brow_th=1.0, brow_tilt=0.0, brow_lift=0.0, mouth=dict(smile=0.65)),
    # おっとり (たれ目): outer corners a little down (not so much that it reads sad), level thick soft brows,
    # mouth a little open in a smile
    102: dict(name="face_102", zi=0.018, zo=0.004, up_amp=0.055, up_pk=0.40, up_p=0.62, lo_amp=0.011,
              brow_th=1.7, brow_tilt=0.0, brow_lift=-0.002, mouth=dict(width=1.1, open_h=0.006, smile=0.75)),
    # げんき (boy): round eyes with the outer corners a little up, short thick brows raised at the outer end,
    # a wide open grin
    103: dict(name="face_103", zi=0.010, zo=0.020, up_amp=0.052, up_pk=0.5, up_p=0.55, lo_amp=0.014,
              brow_th=2.0, brow_tilt=0.0, brow_lift=0.002, mouth=dict(width=1.3, open_h=0.011, smile=0.95)),
}


def build_head_face(bones, fid=101):
    FV = FACES[fid]
    J = np.asarray(bones[HEAD]["head"], float)
    a, b, c = chibi.HEAD_W / 2, chibi.HEAD_D / 2, chibi.HEAD_H / 2
    chin_z = J[2] - 0.016
    center = np.array([0.0, J[1] - 0.012, chin_z + c])
    Vh, Fh, Nh = head_mesh(center, a, b, c)
    dz = chin_z - Vh[:, 2].min()
    Vh[:, 2] += dz
    center[2] += dz
    top_z = Vh[:, 2].max()

    allV, allN, allF, allM, allUV = [Vh], [Nh], list(Fh), ["MAT_Skin"] * len(Fh), [[(0.5, 0.5)] * len(f) for f in Fh]
    keys: dict[str, list] = {}

    def add(Vp, Fp, mat, UVp, Np, morphs=None):
        off = sum(len(x) for x in allV)
        allV.append(np.asarray(Vp)); allN.append(np.asarray(Np))
        allF.extend([tuple(i + off for i in f) for f in Fp]); allM.extend([mat] * len(Fp)); allUV.extend(UVp)
        morphs = morphs or {}
        for kname in set(list(keys.keys()) + list(morphs.keys())):
            if kname not in keys:
                keys[kname] = [x.copy() for x in allV[:-1]]
            keys[kname].append(np.asarray(morphs.get(kname, Vp)))

    proj = A.Projector(Vh, Fh)
    H = chibi.HEAD_H
    eye_z = chin_z + 0.40 * H        # big eyes in the lower half: eye line 60 % down from the crown (spec 55–60 %)
    eye_x = 0.064 * chibi.HEAD_W / 0.31   # a little closer together (focused look); follows the head width
    W = 0.078                        # one eye ≈ 22 % of the face width (spec 20–25 %)
    # ---- eye outline (metres, 0 = corner line); round, tall chibi eye
    zi, zo = FV["zi"], FV["zo"]

    def bump(s, pk, p):
        s = np.clip(s, 0, 1)
        x = np.where(s < pk, s / pk * 0.5, 0.5 + (s - pk) / (1 - pk) * 0.5)
        return np.sin(np.pi * x) ** p

    def upper(s):
        return zi + (zo - zi) * s + FV["up_amp"] * bump(s, FV["up_pk"], FV["up_p"])

    def lower(s):
        return zi + (zo - zi) * s - FV["lo_amp"] * bump(s, 0.52, 0.8)

    def closed(s):      # gentle "︶" arc
        return lower(s) + 0.30 * (upper(s) - lower(s)) - 0.006 * np.sin(np.pi * np.clip(s, 0, 1))

    def arch(s):        # happy "^" arc
        return 0.5 * (lower(0) + lower(1)) + 0.010 + 0.016 * np.sin(np.pi * np.clip(s, 0, 1)) ** 1.2

    mcurves = {
        "Close": (closed, closed),
        "Smile": (arch, arch),
        "Wide": (lambda s: upper(s) + 0.14 * (upper(s) - lower(s)) * np.sin(np.pi * np.clip(s, 0, 1)), lower),
        # (upper kept above the lower lid: at the outer corner it crossed and flipped the white plate)
        "Angry": (lambda s: np.maximum(upper(s) - 0.016 * np.clip(1 - s / 0.65, 0, 1) - 0.004, lower(s) + 0.008),
                  lambda s: lower(s) + 0.002),
        "Sad": (lambda s: upper(s) - 0.012 * np.clip((s - 0.35) / 0.65, 0, 1) - 0.002, lower),
        "Half": (lambda s: lower(s) + 0.55 * (upper(s) - lower(s)), lower),
    }
    NS, NT = 17, 9
    ss, tt = np.linspace(0, 1, NS), np.linspace(0, 1, NT)
    zmin, zmax = min(lower(ss).min(), 0.0), upper(ss).max()
    for side in ("l", "r"):
        sx = 1 if side == "l" else -1
        S = "L" if side == "l" else "R"
        ex = eye_x * sx
        ez0 = eye_z - (zmax + zmin) / 2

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
                u = (x - (ex - W / 2)) / W
                uvs_box.append((u, (z - ez0 - zmin) / (zmax - zmin)))   # not mirrored: highlights on the same side
        Fg = A.grid_faces(NS, NT)
        UV = [[uvs_box[i] for i in f] for f in Fg]
        for mat, off in (("MAT_EyeWhite", 0.0010), ("MAT_Eye", 0.0016), ("MAT_EyeHighlight", 0.0022)):
            P, N = plate(upper, lower, off)
            morphs = {f"eye{k}_{S}": plate(cu, cl, off)[0] for k, (cu, cl) in mcurves.items()}
            add(P, Fg, mat, UV, N, morphs)

        def band(curve, s0, s1, th_fn, inside, off, vrow, n=22):
            P, N, U = [], [], []
            for s in np.linspace(s0, s1, n):
                se = min(max(s, 0), 1)
                z = curve(se)
                if s > 1:
                    z = curve(1) + (s - 1) * 0.30 * W
                ds = 0.01
                z2 = curve(min(se + ds, 1)) if s <= 1 else z + ds * 0.30 * W
                dx = ds * W
                nrm2 = np.array([-(z2 - z) * sx, dx])
                nrm2 /= np.linalg.norm(nrm2) + 1e-9
                th = th_fn(s)
                x0, z0 = to_xz(s, z)
                for j, f in enumerate((-inside, 1 - inside)):
                    p, nn = proj(x0 + nrm2[0] * th * f, z0 + nrm2[1] * th * f, off)
                    P.append(p); N.append(nn)
                    U.append(((s - s0) / (s1 - s0), vrow[0] if j == 1 else vrow[1]))
            Fb = [(2 * k, 2 * k + 2, 2 * k + 3, 2 * k + 1) for k in range(n - 1)]
            return np.array(P), Fb, [[U[i] for i in f] for f in Fb], np.array(N)

        def th_upper(s):
            core = 0.0042 + 0.0030 * np.clip(s, 0, 1)
            if s > 1:
                core *= max(0.0, 1 - (s - 1) / 0.08)
            if s < 0.05:
                core *= 0.45 + 0.55 * s / 0.05
            return core * 2.0
        args_u = (-0.03, 1.07, th_upper, 0.28, 0.0028, (0.0, 0.5))
        Pu, Fu, UVu, Nu = band(upper, *args_u)
        add(Pu, Fu, "MAT_EyeLine", UVu, Nu, {f"eye{k}_{S}": band(cu, *args_u)[0] for k, (cu, cl) in mcurves.items()})
        args_l = (0.18, 0.98, lambda s: 0.0021, 0.6, 0.0026, (0.5, 0.75))
        Pl, Fl, UVl, Nl = band(lower, *args_l, n=14)
        add(Pl, Fl, "MAT_EyeLine", UVl, Nl, {f"eye{k}_{S}": band(cl, *args_l, n=14)[0] for k, (cu, cl) in mcurves.items()})

        # ---- brow: short soft arc, partly under the bangs
        def brow_curve(dy_in=0.0, dy_out=0.0, lift=0.0):
            def f(s):
                return (zmax + 0.016 + 0.006 * np.sin(np.pi * np.clip(s * 0.9, 0, 1)) - 0.003 * s + lift + dy_in * (1 - s) + dy_out * s
                        + FV["brow_lift"] + FV["brow_tilt"] * (0.5 - s))
            return f

        def th_brow(s):
            return (0.0042 * (1 - 0.55 * np.clip(s, 0, 1)) + 0.0008) * FV["brow_th"]
        args_b = (0.05, 0.92, th_brow, 0.5, 0.0024, (0.0, 1.0))
        Pb, Fb_, UVb, Nb_ = band(brow_curve(), *args_b, n=14)
        add(Pb, Fb_, "MAT_Brow", UVb, Nb_, {
            "browUp": band(brow_curve(lift=0.008), *args_b, n=14)[0],
            "browAngry": band(brow_curve(dy_in=-0.008, dy_out=0.003), *args_b, n=14)[0],
            "browSad": band(brow_curve(dy_in=0.008, dy_out=-0.003), *args_b, n=14)[0],
            "browDown": band(brow_curve(lift=-0.005), *args_b, n=14)[0],
        })

        # ---- blush
        bxc, bzc = ex + sx * 0.010, ez0 + zmin - 0.010
        P, N, UVs = [], [], []
        for i in range(7):
            for j in range(5):
                p, n = proj(bxc + (i / 6 - 0.5) * 0.060, bzc + (j / 4 - 0.5) * 0.027, 0.0012)
                P.append(p); N.append(n); UVs.append((i / 6, j / 4))
        Fbl = A.grid_faces(7, 5)
        add(np.array(P), Fbl, "MAT_Blush", [[UVs[i] for i in f] for f in Fbl], np.array(N))

    # ---- nose: tiny mark
    zn = chin_z + 0.255 * H
    P, N, UVs = [], [], []
    for i in range(3):
        for j in range(3):
            p, n = proj((i / 2 - 0.5) * 0.006, zn + (j / 2 - 0.5) * 0.007, 0.0010)
            P.append(p); N.append(n); UVs.append((i / 2, j / 2))
    Fn = A.grid_faces(3, 3)
    add(np.array(P), Fn, "MAT_Nose", [[UVs[i] for i in f] for f in Fn], np.array(N))

    # ---- mouth: small; slight smile at rest
    zm = chin_z + 0.15 * H
    Wm = 0.019                       # tiny mouth

    def mouth_shape(width=1.0, open_h=0.0, smile=0.35, round_=0.0):
        """(the rest pose of this face: FV['mouth'] overrides the defaults)"""
        def top(s):
            x = (s - 0.5) * 2
            return zm + smile * (x ** 2) * 0.0050 - 0.0006 * (1 - x ** 2) + 0.0004 * round_ * (1 - x ** 2)

        def bot(s):
            x = (s - 0.5) * 2
            prof = (1 - x ** 2) ** (0.6 if round_ < 0.5 else 0.35)
            return top(s) - max(open_h, 0.0002) * prof
        return top, bot, Wm * width

    MS, MT = 13, 5
    ms_, mt_ = np.linspace(0, 1, MS), np.linspace(0, 1, MT)

    def mouth_plate(top, bot, wid, off=0.0016):
        P, N = [], []
        for s in ms_:
            for t in mt_:
                p, n = proj((s - 0.5) * wid, top(s) + t * (bot(s) - top(s)), off)
                P.append(p); N.append(n)
        return np.array(P), np.array(N)

    shapes = {
        "mouthA": dict(width=1.05, open_h=0.019, smile=0.2),
        "mouthI": dict(width=1.3, open_h=0.006, smile=0.5),
        "mouthU": dict(width=0.6, open_h=0.010, round_=1.0, smile=0.0),
        "mouthE": dict(width=1.2, open_h=0.011, smile=0.3),
        "mouthO": dict(width=0.8, open_h=0.016, round_=1.0, smile=0.0),
        "mouthSmile": dict(width=1.25, smile=1.1, open_h=0.004),
        "mouthFrown": dict(width=0.95, smile=-0.8),
    }
    top0, bot0, w0 = mouth_shape(**FV["mouth"])
    Pm, Nm = mouth_plate(top0, bot0, w0)
    Fm = A.grid_faces(MS, MT)
    UVm = [[(ms_[i // MT], 1 - mt_[i % MT]) for i in f] for f in Fm]
    add(Pm, Fm, "MAT_Mouth", UVm, Nm, {k: mouth_plate(*mouth_shape(**kw))[0] for k, kw in shapes.items()})

    def mouth_line(top, wid):
        P, N, U = [], [], []
        for s in np.linspace(0, 1, 15):
            th = 0.0016 * (0.35 + 0.65 * math.sin(math.pi * s))
            for j, f in enumerate((-0.5, 0.5)):
                p, n = proj((s - 0.5) * wid, top(s) + th * f, 0.0021)
                P.append(p); N.append(n); U.append((s, float(j)))
        Fl = [(2 * k, 2 * k + 2, 2 * k + 3, 2 * k + 1) for k in range(14)]
        return np.array(P), Fl, [[U[i] for i in f] for f in Fl], np.array(N)
    Pl, Fl, UVl, Nl = mouth_line(top0, w0)
    add(Pl, Fl, "MAT_MouthLine", UVl, Nl, {k: mouth_line(*mouth_shape(**kw)[0::2])[0] for k, kw in shapes.items()})

    Vall, Nall = np.concatenate(allV), np.concatenate(allN)
    shape_keys = {k: np.concatenate(v) for k, v in keys.items()}
    imgs = {
        "white": bl.image_from_array("ctex_eyewhite", A.tex_eyewhite()),
        "iris": bl.image_from_array("ctex_iris", tex_iris_chibi(), alpha=True),
        "hl": bl.image_from_array("ctex_highlight", tex_highlight_chibi(), alpha=True),
        "line": bl.image_from_array("ctex_eyeline", tex_eyeline_chibi(), alpha=True),
        "brow": bl.image_from_array("ctex_brow", A.tex_soft_band(256, 64, 0.25, 0.6), alpha=True),
        "mouth": bl.image_from_array("ctex_mouth", A.tex_mouth()),
        "mline": bl.image_from_array("ctex_mouthline", A.tex_soft_band(256, 32, 0.3, 0.6), alpha=True),
        "blush": bl.image_from_array("ctex_blush", A.tex_blush(), alpha=True),
        "nose": bl.image_from_array("ctex_nose", A.tex_nose(), alpha=True),
    }
    M = {
        "MAT_Skin": bl.pbr_material("MAT_Skin", base_color=chibi.SKIN, roughness=0.8),
        "MAT_EyeWhite": bl.pbr_material("MAT_EyeWhite", albedo=imgs["white"], roughness=0.9),
        "MAT_Eye": bl.pbr_material("MAT_Eye", base_color=(0.30, 0.55, 0.9), albedo=imgs["iris"], alpha_from_albedo=True),
        "MAT_EyeHighlight": bl.pbr_material("MAT_EyeHighlight", albedo=imgs["hl"], alpha_from_albedo=True),
        "MAT_EyeLine": bl.pbr_material("MAT_EyeLine", base_color=(0.10, 0.05, 0.04), albedo=imgs["line"], alpha_from_albedo=True),
        "MAT_Brow": bl.pbr_material("MAT_Brow", base_color=(0.25, 0.15, 0.10), albedo=imgs["brow"], alpha_from_albedo=True),
        "MAT_Mouth": bl.pbr_material("MAT_Mouth", albedo=imgs["mouth"]),
        "MAT_MouthLine": bl.pbr_material("MAT_MouthLine", base_color=(0.35, 0.10, 0.08), albedo=imgs["mline"], alpha_from_albedo=True),
        "MAT_Blush": bl.pbr_material("MAT_Blush", albedo=imgs["blush"], alpha_from_albedo=True),
        "MAT_Nose": bl.pbr_material("MAT_Nose", base_color=(0.75, 0.42, 0.36), albedo=imgs["nose"], alpha_from_albedo=True),
    }
    obj = bl.make_mesh(FV["name"], Vall, allF, allM, M, uv_per_corner=allUV,
                       weights={HEAD: np.ones(len(Vall))}, normals=Nall)
    obj.shape_key_add(name="Basis", from_mix=False)
    for k in sorted(shape_keys):
        sk = obj.shape_key_add(name=k, from_mix=False)
        sk.data.foreach_set("co", shape_keys[k].astype(np.float32).ravel())
    info = dict(center=center, a=a, b=b, c=c, chin_z=chin_z, top_z=top_z, eye_z=eye_z,
                eye_top=ez0 + zmax, J=J, Vh=Vh, Fh=Fh, eye_x=eye_x)
    return obj, info


# ===================================================================== hair (SDF → marching cubes)
def _sd_ellipsoid(p, r):
    k0 = np.linalg.norm(p / r, axis=-1)
    k1 = np.linalg.norm(p / (r * r), axis=-1)
    return k0 * (k0 - 1.0) / np.maximum(k1, 1e-9)


def _sd_round_cone(p, a, b, r1, r2):
    """iq's round cone between points a (radius r1) and b (radius r2)."""
    ba = b - a
    l2 = ba @ ba
    rr = r1 - r2
    a2 = l2 - rr * rr
    il2 = 1.0 / l2
    pa = p - a
    y = pa @ ba
    z = y - l2
    xv = pa * l2 - np.outer(y, ba)
    x2 = np.einsum("ij,ij->i", xv, xv)
    y2 = y * y * l2
    z2 = z * z * l2
    k = np.sign(rr) * rr * rr * x2
    out = np.empty(len(p))
    m1 = np.sign(z) * a2 * z2 > k
    m2 = (~m1) & (np.sign(y) * a2 * y2 < k)
    m3 = ~(m1 | m2)
    out[m1] = np.sqrt(x2[m1] + z2[m1]) * il2 - r2
    out[m2] = np.sqrt(x2[m2] + y2[m2]) * il2 - r1
    out[m3] = (np.sqrt(x2[m3] * a2 * il2) + y[m3] * rr) * il2 - r1
    return out


def _smin(a, b, k):
    h = np.clip(0.5 + 0.5 * (b - a) / k, 0, 1)
    return b + (a - b) * h - k * h * (1 - h)


def _lock_path(info, theta, z_start, z_end, off0, off1, flare=0.0, curl=0.0, n=9, forward=0.0):
    """Points of a lock that hugs the head (offset surface) from z_start to z_end (normalised head z)."""
    C, a, b, c = info["center"], info["a"], info["b"], info["c"]
    pts = []
    for t in np.linspace(0, 1, n):
        zn = z_start + (z_end - z_start) * t
        off = off0 + (off1 - off0) * t
        zc = np.clip(zn, -0.98, 0.98)
        ring = math.sqrt(max(1 - zc * zc, 0.0))
        below = max(0.0, -zn - 0.1)          # below the widest line: hang straight + flare
        ring = max(ring, 0.86) if zn < -0.1 else ring
        rx = (a + off) * ring + flare * below
        ry = (b + off) * ring + flare * below
        x = rx * math.sin(theta)
        y = -ry * math.cos(theta) - forward * t
        z = C[2] + (c + off) * zn
        p = np.array([x, C[1] + y, z])
        if curl and t > 0.75:                 # tips turn inwards
            d = np.array([-math.sin(theta), math.cos(theta), 0.0])
            p += d * curl * ((t - 0.75) / 0.25) ** 2
        pts.append(p)
    return np.array(pts)


def _bob_locks(info, locks, eye_top_n):
    C, c = info["center"], info["c"]
    rng = np.random.default_rng(108)
    # bangs: 9 overlapping clumps across the forehead, tips just above the eyes; thick and thin clumps,
    # uneven lengths, tips turned in (not a row of equal triangles)
    for i, th in enumerate(np.linspace(-0.78, 0.78, 9) + rng.uniform(-0.08, 0.08, 9)):
        end = eye_top_n + 0.05 * (1 - abs(th) / 0.78) - 0.04 * (i % 2) + rng.uniform(-0.03, 0.03)
        path = _lock_path(info, th, 0.97, end, 0.012, 0.016, forward=0.004, curl=0.010, n=10)
        locks.append((path, LOCK_R[i % len(LOCK_R)] * 0.036, 0.003))
    # side locks in front of the ears, down to the chin
    for sx in (-1, 1):
        for th, zend, r in ((1.02, -0.95, 0.036), (1.28, -0.86, 0.040)):
            path = _lock_path(info, sx * th, 0.75, zend, 0.014, 0.020, curl=0.012, n=11)
            locks.append((path, r, 0.002))
    # back / sides: fluffy bob ending around the jaw, tips curl in (alternating lengths)
    for i, th in enumerate(np.linspace(1.5, 2 * math.pi - 1.5, 17)):
        th = (th + math.pi) % (2 * math.pi) - math.pi
        zend = -0.86 + 0.07 * (i % 2) + rng.uniform(-0.03, 0.03)
        path = _lock_path(info, th, 0.98, zend, 0.016, 0.032, flare=0.035, curl=0.030, n=12)
        locks.append((path, LOCK_R[(i + 3) % len(LOCK_R)] * 0.062, 0.004))
    # crown tuft (ahoge)
    tuft = np.array([C + [0, 0.02, c + 0.012], C + [0.004, 0.012, c + 0.045], C + [0.016, -0.004, c + 0.068],
                     C + [0.030, -0.016, c + 0.070]])
    tuft = tuft[0] + (tuft - tuft[0]) * EMPHASIS      # emphasised (spec: signature parts 120–150 %)
    locks.append((tuft, 0.010 * EMPHASIS, 0.0015))



def _short_locks(info, locks, eye_top_n):
    """Short cut: side-swept bangs, short sides above the jaw, a tidy nape; locks hug the head."""
    C, c = info["center"], info["c"]
    # bangs: 9 clumps, longer on the character's right (−x) and swept towards it, shorter on the left
    rng = np.random.default_rng(109)
    for i, th in enumerate(np.linspace(-0.80, 0.74, 9)):
        k = (th + 0.80) / 1.54                                   # 0 (right) … 1 (left)
        end = eye_top_n + 0.02 + 0.10 * k - 0.035 * (i % 2) + rng.uniform(-0.025, 0.025)
        path = _lock_path(info, th, 0.97, end, 0.010, 0.014, forward=0.003, curl=0.008, n=10)
        sweep = -0.016 * np.linspace(0, 1, len(path)) ** 1.5    # tips swept towards −x
        path[:, 0] += sweep
        locks.append((path, LOCK_R[i % len(LOCK_R)] * 0.034, 0.003))
    # sides: one lock in front of each ear down to mid-cheek, tips turned in
    for sx in (-1, 1):
        for th, zend, r in ((1.05, -0.46, 0.030), (1.32, -0.40, 0.034)):
            path = _lock_path(info, sx * th, 0.75, zend, 0.012, 0.016, curl=0.010, n=10)
            locks.append((path, r, 0.002))
    # back: short layers ending at the nape (alternating lengths), little flare
    for i, th in enumerate(np.linspace(1.55, 2 * math.pi - 1.55, 15)):
        th = (th + math.pi) % (2 * math.pi) - math.pi
        zend = -0.55 + 0.10 * (i % 2) + rng.uniform(-0.03, 0.03)
        path = _lock_path(info, th, 0.98, zend, 0.014, 0.020, flare=0.015, curl=0.018, n=11)
        locks.append((path, LOCK_R[(i + 2) % len(LOCK_R)] * 0.050, 0.004))
    # crown tuft (ahoge), leaning the other way from the bob's
    tuft = np.array([C + [0, 0.02, c + 0.012], C + [-0.004, 0.012, c + 0.042], C + [-0.015, -0.002, c + 0.062],
                     C + [-0.026, -0.012, c + 0.063]])
    tuft = tuft[0] + (tuft - tuft[0]) * EMPHASIS      # emphasised (spec: signature parts 120–150 %)
    locks.append((tuft, 0.009 * EMPHASIS, 0.0015))


def _spiky_locks(info, locks, eye_top_n):
    """Short spiky boy's cut (ツンツン): spikes standing out from the crown, a spiky fringe, short sides/nape."""
    C, a, b, c = info["center"], info["a"], info["b"], info["c"]
    rng = np.random.default_rng(114)

    def surf(th, zn, off):
        ring = math.sqrt(max(1 - zn * zn, 0.0))
        return np.array([(a + off) * ring * math.sin(th), -(b + off) * ring * math.cos(th), (c + off) * zn]) + C

    def spike(th, zn, length, r, lift=0.6, fwd=0.0):
        p0 = surf(th, zn, 0.010)
        n = p0 - C
        n /= np.linalg.norm(n)
        t_back = np.cross(np.array([0, 0, 1.0]), n)
        down = np.cross(n, t_back)                      # along the surface towards the crown/back
        d = n * 0.45 + (np.array([0, 0, 1.0]) * lift if lift > 0 else down * lift) + np.array([0, -1.0, 0]) * fwd
        d -= n * 0.0
        d /= np.linalg.norm(d)
        pts = np.array([p0 - n * 0.015 + d * length * t for t in np.linspace(0, 1, 6)])   # straight, pointed
        locks.append((pts, r, 0.0015))
    # crown / top: rings of spikes pointing up and out
    # few, chunky tufts lying along the head (not little cones sticking straight up)
    for zn, cnt, lift, L in ((0.90, 3, 0.35, 0.085), (0.65, 6, 0.1, 0.08), (0.35, 8, -0.15, 0.065)):
        for k in range(cnt):
            th = 2 * math.pi * k / cnt + rng.uniform(-0.15, 0.15) + zn
            if zn < 0.5 and abs(((th + math.pi) % (2 * math.pi)) - math.pi) < 0.9:
                continue                                    # the face side of the lowest ring is the fringe
            spike(th, zn, L * rng.uniform(0.85, 1.15), 0.042 * rng.uniform(0.85, 1.15), lift=lift)
    # fringe: short spikes pointing down over the forehead, ending well above the eyes
    for i, th in enumerate(np.linspace(-0.7, 0.7, 7) + rng.uniform(-0.06, 0.06, 7)):
        end = eye_top_n + 0.10 + rng.uniform(0.0, 0.06)
        path = _lock_path(info, th, 0.9, end, 0.012, 0.016, forward=0.004, curl=-0.006, n=8)
        locks.append((path, LOCK_R[i % len(LOCK_R)] * 0.034, 0.0025))
    # sides above the ears and a short nape
    for sx in (-1, 1):
        for th in (1.1, 1.4):
            path = _lock_path(info, sx * th, 0.7, -0.30, 0.012, 0.016, n=8)
            locks.append((path, 0.034, 0.0025))
    for i, th in enumerate(np.linspace(1.5, 2 * math.pi - 1.5, 15)):          # nape: covers the back of the head
        th = (th + math.pi) % (2 * math.pi) - math.pi
        path = _lock_path(info, th, 0.6, -0.62 + rng.uniform(-0.06, 0.06), 0.012, 0.016, curl=0.008, n=9)
        locks.append((path, LOCK_R[(i + 1) % len(LOCK_R)] * 0.045, 0.003))


def _smax(a, b, k):
    return -_smin(-a, -b, k)


def _sstep(x):
    x = np.clip(x, 0, 1)
    return x * x * (3 - 2 * x)


def _shell_sdf(info, P, off=(0.013, 0.015, 0.012), fullness=0.010, front=0.27, side=-0.24, back=-0.78,
               part=0.0, locks=True, tuck=0.004, edge=0.010, part_phi=0.0, part_w=0.20, sweep=0.0):
    """One smooth hair volume that follows the head (boys' cuts). Offsets (m) of the shell from the head,
    hem line by direction around the head (normalised head z): `front` fringe (above the eye top), `side`
    over the temples, `back` at the nape. `part` > 0 lifts the fringe in the middle (centre parting)."""
    C, a, b, c = info["center"], info["a"], info["b"], info["c"]
    zn = (P[:, 2] - C[2]) / c
    extra = fullness * np.clip((0.2 - zn) / 0.9, 0, 1)    # a little fuller towards the lower edge
    q = P - (C + np.array([0, 0.004, 0.004]))
    r = np.array([a + off[0], b + off[1], c + off[2]])
    k0 = np.linalg.norm(q / r, axis=-1)
    d = (k0 - 1.0) * np.minimum.reduce(r) - extra        # near-uniform shell offset (smooth, no ridges)
    phi = np.arctan2(P[:, 0] - C[0], -(P[:, 1] - C[1]))   # 0 = front
    ap = np.abs(phi)
    eye_top_n = (info["eye_top"] - C[2]) / c
    z_front = eye_top_n + front
    # straight fringe across the forehead, curving down into the sides, then down to the nape
    cut = z_front + (side - z_front) * _sstep((ap - 0.55) / 0.95) + (back - side) * _sstep((ap - 1.5) / 1.3)
    if sweep:   # fringe swept to one side: higher on the parting side, lower on the other
        cut = cut + sweep * np.tanh((phi - part_phi) / 0.35) * (ap < 1.2)
    if part:
        cut = cut + part * np.exp(-((phi - part_phi) / part_w) ** 2)   # fringe opens at the parting
        # shallow parting line from the forehead back over the top
        xp = (a + off[0]) * math.sin(part_phi) * 0.9
        top = np.clip((zn - 0.25) / 0.3, 0, 1) * (P[:, 1] < C[1] + 0.3 * b)
        d = d + 0.003 * np.exp(-((P[:, 0] - xp) / 0.005) ** 2) * top
    if locks:   # soft locks along the hem: a few broad, round-tipped clumps (no points) + shallow grooves
        near = np.clip(1 - (zn - cut) / 0.22, 0, 1)
        lock = np.where(ap < 0.62, 0.5 + 0.5 * np.cos(phi * 2 * math.pi / 0.42),
                        0.5 + 0.5 * np.cos((ap - 0.62) * 2 * math.pi / 0.62))
        amp = np.where(ap < 0.62, 0.075, np.where(ap < 1.7, 0.08, 0.05))
        if part:
            amp = amp * (1 - np.exp(-((phi - part_phi) / 0.25) ** 2))      # clean parting
        cut = cut - amp * np.sqrt(lock)
        d = d + 0.0016 * (1 - lock) * near
    t = np.clip(1 - (zn - cut) / 0.40, 0, 1) ** 1.5         # hem turns in towards the head (内巻き)
    d = d + tuck * t
    d = _smax(d, (cut - zn) * c, edge)                     # rounded hem edge
    return d


def _mash_sdf(info, P):
    """Smooth mash short (マッシュショート, hair_114): one soft volume that follows the head — no spikes, no
    flicks. Rounded fringe above the brows, flowing into short sides over the temples and a rounded nape."""
    return _shell_sdf(info, P)


def _center_part_sdf(info, P):
    """センター分け (hair_119): smooth short cut, fringe parted in the middle and swept to both sides."""
    return _shell_sdf(info, P, off=(0.015, 0.016, 0.016), front=0.24, side=-0.30, back=-0.75, part=0.34)


def _sports_sdf(info, P):
    """スポーツ刈り (hair_120): very short, close to the head, smooth; forehead and ears' line uncovered."""
    return _shell_sdf(info, P, off=(0.0065, 0.0075, 0.0070), fullness=0.0, front=0.50, side=-0.10, back=-0.84,
                      locks=False, tuck=0.0015, edge=0.005)


def _two_block_sdf(info, P):
    """ツーブロック (hair_121): full, soft top (fringe with soft clumps) over short-cropped sides and back."""
    C, c = info["center"], info["c"]
    top = _shell_sdf(info, P, off=(0.026, 0.028, 0.022), fullness=0.002, front=0.26, side=0.22, back=0.18,
                     tuck=0.0, edge=0.006)
    crop = _shell_sdf(info, P, off=(0.0055, 0.0065, 0.0060), fullness=0.0, front=0.50, side=-0.40, back=-0.84,
                      locks=False, tuck=0.0012, edge=0.004)
    return _smin(top, crop, 0.003)          # keep the step between the top and the cropped sides


def _seven_three_sdf(info, P):
    """七三分け (hair_122): side parting, the fringe swept across the forehead to the other side."""
    return _shell_sdf(info, P, off=(0.016, 0.017, 0.018), front=0.30, side=-0.30, back=-0.78,
                      part=0.22, part_phi=0.50, part_w=0.16, sweep=0.10)


def _bowl_sdf(info, P):
    """坊ちゃん刈り (hair_123): round bowl, fringe cut straight just above the brows, an even hem around the
    head above the ears, short at the back."""
    return _shell_sdf(info, P, off=(0.017, 0.019, 0.016), fullness=0.006, front=0.22, side=-0.02, back=-0.50,
                      locks=False, tuck=0.003, edge=0.006)


def _perm_sdf(info, P):
    """ふんわりパーマ (hair_124): soft volume made of round curl clumps all over (no points)."""
    C, a, b, c = info["center"], info["a"], info["b"], info["c"]
    d = _shell_sdf(info, P, off=(0.016, 0.018, 0.016), fullness=0.006, front=0.24, side=-0.34, back=-0.80,
                   locks=False, tuck=0.002, edge=0.012)
    eye_top_n = (info["eye_top"] - C[2]) / c
    rng = np.random.default_rng(124)
    n = 44
    k = np.arange(n) + 0.5
    zs = 1 - 2 * k / n                                  # Fibonacci points on the head
    th = math.pi * (1 + 5 ** 0.5) * k
    curls = []
    for zn, t in zip(zs, th):
        ph = math.atan2(math.sin(t), -math.cos(t))     # 0 = front (same convention as _shell_sdf)
        ap = abs(ph)
        cut = (eye_top_n + 0.24) + (-0.34 - eye_top_n - 0.24) * _sstep((ap - 0.55) / 0.95) \
            + (-0.80 + 0.34) * _sstep((ap - 1.5) / 1.3)
        if zn < cut + 0.10:
            continue
        p = _surf(info, ph, zn, -0.006)
        curls.append((p, 0.042 * rng.uniform(0.9, 1.1)))
    for p, r in curls:
        m = np.all(np.abs(P - p) < r + 0.03, axis=1)
        if m.any():
            dc = np.linalg.norm(P[m] - p, axis=1) - r
            d[m] = _smin(d[m], dc, 0.022)
    return d


# ---- tied / long styles: lock helpers ------------------------------------------------------------
def _catmull(ctrl, n):
    """Smooth curve through control points (Catmull–Rom), n samples."""
    ctrl = np.asarray(ctrl, float)
    P = np.vstack([ctrl[0] * 2 - ctrl[1], ctrl, ctrl[-1] * 2 - ctrl[-2]])
    seg = len(ctrl) - 1
    out = []
    for t in np.linspace(0, seg, n):
        i = min(int(t), seg - 1)
        u = t - i
        p0, p1, p2, p3 = P[i], P[i + 1], P[i + 2], P[i + 3]
        out.append(0.5 * ((2 * p1) + (-p0 + p2) * u + (2 * p0 - 5 * p1 + 4 * p2 - p3) * u * u
                          + (-p0 + 3 * p1 - 3 * p2 + p3) * u ** 3))
    return np.array(out)


def _surf(info, th, zn, off):
    C, a, b, c = info["center"], info["a"], info["b"], info["c"]
    ring = math.sqrt(max(1 - zn * zn, 0.0))
    return np.array([(a + off) * ring * math.sin(th), -(b + off) * ring * math.cos(th), (c + off) * zn]) + C


def _tied_base(info, locks, eye_top_n, seed, nape=-0.55, side_end=-0.50):
    """Shared front of the tied styles: bob-like bangs, a lock in front of each ear, short
    back layers (the rest is pulled into the tails / bun)."""
    rng = np.random.default_rng(seed)
    for i, th in enumerate(np.linspace(-0.78, 0.78, 9) + rng.uniform(-0.06, 0.06, 9)):
        end = eye_top_n + 0.05 * (1 - abs(th) / 0.78) - 0.035 * (i % 2) + rng.uniform(-0.025, 0.025)
        path = _lock_path(info, th, 0.97, end, 0.010, 0.014, forward=0.004, curl=0.010, n=10)
        locks.append((path, LOCK_R[i % len(LOCK_R)] * 0.034, 0.003))
    for sx in (-1, 1):
        path = _lock_path(info, sx * 1.08, 0.75, side_end, 0.012, 0.016, curl=0.010, n=10)
        locks.append((path, 0.030, 0.003))
    for i, th in enumerate(np.linspace(1.5, 2 * math.pi - 1.5, 15)):
        th = (th + math.pi) % (2 * math.pi) - math.pi
        zend = nape + 0.06 * (i % 2) + rng.uniform(-0.03, 0.03)
        path = _lock_path(info, th, 0.98, zend, 0.010, 0.014, flare=0.008, curl=0.012, n=10)
        locks.append((path, LOCK_R[(i + 2) % len(LOCK_R)] * 0.046, 0.004))


def _tail(info, locks, ctrl, r_tie, r_max, r_tip, n=18, bulge_at=0.25, clumps=3, seed=0):
    """A tied tail (ponytail / twin tail): narrow at the tie, full a little below it, tapering to a soft tip.
    Built from a few overlapping clumps so it reads as hair, with a small knot at the tie."""
    rng = np.random.default_rng(seed)
    core = _catmull(ctrl, n)
    t = np.linspace(0, 1, n)
    prof = np.where(t < bulge_at, r_tie + (r_max - r_tie) * _sstep(t / bulge_at),
                    r_tip + (r_max - r_tip) * (1 - _sstep((t - bulge_at) / (1 - bulge_at))) ** 0.8)
    locks.append((core, prof))
    d0 = core[1] - core[0]
    d0 /= np.linalg.norm(d0)
    side = np.cross(d0, np.array([0, 0, 1.0]))
    if np.linalg.norm(side) < 1e-3:
        side = np.array([1.0, 0, 0])
    side /= np.linalg.norm(side)
    up = np.cross(side, d0)
    for k in range(clumps):           # clumps fanning slightly around the core, ending at different lengths
        ang = 2 * math.pi * k / clumps + rng.uniform(-0.3, 0.3)
        o = (side * math.cos(ang) + up * math.sin(ang)) * r_max * 0.45
        fade = _sstep(t / 0.3)[:, None]
        m = int(n * rng.uniform(0.75, 0.95))
        locks.append((core[:m] + o * fade[:m], prof[:m] * 0.7))
    knot = np.array([core[0], core[0] + d0 * 0.004])
    locks.append((knot, np.array([r_tie * 1.25, r_tie * 1.25])))


def _twin_locks(info, locks, eye_top_n):
    """ツインテール (hair_115): two tails tied high behind the ears, hanging behind the shoulders."""
    _tied_base(info, locks, eye_top_n, 115)
    C, a, b, c = info["center"], info["a"], info["b"], info["c"]
    for sx in (-1, 1):
        p0 = _surf(info, sx * 1.95, 0.40, 0.012)
        ctrl = [p0, p0 + [sx * 0.045, 0.02, 0.005], p0 + [sx * 0.075, 0.045, -0.07],
                p0 + [sx * 0.075, 0.055, -0.18], p0 + [sx * 0.055, 0.05, -0.27], p0 + [sx * 0.035, 0.035, -0.31]]
        _tail(info, locks, ctrl, 0.017, 0.048, 0.007, seed=115 + sx)


def _pony_locks(info, locks, eye_top_n):
    """ポニーテール (hair_116): one tail tied high at the back, falling behind the back."""
    _tied_base(info, locks, eye_top_n, 116)
    p0 = _surf(info, math.pi, 0.42, 0.012)
    ctrl = [p0, p0 + [0.0, 0.045, 0.012], p0 + [0.004, 0.075, -0.06], p0 + [0.0, 0.07, -0.17],
            p0 + [-0.006, 0.05, -0.27], p0 + [0.0, 0.035, -0.31]]
    _tail(info, locks, ctrl, 0.019, 0.054, 0.008, seed=116, clumps=4)


def _long_locks(info, locks, eye_top_n):
    """ロングストレート (hair_117): bangs, side locks to the shoulders, a straight back curtain to mid-back."""
    C, c = info["center"], info["c"]
    rng = np.random.default_rng(117)
    for i, th in enumerate(np.linspace(-0.78, 0.78, 9) + rng.uniform(-0.06, 0.06, 9)):
        end = eye_top_n + 0.04 * (1 - abs(th) / 0.78) - 0.035 * (i % 2) + rng.uniform(-0.025, 0.025)
        path = _lock_path(info, th, 0.97, end, 0.010, 0.014, forward=0.004, curl=0.008, n=10)
        locks.append((path, LOCK_R[i % len(LOCK_R)] * 0.034, 0.003))
    for sx in (-1, 1):                    # in front of the ears, down past the chin to the shoulders
        for th, zend, r in ((1.02, -1.30, 0.032), (1.25, -1.36, 0.036)):
            path = _lock_path(info, sx * th, 0.75, zend + rng.uniform(-0.04, 0.04), 0.014, 0.018, curl=0.006, n=14)
            locks.append((path, r, 0.004))
    for i, th in enumerate(np.linspace(1.62, 2 * math.pi - 1.62, 17)):   # back curtain, straight, mid-back
        th = (th + math.pi) % (2 * math.pi) - math.pi
        zend = -1.95 + 0.06 * (i % 2) + rng.uniform(-0.04, 0.04)
        path = _lock_path(info, th, 0.98, zend, 0.014, 0.030, flare=0.010, curl=0.010, n=18)
        below = np.clip((info["chin_z"] + 0.02 - path[:, 2]) / 0.10, 0, 1)   # below the head: fall behind
        path[:, 0] *= 1 - 0.22 * below                                       # the arms and shoulders
        path[:, 1] += 0.045 * below
        locks.append((path, LOCK_R[(i + 3) % len(LOCK_R)] * 0.056, 0.006))


def _bun_locks(info, locks, eye_top_n):
    """おだんご (hair_118): bangs, short pulled-back sides and a round bun high on the back of the head."""
    _tied_base(info, locks, eye_top_n, 118, nape=-0.50)
    C, a, b, c = info["center"], info["a"], info["b"], info["c"]
    p = _surf(info, math.pi, 0.84, 0.060)
    locks.append((np.array([p, p + [0, 0.003, 0.002]]), np.array([0.072, 0.072])))
    # a few soft wraps around the bun so it reads as wound hair
    for k in range(3):
        ang = k * 2 * math.pi / 3 + 0.4
        q = p + np.array([math.cos(ang) * 0.050, 0.006 + math.sin(ang) * 0.014, math.sin(ang) * 0.050])
        locks.append((np.array([q, q + [0, 0.002, 0.001]]), np.array([0.036, 0.036])))


def build_hair(info, res=0.0032, style="bob", name="hair_108"):
    """style: bob 108 / short 109 / mash 114 / twin 115 / pony 116 / long 117 / bun 118 / center 119 / sports 120 /
    twoblock 121 / seventhree 122 / bowl 123 / perm 124. Every hair fits every face and body."""
    from skimage.measure import marching_cubes
    C, a, b, c = info["center"], info["a"], info["b"], info["c"]
    locks = []   # (path points, r_root, r_tip) or (path points, radius per point)
    eye_top_n = (info["eye_top"] + 0.010 - C[2]) / c
    LOCKS = {"short": _short_locks, "spiky": _spiky_locks, "twin": _twin_locks, "pony": _pony_locks,
             "long": _long_locks, "bun": _bun_locks}
    if style in LOCKS:
        LOCKS[style](info, locks, eye_top_n)
    elif style not in ("mash", "center", "sports", "twoblock", "seventhree", "bowl", "perm"):
        _bob_locks(info, locks, eye_top_n)
    lo = np.array([-a - 0.09, C[1] - b - 0.08, info["chin_z"] - 0.06])
    hi = np.array([a + 0.09, C[1] + b + 0.10, info["top_z"] + 0.06])
    for lk in locks:                                   # long tails / curtains reach outside the head box
        rmax = float(np.max(lk[1]))
        lo = np.minimum(lo, lk[0].min(0) - rmax - 0.02)
        hi = np.maximum(hi, lk[0].max(0) + rmax + 0.02)
    shape = np.ceil((hi - lo) / res).astype(int) + 1
    gx, gy, gz = [lo[i] + np.arange(shape[i]) * res for i in range(3)]
    P = np.stack(np.meshgrid(gx, gy, gz, indexing="ij"), -1).reshape(-1, 3)

    shells = {"mash": _mash_sdf, "center": _center_part_sdf, "sports": _sports_sdf, "twoblock": _two_block_sdf,
              "seventhree": _seven_three_sdf, "bowl": _bowl_sdf, "perm": _perm_sdf}
    if style in shells:
        return _finish_hair(info, shells[style](info, P), P, shape, lo, res, name, smooth=True)
    # cap: inflated skull, cut off in front below the hairline and at the nape
    q = P - (C + np.array([0, 0.008, 0.010]))
    d = _sd_ellipsoid(q, np.array([a + 0.020, b + 0.022, c + 0.018]))
    zn = (P[:, 2] - C[2]) / c
    frontness = np.clip(-(P[:, 1] - C[1]) / b, -1, 1)
    hairline = 0.30 + 0.25 * np.clip(frontness, 0, 1) - 0.55 * np.clip(-frontness, 0, 1)   # front high, back low
    d = np.maximum(d, (hairline - zn) * c)

    for lk in locks:
        path = lk[0]
        n = len(path)
        if len(lk) == 3:
            r0, r1 = lk[1], lk[2]
            rad = r1 + (r0 - r1) * (1 - (np.arange(n) / (n - 1)) ** 1.8)   # stays full, then tapers to a point
        else:
            rad = np.asarray(lk[1], float)
        rm = float(rad.max())
        m = np.all((P > path.min(0) - rm - 0.02) & (P < path.max(0) + rm + 0.02), axis=1)
        Pm = P[m]
        dl = np.full(len(Pm), 1e9)
        for k in range(n - 1):
            dl = np.minimum(dl, _sd_round_cone(Pm, path[k], path[k + 1], rad[k], rad[k + 1]))
        d[m] = _smin(d[m], dl, 0.010)
    return _finish_hair(info, d, P, shape, lo, res, name)


def _finish_hair(info, d, P, shape, lo, res, name, smooth=False):
    from skimage.measure import marching_cubes
    C, b = info["center"], info["b"]
    # keep the face clear below the bangs
    face = np.maximum.reduce([
        (P[:, 2] - (info["eye_top"] + 0.004)),                # below the bang tips
        np.abs(P[:, 0]) - 0.105,                              # between the side locks
        (P[:, 1] - (C[1] - 0.35 * b)),                        # in front of the face
    ])
    d = _smax(d, -face, 0.006) if smooth else np.maximum(d, -face)
    vol = d.reshape(shape)
    verts, faces, normals, _ = marching_cubes(vol, level=0.0, spacing=(res, res, res))
    verts += lo
    # marching-cubes normals point down the gradient (inwards for an SDF): orient faces outwards
    faces, _, _ = bl._orient_faces(verts, [tuple(f) for f in faces], -normals, None, None)
    obj = bl.make_mesh(name, verts, faces, ["MAT_Hair"] * len(faces),
                       {"MAT_Hair": bl.pbr_material("MAT_Hair", base_color=(0.35, 0.22, 0.15), roughness=0.6)},
                       weights={HEAD: np.ones(len(verts))})
    # decimate + smooth for a soft, light mesh
    import bpy
    bl.select_only([obj])
    mod = obj.modifiers.new("dec", "DECIMATE")
    mod.ratio = min(1.0, 16000 / max(len(faces), 1))
    bpy.ops.object.modifier_apply(modifier=mod.name)
    mod = obj.modifiers.new("smooth", "SMOOTH")
    mod.factor = 0.5
    mod.iterations = 8 if smooth else 3
    bpy.ops.object.modifier_apply(modifier=mod.name)
    for p in obj.data.polygons:
        p.use_smooth = True
    print(f"[chibi] hair: {len(faces)} MC tris → {len(obj.data.polygons)} faces")
    return obj
