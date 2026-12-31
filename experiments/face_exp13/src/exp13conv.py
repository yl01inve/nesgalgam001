#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""exp13conv.py -- 實驗13 C 法 at 256x240 (忠實移植 FCSF001 experiments/flux/v2conv.py
+ fsface.convert, face=None 不平涂).

每張圖:
  1. 白底( min(RGB)>225 且 4 連通連到圖邊 ) -> 黑 (BK=0x0F)
  2. SIDE(服裝三色) 由該圖自身取: im.quantize(8, MEDIANCUT) 前幾大色,
     排除 亮度>235(白) / <40(黑) / 膚色條件(R>G>B 且 40<R-B<140 且 lum>150),
     每個候選 snap 到最近 NES 可用色(排除 SKIN 組成員與已選者), 取 3 色。
  3. 兩組 4 色盤: 組0=[BK]+SIDE, 組1=[BK]+SKIN, SKIN=[0x17,0x36,0x30] 固定。
  4. 每 8x8 磁磚 OKLab 最近距離和較小者選組。
  5. Floyd-Steinberg (7/16,3/16,5/16,1/16) 誤差只傳給同組磁磚。
  6. face=None -> 不平涂 (平涂是 D 法, 不是實驗13)。

usage: exp13conv.py <im256dir> <outdir> [palettes.json]
"""
import sys, os, json
import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import nesimg                                     # noqa: E402
from nespal import RGB, USABLE                    # noqa: E402

W, H = 256, 240
BK = 0x0F
SKIN = [0x17, 0x36, 0x30]                          # 固定膚色組 (遊戲)

# --- OKLab (same colour space as FCSF001 nesimg.oklab) --------------------- #
_M1 = np.array([[0.4122214708, 0.5363325363, 0.0514459929],
                [0.2119034982, 0.6806995451, 0.1073969566],
                [0.0883024619, 0.2817188376, 0.6299787005]])
_M2 = np.array([[0.2104542553, 0.7936177850, -0.0040720468],
                [1.9779984951, -2.4285922050, 0.4505937099],
                [0.0259040371, 0.7827717662, -0.8086757660]])


def oklab(rgb):
    a = np.asarray(rgb, np.float64)
    c = a / 255.0
    lin = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    lms = np.cbrt(lin @ _M1.T)
    return lms @ _M2.T


NES = np.array([RGB[c] for c in USABLE], float)
NESLAB = oklab(NES)
USABLE_L = list(USABLE)


def pick_side(path):
    """該圖 3 色服裝盤 (v2conv.py pick_side, 1:1)。"""
    im = Image.open(path).convert('RGB')
    q = im.quantize(colors=8, method=Image.Quantize.MEDIANCUT)
    cnt = sorted(q.getcolors(), reverse=True)
    pal = q.getpalette()
    picks = []
    SKINSET = set(SKIN) | {BK}
    for n, i in cnt:
        r, g, b = pal[3 * i:3 * i + 3]
        lum = 0.3 * r + 0.59 * g + 0.11 * b
        if lum > 235 or lum < 40:                  # paper white and outline black
            continue
        if r > g > b and 40 < r - b < 140 and lum > 150:   # skin -> skin group
            continue
        lab = oklab(np.array([[r, g, b]], float))[0]
        d = ((NESLAB - lab) ** 2).sum(-1)
        order = np.argsort(d)
        c = next((USABLE_L[k] for k in order
                  if USABLE_L[k] not in SKINSET and USABLE_L[k] not in picks), None)
        if c is not None:
            picks.append(int(c))
        if len(picks) == 3:
            break
    banned = SKINSET | set(picks)
    for c in USABLE_L:                       # pad to 3 if the image had too few
        if len(picks) >= 3:
            break
        if c not in banned:
            picks.append(int(c)); banned.add(int(c))
    return picks[:3]


def border_white(im):
    """bool HxW: 近白(min>225)且與圖邊相連(4 連通) (等價 cv2.connectedComponents)。"""
    white = (im.min(-1) > 225)
    reach = np.zeros_like(white)
    reach[0] |= white[0]; reach[-1] |= white[-1]
    reach[:, 0] |= white[:, 0]; reach[:, -1] |= white[:, -1]
    while True:
        nb = reach.copy()
        nb[1:] |= reach[:-1]; nb[:-1] |= reach[1:]
        nb[:, 1:] |= reach[:, :-1]; nb[:, :-1] |= reach[:, 1:]
        nb &= white
        if np.array_equal(nb, reach):
            return reach
        reach = nb


def convert(clothing, src, dst, face=None):
    # 服裝盤不足 3 色時補足 (排除 BK / SKIN / 重複)
    clothing = list(clothing)
    banned = set(SKIN) | {BK} | set(clothing)
    for c in USABLE_L:
        if len(clothing) >= 3:
            break
        if c not in banned:
            clothing.append(int(c)); banned.add(int(c))
    clothing = clothing[:3]
    img = Image.open(src).convert('RGB')
    if img.size != (W, H):
        img = img.resize((W, H), Image.LANCZOS)
    im = np.asarray(img).astype(float).copy()
    im[border_white(im)] = 0.0

    pals = [np.array([RGB[BK]] + [RGB[c] for c in clothing], float),
            np.array([RGB[BK]] + [RGB[c] for c in SKIN], float)]
    lab = [oklab(p) for p in pals]          # (4,3) OKLab per group

    # 4: per-tile palette choice (OKLab summed nearest distance)
    pm = np.zeros((H // 8, W // 8), int)
    for ty in range(H // 8):
        for tx in range(W // 8):
            t = oklab(im[ty * 8:ty * 8 + 8, tx * 8:tx * 8 + 8].reshape(-1, 3))
            cost = [((t[:, None] - l[None]) ** 2).sum(-1).min(1).sum() for l in lab]
            pm[ty, tx] = int(cost[1] < cost[0])

    fx0, fy0, fx1, fy1 = face or (0, 0, 0, 0)
    inface = np.zeros((H, W), bool)
    inface[fy0:fy1, fx0:fx1] = True

    out = np.zeros((H, W, 3))
    work = im.copy()
    _ok = oklab
    pre_rgb = [[tuple(float(v) for v in pals[g][i]) for i in range(4)] for g in (0, 1)]
    pre_lab = [[tuple(float(v) for v in lab[g][i]) for i in range(4)] for g in (0, 1)]
    for y in range(H):
        row = pm[y // 8]
        for x in range(W):
            g = row[x // 8]
            pl = pre_lab[g]; pr = pre_rgb[g]
            old = work[y, x]
            ol = _ok(old[None])[0]
            best = 0; bd = 1e18
            for i in range(4):
                l = pl[i]
                dd = (ol[0]-l[0])**2 + (ol[1]-l[1])**2 + (ol[2]-l[2])**2
                if dd < bd:
                    bd = dd; best = i
            new = pr[best]
            out[y, x] = new
            if inface[y, x]:
                continue
            er = old[0]-new[0]; eg = old[1]-new[1]; eb = old[2]-new[2]
            if x + 1 < W and pm[y//8, (x+1)//8] == g and not inface[y, x+1]:
                work[y, x+1, 0] += er*0.4375; work[y, x+1, 1] += eg*0.4375; work[y, x+1, 2] += eb*0.4375
            if y + 1 < H:
                gn = pm[(y+1)//8]
                if x > 0 and gn[(x-1)//8] == g and not inface[y+1, x-1]:
                    work[y+1, x-1, 0] += er*0.1875; work[y+1, x-1, 1] += eg*0.1875; work[y+1, x-1, 2] += eb*0.1875
                if gn[x//8] == g and not inface[y+1, x]:
                    work[y+1, x, 0] += er*0.3125; work[y+1, x, 1] += eg*0.3125; work[y+1, x, 2] += eb*0.3125
                if x + 1 < W and gn[(x+1)//8] == g and not inface[y+1, x+1]:
                    work[y+1, x+1, 0] += er*0.0625; work[y+1, x+1, 1] += eg*0.0625; work[y+1, x+1, 2] += eb*0.0625
    out = np.clip(out, 0, 255).astype(np.uint8)
    Image.fromarray(out, 'RGB').save(dst)
    return pm


def hexof(c):
    return '#%02X%02X%02X' % tuple(int(v) for v in RGB[c])


def main():
    indir, outdir = sys.argv[1], sys.argv[2]
    palpath = sys.argv[3] if len(sys.argv) > 3 else None
    os.makedirs(outdir, exist_ok=True)
    files = sorted(f for f in os.listdir(indir) if f.endswith('.png'))
    table = {}
    for f in files:
        stem = f[:-4]
        clothing = pick_side(os.path.join(indir, f))
        pm = convert(clothing, os.path.join(indir, f), os.path.join(outdir, f))
        # face=None (不平涂) -- 無臉框
        table[stem] = {'side': [int(c) for c in clothing],
                       'side_hex': [hexof(c) for c in clothing],
                       'skin': [BK] + list(SKIN),
                       'skin_hex': [hexof(c) for c in [BK] + SKIN],
                       'face': None}
        print('%-6s SIDE=%s' % (stem, table[stem]['side_hex']), flush=True)
    if palpath:
        json.dump(table, open(palpath, 'w'), ensure_ascii=False, indent=1)
    print('WROTE', len(table), '->', outdir)


if __name__ == '__main__':
    main()
