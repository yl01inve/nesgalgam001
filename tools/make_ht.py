#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""make_ht.py -- 把 art/scenes 的彩色場景轉成 1-bit 漫畫網點 (ImageMagick)。

目前遊戲採用 **2x2 網點 (o2x2)**：每個像素只有黑/白，帶有漫畫感的細點陣，
同時因為是 1-bit、圖樣高度規則，全域唯一 tile 數反而比彩色版少很多。

用法:
  /usr/bin/python3 tools/make_ht.py                       # o2x2 -> art/scenes_ht
  /usr/bin/python3 tools/make_ht.py --map h4x4a           # 換網點密度
  /usr/bin/python3 tools/make_ht.py --map o2x2 --level 10%,90%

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

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenes", default=os.path.join(ROOT, "art/scenes"))
    ap.add_argument("--outdir", default=os.path.join(ROOT, "art/scenes_ht"))
    ap.add_argument("--map", dest="map_", default="o2x2",
                    help="ImageMagick -ordered-dither map (default o2x2)")
    ap.add_argument("--level", default="10%,90%",
                    help="對比拉伸, 空字串=不調 (default 10%%,90%%)")
    ap.add_argument("--magick", default="magick")
    args = ap.parse_args()

    files = sorted(glob.glob(os.path.join(args.scenes, "*.png")))
    if not files:
        sys.exit("ERROR: no scenes in " + args.scenes)
    os.makedirs(args.outdir, exist_ok=True)

    n = 0
    for f in files:
        out = os.path.join(args.outdir, os.path.basename(f))
        cmd = [args.magick, f, "-colorspace", "gray"]
        if args.level:
            cmd += ["-level", args.level]
        cmd += ["-ordered-dither", args.map_, out]
        subprocess.run(cmd, check=True)
        n += 1
        if n % 50 == 0:
            print("  ...%d/%d" % (n, len(files)))
    print("wrote %d halftone (%s, level=%s) to %s"
          % (n, args.map_, args.level or "none", args.outdir))


if __name__ == "__main__":
    main()
