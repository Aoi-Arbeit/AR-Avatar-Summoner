"""Procedural, tileable textures (numpy only).

Every albedo here is a *bright white-to-grey* image so that the runtime colour
multiply (spec 6-5) produces natural colours. Normal maps are OpenGL style
(+Y up) as glTF expects.
"""
from __future__ import annotations

import numpy as np
from PIL import Image

RNG = np.random.default_rng(20261204)


# ----------------------------------------------------------------- helpers
def _fft_noise(n: int, m: int, beta: float, rng=RNG) -> np.ndarray:
    """Tileable 1/f^beta noise in [0,1]."""
    fy = np.fft.fftfreq(n)[:, None]
    fx = np.fft.fftfreq(m)[None, :]
    f = np.sqrt(fx * fx + fy * fy)
    f[0, 0] = 1.0
    spec = (rng.normal(size=(n, m)) + 1j * rng.normal(size=(n, m))) / f ** beta
    spec[0, 0] = 0
    img = np.real(np.fft.ifft2(spec))
    img -= img.min()
    img /= img.max() + 1e-9
    return img


def _band_noise(n, m, lo, hi, rng=RNG):
    fy = np.fft.fftfreq(n)[:, None] * n
    fx = np.fft.fftfreq(m)[None, :] * m
    f = np.sqrt(fx * fx + fy * fy)
    mask = ((f >= lo) & (f <= hi)).astype(float)
    spec = (rng.normal(size=(n, m)) + 1j * rng.normal(size=(n, m))) * mask
    img = np.real(np.fft.ifft2(spec))
    img = (img - img.min()) / (img.max() - img.min() + 1e-9)
    return img


def height_to_normal(h: np.ndarray, strength: float) -> np.ndarray:
    """Tileable height (0..1) -> RGB normal map uint8 (OpenGL convention)."""
    dx = (np.roll(h, -1, axis=1) - np.roll(h, 1, axis=1)) * 0.5 * strength
    dy = (np.roll(h, -1, axis=0) - np.roll(h, 1, axis=0)) * 0.5 * strength
    # image row 0 is the top (v=1), so +v direction is -row
    nx, ny, nz = -dx, dy, np.ones_like(h)
    ln = np.sqrt(nx * nx + ny * ny + nz * nz)
    n = np.stack([nx / ln, ny / ln, nz / ln], axis=-1)
    return ((n * 0.5 + 0.5) * 255).clip(0, 255).astype(np.uint8)


def save_gray_rgb(a: np.ndarray, path: str):
    a8 = (a.clip(0, 1) * 255).astype(np.uint8)
    Image.fromarray(np.stack([a8] * 3, -1)).save(path)


def save_rgb(a: np.ndarray, path: str):
    Image.fromarray((a.clip(0, 1) * 255).astype(np.uint8)).save(path)


# ----------------------------------------------------------------- fabrics
def fabric(kind: str, size: int = 512):
    """Returns (albedo float HxWx3 bright, height float HxW) tileable."""
    y, x = np.mgrid[0:size, 0:size] / size
    grain = _fft_noise(size, size, 1.2)
    fine = _band_noise(size, size, size / 6, size / 2)
    if kind == "denim":
        # 3/1 twill: diagonal ribs, ~48 per tile, plus slubby weft
        p = 48
        rib = 0.5 + 0.5 * np.sin(2 * np.pi * p * (x + y))
        weft = 0.5 + 0.5 * np.sin(2 * np.pi * p * 4 * y)
        slub = _band_noise(size, size, 2, 10)
        h = 0.65 * rib + 0.15 * weft + 0.2 * fine
        alb = 0.78 + 0.18 * rib + 0.10 * (slub - 0.5) - 0.08 * fine
        alb = np.stack([alb] * 3, -1)
        return alb, h
    if kind == "jersey":
        # knit loops: vertical columns of V shapes
        cols, rows = 64, 80
        u = (x * cols) % 1.0
        v = (y * rows) % 1.0
        loop = np.exp(-((u - 0.5 - 0.3 * (np.abs(v - 0.5) - 0.25)) ** 2) / 0.03)
        loop2 = np.exp(-((u - 0.5 + 0.3 * (np.abs(v - 0.5) - 0.25)) ** 2) / 0.03)
        h = 0.5 * (loop + loop2).clip(0, 1) + 0.3 * fine + 0.2 * grain
        alb = 0.86 + 0.08 * (loop + loop2).clip(0, 1) - 0.06 * grain
        return np.stack([alb] * 3, -1), h
    if kind == "cotton":
        p = 90
        warp = 0.5 + 0.5 * np.sin(2 * np.pi * p * x)
        weft = 0.5 + 0.5 * np.sin(2 * np.pi * p * y)
        checker = np.sign(np.sin(2 * np.pi * p * x) * np.sin(2 * np.pi * p * y)) * 0.5 + 0.5
        h = 0.4 * warp * checker + 0.4 * weft * (1 - checker) + 0.2 * fine
        alb = 0.93 + 0.04 * h - 0.03 * grain
        return np.stack([alb] * 3, -1), h
    if kind == "wool":
        p = 70
        twill = 0.5 + 0.5 * np.sin(2 * np.pi * p * (x - y))
        fuzz = _band_noise(size, size, size / 5, size / 2)
        h = 0.45 * twill + 0.35 * fuzz + 0.2 * grain
        alb = 0.82 + 0.12 * twill - 0.08 * grain + 0.04 * fuzz
        return np.stack([alb] * 3, -1), h
    if kind == "leather":
        cell = _band_noise(size, size, 18, 40)
        crease = np.abs(_band_noise(size, size, 6, 14) - 0.5) * 2
        h = 0.6 * cell + 0.4 * (1 - crease ** 0.3)
        alb = 0.86 + 0.08 * cell - 0.05 * grain
        return np.stack([alb] * 3, -1), h
    if kind == "rubber":
        h = 0.7 * fine + 0.3 * grain
        alb = 0.92 - 0.04 * grain
        return np.stack([alb] * 3, -1), h
    if kind == "velvet":
        h = 0.2 * fine + 0.1 * grain
        alb = 0.85 + 0.1 * grain
        return np.stack([alb] * 3, -1), h
    if kind == "knit_rib":
        cols = 40
        rib = 0.5 + 0.5 * np.sin(2 * np.pi * cols * x)
        h = 0.7 * rib + 0.3 * fine
        alb = 0.85 + 0.1 * rib - 0.05 * grain
        return np.stack([alb] * 3, -1), h
    raise ValueError(kind)


# ----------------------------------------------------------------- hair
def hair_atlas(w: int = 1024, h: int = 1024, rng=RNG):
    """RGBA hair atlas.

    Left 3/4 (u in [0,0.75]): card strip textures — 6 vertical lanes, each a clump of
    strands, alpha fades at tips/edges. Root at top (v=1), tip at bottom (v=0).
    Right 1/4 (u in [0.75,1]): dense opaque strands for the scalp cap.
    Colour is grey (bright) so hair_color multiplies cleanly.
    """
    img = np.zeros((h, w), np.float32)
    alpha = np.zeros((h, w), np.float32)
    lanes = 6
    lane_w = int(w * 0.75) // lanes
    yy = np.arange(h)[:, None] / h  # 0 at top (root) -> 1 bottom (tip)
    for li in range(lanes):
        x0 = li * lane_w
        xs = np.arange(lane_w)[None, :] / lane_w  # 0..1 across lane
        L = np.zeros((h, lane_w), np.float32)
        A = np.zeros((h, lane_w), np.float32)
        nstr = 230 + li * 25
        for _ in range(nstr):
            cx = rng.normal(0.5, 0.2)
            wav = rng.uniform(0.002, 0.012)
            ph = rng.uniform(0, 6.28)
            freq = rng.uniform(2, 6)
            # clumping: strands converge towards lane centre at the tip
            conv = rng.uniform(0.2, 0.7)
            end = rng.uniform(0.62, 1.0)  # strand length fraction
            width = rng.uniform(0.005, 0.012)
            xc = cx + (0.5 - cx) * conv * yy + wav * np.sin(freq * 6.28 * yy + ph)
            d = np.abs(xs - xc)
            prof = np.exp(-(d / width) ** 2)
            fade = np.clip((end - yy) / 0.12, 0, 1)
            bright = rng.uniform(0.55, 1.0)
            A = np.maximum(A, prof * fade * rng.uniform(0.8, 1.0))
            L = np.maximum(L, prof * fade * bright)
        # edge fade so card silhouettes are not visible
        edge = np.clip(np.minimum(xs, 1 - xs) / 0.12, 0, 1)
        A *= edge
        img[:, x0:x0 + lane_w] = L
        alpha[:, x0:x0 + lane_w] = A
    # root darkening & tip lightening (subtle, keeps it neutral)
    shade = 0.78 + 0.22 * yy
    img = img * shade
    # scalp cap region: dense, opaque
    cx0 = int(w * 0.75)
    cw = w - cx0
    xs = np.arange(cw)[None, :] / cw
    cap = np.zeros((h, cw), np.float32)
    for _ in range(600):
        cxx = rng.uniform(0, 1)
        wid = rng.uniform(0.002, 0.006)
        d = np.minimum(np.abs(xs - cxx), 1 - np.abs(xs - cxx))
        cap = np.maximum(cap, np.exp(-(d / wid) ** 2) * rng.uniform(0.5, 1.0) * np.ones((h, 1)))
    img[:, cx0:] = 0.45 + 0.5 * cap
    alpha[:, cx0:] = 1.0
    # stronger strand contrast so individual hairs read under the colour multiply
    rgb = np.stack([0.18 + 0.82 * img ** 0.8] * 3, -1)
    rgba = np.concatenate([rgb, alpha[..., None]], -1)
    return rgba


def brow_texture(w=128, h=256, rng=RNG):
    """Dense short brow hairs, root at bottom."""
    xs = np.arange(w)[None, :] / w
    yy = 1 - np.arange(h)[:, None] / h
    A = np.zeros((h, w), np.float32)
    for i in range(13):
        cx = rng.uniform(0.1, 0.9)
        curve = rng.uniform(-0.08, 0.08)
        ln = rng.uniform(0.65, 1.0)
        xc = cx + curve * yy ** 1.5
        wid = 0.028 * (1 - yy / ln).clip(0, 1) + 0.006
        A = np.maximum(A, np.exp(-((xs - xc) / wid) ** 2) * (yy < ln) * rng.uniform(0.75, 1.0))
    rgb = np.full((h, w, 3), 0.9, np.float32)
    return np.concatenate([rgb, A[..., None]], -1)


def strand_texture(w=256, h=512, n=40, dark=True, rng=RNG):
    """Small alpha texture for eyelashes / eyebrows: n tapered strands, root at bottom."""
    xs = np.arange(w)[None, :] / w
    yy = 1 - np.arange(h)[:, None] / h  # 0 at bottom (root) .. 1 top (tip)
    A = np.zeros((h, w), np.float32)
    for i in range(n):
        cx = (i + rng.uniform(0.2, 0.8)) / n
        curve = rng.uniform(-0.03, 0.03)
        ln = rng.uniform(0.6, 1.0)
        xc = cx + curve * yy ** 2
        wid = 0.012 * (1 - yy / ln).clip(0, 1) + 0.002
        prof = np.exp(-((xs - xc) / wid) ** 2) * (yy < ln)
        A = np.maximum(A, prof)
    rgb = np.full((h, w, 3), 0.85 if not dark else 0.95, np.float32)
    return np.concatenate([rgb, A[..., None]], -1)


# ----------------------------------------------------------------- eyes
def iris_texture(size=512, rng=RNG):
    """Planar iris map (centre = pupil). Bright grey so eye_color multiplies."""
    y, x = (np.mgrid[0:size, 0:size] + 0.5) / size * 2 - 1
    r = np.sqrt(x * x + y * y)
    th = np.arctan2(y, x)
    fibers = np.zeros_like(r)
    for k in (60, 97, 151):
        fibers += np.sin(th * k + rng.uniform(0, 6) + 6 * r) * 0.5 + 0.5
    fibers /= 3
    crypt = _band_noise(size, size, 8, 30)
    pupil_r, iris_r = 0.30, 0.98
    base = 0.55 + 0.35 * fibers * (0.6 + 0.4 * crypt)
    collarette = np.exp(-((r - 0.47) / 0.05) ** 2) * 0.25   # lighter ring near pupil
    limbal = np.clip((r - 0.80) / 0.18, 0, 1) ** 1.5         # dark limbal ring
    v = base + collarette - 0.55 * limbal
    v = np.where(r < pupil_r, 0.02, v)
    edge = np.clip((r - pupil_r) / 0.02, 0, 1)
    v = v * edge + 0.02 * (1 - edge)
    v = np.where(r > iris_r, 0.35, v)
    return np.stack([v.clip(0, 1)] * 3, -1)


def sclera_texture(size=512, rng=RNG):
    """Equirect-ish sclera: white with faint veins, warmer towards the back."""
    y, x = np.mgrid[0:size, 0:size] / size
    base = np.stack([np.full_like(x, 0.93), np.full_like(x, 0.90), np.full_like(x, 0.88)], -1)
    veins = np.zeros_like(x)
    for _ in range(22):
        x0 = rng.uniform(0, 1)
        ph = rng.uniform(0, 6)
        amp = rng.uniform(0.005, 0.03)
        xc = x0 + amp * np.sin(y * rng.uniform(10, 30) + ph)
        d = np.abs(((x - xc + 0.5) % 1.0) - 0.5)
        veins = np.maximum(veins, np.exp(-(d / 0.0018) ** 2) * (y ** 2))
    # y=1 => back of eye (more veins/pink), y=0 => near iris
    red = np.stack([np.zeros_like(x), veins * 0.16 + y * 0.05, veins * 0.16 + y * 0.06], -1)
    return (base - red).clip(0, 1)
