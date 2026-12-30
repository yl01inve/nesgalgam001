#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""prep_inputs.py -- build 256x240 test inputs from art/raw 立繪.

Each raw portrait (384x480 bust shot) is scaled by the largest factor that
fits inside 256x240 (min(256/384, 240/480) = 0.5 -> 192x240) with NEAREST to
stay faithful at 1:2, then centred on a 256x240 canvas padded with the
portrait's own corner (background) colour.  No distortion, no cropping.

usage: /usr/bin/python3 prep_inputs.py <raw_dir> <out_dir> <name...>
"""
import os
import sys
import numpy as np
from PIL import Image

W, H = 256, 240


def contain_fit(path):
    im = Image.open(path).convert("RGB")
    w, h = im.size
    s = min(W / w, H / h)
    nw, nh = int(round(w * s)), int(round(h * s))
    small = im.resize((nw, nh), Image.LANCZOS)
    pad = im.getpixel((0, 0))
    canvas = Image.new("RGB", (W, H), pad)
    canvas.paste(small, ((W - nw) // 2, (H - nh) // 2))
    return canvas


def main(argv):
    raw_dir, out_dir = argv[1], argv[2]
    names = argv[3:]
    os.makedirs(out_dir, exist_ok=True)
    for n in names:
        p = os.path.join(raw_dir, n + ".png")
        if not os.path.isfile(p):
            print("MISS", p, file=sys.stderr)
            continue
        c = contain_fit(p)
        c.save(os.path.join(out_dir, n + ".png"))
        print("input", n, c.size)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
