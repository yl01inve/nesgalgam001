#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""mk_sheet.py -- face_exp13 拼貼: 三排(生成 / IM 前處理 / 實驗13 C 法轉後) 同構圖,
每格附白點率 / dE00 / ML。另出 nes_4x 拼板。
"""
import glob, json, os
from PIL import Image, ImageDraw, ImageFont

EXP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = 1
W, H = 256, 240
CW, CH = W * S, H * S
NS = ['g%d' % n for n in range(201, 211)]
met = json.load(open(os.path.join(EXP, 'metrics.json')))
ml = json.load(open(os.path.join(EXP, 'ml_scores.json')))

FONT = '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'
if not os.path.exists(FONT):
    FONT = next(iter(glob.glob('/usr/share/fonts/**/*CJK*', recursive=True)), None)
fb = ImageFont.truetype(FONT, 26, index=0)
f = ImageFont.truetype(FONT, 17, index=0)
fs = ImageFont.truetype(FONT, 14, index=0)


def mlscore(n, kind):
    d = ml.get('_'.join([n, kind]), {})
    sc = []
    for mdl in ('deepseek', 'muse'):
        v = (d.get(mdl, {}) or {}).get('parsed') or {}
        if v.get('face_score') is not None:
            sc.append(v['face_score'])
    return round(sum(sc) / len(sc), 1) if sc else '-'


def load_gen(n):
    p = os.path.join(EXP, 'gen', n + '.png')
    im = Image.open(p).convert('RGB').crop((0, 0, 384, 360))
    return im.resize((CW, CH), Image.LANCZOS)


def load(kind, n):
    return Image.open(os.path.join(EXP, kind, n + '.png')).convert('RGB').resize((CW, CH), Image.NEAREST)


L, GAP, TOP, RH = 110, 6, 120, CH + 40
Wd = L + GAP + (CW + GAP) * len(NS)
Ht = TOP + RH * 3 + GAP + 6
c = Image.new('RGB', (Wd, Ht), (20, 20, 28))
d = ImageDraw.Draw(c)
d.text((12, 8), '實驗13 方法 10 張: 上排=FLUX 384x640 生成(裁頭肩) 中排=ImageMagick 前處理(256x240) 下排=C 法轉後(face=None 不平涂)', fill=(255, 255, 255), font=fb)
d.text((12, 44), 'C 法: 白底連邊改黑 -> 組0=[黑]+SIDE(每圖自取3色) / 組1=[黑]+SKIN[0x17,0x36,0x30] -> 每8x8磁磚OKLab選組 -> Floyd-Steinberg 只傳同組 -> 不平涂', fill=(170, 210, 255), font=f)
d.text((12, 70), '白點率=生成圖膚色像素中 轉後 min(RGB)>225 的比例; dE00=整圖(背景白->黑偏高); ML=deepseek/muse 臉部分(1-10)平均', fill=(200, 200, 200), font=fs)

rows = [('gen', 'FLUX 生成\n384x640\n裁頭肩'), ('im256', 'IM 前處理\nLanczos\n+unsharp'), ('nes', '實驗13 C 法\n不平涂\n(face=None)')]
for r, (kind, lab) in enumerate(rows):
    yy = TOP + r * RH
    d.multiline_text((8, yy + CH // 2 - 30), lab, fill=(255, 230, 80), font=f, spacing=5)
    for i, n in enumerate(NS):
        x = L + GAP + i * (CW + GAP)
        im = load_gen(n) if kind == 'gen' else load(kind, n)
        c.paste(im, (x, yy))
        d.rectangle([x, yy, x + CW - 1, yy + CH - 1], outline=(90, 90, 90))
        if kind == 'nes':
            e = met[n]['exp13']
            nws = e['nw_skin'] if e['nw_skin'] is not None else 0
            col = (120, 255, 120) if nws < 0.05 else (255, 210, 150) if nws < 0.15 else (255, 120, 120)
            cap = '%s  白點=%.1f%%  dE=%.1f  ML=%s' % (n, 100 * nws, e['de00_mean'], mlscore(n, 'nes'))
            d.text((x + 2, yy + CH + 3), cap, fill=col, font=fs)
        elif kind == 'im256':
            e = met[n]['direct']
            d.text((x + 2, yy + CH + 3), '%s  (直轉白點=%.1f%% dE=%.1f ML=%s)' % (
                n, 100 * (e['nw_skin'] or 0), e['de00_mean'], mlscore(n, 'nes_direct')),
                fill=(200, 200, 200), font=fs)
        else:
            d.text((x + 2, yy + CH + 3), '%s seed %s' % (n, n[1:]), fill=(200, 200, 200), font=fs)
c.save(os.path.join(EXP, 'sheet.png'), optimize=True)
print('sheet.png', c.size)
