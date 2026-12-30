#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""verify_pack.py -- independent check that art/nes/chr.bin + screens.json
reconstruct exactly the same 256x240 images as the nesimg npz previews.

Re-derives every pixel from scratch (chr.bin bytes, exram/nt, palette) and
compares with art/nes/<id>_prev.png (nesimg's own reconstruction).
"""
import json
import os
import sys
import numpy as np
from PIL import Image

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
NESDIR = os.path.join(ROOT, "art/nes")
sys.path.insert(0, os.path.join(ROOT, "tools"))
from nespal import RGB, untile8  # noqa: E402

chr_data = open(os.path.join(NESDIR, "chr.bin"), "rb").read()
screens = json.load(open(os.path.join(NESDIR, "screens.json")))
palette = json.load(open(os.path.join(NESDIR, "palette.json")))
pal = RGB[np.array(palette, np.int64)].astype(np.uint8)

fails = 0
checked = 0
worst = 0
for sid, s in screens.items():
    win = s["win"]
    nt = s["nt"]
    ex = s["exram"]
    img = np.zeros((240, 256, 3), np.uint8)
    for ty in range(30):
        for tx in range(32):
            i = ty * 32 + tx
            bank = ex[i] & 0x3F
            tile = nt[i]
            off = (win * 64 + bank) * 4096 + tile * 16
            px = untile8(chr_data[off:off + 16])
            pg = (ex[i] >> 6) & 3
            cols = pal[pg * 4:pg * 4 + 4]
            rgb = cols[px]
            img[ty * 8:ty * 8 + 8, tx * 8:tx * 8 + 8] = rgb
    ref_path = os.path.join(NESDIR, sid + "_prev.png")
    if not os.path.exists(ref_path):
        continue
    ref = np.array(Image.open(ref_path).convert("RGB"))
    d = np.abs(img.astype(int) - ref.astype(int)).max()
    checked += 1
    worst = max(worst, int(d))
    if d != 0:
        fails += 1
        if fails <= 5:
            print("MISMATCH", sid, "maxdiff", d)
print("checked", checked, "fails", fails, "worst", worst)
print("RESULT:", "PASS" if fails == 0 else "FAIL")
