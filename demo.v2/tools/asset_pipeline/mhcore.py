"""MakeHuman (HM08) basemesh loader / morph / rig helpers.

All data comes from the CC0 MakeHuman / MPFB2 assets (see README).
Coordinates returned by this module are Blender space in meters:
  X = right(-)/left(+) of character, Y = -forward (character faces -Y), Z = up.
"""
from __future__ import annotations

import gzip
import json
import os
from dataclasses import dataclass, field

import numpy as np

DATA = os.environ.get("MPFB_DATA", os.path.join(os.path.dirname(os.path.abspath(__file__)), "_data", "mpfb"))


def mh_to_blender(v: np.ndarray) -> np.ndarray:
    """MakeHuman OBJ space (decimeter, Y-up, +Z forward) -> Blender meters (Z-up, -Y forward)."""
    out = np.empty_like(v)
    out[..., 0] = v[..., 0] * 0.1
    out[..., 1] = -v[..., 2] * 0.1
    out[..., 2] = v[..., 1] * 0.1
    return out


@dataclass
class BaseMesh:
    verts: np.ndarray                      # (N,3) blender meters
    uvs: np.ndarray                        # (M,2)
    faces: list                            # list of (vert_idx tuple, uv_idx tuple, group)
    groups: dict = field(default_factory=dict)  # name -> np.array of vertex indices

    def faces_of(self, group: str):
        return [f for f in self.faces if f[2] == group]


def load_basemesh() -> BaseMesh:
    path = os.path.join(DATA, "3dobjs", "base.obj")
    verts, uvs, faces = [], [], []
    group = None
    with open(path) as fh:
        for line in fh:
            if line.startswith("v "):
                verts.append([float(x) for x in line.split()[1:4]])
            elif line.startswith("vt "):
                uvs.append([float(x) for x in line.split()[1:3]])
            elif line.startswith("g "):
                group = line.split()[1].strip()
            elif line.startswith("f "):
                vi, ti = [], []
                for tok in line.split()[1:]:
                    p = tok.split("/")
                    vi.append(int(p[0]) - 1)
                    ti.append(int(p[1]) - 1 if len(p) > 1 and p[1] else -1)
                faces.append((tuple(vi), tuple(ti), group))
    vg = json.load(open(os.path.join(DATA, "mesh_metadata", "basemesh_vertex_groups.json")))
    groups = {}
    for k, ranges in vg.items():
        idx = []
        for a, b in ranges:
            idx.extend(range(a, b + 1))
        groups[k] = np.array(idx, dtype=np.int64)
    return BaseMesh(np.array(verts, dtype=np.float64), np.array(uvs), faces, groups)


_target_cache: dict = {}


def load_target(rel: str) -> tuple[np.ndarray, np.ndarray]:
    """Returns (indices, deltas[MH space])."""
    if rel in _target_cache:
        return _target_cache[rel]
    path = os.path.join(DATA, "targets", rel)
    if not path.endswith(".gz"):
        path += ".target.gz"
    idx, d = [], []
    with gzip.open(path, "rt") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            p = line.split()
            idx.append(int(p[0]))
            d.append([float(p[1]), float(p[2]), float(p[3])])
    res = (np.array(idx, dtype=np.int64), np.array(d, dtype=np.float64).reshape(-1, 3))
    _target_cache[rel] = res
    return res


def apply_targets(mh_verts: np.ndarray, targets: dict, vertex_weight: np.ndarray | None = None) -> np.ndarray:
    """targets: {relpath: weight}. vertex_weight: optional per-vertex mask (N,) multiplying all deltas."""
    v = mh_verts.copy()
    for rel, w in targets.items():
        if abs(w) < 1e-6:
            continue
        idx, d = load_target(rel)
        if vertex_weight is not None:
            v[idx] += d * w * vertex_weight[idx, None]
        else:
            v[idx] += d * w
    return v


def load_raw_mh_verts() -> np.ndarray:
    path = os.path.join(DATA, "3dobjs", "base.obj")
    out = []
    with open(path) as fh:
        for line in fh:
            if line.startswith("v "):
                out.append([float(x) for x in line.split()[1:4]])
    return np.array(out, dtype=np.float64)


# --------------------------------------------------------------------------- rig
def load_rig():
    return json.load(open(os.path.join(DATA, "rigs", "standard", "rig.mixamo.json")))


def load_weights():
    return json.load(open(os.path.join(DATA, "rigs", "standard", "weights.mixamo.json")))["weights"]


def joint_position(spec: dict, verts: np.ndarray, groups: dict) -> np.ndarray:
    st = spec["strategy"]
    if st == "CUBE":
        return verts[groups[spec["cube_name"]]].mean(axis=0)
    if st == "MEAN":
        return verts[np.array(spec["vertex_indices"])].mean(axis=0)
    if st == "VERTEX":
        return verts[spec["vertex_index"]]
    raise ValueError(st)


def compute_bones(verts: np.ndarray, groups: dict) -> dict:
    rig = load_rig()
    out = {}
    for name, b in rig["bones"].items():
        out[name] = dict(
            head=joint_position(b["head"], verts, groups),
            tail=joint_position(b["tail"], verts, groups),
            roll=b.get("roll", 0.0),
            parent=b.get("parent") or None,
            connect=b.get("use_connect", False),
        )
    return out
