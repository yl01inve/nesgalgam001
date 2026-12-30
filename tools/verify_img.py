#!/usr/bin/env python3
"""verify_img.py -- independent re-verification of nesimg .npz outputs.

Does NOT import nesimg.convert; rebuilds the RGB image itself from
tiles / nt / pos_pal / palette and recomputes CIEDE2000 against the stored
source image, then compares with the metrics embedded in the npz.

usage: python3 tools/verify_img.py <npz...>
"""
from __future__ import annotations

import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from nespal import RGB, USABLE, untile8  # noqa: E402

W, H = 256, 240
TW, TH = 32, 30
NTILES = TW * TH


# --------------------------------------------------------------------------- #
# independent CIEDE2000 (fresh implementation for verification)
# --------------------------------------------------------------------------- #
def _srgb_to_lab(rgb):
    c = np.asarray(rgb, np.float64) / 255.0
    lin = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    m = np.array([[0.4124564, 0.3575761, 0.1804375],
                  [0.2126729, 0.7151522, 0.0721750],
                  [0.0193339, 0.1191920, 0.9503041]])
    xyz = lin @ m.T / np.array([0.95047, 1.0, 1.08883])
    e, k = 216.0 / 24389.0, 24389.0 / 27.0
    f = np.where(xyz > e, np.cbrt(xyz), (k * xyz + 16.0) / 116.0)
    return np.stack([116.0 * f[..., 1] - 16.0,
                     500.0 * (f[..., 0] - f[..., 1]),
                     200.0 * (f[..., 1] - f[..., 2])], -1)


def _de00(l1, l2):
    L1, a1, b1 = l1[..., 0], l1[..., 1], l1[..., 2]
    L2, a2, b2 = l2[..., 0], l2[..., 1], l2[..., 2]
    C1, C2 = np.hypot(a1, b1), np.hypot(a2, b2)
    Cb = 0.5 * (C1 + C2)
    G = 0.5 * (1 - np.sqrt(Cb ** 7 / (Cb ** 7 + 25.0 ** 7)))
    a1p, a2p = (1 + G) * a1, (1 + G) * a2
    C1p, C2p = np.hypot(a1p, b1), np.hypot(a2p, b2)
    h1p = np.where(C1p == 0, 0.0, np.degrees(np.arctan2(b1, a1p)) % 360)
    h2p = np.where(C2p == 0, 0.0, np.degrees(np.arctan2(b2, a2p)) % 360)
    dL, dC = L2 - L1, C2p - C1p
    dh = h2p - h1p
    dh = np.where(dh > 180, dh - 360, np.where(dh < -180, dh + 360, dh))
    dh = np.where(C1p * C2p == 0, 0.0, dh)
    dH = 2 * np.sqrt(C1p * C2p) * np.sin(np.radians(dh / 2))
    Lb = 0.5 * (L1 + L2)
    Cbp = 0.5 * (C1p + C2p)
    hs = h1p + h2p
    hb = np.where(np.abs(h1p - h2p) <= 180, 0.5 * hs,
                  np.where(hs < 360, 0.5 * (hs + 360), 0.5 * (hs - 360)))
    hb = np.where(C1p * C2p == 0, hs, hb)
    T = (1 - 0.17 * np.cos(np.radians(hb - 30))
         + 0.24 * np.cos(np.radians(2 * hb))
         + 0.32 * np.cos(np.radians(3 * hb + 6))
         - 0.20 * np.cos(np.radians(4 * hb - 63)))
    dth = 30 * np.exp(-(((hb - 275) / 25) ** 2))
    Rc = 2 * np.sqrt(Cbp ** 7 / (Cbp ** 7 + 25.0 ** 7))
    Sl = 1 + 0.015 * (Lb - 50) ** 2 / np.sqrt(20 + (Lb - 50) ** 2)
    Sc = 1 + 0.045 * Cbp
    Sh = 1 + 0.015 * Cbp * T
    Rt = -np.sin(np.radians(2 * dth)) * Rc
    return np.sqrt((dL / Sl) ** 2 + (dC / Sc) ** 2 + (dH / Sh) ** 2
                   + Rt * (dC / Sc) * (dH / Sh))


# --------------------------------------------------------------------------- #
def reconstruct(tiles, nt, pos_pal, palette):
    idx_img = np.zeros((TH, 8, TW, 8), np.uint8)
    for t in range(NTILES):
        r, c = divmod(t, TW)
        idx_img[r, :, c, :] = untile8(tiles[int(nt[t])])
    idx_flat = idx_img.reshape(H, W)
    pal = RGB[np.asarray(palette, np.int64)].reshape(4, 4, 3)
    pos_img = np.repeat(np.repeat(np.asarray(pos_pal, np.uint8).reshape(TH, TW),
                                  8, 0), 8, 1)
    return pal[pos_img, idx_flat].astype(np.uint8)


def verify(path):
    z = np.load(path)
    metrics = json.loads(str(z["metrics"]))
    tiles = z["tiles"]
    nt = z["nt"].astype(np.int64)
    pos = z["pos_pal"].astype(np.int64)
    palette = z["palette"].astype(np.int64)
    problems = []

    # structural assertions
    if tiles.ndim != 2 or tiles.shape[1] != 16:
        problems.append("tiles shape %r" % (tiles.shape,))
    if nt.shape != (NTILES,):
        problems.append("nt shape %r" % (nt.shape,))
    if pos.shape != (NTILES,):
        problems.append("pos_pal shape %r" % (pos.shape,))
    if palette.shape != (16,):
        problems.append("palette shape %r" % (palette.shape,))
    if tiles.shape[0] and (nt.max() >= tiles.shape[0] or nt.min() < 0):
        problems.append("nt index out of range (max=%d N=%d)"
                        % (int(nt.max()), tiles.shape[0]))
    if pos.size and (pos.max() > 3 or pos.min() < 0):
        problems.append("pos_pal out of range (max=%d)" % int(pos.max()))
    bad = [int(c) for c in palette if int(c) not in USABLE]
    if bad:
        problems.append("palette colours not usable: %s" % bad)
    if list(metrics.get("palette", [])) != [int(c) for c in palette]:
        problems.append("metrics.palette != npz palette")

    if problems:
        print("FAIL %s: %s" % (os.path.basename(path), "; ".join(problems)))
        return False

    rec = reconstruct(tiles, nt, pos, palette)
    assert rec.shape == (H, W, 3)

    line = "%s  N=%d pos_ok nt_ok palette_ok" % (
        os.path.basename(path), tiles.shape[0])

    if "src" in z:
        src = z["src"].astype(np.float64)
        if src.shape != (H, W, 3):
            print("FAIL %s: src shape %r" % (os.path.basename(path), src.shape))
            return False
        de = _de00(_srgb_to_lab(src), _srgb_to_lab(rec)).ravel()
        mean, p95 = float(de.mean()), float(np.percentile(de, 95))
        mm, mp = float(metrics["de00_mean"]), float(metrics["de00_p95"])
        ok = abs(mean - mm) < 0.5 and abs(p95 - mp) < 0.5
        line += "  de00_mean=%.4f(exp %.4f) p95=%.4f(exp %.4f)" % (
            mean, mm, p95, mp)
        if not ok:
            print("FAIL %s: %s" % (os.path.basename(path), line))
            return False
    else:
        line += "  (no src key: skipped de00)"

    # pixelwise render sanity: prev.png must match reconstruction
    prev_path = os.path.join(os.path.dirname(path),
                             os.path.splitext(os.path.basename(path))[0] + "_prev.png")
    if os.path.exists(prev_path):
        from PIL import Image
        prev = np.asarray(Image.open(prev_path).convert("RGB"))
        if prev.shape == rec.shape and np.array_equal(prev, rec):
            line += " prev_ok"
        else:
            print("FAIL %s: prev.png mismatch" % os.path.basename(path))
            return False

    print("PASS %s" % line)
    return True


def main(argv):
    files = argv[1:]
    if not files:
        print(__doc__)
        return 2
    ok = all(verify(f) for f in files)
    print("RESULT:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
