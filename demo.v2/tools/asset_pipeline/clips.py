"""Motion clips (idle / wave / jump / walk) shared by every art style — pure Python, no Blender needed.

clip_keys() returns, per clip, its keys as (frame, rotations, hips_loc):
  rotations: bone -> [(axis, degrees), ...], axes in Blender armature space (X = the character's left,
             Y = backwards (the character faces -Y), Z = up), applied in order on top of the rest pose;
             axis "twist" = the bone's own rest direction (forearm / wrist turn)
  hips_loc:  armature-space offset of the hips (metres, real-scale body; build_chibi scales it to the legs)

Consumers: build_assets.build_actions() (Blender, both pipelines; chibi=True from build_chibi.py) and patch_clips.py (re-writes the clips
of an existing base_rig.glb without Blender).
"""
from __future__ import annotations

import math

FPS = 30
Y = (0, 1, 0)
X = (1, 0, 0)
Z = (0, 0, 1)


def _arms_down(extra_l=0.0, extra_r=0.0):
    return {"mixamorig:LeftArm": [(Y, 33 + extra_l)], "mixamorig:RightArm": [(Y, -33 - extra_r)],
            "mixamorig:LeftForeArm": [(Z, -8)], "mixamorig:RightForeArm": [(Z, 8)]}


def _merge(*ds):
    out = {}
    for d in ds:
        for k, v in d.items():
            out.setdefault(k, []).extend(v)
    return out


def idle():
    keys = []
    for f in range(0, 121, 10):
        t = f / 120 * 2 * math.pi
        breath = math.sin(t * 2)
        sway = math.sin(t)
        pose = _merge(_arms_down(2 * breath * 0.5, 2 * breath * 0.5), {
            "mixamorig:Spine1": [(X, 1.2 * breath)],
            "mixamorig:Spine2": [(X, 0.8 * breath)],
            "mixamorig:Neck": [(X, -0.8 * breath)],
            "mixamorig:Head": [(Z, 3.0 * math.sin(t + 0.6)), (X, 1.5 * math.sin(t * 2 + 1))],
            "mixamorig:Hips": [(Y, 1.2 * sway)],
            "mixamorig:Spine": [(Y, -1.0 * sway)],
            "mixamorig:LeftUpLeg": [(Y, -1.2 * sway)], "mixamorig:RightUpLeg": [(Y, -1.2 * sway)],
            "mixamorig:LeftHandIndex1": [(Y, 8)], "mixamorig:LeftHandMiddle1": [(Y, 12)], "mixamorig:LeftHandRing1": [(Y, 16)], "mixamorig:LeftHandPinky1": [(Y, 20)],
            "mixamorig:RightHandIndex1": [(Y, -8)], "mixamorig:RightHandMiddle1": [(Y, -12)], "mixamorig:RightHandRing1": [(Y, -16)], "mixamorig:RightHandPinky1": [(Y, -20)],
        })
        keys.append((f, pose, (0.006 * sway, 0, -0.002 * abs(sway))))
    return keys


# palm towards the viewer, fingers up: (forearm + wrist twist, wrist bend about X, about Z) in degrees.
# Solved numerically on each rig (palm normal ≈ +Z of the avatar, fingers ≈ up, wrist bend ≤ 45°;
# chibi including the runtime arm / elbow offsets of chibiPose.ts).
PALM = {"real": (65, 10, -45), "chibi": (40, 0, -45)}


def wave(chibi=False):
    """Right hand raised beside the face, forearm up, swaying side to side.

    The right arm points to -X: +Y raises it (the arms_down -33° lowers it), +Z swings it to the front.
    From the rest A-pose (~47° below horizontal):
      semi-real: upper arm ~15° above horizontal, forearm nearly upright → hand beside the head
      chibi:     the arms are far shorter than the head is wide, so the upper arm stays about horizontal
                 and the forearm leans out (~50°) to keep the hand clear of the cheek; the runtime
                 chibi pose (chibiPose.ts) adds ~13° of arm raise on top
    """
    arm_up, arm_fwd, fore_up = (40, 30, 44) if chibi else (62, 15, 70)  # degrees from the rest pose
    # the palm turned towards the viewer: the twist is shared by forearm and wrist so neither turns too far
    palm, wrist_x, wrist_z = PALM["chibi" if chibi else "real"]
    keys = []
    for f in [0, 10, 20, 30, 40, 50, 60, 70, 78]:
        if f in (0, 78):
            up = 0.0
        elif f == 10:
            up = 0.85
        else:
            up = 1.0
        osc = 0 if f in (0, 10, 78) else (1 if (f // 10) % 2 == 0 else -1)
        left = _arms_down()
        pose = {
            "mixamorig:LeftArm": left["mixamorig:LeftArm"],
            "mixamorig:LeftForeArm": left["mixamorig:LeftForeArm"],
            "mixamorig:RightArm": [(Y, -33 + (33 + arm_up) * up), (Z, arm_fwd * up)],
            "mixamorig:RightForeArm": [("twist", 0.6 * palm * up), (Z, 8 * (1 - up)), (Y, (fore_up + 18 * osc) * up)],
            "mixamorig:RightHand": [("twist", 0.4 * palm * up), (Y, 8 * osc * up), (X, wrist_x * up), (Z, wrist_z * up)],
            "mixamorig:Head": [(Y, 5 * up)],      # head tilts a little away from the hand
            "mixamorig:Spine1": [(Y, 3 * up)],
        }
        keys.append((f, pose, None))
    return keys


def jump():
    keys = []
    seq = [  # frame, crouch(0..1), air(0..1), arms
        (0, 0.0, 0.0, 0.0), (10, 1.0, 0.0, -1.0), (16, 0.2, 0.6, 1.0), (22, 0.0, 1.0, 1.0),
        (30, 0.1, 0.4, 0.6), (34, 0.8, 0.0, -0.3), (44, 0.2, 0.0, 0.0), (54, 0.0, 0.0, 0.0)]
    for f, cr, air, ar in seq:
        pose = _merge(_arms_down(), {
            "mixamorig:LeftUpLeg": [(X, -45 * cr)], "mixamorig:RightUpLeg": [(X, -45 * cr)],
            "mixamorig:LeftLeg": [(X, 85 * cr)], "mixamorig:RightLeg": [(X, 85 * cr)],
            "mixamorig:LeftFoot": [(X, -40 * cr)], "mixamorig:RightFoot": [(X, -40 * cr)],
            "mixamorig:Spine": [(X, 14 * cr)], "mixamorig:Spine1": [(X, 6 * cr)],
            "mixamorig:Head": [(X, -12 * cr)],
            "mixamorig:LeftArm": [(X, 35 * ar), (Y, -40 * max(ar, 0))],
            "mixamorig:RightArm": [(X, 35 * ar), (Y, 40 * max(ar, 0))],
        })
        keys.append((f, pose, (0, 0.02 * cr, -0.13 * cr + 0.22 * air)))
    return keys


def walk():
    keys = []
    L = 32
    for f in range(0, L + 1, 4):
        ph = f / L * 2 * math.pi
        s = math.sin(ph)
        kl = max(0, math.sin(ph + math.pi / 2))
        kr = max(0, math.sin(ph - math.pi / 2))
        pose = _merge(_arms_down(), {
            "mixamorig:LeftUpLeg": [(X, -24 * s)], "mixamorig:RightUpLeg": [(X, 24 * s)],
            "mixamorig:LeftLeg": [(X, 10 + 40 * kl)], "mixamorig:RightLeg": [(X, 10 + 40 * kr)],
            "mixamorig:LeftFoot": [(X, -6 * s)], "mixamorig:RightFoot": [(X, 6 * s)],
            "mixamorig:LeftArm": [(X, 16 * s)], "mixamorig:RightArm": [(X, -16 * s)],
            "mixamorig:Spine1": [(Z, 4 * s)], "mixamorig:Hips": [(Z, -5 * s)],
            "mixamorig:Neck": [(Z, 1 * s)],  # cancels the rest of the hips / chest twist: the head faces forwards
        })
        # body highest when the legs pass each other (ph = 0, π), lowest at full stride
        keys.append((f, pose, (0, 0, -0.006 * (1 - math.cos(2 * ph)))))
    return keys


def clip_keys(chibi=False):
    """name -> [(frame, rotations, hips_loc | None)], in export order (idle stays the rig's default)."""
    return {"idle": idle(), "wave": wave(chibi), "jump": jump(), "walk": walk()}
