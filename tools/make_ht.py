#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""make_ht.py -- 把 art/scenes 的彩色場景轉成 1-bit 漫畫網點 (ImageMagick)。

目前遊戲採用 **2x2 網點 (o2x2)**：每個像素只有黑/白，帶有漫畫感的細點陣，
同時因為是 1-bit、圖樣高度規則，全域唯一 tile 數反而比彩色版少很多。

另外會先做「臉部去網點」(--face-clean，預設開)：
偵測立繪膚色區塊，把其中的亮部直接壓成純白，只留眼睛/嘴/描邊等深色線條，
避免人臉被 o2x2 網點蓋成一片髒髒的雜點 (張羽晴選人畫面尤其明顯)。

用法:
  /usr/bin/python3 tools/make_ht.py                       # o2x2 -> art/scenes_ht
  /usr/bin/python3 tools/make_ht.py --map h4x4a           # 換網點密度
  /usr/bin/python3 tools/make_ht.py --map o2x2 --level 10%,90%
  /usr/bin/python3 tools/make_ht.py --no-face-clean       # 關掉臉部去網點
  /usr/bin/python3 tools/make_ht.py --face-thr 110        # 臉部壓白門檻

之後的重建流程:
  /usr/bin/python3 tools/make_ht.py
  /usr/bin/python3 tools/reconvert_all.py --scenes art/scenes_ht \
        --outdir art/nes --palette tools/palette_bw.json
  /usr/bin/python3 tools/pack_chr.py
  #   並把 src/engine.s 的 palette 表改成 tools/palette_bw.json 的內容
  /usr/bin/python3 tools/build.py

ImageMagick 內建網點 map: o2x2(最細,分散) / o3x3 / o4x4(分散) / h4x4a(h4x4o)
/ h6x6a / h8x8a / h8x8o / h16x16o(最粗)。注意沒有 h2/h3/h12/h16a。
"""
import argparse
import glob
import os
import subprocess
import sys
import tempfile

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def _skin_components(skin, min_size):
    """在 bool 遮罩上找 4-連通分量, 回傳 >= min_size 的像素聯集。"""
    h, w = skin.shape
    flat = np.flatnonzero(skin.ravel())
    if flat.size == 0:
        return np.zeros((h, w), bool)
    pos = {int(f): i for i, f in enumerate(flat)}
    visited = np.zeros(flat.size, bool)
    keep = np.zeros((h, w), bool)
    for start in range(flat.size):
        if visited[start]:
            continue
        visited[start] = True
        stack = [start]
        comp = []
        while stack:
            i = stack.pop()
            comp.append(int(flat[i]))
            y, x = divmod(int(flat[i]), w)
            for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                ny, nx = y + dy, x + dx
                if 0 <= ny < h and 0 <= nx < w:
                    j = pos.get(ny * w + nx)
                    if j is not None and not visited[j]:
                        visited[j] = True
                        stack.append(j)
        if len(comp) >= min_size:
            for f in comp:
                keep[f // w, f % w] = True
    return keep


def face_clean(arr, thr=115, min_size=500):
    """把膚色大區塊中亮度 >= thr 的像素壓成純白, 回傳 (新圖, 壓白像素數)。"""
    a = arr.astype(np.int16)
    R, G, B = a[:, :, 0], a[:, :, 1], a[:, :, 2]
    skin = ((R > 185) & (G > 150) & (B > 100) & (R > G) & (G >= B)
            & ((R - B) > 25) & ((R - B) < 140) & (R < 253))
    if not skin.any():
        return arr, 0
    big = _skin_components(skin, min_size)
    if not big.any():
        return arr, 0
    mask = big & (arr.mean(2) >= thr)
    if not mask.any():
        return arr, 0
    out = arr.copy()
    out[mask] = 255
    return out, int(mask.sum())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenes", default=os.path.join(ROOT, "art/scenes"))
    ap.add_argument("--outdir", default=os.path.join(ROOT, "art/scenes_ht"))
    ap.add_argument("--map", dest="map_", default="o2x2",
                    help="ImageMagick -ordered-dither map (default o2x2)")
    ap.add_argument("--level", default="10%,90%",
                    help="對比拉伸, 空字串=不調 (default 10%%,90%%)")
    ap.add_argument("--magick", default="magick")
    ap.add_argument("--face-clean", dest="face_clean", action="store_true",
                    default=True, help="臉部去網點 (預設開)")
    ap.add_argument("--no-face-clean", dest="face_clean", action="store_false",
                    help="關閉臉部去網點")
    ap.add_argument("--face-thr", type=int, default=115,
                    help="臉部壓白門檻, 亮度>=此值就變純白 (預設 115)")
    args = ap.parse_args()

    files = sorted(glob.glob(os.path.join(args.scenes, "*.png")))
    if not files:
        sys.exit("ERROR: no scenes in " + args.scenes)
    os.makedirs(args.outdir, exist_ok=True)

    n = 0
    cleaned = 0
    tmp = os.path.join(tempfile.gettempdir(), "_make_ht_tmp.png")
    for f in files:
        out = os.path.join(args.outdir, os.path.basename(f))
        src = f
        if args.face_clean:
            arr = np.array(Image.open(f).convert("RGB"))
            new, px = face_clean(arr, thr=args.face_thr)
            if px > 0:
                Image.fromarray(new).save(tmp)
                src = tmp
                cleaned += 1
        cmd = [args.magick, src, "-colorspace", "gray"]
        if args.level:
            cmd += ["-level", args.level]
        cmd += ["-ordered-dither", args.map_, out]
        subprocess.run(cmd, check=True)
        n += 1
        if n % 50 == 0:
            print("  ...%d/%d" % (n, len(files)))
    print("wrote %d halftone (%s, level=%s) to %s"
          % (n, args.map_, args.level or "none", args.outdir))
    if args.face_clean:
        print("  face-clean: %d 張有壓白 (thr=%d)" % (cleaned, args.face_thr))


if __name__ == "__main__":
    main()
