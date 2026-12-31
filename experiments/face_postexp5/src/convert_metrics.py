#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""convert_metrics.py -- 實驗五之後的「C 法」重轉 (face_postexp5).

把同一批 10 張白淨版生成圖 (gen/p111..p120.png, 256x240) 用 FCSF001 「實驗五之後
驗證過的 C 法」重轉, 並與「直轉」(固定白淨色盤 nesimg.convert dither=False) 對照。

C 法 (docs/PIPELINE.md §3 標準方法, 對應 EXPERIMENTS.md 實驗十二「頭太小是主因」):
  1. 白底改黑: min(RGB)>225 且與圖邊相連 → 黑
  2. 兩組 4 色盤: 組0 = [黑] + SIDE[角色](服裝 3 色); 組1 = [黑] + SKIN = [0x17,0x36,0x30]
  3. 每 8x8 磁磚 OKLab 最近距離和較小者選組
  4. Floyd-Steinberg, 誤差只傳給同組磁磚 (7/16,3/16,5/16,1/16), 跨組不傳
  5. 臉框平涂 (flat face): 臉框內只取最近色, 不擴散誤差
SIDE 取法沿用 fc2.py / run_experiment2.derive_clothing (圖中非膚/非白/非黑主色
k-means k=3 snap 到 NES 可用色)。

D 法對照 = 同一 C 法但關閉平涂 (flat=False, 對應 fsface `tight` vs `tight_flat`),
用來隔離「平涂」的效果。

輸出:
  nes_c/p*.png(+_4x)      C 法(平涂)
  nes_d/p*.png(+_4x)      D 法(不平涂)
  nes_direct/p*.png(+_4x) 直轉(固定白淨色盤, 重現上一批 15.49% 白點率)
  metrics.json            逐張指標 (direct / c / d 三欄)
"""
import json
import os
import sys

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import cmethod                                     # noqa: E402
import nesimg                                      # noqa: E402
import facemask                                    # noqa: E402
import linefirst                                   # noqa: E402
from nespal import RGB                             # noqa: E402

W, H = 256, 240
EXP = os.path.dirname(HERE)
GEN = os.path.join(EXP, 'gen')
NES_C = os.path.join(EXP, 'nes_c')
NES_D = os.path.join(EXP, 'nes_d')
NES_DIRECT = os.path.join(EXP, 'nes_direct')
for d in (NES_C, NES_D, NES_DIRECT):
    os.makedirs(d, exist_ok=True)

# 白淨版固定色盤 (上一批直轉用, 與 face_palettegen_white/src/convert_eval.py 相同)
PAL16_WHITE = [15, 32, 16, 0,    # black, white, light-gray, mid-gray
               15, 17, 12, 33,   # black, blue, dark-blue, light-blue
               15, 55, 54, 22,   # black, fair-skin base, light, shadow
               15, 7, 6, 38]     # black, dark-brown, brown, salmon

# 臉框平涂預設 (96x160 的 FACE=(24,24,72,80) 等比縮到 256x240)
FACE_FALLBACK = (64, 36, 192, 120)
CROP_FRAC = 0.6


# --------------------------------------------------------------------------- #
# masks / metrics (同 face_palettegen_white/src/convert_eval.py + face_fix2)
# --------------------------------------------------------------------------- #
def warm_mask(src):
    r, g, b = (src[..., i].astype(np.int16) for i in range(3))
    return (r > 110) & (r >= g) & (g > b + 5) & ((r - b) > 25)


def skin_mask(src):
    r, g, b = (src[..., i].astype(np.int16) for i in range(3))
    return (r > 110) & (r >= g) & (g > b + 5) & ((r - b) > 25) & ((g - b) > 12)


def near_white_frac(rec, mask):
    if mask.sum() == 0:
        return None, 0
    mn = rec.min(-1).astype(np.int16)
    return round(float((mn[mask] > 225).sum()) / int(mask.sum()), 4), int(mask.sum())


def de00(src, rec):
    d = nesimg.ciede2000(nesimg.rgb_to_lab(src), nesimg.rgb_to_lab(rec)).ravel()
    return float(d.mean()), float(np.percentile(d, 95))


def median_rgb(src, mask):
    if mask.sum() == 0:
        return None
    px = src[mask]
    return [int(np.median(px[:, i])) for i in range(3)]


def face_box_of(src):
    """臉框 (strict skin bbox, top 60%), 供平涂與臉部指標; 失敗回 FACE_FALLBACK。"""
    sk = skin_mask(src)
    if sk.sum() < 150:
        return list(FACE_FALLBACK)
    rc = sk.sum(1)
    cc = sk.sum(0)
    ys = np.where(rc >= 0.15 * rc.max())[0]
    xs = np.where(cc >= 0.15 * cc.max())[0]
    y0 = int(ys.min()); y1 = int(min(ys.max(), y0 + int(0.62 * H)))
    x0 = int(xs.min()); x1 = int(xs.max())
    if x1 - x0 < 8 or y1 - y0 < 8:
        return list(FACE_FALLBACK)
    return [max(0, x0 - 3), max(0, y0 - 3), min(W, x1 + 3), min(H, y1 + 3)]


def face_flat_noise(src, rec, fmask_bool):
    lum = src @ nesimg.LUMA
    pad = np.pad(lum, 2, mode="edge")
    win = np.lib.stride_tricks.sliding_window_view(pad, (5, 5))
    var = np.clip((win ** 2).mean(axis=(-1, -2)) - win.mean(axis=(-1, -2)) ** 2, 0, None)
    floor = np.percentile(var[fmask_bool], 20.0) if fmask_bool.any() else 0.0
    flat = fmask_bool & (var <= max(floor, 4.0))
    if flat.sum() < 20:
        flat = fmask_bool
    ol = rec @ nesimg.LUMA
    opad = np.pad(ol, 2, mode="edge")
    owin = np.lib.stride_tricks.sliding_window_view(opad, (5, 5))
    res = ol - owin.mean(axis=(-1, -2))
    return float(res[flat].std())


def line_stats(src, rec, fbox):
    src_lines = linefirst.line_mask_raw(src, delta=20, win=7, edge_thr=60)
    rl = rec @ nesimg.LUMA
    dark = rl < 60
    surv = float(dark[src_lines].mean()) if src_lines.any() else 0.0
    x0, y0, x1, y1 = [int(v) for v in fbox]
    fdark = np.zeros((H, W), bool)
    fdark[y0:y1, x0:x1] = dark[y0:y1, x0:x1]
    _, ncc = facemask._components(fdark)
    fcol = np.unique(rec[y0:y1, x0:x1].reshape(-1, 3), axis=0)
    return surv, int(ncc), int(len(fcol))


def derive_clothing(img):
    """SIDE: 圖中非膚/非白/非黑主色 k-means 取 3 色 snap 到 NES 可用色 (沿用 fc2.py 取法)。"""
    im = np.asarray(img).reshape(-1, 3).astype(np.float64)
    mx = im.max(1); mn = im.min(1)
    r, g, b = im[:, 0], im[:, 1], im[:, 2]
    white = mn > 200; black = mx < 45
    skin = (r > 95) & (g > 40) & (b > 20) & (r > g) & (r > b) & ((mx - mn) > 12) & (np.abs(r - g) > 12)
    px = im[~(white | black | skin)]
    if len(px) < 80:
        px = im[~white]
    rng = np.random.default_rng(1)
    C, _, _ = nesimg._kmeans(px, 3, None, rng, iters=30)
    snapped = nesimg._snap_to_usable(C)
    cols = []
    for c in snapped.tolist():
        if c != cmethod.BK and c not in cols:
            cols.append(c)
    for c in list(nesimg.FALLBACK) + list(nesimg.USABLE):
        if len(cols) >= 3:
            break
        if c != cmethod.BK and c not in cols:
            cols.append(c)
    return cols[:3]


def unique_tiles_c(out_img, pm, clothing):
    a = np.asarray(out_img, np.uint8)
    pal_rgb = [np.array([RGB[cmethod.BK]] + [RGB[c] for c in clothing], np.float64),
               np.array([RGB[cmethod.BK]] + [RGB[c] for c in cmethod.SKIN], np.float64)]
    tiles = set()
    for ty in range(H // 8):
        for tx in range(W // 8):
            blk = a[ty * 8:ty * 8 + 8, tx * 8:tx * 8 + 8].reshape(-1, 3).astype(np.float64)
            pal = pal_rgb[pm[ty, tx]]
            idx = ((blk[:, None, :] - pal[None, :, :]) ** 2).sum(-1).argmin(1)
            tiles.add(idx.astype(np.uint8).tobytes())
    return len(tiles)


def rec_direct(img):
    out = nesimg.convert(img, palette=PAL16_WHITE, dither=False)
    tiles = np.frombuffer(b"".join(out["tiles"]), np.uint8)
    tiles = tiles.reshape(-1, 16) if tiles.size else np.zeros((0, 16), np.uint8)
    rec = nesimg.reconstruct(tiles, out["nt"], out["pos_pal"], out["palette"])
    return rec, out["metrics"]["unique_tiles"]


def hexof(c):
    return '#%02X%02X%02X' % tuple(int(v) for v in RGB[c])


# --------------------------------------------------------------------------- #
def eval_rec(stem, src, rec, fbox, tiles):
    fmask = np.zeros((H, W), bool)
    x0, y0, x1, y1 = [int(v) for v in fbox]
    fmask[y0:y1, x0:x1] = True
    dem, dep = de00(src, rec)
    fsrc = src[y0:y1, x0:x1]; frec = rec[y0:y1, x0:x1]
    fdem, fdep = de00(fsrc, frec)
    ffn = face_flat_noise(src, rec, fmask)
    surv, ncc, ncol = line_stats(src, rec, fbox)
    wm = warm_mask(src); sm = skin_mask(src)
    nw_warm, n_warm = near_white_frac(rec, wm)
    nw_skin, n_skin = near_white_frac(rec, sm)
    nw_skin_face, _ = near_white_frac(rec, sm & fmask)
    return dict(
        de00_mean=round(dem, 3), de00_p95=round(dep, 3),
        face_de00_mean=round(fdem, 3), face_de00_p95=round(fdep, 3),
        face_flat_noise=round(ffn, 3), line_survival=round(surv, 3),
        face_dark_cc=ncc, face_color_blocks=ncol,
        nw_warm=nw_warm, n_warm=n_warm, nw_skin=nw_skin, n_skin=n_skin,
        nw_skin_face=nw_skin_face,
        tiles=int(tiles) if tiles is not None else None,
        banks=int(np.ceil((tiles or 0) / 256.0)),
        face_box=list(fbox))


def main():
    names = sorted(f[:-4] for f in os.listdir(GEN) if f.endswith('.png'))
    res = {}
    for stem in names:
        img = Image.open(os.path.join(GEN, stem + '.png')).convert('RGB')
        if img.size != (W, H):
            img = img.resize((W, H), Image.LANCZOS)
        src = np.asarray(img, np.uint8)

        clothing = derive_clothing(img)
        fbox = face_box_of(src)

        # ---- 直轉 (固定白淨色盤, 零技巧) ----
        rec_d, tiles_d = rec_direct(img)
        Image.fromarray(rec_d, 'RGB').save(os.path.join(NES_DIRECT, stem + '.png'))
        Image.fromarray(rec_d, 'RGB').resize((W * 4, H * 4), Image.NEAREST).save(
            os.path.join(NES_DIRECT, stem + '_4x.png'))

        # ---- C 法 (平涂) ----
        cimg, pm_c = cmethod.convert_c(img, clothing, face_box=fbox, flat=True)
        rec_c = np.asarray(cimg, np.uint8)
        Image.fromarray(rec_c, 'RGB').save(os.path.join(NES_C, stem + '.png'))
        Image.fromarray(rec_c, 'RGB').resize((W * 4, H * 4), Image.NEAREST).save(
            os.path.join(NES_C, stem + '_4x.png'))
        tiles_c = unique_tiles_c(cimg, pm_c, clothing)

        # ---- D 法 (不平涂, 隔離平涂) ----
        dimg, pm_d = cmethod.convert_c(img, clothing, face_box=fbox, flat=False)
        rec_dm = np.asarray(dimg, np.uint8)
        Image.fromarray(rec_dm, 'RGB').save(os.path.join(NES_D, stem + '.png'))
        Image.fromarray(rec_dm, 'RGB').resize((W * 4, H * 4), Image.NEAREST).save(
            os.path.join(NES_D, stem + '_4x.png'))
        tiles_dm = unique_tiles_c(dimg, pm_d, clothing)

        res[stem] = dict(
            seed=int(stem[1:]),
            clothing=[int(c) for c in clothing],
            clothing_hex=[hexof(c) for c in clothing],
            skin_group=[cmethod.BK] + list(cmethod.SKIN),
            skin_group_hex=[hexof(c) for c in [cmethod.BK] + list(cmethod.SKIN)],
            gen_skin_median=median_rgb(src, skin_mask(src)),
            gen_warm_median=median_rgb(src, warm_mask(src)),
            face_box=list(fbox),
            direct=eval_rec(stem, src, rec_d, fbox, tiles_d),
            c=eval_rec(stem, src, rec_c, fbox, tiles_c),
            d=eval_rec(stem, src, rec_dm, fbox, tiles_dm),
        )
        print('%-5s SIDE=%s C:nw_skin=%s dE=%.2f flatN=%.2f | DIRECT:nw_skin=%s dE=%.2f | D(noflat):nw_skin=%s flatN=%.2f' % (
            stem, res[stem]['clothing_hex'],
            res[stem]['c']['nw_skin'], res[stem]['c']['de00_mean'], res[stem]['c']['face_flat_noise'],
            res[stem]['direct']['nw_skin'], res[stem]['direct']['de00_mean'],
            res[stem]['d']['nw_skin'], res[stem]['d']['face_flat_noise']), flush=True)

    json.dump(res, open(os.path.join(EXP, 'metrics.json'), 'w'), ensure_ascii=False, indent=1)
    print('WROTE metrics.json', len(res))


if __name__ == '__main__':
    main()
