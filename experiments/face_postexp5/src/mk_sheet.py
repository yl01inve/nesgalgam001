#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""mk_sheet.py -- face_postexp5 拼貼:
  sheet_direct_vs_c.png  上排=直轉 / 下排=C 法(平涂), 同構圖 256x240, 每格附 dE00/白點率/ML
  nes_c_4x.png           C 法 全部 10 張 2x 對照板
  nes_direct_4x.png      直轉 全部 10 張 2x 對照板
  sheet_c_vs_d.png       上排=C 法(平涂) / 下排=D 法(不平涂) -- 隔離平涂效果
"""
import glob
import json
import os

from PIL import Image, ImageDraw, ImageFont

EXP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = 2
W, H = 256, 240
CW, CH = W * S, H * S
NS = [f'p{n}' for n in range(111, 121)]

met = json.load(open(os.path.join(EXP, 'metrics.json')))
mlp = os.path.join(EXP, 'ml_scores.json')
ml = json.load(open(mlp)) if os.path.exists(mlp) else {}

FONT = '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'
if not os.path.exists(FONT):
    FONT = next(iter(glob.glob('/usr/share/fonts/**/*CJK*', recursive=True)), None)
fb_big = ImageFont.truetype(FONT, 30, index=0)
f = ImageFont.truetype(FONT, 20, index=0)
f_s = ImageFont.truetype(FONT, 17, index=0)
f_xs = ImageFont.truetype(FONT, 15, index=0)


def mlscore(n, kind):
    d = ml.get('_'.join([n, kind]), {})
    sc = []
    for mdl in ('deepseek', 'muse'):
        v = (d.get(mdl, {}) or {}).get('parsed') or {}
        if v.get('face_score') is not None:
            sc.append(v['face_score'])
    return round(sum(sc) / len(sc), 1) if sc else '-'


def load(kind, n):
    p = os.path.join(EXP, kind, n + '.png')
    return Image.open(p).convert('RGB').resize((CW, CH), Image.NEAREST)


def drawbox(d, box):
    x0, y0, x1, y1 = box
    d.rectangle([x0 * S, y0 * S, x1 * S, y1 * S], outline=(90, 220, 90), width=1)


# --------------------------------------------------------------------------- #
# 1) sheet_direct_vs_c.png : 上排直轉 / 下排 C 法
# --------------------------------------------------------------------------- #
L, GAP, TOP, RH = 150, 8, 120, CH + 46
Wd = L + GAP + (CW + GAP) * len(NS)
Ht = TOP + RH * 2 + GAP + 8
c = Image.new('RGB', (Wd, Ht), (20, 20, 28))
d = ImageDraw.Draw(c)
d.text((12, 10), '白淨版 10 張: 上排 = 直轉(固定白淨色盤,零技巧)  /  下排 = 實驗五之後的 C 法(兩色盤+同組 FS+平涂臉框)',
       fill=(255, 255, 255), font=fb_big)
d.text((12, 50), 'C 法: 白底連邊改黑 -> 組0=[黑]+SIDE(服裝3色) / 組1=[黑]+SKIN[0x17,0x36,0x30] -> 每8x8磁磚OKLab選組 -> Floyd-Steinberg只傳同組 -> 臉框平涂',
       fill=(170, 210, 255), font=f)
d.text((12, 82), '綠框=臉框; 白點率=生成圖嚴格膚色像素中 轉後 min(RGB)>225 的比例; dE00=整圖(含背景白→黑,故 C 偏高); ML=deepseek/muse 臉部分(1-10)平均',
       fill=(200, 200, 200), font=f_s)
for r, kind in enumerate(('nes_direct', 'nes_c')):
    yy = TOP + r * RH
    lab = '直轉\nfixed PAL16\n(dither=False)' if kind == 'nes_direct' else 'C 法\n兩色盤\n+同組FS+平涂'
    d.multiline_text((10, yy + CH // 2 - 40), lab, fill=(255, 230, 80), font=f_s, spacing=6)
    for i, n in enumerate(NS):
        x = L + GAP + i * (CW + GAP)
        im = load(kind, n)
        c.paste(im, (x, yy))
        drawbox(d, met[n]['face_box'])
        d.rectangle([x, yy, x + CW - 1, yy + CH - 1], outline=(90, 90, 90))
        key = 'direct' if kind == 'nes_direct' else 'c'
        m = met[n][key]
        nws = m['nw_skin'] if m['nw_skin'] is not None else 0.0
        col = (120, 255, 120) if nws < 0.05 else (255, 210, 150) if nws < 0.15 else (255, 120, 120)
        cap = '%s\n白點率=%.1f%%\ndE00=%.1f ML=%s' % (n, 100 * nws, m['de00_mean'], mlscore(n, kind))
        d.multiline_text((x + 3, yy + CH + 4), cap, fill=col, font=f_s, spacing=3)
c.save(os.path.join(EXP, 'sheet_direct_vs_c.png'), optimize=True)
print('sheet_direct_vs_c', c.size)


# --------------------------------------------------------------------------- #
# 2) nes_c_4x.png / nes_direct_4x.png : 5x2 對照板
# --------------------------------------------------------------------------- #
def montage(kind, title, out):
    cols, rows = 5, 2
    top = 70
    wd = GAP + (CW + GAP) * cols
    ht = top + (CH + 34 + GAP) * rows + GAP
    im = Image.new('RGB', (wd, ht), (20, 20, 28))
    dd = ImageDraw.Draw(im)
    dd.text((12, 10), title, fill=(255, 255, 255), font=f)
    for idx, n in enumerate(NS):
        r, cc = divmod(idx, cols)
        x = GAP + cc * (CW + GAP)
        y = top + r * (CH + 34 + GAP)
        im.paste(load(kind, n), (x, y))
        key = 'direct' if kind == 'nes_direct' else ('c' if kind == 'nes_c' else 'd')
        m = met[n][key]
        nws = m['nw_skin'] if m['nw_skin'] is not None else 0.0
        dd.multiline_text((x + 3, y + CH + 2),
                          '%s  白點率=%.1f%%  dE00=%.1f  flatN=%.1f' % (n, 100 * nws, m['de00_mean'], m['face_flat_noise']),
                          fill=(220, 220, 220), font=f_xs, spacing=2)
    im.save(os.path.join(EXP, out), optimize=True)
    print(out, im.size)


montage('nes_c', 'C 法 (兩色盤 + 同組 Floyd-Steinberg + 臉框平涂)  10 張  256x240 (2x)', 'nes_c_4x.png')
montage('nes_direct', '直轉 (固定白淨色盤 PAL16, dither=False, 零技巧)  10 張  256x240 (2x)', 'nes_direct_4x.png')
montage('nes_d', 'D 法對照 (同 C 法但「不平涂」)  10 張  256x240 (2x)', 'sheet_c_vs_d.png')
