#!/usr/bin/env python3
"""nesimg.py -- NES / MMC5 ExRAM-mode-1 image converter.

Converts a 256x240 RGB image into CHR tiles, a name table, per-tile palette
selection (MMC5 mode 1 extended attribute) and a 16-entry BG palette bank.

Pipeline (attribute-aware first, then quantise):
  1. global k-means++ (k=12) on a subsample -> snap to real 2C02 colours -> L
  2. split L into 4 groups of 3 -> palette0..3  (ui_palette forces palette3)
  3. adaptive Bayer dither (5x5 local-luminance std as amplitude mask)
  4. per 8x8 tile pick the palette minimising weighted squared error
  5. index image -> tile8 -> dedupe -> tiles / nt
  6. banks / overflow budget (max_banks * 256 unique tiles)

Public API:
    convert(img, *, backdrop=0x0F, ui_palette=True, dither=True,
            max_banks=4) -> dict

Return dict keys:
    tiles    list[bytes]  16-byte CHR pattern per unique tile
    nt       np.uint16[960] tile index per 8x8 position (row major).  Stored as
             uint16 because MMC5 mode 1 allows up to 1024 unique tiles, which
             cannot be represented by a single byte.
    pos_pal  bytes         960 palette index (0..3) per position
    palette  list[int]     16 NES colour numbers, palette0..3 (4 each)
    metrics  dict

CLI:
    /usr/bin/python3 tools/nesimg.py <input.png|dir> <outdir>
"""
from __future__ import annotations

import json
import math
import os
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from nespal import RGB, USABLE, BACKDROP, tile8, untile8  # noqa: E402

W, H = 256, 240
TW, TH = W // 8, H // 8          # 32 x 30
NTILES = TW * TH                 # 960

# standard 8x8 ordered Bayer matrix (0..63)
BAYER8 = np.array([
    [0, 48, 12, 60,  3, 51, 15, 63],
    [32, 16, 44, 28, 35, 19, 47, 31],
    [8, 56,  4, 52, 11, 59,  7, 55],
    [40, 24, 36, 20, 43, 27, 39, 23],
    [2, 50, 14, 62,  1, 49, 13, 61],
    [34, 18, 46, 30, 33, 17, 45, 29],
    [10, 58,  6, 54,  9, 57,  5, 53],
    [42, 26, 38, 22, 41, 25, 37, 21],
], dtype=np.float64)
BAYER_NORM = BAYER8 / 63.0 - 0.5      # -0.5 .. +0.5

LUMA = np.array([0.299, 0.587, 0.114])
CH_W = LUMA                            # channel weights for "weighted" error

# fallback NES colours used to pad short palette groups (greys, skin, primaries)
FALLBACK = [0x30, 0x10, 0x0C, 0x16, 0x1A, 0x12, 0x27, 0x2A,
            0x20, 0x18, 0x25, 0x01, 0x2C, 0x14]

# ui palette3: white / grey / light blue
UI3 = [0x30, 0x10, 0x0C]

USABLE_ARR = np.array(USABLE, dtype=np.int64)
USABLE_RGB = RGB[USABLE_ARR]


# --------------------------------------------------------------------------- #
# colour science
# --------------------------------------------------------------------------- #
def rgb_to_lab(rgb):
    """sRGB (0..255, any shape + last dim 3) -> CIELAB D65."""
    c = np.asarray(rgb, np.float64) / 255.0
    lin = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    m = np.array([[0.4124564, 0.3575761, 0.1804375],
                  [0.2126729, 0.7151522, 0.0721750],
                  [0.0193339, 0.1191920, 0.9503041]])
    xyz = lin @ m.T
    xyz = xyz / np.array([0.95047, 1.0, 1.08883])
    e, k = 216.0 / 24389.0, 24389.0 / 27.0
    f = np.where(xyz > e, np.cbrt(xyz), (k * xyz + 16.0) / 116.0)
    lab = np.empty_like(xyz)
    lab[..., 0] = 116.0 * f[..., 1] - 16.0
    lab[..., 1] = 500.0 * (f[..., 0] - f[..., 1])
    lab[..., 2] = 200.0 * (f[..., 1] - f[..., 2])
    return lab


def ciede2000(lab1, lab2):
    """Vectorised CIEDE2000 between two Lab arrays (broadcasting)."""
    L1, a1, b1 = lab1[..., 0], lab1[..., 1], lab1[..., 2]
    L2, a2, b2 = lab2[..., 0], lab2[..., 1], lab2[..., 2]
    C1 = np.hypot(a1, b1)
    C2 = np.hypot(a2, b2)
    Cbar = 0.5 * (C1 + C2)
    Cbar7 = Cbar ** 7
    G = 0.5 * (1.0 - np.sqrt(Cbar7 / (Cbar7 + 25.0 ** 7)))
    a1p = (1.0 + G) * a1
    a2p = (1.0 + G) * a2
    C1p = np.hypot(a1p, b1)
    C2p = np.hypot(a2p, b2)
    h1p = np.degrees(np.arctan2(b1, a1p)) % 360.0
    h2p = np.degrees(np.arctan2(b2, a2p)) % 360.0
    h1p = np.where(C1p == 0.0, 0.0, h1p)
    h2p = np.where(C2p == 0.0, 0.0, h2p)

    dLp = L2 - L1
    dCp = C2p - C1p
    dhp = h2p - h1p
    dhp = np.where(dhp > 180.0, dhp - 360.0, dhp)
    dhp = np.where(dhp < -180.0, dhp + 360.0, dhp)
    dhp = np.where((C1p * C2p) == 0.0, 0.0, dhp)
    dHp = 2.0 * np.sqrt(C1p * C2p) * np.sin(np.radians(dhp / 2.0))

    Lbar = 0.5 * (L1 + L2)
    Cbarp = 0.5 * (C1p + C2p)
    hsum = h1p + h2p
    habs = np.abs(h1p - h2p)
    hbarp = np.where(habs <= 180.0, 0.5 * hsum,
                     np.where(hsum < 360.0, 0.5 * (hsum + 360.0),
                              0.5 * (hsum - 360.0)))
    hbarp = np.where((C1p * C2p) == 0.0, hsum, hbarp)

    T = (1.0 - 0.17 * np.cos(np.radians(hbarp - 30.0))
         + 0.24 * np.cos(np.radians(2.0 * hbarp))
         + 0.32 * np.cos(np.radians(3.0 * hbarp + 6.0))
         - 0.20 * np.cos(np.radians(4.0 * hbarp - 63.0)))
    dtheta = 30.0 * np.exp(-(((hbarp - 275.0) / 25.0) ** 2))
    Cbarp7 = Cbarp ** 7
    Rc = 2.0 * np.sqrt(Cbarp7 / (Cbarp7 + 25.0 ** 7))
    dL50 = Lbar - 50.0
    Sl = 1.0 + 0.015 * dL50 ** 2 / np.sqrt(20.0 + dL50 ** 2)
    Sc = 1.0 + 0.045 * Cbarp
    Sh = 1.0 + 0.015 * Cbarp * T
    Rt = -np.sin(np.radians(2.0 * dtheta)) * Rc
    return np.sqrt((dLp / Sl) ** 2 + (dCp / Sc) ** 2 + (dHp / Sh) ** 2
                   + Rt * (dCp / Sc) * (dHp / Sh))


def _de_stats(src, rec):
    lab_s = rgb_to_lab(src)
    lab_r = rgb_to_lab(rec)
    de = ciede2000(lab_s, lab_r).ravel()
    return float(de.mean()), float(np.percentile(de, 95.0))


# --------------------------------------------------------------------------- #
# k-means
# --------------------------------------------------------------------------- #
def _kmeanspp_init(X, w, k, rng):
    n = len(X)
    idx = [int(rng.integers(n))]
    d2 = ((X - X[idx[0]]) ** 2).sum(1)
    for _ in range(1, k):
        p = d2 * w
        tot = p.sum()
        if tot <= 0:
            idx.append(int(rng.integers(n)))
        else:
            idx.append(int(rng.choice(n, p=p / tot)))
        d2 = np.minimum(d2, ((X - X[idx[-1]]) ** 2).sum(1))
    return X[idx].copy()


def _kmeans(X, k, w=None, rng=None, iters=30):
    """Weighted k-means. Returns (centers, labels, weight_per_cluster)."""
    X = np.asarray(X, np.float64)
    n = len(X)
    if w is None:
        w = np.ones(n, np.float64)
    w = np.asarray(w, np.float64)
    k = max(1, min(k, n))
    if k == 1:
        c = np.average(X, axis=0, weights=w)[None, :]
        return c, np.zeros(n, int), np.array([w.sum()])
    C = _kmeanspp_init(X, w, k, rng)
    labels = np.zeros(n, int)
    for _ in range(iters):
        d = ((X[:, None, :] - C[None, :, :]) ** 2).sum(-1)
        newlab = d.argmin(1)
        newC = C.copy()
        for j in range(k):
            m = newlab == j
            if not m.any():
                continue
            ww = w[m]
            newC[j] = (X[m] * ww[:, None]).sum(0) / ww.sum()
        shift = np.abs(newC - C).max()
        C, labels = newC, newlab
        if shift < 1e-5:
            break
    wc = np.array([w[labels == j].sum() for j in range(k)])
    return C, labels, wc


def _snap_to_usable(colors):
    """Snap float RGB colours to the nearest usable 2C02 colour number."""
    colors = np.asarray(colors, np.float64)
    d = ((colors[:, None, :] - USABLE_RGB[None, :, :]) ** 2).sum(-1)
    return USABLE_ARR[d.argmin(1)]


# --------------------------------------------------------------------------- #
# palette construction
# --------------------------------------------------------------------------- #
def _split_groups(L, w, ngroups, per=3):
    """Cluster colours L (with weights w) into ngroups, keep <=per per group."""
    L = list(L)
    w = np.asarray(w, np.float64)
    if len(L) == 0:
        return [[] for _ in range(ngroups)]
    k = max(1, min(ngroups, len(L)))
    rng = np.random.default_rng(0xC0FFEE)
    X = RGB[np.array(L, np.int64)]
    _, labels, _ = _kmeans(X, k, w, rng)
    groups = []
    for j in range(k):
        members = [i for i in range(len(L)) if labels[i] == j]
        members.sort(key=lambda i: -w[i])
        groups.append([L[i] for i in members[:per]])
    while len(groups) < ngroups:
        groups.append([])
    return groups


def _pad_group(g, backdrop):
    g = list(g)
    seen = set(g)
    for c in FALLBACK:
        if len(g) >= 3:
            break
        if c == backdrop or c in seen:
            continue
        g.append(int(c))
        seen.add(int(c))
    # absolute last resort (avoid duplicate backdrop)
    while len(g) < 3:
        for c in USABLE:
            if len(g) >= 3:
                break
            if c == backdrop or c in seen:
                continue
            g.append(int(c))
            seen.add(int(c))
    return [int(x) for x in g[:3]]


# vivid-blue candidates (nespal RGB order), used by _ensure_blue
_BLUE_CANDIDATES = [0x21, 0x11, 0x12, 0x01]


def _is_blue(c):
    r, g, b = (float(v) for v in RGB[int(c)])
    return (b > 120.0) and (b > r + 40.0) and (b > g + 20.0)


def _ensure_blue(palette, backdrop):
    """Guarantee at least one vivid blue so skies/water quantise correctly.

    The k-means global palette is dominated by skin/uniform tones and often has
    no saturated blue at all, which maps blue skies to brown.  When none of the
    16 slots is blue, replace a duplicated light colour (typically a second
    white) with a bright blue.
    """
    palette = [int(c) for c in palette]
    if any(_is_blue(c) for c in palette):
        return palette
    counts = {}
    for c in palette:
        counts[c] = counts.get(c, 0) + 1
    best = -1
    best_score = -1.0
    for i, c in enumerate(palette):
        if c == int(backdrop):
            continue
        if counts.get(c, 0) >= 2:
            score = float(RGB[c].sum())
            if score > best_score:
                best_score = score
                best = i
    if best < 0:
        for i in range(len(palette) - 1, -1, -1):
            if palette[i] != int(backdrop):
                best = i
                break
    if best >= 0:
        palette[best] = _BLUE_CANDIDATES[0]
    return palette


def _build_palettes(src, backdrop, ui_palette, rng):
    """Return (palette[16], L list, L weights)."""
    flat = src.reshape(-1, 3).astype(np.float64)
    n = len(flat)
    if n > 24000:
        sel = rng.choice(n, 24000, replace=False)
        samp = flat[sel]
    else:
        samp = flat

    centers, labels, wc = _kmeans(samp, 12, None, rng, iters=40)
    snapped = _snap_to_usable(centers)

    # merge duplicates, summing weights; exclude backdrop
    agg = {}
    for c, w in zip(snapped.tolist(), wc.tolist()):
        if c == backdrop:
            continue
        agg[c] = agg.get(c, 0.0) + float(w)
    items = sorted(agg.items(), key=lambda kv: -kv[1])[:12]
    L = [c for c, _ in items]
    Lw = np.array([w for _, w in items], np.float64)

    if ui_palette:
        groups = _split_groups(L, Lw, 3)
        pal_groups = groups + [list(UI3)]
    else:
        groups = _split_groups(L, Lw, 4)
        pal_groups = groups

    palette = []
    for g in pal_groups:
        palette.append(int(backdrop))
        palette.extend(_pad_group(g, backdrop))
    palette = palette[:16]
    while len(palette) < 16:
        palette.append(int(backdrop))
    palette = _ensure_blue(palette, backdrop)
    return palette, L, Lw


# --------------------------------------------------------------------------- #
# main conversion
# --------------------------------------------------------------------------- #
def _dedupe(tiles_bytes, budget):
    """Dedupe tile byte strings, capping unique count at budget."""
    table = {}
    tiles = []
    nt = np.zeros(NTILES, np.uint16)
    overflow = False
    arr_cache = None
    for i, b in enumerate(tiles_bytes):
        idx = table.get(b)
        if idx is None:
            if len(tiles) < budget:
                idx = len(tiles)
                table[b] = idx
                tiles.append(b)
            else:
                if arr_cache is None or arr_cache.shape[0] != len(tiles):
                    arr_cache = np.frombuffer(b"".join(tiles), np.uint8).reshape(-1, 16)
                cur = np.frombuffer(b, np.uint8)
                d = (arr_cache ^ cur[None, :]).sum(1)
                idx = int(d.argmin())
                overflow = True
        nt[i] = idx
    return tiles, nt, overflow


def global_palette(srcs, backdrop=0x0F, ui_palette=True, seed=20240607,
                   max_px=200000):
    """Compute ONE fixed palette shared by many images.

    Pooling pixels from every screen makes identical source colours map to the
    same NES colour index across images, so CHR tiles can be shared between
    screens (the whole point of a fixed global palette).
    """
    chunks = [np.asarray(s, np.uint8).reshape(-1, 3) for s in srcs]
    flat = np.concatenate(chunks, axis=0).astype(np.float64)
    rng = np.random.default_rng(seed)
    if len(flat) > max_px:
        sel = rng.choice(len(flat), max_px, replace=False)
        samp = flat[sel]
    else:
        samp = flat
    centers, labels, wc = _kmeans(samp, 12, None, rng, iters=40)
    snapped = _snap_to_usable(centers)
    agg = {}
    for c, w in zip(snapped.tolist(), wc.tolist()):
        if c == backdrop:
            continue
        agg[c] = agg.get(c, 0.0) + float(w)
    items = sorted(agg.items(), key=lambda kv: -kv[1])[:12]
    L = [c for c, _ in items]
    Lw = np.array([w for _, w in items], np.float64)
    if len(L) == 0:
        L = [int(c) for c in USABLE[:12]]
        Lw = np.ones(len(L))
    if ui_palette:
        groups = _split_groups(L, Lw, 3)
        pal_groups = groups + [list(UI3)]
    else:
        pal_groups = _split_groups(L, Lw, 4)
    palette = []
    for g in pal_groups:
        palette.append(int(backdrop))
        palette.extend(_pad_group(g, backdrop))
    palette = palette[:16]
    while len(palette) < 16:
        palette.append(int(backdrop))
    palette = _ensure_blue(palette, backdrop)
    return palette


def convert(img, *, backdrop=0x0F, ui_palette=True, dither=True, max_banks=4,
            palette=None, dither_k=18.0, dither_div=6.0, dither_t0=None, dither_t1=None,
            mask=None):
    """Convert a 256x240 RGB PIL image to MMC5 mode-1 tile data.

    palette: if given (list of 16 NES colour numbers) use this fixed palette
    instead of fitting a per-image one; required for cross-image tile sharing.

    mask: optional HxW array (bool / 0..1 float).  Where mask is truthy the
    dither amplitude is forced to 0 (region is not dithered).  Used to protect
    the face/skin region from dither noise while the background still dithers.
    """
    if not isinstance(img, Image.Image):
        raise TypeError("img must be a PIL.Image.Image")
    if img.mode != "RGB":
        raise ValueError("img must be RGB, got %r" % (img.mode,))
    if img.size != (W, H):
        raise ValueError("img must be %dx%d, got %r" % (W, H, img.size))
    if not (1 <= int(max_banks) <= 4):
        raise ValueError("max_banks must be 1..4")

    backdrop = int(backdrop)
    rng = np.random.default_rng(20240607)
    src = np.asarray(img, np.uint8).astype(np.float64)          # H,W,3

    # 1+2: global colours -> 4 palettes (fixed palette = shareable tiles)
    if palette is None:
        palette, _, _ = _build_palettes(src, backdrop, ui_palette, rng)
    else:
        palette = [int(c) for c in palette]
        while len(palette) < 16:
            palette.append(int(backdrop))
        palette = palette[:16]
    pal = RGB[np.array(palette, np.int64)].reshape(4, 4, 3)     # [grp][idx][rgb]

    # 3: adaptive Bayer dither (tunable, default preserves original behaviour)
    #    original: amp=clip(sd/6,0,1), off=BAYER_NORM*18*amp
    #    threshold variant: amp=clip((sd-t0)/(t1-t0),0,1)
    lum = src @ LUMA
    pad = np.pad(lum, 2, mode="edge")
    win = np.lib.stride_tricks.sliding_window_view(pad, (5, 5))
    mean = win.mean(axis=(-1, -2))
    var = (win ** 2).mean(axis=(-1, -2)) - mean ** 2
    var = np.clip(var, 0.0, None)
    sd = np.sqrt(var)
    if dither_t0 is not None and dither_t1 is not None and float(dither_t1) > float(dither_t0):
        amp = np.clip((sd - float(dither_t0)) / (float(dither_t1) - float(dither_t0)), 0.0, 1.0)
    else:
        amp = np.clip(sd / float(dither_div), 0.0, 1.0)
    if mask is not None:
        m = np.asarray(mask, np.float64)
        if m.shape != (H, W):
            raise ValueError("mask must be %dx%d, got %r" % (H, W, m.shape))
        amp = amp * (1.0 - np.clip(m, 0.0, 1.0))
    if dither:
        yy = (np.arange(H) % 8)[:, None]
        xx = (np.arange(W) % 8)[None, :]
        off = BAYER_NORM[yy, xx] * (float(dither_k) * amp)
    else:
        off = np.zeros((H, W))
    target = np.clip(src + off[..., None], 0.0, 255.0)

    # 4+5: per-tile palette choice and index image
    tt = (target.reshape(TH, 8, TW, 8, 3)
          .transpose(0, 2, 1, 3, 4)
          .reshape(NTILES, 64, 3))                              # [tile][px][rgb]
    diff2 = (tt[:, :, None, None, :] - pal[None, None, :, :, :]) ** 2  # t,px,grp,idx,ch
    dist = diff2.sum(-1)                                        # plain RGB
    nearest = dist.argmin(-1)                                   # t,px,grp
    werr = (diff2 * CH_W[None, None, None, None, :]).sum(-1)    # t,px,grp,idx
    per_grp = werr.min(-1).sum(1)                               # t,grp
    best = per_grp.argmin(1)                                    # t

    ar = np.arange(NTILES)[:, None]
    pr = np.arange(64)[None, :]
    idx = nearest[ar, pr, best[:, None]]                        # t,64
    idx_img = idx.reshape(TH, TW, 8, 8).astype(np.uint8)

    # 6: tile8 + dedupe
    tiles_bytes = []
    for r in range(TH):
        for c in range(TW):
            tiles_bytes.append(tile8(idx_img[r, c]))
    budget = int(max_banks) * 256
    tiles, nt, overflow = _dedupe(tiles_bytes, budget)

    # reconstruct for metrics
    rec = reconstruct(tiles, nt, best.astype(np.uint8), palette)

    # metrics
    de_mean, de_p95 = _de_stats(src, rec)
    floor = np.percentile(var, 20.0)
    flat_mask = var <= floor
    out_lum = rec @ LUMA
    # high-pass the output so flat blocks that map to a single colour score ~0
    # (a global std would be dominated by the colour of each flat region).
    opad = np.pad(out_lum, 2, mode="edge")
    owin = np.lib.stride_tricks.sliding_window_view(opad, (5, 5))
    local_mean = owin.mean(axis=(-1, -2))
    residual = out_lum - local_mean
    flat_noise = float(residual[flat_mask].std()) if flat_mask.any() else 0.0
    unique = len(tiles)
    banks = int(math.ceil(unique / 256.0)) if unique else 0

    metrics = {
        "de00_mean": de_mean,
        "de00_p95": de_p95,
        "flat_noise": flat_noise,
        "unique_tiles": unique,
        "raw_tiles": NTILES,
        "banks": banks,
        "overflow": bool(overflow),
        "palette": [int(c) for c in palette],
    }
    return {
        "tiles": tiles,
        "nt": nt,
        "pos_pal": best.astype(np.uint8).tobytes(),
        "palette": [int(c) for c in palette],
        "metrics": metrics,
    }


def reconstruct(tiles, nt, pos_pal, palette):
    """Rebuild a 240x256x3 uint8 RGB image from tile data."""
    if isinstance(tiles, (list, tuple)):
        tiles = np.frombuffer(b"".join(tiles), np.uint8).reshape(-1, 16)
    else:
        tiles = np.asarray(tiles, np.uint8).reshape(-1, 16)
    nt = np.asarray(nt, np.int64)
    pos = np.frombuffer(pos_pal, np.uint8) if isinstance(pos_pal, (bytes, bytearray)) \
        else np.asarray(pos_pal, np.uint8)
    pal = RGB[np.asarray(palette, np.int64)].reshape(4, 4, 3)

    idx_img = np.zeros((TH, 8, TW, 8), np.uint8)
    for t in range(NTILES):
        r, c = divmod(t, TW)
        idx_img[r, :, c, :] = untile8(tiles[nt[t]])
    idx_flat = idx_img.reshape(H, W)

    pos_img = np.repeat(np.repeat(pos.reshape(TH, TW), 8, 0), 8, 1)
    return pal[pos_img, idx_flat].astype(np.uint8)


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def _short(s, n=14):
    return s if len(s) <= n else s[:n - 1] + "~"


def process_file(path, outdir, palette=None):
    img = Image.open(path).convert("RGB")
    if img.size != (W, H):
        img = img.resize((W, H), Image.LANCZOS)
    res = convert(img, palette=palette)
    name = os.path.splitext(os.path.basename(path))[0]

    tiles = np.frombuffer(b"".join(res["tiles"]), np.uint8)
    tiles = tiles.reshape(-1, 16) if tiles.size else np.zeros((0, 16), np.uint8)
    np.savez(os.path.join(outdir, name + ".npz"),
             tiles=tiles,
             nt=res["nt"].astype(np.uint16),
             pos_pal=np.frombuffer(res["pos_pal"], np.uint8),
             palette=np.array(res["palette"], np.uint8),
             metrics=json.dumps(res["metrics"]),
             src=np.asarray(img, np.uint8))

    rec = reconstruct(tiles, res["nt"], res["pos_pal"], res["palette"])
    prev = Image.fromarray(rec, "RGB")
    prev.save(os.path.join(outdir, name + "_prev.png"))
    prev.resize((W * 4, H * 4), Image.NEAREST).save(
        os.path.join(outdir, name + "_4x.png"))

    m = res["metrics"]
    print("{} de00_mean={:.3f} de00_p95={:.3f} tiles={} banks={} "
          "flat_noise={:.3f} overflow={}".format(
              _short(name), m["de00_mean"], m["de00_p95"], m["unique_tiles"],
              m["banks"], m["flat_noise"], m["overflow"]))
    return m


def batch(inp, outdir):
    """Convert a whole directory with ONE shared global palette."""
    os.makedirs(outdir, exist_ok=True)
    files = sorted(os.path.join(inp, f) for f in os.listdir(inp)
                   if f.lower().endswith(".png")
                   and not f.endswith(("_prev.png", "_4x.png")))
    srcs = []
    for f in files:
        im = Image.open(f).convert("RGB")
        if im.size != (W, H):
            im = im.resize((W, H), Image.LANCZOS)
        srcs.append(np.asarray(im, np.uint8))
    gp = global_palette(srcs)
    print("GLOBAL_PALETTE", [int(c) for c in gp], flush=True)
    for f in files:
        process_file(f, outdir, palette=gp)
    return 0


def main(argv):
    if len(argv) >= 2 and argv[1] == "--batch":
        if len(argv) < 4:
            print(__doc__)
            return 2
        return batch(argv[2], argv[3])
    if len(argv) >= 2 and argv[1] == "--dump-palette":
        inp, outjson = argv[2], argv[3]
        files = sorted(os.path.join(inp, f) for f in os.listdir(inp)
                       if f.lower().endswith(".png")
                       and not f.endswith(("_prev.png", "_4x.png")))
        srcs = []
        for f in files:
            im = Image.open(f).convert("RGB")
            if im.size != (W, H):
                im = im.resize((W, H), Image.LANCZOS)
            srcs.append(np.asarray(im, np.uint8))
        gp = global_palette(srcs)
        with open(outjson, "w") as fh:
            json.dump([int(c) for c in gp], fh)
        print("GLOBAL_PALETTE", [int(c) for c in gp])
        return 0
    if len(argv) >= 2 and argv[1] == "--pal-file":
        pal = json.load(open(argv[2]))
        for f in argv[4:]:
            process_file(f, argv[3], palette=pal)
        return 0
    if len(argv) < 3:
        print(__doc__)
        return 2
    inp, outdir = argv[1], argv[2]
    os.makedirs(outdir, exist_ok=True)
    if os.path.isdir(inp):
        files = sorted(os.path.join(inp, f) for f in os.listdir(inp)
                       if f.lower().endswith(".png")
                       and not f.endswith(("_prev.png", "_4x.png")))
    else:
        files = [inp]
    for f in files:
        process_file(f, outdir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
