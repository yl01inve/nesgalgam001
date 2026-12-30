#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""montage.py -- build side-by-side face comparison strips (src + A..G, 4x)."""
import os
import sys
import glob
import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
FFX = os.path.dirname(HERE)
FACE = os.path.join(FFX, "faces")
CMP = os.path.join(FFX, "cmp")
os.makedirs(CMP, exist_ok=True)

TAGS = ["A_baseline", "B_bayer12", "C_facemask_nodither", "D_nodither",
        "E_facefirst_palette", "F_edgeboost"]


def main(argv):
    names = argv[1:] or [os.path.splitext(os.path.basename(f))[0].split("__")[0]
                         for f in sorted(glob.glob(os.path.join(FACE, "*__src_face_4x.png")))]
    for name in names:
        src = Image.open(os.path.join(FACE, f"{name}__src_face_4x.png")).convert("RGB")
        tiles = [("src(orig)", src)]
        for t in TAGS:
            p = os.path.join(FACE, f"{name}__{t}_face_4x.png")
            tiles.append((t, Image.open(p).convert("RGB")))
        cw, ch = src.size
        lbl = 22
        M = Image.new("RGB", (cw * len(tiles), ch + lbl), (20, 20, 20))
        d = ImageDraw.Draw(M)
        for i, (t, im) in enumerate(tiles):
            M.paste(im, (i * cw, lbl))
            d.text((i * cw + 4, 4), t, fill=(255, 255, 0))
        M.save(os.path.join(CMP, f"{name}__face_strip_4x.png"))
        print("strip", name, M.size)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
