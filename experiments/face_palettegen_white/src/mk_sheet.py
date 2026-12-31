#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""mk_sheet.py -- 上排=生成原圖 / 下排=NES 直接轉後(固定白淨膚色盤) 大拼貼。"""
import json
import os

import numpy as np
from PIL import Image, ImageDraw, ImageFont

EXP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEN = os.path.join(EXP, 'gen')
NES = os.path.join(EXP, 'nes')
S = 2
W, H = 256, 240
CW, CH = W * S, H * S

NS = [f'p{n}' for n in range(111, 121)]
met = json.load(open(os.path.join(EXP, 'metrics.json')))
ml = json.load(open(os.path.join(EXP, 'ml_scores.json')))

FONT = '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'
FONT_IDX = 0
if not os.path.exists(FONT):
    import glob
    FONT = next(iter(glob.glob('/usr/share/fonts/**/*CJK*.ttc', recursive=True)), None) or \
        next(iter(glob.glob('/usr/share/fonts/**/*CJK*', recursive=True)), None) or \
        next(iter(glob.glob('/usr/share/fonts/**/*.ttf', recursive=True)), None)
    FONT_IDX = 0
f_big = ImageFont.truetype(FONT, 30, index=FONT_IDX)
f = ImageFont.truetype(FONT, 20, index=FONT_IDX)
f_s = ImageFont.truetype(FONT, 17, index=FONT_IDX)
f_xs = ImageFont.truetype(FONT, 15, index=FONT_IDX)

L = 210
GAP = 8
TOP = 150
RH = CH + 42
Wd = L + GAP + (CW + GAP) * 10
Ht = TOP + RH * 2 + GAP + 8
c = Image.new('RGB', (Wd, Ht), (20, 20, 28))
d = ImageDraw.Draw(c)

d.text((12, 8), 'FLUX.2-klein(OpenVINO,CPU) 直接以 NES 解析度 256x240 生圖  ->  tools/nesimg.py 直接轉檔 (固定指定色盤)',
       fill=(255, 255, 255), font=f_big)
d.text((12, 50), 'prompt 逐字指定 13 個 NES 色(白淨膚色 #FFD59A/#FFC6C3/#C72E00) + NES 硬體特性; 轉檔 nesimg.convert(palette=固定16色, dither=False), 零技巧',
       fill=(170, 210, 255), font=f)
d.text((12, 82), '下排指標: dE00=生成↔轉後 CIEDE2000(mean); 白點率=生成圖暖色/膚色像素中轉後 min(RGB)>225 的比例; ML=deepseek/muse 五官分(1-10) 平均',
       fill=(200, 200, 200), font=f_s)
# palette swatches
from sys import path as _p
_p.insert(0, '/root/nesgalgam001/tools')
from nespal import RGB
PAL = [15, 32, 16, 0, 15, 17, 12, 33, 15, 55, 54, 22, 15, 7, 6, 38]
px = 12 + 260
d.text((px - 250, 110), '指定色盤(白淨膚):', fill=(255, 220, 120), font=f_xs)
for i, cn in enumerate(PAL):
    r, g, b = (int(v) for v in RGB[cn])
    x0 = px + i * 34
    d.rectangle([x0, 110, x0 + 30, 132], fill=(r, g, b), outline=(120, 120, 120))
    d.text((x0 + 1, 132), '$%02X' % cn, fill=(200, 200, 200), font=f_xs)

rows = [('生成原圖\n256x240\n(模型直出)', 'gen'), ('NES 轉後\n固定色盤\n256x240', 'nes')]
for r, (lab, kind) in enumerate(rows):
    yy = TOP + r * RH
    d.multiline_text((10, yy + CH // 2 - 40), lab, fill=(255, 230, 80), font=f, spacing=8)
    for i, n in enumerate(NS):
        x = L + GAP + i * (CW + GAP)
        p = os.path.join(GEN if kind == 'gen' else NES, n + '.png')
        im = Image.open(p).convert('RGB').resize((CW, CH), Image.NEAREST)
        c.paste(im, (x, yy))
        d.rectangle([x, yy, x + CW - 1, yy + CH - 1], outline=(90, 90, 90))
        m = met[n]
        mld = (ml.get(n, {}).get('deepseek', {}) or {}).get('parsed') or {}
        mlm = (ml.get(n, {}).get('muse', {}) or {}).get('parsed') or {}
        sc = [v.get('face_score') for v in (mld, mlm) if v.get('face_score') is not None]
        mls = round(sum(sc) / len(sc), 1) if sc else '-'
        if kind == 'nes':
            nws = m['nw_skin'] if m['nw_skin'] is not None else 0.0
            cap = f'{n}  dE00={m["de00_mean"]}\n白點率={100*nws:.1f}%  ML={mls}'
            col = (255, 210, 150) if (nws < 0.01) else (255, 140, 140)
        else:
            cap = f'{n}  seed={m["seed"]}'
            col = (225, 225, 225)
        d.multiline_text((x + 3, yy + CH + 4), cap, fill=col, font=f_s, spacing=3)

c.save(os.path.join(EXP, 'sheet.png'), optimize=True)
print('sheet', c.size)
