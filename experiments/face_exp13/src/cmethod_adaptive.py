#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""cmethod_adaptive.py -- 共用色盤 + 自適應 FS 的「C 法」(為塞進 CHR).
- 每 8x8 磁磚 OKLab 選組
- Floyd-Steinberg 只傳給【同組且同為紋理磁磚】的鄰居; 平坦磁磚只取最近色(不擴散)
  -> 平坦區跨場景可共用同一個 tile, 控制 unique tile 數
- 不平涂 (face=None)
"""
import numpy as np

_M1 = np.array([[0.4122214708, 0.5363325363, 0.0514459929],
                [0.2119034982, 0.6806995451, 0.1073969566],
                [0.0883024619, 0.2817188376, 0.6299787005]])
_M2 = np.array([[0.2104542553, 0.7936177850, -0.0040720468],
                [1.9779984951, -2.4285922050, 0.4505937099],
                [0.0259040371, 0.7827717662, -0.8086757660]])
LUMA = np.array([0.299, 0.587, 0.114])


def oklab(rgb):
    a = np.asarray(rgb, np.float64)
    c = a / 255.0
    lin = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return np.cbrt(lin @ _M1.T) @ _M2.T


def convert(im, palette, RGB, tex_thr=10.0):
    H, W = im.shape[:2]
    TH, TW = H // 8, W // 8
    pal_rgb = RGB[np.asarray(palette, np.int64)].reshape(4, 4, 3).astype(np.float64)
    pal_lab = oklab(pal_rgb)
    work = np.asarray(im, np.float64).copy()
    lum = work @ LUMA

    pm = np.zeros((TH, TW), np.uint8)
    tex = np.zeros((TH, TW), bool)
    for ty in range(TH):
        for tx in range(TW):
            sl = work[ty*8:ty*8+8, tx*8:tx*8+8]
            tl = oklab(sl.reshape(-1, 3))
            best = None
            for g in range(4):
                d = ((tl[:, None, :] - pal_lab[g][None])**2).sum(-1).min(1).sum()
                if best is None or d < best[0]:
                    best = (d, g)
            pm[ty, tx] = best[1]
            tex[ty, tx] = lum[ty*8:ty*8+8, tx*8:tx*8+8].std() > tex_thr

    gm = np.repeat(np.repeat(pm, 8, 0), 8, 1).astype(np.int64)
    gt = np.repeat(np.repeat(tex, 8, 0), 8, 1)
    out = np.empty((H, W, 3), np.float64)
    pr = [[tuple(float(v) for v in pal_rgb[g][i]) for i in range(4)] for g in range(4)]
    pl = [[tuple(float(v) for v in pal_lab[g][i]) for i in range(4)] for g in range(4)]
    for y in range(H):
        grow = gm[y]; trow = gt[y]
        for x in range(W):
            g = grow[x]
            old = work[y, x]
            ol = oklab(old[None])[0]
            plg = pl[g]
            best = 0; bd = 1e18
            for i in range(4):
                l = plg[i]
                dd = (ol[0]-l[0])**2 + (ol[1]-l[1])**2 + (ol[2]-l[2])**2
                if dd < bd:
                    bd = dd; best = i
            new = pr[g][best]
            out[y, x] = new
            if not trow[x]:                    # flat tile: no diffusion
                continue
            er = old[0]-new[0]; eg = old[1]-new[1]; eb = old[2]-new[2]
            if x+1 < W and grow[x+1] == g and trow[x+1]:
                work[y, x+1, 0] += er*0.4375; work[y, x+1, 1] += eg*0.4375; work[y, x+1, 2] += eb*0.4375
            if y+1 < H:
                gn = gm[y+1]; tn = gt[y+1]
                if x > 0 and gn[x-1] == g and tn[x-1]:
                    work[y+1, x-1, 0] += er*0.1875; work[y+1, x-1, 1] += eg*0.1875; work[y+1, x-1, 2] += eb*0.1875
                if gn[x] == g and tn[x]:
                    work[y+1, x, 0] += er*0.3125; work[y+1, x, 1] += eg*0.3125; work[y+1, x, 2] += eb*0.3125
                if x+1 < W and gn[x+1] == g and tn[x+1]:
                    work[y+1, x+1, 0] += er*0.0625; work[y+1, x+1, 1] += eg*0.0625; work[y+1, x+1, 2] += eb*0.0625
    return np.clip(out, 0, 255).astype(np.uint8), pm, tex
