"""Re-write the motion clips of an existing base_rig.glb from clips.py — no Blender needed.

    python3 patch_clips.py <base_rig.glb> [--chibi] [--check]

The rig file holds only the armature + clips (no meshes), so the clips can be rebuilt from the glTF rest
pose alone. Same maths as bl.keyframe_pose(): a rotation R given in armature space turns the bone in its
rest frame, i.e. the bone's local glTF rotation is  L = Gp⁻¹ · R · G  (G / Gp: rest world rotation of the
bone / its parent). Keys are interpolated like Blender's auto-clamped Bézier F-curves and sampled at
every frame, like the exporter's forced sampling.

--chibi:     the chibi rig: chibi wave, hips offsets scaled to its legs (chibi.LEG, as build_chibi.py does).
--check:     compare with the clips already in the file instead of writing (validates this tool).
"""
from __future__ import annotations

import argparse
import json
import os
import struct
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import chibi as chibi_mod  # noqa: E402
import clips  # noqa: E402

# Blender (Z up, faces -Y) → glTF (Y up, faces +Z)
C = np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]], dtype=float)


# ------------------------------------------------------------------ quaternions (x, y, z, w)
def qmul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return np.array([aw * bx + ax * bw + ay * bz - az * by,
                     aw * by - ax * bz + ay * bw + az * bx,
                     aw * bz + ax * by - ay * bx + az * bw,
                     aw * bw - ax * bx - ay * by - az * bz])


def qinv(q):
    return np.array([-q[0], -q[1], -q[2], q[3]]) / np.dot(q, q)


def qrot(q, v):
    return qmul(qmul(q, np.array([*v, 0.0])), qinv(q))[:3]


def qaxis(axis, deg):
    a = np.asarray(axis, float)
    a = a / np.linalg.norm(a)
    h = np.radians(deg) / 2
    return np.array([*(a * np.sin(h)), np.cos(h)])


# ------------------------------------------------------------------ glb io
def read_glb(path):
    d = open(path, "rb").read()
    n = struct.unpack("<I", d[12:16])[0]
    j = json.loads(d[20:20 + n])
    rest = d[20 + n:]
    binary = rest[8:8 + struct.unpack("<I", rest[:4])[0]] if rest else b""
    return j, binary


def accessor(j, binary, i):
    a = j["accessors"][i]
    bv = j["bufferViews"][a["bufferView"]]
    k = {"SCALAR": 1, "VEC3": 3, "VEC4": 4}[a["type"]]
    off = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
    return np.frombuffer(binary, dtype="<f4", count=a["count"] * k, offset=off).reshape(a["count"], k)


def write_glb(path, j, binary):
    js = json.dumps(j, separators=(",", ":")).encode()
    js += b" " * (-len(js) % 4)
    binary += b"\0" * (-len(binary) % 4)
    total = 12 + 8 + len(js) + 8 + len(binary)
    with open(path, "wb") as fh:
        fh.write(struct.pack("<III", 0x46546C67, 2, total))
        fh.write(struct.pack("<II", len(js), 0x4E4F534A) + js)
        fh.write(struct.pack("<II", len(binary), 0x004E4942) + binary)


# ------------------------------------------------------------------ Blender-like F-curve sampling
def bezier_sample(frames, values, out_frames):
    """Auto-clamped Bézier through (frames, values) per column, sampled at out_frames (Blender F-curves)."""
    frames = np.asarray(frames, float)
    values = np.asarray(values, float)
    n = len(frames)
    slope = np.zeros_like(values)
    for i in range(n):
        if i == 0 or i == n - 1:
            continue  # end keys: flat handles
        prev, nxt = values[i - 1], values[i + 1]
        s = (nxt - prev) / (frames[i + 1] - frames[i - 1])
        extremum = (values[i] - prev) * (nxt - values[i]) <= 0  # clamped: no overshoot at peaks
        slope[i] = np.where(extremum, 0.0, s)
    out = np.empty((len(out_frames), values.shape[1]))
    for k, f in enumerate(out_frames):
        i = int(np.clip(np.searchsorted(frames, f, side="right") - 1, 0, n - 2))
        h = frames[i + 1] - frames[i]
        t = float(np.clip((f - frames[i]) / h, 0, 1))
        h00, h10, h01, h11 = 2 * t**3 - 3 * t**2 + 1, t**3 - 2 * t**2 + t, -2 * t**3 + 3 * t**2, t**3 - t**2
        out[k] = h00 * values[i] + h10 * h * slope[i] + h01 * values[i + 1] + h11 * h * slope[i + 1]
    return out


# ------------------------------------------------------------------ main
def build(j, chibi):
    leg_scale = chibi_mod.LEG if chibi else 1.0
    nodes = j["nodes"]
    parent = {c: i for i, nd in enumerate(nodes) for c in nd.get("children", [])}
    index = {nd.get("name"): i for i, nd in enumerate(nodes)}
    rest_q = {i: np.array(nd.get("rotation", [0, 0, 0, 1]), float) for i, nd in enumerate(nodes)}
    world = {}

    def G(i):
        if i not in world:
            world[i] = qmul(G(parent[i]), rest_q[i]) if i in parent else rest_q[i]
        return world[i]

    bones = [i for i, nd in enumerate(nodes) if nd.get("name", "").startswith("mixamorig:")]
    pos = {}

    def wpos(i):  # rest world position
        if i not in pos:
            t = np.array(nodes[i].get("translation", [0, 0, 0]), float)
            pos[i] = (wpos(parent[i]) + qrot(G(parent[i]), t)) if i in parent else t
        return pos[i]

    def twist_axis(b):
        """the bone's rest direction (head → tail ≈ the head of its main child), in Blender armature space"""
        kids = [c for c in nodes[b].get("children", []) if nodes[c].get("name", "").startswith("mixamorig:")]
        kid = next((c for c in kids if "Middle1" in nodes[c]["name"]), kids[0])
        return C.T @ (wpos(kid) - wpos(b))

    hips = index["mixamorig:Hips"]
    out = {}
    for name, keys in clips.clip_keys(chibi).items():
        frames = [f + 1 for f, _, _ in keys]  # build_actions keys at frame f + 1
        sample_frames = np.arange(frames[0], frames[-1] + 1)
        rot = {}
        for b in bones:
            bname = nodes[b]["name"]
            Q = []
            for _, pose, _ in keys:
                R = np.array([0, 0, 0, 1.0])
                for axis, deg in pose.get(bname, []):
                    a = twist_axis(b) if axis == "twist" else np.asarray(axis, float)
                    R = qmul(qaxis(C @ a, deg), R)
                q = qmul(qmul(qinv(G(b)), R), G(b))  # rotation in the bone's own rest frame
                if Q and np.dot(q, Q[-1]) < 0:
                    q = -q  # F-curves interpolate components: keep neighbours on the same hemisphere
                Q.append(q)
            S = bezier_sample(frames, Q, sample_frames)
            S /= np.linalg.norm(S, axis=1, keepdims=True)
            rot[b] = np.array([qmul(rest_q[b], s) for s in S])
        locs = [C @ np.asarray(h if h is not None else (0, 0, 0), float) * leg_scale for _, _, h in keys]
        T = np.array(nodes[hips].get("translation", [0, 0, 0]), float) + bezier_sample(frames, locs, sample_frames)
        out[name] = (sample_frames / clips.FPS, rot, T)
    return out, hips


def compare(j, binary, built):
    nodes = j["nodes"]
    for a in j["animations"]:
        times, rot, _ = built[a["name"]]
        worst = (0.0, "")
        for c in a["channels"]:
            if c["target"]["path"] != "rotation" or c["target"]["node"] not in rot:
                continue
            s = a["samplers"][c["sampler"]]
            ti, v = accessor(j, binary, s["input"])[:, 0], accessor(j, binary, s["output"])
            mine = rot[c["target"]["node"]]
            for k, t in enumerate(times):
                ref = v[min(np.searchsorted(ti, t - 1e-4), len(v) - 1)] if len(v) > 1 else v[0]
                ang = np.degrees(2 * np.arccos(min(1.0, abs(float(np.dot(ref, mine[k]))))))
                if ang > worst[0]:
                    worst = (ang, f'{nodes[c["target"]["node"]]["name"]} t={t:.2f}')
        print(f'{a["name"]:5s} max difference {worst[0]:.2f}° ({worst[1]})')


def replace_clips(j, built, hips):
    """The rig file holds nothing but clips: rebuild accessors / views / buffer from scratch."""
    blob = bytearray()
    j["accessors"], j["bufferViews"], j["animations"] = [], [], []

    def add(arr, typ):
        arr = np.ascontiguousarray(arr, dtype="<f4")
        j["bufferViews"].append({"buffer": 0, "byteOffset": len(blob), "byteLength": arr.nbytes})
        acc = {"bufferView": len(j["bufferViews"]) - 1, "componentType": 5126, "count": len(arr), "type": typ}
        if typ == "SCALAR":
            acc.update(min=[float(arr.min())], max=[float(arr.max())])
        j["accessors"].append(acc)
        blob.extend(arr.tobytes())
        return len(j["accessors"]) - 1

    for name, (times, rot, T) in built.items():
        ti = add(times, "SCALAR")
        t0 = None
        samplers, channels = [], []
        for b, q in rot.items():
            if np.allclose(q, q[0], atol=1e-6):  # bone held still the whole clip: one key (as the exporter does)
                t0 = add(times[:1], "SCALAR") if t0 is None else t0
                samplers.append({"input": t0, "output": add(q[:1], "VEC4"), "interpolation": "STEP"})
            else:
                samplers.append({"input": ti, "output": add(q, "VEC4"), "interpolation": "LINEAR"})
            channels.append({"sampler": len(samplers) - 1, "target": {"node": b, "path": "rotation"}})
        samplers.append({"input": ti, "output": add(T, "VEC3"), "interpolation": "LINEAR"})
        channels.append({"sampler": len(samplers) - 1, "target": {"node": hips, "path": "translation"}})
        j["animations"].append({"name": name, "samplers": samplers, "channels": channels})
    j["buffers"] = [{"byteLength": len(blob)}]
    return bytes(blob)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("glb")
    ap.add_argument("--chibi", action="store_true")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    j, binary = read_glb(args.glb)
    built, hips = build(j, args.chibi)
    if args.check:
        compare(j, binary, built)
        return
    write_glb(args.glb, j, replace_clips(j, built, hips))
    print(f"{args.glb}: clips {', '.join(built)} re-written")


if __name__ == "__main__":
    main()
