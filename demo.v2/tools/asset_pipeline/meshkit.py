"""Small procedural mesh kit shared by the accessory / outfit-detail builders of both pipelines.

Builder collects quads / tris with per-vertex normals, a material per face and bone weights, then makes a
Blender mesh (bl.make_mesh). Coordinates: Blender metres, Z up, the character faces -Y (left = +X).
"""
from __future__ import annotations

import math

import numpy as np

import bl


def _norm(v):
    v = np.asarray(v, float)
    return v / (np.linalg.norm(v) + 1e-12)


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
