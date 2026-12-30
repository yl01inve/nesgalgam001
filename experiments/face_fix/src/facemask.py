#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""facemask.py -- skin/face detection for a 256x240 RGB image (pure numpy).

Detects anime skin pixels with a YCbCr+RGB heuristic, keeps the large
connected skin blobs (face + neck), expands the bounding box to a filled
ellipse so eyes / brows / mouth (not skin coloured) fall inside the mask,
then dilates a few px.  The float 0..1 mask is used to suppress dither.
"""
import numpy as np
from collections import deque

W, H = 256, 240


def _skin(rgb):
    r = rgb[..., 0].astype(np.float64)
    g = rgb[..., 1].astype(np.float64)
    b = rgb[..., 2].astype(np.float64)
    mx = np.max(rgb, -1).astype(np.float64)
    mn = np.min(rgb, -1).astype(np.float64)
    cb = 128.0 - 0.168736 * r - 0.331264 * g + 0.5 * b
    cr = 128.0 + 0.5 * r - 0.418688 * g - 0.081312 * b
    return ((r > 95) & (g > 40) & (b > 20) & (r > g) & (r > b)
            & ((mx - mn) > 12) & (np.abs(r - g) > 12)
            & (cr >= 133) & (cr <= 180) & (cb >= 77) & (cb <= 132))


def _dilate(m, it):
    for _ in range(it):
        p = np.pad(m, 1, constant_values=False)
        m = (p[:-2, 1:-1] | p[2:, 1:-1] | p[1:-1, :-2] | p[1:-1, 2:]
             | p[1:-1, 1:-1] | p[:-2, :-2] | p[:-2, 2:] | p[2:, :-2] | p[2:, 2:])
    return m


def _erode(m, it):
    for _ in range(it):
        p = np.pad(m, 1, constant_values=True)
        m = (p[:-2, 1:-1] & p[2:, 1:-1] & p[1:-1, :-2] & p[1:-1, 2:]
             & p[1:-1, 1:-1] & p[:-2, :-2] & p[:-2, 2:] & p[2:, :-2] & p[2:, 2:])
    return m


def _components(mask):
    """Simple 4/8-connected components; returns labels array, count."""
    lab = np.zeros(mask.shape, np.int32)
    cur = 0
    idx = np.argwhere(mask)
    seen = ~mask.copy()
    for sy, sx in idx:
        if seen[sy, sx]:
            continue
        cur += 1
        q = deque([(sy, sx)])
        seen[sy, sx] = True
        while q:
            y, x = q.popleft()
            lab[y, x] = cur
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    ny, nx = y + dy, x + dx
                    if 0 <= ny < H and 0 <= nx < W and not seen[ny, nx] and mask[ny, nx]:
                        seen[ny, nx] = True
                        q.append((ny, nx))
    return lab, cur


def face_mask(rgb, dilate=3, min_blob=60):
    """Return (mask float32 HxW in 0..1, bbox (x0,y0,x1,y1) or None)."""
    sk = _skin(rgb)
    if sk.sum() < min_blob:
        return np.zeros((H, W), np.float32), None
    sk = _dilate(_erode(sk, 1), 1)          # despeckle
    lab, n = _components(sk)
    if n == 0:
        return np.zeros((H, W), np.float32), None
    sizes = np.array([(lab == i).sum() for i in range(1, n + 1)])
    keep = np.where(sizes >= 0.30 * sizes.max())[0] + 1
    blob = np.isin(lab, keep)
    ys, xs = np.where(blob)
    y0, y1, x0, x1 = ys.min(), ys.max(), xs.min(), xs.max()
    hy = int(0.10 * (y1 - y0)) + 4
    hx = int(0.06 * (x1 - x0)) + 3
    y0 = max(0, y0 - hy); x0 = max(0, x0 - hx)
    y1 = min(H - 1, y1 + hy); x1 = min(W - 1, x1 + hx)
    yy, xx = np.mgrid[0:H, 0:W]
    ax = max(1.0, (x1 - x0) / 2.0); ay = max(1.0, (y1 - y0) / 2.0)
    cx = (x0 + x1) / 2.0; cy = (y0 + y1) / 2.0
    ell = (((xx - cx) / ax) ** 2 + ((yy - cy) / ay) ** 2) <= 1.0
    m = (blob | ell)
    if dilate:
        m = _dilate(m, dilate)
    return m.astype(np.float32), (int(x0), int(y0), int(x1), int(y1))
