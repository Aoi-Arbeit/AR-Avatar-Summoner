"""Outfits added after the first sets, shared by both pipelines (no Blender import here).

Internal body ids (the `bid` of build_assets.build_body):
  5  one-piece dress            (the chibi pipeline has it built in; the semi-real one takes it from here)
  7  sailor uniform             short-sleeve blouse with a deep V + pleated skirt (collar / scarf: outfit_details)
  8  tracksuit                  zip jacket + full-length jersey trousers (zip / collar / side stripes: outfit_details)
  9  overalls                   T-shirt + high-rise denim overalls with a bib (straps / buttons: outfit_details)

A garment is a labelling of the base body's vertices (skin / top / bottom / inner / sock); build_body() turns
each label into its own displaced shell and snaps the label borders to the hem planes given here.
Coordinates: adult base, Blender metres, Z up, the character faces -Y (left = +X).
"""
from __future__ import annotations

import numpy as np

SNEAKERS = {3, 6, 8, 9}          # sneakers (else loafers / strap shoes)
LOOSE_TOP = {3, 6, 8}            # sweat-like tops: drape loosely, wider sleeves
SKIRTS = {4: "pleats", 5: "dress", 7: "pleats"}
LABELS = {5: "ワンピース", 7: "セーラー服", 8: "ジャージ", 9: "オーバーオール"}
SPECS = tuple(LABELS)            # the body ids defined here


def _arm_cut(base, t):
    """hem planes across both upper arms at fraction t (0 shoulder .. 1 elbow)"""
    out = []
    for sd in ("Left", "Right"):
        b = base.bone(f"{sd}Arm")
        d = b["tail"] - b["head"]
        out.append((b["head"] + d * t, d / np.linalg.norm(d)))
    return out


def _wrists(base):
    out = []
    for sd in ("Left", "Right"):
        h = base.bone(f"{sd}Hand")["head"]
        fa = base.bone(f"{sd}ForeArm")
        d = fa["tail"] - fa["head"]
        d /= np.linalg.norm(d)
        out.append((h - d * 0.012, d))
    return out


def body_spec(base, bid, q, neckline_ok):
    """(vertex labels, {label: (fabric, thickness, material)}) for the outfits of this module."""
    V = base.V
    z = V[:, 2]
    hips_z = base.bone("Hips")["head"][2]
    knee_z = base.bone("LeftLeg")["head"][2]
    ankle_z = base.bone("LeftFoot")["head"][2]
    upleg_z = base.bone("LeftUpLeg")["head"][2]
    waist_z = base.bone("Spine")["head"][2] + 0.01
    lab = np.array(["skin"] * len(V), dtype=object)
    short_sleeve = lambda t: ~((q["forearm"] > 0.3) | ((q["upperarm"] > 0.4) & (q["t_arm"] > t)))
    if bid == 5:
        top = neckline_ok(base, V, 0.070, 0.055, 0.010) & (q["hand"] < 0.2) & (z > upleg_z - 0.085) & short_sleeve(0.36)
        lab[top] = "top"
        lab[(z < knee_z - 0.06) & (lab == "skin")] = "sock"
        return lab, dict(top=("cotton", 0.007, "MAT_Top"), sock=("knit_rib", 0.0028, "MAT_Sock"))
    if bid == 7:
        top = neckline_ok(base, V, 0.068, 0.095, 0.010) & (q["hand"] < 0.2) & (z > waist_z - 0.045) & short_sleeve(0.42)
        lab[top] = "top"
        inner = (z <= waist_z - 0.045) & (z > upleg_z - 0.085) & (lab == "skin") & ((q["hips"] + q["upleg"] + q["torso"]) > 0.5)
        lab[inner] = "inner"
        lab[(z < knee_z - 0.06) & (lab == "skin")] = "sock"
        return lab, dict(top=("cotton", 0.007, "MAT_Top"), inner=("jersey", 0.003, "MAT_Inner"),
                         sock=("knit_rib", 0.0028, "MAT_Sock"))
    if bid == 8:
        top = neckline_ok(base, V, 0.072, 0.030, 0.010) & (q["hand"] < 0.25) & (z > hips_z - 0.07)
        bottom = (z <= hips_z - 0.07 + 1e-9) & (z > ankle_z + 0.035)
        lab[bottom] = "bottom"
        lab[top] = "top"
        lab[(lab == "skin") & (z <= ankle_z + 0.035)] = "sock"
        return lab, dict(top=("jersey", 0.014, "MAT_Top"), bottom=("jersey", 0.0085, "MAT_Bottom"),
                         sock=("knit_rib", 0.0025, "MAT_Sock"))
    if bid == 9:
        top = neckline_ok(base, V, 0.075, 0.045, 0.012) & (q["hand"] < 0.2) & (z > hips_z - 0.07) & short_sleeve(0.45)
        lab[top] = "top"
        bib = bib_box(base)
        front = V[:, 1] < base.bone("Spine1")["head"][1]
        no_arm = (q["hand"] < 0.2) & ((q["upperarm"] + q["forearm"]) < 0.3)
        # bib: a plain box on the front (no weight-mask contour: its edges then follow the hem planes exactly)
        bottom = ((z <= hips_z + 0.05) & (z > ankle_z + 0.035) & no_arm) \
            | (front & no_arm & (np.abs(V[:, 0]) < bib["half_w"]) & (z <= bib["top"]) & (z > hips_z))
        lab[bottom] = "bottom"
        lab[(lab == "skin") & (z <= ankle_z + 0.035)] = "sock"
        return lab, dict(top=("jersey", 0.006, "MAT_Top"), bottom=("denim", 0.0075, "MAT_Bottom"),
                         sock=("knit_rib", 0.0025, "MAT_Sock"))
    raise ValueError(bid)


def bib_box(base):
    """the overalls' bib: half width and top edge (adult base)"""
    return dict(half_w=0.085, top=base.bone("Spine2")["head"][2] - 0.005)


def hem_planes(base, bid):
    hips_z = base.bone("Hips")["head"][2]
    ankle_z = base.bone("LeftFoot")["head"][2]
    knee_z = base.bone("LeftLeg")["head"][2]
    upleg_z = base.bone("LeftUpLeg")["head"][2]
    waist_z = base.bone("Spine")["head"][2] + 0.01
    Z = np.array([0, 0, 1.0])
    X = np.array([1.0, 0, 0])
    pl = {}

    def add(a, b, planes):
        pl[(a, b)] = planes
        pl[(b, a)] = planes
    if bid == 5:
        add("top", "skin", _arm_cut(base, 0.36) + [(np.array([0, 0, upleg_z - 0.085]), Z)])
        add("sock", "skin", [(np.array([0, 0, knee_z - 0.06]), Z)])
    elif bid == 7:
        add("top", "skin", _arm_cut(base, 0.42))
        add("top", "inner", [(np.array([0, 0, waist_z - 0.045]), Z)])
        add("inner", "skin", [(np.array([0, 0, upleg_z - 0.085]), Z)])
        add("sock", "skin", [(np.array([0, 0, knee_z - 0.06]), Z)])
    elif bid == 8:
        add("top", "bottom", [(np.array([0, 0, hips_z - 0.07]), Z)])
        add("bottom", "sock", [(np.array([0, 0, ankle_z + 0.035]), Z)])
        add("top", "skin", _wrists(base))
    elif bid == 9:
        bib = bib_box(base)
        add("top", "bottom", [(np.array([0, 0, hips_z + 0.05]), Z), (np.array([0, 0, bib["top"]]), Z),
                              (np.array([bib["half_w"], 0, 0]), X), (np.array([-bib["half_w"], 0, 0]), X)])
        add("bottom", "sock", [(np.array([0, 0, ankle_z + 0.035]), Z)])
        add("top", "skin", _arm_cut(base, 0.45))
    return pl


def materials(bid, mats):
    """{material name: Blender material}; names the app recolours: MAT_Top / MAT_Bottom / MAT_Shoes."""
    c = mats.cloth
    if bid == 5:
        return {"MAT_Top": c("MAT_Top", "cotton", (0.96, 0.66, 0.72), 0.8, 3.0, 0.6, sheen=0.2),
                "MAT_Shoes": c("MAT_Shoes", "leather", (0.55, 0.12, 0.14), 0.35, 4.0, 0.5),
                "MAT_Sock": c("MAT_Sock", "knit_rib", (0.96, 0.96, 0.95), 0.9, 3.0, 0.8)}
    if bid == 7:   # white blouse, navy skirt / collar (MAT_Bottom), black inner shorts, brown loafers
        return {"MAT_Top": c("MAT_Top", "cotton", (0.96, 0.96, 0.97), 0.75, 3.0, 0.7, sheen=0.2),
                "MAT_Bottom": c("MAT_Bottom", "wool", (0.13, 0.16, 0.32), 0.85, 4.0, 0.9, sheen=0.2),
                "MAT_Inner": c("MAT_Inner", "jersey", (0.08, 0.08, 0.1), 0.9, 3.0, 0.6),
                "MAT_Shoes": c("MAT_Shoes", "leather", (0.22, 0.12, 0.07), 0.32, 4.0, 0.5),
                "MAT_Sock": c("MAT_Sock", "knit_rib", (0.96, 0.96, 0.95), 0.9, 3.0, 0.8)}
    if bid == 8:   # navy jacket + trousers, white sneakers
        return {"MAT_Top": c("MAT_Top", "jersey", (0.16, 0.24, 0.55), 0.8, 3.0, 0.8, sheen=0.35),
                "MAT_Bottom": c("MAT_Bottom", "jersey", (0.16, 0.24, 0.55), 0.8, 3.0, 0.8, sheen=0.35),
                "MAT_Shoes": c("MAT_Shoes", "leather", (0.94, 0.94, 0.94), 0.55, 4.0, 0.6),
                "MAT_Sock": c("MAT_Sock", "knit_rib", (0.95, 0.95, 0.95), 0.9, 3.0, 0.8)}
    if bid == 9:   # cream T-shirt, denim overalls, red sneakers
        return {"MAT_Top": c("MAT_Top", "jersey", (0.97, 0.93, 0.84), 0.85, 3.0, 0.8, sheen=0.25),
                "MAT_Bottom": c("MAT_Bottom", "denim", (0.30, 0.44, 0.66), 0.8, 5.0, 1.0),
                "MAT_Shoes": c("MAT_Shoes", "leather", (0.86, 0.24, 0.22), 0.55, 4.0, 0.6),
                "MAT_Sock": c("MAT_Sock", "knit_rib", (0.96, 0.96, 0.95), 0.9, 3.0, 0.8)}
    raise ValueError(bid)
