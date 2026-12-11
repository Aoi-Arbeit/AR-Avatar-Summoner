"""Chibi body clean-up after the per-bone re-proportioning (chibi.apply_proportions):

  * soften_torso: no waist / chest relief — the torso becomes a smooth trapezoid (onigiri) that widens a
    little from the armpits down to the waist
  * smooth_limbs: arms / legs keep their thickness but lose the knee / elbow / calf bumps (radius smoothed
    along each limb)
  * mitten_hands: the five-finger hands are replaced by a mitten (one rounded block + thumb), 100 % Hand
  * add_trims: a soft rolled edge along the sleeve cuffs and the skirt / dress hem

All work on the Blender mesh in place (Z up, character faces -Y; left = +X).
"""
from __future__ import annotations

import math
import re

import bmesh
import numpy as np

P = "mixamorig:"


def _base(name):
    """Material name without Blender's .001 suffix (the second body built in a session gets them)."""
    return re.sub(r"\.\d+$", "", name)


# ----------------------------------------------------------------- helpers
def _co(me):
    co = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get("co", co)
    return co.reshape(-1, 3)


def _set_co(me, co):
    me.vertices.foreach_set("co", np.asarray(co).ravel())
    me.update()


def _weights(obj, names):
    """(nv,) summed weight of the vertex groups in `names`."""
    me = obj.data
    idx = {g.index for g in obj.vertex_groups if g.name in names}
    w = np.zeros(len(me.vertices))
    for v in me.vertices:
        for g in v.groups:
            if g.group in idx:
                w[v.index] += g.weight
    return w


def _mat_mask(obj, pred):
    """(nv,) True for vertices that touch a face whose material name satisfies pred."""
    me = obj.data
    ok = np.array([bool(m) and pred(_base(m.name)) for m in me.materials])
    fm = np.empty(len(me.polygons), int)
    me.polygons.foreach_get("material_index", fm)
    out = np.zeros(len(me.vertices), bool)
    for p, m in zip(me.polygons, fm):
        if ok[m]:
            out[list(p.vertices)] = True
    return out


def _smooth_circ(a, k):
    """Moving average along axis 1 (circular)."""
    out = np.zeros_like(a)
    for s in range(-k, k + 1):
        out += np.roll(a, s, axis=1)
    return out / (2 * k + 1)


def _smooth_lin(a, k):
    """Moving average along axis 0 (clamped ends)."""
    n = len(a)
    out = np.zeros_like(a)
    for i in range(n):
        out[i] = a[max(0, i - k): i + k + 1].mean(0)
    return out


def recompute_normals(obj):
    """Smooth vertex normals as custom normals (the sculpting moved the surface a lot)."""
    me = obj.data
    co = _co(me)
    n = np.zeros_like(co)
    for p in me.polygons:
        vs = list(p.vertices)
        fn = np.array(p.normal) * p.area
        n[vs] += fn
    n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-12
    me.normals_split_custom_set_from_vertices([tuple(x) for x in n])
    me.update()


# ----------------------------------------------------------------- torso
def soften_torso(obj, bones, widen=0.10, chest_flat=1.0):
    """Radial profile of the torso between the waist and the armpits → straight line per angle (no waist
    curve, no chest relief), widening by `widen` (relative) towards the waist; the change fades out below
    the waist over the hips so the skirt top and the hips follow."""
    me = obj.data
    co = _co(me)
    arm_w = _weights(obj, [P + n for s in ("Left", "Right") for n in (f"{s}Arm", f"{s}ForeArm", f"{s}Hand")]
                     + [g.name for g in obj.vertex_groups if "Hand" in g.name])
    leg_w = _weights(obj, [g.name for g in obj.vertex_groups if "Leg" in g.name or "Foot" in g.name or "Toe" in g.name])
    z_top = bones[P + "LeftArm"]["head"][2] - 0.012                        # just under the armpit
    z_waist = bones[P + "Spine"]["head"][2] + 0.004
    z_fade = bones[P + "LeftUpLeg"]["head"][2] + 0.01                     # fade out down to the hips
    mid = co[(co[:, 2] > z_waist) & (co[:, 2] < z_top) & (np.abs(co[:, 0]) < 0.02), 1]
    cy = 0.5 * (mid.min() + mid.max())                                     # halfway between back and front
    torso = (arm_w < 0.25) & (leg_w < 0.5) & (co[:, 2] > z_fade - 0.02) & (co[:, 2] < z_top + 0.02)
    rel = co[:, :2] - np.array([0.0, cy])
    r = np.linalg.norm(rel, axis=1)
    th = np.arctan2(rel[:, 0], -rel[:, 1])                                 # 0 = front, + = left
    NT, NZ = 36, 16
    tb = ((th + math.pi) / (2 * math.pi) * NT).astype(int) % NT
    zs = np.linspace(z_waist, z_top, NZ)
    zb = np.clip(np.round((co[:, 2] - z_waist) / (z_top - z_waist) * (NZ - 1)).astype(int), 0, NZ - 1)
    R = np.full((NZ, NT), np.nan)
    sel = torso & (co[:, 2] >= z_waist - 0.004) & (co[:, 2] <= z_top + 0.004)
    for i in range(NZ):
        for j in range(NT):
            m = sel & (zb == i) & (tb == j)
            if m.sum() >= 2:
                R[i, j] = np.percentile(r[m], 75)
    # fill holes (by angle, then by height)
    for i in range(NZ):
        row = R[i]
        if np.isnan(row).all():
            continue
        good = ~np.isnan(row)
        R[i] = np.interp(np.arange(NT), np.nonzero(good)[0], row[good], period=NT)
    for j in range(NT):
        col = R[:, j]
        good = ~np.isnan(col)
        R[:, j] = np.interp(np.arange(NZ), np.nonzero(good)[0], col[good])
    Rs = _smooth_lin(_smooth_circ(R, 2), 2)   # wide smoothing: no chest / blouse-hem relief left
    top = _smooth_circ(Rs[-2:].mean(0, keepdims=True), 2)[0]
    bot = np.maximum(Rs[:2].mean(0), top) * (1 + widen)
    t = np.linspace(0, 1, NZ)[:, None]                                       # 0 waist … 1 armpit
    target = bot * (1 - t) + top * t
    D = target - Rs                                                          # >0 fills the waist, <0 flattens the chest
    D[D < 0] *= chest_flat
    # per vertex: interpolate D in z (fade below the waist), angle bins
    zf = (co[:, 2] - z_waist) / (z_top - z_waist) * (NZ - 1)
    i0 = np.clip(np.floor(zf).astype(int), 0, NZ - 1)
    i1 = np.clip(i0 + 1, 0, NZ - 1)
    fz = np.clip(zf - i0, 0, 1)
    tf = (th + math.pi) / (2 * math.pi) * NT - 0.5
    j0 = np.floor(tf).astype(int) % NT
    j1 = (j0 + 1) % NT
    ft = tf - np.floor(tf)
    d = ((D[i0, j0] * (1 - ft) + D[i0, j1] * ft) * (1 - fz) + (D[i1, j0] * (1 - ft) + D[i1, j1] * ft) * fz)
    below = co[:, 2] < z_waist
    fade = np.where(below, np.clip((co[:, 2] - z_fade) / max(z_waist - z_fade, 1e-3), 0, 1), 1.0)
    fade *= np.clip((z_top + 0.02 - co[:, 2]) / 0.02, 0, 1)                   # nothing above the armpit band
    fade *= np.clip((0.25 - arm_w) / 0.25, 0, 1) * np.clip((0.5 - leg_w) / 0.5, 0, 1)
    d = d * fade * torso
    dirs = rel / (r[:, None] + 1e-9)
    co[:, :2] += dirs * d[:, None]
    _set_co(me, co)
    for j, nm in ((NT // 2, "front"), (NT * 3 // 4, "left"), (0, "back")):
        print(f"[chibi] torso {nm}: R(waist→armpit) {np.round(R[:, j] * 1000).astype(int).tolist()}")
    print(f"[chibi] torso: waist filled up to {D.max() * 1000:.1f} mm, chest flattened up to {-D.min() * 1000:.1f} mm")


# ----------------------------------------------------------------- limbs
def smooth_limbs(obj, bones, window=0.30):
    """Smooth the radius along each arm / leg (removes knee, elbow and calf bumps; keeps the thickness).
    window: moving-average width as a fraction of the limb length."""
    me = obj.data
    co = _co(me)
    shoe = _mat_mask(obj, lambda n: n.startswith("MAT_Shoe"))
    skirt = _mat_mask(obj, lambda n: n in ("MAT_Top", "MAT_Bottom", "MAT_Inner"))   # never reshape skirts on legs
    for side in ("Left", "Right"):
        for chain, names in ((["Arm", "ForeArm", "Hand"], ("Arm", "ForeArm")),
                             (["UpLeg", "Leg", "Foot"], ("UpLeg", "Leg"))):
            pts = np.array([bones[P + side + c]["head"] for c in chain])
            w = _weights(obj, [P + side + n for n in names])
            seg = pts[1:] - pts[:-1]
            L = np.linalg.norm(seg, axis=1)
            total = L.sum()
            # project every vertex on the polyline → t (0..1), radial vector
            best_d = np.full(len(co), np.inf)
            tt = np.zeros(len(co))
            radial = np.zeros_like(co)
            acc = 0.0
            for k in range(len(seg)):
                u = seg[k] / L[k]
                rel = co - pts[k]
                s = np.clip(rel @ u, 0, L[k])
                foot = pts[k] + np.outer(s, u)
                dvec = co - foot
                dist = np.linalg.norm(dvec, axis=1)
                better = dist < best_d
                best_d[better] = dist[better]
                tt[better] = (acc + s[better]) / total
                radial[better] = dvec[better]
                acc += L[k]
            sel = (w > 0.5) & ~shoe & (best_d < 0.12)
            if names[0] == "UpLeg":
                sel &= ~skirt
            if sel.sum() < 20:
                continue
            # angle around the limb: frame from the first segment
            u0 = seg[0] / L[0]
            ref = np.array([0, -1.0, 0]) - (np.array([0, -1.0, 0]) @ u0) * u0
            ref /= np.linalg.norm(ref)
            ref2 = np.cross(u0, ref)
            ang = np.arctan2(radial @ ref2, radial @ ref)
            NT, NS = 16, 24
            tb = ((ang + math.pi) / (2 * math.pi) * NT).astype(int) % NT
            sb = np.clip((tt * NS).astype(int), 0, NS - 1)
            R = np.full((NS, NT), np.nan)
            for i in range(NS):
                for j in range(NT):
                    m = sel & (sb == i) & (tb == j)
                    if m.sum() >= 2:
                        R[i, j] = np.percentile(best_d[m], 80)
            for i in range(NS):
                good = ~np.isnan(R[i])
                if good.any():
                    R[i] = np.interp(np.arange(NT), np.nonzero(good)[0], R[i][good], period=NT)
            for j in range(NT):
                good = ~np.isnan(R[:, j])
                if good.any():
                    R[:, j] = np.interp(np.arange(NS), np.nonzero(good)[0], R[:, j][good])
            R = np.nan_to_num(R, nan=np.nanmean(R))
            k = max(1, int(window * NS / 2))
            Rs = _smooth_lin(_smooth_circ(R, 1), k)
            D = Rs - R
            sf = tt * NS - 0.5
            i0 = np.clip(np.floor(sf).astype(int), 0, NS - 1)
            i1 = np.clip(i0 + 1, 0, NS - 1)
            fs = np.clip(sf - np.floor(sf), 0, 1)
            af = (ang + math.pi) / (2 * math.pi) * NT - 0.5
            j0 = np.floor(af).astype(int) % NT
            j1 = (j0 + 1) % NT
            fa = af - np.floor(af)
            d = ((D[i0, j0] * (1 - fa) + D[i0, j1] * fa) * (1 - fs) + (D[i1, j0] * (1 - fa) + D[i1, j1] * fa) * fs)
            # fade at the root (joins the torso / hips) and at the far end (wrist / ankle)
            fade = np.clip(tt / 0.15, 0, 1) * np.clip((1 - tt) / 0.08, 0, 1) * np.clip((w - 0.5) / 0.3, 0, 1)
            d *= fade * sel
            co += radial / (best_d[:, None] + 1e-9) * d[:, None]
    _set_co(me, co)


# ----------------------------------------------------------------- hands
def _ellipsoid(c, ax, frame, nu=18, nv=12):
    V, N = [], []
    for i in range(1, nv):
        la = -math.pi / 2 + math.pi * i / nv
        for j in range(nu):
            lo = 2 * math.pi * j / nu
            d = np.array([math.cos(la) * math.cos(lo), math.cos(la) * math.sin(lo), math.sin(la)])
            V.append(c + (d * ax) @ frame)
            N.append(((d / ax) @ frame))
    V.append(c + np.array([0, 0, -ax[2]]) @ frame); N.append(np.array([0, 0, -1.0]) @ frame)
    V.append(c + np.array([0, 0, ax[2]]) @ frame); N.append(np.array([0, 0, 1.0]) @ frame)
    F = []
    for i in range(nv - 2):
        for j in range(nu):
            a, b = i * nu + j, i * nu + (j + 1) % nu
            F.append((a, b, b + nu, a + nu))
    bot, top = len(V) - 2, len(V) - 1
    for j in range(nu):
        F.append((bot, (j + 1) % nu, j))
        F.append((top, (nv - 2) * nu + j, (nv - 2) * nu + (j + 1) % nu))
    N = [n / np.linalg.norm(n) for n in N]
    return np.array(V), F, np.array(N)


def mitten_hands(obj, bones, thick=1.0):
    """Delete the finger / palm skin and add a mitten: a rounded block over the palm + fingers and a thumb."""
    me = obj.data
    co = _co(me)
    gidx = {g.name: g.index for g in obj.vertex_groups}
    skin_idx = [i for i, m in enumerate(me.materials) if m and m.name.startswith("MAT_Skin")]
    added = 0
    new_faces = []
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.verts.ensure_lookup_table()
    deform = bm.verts.layers.deform.verify()
    plans = []
    for side, sx in (("Left", 1), ("Right", -1)):
        hand_groups = [n for n in gidx if n.startswith(P + side + "Hand")]
        hw = _weights(obj, hand_groups)
        wrist = np.array(bones[P + side + "Hand"]["head"])
        mid_tip = np.array(bones[P + side + "HandMiddle3"]["tail"])
        ax = mid_tip - wrist
        Lh = np.linalg.norm(ax)
        ax /= Lh
        idx1 = np.array(bones[P + side + "HandIndex1"]["head"])
        pk1 = np.array(bones[P + side + "HandPinky1"]["head"])
        across = idx1 - pk1
        palm_w = np.linalg.norm(across)
        across -= (across @ ax) * ax
        across /= np.linalg.norm(across)
        nrm = np.cross(ax, across)
        # delete: vertices mostly on the hand, beyond a point just past the wrist
        kill = (hw > 0.5) & (((co - wrist) @ ax) > 0.15 * Lh)
        # reference vertex for the copied attributes (uv / colour): a skin vertex at the wrist
        ref_i = int(np.argmin(np.linalg.norm(co - (wrist + ax * 0.1 * Lh), axis=1)))
        ref_v = bm.verts[ref_i]
        ref_loop = ref_v.link_loops[0] if ref_v.link_loops else None
        plans.append((side, wrist, ax, Lh, across, palm_w, nrm, ref_v, ref_loop, [bm.verts[i] for i in np.nonzero(kill)[0]]))
    # snapshot the reference attributes before deleting anything
    snaps = []
    for side, wrist, ax, Lh, across, palm_w, nrm, ref_v, ref_loop, kill_vs in plans:
        vcol = {layer.name: tuple(ref_v[layer]) for layer in list(bm.verts.layers.float_color.values()) + list(bm.verts.layers.color.values())}
        luv = {layer.name: tuple(ref_loop[layer].uv) for layer in bm.loops.layers.uv.values()} if ref_loop else {}
        lcol = {layer.name: tuple(ref_loop[layer]) for layer in list(bm.loops.layers.float_color.values()) + list(bm.loops.layers.color.values())} if ref_loop else {}
        snaps.append((vcol, luv, lcol))
    bmesh.ops.delete(bm, geom=[v for pl in plans for v in pl[-1]], context="VERTS")
    for (side, wrist, ax, Lh, across, palm_w, nrm, _rv, _rl, _k), (vcol, luv, lcol) in zip(plans, snaps):
        hand_g = gidx[P + side + "Hand"]
        frame = np.array([ax, across, nrm])
        pieces = []
        # mitten: block from the wrist to the finger tips, flattened across the palm
        c = wrist + ax * Lh * 0.52
        pieces.append((c, np.array([Lh * 0.50, palm_w * 0.78 * thick, palm_w * 0.50 * thick]), frame))
        # thumb: short round stub on the index side, angled out and forward
        t0 = np.array(bones[P + side + "HandThumb2"]["head"])
        t1 = np.array(bones[P + side + "HandThumb3"]["tail"])
        tax = t1 - t0
        tl = np.linalg.norm(tax)
        tax /= tl
        tac = np.cross(tax, nrm)
        tac /= np.linalg.norm(tac)
        tfr = np.array([tax, tac, np.cross(tax, tac)])
        pieces.append((t0 + tax * tl * 0.35, np.array([tl * 0.62, palm_w * 0.30 * thick, palm_w * 0.28 * thick]), tfr))
        for c, axes, fr in pieces:
            V, F, N = _ellipsoid(c, axes, fr)
            vs = []
            for p in V:
                v = bm.verts.new(tuple(p))
                v[deform][hand_g] = 1.0
                vs.append(v)
            for f in F:
                face = bm.faces.new([vs[i] for i in f])
                face.material_index = skin_idx[0]
                face.smooth = True
                new_faces.append(face)
                for lp in face.loops:
                    for layer in bm.loops.layers.uv.values():
                        if layer.name in luv:
                            lp[layer].uv = luv[layer.name]
                    for layer in list(bm.loops.layers.float_color.values()) + list(bm.loops.layers.color.values()):
                        if layer.name in lcol:
                            lp[layer] = lcol[layer.name]
            for v in vs:
                for layer in list(bm.verts.layers.float_color.values()) + list(bm.verts.layers.color.values()):
                    if layer.name in vcol:
                        v[layer] = vcol[layer.name]
            added += len(vs)
    bmesh.ops.recalc_face_normals(bm, faces=new_faces)
    bm.to_mesh(me)
    bm.free()
    me.update()
    print(f"[chibi] mitten hands: +{added} verts")


# ----------------------------------------------------------------- trims
def _border_loops(bm, edge_pred):
    """Edges selected by edge_pred → list of vertex chains (closed or open)."""
    edges = [e for e in bm.edges if edge_pred(e)]
    adj = {}
    for e in edges:
        a, b = e.verts
        adj.setdefault(a, []).append(b)
        adj.setdefault(b, []).append(a)
    seen = set()
    loops = []
    for start in adj:
        if start in seen:
            continue
        chain = [start]
        seen.add(start)
        cur, prev = start, None
        while True:
            nxt = [v for v in adj[cur] if v is not prev and v not in seen]
            if not nxt:
                break
            prev, cur = cur, nxt[0]
            chain.append(cur)
            seen.add(cur)
        if len(chain) >= 6:
            loops.append(chain)
    return loops


def add_trims(obj, bones, radius=0.0032, cloth=("MAT_Top", "MAT_Bottom"), smooth_path=0):
    """Rolled edge (a thin tube) along the sleeve cuffs (cloth ↔ skin border on the arms) and the open hem
    of the skirt / dress. The tube takes the cloth material and the weights of the border vertices."""
    me = obj.data
    names = [_base(m.name) if m else "" for m in me.materials]
    arm_groups = {g.index for g in obj.vertex_groups
                  if any(k in g.name for k in ("LeftArm", "RightArm", "ForeArm"))}
    z_waist = bones[P + "Spine"]["head"][2]
    bm = bmesh.new()
    bm.from_mesh(me)
    deform = bm.verts.layers.deform.verify()

    def mat(f):
        return names[f.material_index]

    def arm_w(v):
        return sum(w for g, w in v[deform].items() if g in arm_groups)

    def is_trim_edge(e):
        fs = list(e.link_faces)
        if len(fs) == 1:                                   # open hem of the skirt / dress
            return mat(fs[0]) in cloth and e.verts[0].co.z < z_waist - 0.02
        if len(fs) == 2:                                   # sleeve cuff: cloth ↔ skin on the arm
            a, b = mat(fs[0]), mat(fs[1])
            cross = (a in cloth and b.startswith("MAT_Skin")) or (b in cloth and a.startswith("MAT_Skin"))
            return cross and arm_w(e.verts[0]) > 0.5 and arm_w(e.verts[1]) > 0.5
        return False

    loops = _border_loops(bm, is_trim_edge)
    n_tubes = 0
    new_faces = []
    for chain in loops:
        pts = np.array([tuple(v.co) for v in chain])
        nrms = np.array([tuple(v.normal) for v in chain])
        cm = None
        for f in chain[0].link_faces:
            if mat(f) in cloth:
                cm = f.material_index
        if cm is None:
            continue
        closed = np.linalg.norm(pts[0] - pts[-1]) < 0.02
        n = len(pts)
        if smooth_path and closed and n > 2 * smooth_path + 2:
            # even out a zig-zag border (sleeve cuff): circular moving average, applied to the border too
            for _ in range(smooth_path):
                pts = (np.roll(pts, 1, 0) + 2 * pts + np.roll(pts, -1, 0)) / 4
                nrms = (np.roll(nrms, 1, 0) + 2 * nrms + np.roll(nrms, -1, 0)) / 4
            for v, p in zip(chain, pts):
                v.co = tuple(p)
        K = 8
        ring_vs = []
        for i in range(n):
            if closed:
                t = pts[(i + 1) % n] - pts[(i - 1) % n]
            else:
                t = pts[min(i + 1, n - 1)] - pts[max(i - 1, 0)]
            t /= np.linalg.norm(t) + 1e-12
            o = nrms[i] - (nrms[i] @ t) * t
            o /= np.linalg.norm(o) + 1e-12
            b2 = np.cross(t, o)
            c = pts[i] + o * radius * 0.55
            src = chain[i]
            ring = []
            for j in range(K):
                ph = 2 * math.pi * j / K
                p = c + (o * math.cos(ph) + b2 * math.sin(ph)) * radius
                v = bm.verts.new(tuple(p))
                for g, wv in src[deform].items():
                    v[deform][g] = wv
                for layer in list(bm.verts.layers.float_color.values()) + list(bm.verts.layers.color.values()):
                    v[layer] = src[layer]
                ring.append(v)
            ring_vs.append(ring)
        rows = list(range(n)) + ([0] if closed else [])
        for a, b in zip(rows[:-1], rows[1:]):
            for j in range(K):
                j1 = (j + 1) % K
                try:
                    f = bm.faces.new([ring_vs[a][j], ring_vs[a][j1], ring_vs[b][j1], ring_vs[b][j]])
                except ValueError:
                    continue
                f.material_index = cm
                f.smooth = True
                new_faces.append(f)
                ref = next((lp for lp in chain[a].link_loops if mat(lp.face) in cloth), None)
                if ref is not None:
                    for lp in f.loops:
                        for layer in bm.loops.layers.uv.values():
                            lp[layer].uv = ref[layer].uv
                        for layer in list(bm.loops.layers.float_color.values()) + list(bm.loops.layers.color.values()):
                            lp[layer] = ref[layer]
        n_tubes += 1
    bmesh.ops.recalc_face_normals(bm, faces=new_faces)
    bm.to_mesh(me)
    bm.free()
    me.update()
    print(f"[chibi] trims: {n_tubes} rolled edges ({[len(c) for c in loops]} verts)")


# ----------------------------------------------------------------- surface
def smooth_surface(obj, iters=12, lam=0.5, mu=-0.53, skip=("MAT_Shoe", "MAT_ShoeSole"), only=None, free_hand=False):
    """Taubin smoothing (no shrinking) of the body / clothes: removes the small waves left by the
    re-proportioning (upper arms, flanks, sock tops, hems). Shoes, mittens and open borders stay put."""
    me = obj.data
    co = _co(me)
    n = len(co)
    hand = _weights(obj, [g.name for g in obj.vertex_groups if "Hand" in g.name])
    fixed = _mat_mask(obj, lambda m: m in skip) | ((hand > 0.5) & (not free_hand))
    nb = [[] for _ in range(n)]
    cnt = {}
    for e in me.edges:
        a, b = e.vertices
        nb[a].append(b)
        nb[b].append(a)
        cnt[e.key] = 0
    for p in me.polygons:
        for k in p.edge_keys:
            cnt[k] += 1
    for k, c in cnt.items():
        if c < 2:
            fixed[list(k)] = True
    if only is not None:
        fixed |= ~only
    idx = np.array([i for i in range(n) if nb[i] and not fixed[i]])
    for _ in range(iters):
        for f in (lam, mu):
            avg = np.array([co[nb[i]].mean(0) for i in idx])
            co[idx] += f * (avg - co[idx])
    _set_co(me, co)
    print(f"[chibi] surface smoothed: {len(idx)} verts × {iters}")


def flatten_torso(obj, bones, iters=120):
    """Strong smoothing of the chest / belly / hips only (no anatomical relief, no pointed hip corners of the
    dress): the torso between the crotch and the armpits, away from the arms and legs."""
    co = _co(obj.data)
    arm = _weights(obj, [g.name for g in obj.vertex_groups if "Arm" in g.name or "Hand" in g.name])
    leg = _weights(obj, [g.name for g in obj.vertex_groups if "Leg" in g.name or "Foot" in g.name])
    z0 = bones[P + "LeftUpLeg"]["head"][2] - 0.03
    z1 = bones[P + "LeftArm"]["head"][2] + 0.012
    only = (co[:, 2] > z0) & (co[:, 2] < z1) & (arm < 0.3) & (leg < 0.6)
    smooth_surface(obj, iters=iters, only=only)
    # the adult body's baked shading (vertex colour "Col") still drew chest / crease lines: even it out
    me = obj.data
    if "Col" in me.color_attributes:
        ca = me.color_attributes["Col"]
        if ca.domain == "POINT":
            c = np.empty(len(me.vertices) * 4, np.float32)
            ca.data.foreach_get("color", c)
            c = c.reshape(-1, 4)
            c[only, :3] = np.median(c[only, :3], axis=0)
            ca.data.foreach_set("color", c.ravel())
    # legs: bare knees / calves get the same strong smoothing (no polygon waves)
    shoe = _mat_mask(obj, lambda m: m.startswith("MAT_Shoe"))
    legs = (leg > 0.6) & ~shoe & (co[:, 2] < z0 + 0.03)
    smooth_surface(obj, iters=40, only=legs)


def round_torso(obj, bones, harmonics=2, z_smooth=4):
    """Hoodie (body 106): each horizontal slice of the torso becomes a smooth low-order curve (Fourier fit up to
    `harmonics`) → no chest outline, no shoulder-blade / belly bumps; front and back read as flat planes."""
    me = obj.data
    co = _co(me)
    arm_w = _weights(obj, [g.name for g in obj.vertex_groups if "Arm" in g.name or "Hand" in g.name])
    leg_w = _weights(obj, [g.name for g in obj.vertex_groups if "Leg" in g.name or "Foot" in g.name])
    z0 = bones[P + "LeftUpLeg"]["head"][2] - 0.005
    z1 = bones[P + "LeftArm"]["head"][2] - 0.004
    mid = co[(co[:, 2] > z0) & (co[:, 2] < z1) & (np.abs(co[:, 0]) < 0.02), 1]
    cy = 0.5 * (mid.min() + mid.max())
    region = (co[:, 2] > z0 - 0.02) & (co[:, 2] < z1 + 0.02) & (arm_w < 0.3) & (leg_w < 0.5)
    rel = co[:, :2] - np.array([0.0, cy])
    r = np.linalg.norm(rel, axis=1)
    th = np.arctan2(rel[:, 0], -rel[:, 1])
    NZ, NT = 18, 48
    zs = np.linspace(z0, z1, NZ)
    zb = np.clip(np.round((co[:, 2] - z0) / (z1 - z0) * (NZ - 1)).astype(int), 0, NZ - 1)
    tb = ((th + math.pi) / (2 * math.pi) * NT).astype(int) % NT
    angs = -math.pi + (np.arange(NT) + 0.5) * 2 * math.pi / NT
    basis = [np.ones(NT)]
    for k in range(1, harmonics + 1):
        basis += [np.cos(k * angs), np.sin(k * angs)]
    B = np.stack(basis, 1)
    coef = np.zeros((NZ, B.shape[1]))
    for i in range(NZ):
        R = np.full(NT, np.nan)
        for j in range(NT):
            m = region & (zb == i) & (tb == j)
            if m.sum() >= 2:
                R[j] = np.percentile(r[m], 70)
        good = ~np.isnan(R)
        if good.sum() < 8:
            coef[i] = np.nan
            continue
        coef[i] = np.linalg.lstsq(B[good], R[good], rcond=None)[0]
    for c_ in range(coef.shape[1]):
        col = coef[:, c_]
        good = ~np.isnan(col)
        coef[:, c_] = np.interp(np.arange(NZ), np.nonzero(good)[0], col[good])
    coef = _smooth_lin(coef, z_smooth)
    # per vertex target radius
    zf = np.clip((co[:, 2] - z0) / (z1 - z0) * (NZ - 1), 0, NZ - 1)
    i0 = np.floor(zf).astype(int)
    i1 = np.clip(i0 + 1, 0, NZ - 1)
    fz = zf - i0
    cv = coef[i0] * (1 - fz)[:, None] + coef[i1] * fz[:, None]
    bv = [np.ones(len(co))]
    for k in range(1, harmonics + 1):
        bv += [np.cos(k * th), np.sin(k * th)]
    target = (cv * np.stack(bv, 1)).sum(1)
    fade = np.clip((co[:, 2] - (z0 - 0.02)) / 0.02, 0, 1) * np.clip((z1 + 0.02 - co[:, 2]) / 0.025, 0, 1)
    fade *= np.clip((0.3 - arm_w) / 0.3, 0, 1) * np.clip((0.5 - leg_w) / 0.5, 0, 1)
    d = (target - r) * fade * region
    co[:, :2] += rel / (r[:, None] + 1e-9) * d[:, None]
    _set_co(me, co)
    print(f"[chibi] torso rounded (harmonics ≤ {harmonics}): moved up to {np.abs(d).max() * 1000:.1f} mm")
    return region


def fix_winding(obj):
    """Hoodie (body 106): a few chest / armpit faces of the adult body are wound inside out (dark "︶" lines and
    stray outline strokes once the torso is flattened). Make the winding consistent, facing outwards."""
    me = obj.data
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    me.update()


def tube_legs(obj, bones, puff=1.04, taper=0.06, round_len=0.34):
    """Bare legs (body 106): straight, round, slightly puffy cylinders from the shorts hem down to the shoe —
    no knee, calf or sock-top relief. The bottom rounds off (quarter circle) into the shoe opening instead of
    pinching in at the ankle."""
    me = obj.data
    co = _co(me)
    names = [_base(m.name) if m else "" for m in me.materials]
    vmat = np.zeros(len(co), dtype=object)
    vmat[:] = ""
    for poly in me.polygons:
        for vi in poly.vertices:
            vmat[vi] = names[poly.material_index]
    bottom = np.array([m in ("MAT_Bottom", "MAT_Top", "MAT_Inner") for m in vmat])
    shoe = np.array([m.startswith("MAT_Shoe") for m in vmat])
    is_leg_skin = np.array([m.startswith("MAT_Skin") or m == "MAT_Sock" for m in vmat])
    for side in ("Left", "Right"):
        w = _weights(obj, [P + side + n for n in ("UpLeg", "Leg", "Foot")])
        sel = is_leg_skin & ~bottom & ~shoe & (w > 0.5)
        if sel.sum() < 20:
            continue
        ankle = np.array(bones[P + side + "Foot"]["head"])
        z_hi = co[sel, 2].max()
        top_ring = sel & (co[:, 2] > z_hi - 0.008)
        a = co[top_ring].mean(0)
        sh = shoe & (w > 0.3)
        sh_top = co[sh, 2].max()
        ring = sh & (co[:, 2] > sh_top - 0.006)
        u = co[ring].mean(0) - a                              # straight axis: hem centre → shoe opening centre
        u /= np.linalg.norm(u)
        rel = co - a
        s_ = rel @ u
        foot = a + np.outer(s_, u)
        radial = co - foot
        dist = np.linalg.norm(radial, axis=1)
        L = float(np.median(s_[ring]))                         # axis length down to the shoe top
        r_open = float(np.percentile(dist[ring], 50))
        # shoe collar a bit wider (fades out towards the sole) so the leg sits in it without a pinched neck
        sh_bot = co[sh, 2].min()
        hd = np.linalg.norm((co - (a + np.outer(s_, u)))[:, :2], axis=1)
        collar = sh & (hd < 1.5 * r_open)                     # heel / collar only, never the toe box
        k = np.clip((co[:, 2] - sh_bot) / max(sh_top - sh_bot, 1e-6), 0, 1) ** 2 * 0.15 * collar
        cen = a + np.outer(s_, u)
        co[sh] = cen[sh] + (co[sh] - cen[sh]) * (1 + k[sh, None])
        radial = co - foot
        dist = np.linalg.norm(radial, axis=1)
        r_open *= 1.15
        t = s_ / max(L, 1e-6)
        R_top = np.percentile(dist[top_ring], 60) * puff
        R = R_top * (1 - taper * np.clip(t, 0, 1))
        R_bot = max(r_open * 1.0, 0.004)
        uu = np.clip((t - (1 - round_len)) / round_len, 0, 1)     # 0 … 1 over the last part
        target = R - (R - R_bot) * uu * uu * (3 - 2 * uu)        # eased: no ledge at the bottom of the cylinder
        inside = (t > 1.0)                                     # inside the shoe: tuck under the opening
        target = np.where(inside, np.minimum(dist, R_bot), target)
        fade = np.clip((t + 0.02) / 0.02, 0, 1)
        d = (target - dist) * fade * sel
        co += radial / (dist[:, None] + 1e-9) * d[:, None]
        print(f"[chibi] {side} leg → cylinder r {R_top * 1000:.1f} mm, rounds into shoe opening r {R_bot * 1000:.1f} mm")
    _set_co(me, co)
    legs = is_leg_skin & ~bottom & ~shoe
    smooth_surface(obj, iters=20, only=legs)


def smooth_wrists(obj, bones, reach=0.05, iters=60):
    """Sleeve cuff ↔ mitten (body 106): even out the crumpled sleeve end (small vertex steps) before the rolled
    trim is added, so the wrist reads as one clean ring and deforms cleanly. Only the sleeve (cloth) moves."""
    co = _co(obj.data)
    cloth = _mat_mask(obj, lambda m: m in ("MAT_Top",))
    only = np.zeros(len(co), bool)
    for side in ("Left", "Right"):
        wr = np.array(bones[P + side + "Hand"]["head"])
        only |= (np.linalg.norm(co - wr, axis=1) < reach) & cloth
    smooth_surface(obj, iters=iters, only=only, free_hand=True)


def add_hood(obj, bones):
    """Hood of the hoodie (body 106): a soft folded lump on the upper back below the head, MAT_Top, Spine2."""
    me = obj.data
    co = _co(me)
    gidx = {g.name: g.index for g in obj.vertex_groups}
    top_i = next(i for i, m in enumerate(me.materials) if m and _base(m.name) == "MAT_Top")
    neck = np.array(bones[P + "Neck"]["head"])
    sp2 = np.array(bones[P + "Spine2"]["head"])
    band = (np.abs(co[:, 2] - (neck[2] - 0.02)) < 0.01) & (np.abs(co[:, 0]) < 0.03)
    back_y = co[band, 1].max() if band.any() else neck[1] + 0.05
    c = np.array([0.0, back_y + 0.010, neck[2] - 0.030])
    V, F, N = _ellipsoid(c, np.array([0.062, 0.022, 0.040]), np.eye(3), nu=20, nv=12)
    bm = bmesh.new()
    bm.from_mesh(me)
    deform = bm.verts.layers.deform.verify()
    ref = min(bm.verts, key=lambda v: (v.co - __import__("mathutils").Vector(c)).length)
    ref_loop = next((lp for lp in ref.link_loops if lp.face.material_index == top_i), None)
    vs = []
    for p in V:
        v = bm.verts.new(tuple(p))
        v[deform][gidx[P + "Spine2"]] = 1.0
        for layer in list(bm.verts.layers.float_color.values()) + list(bm.verts.layers.color.values()):
            v[layer] = ref[layer]
        vs.append(v)
    faces = []
    for f in F:
        face = bm.faces.new([vs[i] for i in f])
        face.material_index = top_i
        face.smooth = True
        faces.append(face)
        if ref_loop is not None:
            for lp in face.loops:
                for layer in bm.loops.layers.uv.values():
                    lp[layer].uv = ref_loop[layer].uv
                for layer in list(bm.loops.layers.float_color.values()) + list(bm.loops.layers.color.values()):
                    lp[layer] = ref_loop[layer]
    bmesh.ops.recalc_face_normals(bm, faces=faces)
    bm.to_mesh(me)
    bm.free()
    me.update()
    print(f"[chibi] hood at y {c[1]:.3f} z {c[2]:.3f}")


def add_hoodie_details(obj, bones):
    """Front of the hoodie: a hood collar roll around the neck and a kangaroo pocket on the belly."""
    import mathutils
    import mathutils.kdtree
    me = obj.data
    co = _co(me)
    gidx = {g.name: g.index for g in obj.vertex_groups}
    top_i = next(i for i, m in enumerate(me.materials) if m and _base(m.name) == "MAT_Top")
    neck = np.array(bones[P + "Neck"]["head"])
    sp1 = np.array(bones[P + "Spine1"]["head"])
    bm = bmesh.new()
    bm.from_mesh(me)
    deform = bm.verts.layers.deform.verify()
    tops = [v for v in bm.verts if any(lp.face.material_index == top_i for lp in v.link_loops)]
    ref = tops[len(tops) // 2]
    ref_loop = next(lp for lp in ref.link_loops if lp.face.material_index == top_i)
    new_faces = []

    def add(V, F, w):
        vs = []
        for p in V:
            v = bm.verts.new(tuple(p))
            v[deform][gidx[P + w]] = 1.0
            for layer in list(bm.verts.layers.float_color.values()) + list(bm.verts.layers.color.values()):
                v[layer] = ref[layer]
            vs.append(v)
        for f in F:
            face = bm.faces.new([vs[i] for i in f])
            face.material_index = top_i
            face.smooth = True
            new_faces.append(face)
            for lp in face.loops:
                for layer in bm.loops.layers.uv.values():
                    lp[layer].uv = ref_loop[layer].uv
    # collar: torus around the neck base, hugging the body
    zc = neck[2] - 0.018
    band = np.abs(co[:, 2] - zc) < 0.008
    rel = co[band, :2] - neck[:2]
    ang = np.arctan2(rel[:, 0], -rel[:, 1]); rad = np.linalg.norm(rel, axis=1)
    sel = rad < 0.09
    NA, K = 32, 10
    V, F = [], []
    for i in range(NA):
        a = 2 * math.pi * i / NA
        m = sel & (np.abs((ang - a + math.pi) % (2 * math.pi) - math.pi) < 0.3)
        R = (rad[m].max() if m.any() else 0.05) + 0.004
        c = np.array([neck[0] + R * math.sin(a), neck[1] - R * math.cos(a), zc])
        o = np.array([math.sin(a), -math.cos(a), 0.0])
        for j in range(K):
            ph = 2 * math.pi * j / K
            V.append(c + o * 0.008 * math.cos(ph) + np.array([0, 0, 0.011]) * math.sin(ph))
    for i in range(NA):
        for j in range(K):
            i1, j1 = (i + 1) % NA, (j + 1) % K
            F.append((i * K + j, i * K + j1, i1 * K + j1, i1 * K + j))
    add(V, F, "Spine2")
    # kangaroo pocket: a flat, wide trapezoid (narrow top, wide bottom) lying on the belly front
    fr_all = co[(co[:, 1] < neck[1]) & (np.abs(co[:, 0]) < 0.10)]
    kd = mathutils.kdtree.KDTree(len(fr_all))
    for i, p in enumerate(fr_all):
        kd.insert((p[0], 0.0, p[2]), i)
    kd.balance()

    def front_y(x, z):
        hits = kd.find_n((x, 0.0, z), 8)
        wsum = sum(1.0 / (dd + 1e-4) for _, _, dd in hits)
        return sum(fr_all[i][1] / (dd + 1e-4) for _, i, dd in hits) / wsum
    z_bot, h = sp1[2] - 0.050, 0.044
    arm_w = _weights(obj, [g.name for g in obj.vertex_groups if "Arm" in g.name or "Hand" in g.name])
    row = co[(np.abs(co[:, 2] - (z_bot + h * 0.5)) < 0.006) & (arm_w < 0.2)]
    half = (row[:, 0].max() - row[:, 0].min()) * 0.5 if len(row) else 0.09
    wb, wt, rc = half * 0.60, half * 0.41, 0.009           # bottom / top half-widths, corner radius
    NU, NV = 28, 12
    V, F = [], []
    for j in range(NV + 1):
        v = j / NV
        zz = z_bot + v * h
        hw = wb + (wt - wb) * v
        e = min(v * h, (1 - v) * h)                         # distance to the bottom / top edge
        if e < rc:                                          # rounded corners
            hw -= rc * (1 - math.sqrt(max(0.0, 1 - (1 - e / rc) ** 2)))
        for i in range(NU + 1):
            u = -1 + 2 * i / NU
            x = u * hw
            ed = min(e, (1 - abs(u)) * hw)
            off = 0.0050 * math.sqrt(min(1.0, ed / 0.007)) - 0.0015   # soft rounded edge, sunk at the border
            V.append((x, front_y(x, zz) - off, zz))
    for j in range(NV):
        for i in range(NU):
            a0 = j * (NU + 1) + i
            F.append((a0, a0 + 1, a0 + NU + 2, a0 + NU + 1))
    add(np.array(V), F, "Spine1")
    bmesh.ops.recalc_face_normals(bm, faces=new_faces)
    bm.to_mesh(me)
    bm.free()
    me.update()
    print(f"[chibi] hoodie: collar + trapezoid pocket (half widths {wt:.3f}/{wb:.3f}, h {h:.3f})")
