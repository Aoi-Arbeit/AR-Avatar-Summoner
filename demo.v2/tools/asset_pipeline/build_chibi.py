"""Build the chibi-style assets (faces 101-102, bodies 104-105, hair 108-109, accessories 110-113 + base_rig) into <out>.

Run (Blender as a Python module):  python3 build_chibi.py --out <dir>
Then:  node ../glb_optimize/optimize.mjs <dir> <final>  and copy to frontend/public/assets/v1/chibi/
"""
from __future__ import annotations

import argparse
import json
import math
import re
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(__file__))
import bpy  # noqa: E402

import bl  # noqa: E402
import build_assets as BA  # noqa: E402
import chibi  # noqa: E402
import chibi_acc  # noqa: E402
import chibi_body  # noqa: E402
import chibi_head  # noqa: E402
import outfit_details  # noqa: E402

BODIES = {4: "body_104", 5: "body_105", 6: "body_106",    # ブラウス＆スカート / ワンピース / パーカー＆半ズボン
          7: "body_125", 8: "body_126", 9: "body_127"}    # セーラー服 / ジャージ / オーバーオール (outfits.py)
LONG_SLEEVES = {"body_106", "body_126"}
FACES = (101, 102, 103)                            # にこにこ / おっとり / げんき (chibi_head.FACES)
HAIRS = {"hair_108": "bob", "hair_109": "short", "hair_114": "mash",     # ふんわりボブ / ショート / マッシュショート
         "hair_115": "twin", "hair_116": "pony", "hair_117": "long",     # ツインテール / ポニーテール / ロングストレート
         "hair_118": "bun", "hair_119": "center", "hair_120": "sports",  # おだんご / センター分け / スポーツ刈り
         "hair_121": "twoblock", "hair_122": "seventhree",               # ツーブロック / 七三分け
         "hair_123": "bowl", "hair_124": "perm"}                         # 坊ちゃん刈り / ふんわりパーマ


def _verts(o):
    co = np.empty(len(o.data.vertices) * 3)
    o.data.vertices.foreach_get("co", co)
    return co.reshape(-1, 3)


def _own_material_names(o):
    """Several parts carry materials of the same name (MAT_Skin, MAT_Accessory …); Blender renames the
    later ones to MAT_X.001. Before exporting a part, give its materials the plain names (the app and
    FaceController match them exactly)."""
    for m in o.data.materials:
        plain = re.sub(r"\.\d+$", "", m.name)
        if m.name == plain:
            continue
        other = bpy.data.materials.get(plain)
        if other is not None:
            other.name = plain + "_parked"
        m.name = plain


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--body-only", action="store_true")
    ap.add_argument("--parts", default="", help="comma-separated part names: export only these (and no base_rig)")
    args = ap.parse_args(BA._script_args())
    os.makedirs(args.out, exist_ok=True)
    bl.reset_scene()
    base = BA.Base()
    mats = BA.Mats()
    bones, T = chibi.proportion_bones(base.bones)
    # legs are very short: hems that sit near the knee on an adult would reach the ankles, so raise them
    BA.SKIRT_HEM, BA.SKIRT_HEM_DRESS = chibi.SKIRT_HEM, chibi.SKIRT_HEM_DRESS
    BA.SHORTS_HEM = chibi.SHORTS_HEM
    bodies = {}
    for bid, name in BODIES.items():
        body, _ = BA.build_body(base, bid, mats)
        body.name = body.data.name = name
        chibi.apply_proportions(body, T)
        bodies[name] = body
    V0 = _verts(bodies["body_104"])
    dz = -V0[:, 2].min()
    chibi.shift_all(bones, list(bodies.values()), dz)
    head_j = bones["mixamorig:Head"]["head"]
    neck = bones["mixamorig:Neck"]["head"]
    f = chibi.TORSO / 0.56          # thresholds were tuned at torso scale 0.56
    for body in bodies.values():
        chibi.trim_collar_skin(body, neck, neck[2] - 0.045 * f, head_j[2] + 0.05 * f, 0.0,
                               r_max=0.09 * f * chibi.GIRTH["torso"])   # neck is under the collar / head
    for body in bodies.values():       # deformed look: no waist / chest relief, smooth limbs, mitten hands, trims
        chibi_body.soften_torso(body, bones)
        chibi_body.smooth_limbs(body, bones)
        chibi_body.mitten_hands(body, bones)
        chibi_body.smooth_surface(body)
        chibi_body.flatten_torso(body, bones)
        if body.name in LONG_SLEEVES:
            chibi_body.smooth_wrists(body, bones)
        chibi_body.add_trims(body, bones, smooth_path=8 if body.name in LONG_SLEEVES else 0)
        if body.name == "body_106":
            # hoodie boy: flat torso (no chest outline) and plain cylinder legs
            torso = chibi_body.round_torso(body, bones)
            chibi_body.fix_winding(body)
            chibi_body.smooth_surface(body, iters=30, only=torso)
            chibi_body.tube_legs(body, bones)
            chibi_body.add_hood(body, bones)
            chibi_body.add_hoodie_details(body, bones)
        bid = next(k for k, v in BODIES.items() if v == body.name)
        if bid in outfit_details.DETAILS:   # collar / zip / straps … on the finished surface
            outfit_details.DETAILS[bid](body, bones)
        chibi_body.recompute_normals(body)
    V0 = _verts(bodies["body_104"])
    print(f"[chibi] neck top {V0[:, 2].max():.3f}  head joint z {head_j[2]:.3f}  hips z {bones['mixamorig:Hips']['head'][2]:.3f}")
    built = dict(bodies)
    meta = {}
    if not args.body_only:
        heads = []
        hinfo = None
        for fid in FACES:
            face, info = chibi_head.build_head_face(bones, fid)
            built[face.name] = face
            heads.append(face)
            print(f"[chibi] {face.name}: eye top {info['eye_top']:.4f}")
            if hinfo is None:     # hair and accessories are fitted to the first face (same head for all)
                hinfo = info
        for name, style in HAIRS.items():
            built[name] = chibi_head.build_hair(hinfo, style=style, name=name)
            heads.append(built[name])
        bn = list(bones.keys())
        # hats follow the outer surface of the usual hairstyles (not the bun / tails, which poke out of a hat)
        env = chibi_acc.hair_envelope(hinfo, [built[k] for k in HAIRS if k not in ("hair_115", "hair_116", "hair_118")])
        for name, fn in (("acc_head_110", chibi_acc.build_ribbon), ("acc_head_111", chibi_acc.build_cat_ears),
                         ("acc_face_112", chibi_acc.build_round_glasses),
                         ("acc_head_128", chibi_acc.build_cap), ("acc_head_129", chibi_acc.build_bunny_ears),   # キャップ / うさ耳
                         ("acc_head_130", chibi_acc.build_crown), ("acc_face_131", chibi_acc.build_sunglasses)):  # 王冠 / サングラス
            kw = {"env": env} if name in ("acc_head_128", "acc_head_130") else {}
            built[name] = fn(hinfo, bn, name=name, **kw)
            heads.append(built[name])
        k = chibi.HEAD_SCALE
        anchor = np.array([0.0, hinfo["J"][1], hinfo["chin_z"]])
        for o in heads:
            chibi.scale_about(o, anchor, k)
        top = hinfo["chin_z"] + (hinfo["top_z"] - hinfo["chin_z"]) * k
        head_h = chibi.HEAD_H * k
        meta["height"] = float(top)
        print(f"[chibi] total height {top:.3f} m, chin {hinfo['chin_z']:.3f}, head {head_h:.3f} m → {top / head_h:.2f} heads")
        # muffler: below the (scaled) chin the neck is hidden, so the scarf wraps the collar / shoulder line
        z_ring = neck[2] - 0.020
        band = np.abs(V0[:, 2] - z_ring) < 0.010
        ang = np.arctan2(V0[band, 0] - neck[0], -(V0[band, 1] - neck[1]))     # 0 = front, + = left
        rad = np.hypot(V0[band, 0] - neck[0], V0[band, 1] - neck[1])
        sel = rad < 0.09
        ang, rad = ang[sel], rad[sel]
        nb = 24
        bins = ((ang + math.pi) / (2 * math.pi) * nb).astype(int) % nb
        rmax = np.array([rad[bins == i].max() if (bins == i).any() else rad.max() for i in range(nb)])
        rmax = np.maximum(rmax, np.roll(rmax, 1) * 0.5 + np.roll(rmax, -1) * 0.5)

        def ring_r(a):
            x = ((a + math.pi) / (2 * math.pi) * nb - 0.5) % nb
            i0 = int(x) % nb
            return float(rmax[i0] + (rmax[(i0 + 1) % nb] - rmax[i0]) * (x - int(x))) + 0.004   # hugs the shoulders

        def chest_front(x, z):
            m = (np.abs(V0[:, 0] - x) < 0.012) & (np.abs(V0[:, 2] - z) < 0.008) & (V0[:, 1] < neck[1])
            return float(V0[m, 1].min()) if m.any() else neck[1] - 0.05
        print(f"[chibi] muffler at z {z_ring:.3f} (chin {hinfo['chin_z']:.3f}), ring r {rmax.min():.3f}..{rmax.max():.3f}")
        built["acc_body_113"] = chibi_acc.build_muffler(neck[:2], ring_r, z_ring, chest_front, bn)
        built["acc_body_132"] = chibi_acc.build_bowtie(neck[:2], z_ring - 0.006, chest_front, bn)   # 蝶ネクタイ

        def back_y(x, z):
            m = (np.abs(V0[:, 0] - x) < 0.012) & (np.abs(V0[:, 2] - z) < 0.008) & (V0[:, 1] > neck[1])
            return float(V0[m, 1].max()) if m.any() else neck[1] + 0.05
        sp2 = bones["mixamorig:Spine2"]["head"]
        sp1 = bones["mixamorig:Spine1"]["head"]
        built["acc_body_133"] = chibi_acc.build_wings(sp2[:2], (sp1[2] + sp2[2]) / 2, back_y, bn)          # 天使の羽
    arm = bl.build_armature(bones, "Armature")
    for o in built.values():
        o.parent = arm
        mod = o.modifiers.new("Armature", "ARMATURE")
        mod.object = arm
    # same motions as the other styles; root motion (crouch / jump height) scaled to the legs
    orig_kf = bl.keyframe_pose

    def kf(arm_obj, action, frame, rots, hips_loc=None):
        if hips_loc is not None:
            hips_loc = tuple(v * chibi.LEG for v in hips_loc)
        return orig_kf(arm_obj, action, frame, rots, hips_loc=hips_loc)
    bl.keyframe_pose = kf
    BA.build_actions(arm, chibi=True)
    bl.keyframe_pose = orig_kf
    arm.animation_data.action = None
    for pb in arm.pose.bones:
        pb.rotation_quaternion = (1, 0, 0, 0)
        pb.location = (0, 0, 0)
    only = {x.strip() for x in args.parts.split(",") if x.strip()}
    if not only:
        bl.export_glb(os.path.join(args.out, "base_rig.glb"), [arm], animations=True, draco=False)
    for k, o in built.items():
        if only and k not in only:
            continue
        _own_material_names(o)
        is_face = k.startswith("face_")
        bl.export_glb(os.path.join(args.out, f"{k}.glb"), [o, arm], animations=False, draco=False, export_morph=is_face)
        print(f"[export] {k}.glb {os.path.getsize(os.path.join(args.out, f'{k}.glb')) / 1024:.0f} KB")
    meta["tris"] = {k: sum(len(p.vertices) - 2 for p in o.data.polygons) for k, o in built.items()}
    json.dump(meta, open(os.path.join(args.out, "_chibi_meta.json"), "w"), indent=1)
    print("[done]", meta)


if __name__ == "__main__":
    main()
