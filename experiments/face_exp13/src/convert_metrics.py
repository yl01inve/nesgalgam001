#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""convert_metrics_exp13.py -- 實驗13 C 法 (face=None 不平涂) 轉 256x240 + 指標,
並與同批「直轉」(per-image 自動色盤, dither=False) 對照。

輸出:
  nes/*.png(+_4x)   實驗13 C 法
  nes_direct/*.png(+_4x)  直轉對照
  metrics.json      逐張 (exp13 / direct 兩欄) + 每磁磚色數驗證
  palettes.json     每張 SIDE 三色 (實際使用值)
"""
import json, os, sys
import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import exp13conv
import nesimg
import facemask
import linefirst
from nespal import RGB

W, H = 256, 240
EXP = os.path.dirname(HERE)
IM = os.path.join(EXP, 'im256')
NES = os.path.join(EXP, 'nes')
NES_D = os.path.join(EXP, 'nes_direct')
GEN = os.path.join(EXP, 'gen')
os.makedirs(NES, exist_ok=True); os.makedirs(NES_D, exist_ok=True)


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
    sk = skin_mask(src)
    if sk.sum() < 150:
        return [64, 36, 192, 120]
    rc = sk.sum(1); cc = sk.sum(0)
    ys = np.where(rc >= 0.15 * rc.max())[0]
    xs = np.where(cc >= 0.15 * cc.max())[0]
    y0 = int(ys.min()); y1 = int(min(ys.max(), y0 + int(0.62 * H)))
    x0 = int(xs.min()); x1 = int(xs.max())
    if x1 - x0 < 8 or y1 - y0 < 8:
        return [64, 36, 192, 120]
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


def tile_color_max(rec):
    """每個 8x8 磁磚的相異色數最大值 (合法性: <=4, 含共用底色 BK)。"""
    a = rec.reshape(H // 8, 8, W // 8, 8, 3).transpose(0, 2, 1, 3, 4).reshape(-1, 64, 3)
    mx = 0
    hist = {}
    for t in a:
        u = np.unique(t.reshape(-1, 3), axis=0)
        n = len(u); mx = max(mx, n)
        hist[n] = hist.get(n, 0) + 1
    return int(mx), hist


def unique_tiles(out_img, pm, clothing):
    a = np.asarray(out_img, np.uint8)
    pal_rgb = [np.array([RGB[exp13conv.BK]] + [RGB[c] for c in clothing], np.float64),
               np.array([RGB[exp13conv.BK]] + [RGB[c] for c in exp13conv.SKIN], np.float64)]
    tiles = set()
    for ty in range(H // 8):
        for tx in range(W // 8):
            blk = a[ty*8:ty*8+8, tx*8:tx*8+8].reshape(-1, 3).astype(np.float64)
            pal = pal_rgb[pm[ty, tx]]
            idx = ((blk[:, None, :] - pal[None, :, :]) ** 2).sum(-1).argmin(1)
            tiles.add(idx.astype(np.uint8).tobytes())
    return len(tiles)


def rec_direct(img):
    out = nesimg.convert(img, palette=None, dither=False)
    tiles = np.frombuffer(b"".join(out["tiles"]), np.uint8)
    tiles = tiles.reshape(-1, 16) if tiles.size else np.zeros((0, 16), np.uint8)
    rec = nesimg.reconstruct(tiles, out["nt"], out["pos_pal"], out["palette"])
    return rec, out["metrics"]["unique_tiles"], out["metrics"]["palette"]


def eval_rec(src, rec, fbox, tiles):
    fmask = np.zeros((H, W), bool)
    x0, y0, x1, y1 = [int(v) for v in fbox]
    fmask[y0:y1, x0:x1] = True
    dem, dep = de00(src, rec)
    fdem, fdep = de00(src[y0:y1, x0:x1], rec[y0:y1, x0:x1])
    ffn = face_flat_noise(src, rec, fmask)
    surv, ncc, ncol = line_stats(src, rec, fbox)
    nw_warm, n_warm = near_white_frac(rec, warm_mask(src))
    nw_skin, n_skin = near_white_frac(rec, skin_mask(src))
    tmax, _ = tile_color_max(rec)
    return dict(de00_mean=round(dem, 3), de00_p95=round(dep, 3),
                face_de00_mean=round(fdem, 3), face_de00_p95=round(fdep, 3),
                face_flat_noise=round(ffn, 3), line_survival=round(surv, 3),
                face_dark_cc=ncc, face_color_blocks=ncol,
                nw_warm=nw_warm, n_warm=n_warm, nw_skin=nw_skin, n_skin=n_skin,
                tile_color_max=tmax,
                tiles=int(tiles), banks=int(np.ceil((tiles or 0) / 256.0)),
                face_box=list(fbox))


def main():
    files = sorted(f for f in os.listdir(IM) if f.endswith('.png'))
    res = {}
    for f in files:
        stem = f[:-4]
        img = Image.open(os.path.join(IM, f)).convert('RGB')
        src = np.asarray(img, np.uint8)
        fbox = face_box_of(src)
        clothing = exp13conv.pick_side(os.path.join(IM, f))

        # exp13 C 法 (face=None)
        m = exp13conv.convert(clothing, os.path.join(IM, f), os.path.join(NES, f))
        rec = np.asarray(Image.open(os.path.join(NES, f)).convert('RGB'), np.uint8)
        Image.fromarray(rec, 'RGB').resize((W*4, H*4), Image.NEAREST).save(
            os.path.join(NES, stem + '_4x.png'))
        tiles = unique_tiles(rec, m, clothing)

        # 直轉 (per-image 自動色盤, dither=False)
        recd, tilesd, pald = rec_direct(img)
        Image.fromarray(recd, 'RGB').save(os.path.join(NES_D, f))
        Image.fromarray(recd, 'RGB').resize((W*4, H*4), Image.NEAREST).save(
            os.path.join(NES_D, stem + '_4x.png'))

        res[stem] = dict(
            seed=int(stem[1:]),
            side=[int(c) for c in clothing],
            side_hex=[exp13conv.hexof(c) for c in clothing],
            skin_group=[exp13conv.BK] + list(exp13conv.SKIN),
            skin_hex=[exp13conv.hexof(c) for c in [exp13conv.BK] + exp13conv.SKIN],
            face=None,
            gen_skin_median=median_rgb(src, skin_mask(src)),
            gen_warm_median=median_rgb(src, warm_mask(src)),
            face_box=list(fbox),
            exp13=eval_rec(src, rec, fbox, tiles),
            direct=eval_rec(src, recd, fbox, tilesd),
            direct_palette=[int(c) for c in pald],
        )
        e = res[stem]['exp13']
        print('%-5s SIDE=%s  exp13: nw_skin=%s dE=%.2f flatN=%.2f tmax=%d | direct: nw_skin=%s dE=%.2f'
              % (stem, res[stem]['side_hex'], e['nw_skin'], e['de00_mean'], e['face_flat_noise'],
                 e['tile_color_max'], res[stem]['direct']['nw_skin'], res[stem]['direct']['de00_mean']),
              flush=True)

    json.dump(res, open(os.path.join(EXP, 'metrics.json'), 'w'), ensure_ascii=False, indent=1)
    json.dump({k: res[k]['side'] for k in res},
              open(os.path.join(EXP, 'palettes.json'), 'w'), ensure_ascii=False, indent=1)
    print('WROTE metrics.json', len(res))


if __name__ == '__main__':
    main()
