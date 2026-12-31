#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""convert_eval_white.py -- 直接轉檔(固定 NES 白淨膚色盤) + 指標量測。

與上一批 experiments/face_palettegen/src/convert_eval.py 同方法:
- 固定色盤 PAL16(使用者指定 NES 色號,4x4 群組,每群首色=黑 backdrop)
- nesimg.convert(img, palette=PAL16, dither=False)  (單一直接轉檔路徑,零技巧)
- 另存 palette=None 自動色盤版作對照
- 指標: de00 mean/p95, tiles/banks, 膚色->近白比例(min(RGB)>225), 臉部框, 生成膚色中位數

差異:膚色群改為「白淨」fair skin: base #FFD59A($37) / light #FFC6C3($36) / shadow #C72E00($16)
      (放棄上一批的暖小麥 #FA9E00/$27 + #9D5400/$17)。
"""
import json
import os
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, '/root/nesgalgam001/tools')
import nesimg
from nespal import RGB

W, H = 256, 240
EXP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEN = os.path.join(EXP, 'gen')
NES = os.path.join(EXP, 'nes')
os.makedirs(NES, exist_ok=True)

# 指定的 NES 固定色盤(色號);每 4 個一組,每組首色=黑(backdrop)
# 群組3 = 白淨肤: base #FFD59A($37), light #FFC6C3($36), shadow #C72E00($16)
# 群組4 = 頭髮 2 階 + 暖紅 #FF7757($26)
PAL16 = [15, 32, 16, 0,    # black, white, light-gray, mid-gray
         15, 17, 12, 33,   # black, blue(#0D57FF), dark-blue(#003C76), light-blue(#53AEFF)
         15, 55, 54, 22,   # black, fair-skin base(#FFD59A), light(#FFC6C3), shadow(#C72E00)
         15, 7, 6, 38]     # black, dark-brown(#522800), brown(#730B00), salmon(#FF7757)


def hexof(c):
    return '#%02X%02X%02X' % tuple(int(v) for v in RGB[c])


LUMA = np.array([0.299, 0.587, 0.114])


def warm_mask(src):
    """廣義暖色(膚色 + 紅衣):r>=g>b 且帶紅(diff>25)."""
    r, g, b = (src[..., i].astype(np.int16) for i in range(3))
    return (r > 110) & (r >= g) & (g > b + 5) & ((r - b) > 25)


def skin_mask(src):
    """較嚴格膚色/暖色塊:用於近白比例(介於膚與紅之間)."""
    r, g, b = (src[..., i].astype(np.int16) for i in range(3))
    return (r > 110) & (r >= g) & (g > b + 5) & ((r - b) > 25) & ((g - b) > 12)


def near_white_frac(rec, mask):
    if mask.sum() == 0:
        return None, int(mask.sum())
    mn = rec.min(-1).astype(np.int16)
    frac = float((mn[mask] > 225).sum()) / int(mask.sum())
    return round(frac, 4), int(mask.sum())


def face_box(src):
    sk = warm_mask(src)
    if sk.sum() < 150:
        return None
    rc = sk.sum(1)
    cc = sk.sum(0)
    ys = np.where(rc >= 0.15 * rc.max())[0]
    xs = np.where(cc >= 0.15 * cc.max())[0]
    y0 = int(ys.min()); y1 = int(min(ys.max(), y0 + int(0.62 * H)))
    x0 = int(xs.min()); x1 = int(xs.max())
    if x1 - x0 < 8 or y1 - y0 < 8:
        return None
    return [max(0, x0 - 3), max(0, y0 - 3), min(W, x1 + 3), min(H, y1 + 3)]


def de00(src, rec):
    ls = nesimg.rgb_to_lab(src)
    lr = nesimg.rgb_to_lab(rec)
    d = nesimg.ciede2000(ls, lr).ravel()
    return float(d.mean()), float(np.percentile(d, 95))


def median_rgb(src, mask):
    if mask.sum() == 0:
        return None
    px = src[mask]
    return [int(np.median(px[:, i])) for i in range(3)]


res = {}
for name in sorted(os.listdir(GEN)):
    if not name.endswith('.png'):
        continue
    stem = name[:-4]
    img = Image.open(os.path.join(GEN, name)).convert('RGB')
    if img.size != (W, H):
        img = img.resize((W, H), Image.LANCZOS)
    src = np.asarray(img, np.uint8)

    # --- 固定色盤:單一直接轉檔路徑 ---
    out = nesimg.convert(img, palette=PAL16, dither=False)
    rec = nesimg.reconstruct(out['tiles'], out['nt'], out['pos_pal'], out['palette'])
    Image.fromarray(rec, 'RGB').save(os.path.join(NES, stem + '.png'))
    Image.fromarray(rec, 'RGB').resize((W * 4, H * 4), Image.NEAREST).save(
        os.path.join(NES, stem + '_4x.png'))

    # --- 對照:自動色盤 ---
    outa = nesimg.convert(img, palette=None, dither=False)
    reca = nesimg.reconstruct(outa['tiles'], outa['nt'], outa['pos_pal'], outa['palette'])
    Image.fromarray(reca, 'RGB').save(os.path.join(NES, stem + '_auto.png'))

    m = out['metrics']
    dem, dep = de00(src, rec)
    dema, depa = de00(src, reca)
    wm = warm_mask(src)
    sm = skin_mask(src)
    nw_warm, n_warm = near_white_frac(rec, wm)
    nw_skin, n_skin = near_white_frac(rec, sm)
    nw_warm_a, _ = near_white_frac(reca, wm)
    med_warm = median_rgb(src, wm)
    med_skin = median_rgb(src, sm)
    fb = face_box(src)

    # 臉部框內限定的白點率(排除頭髮/衣服雜訊) -- 供與上一批 apples-to-apples 補充
    nw_skin_face = nw_warm_face = None
    if fb:
        x0, y0, x1, y1 = fb
        fb_mask = np.zeros((H, W), bool)
        fb_mask[y0:y1, x0:x1] = True
        nw_skin_face, _ = near_white_frac(rec, sm & fb_mask)
        nw_warm_face, _ = near_white_frac(rec, wm & fb_mask)

    # 臉部裁切 3x(供多模態)
    if fb:
        x0, y0, x1, y1 = fb
        pad = 6
        crop = Image.fromarray(src, 'RGB').crop(
            (max(0, x0 - pad), max(0, y0 - pad), min(W, x1 + pad), min(H, y1 + pad)))
        crop = crop.resize((crop.width * 3, crop.height * 3), Image.LANCZOS)
        crop.save(os.path.join(EXP, 'face_' + stem + '_3x.png'))

    res[stem] = dict(
        seed=int(stem[1:]),
        de00_mean=round(dem, 3), de00_p95=round(dep, 3),
        de00_mean_auto=round(dema, 3), de00_p95_auto=round(depa, 3),
        tiles=m['unique_tiles'], banks=m['banks'], overflow=bool(m['overflow']),
        palette_fixed=[int(c) for c in out['palette']],
        palette_auto=[int(c) for c in outa['palette']],
        nw_warm=nw_warm, n_warm=n_warm, nw_skin=nw_skin, n_skin=n_skin,
        nw_warm_auto=nw_warm_a,
        nw_skin_face=nw_skin_face, nw_warm_face=nw_warm_face,
        med_warm=med_warm, med_skin=med_skin,
        face_box=fb)
    print('%-6s de00=%.2f(auto %.2f) tiles=%d banks=%d nw_warm=%s(%d) nw_skin=%s(%d) med_skin=%s face=%s' % (
        stem, dem, dema, m['unique_tiles'], m['banks'], nw_warm, n_warm, nw_skin, n_skin, med_skin, fb),
        flush=True)

json.dump(res, open(os.path.join(EXP, 'metrics.json'), 'w'), indent=1)
print('WROTE metrics.json', len(res))
print('PAL16', PAL16)
print('PAL16 HEX', [hexof(c) for c in PAL16])
print('UNIQ HEX', sorted({hexof(c) for c in PAL16}))
